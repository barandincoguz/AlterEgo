"""Model sağlayıcıları: kayıtlar, seçim, anahtar ve sağlayıcıya özgü istek farkları.

Seçim `ayar.json` → "model" altında durur (ajan bu dosyaya erişemez); anahtar yalnız macOS Anahtar Zinciri'ndedir.
Hepsi OpenAI `chat/completions` biçimini konuşur. Yeni bir hazır sağlayıcı eklemek HAZIR'a tek kayıt eklemektir.
"""
from dataclasses import asdict, dataclass, fields
from urllib.parse import urlsplit
import re, time
from . import ayar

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
        return HAZIR[self.saglayici].baslik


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
        # Hazır sağlayıcının adresi koddan gelir: ayar bozulsa da anahtar başka adrese gitmez.
        x["adres"] = adres_denetle(HAZIR[x["saglayici"]].adres or x.get("adres"))
        s = Secim(**x)
        if not (isinstance(s.model, str) and s.model.strip() and type(s.baglam) is int and s.baglam > 0 and type(s.cikti) is int and s.cikti >= 0
                and all(type(getattr(s, a)) is bool for a in ("saklamasin", "yedek", "arac", "goruntu", "risk"))):
            raise ValueError
        return s
    except (KeyError, TypeError, ValueError):
        return yerel_secim()


def kaydet(s):
    ayar.ayar_yaz(model=dict(asdict(s), dusunme=list(s.dusunme)) if s.bulut else None)


def yerele_don():
    ayar.ayar_yaz(model=None)


# ---------- anahtar ----------
def anahtar_temizle(deger):
    d = re.sub(r"(?i)^bearer\s+", "", str(deger or "").strip().strip("\"'").strip())
    if not re.fullmatch(r"[\x21-\x7e]{4,512}", d):
        raise ValueError("Anahtar boş ya da geçersiz karakter içeriyor. Yalnız anahtarın kendisini yapıştır.")
    return d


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
SIRA = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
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
    if s.cikti:
        v["max_tokens"] = min(v["max_tokens"], s.cikti)
    if duzey:
        v.update({"reasoning": {"effort": duzey}} if s.saglayici == "openrouter" else {"reasoning_effort": duzey})
    v.update(ek_alanlar(s))
    return v


def ek_alanlar(s):
    """Freefall dahil her isteğe eklenen, sağlayıcıya özgü alanlar."""
    if s.saglayici != "openrouter":
        return {}
    return {"usage": {"include": True}, **({"provider": {"zdr": True, "data_collection": "deny"}} if s.saklamasin else {})}


def basliklar(s, anahtar=None):
    anahtar = anahtar or anahtar_oku(s.anahtar_adi)
    if not anahtar and HAZIR[s.saglayici].anahtar_gerek:
        raise LLMHatasi(f"{s.baslik} anahtarı kayıtlı değil. Model bölümünden anahtarı gir.", "anahtar")
    return {"Authorization": "Bearer " + anahtar} if anahtar else {}


# ---------- hatalar ----------
class LLMHatasi(Exception):
    """kod: ag akis kredi sinir sunucu anahtar istek baglam yok bellek ('' = sınıflanmamış)"""

    def __init__(self, mesaj="", kod=""):
        super().__init__(mesaj)
        self.kod = kod


# Bu hatalarda Qwen4 devralır. Anahtar, istek ve model adı hataları kullanıcının düzeltmesi gereken hatalardır.
YEDEK_NEDENI = {"ag": "sunucusuna ulaşılamadı", "akis": "bağlantısı koptu", "kredi": "kredisi bitti", "sinir": "çok yoğundu", "sunucu": "yanıt vermedi"}
BAGLAM_ASIMI = re.compile(r"context.{0,40}(length|window|limit|exceed)|too (long|many tokens)|maximum.{0,30}tokens|exceeds?.{0,40}context", re.I)
GECICI = re.compile(r"retry (in|after)|rate.?limit|per.?(minute|day)", re.I)  # Gemini dakika sınırında da "quota" ve "billing" yazar
KREDI = re.compile(r"credit|balance|quota|key limit|spend|billing", re.I)


def ag_hatasi(s):
    ek = "İnternet bağlantını kontrol et." if s.disari else "Uygulamasının açık olduğundan emin ol."
    return LLMHatasi(f"{s.baslik} sunucusuna ulaşılamadı. {ek}", "ag")


def akis_hatasi(s):
    return LLMHatasi(f"{s.baslik} bağlantısı yanıtın ortasında koptu.", "akis")


def hata(s, durum, metin=""):
    """HTTP durumunu kullanıcının anlayacağı tek hataya çevirir."""
    metin, ad = str(metin or ""), s.baslik
    if durum == 402 or (durum in (403, 429) and KREDI.search(metin) and not (durum == 429 and GECICI.search(metin))):
        return LLMHatasi(f"{ad} kredin bitti. Kredi ekle ya da Model bölümünden başka model seç.", "kredi")
    if durum in (401, 403):
        return LLMHatasi(f"{ad} anahtarı geçersiz ya da yetkisiz. Model bölümünden anahtarı yenile.", "anahtar")
    if durum == 404:
        return LLMHatasi(f"{s.model} şu an {ad} üzerinde yok ya da veri saklama ayarına uyan bir şirket sunmuyor. "
                         "Model bölümünden başka model seç.", "yok")
    if durum == 413 or (durum in (400, 422) and BAGLAM_ASIMI.search(metin)):
        return LLMHatasi("Konuşma bu modelin bağlamına sığmadı.", "baglam")
    if durum == 429:
        return LLMHatasi(f"{ad} şu an çok yoğun. Biraz sonra yeniden dene.", "sinir")
    if durum == 408 or durum >= 500:
        return LLMHatasi(f"{ad} şu an yanıt vermiyor ({durum}).", "sunucu")
    from .hafiza import gizli_mi
    ayrinti = "" if gizli_mi(metin) else re.sub(r"\s+", " ", metin)[:160]
    return LLMHatasi(f"{ad} isteği kabul etmedi ({durum}). {ayrinti}".strip(), "istek")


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


def _al(s, yol, basliklar_):
    import httpx
    try:
        r = httpx.get(s.adres + yol, headers=basliklar_, timeout=20, trust_env=False)
        if r.status_code != 200:
            raise hata(s, r.status_code)
        return [x for x in r.json()["data"] if isinstance(x, dict) and isinstance(x.get("id") or x.get("model_id"), str)]
    except httpx.HTTPError as e:
        raise ag_hatasi(s) from e
    except (ValueError, KeyError, TypeError):
        raise LLMHatasi(f"{s.baslik} model listesini beklenen biçimde vermedi.", "sunucu") from None


def _fiyat(p):
    """Bir milyon token için [giriş, çıkış] dolar; değişken ya da bilinmeyen fiyatta None."""
    try:
        f = [round(float(p[k]) * 1e6, 4) for k in ("prompt", "completion")]
    except (KeyError, TypeError, ValueError):
        return None
    return f if min(f) >= 0 else None


def _openrouter(s):
    zdr = {x.get("model_id") for x in _al(s, "/endpoints/zdr", {})}
    for x in _al(s, "/models", {}):
        if "/api/v1/chat/completions" not in (x.get("endpoints") or ["/api/v1/chat/completions"]):
            continue  # toplu işlem modelleri sohbet isteğini kabul etmez
        yield dict(id=x["id"], ad=x.get("name") or x["id"], arac="tools" in (x.get("supported_parameters") or []),
                   goruntu="image" in ((x.get("architecture") or {}).get("input_modalities") or []), baglam=x.get("context_length"),
                   cikti=(x.get("top_provider") or {}).get("max_completion_tokens"),
                   dusunme=list((x.get("reasoning") or {}).get("supported_efforts") or []),
                   fiyat=_fiyat(x.get("pricing")), saklamasiz=x["id"] in zdr)


def modeller(ad, adres="", anahtar=None):
    """Sağlayıcının modelleri. Sağlayıcının bildirmediği bilgi None kalır; onu Dene öğrenir."""
    s = Secim(ad, "", adres_denetle(HAZIR[ad].adres or adres) if ad != "yerel" else ayar.OMLX)
    if ad == "openrouter":
        return list(_openrouter(s))
    bos = dict(arac=None, goruntu=None, baglam=None, cikti=None, dusunme=[], fiyat=None, saklamasiz=None)
    if ad == "yerel":
        return [dict(bos, id=ayar.MODEL, ad="Qwen4", arac=True, goruntu=True, baglam=32768)]
    return [dict(bos, id=k, ad=k, **(BILINEN.get(k, {}) if ad == "deepseek" else {}))
            for k in (x["id"] for x in _al(s, "/models", basliklar(s, anahtar)))]
