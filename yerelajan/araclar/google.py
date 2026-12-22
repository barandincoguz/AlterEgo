"""Google Workspace. Canlı bağlantıda yalnız Gmail ve Takvim okuma.
Yazma politikası yalnız izole, yerel sahte sunucuda sınanır.
"""
import json, re, time
from . import arac
from .. import ayar
from ..baglam import AracHatasi
from ..izin import BelirsizSonuc, harici

SERVIS = "YerelAjan.V3"
URUNLER = {
    "gmail": "https://gmailmcp.googleapis.com/mcp/v1",
    "takvim": "https://calendarmcp.googleapis.com/mcp/v1",
}
KAPSAMLAR = ["https://www.googleapis.com/auth/gmail.readonly",
             "https://www.googleapis.com/auth/calendar.events.readonly"]
OKUMA_LISTESI = {"gmail": {"get_message", "get_thread", "search_threads", "get_draft", "list_drafts", "list_labels"},
                 "takvim": {"get_event", "list_events", "search_events"}}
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


def hesap_istegi(metin):
    return bool(re.search(
        r"(?i)\b(gmail|google\s*(?:calendar|takvim|drive|docs|sheets)|(?:mail|calendar|drive)\.google\.com"
        r"|gelen kutu|inbox|takvimim|posta kutu|maillerim|e-?postalarım|my calendar|my emails)", metin))


def hesap_araci(ad):
    return ad.startswith("g_") or ad in {"google_durum", "hafiza_ara"}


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
    return set(kayit.get("scopes") or ()) == set(KAPSAMLAR) and bool(kayit.get("refresh_token"))


def _token():
    import keyring
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    s = keyring.get_password(SERVIS, "google")
    if not s or not _kapsam(json.loads(s)):
        raise AracHatasi("Google okuma bağlantısı gerekli. ajan google-bagla <Desktop OAuth JSON yolu>")
    c = Credentials.from_authorized_user_info(json.loads(s), KAPSAMLAR)
    if not c.valid:
        c.refresh(Request())
        keyring.set_password(SERVIS, "google", c.to_json())
    return c.token


def bagla(json_yolu):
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
    f = InstalledAppFlow.from_client_config(config, KAPSAMLAR, autogenerate_code_verifier=True)
    c = f.run_local_server(host="127.0.0.1", port=0, prompt="consent", access_type="offline",
                           include_granted_scopes="false", timeout_seconds=300,
                           authorization_prompt_message="Tarayıcıda yalnız Gmail ve Takvim okuma izinlerini denetleyin.",
                           success_message="Yanıt alındı. Bağlantı sonucunu terminalden kontrol edin.")
    if set(c.granted_scopes or c.scopes or ()) != set(KAPSAMLAR) or not _kapsam(json.loads(c.to_json())):
        raise AracHatasi("Beklenen iki okuma kapsamı veya yenileme anahtarı eksik ya da izinler fazla. Kaydedilmedi.")
    keyring.set_password(SERVIS, "google", c.to_json())
    return "bağlandı"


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
        _istemciler[k] = MCPIstemci(url, token_fn=token, zaman_asimi=60)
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
    if out:
        p.write_text(json.dumps({"zaman": time.time(), "uclar": uclar(), "araclar": out}, ensure_ascii=False))
    elif hatalar:
        raise AracHatasi("Google MCP sunucularına ulaşılamadı: " + "; ".join(hatalar))
    return out


def semalar():
    if not bagli_mi():
        return []
    try:
        a = araclar()
    except AracHatasi:
        return []
    return [{"type": "function", "function": {"name": ad, "description": f"[Google {u}] {acik}", "parameters": sema}}
            for ad, (u, adi, acik, sema) in sorted(a.items()) if _test() or adi in OKUMA_LISTESI.get(u, ())]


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


def calistir(b, ad, args):
    if not bagli_mi() or bool(_test()) != (b.mod == "test"):
        return {"durum": "durduruldu", "mesaj": "Google okuma bağlantısı etkin değil."}
    a = araclar()
    if ad not in a:
        raise AracHatasi("Bilinmeyen Google aracı")
    urun, mcp_adi, _, _ = a[ad]
    if not _test() and mcp_adi not in OKUMA_LISTESI.get(urun, ()):
        return {"durum": "durduruldu", "mesaj": "Google yalnız okuma modunda."}
    from jsonschema import Draft202012Validator
    if not Draft202012Validator(a[ad][3]).is_valid(args):
        raise AracHatasi("Google parametreleri araç şemasına uymuyor.")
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
        return {"bagli": False, "nasil": "Kullanıcı terminalde bir kez `ajan google-bagla <Desktop OAuth JSON>` çalıştırmalı."}
    return {"bagli": not bool(_test()), "test": bool(_test()), "araclar": [s["function"]["name"] for s in semalar()]}
