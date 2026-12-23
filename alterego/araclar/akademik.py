"""Akademik araştırma: OpenAlex (anahtarsız, günlük bütçe küçük) → Crossref yedeği, DOI→BibTeX, kaynakça, Zotero."""
import re
import httpx
from . import arac
from .. import ayar
from ..baglam import AracHatasi

UA = {"User-Agent": "AlterEgo/3.0 (kisisel yerel asistan)"}
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


def _ozet(inv):
    if not inv:
        return ""
    konum = sorted((i, w) for w, ii in inv.items() for i in ii)
    return " ".join(w for _, w in konum)[:500]


def _openalex(q, n, yil):
    p = {"search": q, "per_page": n, "select": "title,authorships,publication_year,primary_location,doi,cited_by_count,"
         "open_access,abstract_inverted_index"}
    anahtar = ayar.ayarlar().get("openalex_anahtar")
    if anahtar:
        p["api_key"] = anahtar
    if yil:
        p["filter"] = f"from_publication_date:{int(yil)}-01-01"
    r = httpx.get("https://api.openalex.org/works", params=p, headers=UA, timeout=20, trust_env=False)
    r.raise_for_status()
    out = []
    for w in r.json().get("results", []):
        kaynak = ((w.get("primary_location") or {}).get("source") or {}).get("display_name")
        yazarlar = [a["author"]["display_name"] for a in (w.get("authorships") or [])[:4]
                    if isinstance(a, dict) and isinstance(a.get("author"), dict) and a["author"].get("display_name")]
        out.append({"baslik": w.get("title"), "yazarlar": yazarlar,
                    "yil": w.get("publication_year"), "yayin": kaynak, "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
                    "atif": w.get("cited_by_count"), "acik_erisim": (w.get("open_access") or {}).get("oa_url"),
                    "ozet": _ozet(w.get("abstract_inverted_index"))})
    return out


def _crossref(q, n, yil):
    p = {"query": q, "rows": n, "select": "title,author,issued,container-title,DOI,is-referenced-by-count,abstract"}
    if yil:
        p["filter"] = f"from-pub-date:{int(yil)}"
    r = httpx.get("https://api.crossref.org/works", params=p, headers=UA, timeout=20, trust_env=False)
    r.raise_for_status()
    out = []
    for w in (r.json().get("message") or {}).get("items", []):
        tarih = (w.get("issued") or {}).get("date-parts") or []
        yil_ = tarih[0][0] if tarih and tarih[0] else None
        basliklar = w.get("title") or []
        dergiler = w.get("container-title") or []
        yazarlar = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in (w.get("author") or [])[:4] if isinstance(a, dict)]
        out.append({"baslik": basliklar[0] if basliklar else "", "yazarlar": yazarlar,
                    "yil": yil_, "yayin": dergiler[0] if dergiler else "",
                    "doi": w.get("DOI"), "atif": w.get("is-referenced-by-count"),
                    "ozet": re.sub(r"<[^>]+>", "", w.get("abstract") or "")[:500]})
    return out


@arac("akademik", "Akademik yayın arar (OpenAlex; olmazsa Crossref): başlık, yazarlar, yıl, dergi, DOI, atıf, açık erişim bağlantısı, özet.",
      sorgu=("string", "konu/anahtar kelimeler (İngilizce daha iyi sonuç verir)"), adet=("integer", "sonuç (varsayılan 8)", False),
      yil_baslangic=("integer", "bu yıldan itibaren", False))
def akademik_ara(b, sorgu, adet=8, yil_baslangic=None):
    n = max(1, min(int(adet or 8), 25))
    hatalar = []
    for ad, f in (("openalex", _openalex), ("crossref", _crossref)):
        try:
            r = f(sorgu, n, yil_baslangic)
            if r:
                return {"kaynak": ad, "sonuclar": r}
        except Exception as e:
            hatalar.append(f"{ad}: {type(e).__name__}")
    raise AracHatasi("Akademik arama başarısız: " + "; ".join(hatalar))


@arac("akademik", "DOI için künye ve BibTeX getirir; kaydet=true ise kaynakça dosyasına (~/.alterego/kaynakca.bib) ekler.",
      doi=("string", "DOI (ör. 10.1038/nature14539)"), kaydet=("boolean", "kaynakçaya ekle", False))
def doi_bibtex(b, doi, kaydet=False):
    from pathlib import Path
    from .web import _adres_denetle
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I)
    if not DOI_RE.match(doi):
        raise AracHatasi(f"Geçersiz DOI biçimi: {doi}")

    def denetle(istek):
        _adres_denetle(str(istek.url), b.mod == "test")

    with httpx.Client(trust_env=False, follow_redirects=True, max_redirects=5, timeout=20,
                      event_hooks={"request": [denetle]}) as c:
        r = c.get(f"https://doi.org/{doi}", headers={"Accept": "application/x-bibtex", **UA})
    bib = r.text.strip()
    if r.status_code != 200 or not bib.startswith("@"):
        raise AracHatasi(f"DOI bulunamadı: {doi}")
    sonuc = {"doi": doi, "bibtex": bib}
    if kaydet:
        yol = Path(ayar.ayarlar().get("kaynakca") or ayar.EV / "kaynakca.bib").expanduser()
        yol.parent.mkdir(parents=True, exist_ok=True)
        mevcut = yol.read_text(encoding="utf-8") if yol.exists() else ""
        desen = re.compile(r"(?i)(?<![\w./-])" + re.escape(doi) + r"(?![\w./-])")
        if desen.search(mevcut):
            sonuc["kaynakca"] = "zaten var"
        else:
            with open(yol, "a", encoding="utf-8") as f:
                f.write(bib + "\n\n")
            sonuc["kaynakca"] = str(yol)
        sonuc["dogrulandi"] = bool(desen.search(yol.read_text(encoding="utf-8")))
    return sonuc


@arac("akademik", "Zotero kitaplığında arar (Zotero açık ve Ayarlar → Gelişmiş → 'Allow other applications…' etkin olmalı).",
      sorgu=("string", "arama"))
def zotero_ara(b, sorgu):
    try:
        r = httpx.get("http://127.0.0.1:23119/api/users/0/items", params={"q": sorgu, "limit": 15, "format": "json"}, timeout=5, trust_env=False)
    except httpx.HTTPError:
        raise AracHatasi("Zotero yerel API'si kapalı (Zotero çalışmıyor ya da ayarda izin verilmemiş).")
    if r.status_code != 200:
        raise AracHatasi(f"Zotero yanıtı {r.status_code}")
    return {"sonuclar": [{"baslik": (x.get("data") or {}).get("title"), "tur": (x.get("data") or {}).get("itemType"),
                          "tarih": (x.get("data") or {}).get("date"), "doi": (x.get("data") or {}).get("DOI"),
                          "anahtar": x.get("key")} for x in r.json()]}
