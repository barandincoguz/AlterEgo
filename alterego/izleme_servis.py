"""İzleme yığınının yönetimi (OrbStack + Docker Compose) ve terminalden hata dökümü."""
import datetime as dt, json, os, shutil, subprocess, time
from . import ayar, izleme
from .baglam import AracHatasi

COMPOSE = ayar.ROOT / "izleme/compose.yaml"
# Oturum açılışında launchd kısa bir PATH verir; docker/orb orada görünmez.
os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), "/usr/local/bin", "/opt/homebrew/bin",
                                      str(ayar.HOME / ".orbstack/bin"), "/Applications/OrbStack.app/Contents/MacOS/xbin"])


def _calistir(*args, sure=60):
    return subprocess.run(args, capture_output=True, text=True, timeout=sure)


def _docker():
    """Docker motoru hazır mı? Değilse OrbStack'i başlatır."""
    if not shutil.which("docker"):
        raise AracHatasi("Docker bulunamadı. OrbStack kurulu olmalı.")
    if _calistir("docker", "info", sure=20).returncode == 0:
        return
    if not shutil.which("orb"):
        raise AracHatasi("Docker çalışmıyor ve OrbStack bulunamadı.")
    _calistir("orb", "start", sure=90)
    for _ in range(60):
        if _calistir("docker", "info", sure=20).returncode == 0:
            return
        time.sleep(1)
    raise AracHatasi("OrbStack başlatılamadı.")


def _compose(*args, sure=300):
    r = _calistir("docker", "compose", "-f", str(COMPOSE), *args, sure=sure)
    if r.returncode:
        raise AracHatasi((r.stderr or r.stdout).strip()[-400:])
    return r.stdout


def baslat():
    _docker()
    _compose("up", "-d", "--wait")
    return f"İzleme hazır: {izleme.PANO}"


def durdur():
    _docker()
    _compose("stop")
    return "İzleme durduruldu. Kayıtlar korunuyor; olaylar yerel dosyaya yazılmaya devam eder."


def durum():
    pano, uc = izleme.ulasilabilir(izleme.PANO), izleme.ulasilabilir()
    return (f"{'✓' if pano else '✗'} Grafana {izleme.PANO}\n{'✓' if uc else '✗'} OTLP alıcısı {izleme.UC}\n"
            f"{'✓' if izleme.acik_mi() else '✗'} Kayıt {'açık' if izleme.acik_mi() else 'kapalı (ayar.json: izleme=false)'}\n"
            f"  Yerel olay dosyaları: {ayar.EV / 'iz'} ({izleme.SAKLA_GUN} gün)")


def ac():
    if not izleme.ulasilabilir(izleme.PANO):
        baslat()
    subprocess.run(["/usr/bin/open", izleme.PANO])
    return izleme.PANO


def hatalar(gun=2, n=30):
    """Son günlerin uyarı ve hataları, yerel dosyadan (Docker gerekmez)."""
    satirlar = []
    for i in range(gun):
        p = ayar.EV / "iz" / f"{dt.date.today() - dt.timedelta(days=i)}.jsonl"
        if p.exists():
            for x in p.read_text(encoding="utf-8").splitlines():
                try:
                    k = json.loads(x)
                except ValueError:
                    continue
                if k.get("seviye") in ("uyari", "hata") and isinstance(k.get("t"), (int, float)) and not isinstance(k.get("t"), bool):
                    satirlar.append(k)
    satirlar = sorted(satirlar, key=lambda k: k["t"])[-n:]
    return "\n".join(
        f"{dt.datetime.fromtimestamp(k['t']):%d.%m %H:%M:%S} {k['seviye']:5} {k['olay']} {k.get('ad') or k.get('durum') or ''} "
        f"{k.get('ekran_sonucu') or k.get('tip') or ''} {k.get('yer') or ''} {k.get('hata_metni') or k.get('neden_metni') or ''} [{(k.get('gorev') or '')[:8]}]"
        for k in satirlar) or "Kayıtlı hata yok."


ISLEMLER = {"baslat": baslat, "durdur": durdur, "durum": durum, "ac": ac, "hatalar": hatalar}
