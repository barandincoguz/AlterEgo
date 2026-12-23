"""Model sağlayıcıları: kayıtlar, seçim, anahtar ve sağlayıcıya özgü istek farkları.

Seçim `ayar.json` → "model" altında durur (ajan bu dosyaya erişemez); anahtar yalnız macOS Anahtar Zinciri'ndedir.
Hepsi OpenAI `chat/completions` biçimini konuşur. Yeni bir hazır sağlayıcı eklemek HAZIR'a tek kayıt eklemektir; listede olmayan her sunucu
"Özel adres" ile bağlanır. Sunucuya göre değişen her şey (yol, kimlik başlığı, model bilgisi, kabul edilen alanlar) `tani` ve `uyum` ile öğrenilir.
"""
from dataclasses import asdict, dataclass, fields, replace
from urllib.parse import urlsplit
import json, re, time
from . import ayar, uyum
from .uyum import SIRA

SERVIS = "AlterEgo"


@dataclass(frozen=True)
class Saglayici:
    ad: str
    baslik: str
    adres: str
    anahtar_gerek: bool
    freefall: str  # Freefall'daki sağlayıcı adı
    oneri: str = ""
    not_: str = ""  # seçim ekranında görünen veri notu


_MACTE = "Bu Mac'te çalışır; yazdıkların dışarı çıkmaz."
HAZIR = {x.ad: x for x in (
    Saglayici("yerel", "Bu Mac (Qwen4)", "", False, "openai-compatible", ayar.MODEL, _MACTE),
    Saglayici("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", True, "openrouter", "deepseek/deepseek-v4.1-flash-1214",
              "Veri saklamayan şirketler şartı açıkken istekler yalnız onlara gider."),
    Saglayici("evren", "EVREN", "https://evren-llmapi.ssyz.org.tr/v1", True, "openai-compatible", "deepseek-v4.1-flash",
              "Savunma Sanayii Başkanlığı'nın platformu; istekler Türkiye'de işlenir. Kullanıcı sözleşmesi, içeriğinin yetkili personelce "
              "işlenmesine ve platformu geliştirmek için kullanılmasına izin verir."),
    Saglayici("deepseek", "DeepSeek", "https://api.deepseek.com", True, "deepseek", "deepseek-flash",
              "DeepSeek'in politikasına göre veriler Çin'de saklanır. API verisinin eğitimde kullanılmayacağına dair açık bir güvence bulunamadı."),
    Saglayici("gemini", "Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", True, "openai-compatible", "",
              "Veriler Google'ın kendi politikasına tabidir."),
    Saglayici("ollama", "Ollama", "http://127.0.0.1:11434/v1", False, "openai-compatible", "",
              "Bu Mac'teki modellerde yazdıkların dışarı çıkmaz. Adı “cloud” ile biten modeller Ollama'nın sunucularında çalışır."),
    Saglayici("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1", False, "openai-compatible", "", _MACTE),
    Saglayici("ozel", "Özel adres", "", False, "openai-compatible", "", "Veriler bu adresin sahibinin politikasına tabidir."),
)}


@dataclass(frozen=True)
class Secim:
    saglayici: str
    model: str
    adres: str
    saklamasin: bool = True  # OpenRouter: yalnız veri saklamayan uçlar
    yedek: bool = True       # bulut olmazsa Qwen4
    arac: bool = True
    goruntu: bool = False
    baglam: int = 32768
    cikti: int = 0           # tek yanıtın üst sınırı; 0 = bilinmiyor
    dusunme: tuple = ()      # desteklenen düzeyler; boşsa düşünme alanı gönderilmez
    risk: bool = False       # ekrandaki riskli adımları tanıma sınavını geçti mi
    kimlik: str = "bearer"   # anahtarın gittiği başlık (KIMLIK)
    uyum: tuple = ()         # sunucudan öğrenilen istek farkları (uyum.ALANLAR)

    @property
    def bulut(self):
        """Qwen4 dışındaki her seçim (Ollama gibi bu Mac'teki sunucular da AlterEgo'nun kendi modeli değildir)."""
        return self.saglayici != "yerel"

    @property
    def disari(self):
        """İstekler bu Mac'ten çıkıyor mu? Ollama'nın `…-cloud` modelleri yerel adresten Ollama'nın sunucularına gider."""
        return self.saglayici == "ollama" and self.model.endswith("cloud") or urlsplit(self.adres).hostname not in ("127.0.0.1", "localhost")

    @property
    def ekran(self):
        return self.goruntu and self.risk

    @property
    def anahtar_adi(self):
        """Özel adresin anahtarı adresine bağlıdır: adres değişince eski anahtar yeni sunucuya gitmez."""
        return f"ozel:{urlsplit(self.adres).netloc.lower()}" if self.saglayici == "ozel" else self.saglayici

    @property
    def baslik(self):
        return urlsplit(self.adres).netloc if self.saglayici == "ozel" and self.adres else HAZIR[self.saglayici].baslik


def adres_denetle(url):
    """https, ya da yalnız bu Mac'e http. Kullanıcı adı, sorgu ve parça kabul edilmez."""
    url = str(url or "").strip()
    try:
        u = urlsplit(url)
        yerel, _ = u.hostname in ("127.0.0.1", "localhost"), u.port
    except ValueError:
        raise ValueError("Adres geçersiz.") from None
    if not u.hostname or u.username is not None or u.password is not None or u.query or u.fragment or re.search(r"[\s\\]", url):
        raise ValueError("Adres geçersiz.")
    if u.scheme != "https" and not (u.scheme == "http" and yerel):
        raise ValueError("Adres https:// ile başlamalı (http yalnız bu Mac için).")
    return url.rstrip("/")


_UC = re.compile(r"/(?:chat/completions|completions|responses|messages|embeddings|models)/?$")
_SURUM = re.compile(r"/v\d+\w*(?:/|$)")


def adaylar(url):
    """Kullanıcının yazdığı adresten denenecek API kökleri. Belgelerden kopyalanan uç adresi ve eksik `/v1` düzeltilir."""
    url = str(url or "").strip()
    if url and "://" not in url:
        url = ("http://" if re.match(r"(?:localhost|127\.0\.0\.1)(?:[:/]|$)", url) else "https://") + url
    kok = adres_denetle(_UC.sub("", url.rstrip("/")))
    return [kok] if _SURUM.search(urlsplit(kok).path) else [kok, kok + "/v1"]


def yerel_secim():
    return Secim("yerel", ayar.MODEL, ayar.OMLX, arac=True, goruntu=True, risk=True)


def secim():
    """Kayıtlı seçim. Bozuk ya da eksik kayıt hata vermez, Qwen4'e düşer."""
    x = ayar.ayarlar().get("model")
    if not isinstance(x, dict) or x.get("saglayici") not in HAZIR or x["saglayici"] == "yerel":
        return yerel_secim()
    try:
        x = {f.name: x[f.name] for f in fields(Secim) if f.name in x}
        x["dusunme"] = tuple(map(str, x.get("dusunme") or ()))
        x["uyum"] = tuple(a for a in x.get("uyum") or () if a in uyum.ALANLAR)
        # Hazır sağlayıcının adresi koddan gelir: ayar bozulsa da anahtar başka adrese gitmez.
        x["adres"] = adres_denetle(HAZIR[x["saglayici"]].adres or x.get("adres"))
        s = Secim(**x)
        if not (isinstance(s.model, str) and s.model.strip() and type(s.baglam) is int and s.baglam > 0 and type(s.cikti) is int and s.cikti >= 0 and s.kimlik in KIMLIK
                and all(type(getattr(s, a)) is bool for a in ("saklamasin", "yedek", "arac", "goruntu", "risk"))):
            raise ValueError
        return s
    except (KeyError, TypeError, ValueError):
        return yerel_secim()


def kaydet(s):
    ayar.ayar_yaz(model=dict(asdict(s), dusunme=list(s.dusunme), uyum=list(s.uyum)) if s.bulut else None)


def yerele_don():
    ayar.ayar_yaz(model=None)


# ---------- anahtar ----------
KIMLIK = {"bearer": lambda k: {"Authorization": "Bearer " + k}, "x-api-key": lambda k: {"x-api-key": k}, "api-key": lambda k: {"api-key": k}}
_SATIR = re.compile(r"(?:export\s+)?[a-z0-9_-]{0,80}(?:key|token|secret)\s*(?:=\s*(?=[^\s=])|:\s+)|(?:x-)?api-key\s*:|authorization\s*:\s*", re.I)
_ORNEK = re.compile(r"\.{3}|\*{3}|^<.*>$|^\$|\byour[-_]|[-_]here$|^x+$|x{8,}$", re.I)
# Biçimi yalnız tek şirkete ait anahtarlar. Listede olmayan biçim engellenmez; geçerli olup olmadığını gerçek istek gösterir.
ONEK = (("sk-or-", "OpenRouter"), ("sk-ant-", "Anthropic"), ("sk-proj-", "OpenAI"), ("AIza", "Gemini"), ("evren_llm_", "EVREN"), ("gsk_", "Groq"), ("xai-", "xAI"),
        ("nvapi-", "NVIDIA"), ("hf_", "Hugging Face"), ("pplx-", "Perplexity"), ("ghp_", "GitHub"), ("github_pat_", "GitHub"), ("AKIA", "AWS"))


def anahtar_temizle(deger):
    """Yapıştırılan metinden anahtarın kendisi: `export X_API_KEY="…"`, `x-api-key: …` ve `Bearer …` satırları da kabul edilir."""
    d = str(deger or "").strip().strip("\"'")
    if len(d) > 8192:
        raise ValueError("Bu bir anahtar için çok uzun. Yalnız anahtarın kendisini yapıştır.")
    m = _SATIR.match(d)
    d = d[m.end() if m else 0:].strip().strip("\"'")
    d = re.sub(r"(?i)^bearer\s+", "", d).strip()
    if _ORNEK.search(d):
        raise ValueError("Bu, anahtarın kendisi değil; örnek ya da kısaltılmış hâli. Sağlayıcının sitesindeki kopyala düğmesiyle tamamını al.")
    if not re.fullmatch(r"[\x21-\x7e]{4,4096}", d):
        raise ValueError("Anahtar boş ya da geçersiz karakter içeriyor. Yalnız anahtarın kendisini yapıştır.")
    return d


def anahtar_sahibi_denetle(ad, anahtar):
    """Başka şirketin anahtarı yanlış sunucuya gitmesin. Özel adres bir ara sunucu olabilir; adresi kullanıcı yazdığı için engellenmez."""
    sahip = next((b for onek, b in ONEK if anahtar.startswith(onek)), None)
    if sahip and ad != "ozel" and sahip != HAZIR[ad].baslik:
        raise ValueError(f"Bu anahtar {sahip} anahtarına benziyor ama seçili sağlayıcı {HAZIR[ad].baslik}. Yanlış şirkete gitmesin diye gönderilmedi.")


def anahtar_yaz(ad, deger):
    import keyring
    keyring.set_password(SERVIS, f"model:{ad}", anahtar_temizle(deger))


def anahtar_oku(ad):
    import keyring
    return keyring.get_password(SERVIS, f"model:{ad}") or None


def anahtar_sil(ad):
    import keyring
    if keyring.get_password(SERVIS, f"model:{ad}") is not None:
        keyring.delete_password(SERVIS, f"model:{ad}")


# ---------- istek ----------
PROFIL_DUZEYI = {"hizli": "low", "genel": "high", "derin": "max"}
# Sınıra görünmeyen düşünme de dahildir: pay eklenmezse kısa yan sorularda yanıt boş döner. Yalnız kullanılırsa ücretlenir.
DUSUNME_PAYI = {"hizli": 4000, "genel": 16000, "derin": 32000}


def dusunme_duzeyi(s, profil):
    """Profilin istediğine en yakın desteklenen düzey; desteklenmiyorsa None."""
    aday = [d for d in SIRA[1:] if d in s.dusunme]
    istenen = SIRA.index(PROFIL_DUZEYI[profil])
    return min(aday, key=lambda d: (abs(SIRA.index(d) - istenen), SIRA.index(d))) if aday else None


def govde(s, veri, profil):
    """Ortak isteği sağlayıcının beklediği biçime getirir (Qwen4 bu yoldan geçmez)."""
    v = dict(veri, model=s.model)
    duzey = dusunme_duzeyi(s, profil)
    v["max_tokens"] = veri["max_tokens"] + min(DUSUNME_PAYI[profil], s.baglam // 4)
    if duzey:
        v.update({"reasoning": {"effort": duzey}} if s.saglayici == "openrouter" else {"reasoning_effort": duzey})
    v.update(ek_alanlar(s))
    return uyum.uygula(s, v)


def ek_alanlar(s):
    """Freefall dahil her isteğe eklenen, sağlayıcıya özgü alanlar."""
    if s.saglayici != "openrouter":
        return {}
    return {"usage": {"include": True}, **({"provider": {"zdr": True, "data_collection": "deny"}} if s.saklamasin else {})}


def basliklar(s, anahtar=None):
    anahtar = anahtar or anahtar_oku(s.anahtar_adi)
    if not anahtar and HAZIR[s.saglayici].anahtar_gerek:
        raise LLMHatasi(f"{s.baslik} anahtarı kayıtlı değil. Model bölümünden anahtarı gir.", "anahtar")
    return KIMLIK[s.kimlik](anahtar) if anahtar else {}


def ekran_istegi(s):
    """Freefall'ın hazırladığı isteği (başlık, gövde) seçilen sunucuya uyarlar."""
    def uyarla(b, v):
        k = next((b[a] for a in b if a.lower() == "authorization"), "")
        if s.kimlik != "bearer" and k:
            b = {a: d for a, d in b.items() if a.lower() != "authorization"} | KIMLIK[s.kimlik](k.removeprefix("Bearer "))
        return b, uyum.uygula(s, dict(v))
    return uyarla


# ---------- hatalar ----------
class LLMHatasi(Exception):
    """kod: ag akis kredi kota sinir sunucu anahtar izin istek baglam yok bellek ('' = sınıflanmamış). `ham`: sunucunun iletisi, gösterilmez."""

    def __init__(self, mesaj="", kod="", ham=""):
        super().__init__(mesaj)
        self.kod, self.ham = kod, ham


# Bu hatalarda Qwen4 devralır. Anahtar, izin, istek ve model adı hataları kullanıcının düzeltmesi gereken hatalardır.
YEDEK_NEDENI = {"ag": "sunucusuna ulaşılamadı", "akis": "bağlantısı koptu", "kredi": "kredisi bitti", "kota": "günlük sınırı doldu", "sinir": "çok yoğundu", "sunucu": "yanıt vermedi"}
BAGLAM_ASIMI = re.compile(r"context.{0,40}(length|window|limit|exceed)|too (long|many tokens)|maximum.{0,30}tokens|exceeds?.{0,40}context|bağlam pencere", re.I)
ADRES = re.compile(r"https?://\S+")  # iletideki yardım bağlantısının sözcükleri neden değildir
KISA = re.compile(r"per.?minute|dakika|\b[TR]PM\b|(?:retry|try again) (?:in|after) \d+(?:\.\d+)?\s*(?:ms|s|sec\w*)\b", re.I)  # beklemek yeter
GUNLUK = re.compile(r"daily|per.?day|\b[TR]PD\b|günlük", re.I)
GECICI = re.compile(r"retry (in|after)|rate.?limit|per.?minute", re.I)  # Gemini dakika sınırında da "quota" ve "billing" yazar
ANAHTAR_REDDI = re.compile(  # bazıları 401 yerine 400 ya da 403 döner. Araç şemasındaki "api_key" alanı ya da "beklenmeyen anahtar" bununla ilgili değildir
    r"(?:incorrect|invalid|expired|missing|wrong) (?:(?:api|access|auth\w*)[ -]?key|credentials?)|(?:api|access)[ -]key\b[^.]{0,20}\b(?:invalid|not valid|incorrect|expired|missing)"
    r"|geçersiz (?:api )?anahtar|api anahtar\w*[^.]{0,20}(?:geçersiz|hatalı|eksik)", re.I)
KREDI = re.compile(r"credit|\bbalance\b|quota|key limit|\bspend|billing|kredi|bakiye", re.I)
KREDI_BITTI = re.compile(  # 400 ve 401 başka nedenlerle de gelir; yalnız açık ifade kredi sayılır
    r"(?:insufficient|not enough|no) (?:account )?(?:credits?|balance|funds|quota)\b|\b(?:credits?|balance)\b[^.]{0,20}(?:too low|insufficient|exhausted|depleted)"
    r"|yetersiz (?:bakiye|kredi)|(?:bakiye|kredi)\w*[^.]{0,20}(?:yetersiz|bitti|tükendi)", re.I)


def _ileti(x):
    """Hata gövdesinin açıklaması. Bazı sunucular isteği de geri yazar (`input`): kullanıcının metni açıklama değildir."""
    x = x[0] if isinstance(x, list) and x else x
    x = (x.get("error") or x.get("message") or x.get("detail") or "") if isinstance(x, dict) else x
    if isinstance(x, list):
        return "; ".join(" ".join([*(k for k in d.get("loc") or () if isinstance(k, str)), str(d.get("msg") or "")]) for d in x[:3] if isinstance(d, dict))
    if isinstance(x, dict):
        return " ".join(k for k in (x.get("message"), x.get("code") or x.get("type")) if k and isinstance(k, str))
    return str(x)


def hata_metni(ham, basliklar_=None):
    """Hata gövdesindeki ileti ve kod. Kod da gerekir: iletinin dili sağlayıcıya göre değişir. Kullanılan anahtar metinden çıkarılır."""
    try:
        ham = _ileti(json.loads(ham))
    except Exception:
        ham = "" if re.match(r"\s*<", ham) else ham  # web sayfası açıklama değildir
    for k in (basliklar_ or {}).values():
        ham = ham.replace(k.removeprefix("Bearer "), "[anahtar]")
    return ham[:2000]


def _aciklama(metin):
    """Sunucunun kendi sözleri; kullanıcıya olduğu gibi gösterilebilecek kadar kısa ve sırsız."""
    from .hafiza import gizli_mi
    metin = re.sub(r"\s+", " ", metin).strip()
    return "" if gizli_mi(metin) else metin[:200]


def ag_hatasi(s):
    ek = "İnternet bağlantını kontrol et." if s.disari else "Uygulamasının açık olduğundan emin ol."
    return LLMHatasi(f"{s.baslik} sunucusuna ulaşılamadı. {ek}", "ag")


def akis_hatasi(s):
    return LLMHatasi(f"{s.baslik} bağlantısı yanıtın ortasında koptu.", "akis")


def hata(s, durum, metin=""):
    """HTTP durumunu kullanıcının anlayacağı tek hataya çevirir. `metin`: hata_metni çıktısı."""
    ham, ad = str(metin or ""), s.baslik
    metin = ADRES.sub("", ham)

    def h(mesaj, kod):
        return LLMHatasi(mesaj, kod, ham)
    if durum == 413 and KISA.search(metin):
        return h(f"{ad} hesabının dakikalık token sınırı bu isteğe yetmiyor. Hesabını yükselt ya da Model bölümünden başka model seç.", "kota")
    if durum == 429 and GUNLUK.search(metin) and not KISA.search(metin):
        return h(f"{ad} günlük sınırın doldu. Yenilenene kadar Model bölümünden başka model seçebilirsin.", "kota")
    if durum == 402 or durum in (400, 401) and KREDI_BITTI.search(metin) or (durum in (403, 429) and KREDI.search(metin) and not (durum == 429 and (GECICI.search(metin) or KISA.search(metin)))):
        return h(f"{ad} kredin bitti. Kredi ekle ya da Model bölümünden başka model seç.", "kredi")
    if durum == 403 and len(metin.split()) > 3 and not ANAHTAR_REDDI.search(metin) and (neden := _aciklama(metin)):  # anahtar doğru, sunucu başka bir nedenle izin vermiyor
        return h(f"{ad} bu isteğe izin vermedi: {neden} — Sağlayıcının sitesinde hesabını, kullanım şartlarını ve anahtarın yetkilerini denetle.", "izin")
    if durum in (401, 403) or durum == 400 and ANAHTAR_REDDI.search(metin):
        return h(f"{ad} anahtarı geçersiz ya da yetkisiz. Model bölümünden anahtarı yenile.", "anahtar")
    if durum == 404 and s.saglayici == "openrouter":
        return h(f"{s.model} şu an {ad} üzerinde yok ya da veri saklama ayarına uyan bir şirket sunmuyor. Model bölümünden başka model seç.", "yok")
    if durum in (404, 405):
        return h(f"{ad} bu modeli ya da adresi bulamadı. Model adını{' ve adresi' if s.saglayici == 'ozel' else ''} denetle.", "yok")
    if durum == 413 or (durum in (400, 422) and BAGLAM_ASIMI.search(metin)):
        return h("Konuşma bu modelin bağlamına sığmadı.", "baglam")
    if durum == 429:
        return h(f"{ad} şu an çok yoğun. Biraz sonra yeniden dene.", "sinir")
    if durum == 408 or durum >= 500:
        return h(f"{ad} şu an yanıt vermiyor ({durum}).", "sunucu")
    return h(f"{ad} isteği kabul etmedi ({durum}). {_aciklama(metin)}".strip(), "istek")


# ---------- bağlantı durumu ----------
_son = {"ad": "", "kod": "", "an": 0.0}  # son gerçek isteğin sonucu; durum göstermek için ayrıca istek gönderilmez


def baglanti_yaz(s, kod=""):
    _son.update(ad=s.anahtar_adi, kod=kod, an=time.time())


def baglanti(s):
    """hazir | anahtar | kredi | internet | kapali"""
    if not s.bulut:
        return "hazir"
    kod = _son["kod"] if _son["ad"] == s.anahtar_adi else ""
    if kod == "anahtar" or (HAZIR[s.saglayici].anahtar_gerek and not anahtar_oku(s.anahtar_adi)):
        return "anahtar"
    if kod == "kredi":
        return "kredi"
    if kod in ("ag", "akis") and time.time() - _son["an"] < 120:
        return "internet" if s.disari else "kapali"
    return "hazir"


# ---------- model listesi ----------
# Yalnız kimlik döndüren listeler için resmi belgeden doğrulanmış bilgiler (23.12.2026).
BILINEN = {"deepseek-flash": dict(arac=True, goruntu=True, baglam=1_000_000, dusunme=["low", "high", "max"]),
           "deepseek-v4-pro": dict(arac=True, goruntu=False, baglam=1_000_000, dusunme=["low", "high", "max"])}


def _al(s, yol, basliklar_, tek=False):
    import httpx
    try:
        r = httpx.get(s.adres + yol, headers=basliklar_, timeout=20, trust_env=False)
        if r.status_code != 200:
            raise hata(s, r.status_code, hata_metni(r.text, basliklar_))
        x = r.json()
        if tek:
            return dict(x)
        return [x for x in (x["data"] if isinstance(x, dict) else x) if isinstance(x, dict) and isinstance(x.get("id") or x.get("model_id"), str)]
    except httpx.HTTPError as e:
        raise ag_hatasi(s) from e
    except (ValueError, KeyError, TypeError, RecursionError):
        raise LLMHatasi(f"{s.baslik} model listesini beklenen biçimde vermedi.", "sunucu") from None


def tani(s, anahtar=None):
    """Tanınmayan sunucunun çalışan yolunu ve kimlik başlığını bulur. Dönüş: (seçim, ham liste ya da None, listenin verilmeme nedeni).

    Anahtar yalnız kullanıcının yazdığı sunucuya gider; yönlendirme izlenmez."""
    yollar, bulunan, neden = adaylar(s.adres), None, None
    anahtarli = bool(anahtar or anahtar_oku(s.anahtar_adi))
    for adres in yollar:
        for kimlik in KIMLIK if anahtarli else ("bearer",):
            d = replace(s, adres=adres, kimlik=kimlik)
            try:
                return d, _al(d, "/models", basliklar(d, anahtar)), None
            except LLMHatasi as e:
                if e.kod == "ag":
                    raise
                if e.kod in ("anahtar", "izin", "kredi", "kota", "sinir") and (
                    not bulunan or (neden and neden.kod == "anahtar" and e.kod in ("izin", "kredi", "kota", "sinir"))
                ):  # yol doğru, liste verilmedi: asıl neden budur
                    bulunan, neden = d, e
                neden = neden or e
                if e.kod != "anahtar":
                    break
    return bulunan or replace(s, adres=yollar[0]), None, neden


def liste(s, anahtar=None):
    """Adresi bilinen sunucunun sohbet modelleri."""
    if s.saglayici == "openrouter":  # liste herkese açıktır; veri saklamayan şirketler ayrı listededir
        zdr = {}
        for x in _al(s, "/endpoints/zdr", {}):
            zdr.setdefault(x.get("model_id"), []).append(uyum.kart({**x, "id": ""})["cikti"] or 0)
        kartlar = [uyum.kart(x) for x in _al(s, "/models", {}) if uyum.sohbet_mi(x)]
        # Listedeki çıktı sınırı en ucuz şirketindir; OpenRouter uzun yanıtı onu karşılayan şirkete yönlendirir.
        return [dict(k, saklamasiz=k["id"] in zdr, cikti=max(k["cikti"] or 0, *zdr.get(k["id"], [0])) or None) for k in kartlar]
    return _kartlar(s, _al(s, "/models", basliklar(s, anahtar)))


def _kartlar(s, ham):
    bilinen = BILINEN if s.saglayici == "deepseek" else {}
    return [{**uyum.kart(x), **bilinen.get(x["id"], {})} for x in ham if x.get("id") and uyum.sohbet_mi(x)]


def model_bilgisi(s, anahtar=None):
    """Listede olmayan ayrıntıyı bazı sunucular tek modelin kartında verir. Hiç bilgi yoksa boş sözlük."""
    from urllib.parse import quote
    b = next((m for m in liste(s, anahtar) if m["id"] == s.model), {})
    if b.get("baglam") and (b["dusunme"] or b["arac"] is not None) or s.saglayici == "openrouter":
        return b
    try:
        k = uyum.kart(dict(_al(s, "/models/" + quote(s.model, safe="/"), basliklar(s, anahtar), tek=True), id=s.model))
    except LLMHatasi:
        return b
    return {**k, **{a: v for a, v in b.items() if v not in (None, [])}}


def modeller(ad, adres="", anahtar=None):
    """Model sayfasının listesi. Sağlayıcının bildirmediği bilgi None kalır; onu Dene öğrenir."""
    if ad == "yerel":
        return [dict(uyum.kart({"id": ayar.MODEL, "name": "Qwen4", "context_length": 32768}), arac=True, goruntu=True)]
    if anahtar:
        anahtar_sahibi_denetle(ad, anahtar)
    if ad != "ozel":
        return liste(Secim(ad, "", HAZIR[ad].adres), anahtar)
    s, ham, neden = tani(Secim(ad, "", adaylar(adres)[0]), anahtar)
    if ham is None:
        raise neden
    return _kartlar(s, ham)
