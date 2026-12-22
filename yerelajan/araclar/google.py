"""Google Workspace: Google'ın resmî uzak MCP sunucuları (Gmail, Takvim, Drive, Docs, Sheets, Kişiler).

1 Şubat 2027'den itibaren Google, yapay zekâ ajanlarının Workspace'e MCP/CLI üzerinden erişmesini istiyor;
bu yüzden araçlar sunucudan dinamik okunur (tools/list) ve modele `g_<ürün>__<araç>` adıyla verilir.
İzin politikası araç adına göre merkezi izin mekanizmasından geçer: taslak/okuma/arama serbest;
gönderme, iletme, yanıtlama, paylaşma, silme/Çöp, davetli etkinlik, etkinlik güncelleme onaylı; bilinmeyen araç onaylı.
"""
import json, re, time
from . import arac
from .. import ayar
from ..baglam import AracHatasi
from ..izin import BelirsizSonuc

SERVIS = "YerelAjan.V3"
URUNLER = {
    "gmail": "https://gmailmcp.googleapis.com/mcp/v1",
    "takvim": "https://calendarmcp.googleapis.com/mcp/v1",
    "drive": "https://drivemcp.googleapis.com/mcp/v1",
    "docs": "https://docsmcp.googleapis.com/mcp/v1",
    "sheets": "https://sheetsmcp.googleapis.com/mcp/v1",
    "kisiler": "https://peoplemcp.googleapis.com/mcp/v1",
}
KAPSAMLAR = [
    "https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/contacts.readonly",
]
SERBEST = re.compile(r"^(get|list|search|read|download|suggest|query|find|export|create_draft|update_draft|"
                     r"create_label|label_|unlabel_|update_message_labels|create_file|copy_file|update_doc|"
                     r"append|update_values|batch_update|create_spreadsheet|create_document|get_)")
SOR = re.compile(r"(send|forward|reply|share|delete|trash|spam|respond|remove|permission|publish|invite|move_to)")
_istemciler: dict = {}


def uclar():
    g = ayar.ayarlar().get("google", {})
    return dict(g.get("uclar", {})) if g.get("sadece") else {**URUNLER, **g.get("uclar", {})}


def _token():
    import keyring
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    test = ayar.ayarlar().get("google", {}).get("test_token")
    if test:
        return test
    s = keyring.get_password(SERVIS, "google")
    if not s:
        raise AracHatasi("Google bağlı değil. Terminalde: ajan google-bagla <Desktop OAuth JSON yolu>")
    c = Credentials.from_authorized_user_info(json.loads(s), KAPSAMLAR)
    if not c.valid:
        c.refresh(Request())
        keyring.set_password(SERVIS, "google", c.to_json())
    return c.token


def bagla(json_yolu):
    import keyring
    from google_auth_oauthlib.flow import InstalledAppFlow
    f = InstalledAppFlow.from_client_secrets_file(json_yolu, KAPSAMLAR)
    c = f.run_local_server(host="127.0.0.1", port=0, prompt="consent", access_type="offline",
                           success_message="Yerel Ajan Google bağlantısı tamam. Terminale dönebilirsiniz.")
    keyring.set_password(SERVIS, "google", c.to_json())
    return "bağlandı"


def bagli_mi():
    if ayar.ayarlar().get("google", {}).get("test_token"):
        return True
    try:
        import keyring
        return bool(keyring.get_password(SERVIS, "google"))
    except Exception:
        return False


def istemci(urun):
    from ..mcp_istemci import MCPIstemci
    if urun not in _istemciler:
        _istemciler[urun] = MCPIstemci(uclar()[urun], token_fn=_token, zaman_asimi=60)
    return _istemciler[urun]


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
            for ad, (u, _, acik, sema) in sorted(a.items())]


def politika(mcp_adi, args):
    """Dönüş: (onay_gerekli, neden)."""
    n = mcp_adi.lower()
    if n in ("create_event", "insert_event", "quick_add_event"):
        katilimci = args.get("attendees") or args.get("attendee_emails") or args.get("guests")
        if katilimci:
            return True, "etkinliğe davetli ekleniyor (davet e-postası gider)"
        if args.get("calendar_id") or args.get("calendarId"):
            cid = args.get("calendar_id") or args.get("calendarId")
            if cid not in ("primary",):
                return True, f"başka bir takvime ekleniyor: {cid}"
        return False, ""
    if n in ("update_event", "patch_event", "move_event"):
        return True, "mevcut etkinlik değişiyor (katılımcılara bildirim gidebilir)"
    if SOR.search(n):
        return True, "dışa dönük ya da geri alınması zor işlem"
    if SERBEST.match(n):
        return False, ""
    return True, "tanınmayan Google aracı (varsayılan: sor)"


def calistir(b, ad, args):
    a = araclar()
    if ad not in a:
        raise AracHatasi("Bilinmeyen Google aracı")
    urun, mcp_adi, _, _ = a[ad]
    onay, neden = politika(mcp_adi, args)
    ozet = json.dumps(args, ensure_ascii=False)
    if not onay:
        return {"sonuc": istemci(urun).cagir(mcp_adi, args), "dogrulandi": True}

    def yap():
        try:
            return istemci(urun).cagir(mcp_adi, args)
        except Exception as e:
            import httpx
            if isinstance(e, (httpx.TimeoutException, httpx.RemoteProtocolError)):
                raise BelirsizSonuc(f"{type(e).__name__}: istek gitmiş olabilir")
            raise
    r = b.izin.kritik(f"google:{mcp_adi}", f"Google {urun}: {mcp_adi} — {neden}", ozet[:1400], {"arac": mcp_adi, "args": args}, yap)
    if r["durum"] == "tamam":
        return {"sonuc": r["sonuc"], "dogrulandi": True}
    return r


@arac("google", "Google hesabının bağlı olup olmadığını ve kullanılabilir Google araçlarını söyler.")
def google_durum(b):
    if not bagli_mi():
        return {"bagli": False, "nasil": "Kullanıcı terminalde bir kez `ajan google-bagla <Desktop OAuth JSON>` çalıştırmalı."}
    return {"bagli": True, "araclar": sorted(araclar())}
