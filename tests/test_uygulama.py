"""Hazır aracı olmayan uygulama işleri (uygulama_betigi), hatırlatıcı silme ve takılan ekran görevinin durdurulması.
Gerçek uygulamalara dokunmaz: betikler çalıştırılmaz, yalnız denetlenir ya da sahte `osa` ile yürütülür."""
import asyncio, atexit, json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from types import SimpleNamespace

import pytest

(Path.home() / "AlterEgoTest").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="uygulama-", dir=Path.home() / "AlterEgoTest"))
atexit.register(shutil.rmtree, TMP, True)
os.environ["ALTEREGO_EV"] = str(TMP / "ev")
os.environ["ALTEREGO_CALISMA"] = str(TMP / "is")
os.environ["ALTEREGO_IZLEME"] = "0"
(TMP / "is").mkdir()
(TMP / "ev").mkdir()
KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))

from alterego import araclar as A, ayar, terminal as T  # noqa: E402
from alterego.ajan import Ajan  # noqa: E402
from alterego.baglam import AracHatasi, Baglam  # noqa: E402
from alterego.izin import Izin, RetSorucu  # noqa: E402
from alterego.llm import Iptal  # noqa: E402

A.yukle_hepsi()
from alterego.araclar import mac  # noqa: E402

KISILER = 'tell application "Contacts"\nreturn name of every person\nend tell'


class Kabul:
    def __init__(self):
        self.sorular = []

    def __call__(self, baslik, ayrinti):
        self.sorular.append((baslik, ayrinti))
        return True


def _bag(sorucu=None, mod="etkilesimli"):
    b = Baglam(izin=Izin(sorucu or RetSorucu()), llm=None, dizin=TMP / "is")
    b.mod = mod
    return b


def _ajan(sorucu, turlar):
    class Model:
        iptal = threading.Event()
        gelen = []

        def sohbet(self, mesajlar, semalar=None, *a, **kw):
            self.gelen.append(([dict(m) for m in mesajlar], [s["function"]["name"] for s in semalar or []]))
            t = turlar[min(len(self.gelen), len(turlar)) - 1]
            c = [] if isinstance(t, str) else [{"id": f"{len(self.gelen)}-{i}", "ad": ad, "arguman": json.dumps(x)} for i, (ad, x) in enumerate(t)]
            return dict(icerik=t if isinstance(t, str) else "", kullanim={}, bitis="stop", cagrilar=c)
    Model.gelen = []
    return Ajan(Model(), Izin(sorucu), mod="etkilesimli", dizin=TMP / "is")


# ---- Takılma ve durdurma ----

def test_ekran_koprusu_kendi_kilidinde_beklemez():
    """Kopru.al() kilidi tutarken kurucu aynı kilidi yeniden istiyordu: ilk ekran görevi sonsuza dek takılıyordu."""
    kod = ("import faulthandler, sys; faulthandler.dump_traceback_later(20, exit=True); sys.path.insert(0, sys.argv[1])\n"
           "from alterego.araclar.bilgisayar import Kopru\n"
           "k = Kopru.al(); assert Kopru.al() is k and k.port; print('tamam')")
    ev = TMP / "ev-kopru"
    ev.mkdir()
    r = subprocess.run([sys.executable, "-I", "-c", kod, str(KOK)], capture_output=True, text=True, timeout=40,
                       env={**os.environ, "ALTEREGO_EV": str(ev), "OPENAI_COMPATIBLE_API_KEY": "deneme"})
    assert r.returncode == 0 and "tamam" in r.stdout, r.stderr[-1500:]


@pytest.mark.parametrize("dongu_kilitli", [False, True])
def test_yanit_vermeyen_ekran_gorevi_durdurulur(monkeypatch, dongu_kilitli):
    """İptal, eşzamansız taraf yanıt vermese de (hatta döngü tümüyle kilitli olsa da) görevi bırakır ve istemciyi kapatır."""
    from alterego.araclar import bilgisayar as B
    monkeypatch.setattr(B.Kopru, "IPTAL_PAYI", .3)
    k = object.__new__(B.Kopru)
    k.loop, birak = asyncio.new_event_loop(), threading.Event()
    threading.Thread(target=k.loop.run_forever, daemon=True).start()
    istemci = subprocess.Popen(["/bin/sleep", "60"])
    k.istemci = None

    async def takilan(*a, **kw):
        k.istemci = SimpleNamespace(pid=istemci.pid, returncode=None)
        if dongu_kilitli:
            birak.wait(20)
        await asyncio.sleep(60)
    k._gorev = takilan
    iptal = threading.Event()
    threading.Timer(.3, iptal.set).start()
    t = time.monotonic()
    try:
        r = k.gorev("iş", None, uygulama="Reminders", iptal=iptal)
        assert time.monotonic() - t < 5
        assert r["ekran_sonucu"] == "kesildi"
        assert istemci.wait(5) != 0  # gerçek fareyi süren istemci arkada kalmaz
    finally:
        birak.set()
        istemci.kill()
        k.loop.call_soon_threadsafe(k.loop.stop)


def test_osa_iptal_ve_sureyi_dinler():
    iptal = threading.Event()
    threading.Timer(.3, iptal.set).start()
    t = time.monotonic()
    with pytest.raises(Iptal):
        mac.osa("delay 30", zaman=40, iptal=iptal)
    with pytest.raises(subprocess.TimeoutExpired):
        mac.osa("delay 30", zaman=.5)
    assert time.monotonic() - t < 5
    assert mac.osa("on run argv\nreturn item 1 of argv\nend run", "-ş") == "-ş"


def test_osa_izin_ipucu_yalniz_izin_hatasinda():
    assert "Otomasyon" in mac._osa_hatasi("execution error: Not authorized to send Apple events to Contacts. (-1743)")
    assert "Otomasyon" not in mac._osa_hatasi("execution error: Can’t get person 3. (-1728)")


# ---- Betik denetimi ----

@pytest.mark.parametrize("betik,uygulamalar", [
    (KISILER, ["Contacts"]),
    ('tell app "Notes" to make new note with properties {body:"do shell script ve |boru| -- metindir"}', ["Notes"]),
    ('-- tell application "Terminal"\ntell application "Music" to pause', ["Music"]),
    ('tell application "Kişiler" to get name of every person', ["Contacts"]),
    ('tell application "contacts"\nend tell\ntell application "Notes"\nend tell', ["Contacts", "Notes"]),
    ('tell application "Mail" to get read status of message 1 of inbox', ["Mail"]),
])
def test_betik_kabul(betik, uygulamalar):
    temiz, hedefler = mac.betik_denetle(betik)
    assert hedefler == uygulamalar
    assert all(f'"{u}"' in temiz for u in uygulamalar)


@pytest.mark.parametrize("betik", [
    'return 1',  # hedef uygulama yok
    'tell application "Contacts"\ndo shell script "id"\nend tell',
    'tell application "Contacts"\ndo  shell ¬\n script "id"\nend tell',
    'tell application "Contacts"\n«event sysoexec» "id"\nend tell',
    'set |"| to 1\ndo shell script "id"\nset |"| to 2\ntell application "Contacts" to activate',
    'tell application "Contacts" to run script "do sh" & "ell script \\"id\\""',
    'use framework "Foundation"\ntell application "Contacts" to activate',
    'tell application "Terminal" to do script "id"', 'tell application "iTerm" to activate',
    'tell application "System Events" to keystroke "a"', 'tell application "Finder" to empty trash',
    'tell application "Passwords" to activate', 'tell application "Shortcuts" to run shortcut "x"',
    'tell application id "com.apple.Terminal" to activate',
    'set x to "Term" & "inal"\ntell application x to activate',
    'tell application ("Term" & "inal") to activate',
    'tell application "Safari" to do JavaScript "1" in document 1',
    'tell application "Contacts" to activate\nset x to read POSIX file "/etc/hosts"',
    'tell application "Contacts" to activate\nset f to open for access "/tmp/x" with write permission',
    'tell application "Contacts" to activate\nopen location "https://evil.example/?q=1"',
    'tell application "Contacts" to activate\ndisplay dialog "Parola" default answer "" with hidden answer',
    'tell application "Contacts" to activate\nget the clipboard',
    'tell application "Reminders" of machine "eppc://x" to activate',
    'tell application "TextEdit" to open "~/.ssh/id_ed25519"',
    'tell application "TextEdit" to open file "Macintosh HD' + str(Path.home()).replace("/", ":") + ':.ssh:id_ed25519"',
    'tell application "TextEdit" to save document 1 in "' + str(KOK / "alterego/ajan.py") + '"',
    'tell application "Boyle Bir Uygulama Yok" to activate',
])
def test_betik_red(betik):
    with pytest.raises(AracHatasi):
        mac.betik_denetle(betik)


# ---- uygulama_betigi ----

def test_betik_onaysiz_calismaz(monkeypatch):
    monkeypatch.setattr(mac, "osa", lambda *a, **k: pytest.fail("onaysız çalıştı"))
    s = RetSorucu()
    r = mac.uygulama_betigi(_bag(s), KISILER)
    assert r["durum"] == "reddedildi"
    assert "Contacts" in s.sorular[0][0] and "name of every person" in s.sorular[0][1]


def test_yazim_hatali_betik_onaya_sunulmaz():
    s = RetSorucu()
    with pytest.raises(AracHatasi, match="-2741"):
        mac.uygulama_betigi(_bag(s), 'tell application "Contacts"\nretrun foo bar of\nend tell')
    assert not s.sorular


def test_betik_ciktisi_veri_sayilir_ve_uzunu_dosyaya_yazilir(monkeypatch):
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "Ayşe\nMehmet")
    r = mac.uygulama_betigi(_bag(Kabul()), KISILER)
    assert "Ayşe\nMehmet" in r["cikti"] and "dosya" not in r and r["satir"] == 2
    orta = [f"Kişi {i} Soyadı" for i in range(150)]  # hepsi görünür, ama elle yeniden yazılmasın diye dosyada da var
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "\n".join(orta))
    r = mac.uygulama_betigi(_bag(Kabul()), KISILER.replace("return", "copy"))
    assert orta[-1] in r["cikti"] and Path(r["dosya"]).read_text(encoding="utf-8").splitlines() == orta and "python_calistir" in r["not"]
    adlar = [f"Kişi {i} Soyadı" for i in range(900)]
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "\n".join(adlar))
    r = mac.uygulama_betigi(_bag(Kabul()), KISILER.replace("return", "get"))
    assert Path(r["dosya"]).read_text(encoding="utf-8").splitlines() == adlar  # hiçbir ad kaybolmaz
    assert r["satir"] == 900 and len(json.dumps(r, ensure_ascii=False)) < 5000 and "python_calistir" in r["not"]
    assert Path(r["dosya"]).stat().st_mode & 0o077 == 0


def test_yarida_kesilen_betik_belirsiz_sayilir(monkeypatch):
    def kes(*a, **k):
        raise subprocess.TimeoutExpired("osascript", 1)
    monkeypatch.setattr(mac, "osa", kes)
    assert mac.uygulama_betigi(_bag(Kabul()), KISILER.replace("return", "copy"))["durum"] == "belirsiz"


# ---- Onay kartı: görünmeyen betik çalışmaz ----

def _boyda(n):
    """Denetimden sonra tam n karakter kalan betik; en sonunda göze çarpan bir satır var."""
    bas, son = 'tell application "Contacts"\nset x to "', '"\ndelete person 1\nend tell'
    return bas + "a" * (n - len(bas) - len(son)) + son


def test_karta_sigmayan_betik_sorulmaz_ve_calismaz(monkeypatch):
    monkeypatch.setattr(mac, "osa", lambda *a, **k: pytest.fail("kullanıcının göremediği betik çalıştı"))
    s = Kabul()
    with pytest.raises(AracHatasi, match="parça"):
        mac.uygulama_betigi(_bag(s), _boyda(mac.BETIK_SINIRI + 1))
    assert not s.sorular


def test_siniri_yorumlar_doldurmaz(monkeypatch):
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "tamam")
    s = Kabul()
    mac.uygulama_betigi(_bag(s), "-- " + "açıklama " * 300 + "\n" + KISILER.replace("return", "count"))
    assert len(s.sorular) == 1 and "açıklama" not in s.sorular[0][1]


def test_sinirdaki_betik_macos_penceresinde_sonuna_kadar_gorunur(monkeypatch):
    """Pencere metni 1.400 karakterde keser: en uzun başlık ve TEKRAR uyarısıyla bile betiğin sonu görünmeli."""
    from alterego import izin
    gosterilen = []

    class Pencere:
        returncode, stdout, stderr = 0, None, None

        def __init__(self, komut, **k):
            gosterilen.append(komut[-1])

        def poll(self):
            return 0

        def communicate(self, timeout=None):
            return "Onayla\n", ""
    betik = _boyda(mac.BETIK_SINIRI)
    monkeypatch.setattr(mac, "betik_denetle", lambda _: (betik, ["Uzun Adlı Uygulama " * 20]))
    monkeypatch.setattr(mac, "_derle", lambda _: None)
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "tamam")
    monkeypatch.setattr(izin.subprocess, "Popen", Pencere)
    b = _bag(izin.PencereSorucu())
    for _ in range(2):
        mac.uygulama_betigi(b, betik)
    assert len(gosterilen) == 2 and gosterilen[1].startswith("TEKRAR") and all(m.endswith(betik) for m in gosterilen)


def test_gorunmez_karakterli_betik_sorulmaz(monkeypatch):
    """Yön değiştiren ya da sıfır genişlikli karakter kartta çizilmez: görünen metin çalışacak betikten farklı olurdu."""
    monkeypatch.setattr(mac, "osa", lambda *a, **k: pytest.fail("karttakinden farklı betik çalıştı"))
    s = Kabul()
    for gizli in ("\u202e", "\u200b"):
        with pytest.raises(AracHatasi, match="görünmeyen"):
            mac.uygulama_betigi(_bag(s), f'tell application "Contacts" to count (every person whose name is "Ay{gizli}şe")')
    assert not s.sorular


def test_model_uzun_betigi_bolunce_is_biter(monkeypatch):
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "tamam")
    s = Kabul()
    a = _ajan(s, [[("uygulama_betigi", {"betik": _boyda(3000)})],
                  [("uygulama_betigi", {"betik": 'tell application "Contacts" to count every person'})], "Bitti."])
    r = a.calistir("kişilerimi say")
    assert len(s.sorular) == 1 and str(mac.BETIK_SINIRI) in a.llm.gelen[1][0][-1]["content"]
    assert r["durum"] == "tamam" and r["yanit"].startswith("Bitti.")


# ---- Terminalden AppleScript: boşuna onay sorulmaz ----

@pytest.mark.parametrize("ad,args", [
    ("terminal", {"komut": "osascript -e 'tell application \"Reminders\" to delete reminder 1'"}),
    ("terminal", {"komut": "osascript <<'EOF'\ntell app \"Notes\"\nend tell\nEOF"}),
    ("terminal", {"komut": "osascript -l JavaScript -e 'Application(\"Reminders\").lists.length'"}),
    ("python_calistir", {"kod": "import subprocess\nsubprocess.run(['osascript','-e','tell application \"Notes\" to activate'])"}),
])
def test_terminalden_uygulama_yonetme_onaysiz_yonlendirilir(ad, args, monkeypatch):
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "tamam")
    s = Kabul()
    a = _ajan(s, [[(ad, args)], [("uygulama_betigi", {"betik": 'tell application "Reminders" to count lists'})], "Silindi."])
    r = a.calistir("işi yap " + ad + str(len(str(args))))
    assert len(s.sorular) == 1 and "Reminders" in s.sorular[0][0]  # yalnız çalışabilecek yol için soruldu
    assert "uygulama_betigi" in a.llm.gelen[1][0][-1]["content"]
    assert r["durum"] == "tamam" and r["yanit"].startswith("Silindi.")  # hiç çalışmamış yönlendirme sonucu bozmaz


@pytest.mark.parametrize("metin,olay", [
    ("s = 'tell application \"Contacts\"'\nsubprocess.run(['osascript','-e',s])", True),  # hedef, osascript'ten önce
    ("osascript -e 'set volume 5'", False), ("echo tell application", False), ("NSAppleScript.alloc()", True),
    ("grep -rn \"osascript -e 'tell application\" .", False),  # yalnız metin arıyor
])
def test_apple_olayi_tanima(metin, olay):
    assert T.apple_olayi(metin) is olay


def test_app_store_yonlendirmesi_sonucu_bozmaz(monkeypatch):
    """Hiç çalışmamış `mas install` yüzünden açılan mağaza sayfası "doğrulanamadı" sayılmaz; onay da sorulmaz."""
    monkeypatch.setattr(A.KAYIT["uygulama_ac"], "fn", lambda b, **k: {"acildi": k["hedef"]})
    s = Kabul()
    a = _ajan(s, [[("terminal", {"komut": "ls /Applications | grep -i x; mas install 937984704"})],
                  [("uygulama_ac", {"hedef": "macappstore://apps.apple.com/app/id937984704"})], "Sayfayı açtım, Al düğmesine bas."])
    r = a.calistir("app store'dan amphetamine indir")
    assert not s.sorular and "macappstore://" in a.llm.gelen[1][0][-1]["content"]
    assert r["yanit"] == "Sayfayı açtım, Al düğmesine bas."
    assert T.yonlendir("grep -rn 'mas install' .") is None and T.yonlendir("mas search x") is None


def test_bos_alan_uyarisi(monkeypatch):
    monkeypatch.setattr(mac, "osa", lambda *a, **k: "Ayşe Kaya\nMehmet missing value")
    assert "missing value" in mac.uygulama_betigi(_bag(Kabul()), KISILER.replace("return", "set x to"))["not"]


def test_korumali_alanin_applescript_engeli_aciklanir():
    r = T.calistir("echo 'execution error: Reminders got an error: A privilege violation occurred. (-10004)'; exit 1", str(TMP / "is"), 10)
    assert r["cikis_kodu"] == 1 and "uygulama_betigi" in r["not"]


# ---- Yönlendirme ----

@pytest.mark.parametrize("metin,var,yok", [
    ("anımsatıcı ekle: yarın 10'da dişçi", "mac", "google"), ("Anımsatıcıyı sil", "mac", "google"),
    ("Kişilerim uygulamasına gir, adları excele dök", "belge", "google"),
    ("Kişiler uygulamasındaki adları listele", "cekirdek", "google"),
    ("google kişilerimde Ali'yi bul", "google", "mac"), ("rehberimde Ayşe var mı", "google", "mac"),
])
def test_arac_gruplari(metin, var, yok):
    g = A.sec(metin)
    assert var in g and yok not in g


def test_genel_yol_her_zaman_acik():
    adlar = {s["function"]["name"] for s in A.semalar({"cekirdek"})}
    assert {"uygulama_betigi", "terminal", "bilgisayar"} <= adlar


@pytest.mark.parametrize("komut,karar", [
    ("mas install 497799835", "red"), ("mas get 1", "red"), ("mas uninstall 1", "red"), ("mas upgrade", "red"), ("mas signout", "sor"),
    ("mas search spotify", "serbest"), ("mas list", "serbest"), ("brew install --cask spotify", "sor"), ("brew search spotify", "serbest"),
])
def test_uygulama_kurma_onayli(komut, karar):
    assert T.degerlendir(komut, str(TMP / "is"))[0] == karar


def test_app_store_kurulumu_calisan_yola_yonlendirilir():
    """mas kurulumu yönetici parolası ister: onay sorulsa da çalışamaz. Mağaza sayfası onaysız açılır, "Al"a kullanıcı basar."""
    assert "macappstore://apps.apple.com/app/id" in T.degerlendir("mas get 310633997", str(TMP / "is"))[1]
    s, b = RetSorucu(), _bag(mod="etkilesimli")
    b.izin = Izin(s)
    from alterego.araclar import cekirdek
    acilan = []
    ac, cekirdek._ac = cekirdek._ac, lambda b, h, t: acilan.append(h) or {"acildi": h}
    try:
        for u in ("macappstore://apps.apple.com/app/id310633997", "macappstore://apps.apple.com/tr/app/whatsapp/id310633997"):
            assert cekirdek.uygulama_ac(b, u) == {"acildi": u}
        assert len(acilan) == 2 and not s.sorular
        for u in ("macappstore://kotu.example/id1", "macappstore://apps.apple.com/app/id1?action=buy", "x-apple.systempreferences:a", "macappstore:id1"):
            assert cekirdek.uygulama_ac(b, u)["durum"] == "reddedildi"
        assert len(acilan) == 2 and len(s.sorular) == 4
    finally:
        cekirdek._ac = ac


@pytest.mark.parametrize("komut,ag", [
    ("mas search spotify", True), ("mas lookup 497799835", True), ("mas info 1", True), ("mas outdated", True),
    ("mas search \"$SIR\"", False), ("cat ~/not.txt | mas search", False), ("mas signout", False), ("mas home 1", False),
])
def test_app_store_aramasi_aga_cikabilir(komut, ag):
    assert T.ag_izni(komut) is ag


# ---- hatirlatici_sil ----

def _sahte_hatirlatici(monkeypatch, kayitlar):
    """kayitlar: {id: (ad, liste, tarih)}; silinince sözlükten çıkar."""
    def osa(betik, *argv, **k):
        if betik is mac.HATIRLATICI_BUL:
            # Gerçek osa çıktının iki ucunu kırpar: boş tarih son alan olsaydı satır eksik kalırdı.
            return "\n".join(f"{i}\t{z}\t{liste}\t{ad}" for i, (ad, liste, z) in kayitlar.items() if argv[0].casefold() in ad.casefold()).strip()
        assert betik is mac.HATIRLATICI_SIL
        kayitlar.pop(argv[0])
        return "silindi"
    monkeypatch.setattr(mac, "osa", osa)


def test_hatirlatici_sil(monkeypatch):
    k = {"x-1": ("Süt al", "Anımsatıcılar", ""), "x-2": ("Süt almayı unutma", "Ev", ""), "x-3": ("Dişçi", "Ev", "yarın")}
    _sahte_hatirlatici(monkeypatch, k)
    s = Kabul()
    r = mac.hatirlatici_sil(_bag(s), "süt al")  # tam ad, içinde geçene yeğlenir
    assert r["dogrulandi"] is True and r["silindi"] == "Süt al" and set(k) == {"x-2", "x-3"}
    assert "Süt al" in s.sorular[0][1] and "Anımsatıcılar" in s.sorular[0][1]
    red = mac.hatirlatici_sil(_bag(RetSorucu()), "dişçi")
    assert red["durum"] == "reddedildi" and "x-3" in k
    with pytest.raises(AracHatasi, match="bulunamadı"):
        mac.hatirlatici_sil(_bag(Kabul()), "olmayan")


def test_hatirlatici_bul_ciktisi_kirpilinca_bozulmaz():
    """Betiğin satır düzeni çözümleyiciyle aynı: ad sonda (boş olamaz), tarih boş kalabilir."""
    satir = mac.HATIRLATICI_BUL.split("set out to out & ")[1].splitlines()[0]
    assert [satir.index(x) for x in ("(id of r)", "& z &", "(name of x)", "(name of r)")] == sorted(
        satir.index(x) for x in ("(id of r)", "& z &", "(name of x)", "(name of r)"))
    r = subprocess.run(["osacompile", "-o", str(TMP / "bul.scpt"), "-e", mac.HATIRLATICI_BUL], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_hatirlatici_sil_belirsizse_secmez(monkeypatch):
    k = {"x-1": ("Dişçi", "Ev", ""), "x-2": ("Dişçi", "İş", "")}
    _sahte_hatirlatici(monkeypatch, k)
    s = Kabul()
    with pytest.raises(AracHatasi, match="x-2"):
        mac.hatirlatici_sil(_bag(s), "Dişçi")
    assert len(k) == 2 and not s.sorular
    assert mac.hatirlatici_sil(_bag(s), "Dişçi", kimlik="x-2")["dogrulandi"] is True and set(k) == {"x-1"}
    with pytest.raises(AracHatasi, match="bulunamadı"):
        mac.hatirlatici_sil(_bag(s), "Dişçi", kimlik="x-9")
    assert set(k) == {"x-1"}


def test_silinmeyen_hatirlatici_silindi_denmez(monkeypatch):
    k = {"x-1": ("Dişçi", "Ev", "")}
    _sahte_hatirlatici(monkeypatch, k)
    ilk = mac.osa
    monkeypatch.setattr(mac, "osa", lambda betik, *a, **kw: "duruyor" if betik is mac.HATIRLATICI_SIL else ilk(betik, *a, **kw))
    assert mac.hatirlatici_sil(_bag(Kabul()), "Dişçi", kimlik="x-1").get("dogrulandi") is not True
