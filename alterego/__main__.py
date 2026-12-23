"""alterego — terminal (sohbet ya da tek istek), Raycast/kısayol penceresi, zamanlanmış görev, kurulum ve durum."""
import argparse, json, os, signal, subprocess, sys, threading, time
from pathlib import Path
from . import ayar, izleme

# launchd ve Raycast asgari PATH verir: Homebrew araçları (ffmpeg, yt-dlp, gh…) bulunabilsin.
os.environ["PATH"] = ":".join(x for x in dict.fromkeys(os.environ.get("PATH", "").split(":") + [
    "/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]) if x)

DIM, KALIN, SARI, YESIL, KIRMIZI, SIFIR = "\033[2m", "\033[1m", "\033[33m", "\033[32m", "\033[31m", "\033[0m"


class TerminalUI:
    def __init__(self, renk=True):
        self.r = renk and sys.stdout.isatty()
        self.yaziyor = False

    def _c(self, kod, s):
        return f"{kod}{s}{SIFIR}" if self.r else s

    def durum(self, s):
        from .izin import temiz
        print(self._c(DIM, "   " + temiz(s)), flush=True)

    def dusunuyor(self, p):
        pass

    def akis(self, s):
        if not self.yaziyor:
            self.yaziyor = True
            sys.stdout.write("\n")
        from .izin import temiz
        sys.stdout.write(temiz(s, len(s)))
        sys.stdout.flush()

    def arac(self, ad, args):
        ozet = "" if ad.startswith("g_") or ad in ("bilgisayar", "hafiza_kaydet", "hafiza_ara") else ", ".join(
            f"{k}={str(v)[:60]!r}" for k, v in list(args.items())[:3])
        if self.yaziyor:
            sys.stdout.write("\n")
            self.yaziyor = False
        print(self._c(DIM, f" → {ad}({ozet})"), end="", flush=True)

    def arac_sonuc(self, ad, ok, dog, sure):
        isaret = self._c(YESIL, "✓") if ok and dog is not False else self._c(SARI, "?") if ok else self._c(KIRMIZI, "✗")
        print(f" {isaret}{self._c(DIM, f' {sure:.1f}s')}", flush=True)

    def bitti(self):
        if self.yaziyor:
            sys.stdout.write("\n")
        self.yaziyor = False


class ToplaUI(TerminalUI):
    """Raycast/zamanlı: çıktıyı toplar."""

    def __init__(self):
        super().__init__(renk=False)
        self.metin = []

    def akis(self, s):
        self.metin.append(s)

    def arac(self, ad, args):
        pass

    def arac_sonuc(self, *a):
        pass

    def durum(self, s):
        pass


def kur_ajan(mod, ui, sorucu):
    from .llm import LLM
    from .izin import Izin
    from .hafiza import Hafiza
    from .ajan import Ajan
    izleme.kur({"zamanli": "zamanli"}.get(mod, "komut"))  # arayüz köprüsü kendi kurulumunu önceden yapar
    llm = LLM()
    hafiza = Hafiza(llm)
    return Ajan(llm, Izin(sorucu), hafiza, mod=mod, arayuz=ui)


def oturum_yukle(a):
    p = ayar.EV / "oturum.json"
    try:
        d = json.loads(p.read_text())
        if time.time() - d["zaman"] < 900:
            a.gecmis = d["gecmis"][-24:]
            a.oturum_gruplar = set(d.get("gruplar", []))
    except Exception:
        pass


def oturum_kaydet(a):
    p = ayar.EV / "oturum.json"
    if getattr(a, "ozel", False) or getattr(a, "ozel_gecmis", False):
        a.ozel_gecmis = True
        p.unlink(missing_ok=True)
        return
    gecici = p.with_suffix(f".{os.getpid()}.tmp")
    try:
        gecici.write_text(json.dumps({"zaman": time.time(), "gecmis": a.gecmis[-24:], "gruplar": sorted(a.oturum_gruplar)},
                                     ensure_ascii=False))
        os.replace(gecici, p)  # atomik: aynı anda çalışan iki `alterego` yarım dosya bırakmaz
    except BaseException:
        gecici.unlink(missing_ok=True)
        raise


def calistir_kesilebilir(a, istek):
    """Ctrl-C görevi durdurur (bilgisayar kontrolü dahil), programı değil."""
    sonuc = {}
    iptal = threading.Event()
    def calis():
        try:
            sonuc.update(a.calistir(istek, iptal=iptal))
        except Exception as e:
            sonuc.update(durum="hata", yanit=f"Görev kesildi ({type(e).__name__}). İşlem sonucunu kontrol edin.")
            a.ui.akis(sonuc["yanit"] + "\n")
    t = threading.Thread(target=calis, daemon=True)
    t.start()
    try:
        while t.is_alive():
            t.join(0.2)
    except KeyboardInterrupt:
        iptal.set()
        print("\n⏹ durduruluyor…", flush=True)
        try:
            t0 = time.time()
            while t.is_alive() and time.time() - t0 < 60:
                t.join(0.2)
        except KeyboardInterrupt:
            print("⏹ beklemeden bırakıldı (arka plandaki adım kendi iptaliyle duracak)", flush=True)
    return sonuc


def sesli_istek(dosya, sorucu):
    import tempfile
    from .araclar.medya import transkript
    from .baglam import AracHatasi
    from .izin import temiz
    from .hafiza import gizli_mi
    try:
        with tempfile.TemporaryDirectory() as d:
            if dosya:
                ses = Path(dosya).expanduser()
            else:
                ses = Path(d) / "komut.wav"
                r = subprocess.run([str(ayar.PTT), str(ses)], timeout=150)
                if r.returncode or not ses.exists():
                    return None
            metin = " ".join(transkript(ses).split())
        if not metin or len(metin) > 900 or gizli_mi(metin) or temiz(metin, 900) != metin:
            print("Komut belirsiz, uzun veya hassas. Yazılı olarak kısaltın.")
            return None
        if sorucu("Bu sesli komut çalıştırılsın mı?", metin):
            return metin
    except (AracHatasi, OSError, subprocess.TimeoutExpired, KeyboardInterrupt):
        print("Sesli komut alınamadı. Yerel Whisper, ses dosyası ve mikrofon iznini kontrol edin.")
    return None


def repl():
    from .izin import TerminalSorucu
    ui = TerminalUI()
    a = kur_ajan("etkilesimli", ui, TerminalSorucu())
    oturum_yukle(a)
    print(f"{KALIN}AlterEgo{SIFIR} {DIM}· Ctrl-C görevi durdurur · /ses bas-konuş · /yeni yeni oturum · /cik çıkış{SIFIR}")
    while True:
        try:
            istek = input(f"\n{KALIN}›{SIFIR} ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not istek:
            continue
        if istek in ("/cik", "/çık", "exit", "quit"):
            break
        if istek == "/yeni":
            a.gecmis, a.oturum_gruplar, a.ozel_gecmis = [], set(), False
            a.yarim, a.gorevler = None, []
            (ayar.EV / "oturum.json").unlink(missing_ok=True)
            print(DIM + "yeni oturum" + SIFIR)
            continue
        if istek == "/ses":
            istek = sesli_istek(None, a.izin.sorucu)
            if not istek:
                continue
        if calistir_kesilebilir(a, istek):
            oturum_kaydet(a)
    a.bekle()


def tek(istek, pencere=False):
    from .izin import TerminalSorucu, PencereSorucu
    ui = ToplaUI() if pencere else TerminalUI()
    a = kur_ajan("pencere" if pencere else "etkilesimli", ui, PencereSorucu() if pencere else TerminalSorucu())
    oturum_yukle(a)
    s = calistir_kesilebilir(a, istek)
    if s:
        oturum_kaydet(a)
    if pencere:
        print(s.get("yanit", ""))
    a.bekle()
    return 0 if s.get("durum") in ("tamam", "yanit") else 1


def zamanli(gid):
    import datetime as dt
    import re
    from .izin import PencereSorucu
    from .araclar.mac import osa
    if not isinstance(gid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", gid):
        print("Geçersiz görev kimliği.", file=sys.stderr)
        return 1
    k = json.loads((ayar.EV / "zamanli" / f"{gid}.json").read_text(encoding="utf-8"))
    gecikme, tarih_hatali = 0, False
    if k.get("tarih"):
        try:
            y, ay, g = map(int, str(k["tarih"]).strip().split("-"))  # eski kayıtlarda 2026-1-5 biçimi olabilir
            gecikme = (dt.date.today() - dt.date(y, ay, g)).days
        except ValueError:
            tarih_hatali = True
        if gecikme < 0:  # launchd yalnız ay ve güne bakar: yılı henüz gelmedi, kayıt durur
            return 0
        # Tek seferlik: önce kaydı kaldır (launchd bootout bu süreci sonlandırabilir; yıl sonra yeniden tetiklenmesin)
        from .araclar.zamanla import zamanli_sil
        from .baglam import Baglam
        try:
            zamanli_sil(Baglam(izin=None, llm=None), gid, kendini_bosaltma=True)
        except Exception:
            pass
    if tarih_hatali:
        s = {"yanit": "Zamanlanmış görev tarihi geçersiz.", "durum": "hata"}
    elif gecikme > 1:  # Mac o gün kapalıydı: günler sonra kendiliğinden çalıştırmak yerine söylenir
        s = {"yanit": f"{k['tarih']} {k.get('saat', '')} için planlanan iş kaçırıldı ve çalıştırılmadı. Hâlâ gerekiyorsa yeniden isteyin.", "durum": "kacirildi"}
    else:
        try:
            ui = ToplaUI()
            a = kur_ajan("zamanli", ui, PencereSorucu(sure=120))
            s = a.calistir(k["istek"])
            a.bekle()
        except Exception as e:
            s = {"yanit": f"Planlı görev çalışırken hata: {type(e).__name__}: {str(e)[:300]}", "durum": "hata"}
    d = ayar.EV / "sonuclar"
    d.mkdir(exist_ok=True)
    yol = d / f"{time.strftime('%Y%m%d-%H%M')}-{gid}.md"
    yol.write_text(f"# {k['istek']}\n\n{s['yanit']}\n", encoding="utf-8")
    try:
        osa('on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run',
            "AlterEgo · planlı görev" + ("" if s["durum"] in ("tamam", "yanit") else " (tamamlanamadı)"), (s["yanit"] or "")[:200])
    except Exception:
        pass
    if k.get("tarih"):
        try:
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/tr.alterego.gorev.{gid}"], capture_output=True)
        except Exception:
            pass
    return 0 if s["durum"] in ("tamam", "yanit") else 1


AJAN_PLISTLERI = Path.home() / "Library/LaunchAgents"


def otomatik_baslatma_var():
    import plistlib
    try:
        model = AJAN_PLISTLERI / "tr.alterego.model.plist"
        arg = plistlib.loads(model.read_bytes())["ProgramArguments"]
        return (AJAN_PLISTLERI / "tr.alterego.ui.plist").is_file() and Path(arg[0]).exists()
    except Exception:
        return False


def durum():
    import httpx
    ok = lambda b: f"{YESIL}✓{SIFIR}" if b else f"{KIRMIZI}✗{SIFIR}"  # noqa: E731
    from . import saglayici
    s = saglayici.secim()
    if s.bulut:
        b = saglayici.baglanti(s)
        print(ok(b == "hazir"), "Model:", s.baslik, "·", s.model, "" if b == "hazir" else "→ anahtar yok: alterego model sec " + s.saglayici)
    try:
        r = httpx.get(ayar.OMLX + "/models", headers={"Authorization": "Bearer " + ayar.anahtar()}, timeout=5, trust_env=False)
        print(ok(r.status_code == 200), "oMLX", ayar.OMLX, "·", ", ".join(m["id"].split(":")[-1] for m in r.json()["data"]))
    except Exception as e:
        print(ok(s.bulut), "oMLX:", "kapalı, Qwen4 gerekince açılır" if s.bulut else type(e).__name__)
    print(ok(ayar.FREEFALL_CLIENT.exists()), "Freefall istemcisi")
    print(ok((ayar.ROOT / "bin/ocr").exists()), "Apple Vision OCR")
    print(ok(ayar.WHISPER.exists() and ayar.WHISPER_MODEL.exists()), "Whisper")
    from .araclar import google
    bagli = google.bagli_mi()
    print(ok(bagli), "Google (resmî MCP)", ("kontrollü yazma" if google.yazma_acik() else "salt okuma")
          if bagli else "→ alterego google-bagla <Desktop OAuth JSON>")
    otomatik = otomatik_baslatma_var()
    print(ok(otomatik), "Otomatik başlatma", "" if otomatik else "→ bin/alterego-ui --kur")
    print(ok(True), "Hafıza kasası:", ayar.ayarlar().get("hafiza_kasasi") or ayar.EV / "hafiza")


def kur():
    """Freefall istemcisini ve OCR aracını derler, Raycast komutunu yazar."""
    app = ayar.FREEFALL / "app"
    print("Freefall istemcisi derleniyor…")
    subprocess.run(["swift", "build", "--product", "freefall-client"], cwd=app, check=True)
    print("OCR aracı derleniyor…")
    subprocess.run(["swiftc", "-O", "-o", str(ayar.ROOT / "bin/ocr"), str(ayar.ROOT / "alterego/ocr.swift")], check=True)
    rc = ayar.ROOT / "raycast"
    rc.mkdir(exist_ok=True)
    (rc / "alterego.sh").write_text(f"""#!/bin/bash
# @raycast.schemaVersion 1
# @raycast.title Ajan
# @raycast.mode fullOutput
# @raycast.packageName AlterEgo
# @raycast.icon 🤖
# @raycast.argument1 {{ "type": "text", "placeholder": "Ne yapayım?" }}
exec "{ayar.ROOT}/bin/alterego" --pencere -- "$1"
""")
    os.chmod(rc / "alterego.sh", 0o755)
    print(f"Raycast: Ayarlar → Extensions → Script Commands → Add Directory → {rc}  (kısayol: ⌃Space)")


def main():
    p = argparse.ArgumentParser(prog="alterego", description="AlterEgo — yerel kişisel yapay zekâ asistanı")
    p.add_argument("istek", nargs="*")
    p.add_argument("--pencere", action="store_true", help="onaylar macOS penceresiyle (Raycast/kısayol)")
    p.add_argument("--zamanli")
    p.add_argument("--yazma", action="store_true", help="google-bagla için Gmail ve Takvim yazma kapsamı")
    p.add_argument("--yeni", action="store_true", help="önceki oturumu devam ettirme")
    ses = p.add_mutually_exclusive_group()
    ses.add_argument("--ses", action="store_true", help="bas-konuş ve yerel Whisper ile komut")
    ses.add_argument("--ses-dosya", metavar="WAV", help="ses kaydındaki komutu doğrula ve çalıştır")
    a = p.parse_args()
    if a.istek == ["stdio"]:
        from .stdio import baslat
        return baslat()
    if (a.ses or a.ses_dosya) and (a.zamanli or a.istek):
        p.error("Sesli komut yazılı komutla birlikte kullanılamaz.")
    if a.yeni:
        (ayar.EV / "oturum.json").unlink(missing_ok=True)
    if a.ses or a.ses_dosya:
        from .izin import PencereSorucu, TerminalSorucu
        istek = sesli_istek(a.ses_dosya, PencereSorucu() if a.pencere else TerminalSorucu())
        return tek(istek, a.pencere) if istek else 1
    if a.zamanli:
        return zamanli(a.zamanli)
    if a.istek == ["durum"]:
        return durum()
    if a.istek[:1] == ["model"]:
        if a.istek[1:2] and a.istek[1] in ("liste", "sec", "dene"):
            from .deneme import komut
            komut(a.istek[1:])
            return 0
        from . import model
        islem = {"baslat": model.baslat, "durdur": model.durdur, "durum": model.durum, "acilis": model.acilista}.get(" ".join(a.istek[1:]))
        if not islem:
            p.error("kullanım: alterego model baslat | durdur | durum | liste [sağlayıcı] | sec <sağlayıcı> [model] | dene")
        print(islem())
        return 0
    if a.istek[:1] == ["izleme"]:
        from .izleme_servis import ISLEMLER
        from .baglam import AracHatasi
        islem = ISLEMLER.get(" ".join(a.istek[1:]) or "durum")
        if not islem:
            p.error("kullanım: alterego izleme " + " | ".join(ISLEMLER))
        try:
            print(islem())
            return 0
        except AracHatasi as e:
            print(e)
            return 1
    if a.istek == ["kur"]:
        return kur()
    if a.istek[:1] == ["google-bagla"]:
        from .araclar import google
        if len(a.istek) != 2:
            p.error("google-bagla için Desktop OAuth JSON dosyasının yolunu verin.")
        try:
            print(google.bagla(os.path.expanduser(a.istek[1]), yazma=a.yazma))
        except Exception as exc:
            from .baglam import AracHatasi
            print(str(exc) if isinstance(exc, AracHatasi) else "Google bağlantısı kurulamadı. " + type(exc).__name__)
            return 1
        return 0
    if a.istek:
        return tek(" ".join(a.istek), a.pencere)
    return repl()


if __name__ == "__main__":
    sys.exit(main() or 0)
