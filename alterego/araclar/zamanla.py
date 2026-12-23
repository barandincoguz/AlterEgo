"""Planlanmış/periyodik görevler: launchd (LaunchAgents). Gece/arkaplan çalışmasında onay gereken adımlar
macOS penceresiyle sorulur; 2 dk yanıt gelmezse yapılmaz. Sonuç bildirim olarak gelir ve ~/.alterego/sonuclar/ altına yazılır."""
import datetime as dt, json, os, plistlib, re, subprocess, time, uuid
from pathlib import Path
from . import arac
from .. import ayar
from ..baglam import AracHatasi

GUN = {"pzt": 1, "sal": 2, "car": 3, "çar": 3, "per": 4, "cum": 5, "cmt": 6, "paz": 0}
LA = Path.home() / "Library/LaunchAgents"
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
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", saat.strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise AracHatasi("saat HH:MM olmalı")
    h, dk = int(m[1]), int(m[2])
    aralik = []
    if tarih:
        tm = isinstance(tarih, str) and re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", tarih.strip())
        if not tm:
            raise AracHatasi("tarih YYYY-MM-DD biçiminde olmalı")
        y, ay, g = map(int, tm.groups())
        try:
            hedef = dt.date(y, ay, g)
        except ValueError:
            raise AracHatasi("geçersiz tarih")
        if hedef < dt.date.today():
            raise AracHatasi("geçmiş bir tarih için görev zamanlanamaz")
        tarih = hedef.isoformat()
        aralik = [{"Month": ay, "Day": g, "Hour": h, "Minute": dk}]
    elif gunler:
        try:
            aralik = [{"Weekday": GUN[x.lower()[:3]], "Hour": h, "Minute": dk} for x in gunler]
        except KeyError:
            raise AracHatasi("gün adları: pzt sal car per cum cmt paz")
    else:
        aralik = [{"Hour": h, "Minute": dk}]
    gid = time.strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6]
    kayit = {"id": gid, "istek": istek, "saat": saat, "gunler": gunler or [], "tarih": tarih, "olusturma": time.strftime("%F %T")}
    kayit_yolu = dizin() / f"{gid}.json"
    kayit_yolu.write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
    etiket = f"tr.alterego.gorev.{gid}"
    plist = {"Label": etiket, "ProgramArguments": [str(ayar.ROOT / "bin/alterego"), "--zamanli", gid],
             "StartCalendarInterval": aralik, "StandardOutPath": str(dizin() / f"{gid}.log"),
             "StandardErrorPath": str(dizin() / f"{gid}.log"), "EnvironmentVariables": {"ALTEREGO_EV": str(ayar.EV)}}
    if b.mod == "test":
        kayit["plist"] = plist
        return {"zamanlandi": gid, "test": True, "dogrulandi": True}
    LA.mkdir(parents=True, exist_ok=True)
    p = LA / f"{etiket}.plist"
    p.write_bytes(plistlib.dumps(plist))
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(p)], capture_output=True, text=True)
    if r.returncode != 0:
        p.unlink(missing_ok=True)
        kayit_yolu.unlink(missing_ok=True)
        raise AracHatasi("launchd yüklemedi: " + r.stderr[:200])
    ok = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{etiket}"], capture_output=True).returncode == 0
    return {"zamanlandi": gid, "istek": istek, "zaman": tarih or (", ".join(gunler) if gunler else "her gün") + " " + saat, "dogrulandi": ok}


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
