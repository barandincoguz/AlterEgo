"""Planlanmış/periyodik görevler: launchd (LaunchAgents). Gece/arkaplan çalışmasında onay gereken adımlar
macOS penceresiyle sorulur; 2 dk yanıt gelmezse yapılmaz. Sonuç bildirim olarak gelir ve ~/.alterego/sonuclar/ altına yazılır."""
import datetime as dt, json, os, plistlib, re, subprocess, time, uuid
from pathlib import Path
from . import arac
from .. import ayar
from ..baglam import AracHatasi

GUN = {"pzt": 1, "sal": 2, "car": 3, "çar": 3, "per": 4, "cum": 5, "cmt": 6, "paz": 0}
GUN.update({"pazartesi": 1, "salı": 2, "sali": 2, "çarşamba": 3, "carsamba": 3,
            "perşembe": 4, "persembe": 4, "cuma": 5, "cumartesi": 6, "pazar": 0})
LA = Path.home() / "Library/LaunchAgents"
UZUNLUK = 1000  # onay penceresinde görev metninin tamamı görünsün
_GID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def dizin():
    d = ayar.EV / "zamanli"
    d.mkdir(parents=True, exist_ok=True)
    return d


@arac("zamanla", "Bir isteği belirli zamanda ya da periyodik olarak çalıştırır (ör. her sabah 08:30 gelen kutusu özeti). "
      "gunler boşsa her gün; tarih verilirse yalnız o gün bir kez.", yazar=True,
      istek=("string", "ajanın o zaman yapacağı iş (tam cümle)"), saat=("string", "HH:MM"),
      gunler=("array", "pzt, sal, car, per, cum, cmt, paz (isteğe bağlı)", False),
      tarih=("string", "tek seferlik: YYYY-MM-DD (isteğe bağlı)", False))
def gorev_zamanla(b, istek, saat, gunler=None, tarih=None):
    if b.mod == "zamanli":
        raise AracHatasi("Planlı görev yeni planlı görev kuramaz; bunu kullanıcı istemeli.")
    if len(istek) > UZUNLUK:
        raise AracHatasi(f"Görev metni en çok {UZUNLUK} karakter olabilir: kullanıcı onaylarken tamamını görmeli.")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", saat.strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise AracHatasi("saat HH:MM olmalı")
    h, dk = int(m[1]), int(m[2])
    aralik = []
    if tarih:
        tm = isinstance(tarih, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", tarih.strip())
        try:
            gun = dt.date.fromisoformat(tm[0]) if tm else None
        except ValueError:
            gun = None
        if gun is None:
            raise AracHatasi("tarih YYYY-MM-DD olmalı ve takvimde bulunmalı")
        if dt.datetime.combine(gun, dt.time(h, dk)) <= dt.datetime.now():
            raise AracHatasi(f"{tarih} {saat} geçmişte kalıyor; ileri bir zaman ver.")
        tarih = gun.isoformat()
        aralik = [{"Month": gun.month, "Day": gun.day, "Hour": h, "Minute": dk}]  # launchd yılı bilmez; yılı `zamanli` denetler
    elif gunler:
        try:
            aralik = [{"Weekday": GUN[x.strip().lower()], "Hour": h, "Minute": dk} for x in gunler]
        except KeyError:
            raise AracHatasi("gün adları: pzt sal car per cum cmt paz")
    else:
        aralik = [{"Hour": h, "Minute": dk}]
    gid = time.strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6]
    kayit = {"id": gid, "istek": istek, "saat": saat, "gunler": gunler or [], "tarih": tarih, "olusturma": time.strftime("%F %T")}
    kayit_yolu = dizin() / f"{gid}.json"
    etiket = f"tr.alterego.gorev.{gid}"
    plist = {"Label": etiket, "ProgramArguments": [str(ayar.ROOT / "bin/alterego"), "--zamanli", gid],
             "StartCalendarInterval": aralik, "StandardOutPath": str(dizin() / f"{gid}.log"),
             "StandardErrorPath": str(dizin() / f"{gid}.log"), "EnvironmentVariables": {"ALTEREGO_EV": str(ayar.EV)}}
    zaman = (tarih or ", ".join(gunler or []) or "her gün") + " " + saat

    def kaydet():
        kayit_yolu.write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
    if b.mod == "test":
        kaydet()
        return {"zamanlandi": gid, "test": True, "dogrulandi": True}

    def kur():
        kaydet()
        LA.mkdir(parents=True, exist_ok=True)
        p = LA / f"{etiket}.plist"
        p.write_bytes(plistlib.dumps(plist))
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(p)], capture_output=True, text=True)
        if r.returncode != 0:
            p.unlink(missing_ok=True)
            kayit_yolu.unlink(missing_ok=True)
            raise AracHatasi("launchd yüklemedi: " + r.stderr[:200])
        ok = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{etiket}"], capture_output=True).returncode == 0
        return {"zamanlandi": gid, "istek": istek, "zaman": zaman, "dogrulandi": ok}
    # Görev kendiliğinden koşar ve metni o zaman kullanıcının isteği sayılır: okunan bir sayfa bunu sessizce kuramasın.
    r = b.izin.kritik("zamanla", f"Planlı görev kurulsun mu? — {zaman}", f"{istek}\n\nZaman: {zaman}. Siz kaldırana kadar kendiliğinden çalışır." if not tarih
                      else f"{istek}\n\nZaman: {zaman} (bir kez).", {"istek": istek, "saat": saat, "gunler": gunler, "tarih": tarih}, kur)
    return r.get("sonuc") or r


@arac("zamanla", "Planlanmış görevleri listeler.")
def zamanli_listele(b):
    return {"gorevler": [json.loads(p.read_text()) for p in sorted(dizin().glob("*.json"))]}


@arac("zamanla", "Planlanmış görevi kaldırır.", yazar=True, id=("string", "görev kimliği"))
def zamanli_sil(b, id, kendini_bosaltma=False):
    if not isinstance(id, str) or not _GID_RE.fullmatch(id):
        raise AracHatasi("Geçersiz görev kimliği.")
    p = dizin() / f"{id}.json"
    if not p.exists():
        raise AracHatasi("Böyle bir görev yok.")
    etiket = f"tr.alterego.gorev.{id}"
    # Önce dosyalar: bootout çalışan görevin kendisini sonlandırabilir, ondan sonraki satırlar çalışmayabilir.
    if b.mod != "test":
        (LA / f"{etiket}.plist").unlink(missing_ok=True)
    p.unlink()
    if b.mod != "test" and not kendini_bosaltma:
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{etiket}"], capture_output=True)
    return {"kaldirildi": id, "dogrulandi": not p.exists()}
