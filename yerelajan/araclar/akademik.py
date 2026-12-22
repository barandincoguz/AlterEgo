"""Akademik araştırma: OpenAlex (anahtarsız, günlük bütçe küçük) → Crossref yedeği, DOI→BibTeX, kaynakça, Zotero."""
import re
import httpx
from . import arac
from .. import ayar
from ..baglam import AracHatasi

UA = {"User-Agent": "YerelAjan/3.0 (kisisel yerel asistan)"}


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
    r = httpx.get("https://api.openalex.org/works", params=p, headers=UA, timeout=20)
    r.raise_for_status()
    out = []
    for w in r.json().get("results", []):
        kaynak = ((w.get("primary_location") or {}).get("source") or {}).get("display_name")
        out.append({"baslik": w.get("title"), "yazarlar": [a["author"]["display_name"] for a in w.get("authorships", [])[:4]],
                    "yil": w.get("publication_year"), "yayin": kaynak, "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
                    "atif": w.get("cited_by_count"), "acik_erisim": (w.get("open_access") or {}).get("oa_url"),
                    "ozet": _ozet(w.get("abstract_inverted_index"))})
    return out


def _crossref(q, n, yil):
    p = {"query": q, "rows": n, "select": "title,author,issued,container-title,DOI,is-referenced-by-count,abstract"}
    if yil:
        p["filter"] = f"from-pub-date:{int(yil)}"
    r = httpx.get("https://api.crossref.org/works", params=p, headers=UA, timeout=20)
    r.raise_for_status()
    out = []
    for w in r.json()["message"]["items"]:
        out.append({"baslik": (w.get("title") or [""])[0], "yazarlar": [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in w.get("author", [])[:4]],
                    "yil": ((w.get("issued") or {}).get("date-parts") or [[None]])[0][0], "yayin": (w.get("container-title") or [""])[0],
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


@arac("akademik", "DOI için künye ve BibTeX getirir; kaydet=true ise kaynakça dosyasına (~/.yerelajan/kaynakca.bib) ekler.",
      doi=("string", "DOI (ör. 10.1038/nature14539)"), kaydet=("boolean", "kaynakçaya ekle", False))
def doi_bibtex(b, doi, kaydet=False):
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I)
    r = httpx.get(f"https://doi.org/{doi}", headers={"Accept": "application/x-bibtex", **UA}, follow_redirects=True, timeout=20)
    if r.status_code != 200 or "@" not in r.text:
        raise AracHatasi(f"DOI bulunamadı: {doi}")
    bib = r.text.strip()
    sonuc = {"doi": doi, "bibtex": bib}
    if kaydet:
        yol = __import__("pathlib").Path(ayar.ayarlar().get("kaynakca") or ayar.EV / "kaynakca.bib").expanduser()
        mevcut = yol.read_text(encoding="utf-8") if yol.exists() else ""
        if doi.lower() in mevcut.lower():
            sonuc["kaynakca"] = "zaten var"
        else:
            with open(yol, "a", encoding="utf-8") as f:
                f.write(bib + "\n\n")
            sonuc["kaynakca"] = str(yol)
        sonuc["dogrulandi"] = doi.lower() in yol.read_text(encoding="utf-8").lower()
    return sonuc


@arac("akademik", "Zotero kitaplığında arar (Zotero açık ve Ayarlar → Gelişmiş → 'Allow other applications…' etkin olmalı).",
      sorgu=("string", "arama"))
def zotero_ara(b, sorgu):
    try:
        r = httpx.get("http://127.0.0.1:23119/api/users/0/items", params={"q": sorgu, "limit": 15, "format": "json"}, timeout=5)
    except httpx.HTTPError:
        raise AracHatasi("Zotero yerel API'si kapalı (Zotero çalışmıyor ya da ayarda izin verilmemiş).")
    if r.status_code != 200:
        raise AracHatasi(f"Zotero yanıtı {r.status_code}")
    return {"sonuclar": [{"baslik": x["data"].get("title"), "tur": x["data"].get("itemType"), "tarih": x["data"].get("date"),
                          "doi": x["data"].get("DOI"), "anahtar": x.get("key")} for x in r.json()]}
