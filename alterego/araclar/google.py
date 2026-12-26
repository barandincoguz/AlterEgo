"""Google Workspace MCP. Okuma ve kontrollü yazma için ayrı OAuth seçenekleri."""
import contextlib, json, re, threading, time
from urllib.parse import urlsplit, unquote
from . import arac
from .. import ayar
from ..baglam import AracHatasi
from ..izin import BelirsizSonuc, harici

SERVIS = "AlterEgo"
URUNLER = {
    "gmail": "https://gmailmcp.googleapis.com/mcp/v1",
    "takvim": "https://calendarmcp.googleapis.com/mcp/v1",
}
KAPSAMLAR = ["https://www.googleapis.com/auth/gmail.readonly",
             "https://www.googleapis.com/auth/calendar.events.readonly"]
YAZMA_KAPSAMLARI = ["https://www.googleapis.com/auth/gmail.modify",
                     "https://www.googleapis.com/auth/calendar.events"]
OKUMA_LISTESI = {"gmail": {"get_message", "get_thread", "search_threads", "get_draft", "list_drafts", "list_labels"},
                 "takvim": {"get_event", "list_events", "search_events"}}
YAZMA_LISTESI = {"gmail": {"create_draft", "send_message", "trash_message"},
                  "takvim": {"create_event", "update_event", "delete_event"}}


def _izinli(urun, ad, yazma):
    return ad in OKUMA_LISTESI.get(urun, ()) or (yazma and ad in YAZMA_LISTESI.get(urun, ()))


SERBEST = re.compile(r"^(get|list|search|read|download|suggest|query|find|export|create_draft|update_draft|"
                     r"create_label|label_|unlabel_|update_message_labels|create_file|copy_file|update_doc|"
                     r"append|update_values|batch_update|create_spreadsheet|create_document|get_)")
SOR = re.compile(r"(send|forward|reply|share|delete|trash|spam|respond|remove|permission|publish|invite|move_to)")
SALT_OKUMA = {"get_file_permissions", "list_shared_drives", "get_shared_drive_metadata", "list_file_revisions",
              "list_labels", "list_calendars", "untrash_message", "untrash_thread", "unmark_message_spam",
              "unmark_thread_spam"}
OKUMA = re.compile(r"^(get|list|search|read|download|suggest|query|find|export)")
EPOSTA = re.compile(r"[^@\s\"'<>,;]+@[^@\s\"'<>,;]+\.[A-Za-z]{2,}")
ONCELIKLI = ("to", "cc", "bcc", "recipients", "recipient", "attendees", "emailAddress", "email", "role", "type",
             "calendarId", "sendUpdates", "fileId", "threadId", "messageId", "draftId", "eventId", "subject", "summary",
             "start", "end", "addLabelIds", "removeLabelIds", "labelIds")


def _degerler(v, anahtar=""):
    """İç içe argümanlardaki (anahtar, değer) çiftleri."""
    if isinstance(v, dict):
        for k, x in v.items():
            yield from _degerler(x, k)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _degerler(x, anahtar)
    else:
        yield anahtar, v


def onay_metni(args, n=1300):
    """Önce alıcı/katılımcı/kimlik gibi kritik alanlar, sonra kalanlar (her biri kısaltılmış): uzun bir gövde alıcıyı
    pencerenin dışına itemesin."""
    satir, kalan = [], []
    for k in ONCELIKLI:
        if k in args:
            satir.append(f"{k}: {json.dumps(args[k], ensure_ascii=False)[:300]}")
    for k, v in args.items():
        if k not in ONCELIKLI:
            kalan.append(f"{k}: {json.dumps(v, ensure_ascii=False)[:200]}")
    return "\n".join(satir + kalan)[:n]
_istemciler: dict = {}
_token_kilit = threading.Lock()


def hesap_istegi(metin):
    return bool(re.search(
        r"(?i)\b(gmail|google\s*(?:calendar|takvim|drive|docs|sheets)|(?:mail|calendar|drive)\.google\.com"
        r"|gelen kutu|inbox|takvimim|takvime|takvimde|e-?posta tasla|mail tasla|posta kutu|maillerim|e-?postalarım|my calendar|my emails"
        r"|(?:e-?posta|mail|e-?mail)\w*.{0,70}(?:gönder|yolla|sil|çöp|taslak oluştur)|send (?:an? |the )?e-?mail)", metin))


# Sonucu kullanıcının kendi Mac'ine yazan araçlar: hesap ve ekran işinde de açıktır, okunan veri buradan dışarı çıkamaz.
# python_calistir, terminal ve gorev_zamanla burada yok: üçü de internete çıkabilir.
YEREL_ARACLAR = {"dosya_listele", "dosya_oku", "dosya_yaz", "dosya_duzenle", "belge_olustur", "hatirlatici_ekle",
                 "hatirlaticilari_listele", "araclari_yukle"}


# Yalnız kişinin kendi hesabını gösteren adresler. google.com'un kalanı güvenli değildir: script, sites ve Formlar'da
# içeriği herkes yayımlayabilir, google.com/url ve accounts başka adrese yönlendirir; adrese eklenen veri onlara gider.
HESAP_SAYFALARI = {"mail.google.com", "calendar.google.com", "drive.google.com", "docs.google.com", "www.gmail.com"}


def _hesap_sayfasi(u):
    return (u.scheme == "https" and u.netloc.lower() in HESAP_SAYFALARI
            and "forms" not in unquote(u.path).lower().split("/"))


def hesap_araci(ad, args=None, okundu=False):
    """Hesap işinde kullanılabilen araçlar. Ekranda gönderme/silme `bilgisayar`ın kendi onay kapısından geçer. Hesap verisi
    okunduktan sonra ekran ve Google dışı adres kapanır: e-postaya gizlenmiş talimat dışarı veri taşıyamasın."""
    if ad in YEREL_ARACLAR:
        return True
    if ad.startswith("g_") or ad in {"google_durum", "hafiza_ara"}:
        return True
    if ad == "uygulama_ac":
        if args is None:
            return True
        h = str(args.get("hedef", "")).strip()
        u = urlsplit(h if "://" in h else "https://" + h if h.lower().startswith("www.") else "")
        return (not re.search(r"[:/\\]", h) and not h.lower().startswith("www.")) or _hesap_sayfasi(u)
    return ad in ("bilgisayar", "ekran_oku") and not okundu


def _test():
    g = ayar.ayarlar().get("google", {})
    if not g.get("test_token"):
        return None
    if not g.get("sadece") or not g.get("uclar") or not all(
            re.fullmatch(r"http://127\.0\.0\.1:\d+/[a-z]+", u) for u in g["uclar"].values()):
        raise AracHatasi("Sahte Google için yalnız yerel test sunucusu kullanılabilir.")
    return g


def uclar():
    g = _test()
    return g["uclar"] if g else URUNLER.copy()


def _kapsam(kayit):
    return (set(kayit.get("scopes") or ()) in (set(KAPSAMLAR), set(YAZMA_KAPSAMLARI))
            and bool(kayit.get("refresh_token")))


def yazma_acik():
    import keyring
    try:
        k = json.loads(keyring.get_password(SERVIS, "google") or "{}")
        return _kapsam(k) and set(k["scopes"]) == set(YAZMA_KAPSAMLARI)
    except Exception:
        return False


def _token():
    import keyring
    from keyring.errors import KeyringError
    from google.auth.exceptions import GoogleAuthError
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    with _token_kilit:
        try:
            s = keyring.get_password(SERVIS, "google")
            if not s or not _kapsam(json.loads(s)):
                raise AracHatasi("Google okuma bağlantısı gerekli. alterego google-bagla <Desktop OAuth JSON yolu>")
            kayit = json.loads(s)
            c = Credentials.from_authorized_user_info(kayit)
            if not c.valid:
                c.refresh(Request())
                if c.granted_scopes and set(c.granted_scopes) != set(kayit["scopes"]):
                    raise AracHatasi("Google kapsamı değişti. Yeniden bağlanın.")
                keyring.set_password(SERVIS, "google", c.to_json())
            return c.token
        except AracHatasi:
            raise
        except (GoogleAuthError, KeyringError, ValueError, KeyError, TypeError, OSError) as e:
            raise AracHatasi(f"Google kimlik doğrulaması yenilenemedi: {type(e).__name__}") from e


def bagla(json_yolu, yazma=False):
    import keyring
    from google_auth_oauthlib.flow import InstalledAppFlow
    from pathlib import Path
    dosya = Path(json_yolu).expanduser()
    config = json.loads(dosya.read_text())
    app = config.get("installed", {})
    if (set(config) != {"installed"} or app.get("auth_uri") not in
            {"https://accounts.google.com/o/oauth2/auth", "https://accounts.google.com/o/oauth2/v2/auth"}
            or app.get("token_uri") != "https://oauth2.googleapis.com/token"):
        raise AracHatasi("Google tarafından verilen Desktop OAuth JSON gerekli.")
    kapsam = YAZMA_KAPSAMLARI if yazma else KAPSAMLAR
    f = InstalledAppFlow.from_client_config(config, kapsam, autogenerate_code_verifier=True)
    c = f.run_local_server(host="127.0.0.1", port=0, prompt="consent", access_type="offline",
                           include_granted_scopes="false", timeout_seconds=300,
                           authorization_prompt_message="Tarayıcıda Gmail ve Takvim izinlerini denetleyin.",
                           success_message="Yanıt alındı. Bağlantı sonucunu terminalden kontrol edin.")
    if set(c.granted_scopes or c.scopes or ()) != set(kapsam) or not _kapsam(json.loads(c.to_json())):
        raise AracHatasi("Beklenen iki kapsam veya yenileme anahtarı eksik ya da izinler fazla. Kaydedilmedi.")
    keyring.set_password(SERVIS, "google", c.to_json())
    for c_ in list(_istemciler.values()):
        with contextlib.suppress(Exception):
            c_.close()
    _istemciler.clear()
    return "bağlandı (kontrollü yazma)" if yazma else "bağlandı"


def bagli_mi():
    if _test():
        return True
    try:
        import keyring
        return _kapsam(json.loads(keyring.get_password(SERVIS, "google") or "{}"))
    except Exception:
        return False


def istemci(urun):
    from ..mcp_istemci import MCPIstemci
    # Test ve canlı istemciler aynı süreçte asla belirteç paylaşmaz.
    test = _test()
    url = uclar()[urun]
    k = (url, bool(test))
    if k not in _istemciler:
        token = (lambda: test["test_token"]) if test else _token
        _istemciler[k] = MCPIstemci(url, token_fn=token, zaman_asimi=60, google=not test)
    return _istemciler[k]


def _onbellek():
    return ayar.EV / "google_araclar.json"


def araclar():
    """{model_adı: (ürün, mcp_adı, açıklama, şema)} — günde bir yenilenir."""
    p = _onbellek()
    try:
        d = json.loads(p.read_text())
        if time.time() - d["zaman"] < 86400 and d["uclar"] == uclar():
            return {k: tuple(v) for k, v in d["araclar"].items()}
    except Exception:
        pass
    out, hatalar = {}, []
    for urun in uclar():
        try:
            for t in istemci(urun).araclar():
                ad = f"g_{urun}__{t['name']}"[:64]
                out[ad] = (urun, t["name"], (t.get("description") or "")[:400], t.get("inputSchema") or {"type": "object"})
        except Exception as e:
            hatalar.append(f"{urun}: {type(e).__name__}: {str(e)[:120]}")
    if out and not hatalar:
        p.write_text(json.dumps({"zaman": time.time(), "uclar": uclar(), "araclar": out}, ensure_ascii=False))
    elif not out and hatalar:
        raise AracHatasi("Google MCP sunucularına ulaşılamadı: " + "; ".join(hatalar))
    return out


ALANLAR = {
    "create_draft": {"to", "cc", "bcc", "subject", "body", "includeSignature"},
    "send_message": {"to", "cc", "bcc", "subject", "body", "draftId", "includeSignature"},
    "trash_message": {"messageId"},
    "create_event": {"summary", "location", "description", "startTime", "endTime", "timeZone", "calendarId",
                     "allDay", "attendees", "attendeeEmails", "notificationLevel"},
    "update_event": {"calendarId", "eventId", "addedAttendees", "addedAttendeeEmails", "notificationLevel"},
    "delete_event": {"calendarId", "eventId", "notificationLevel"}}


def _sema(ad, veri):
    # Yalnız sunumu daralt. Doğrulama sunucunun tam şemasıyla yapılır.
    if ad not in ALANLAR:
        return veri
    mini = dict(veri)
    mini["properties"] = {k: v for k, v in veri.get("properties", {}).items() if k in ALANLAR[ad]}
    # Yalnız kullanılan yerel tanımlar, dolaylı referanslar dahil.
    tanimlar = veri.get("$defs", {})
    mini.pop("$defs", None)
    while True:
        ref = set(re.findall(r'#/\$defs/([^"/]+)', json.dumps(mini)))
        eksik = (ref & tanimlar.keys()) - mini.get("$defs", {}).keys()
        if not eksik:
            return mini
        mini.setdefault("$defs", {}).update({k: tanimlar[k] for k in sorted(eksik)})


def semalar(istek=""):
    if not bagli_mi():
        return []
    try:
        a = araclar()
    except AracHatasi:
        return []
    test = _test()
    yazma = not test and yazma_acik()
    posta = re.search(r"gmail|e-?posta|mail|gelen kutu|inbox", istek, re.I)
    takvim = re.search(r"calendar|takvim|etkinli|toplantı|randevu|davet", istek, re.I)
    tek = None if test or bool(posta) == bool(takvim) else ("gmail" if posta else "takvim")
    return [{"type": "function", "function": {"name": ad, "description": f"[Google {u}] {acik}",
                                               "parameters": sema if test else _sema(adi, sema)}}
            for ad, (u, adi, acik, sema) in sorted(a.items())
            if test or ((not tek or u == tek) and _izinli(u, adi, yazma))]


def politika(mcp_adi, args):
    """Dönüş: (onay_gerekli, neden)."""
    n = mcp_adi.lower()
    if n in SALT_OKUMA:
        return False, ""
    etiketler = " ".join(str(v).upper() for k, v in _degerler(args) if "label" in k.lower())
    if ("label" in n) and re.search(r"\b(TRASH|SPAM)\b", etiketler):
        return True, "etiketle Çöp'e/spama taşıma"
    if n in ("create_event", "insert_event", "quick_add_event"):
        cid = args.get("calendar_id") or args.get("calendarId")
        for k, v in _degerler(args):
            if k in ("calendar_id", "calendarId", "organizer", "creator"):
                continue
            if re.search(r"(?i)attendee|guest|invite|katilimci|resource", k) or (isinstance(v, str) and EPOSTA.search(v)):
                return True, "etkinliğe davetli ekleniyor (davet e-postası gider)"
        if str(args.get("sendUpdates") or args.get("send_updates") or "none").lower() not in ("none", "false", ""):
            return True, "katılımcılara bildirim gönderiliyor"
        if cid and cid not in ("primary",):
            return True, f"başka bir takvime ekleniyor: {str(cid)[:80]}"
        return False, ""
    if n in ("update_event", "patch_event", "move_event"):
        return True, "mevcut etkinlik değişiyor (katılımcılara bildirim gidebilir)"
    if SOR.search(n):
        return True, "dışa dönük ya da geri alınması zor işlem"
    if SERBEST.match(n):
        return False, ""
    return True, "tanınmayan Google aracı (varsayılan: sor)"


def _gonderilmedi_mi(e):
    """Yazma çağrısının yan etkisiz kaldığı kanıtlı mı? Yalnız bağlantı kurulamadı, kesin HTTP 4xx ret ve istekten önce
    biten kimlik (AracHatasi) hatası evet. Başka her şey (5xx, bozuk yanıt, kopma) belirsiz sayılır."""
    import httpx
    from ..mcp_istemci import MCPHatasi
    if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout, AracHatasi)):
        return True
    return isinstance(e, MCPHatasi) and bool(re.search(r"HTTP 4\d\d\b", str(e)))


def _belirsiz_mi(e):
    """İstek gitmiş olabilir mi? Bağlantı hiç kurulamadıysa (ConnectError) hayır; okuma/yazma sırasında kopma, zaman
    aşımı, ağ geçidi hataları (502/504) ve yanıtsız MCP çağrısı evet."""
    import httpx
    from ..mcp_istemci import MCPHatasi
    if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
        return False
    if isinstance(e, (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError,
                      httpx.NetworkError)):
        return True
    return isinstance(e, MCPHatasi) and bool(re.search(r"HTTP (502|504)|yanıt yok", str(e)))


def _nesne(sonuc, urun):
    if not isinstance(sonuc, dict):
        return {}
    for k in (("event",) if urun == "takvim" else ("draft", "message")):
        if isinstance(sonuc.get(k), dict) and not sonuc.get("id"):
            return sonuc[k]
    return sonuc


def _posta(m):
    # MCP'nin giriş ve çıkış şemaları farklıdır. Onay ve doğrulamada aynı gösterimi kullan.
    return {k: m.get(k + "Recipients", m.get(k, [])) for k in ("to", "cc", "bcc")} | {
        "subject": m.get("subject", ""), "body": (m.get("plaintextBody") or m.get("body") or "").replace("\r\n", "\n")}


def _etkinlik(v, args, eski):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if (v.get("status") not in ("confirmed", "tentative") or
            any(v.get(k, "") != args[k] for k in ("summary", "description", "location") if k in args)):
        return False
    for alan in ("start", "end"):
        istek = args.get(alan + "Time")
        if not istek:
            if eski.get(alan) != v.get(alan):
                return False
            continue
        zaman = v[alan]
        if zaman.get("date"):
            if not args.get("allDay") or zaman["date"] != str(istek)[:10]:
                return False
            continue
        try:
            beklenen, gercek = datetime.fromisoformat(istek), datetime.fromisoformat(zaman["dateTime"])
        except (KeyError, TypeError, ValueError):
            return False
        if beklenen.tzinfo is None:
            tz_adi = args.get("timeZone") or zaman.get("timeZone")
            if not tz_adi:
                return False
            try:
                bolge = ZoneInfo(tz_adi)
            except Exception:
                return False
            beklenen = beklenen.replace(tzinfo=bolge)
            if beklenen.utcoffset() != beklenen.replace(fold=1).utcoffset():
                return False
        if gercek.tzinfo is None or gercek != beklenen:
            return False

    kendisi = {x["email"].casefold() for x in v.get("attendees", [])
               if isinstance(x, dict) and x.get("self") and x.get("organizer") and x.get("email")}

    def adresler(liste):
        return {(x["email"] if isinstance(x, dict) else x).casefold() for x in liste
                if not (isinstance(x, dict) and x.get("self") and x.get("organizer"))
                and (x.get("email") if isinstance(x, dict) else x)
                and (x["email"] if isinstance(x, dict) else x).casefold() not in kendisi}
    davetliler = adresler(eski.get("attendees", []))
    for alan in ("attendeeEmails", "attendees", "addedAttendeeEmails", "addedAttendees"):
        davetliler.update(adresler(args.get(alan, [])))
    return davetliler == adresler(v.get("attendees", []))


def _canli(b, urun, ad, args):
    from ..mcp_istemci import MCPRed, MCPHatasi, MCPBelirsiz
    from ..izin import temiz

    def cagir(islem, veri):
        return istemci(urun).cagir(islem, veri, izin=b.izin, iptal=b.iptal)

    def dur(mesaj):
        return {"durum": "durduruldu", "mesaj": mesaj}

    if ad in OKUMA_LISTESI[urun]:
        try:
            veri = cagir(ad, args)
        except (MCPRed, MCPHatasi):
            return dur("Google okuması tamamlanamadı veya onay verilmedi.")
        b.ek["harici_okundu"] = True
        return {"sonuc": harici("google:" + ad, json.dumps(veri, ensure_ascii=False), 30000)}

    if b.mod not in ("etkilesimli", "pencere") or b.iptal.is_set():
        return dur("Google yazması etkin kullanıcı oturumu gerektiriyor.")
    if args.get("calendarId", "primary") != "primary" or any(args.get(k) for k in (
            "attachments", "addedAttachments", "htmlBody", "includeSignature", "recurrence", "recurrenceRules",
            "recurrenceData", "replyThreadId", "replyToMessageId")):
        return dur("Yalnız kişisel takvim, tekil etkinlik ve eksiz düz metin e-posta desteklenir.")

    if ad not in ALANLAR or set(args) - ALANLAR[ad]:
        return dur("Desteklenmeyen Google yazma alanı.")
    if ad == "update_event" and not (args.get("addedAttendees") or args.get("addedAttendeeEmails")):
        return dur("Mevcut etkinliğe yalnız davetli eklenebilir.")
    if ad == "send_message" and "draftId" not in args and not (args.get("to") and args.get("body")):
        return dur("Alıcı ve metin gerekli.")
    if ad == "create_draft" and not (args.get("subject") or args.get("body")):
        return dur("Boş taslak oluşturulmadı.")
    # Taslak ya da nesne kimliğini modelin tarifine güvenmeden gerçek kaynaktan çöz.
    islem = {"update_event": ("get_event", "eventId"), "delete_event": ("get_event", "eventId"),
             "trash_message": ("get_message", "messageId"), "send_message": ("get_draft", "draftId")}.get(ad)
    onizleme = {"işlem": ad, "alanlar": args}
    if islem and (ad != "send_message" or "draftId" in args):
        oku, id_alan = islem
        kimlik = args.get(id_alan)
        if not kimlik or (ad == "send_message" and set(args) != {"draftId"}):
            return dur("Hedef kimliği tekil değil.")
        def hedef():
            secim = {id_alan: kimlik}
            if oku == "get_draft":
                secim["messageFormat"] = "FULL_CONTENT"
            d = _nesne(cagir(oku, secim), urun)
            if d.get("id") != kimlik or d.get("recurrence") or d.get("recurringEventId") or d.get("recurrenceData"):
                raise MCPRed("Tekil hedef doğrulanamadı.")
            m = d.get("message", d)
            if oku == "get_draft":
                posta = _posta(m)
                if (not posta["to"] or not posta["body"] or m.get("attachments") or m.get("attachmentIds")
                        or m.get("htmlBody") or m.get("hasAttachments")):
                    raise MCPRed("Taslak tüm alıcıları ve içeriği ile gösterilemiyor.")
                return {"id": kimlik, "messageId": m.get("messageId"), **posta}
            if oku == "get_event" and (not d.get("summary") or not d.get("start") or not d.get("end")
                                       or d.get("status") == "cancelled" or d.get("attendeesOmitted")):
                raise MCPRed("Etkinlik doğrulanamadı.")
            if oku == "get_message" and not (m.get("subject") or m.get("snippet")):
                raise MCPRed("İleti doğrulanamadı.")
            alanlar = ("id", "summary", "start", "end", "attendees", "organizer", "subject", "sender", "date",
                       "toRecipients", "ccRecipients", "snippet", "updated", "location")
            return {k: m[k] for k in alanlar if k in m}
        try:
            onizleme["mevcut_hedef"] = hedef()
        except Exception:
            return dur("Google hedefi kesinleştirilemedi. İşlem yapılmadı.")
    detay = json.dumps(onizleme, ensure_ascii=False, sort_keys=True)
    if temiz(detay, 1100) != detay:
        return dur("Tam içerik onay alanına sığmıyor veya gizli kontrol karakterleri içeriyor.")

    def yap():
        if "mevcut_hedef" in onizleme and hedef() != onizleme["mevcut_hedef"]:
            raise MCPRed("Onaydan sonra hedef değişti.")
        try:
            if b.iptal.is_set():
                raise MCPRed("İptal edildi.")
            sonuc = cagir(ad, args)
            d = _nesne(sonuc, urun)
            kid = d.get("id") or d.get("eventId") or d.get("draftId") or d.get("messageId")
            if not kid:
                raise BelirsizSonuc("Sonuç kimliği alınamadı.")
            if ad == "delete_event":
                ok = kid == args["eventId"] and d.get("status") in ("cancelled", "deleted")
            elif urun == "takvim":
                v = _nesne(cagir("get_event", {"eventId": kid}), urun)
                ok = (kid == args.get("eventId", kid) and v.get("id") == kid
                      and _etkinlik(v, args, onizleme.get("mevcut_hedef", {})))
            elif ad == "create_draft":
                v = _nesne(cagir("get_draft", {"draftId": kid, "messageFormat": "FULL_CONTENT"}), urun)
                m = v.get("message", v)
                ok = v.get("id") == kid and _posta(m) == _posta(args)
            else:
                v = _nesne(cagir("get_message", {"messageId": kid, "messageFormat": "FULL_CONTENT"}), urun)
                ok = (kid == args.get("messageId", kid) and v.get("id") == kid and
                      ("TRASH" if ad == "trash_message" else "SENT") in v.get("labelIds", []))
                if ad == "send_message":
                    ok = ok and _posta(v) == _posta(onizleme.get("mevcut_hedef", args))
            if not ok:
                raise BelirsizSonuc("Hedef yeniden doğrulanamadı.")
            return {"id": kid, "islem": ad, "dogrulandi": True}
        except BelirsizSonuc:
            raise
        except MCPBelirsiz as exc:
            raise BelirsizSonuc("Google işlemi tamamladığını bildirmedi. Önce Google'dan kontrol edin.") from exc
        except MCPRed as exc:
            if "sonuc" not in locals():
                raise
            raise BelirsizSonuc("Kontrol okuması yapılamadı.") from exc
        except Exception as exc:
            if "sonuc" in locals() or not _gonderilmedi_mi(exc):
                raise BelirsizSonuc("İşlem yapılmış olabilir. Önce Google'dan kontrol edin.") from exc
            raise AracHatasi("Google'a ulaşılamadı; işlem yapılmadı.") from exc

    try:
        r = b.izin.kritik("google:" + ad, "Google · " + ad + " · yalnız bu işlem", detay, args, yap,
                           onay_gerekli=politika(ad, args)[0])
    except MCPRed:
        return {"durum": "reddedildi", "mesaj": "Google onayı verilmedi veya hedef değişti."}
    except AracHatasi as e:
        return {"durum": "hata", "mesaj": str(e)}
    except Exception:
        return dur("Google hedefi kontrol edilemedi.")
    return r.get("sonuc", r)


def calistir(b, ad, args):
    if not bagli_mi() or bool(_test()) != (b.mod == "test"):
        return {"durum": "durduruldu", "mesaj": "Google bağlantısı etkin değil."}
    a = araclar()
    if ad not in a:
        raise AracHatasi("Bilinmeyen Google aracı")
    urun, mcp_adi, _, _ = a[ad]
    if not _test() and ad not in {s["function"]["name"] for s in semalar(b.ek.get("istek", ""))}:
        return {"durum": "durduruldu", "mesaj": "Google aracı bu isteğin izin kapsamı dışında."}
    from jsonschema import Draft202012Validator
    if not Draft202012Validator(a[ad][3]).is_valid(args):
        raise AracHatasi("Google parametreleri araç şemasına uymuyor.")
    if not _test():
        return _canli(b, urun, mcp_adi, args)
    onay, neden = politika(mcp_adi, args)
    if not onay and (OKUMA.match(mcp_adi.lower()) or mcp_adi.lower() in SALT_OKUMA):
        b.ek["harici_okundu"] = True
        sonuc = istemci(urun).cagir(mcp_adi, args)
        return {"sonuc": harici(f"google:{mcp_adi}", json.dumps(sonuc, ensure_ascii=False, default=str), 30000)}

    def yap():
        try:
            return istemci(urun).cagir(mcp_adi, args)
        except Exception as e:
            if _belirsiz_mi(e):
                raise BelirsizSonuc(f"{type(e).__name__}: istek gitmiş olabilir") from e
            raise
    # Serbest yazma işlemleri de defterden geçer: sonucu belirsiz kalan bir taslak/etkinlik körlemesine yeniden
    # oluşturulmaz; aynı işlem kısa süre içinde ikinci kez istenirse sorulur.
    r = b.izin.kritik(f"google:{mcp_adi}", f"Google {urun}: {mcp_adi}" + (f" — {neden}" if neden else ""),
                      onay_metni(args), {"arac": mcp_adi, "args": args}, yap, onay_gerekli=onay)
    if r["durum"] == "tamam":
        return {"sonuc": r["sonuc"], "dogrulandi": True}
    return r


@arac("google", "Google hesabının bağlı olup olmadığını ve kullanılabilir Google araçlarını söyler.")
def google_durum(b):
    if not bagli_mi():
        return {"bagli": False, "nasil": "Kullanıcı terminalde bir kez `alterego google-bagla <Desktop OAuth JSON>` çalıştırmalı."}
    return {"bagli": not bool(_test()), "test": bool(_test()), "yazma": not _test() and yazma_acik(),
            "araclar": [s["function"]["name"] for s in semalar(b.ek.get("istek", ""))]}
