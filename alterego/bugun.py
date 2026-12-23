"""'Bugün' özeti: LLM yok; takvim, önemli posta ve hatırlatıcılar doğrudan okunur. Her bölüm kendi hatasını taşır."""
from datetime import datetime, timedelta

from .araclar import google, mac

_SORGU = "is:unread is:important newer_than:2d"


# Google boş listeyi yanıta koymaz; boş günde yalnız takvimin kendi bilgileri gelir (list_events belgesi).
_BILGI = {"summary", "description", "updated", "timeZone", "accessRole", "defaultReminders", "nextPageToken", "resultSizeEstimate"}


def _liste(veri, *anahtarlar):
    """Beklenen liste. Hiç liste yoksa boş gündür; tanınmayan bir liste ya da metin geldiyse "boş" denmez, hata verilir."""
    if isinstance(veri, list):
        return veri
    if isinstance(veri, dict):
        for k in anahtarlar:
            if isinstance(veri.get(k), list):
                return veri[k]
        if veri.keys() <= _BILGI:
            return []
    raise ValueError("beklenmeyen yanıt şeması")


def _kisa(v, n=200):
    return str(v or "").strip()[:n]


def _saat(v):
    if isinstance(v, dict):
        if v.get("dateTime"):
            v = v["dateTime"]
        elif v.get("date"):
            return "Tüm gün"
    v = str(v or "")
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return (d.astimezone() if d.tzinfo else d).strftime("%H:%M")
    except ValueError:
        return v[:16]


def _yerel(d):
    """MCP yerel saati ofsetsiz ve 'Z' siz bekler."""
    return d.replace(tzinfo=None).isoformat(timespec="seconds")


def _takvim():
    bas = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    veri = google.istemci("takvim").cagir("list_events", {
        "calendarId": "primary", "startTime": _yerel(bas), "endTime": _yerel(bas + timedelta(days=1)),
        "pageSize": 25, "orderBy": "startTime"})
    liste = _liste(veri, "events", "items")
    etkinlik_ham = [e for e in liste if isinstance(e, dict)]
    if liste and not etkinlik_ham:
        raise ValueError("beklenmeyen yanıt şeması")
    ol = [{"saat": _saat(e.get("start") or e.get("startTime")), "baslik": _kisa(e.get("summary") or e.get("title"), 120),
           "yer": _kisa(e.get("location"), 120)} for e in etkinlik_ham]
    return {"durum": "tamam", "etkinlikler": ol[:25]}


def _posta():
    veri = google.istemci("gmail").cagir("search_threads", {"query": _SORGU, "pageSize": 10, "view": "THREAD_VIEW_SUMMARY"})
    liste = _liste(veri, "threads", "messages")
    ham = [t for t in liste if isinstance(t, dict)]
    if liste and not ham:
        raise ValueError("beklenmeyen yanıt şeması")
    ilk = []
    for t in ham[:3]:
        ms = [m for m in (t.get("messages") or []) if isinstance(m, dict)]
        m = ms[0] if ms else {}
        ilk.append({"gonderen": _kisa(m.get("sender") or m.get("from") or t.get("sender") or t.get("from"), 80),
                    "konu": _kisa(m.get("subject") or t.get("subject"), 120)})
    sayi = veri.get("resultSizeEstimate") if isinstance(veri, dict) else None
    return {"durum": "tamam", "sayi": sayi if isinstance(sayi, int) and sayi >= len(ham) else len(ham), "ilk": ilk}


def _hatirlatici():
    ogeler = []
    for satir in mac.hatirlatici_satirlari(bugune_kadar=True):
        _, _, kalan = satir.partition(" | ")
        baslik, _, tarih = kalan.rpartition(" | ")
        if baslik:
            ogeler.append({"baslik": _kisa(baslik, 120), "tarih": _kisa(tarih, 60)})
    return {"durum": "tamam", "ogeler": ogeler[:25]}


def bugun_ozeti():
    out = {}
    try:
        bagli = google.bagli_mi()
    except Exception:
        bagli = False
    for ad, fn, google_mu in (("takvim", _takvim, True), ("posta", _posta, True), ("hatirlatici", _hatirlatici, False)):
        if google_mu and not bagli:
            out[ad] = {"durum": "kapali"}
            continue
        try:
            out[ad] = fn()
        except Exception:
            out[ad] = {"durum": "hata"}  # İstisna metni özel veri içerebilir.
    return out
