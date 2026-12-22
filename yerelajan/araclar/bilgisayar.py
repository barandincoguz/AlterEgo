"""Bilgisayarı gerçekten kullanma: Freefall (ekran + fare/klavye) köprüsü ve Apple Vision OCR.

Freefall beyni bu süreçte, ayrı bir asyncio iş parçacığında çalışır; Swift istemcisi her görevde
başlatılır. Freefall'ın güvenlik kapısı (gönder/sil/öde/kimlik bilgisi) ajanın merkezi izin
mekanizmasına bağlanır: onay soruları tek yerden sorulur.
Kullanıcı fareyi/klavyeyi kullanırsa Freefall durur (kontrol kullanıcıya geçer).
"""
import asyncio, json, os, re, subprocess, threading, time
from pathlib import Path
from . import arac
from .. import ayar
from ..baglam import AracHatasi
from ..izin import temiz, harici

CONFIG = """provider = "openai-compatible:{model}:genel"
decider = "structured:openai-compatible:{model}:hizli"
stt = "whisper-local"
live_provider = ""
grounder = ""
app_notes = false
drive_allowed = true
dry_run = false
confirmations = true
risk_timeout_s = 12.0
log_sessions = false
runs_dir = "{runs}"
[base_urls]
openai-compatible = "{url}"
"""


class Kopru:
    _tek = None

    @classmethod
    def al(cls):
        if cls._tek is None:
            cls._tek = Kopru()
        return cls._tek

    def __init__(self):
        ayar.anahtar()
        d = ayar.EV / "freefall"
        (d / "runs").mkdir(parents=True, exist_ok=True)
        cfgp = d / "config.toml"
        cfgp.write_text(CONFIG.format(model=ayar.MODEL, runs=d / "runs", url=ayar.OMLX), encoding="utf-8")
        from freefall.config import load_config
        self.cfg = load_config(path=cfgp)
        self.cfg.max_turns = 15
        self.sorucu = None  # (tur, baslik, ayrinti) -> bool ; görev başında ayarlanır
        self.sonuclar = {}
        self.onaylar = []
        self.onay_suresi = 0.0
        self._yamala()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True, name="freefall").start()
        asyncio.run_coroutine_threadsafe(self._sunucu(), self.loop).result(15)

    def _yamala(self):
        from freefall.server import dispatch
        from freefall.brain import loop as L
        kopru = self

        async def ask(gate, cmd, verdict):
            ozet = temiz(f"{cmd.raw}", 300)
            neden = temiz(getattr(verdict, "reason", "") or "", 300)
            kayit = {"komut": ozet, "neden": neden, "onay": False}
            kopru.onaylar.append(kayit)
            if kopru.sorucu is None:
                return False
            t = time.time()
            try:
                kayit["onay"] = bool(await asyncio.to_thread(kopru.sorucu, "bilgisayar", f"Ekranda kritik eylem: {ozet}",
                                                             f"Freefall bu adımı riskli buldu: {neden}"))
            finally:
                kopru.onay_suresi += time.time() - t  # kullanıcının düşündüğü süre görev süresinden düşmez
            return kayit["onay"]

        dispatch.WireGate.ask = ask
        orijinal = L.Brain.run

        async def run(brain, task):
            r = await orijinal(brain, task)
            kopru.sonuclar[task] = (r, list(brain.said))
            return r

        L.Brain.run = run

    async def _sunucu(self):
        from websockets.asyncio.server import serve
        from freefall.server import Hub
        self.hub = Hub(self.cfg)
        self.server = await serve(self.hub.websocket, "127.0.0.1", 0, max_size=8 << 20, origins=[None])
        self.port = self.server.sockets[0].getsockname()[1]

    async def _gorev(self, metin, uygulama, zaman_asimi, iptal, surus=False):
        args = [str(ayar.FREEFALL_CLIENT), "connect", "--brain", f"ws://127.0.0.1:{self.port}", "--confirm", "no", "--fps", "4"]
        if uygulama and surus:  # sürüş + hedef uygulama: gerçek fare/klavye, hedefleri erişilebilirlik ağacından
            args += ["--mode", "drive", "--drive-consent", "--target-app", uygulama, "--capture", "app", "--interrupt-on-input", "yes"]
        elif uygulama:  # arka plan: imleç oynamaz, kullanıcı çalışmaya devam edebilir
            args += ["--mode", "background", "--target-app", uygulama, "--capture", "app", "--interrupt-on-input", "no"]
        else:  # sürüş: gerçek fare/klavye; kullanıcı dokunursa durur (kontrol kullanıcıya geçer), Esc×2 her şeyi durdurur
            args += ["--mode", "drive", "--drive-consent", "--capture", "screen", "--full-display", "--interrupt-on-input", "yes"]
        once = set(self.hub.sessions)
        logp = ayar.EV / "freefall" / "istemci.log"
        bas = logp.stat().st_size if logp.exists() else 0
        log = open(logp, "a")
        log.write(f"\n===== {time.strftime('%F %T')} {metin[:200]}\n")
        log.flush()
        proc = await asyncio.create_subprocess_exec(*args, stdout=log, stderr=subprocess.STDOUT)
        s = None
        try:
            for _ in range(100):
                await asyncio.sleep(0.1)
                yeni = set(self.hub.sessions) - once
                if yeni:
                    s = yeni.pop()
                    break
            if s is None or not await s.ring.wait_first(8):
                log.flush()
                with open(logp, errors="replace") as fh:
                    fh.seek(bas)
                    kayit = fh.read()
                if "error capture_start" in kayit:  # hiçbir komut çalışmadı; pencere görünmüyor
                    return {"ekran_sonucu": "pencere_gorunmuyor", "yakalama_yok": True, "eylemler": [],
                            "neden": ["Uygulama penceresi ekranda görünmüyor (küçültülmüş, başka masaüstünde ya da başka ekranda)."]}
                raise AracHatasi("Freefall ekranı alamadı (Ekran Kaydı/Erişilebilirlik izni?). " + kayit[-600:])
            olaylar = []
            asil = s.emit

            async def emit(t, **kw):
                if t in ("error", "task.updated", "answer", "say"):
                    olaylar.append((t, json.dumps(kw, ensure_ascii=False, default=str)[:400]))
                return await asil(t, **kw)

            s.emit = emit
            t0 = time.time()
            tc = s.clock.now()
            await s.receive(json.dumps({"type": "input.text.append", "data": {"text": metin}}))
            while time.time() - t0 < zaman_asimi + self.onay_suresi:
                if iptal.is_set():
                    await s.stop(False)
                    break
                if s.job is not None and s.job.done():
                    break
                await asyncio.sleep(0.15)
            else:
                await s.stop(False)
            sonuc, said = self.sonuclar.pop(metin, (None, []))
            eylemler = [str(a[2])[:120] for a in list(s.acted) if a[0] >= tc]
            durum = getattr(sonuc, "status", "zaman_asimi" if time.time() - t0 >= zaman_asimi + self.onay_suresi else "kesildi")
            log.flush()
            with open(logp, errors="replace") as fh:
                fh.seek(bas)
                bu_gorev = fh.read()
            if any(not o.get("onay") for o in self.onaylar):
                durum = "onay_verilmedi"  # reddedilen adım yapılmadı: model "done" dese de iş tamamlanmış sayılmaz
            elif "nack user-input" in bu_gorev and durum in ("stopped", "kesildi"):
                durum = "kullanici_devraldi"
            neden = [x.split("] ", 1)[-1] for x in bu_gorev.splitlines() if " FAIL " in x or "Blocked by" in x or "error " in x]
            out = {"ekran_sonucu": durum,
                   "ozet": temiz(getattr(sonuc, "summary", "") or "", 400), "soylenen": [temiz(x, 300) for x in said[-3:]],
                   "eylemler": eylemler[-25:], "sure_sn": round(time.time() - t0, 1)}
            if sonuc is not None and sonuc.error:
                out["hata"] = temiz(sonuc.error, 300)
            hatalar = [o[1] for o in olaylar if o[0] == "error"]
            if hatalar:
                out["olaylar"] = hatalar[-3:]
            if neden and durum != "done":
                out["neden"] = [temiz(x, 200) for x in neden[-3:]]
                if any("Blocked by Window Server" in x or "Blocked by loginwindow" in x for x in neden):
                    out["neden"].append("Ekran kilitli/uyuyor ya da sistem katmanı pencerenin önünde olabilir.")
            # Yakalama hiç başlamadıysa (pencere başka masaüstünde/ekranda) hiçbir komut çalışmamıştır: güvenle yeniden denenebilir.
            return out
        finally:
            if s is not None:
                try:
                    await s.stop(False)
                except Exception:
                    pass
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), 5)
            except Exception:
                proc.kill()
            log.close()

    def gorev(self, metin, sorucu, uygulama=None, zaman_asimi=180, iptal=None, surus=False):
        self.sorucu = sorucu
        self.onaylar = []
        self.onay_suresi = 0.0
        iptal = iptal or threading.Event()
        try:
            f = asyncio.run_coroutine_threadsafe(self._gorev(metin, uygulama, zaman_asimi, iptal, surus), self.loop)
            r = f.result(zaman_asimi + 30)
        finally:
            self.sorucu = None
        if self.onaylar:
            r["onay_istenen"] = self.onaylar
        return r


def ekran_kilitli():
    try:
        r = subprocess.run(["ioreg", "-n", "Root", "-d1"], capture_output=True, text=True, timeout=5)
        if '"CGSSessionScreenIsLocked"=Yes' in r.stdout:
            return True
        return subprocess.run(["pgrep", "-x", "ScreenSaverEngine"], capture_output=True).returncode == 0
    except Exception:
        return False


@arac("cekirdek", "Bilgisayarı gerçekten kullanır: ekranı görür, fare ve klavyeyle herhangi bir uygulamada işlem yapar "
      "(tıklama, yazma, menüler, formlar, uygulamalar arası işler). Görevi kullanıcının istediği gibi, tek ve net bir hedef "
      "olarak yaz; kendi koşul ya da varsayımını ekleme (ör. 'Safari'de açık formda Ad alanına Ali yaz'). Görev bir "
      "uygulamanın içinde kalıyorsa uygulama adını ver. API/araçla yapılabilen işler için kullanma; yalnızca ekranı "
      "okumak/görmek için ekran_oku kullan. Arama/form için Enter yerine düğmeyi adıyla iste (ör. 'Ara düğmesine tıkla'): "
      "odak bilinmezse Enter gereksiz onay sorusuna yol açar. "
      "Gerçek fare/klavye kullanır; uygulama verilirse (ya da görevde adı geçerse) hedefler o uygulamanın erişilebilirlik "
      "ağacından bulunur, daha isabetlidir. Gönder/sil/öde gibi adımlar onaya tabidir.",
      yazar=True, gorev=("string", "ekranda yapılacak iş (tek hedef)"),
      uygulama=("string", "yalnız bu uygulamada arka planda çalış (isteğe bağlı)", False),
      zaman_asimi=("integer", "saniye (varsayılan 180)", False))
def bilgisayar(b, gorev, uygulama=None, zaman_asimi=180):
    if ekran_kilitli() or (b.mod == "test" and b.ek.get("ekran_kilitli_test")):
        raise AracHatasi("Ekran kilitli ya da ekran koruyucu açık: ekranda işlem yapılamaz. Başka yoldan (terminal/AppleScript) "
                         "deneme; kullanıcıya bildir.")
    if b.mod == "test" and b.ek.get("bilgisayar_test") and not uygulama:
        uygulama = "FixtureApp"  # test donanımı: ekran yalnız FixtureApp
    if b.mod != "test":
        uygulama = uygulama or hedef_uygulama(gorev)
    # Varsayılan: Drive (gerçek fare/klavye). Hedef uygulama biliniyorsa tıklama noktaları o uygulamanın
    # erişilebilirlik ağacından ve yalnız onun penceresinden (yüksek çözünürlük) bulunur; bilinmiyorsa tam ekran.
    # ayar.json'da "bilgisayar_arkaplan": true → imleç oynamadan arka planda çalışır.
    surus = not ayar.ayarlar().get("bilgisayar_arkaplan", False)
    if b.mod == "test":
        surus = bool(b.ek.get("surus_test"))
    if not ayar.FREEFALL_CLIENT.exists():
        raise AracHatasi("Freefall istemcisi derlenmemiş: bin/ajan kur")
    if b.mod == "test" and (not b.ek.get("bilgisayar_test") or (uygulama or "").lower() != "fixtureapp"):
        raise AracHatasi("Test modunda ekran yalnız FixtureApp içinde, arka planda kullanılır: uygulama='FixtureApp' ver.")
    b.durum(f"🖥  ekranda: {gorev[:80]}")
    import fcntl
    (ayar.EV / "freefall").mkdir(parents=True, exist_ok=True)
    kilit = open(ayar.EV / "freefall" / "ekran.kilit", "w")
    try:
        fcntl.flock(kilit, fcntl.LOCK_EX | fcntl.LOCK_NB)  # iki `ajan` süreci ekranı aynı anda sürmesin
    except OSError:
        kilit.close()
        raise AracHatasi("Ekran şu an başka bir ajan görevinde kullanılıyor; o bitince tekrar dene ya da kullanıcıya söyle.")
    try:
        sure = max(30, min(int(zaman_asimi or 180), 600))
        r = Kopru.al().gorev(gorev, b.izin.sor, uygulama, sure, b.iptal, surus=surus)
        if r.pop("yakalama_yok", False) and uygulama and not (b.iptal and b.iptal.is_set()):
            one_getir(uygulama)
            time.sleep(1.5)
            r = Kopru.al().gorev(gorev, b.izin.sor, uygulama, sure, b.iptal, surus=surus)
            r.pop("yakalama_yok", None)
            r["yeniden_deneme"] = "pencere görünmüyordu; uygulama öne getirilip bir kez daha denendi"
    finally:
        fcntl.flock(kilit, fcntl.LOCK_UN)
        kilit.close()
    r["mod"] = ("sürüş" if surus else "arka plan") + (f" · {uygulama}" if uygulama else " · tam ekran")
    r["dogrulandi"] = r["ekran_sonucu"] == "done"
    if r["ekran_sonucu"] == "onay_verilmedi":
        r["dogrulandi"] = False
        r["not"] = "Kritik adım için kullanıcı onay vermedi; o adım yapılmadı. Tekrar deneme, başka yoldan da yapma."
        return r
    if r["ekran_sonucu"] == "kullanici_devraldi":
        r["not"] = "Kullanıcı fareye/klavyeye dokundu; kontrol kullanıcıda. Tekrar deneme, kullanıcıya sor."
    elif r["ekran_sonucu"] == "pencere_gorunmuyor":
        r["not"] = ("Uygulamanın penceresi ekranda görünmüyor (küçültülmüş, başka masaüstünde ya da başka ekranda). "
                    "Kullanıcıdan pencereyi ana ekrana getirmesini iste; terminal/AppleScript ile dolanma.")
    elif r["ekran_sonucu"] not in ("done", "asked"):
        r["not"] = "Görev ekranda tamamlanamadı/doğrulanamadı. Aynı görevi aynen tekrarlama; ekran_oku ile durumu gör, farklı yol dene ya da kullanıcıya söyle."
    return r


def one_getir(uygulama):
    """Küçültülmüş pencereleri aç ve uygulamayı öne al (sabit komut; ad yalnız dize olarak geçer)."""
    ad = uygulama.replace("\\", "").replace('"', "")
    betik = (f'tell application "System Events" to tell process "{ad}"\n'
             '  set frontmost to true\n'
             '  repeat with w in windows\n'
             '    try\n      set value of attribute "AXMinimized" of w to false\n    end try\n'
             '  end repeat\nend tell')
    try:
        subprocess.run(["osascript", "-e", betik], capture_output=True, timeout=10)
    except Exception:
        pass
    subprocess.run(["open", "-a", uygulama], capture_output=True, timeout=20)


TR_ADLAR = {"notlar": "Notes", "takvim": "Calendar", "anımsatıcılar": "Reminders", "hatırlatıcılar": "Reminders",
            "mesajlar": "Messages", "posta": "Mail", "müzik": "Music", "fotoğraflar": "Photos", "hesap makinesi": "Calculator",
            "sistem ayarları": "System Settings", "ayarlar": "System Settings", "chrome": "Google Chrome",
            "önizleme": "Preview", "metin düzenleyici": "TextEdit", "terminal": "Terminal", "kestirmeler": "Shortcuts"}


def hedef_uygulama(gorev):
    """Görev metninde adı geçen tek bir çalışan uygulamayı bul (ör. 'Safari'de…', 'Notlar'da…'). Birden fazla ya da
    hiç yoksa None: tam ekran."""
    t = gorev.lower()
    try:
        r = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of every process whose background only is false'],
                           capture_output=True, text=True, timeout=5)
        calisan = [x.strip() for x in r.stdout.split(",") if x.strip()]
    except Exception:
        calisan = []
    gecer = lambda ad: re.search(r"(?<!\w)" + re.escape(ad.lower()) + r"(?!\w)", t) is not None
    bulunan = {a for a in calisan if len(a) > 2 and gecer(a)}
    for tr, en in TR_ADLAR.items():
        if gecer(tr) and en in calisan:
            bulunan.add(en)
    if not bulunan:  # çalışmayan ama kurulu bir uygulama adı geçiyorsa aç ve onu hedefle
        kurulu = {p.stem: p for d in ("/Applications", "/System/Applications", "/System/Applications/Utilities")
                  for p in Path(d).glob("*.app")}
        for tr, en in TR_ADLAR.items():
            if gecer(tr) and en in kurulu:
                bulunan.add(en)
        bulunan |= {a for a in kurulu if len(a) > 3 and gecer(a)}
        if len(bulunan) == 1:
            ad = next(iter(bulunan))
            subprocess.run(["open", "-a", ad], capture_output=True, timeout=20)
            time.sleep(2.5)
    if "Google Chrome" in bulunan:
        bulunan.discard("Chrome")
    return bulunan.pop() if len(bulunan) == 1 else None


def ocr_png(png: bytes):
    ikili = ayar.ROOT / "bin" / "ocr"
    if not ikili.exists():
        raise AracHatasi("OCR aracı derlenmemiş: bin/ajan kur")
    r = subprocess.run([str(ikili)], input=png, capture_output=True, timeout=60)
    if r.returncode != 0:
        raise AracHatasi("OCR başarısız")
    return json.loads(r.stdout)


@arac("mac", "Ekranı (ya da bir bölgesini) görüntüleyip üzerindeki yazıları konumlarıyla okur (Apple Vision OCR). "
      "Bilgisayar görevinden sonra sonucu doğrulamak için de kullan.",
      bolge=("string", "isteğe bağlı 'x,y,genişlik,yükseklik' (nokta)", False))
def ekran_oku(b, bolge=None):
    import tempfile
    if b.mod == "test" and not b.ek.get("bilgisayar_test"):
        raise AracHatasi("Test modunda ekran okunmaz.")
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        args = ["screencapture", "-x", "-t", "png"]
        if bolge:
            args += ["-R", bolge.replace(" ", "")]
        subprocess.run(args + [f.name], check=True, timeout=20)
        from PIL import Image
        im = Image.open(f.name)
        w, h = im.size
        if max(w, h) > 4096:
            im.thumbnail((4096, 4096))
            im.save(f.name)
        satirlar = ocr_png(Path(f.name).read_bytes())
    metin = "\n".join(f"{r['text']}  @({r['box'][0]:.2f},{r['box'][1]:.2f})" for r in satirlar if r["confidence"] > 0.3)
    return {"boyut": f"{w}x{h}", "metin": harici("ekran", metin, 8000),
            "not": "konumlar 0-1 arası (sol, üst)"}
