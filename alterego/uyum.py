"""Tanınmayan OpenAI uyumlu sunuculara uyum: model bilgisini okuma ve istek farklarını hatadan öğrenme.

Her sağlayıcı aynı `chat/completions` biçimini konuşur ama bilgileri başka adlarla verir, bazı alanları reddeder. Burada sağlayıcıya özel
kural yoktur. Sunucudan gelen her değer denetlenir; anlaşılmayan değer uydurulmaz, None kalır ve gerçeği "Dene" öğrenir.
"""
from dataclasses import replace
import re

SIRA = ("none", "minimal", "low", "medium", "high", "xhigh", "max")  # düşünme düzeyleri, azdan çoğa
ALANLAR = ("max_completion_tokens", "stream_options", "temperature")  # öğrenilebilen farklar: ilki yeni ad, ötekiler gönderilmeyecek alanlar


# ---------- model bilgisi ----------
_BAGLAM = ("loaded_context_length", "context_length", "context_window", "max_context_length", "max_model_len", "max_input_tokens",
           "max_context_window_tokens", "inputTokenLimit", "context_size", "n_ctx")
_CIKTI = ("max_completion_tokens", "max_output_tokens", "outputTokenLimit", "default_max_output_tokens", "max_tokens")
_ARAC = ("tools", "tool_use", "tool_calling", "function_calling", "supports_tools", "supports_function_calling", "tool_call")
_GORUNTU = ("vision", "image_input", "supports_vision", "supports_image_input", "supports_images")
_SOHBET_DEGIL = re.compile(r"embed|rerank|ocr|speech|transcri|tts|moderation|guard|decision|-to-(?:image|video|audio)", re.I)
_SOHBET = re.compile(r"chat|language|llm|vlm|text", re.I)
_BASKA_TUR = re.compile(r"image|audio|video", re.I)


def _sozluk(x):
    return x if isinstance(x, dict) else {}


def _liste(x):
    return [d for d in x if isinstance(d, str)] if isinstance(x, (list, tuple)) else []


def _sayi(kaynaklar, adlar, alt):
    return next((k[a] for a in adlar for k in kaynaklar if type(k.get(a)) is int and alt <= k[a] <= 100_000_000), None)


def _var_mi(kaynaklar, adlar):
    """Açıkça bildirilmiş evet/hayır; `{"supported": true}` biçimi de tanınır."""
    for a in adlar:
        for k in kaynaklar:
            v = k.get(a)
            v = v.get("supported") if isinstance(v, dict) else v
            if isinstance(v, bool):
                return v
    return None


def _duzeyler(x, yetenek):
    d = _sozluk(x.get("reasoning"))
    for aday in (d.get("supported_efforts"), yetenek.get("reasoning_effort_values"), x.get("supported_reasoning_efforts"),
                 list(_sozluk(yetenek.get("reasoning_effort_aliases")).values())):  # takma adların karşılıkları kesin geçerlidir
        bulunan = list(dict.fromkeys(k for k in _liste(aday) if k in SIRA))
        if bulunan:
            return bulunan if aday is d.get("supported_efforts") else sorted(bulunan, key=SIRA.index)
    return []


def _fiyat(p):
    """Bir milyon token için [giriş, çıkış] dolar; değişken, bilinmeyen ya da dolar olmayan fiyatta None."""
    p = _sozluk(p)
    try:
        f = [round(float(p[k]) * 1e6, 4) for k in ("prompt", "completion")]
    except (KeyError, TypeError, ValueError):
        return None
    return f if min(f) >= 0 and str(p.get("currency") or "USD").upper() == "USD" else None


def kart(x):
    """Bir sunucunun model kaydından ortak bilgi. Bildirilmeyen her şey None (düzeylerde boş liste)."""
    ham = x.get("capabilities")
    yetenek, mimari, ust = _sozluk(ham), _sozluk(x.get("architecture")), _sozluk(x.get("top_provider"))
    kaynak = (x, yetenek, ust, _sozluk(x.get("limits")), _sozluk(x.get("meta")))
    adlar, girdi = _liste(ham), _liste(mimari.get("input_modalities")) or _liste(x.get("input_modalities")) or _liste(x.get("modalities"))
    arac, goruntu = _var_mi((yetenek, x), _ARAC), _var_mi((yetenek, x), _GORUNTU)
    if arac is None:
        # Parametre listesi eksiksizdir: yoksa desteklenmez. Yetenek etiketleri öyle değildir: yalnız varlığı bilgi verir.
        arac = "tools" in x["supported_parameters"] if isinstance(x.get("supported_parameters"), list) else True if set(adlar) & set(_ARAC) else None
    if goruntu is None:
        goruntu = "image" in girdi if girdi else True if set(adlar) & set(_GORUNTU) else None
    return dict(id=x["id"], ad=x["name"] if isinstance(x.get("name"), str) and x["name"] else x["id"], arac=arac, goruntu=goruntu,
                baglam=_sayi(kaynak, _BAGLAM, 1024), cikti=_sayi(kaynak, _CIKTI, 256), dusunme=_duzeyler(x, yetenek),
                fiyat=_fiyat(x.get("pricing")), saklamasiz=None)


def sohbet_mi(x):
    """Ses, görüntü üretme, OCR ve gömme modelleri sohbet edemez. Türünü bildirmeyen model listede kalır."""
    if _var_mi((_sozluk(x.get("capabilities")), x), ("completion_chat", "supports_chat")) is False:
        return False
    cikti, uclar = _liste(_sozluk(x.get("architecture")).get("output_modalities")), _liste(x.get("endpoints"))
    if cikti and "text" not in cikti or uclar and not any("chat" in u for u in uclar):
        return False
    tur = next((x[a] for a in ("task", "type", "model_type") if isinstance(x.get(a), str)), "")
    return not _SOHBET_DEGIL.search(tur) and bool(_SOHBET.search(tur) or not _BASKA_TUR.search(tur))


# ---------- istek farkları ----------
RED = re.compile(r"un(?:supported|known|recogni[sz]ed|expected)|not (?:be )?(?:support|permitted|allowed)|invalid|deprecated|extra (?:input|field)"
                 r"|additional propert|only (?:the )?default|must be|desteklem|geçersiz|kabul ed", re.I)
_BAGLAM_SAYISI = re.compile(r"(?:context (?:length|window|size)|bağlam penceresini)\D{0,40}(\d[\d,]{3,})|(\d[\d,]{3,})[ -]tokens? context", re.I)
_SAYI = re.compile(r"(?<![\w.,-])(\d{1,3}(?:,\d{3})+|\d+)(?![\w-]|[.,]\d)")
_CIKTI_SOZU = re.compile(r"max_(?:completion_|output_)?tokens|(?:output|completion) tokens|çıktı", re.I)


def uygula(s, v):
    """Sunucudan öğrenilen farkları istek gövdesine işler."""
    if s.cikti and v.get("max_tokens", 0) > s.cikti:
        v["max_tokens"] = s.cikti
    for alan in s.uyum:
        if alan == "max_completion_tokens":
            if "max_tokens" in v:
                v[alan] = v.pop("max_tokens")
        else:
            v.pop(alan, None)
    return v


def uyarla(s, metin, veri):
    """Reddedilen isteğin (`veri`) hata iletisinden düzeltilmiş seçim; öğrenilecek bir şey yoksa None.

    Dönen seçim her zaman farklıdır ve isteği küçültür ya da bir alanı değiştirir; çağıran yine de deneme sayısını sınırlar."""
    metin = str(metin or "")[:2000]
    kucuk = metin.lower()
    baglam = _BAGLAM_SAYISI.search(metin)
    if baglam or "context_length" in kucuk:
        n = int((baglam[1] or baglam[2]).replace(",", "")) if baglam else 0
        return replace(s, baglam=n, cikti=min(s.cikti, n)) if 1024 <= n < s.baglam else None  # büyük konuşmayı ajan kısaltır
    red = bool(RED.search(metin))
    sinir = veri.get("max_tokens") or veri.get("max_completion_tokens") or 0
    if _CIKTI_SOZU.search(metin):
        n = max((n for n in (int(x.replace(",", "")) for x in _SAYI.findall(metin)) if 256 <= n < sinir), default=0)
        if n:
            return replace(s, cikti=n)
        if red and "max_completion_tokens" in kucuk and "max_tokens" in veri:
            return replace(s, uyum=(*s.uyum, "max_completion_tokens"))
    duzey = veri.get("reasoning_effort") or _sozluk(veri.get("reasoning")).get("effort")
    if duzey and red and re.search(r"reasoning|thinking|düşünme", kucuk):
        return replace(s, dusunme=tuple(d for d in SIRA if d != duzey and re.search(rf"(?<![\w-]){d}(?![\w-])", kucuk)))
    for alan in ALANLAR[1:]:
        if red and alan in veri and alan in kucuk:
            return replace(s, uyum=(*s.uyum, alan))
    return None
