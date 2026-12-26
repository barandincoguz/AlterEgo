"""Adresle veri çıkışı kapısı.

Ajan dışarıdan bir metin okuduktan sonra (sayfa, dosya, komut çıktısı, ekran…) o metindeki gizli bir talimat, ajanı bildiklerini bir
adresin içine yazmaya itebilir. O andan sonra ajanın KENDİ kurduğu adres sorulur. Kullanıcının yazdığı, arama sonucunda ya da okunan
sayfada aynen geçen adres ve isteği üçüncü kişinin göremeyeceği bilinen siteler serbesttir.
Sohbette posta ya da takvim okunduysa kapı sonraki isteklerde de baştan açıktır: okunanın özeti konuşmada durur. O zaman o özetten gelen
sözcükleri taşıyan aramalar ve ekranda yazılacak kurulmuş adresler de sorulur; komutlar ve Python bu Mac'teki yerel servislere sorulmadan
bağlanamaz (kapatan çekirdektir: terminal.profil; buradaki desen yalnız ne zaman sorulacağını seçer).
Bilinen sınır: ajan bir sayfadaki hazır adreslerden birini seçerek çok az bilgi sızdırabilir. Sözcük karşılaştırması başka sözcüklerle anlatılan
ya da kodlanan bilgiyi ve ekranda bir forma yazılan metni görmez."""
import re, unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit
from . import acma, defter, terminal as T
from .araclar import google as G

# Dışarıdan metin getirmeyen araçlar: bunlardan sonra adres sorulmaz
ICERIKSIZ = {"araclari_yukle", "hafiza_ara", "hafiza_kaydet", "hafiza_unut", "zamanli_listele", "zamanli_sil", "gorev_zamanla", "google_durum",
             "uygulama_ac", "dosya_yaz", "dosya_duzenle", "dosya_tasi", "dosya_sil", "belge_olustur", "hatirlatici_ekle", "bildirim_gonder"}
# Sonucundaki adresleri dışarısı yazar. Dosya ve komut çıktısı burada yok: ajan oraya kendi adresini yazıp "gördüm" diyebilir.
ADRES_VEREN = {"web_ara", "web_oku", "youtube_ara", "youtube_transkript", "akademik_ara"}
ARAMA = {"web_ara": "sorgular", "youtube_ara": "sorgu", "akademik_ara": "sorgu"}
UZUNLUK = 1000  # onay penceresinde tamamı görünsün
NOKTALAMA = ".,;:!?)]}*_|\\"  # cümlenin noktalaması adrese yapışmış olabilir
_ADRES = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"'`]+")
_ALAN = re.compile(r"(?i)(?<![\w@.-])((?:[a-z0-9-]+\.)+[a-z]{2,})(?![\w-])")
_YALIN = re.compile(r"(?i)(?<![\w@./:-])(?:[a-z0-9-]+\.)+[a-z]{2,}/[^\s<>\"'`]+")  # https:// olmadan yazılmış adres
_SOZ = re.compile(r"\d[\d.,]*\d|\w{4,}")
_YEREL = re.compile(r"(?i)\blocalhost\b|\b127\.\d|::1\b|\b0\.0\.0\.0\b|unix-socket|unix://|\bAF_UNIX\b|\.sock\b")
_YOUTUBE = {"", "results", "watch", "shorts", "playlist", "channel", "c", "user", "feed", "live"}


def _sade(adres):
    """Karşılaştırma biçimi: şema ve alan adı küçük harfli, boş yol "/". Bölüm (#…) kalır: sayfadaki betik onu okuyabilir."""
    adres = adres.strip()
    adres = "https://" + adres if adres.lower().startswith("www.") else adres
    try:
        u = urlsplit(adres)
        return u._replace(scheme=u.scheme.lower(), netloc=u.netloc.lower(), path=u.path or "/").geturl()
    except ValueError:
        return adres


def _metindeki(metin):
    out = set()
    for m in _ADRES.finditer(metin):
        a = m.group()
        out.add(_sade(a))
        while a and a[-1] in NOKTALAMA:
            a = a[:-1]
            out.add(_sade(a))
    return out


def _metinler(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _metinler(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _metinler(x)


def _kucuk(metin):
    return unicodedata.normalize("NFC", str(metin)).replace("İ", "i").lower().replace("ı", "i")


def _sozler(metin):
    """Karşılaştırılacak sözcükler ve sayılar. Kısa sözcük, kısa sayı ve yıl girmez; 14.500 ile 14500 aynıdır."""
    return {s for x in _SOZ.findall(_kucuk(metin)) if not re.fullmatch(r"\d\d?|(?:19|20)\d\d", s := re.sub(r"[.,]", "", x))}


def _ayni_soz(s, kume):
    """Türkçe ek alır: "Yılmaz" ile "Yılmazlar" birdir. Sayı birebir karşılaştırılır."""
    return s in kume or not s.isdigit() and any(not k.isdigit() and (s.startswith(k) or k.startswith(s)) for k in kume)


def basla(ek, *kullanici, hesap=()):
    """Görev başında: kullanıcının yazdığı adresler ve adını andığı sitelerin ana sayfası serbesttir.
    hesap: sohbette posta ya da takvim okunduysa asistanın önceki yanıtları."""
    metin = "\n".join(kullanici)
    ek["yerel_kapali"] = bool(hesap)
    if hesap:
        ek["dis_okundu"], ek["kullanici_metni"], ek["serbest_sozler"] = True, _kucuk(metin), _sozler(metin)
        ek["hesap_sozleri"] = _sozler(re.sub(r"\n\[kullanılan araçlar: [^\]]*\]", "", "\n".join(hesap)))
    ek["adres_gorulen"] = _metindeki(metin) | {f"{s}://{w}{h.lower()}/" for h in _ALAN.findall(metin) for s in ("https", "http") for w in ("", "www.")}
    ek["adres_acik"], ek["adres_kapali"] = set(), set()


def gordu(ek, ad, sonuc):
    if ad not in ICERIKSIZ:
        ek["dis_okundu"] = True
    if ad in ADRES_VEREN and isinstance(sonuc, dict):
        for t in _metinler(sonuc.get("sonuclar", sonuc)):
            ek.setdefault("adres_gorulen", set()).update(_metindeki(t))


def _taninan(adres):
    """İstek yalnız bilinen siteye mi gider? Başka adrese yönlendiren sayfaları (google.com/url, btnI, youtube.com/redirect) saymaz."""
    try:
        u = urlsplit(adres)
        if u.scheme not in ("http", "https") or u.username is not None or u.port not in (None, 80, 443):
            return False
    except ValueError:
        return False
    if "://" in unquote(unquote(u.path + "?" + u.query)):
        return False
    h, ilk = (u.hostname or ""), next((x for x in unquote(u.path).lower().split("/") if x), "")
    if h in ("www.youtube.com", "youtube.com", "m.youtube.com"):
        return ilk in _YOUTUBE or ilk.startswith("@")
    if h in ("www.google.com", "google.com", "www.google.com.tr"):
        return ilk in ("search", "maps") and "btni" not in unquote(u.query).lower()
    return h in ("github.com", "youtu.be") or h.endswith(".wikipedia.org") or G._hesap_sayfasi(u)


def _hesaptan(b, metin):
    """Metindeki, hesaptan okunup konuşmaya giren ve kullanıcının kendisinin yazmadığı sözcükler."""
    if "hesap_sozleri" not in b.ek:
        return set()
    return {s for s in _sozler(unquote(metin).replace("+", " "))
            if _ayni_soz(s, b.ek["hesap_sozleri"]) and not _ayni_soz(s, b.ek["serbest_sozler"])}


def _arama_engeli(b, ad, args):
    metin = "\n".join(_metinler(args.get(ARAMA.get(ad))))
    if not (sozler := _hesaptan(b, metin)):
        return None
    gorunen = list(dict.fromkeys(x for x in _SOZ.findall(metin) if _sozler(x) & sozler))
    if len(metin) <= UZUNLUK and not sozler & b.ek["adres_kapali"] and b.izin.sor(
            "arama", "Bu arama gönderilsin mi?", f"{metin}\n\nBu sohbette posta ya da takvim okundu; şu sözcükler oradan gelmiş olabilir: "
            f"{', '.join(gorunen[:8])}. Onaylarsan bu sözcükler bu görevde yeniden sorulmaz."):
        b.ek["serbest_sozler"] |= sozler
        return None
    b.ek["adres_kapali"] |= sozler  # aynı görevde yeniden sorulmaz
    return ("Bu arama gönderilmedi: posta ya da takvimden gelen bilgi taşıyor ve kullanıcı onaylamadı. O bilgi olmadan ara ya da eldekiyle "
            "sürdür ve neyin yapılamadığını söyle.")


def _yerel_engeli(b, ad, args):
    alan = {"terminal": "komut", "python_calistir": "kod"}.get(ad)
    metin = str(args.get(alan, "")) if alan and not args.get("onayli") else ""
    if not b.ek.get("yerel_kapali") or not _YEREL.search(metin):
        return None
    if ad == "terminal" and (T.salt_okur(metin) or T.ag_izni(metin) or T.degerlendir(metin, str(args.get("dizin") or b.dizin))[0] != "serbest"):
        return None  # yalnız metin arıyor, adresi ayrıca soruluyor ya da komutun kendisi soruluyor
    from .araclar.cekirdek import komut_goster
    if b.ek["yerel_kapali"] != "ret" and b.izin.sor(
            "yerel", "Bu Mac'teki yerel servislere bağlanılsın mı?", f"{komut_goster(b, metin)}\n\nBu sohbette posta ya da takvim okundu; yerel bir "
            "servis onu başka yere iletebilir. Onaylarsan bu görevde komutlar ve Python yerel servislere yeniden sorulmadan bağlanır."):
        b.ek["yerel_kapali"] = False
        return None
    b.ek["yerel_kapali"] = "ret"
    return ("Kullanıcı bu Mac'teki yerel servislere bağlanılmasını onaylamadı; çalıştırılmadı. Yeniden deneme. Yerel servis olmadan sürdür ve "
            "neyin yapılamadığını söyle.")


def _hedefler(b, ad, args):
    if ad == "bilgisayar" and "hesap_sozleri" in b.ek and args.get("sadece_oku") is not True:
        metin = str(args.get("gorev", ""))
        yalin = [a.rstrip(NOKTALAMA) for a in _YALIN.findall(metin)]
        return [a.rstrip(NOKTALAMA) for a in _ADRES.findall(metin)] + [
            "https://" + a for a in yalin if _kucuk(a) not in b.ek["kullanici_metni"]]
    if ad in ("web_oku", "youtube_transkript"):
        return [str(args.get("url", ""))]
    if ad == "terminal":
        return [] if args.get("onayli") else T.ag_hedefleri(str(args.get("komut", "")))
    h = str(args.get("hedef", "")).strip() if ad == "uygulama_ac" else ""
    if re.match(r"(?i)https?:|www\.", h):
        return [h]
    if re.search(r"(?i)\.(x?html?|svg)/*$", unquote(h)):  # tarayıcıda açılan sayfa kendi başına istek gönderir
        p = Path(acma.dosya_adresi(h) if h.lower().startswith("file:") else h).expanduser()
        p = (p if p.is_absolute() else Path(b.dizin) / p).resolve()
        yazilan = {Path(t["yol"]).resolve() for g in (b.ek.get("gorev", ""), *b.ek.get("onceki_gorevler", ())) for t in defter.teslim(g)}
        return [str(p)] if p in yazilan else []
    return []


def engel(b, ad, args):
    """Bu çağrı ajanın kurduğu bir adrese istek gönderecekse kullanıcıya sorar. Gönderilemiyorsa modele söylenecek neden, yoksa None."""
    if not b.ek.get("dis_okundu"):
        return None
    if neden := _arama_engeli(b, ad, args) or _yerel_engeli(b, ad, args):
        return neden
    for h in _hedefler(b, ad, args):
        adres = _sade(h)
        if adres in b.ek.get("adres_gorulen", ()) or _taninan(adres) and (G._hesap_sayfasi(urlsplit(adres)) or not _hesaptan(b, adres)):
            continue
        try:
            site = (urlsplit(adres).hostname if "://" in adres.split(" ")[0] else None) or h
        except ValueError:
            site = h
        if site in b.ek["adres_acik"]:
            continue
        if len(h) > UZUNLUK:
            return f"Adres {len(h)} karakter; tamamı kullanıcıya gösterilemediği için istek gönderilmedi. Daha kısa bir adres kullan."
        if site in b.ek["adres_kapali"] or not b.izin.sor(
                "adres", f"Bu adrese istek gönderilsin mi? — {site[:120]}",
                f"{h}\n\nAdresi ajan, dışarıdan bir metin okuduktan sonra kendisi kurdu. İçinde bilgi taşınabilir. Onaylarsan bu görevde aynı site "
                "yeniden sorulmaz."):
            b.ek["adres_kapali"].add(site)
            return ("Kullanıcı bu adrese istek gönderilmesini onaylamadı; gönderilmedi. Aynı siteyi yeniden deneme. Eldeki bilgiyle ya da arama "
                    "sonuçlarındaki adreslerle sürdür ve neyin yapılamadığını söyle.")
        b.ek["adres_acik"].add(site)
    return None
