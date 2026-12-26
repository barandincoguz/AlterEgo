"""Freefall istemcisi çökerse, donarsa ya da açılamazsa görev yeniden açılan istemciyle sürer; hiçbir şey iki kez gönderilmez.
Köprü, Freefall sunucusu ve PID denetimi gerçektir. İstemci gerçek bir süreçtir ama ekrana dokunmaz (sahte_istemci.py)."""
import asyncio, atexit, json, os, shutil, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path
from types import SimpleNamespace

import pytest

(Path.home() / "AlterEgoTest").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="freefall-", dir=Path.home() / "AlterEgoTest"))
atexit.register(shutil.rmtree, TMP, True)
os.environ["ALTEREGO_EV"] = str(TMP / "ev")
os.environ["ALTEREGO_CALISMA"] = str(TMP / "is")
os.environ["ALTEREGO_IZLEME"] = "0"
(TMP / "is").mkdir()
(TMP / "ev").mkdir()
KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))

from alterego import araclar as A, izleme  # noqa: E402
from alterego.baglam import AracHatasi, Baglam  # noqa: E402
from alterego.izin import Izin  # noqa: E402

A.yukle_hepsi()
from alterego.araclar import bilgisayar as B  # noqa: E402

ARA = 'type #1 "fatura"\npress #2\n'
BEKLENEN = "Results for fatura"


@pytest.fixture
def ff(monkeypatch, tmp_path):
    """Gerçek Kopru + sahte istemci. ff.kur([istemci senaryoları], [beyin yanıtları]) sonra ff.calistir()."""
    from freefall.brain import loop as L
    from freefall.config import Config
    from freefall.providers.fake import FakeProvider
    from freefall.providers.openai_compatible import OpenAICompatibleProvider
    from freefall.server import dispatch, session
    import freefall.safety.acting  # noqa: F401
    monkeypatch.setattr(sys.modules["freefall.safety.acting"], "lock_path", lambda: tmp_path / "acting.lock")  # makinedeki gerçek ajan kilidi
    for nesne, ad in ((OpenAICompatibleProvider, "headers"), (OpenAICompatibleProvider, "stream"), (dispatch.WireGate, "ask"),
                      (L.Brain, "run"), (L.Brain, "_turn"), (L.Brain, "_decide"), (L.Brain, "_settle"), (L.Brain, "_early_done"),
                      (B.Kopru, "_yamalandi"), (B.Kopru, "_etkin_kopru")):
        monkeypatch.setattr(nesne, ad, getattr(nesne, ad))
    monkeypatch.setattr(B.Kopru, "_tek", None)
    monkeypatch.setattr(B.Kopru, "yapilandir", staticmethod(lambda s, anahtar=None: Config(
        provider="fake", decider="local", max_turns=6, max_seconds=60)))
    monkeypatch.setattr("freefall.decide.local.risk_level", lambda *a: 0)  # yalnız "Send" düğmesi, adı yüzünden sorulur
    monkeypatch.setattr(B, "ocr_png", lambda jpeg: [])
    monkeypatch.setattr(B, "ekran_kilitli", lambda: False)
    monkeypatch.setattr(B, "_istemci_args", lambda port, uygulama, surus: [
        sys.executable, str(KOK / "tests/sahte_istemci.py"), str(port), str(tmp_path)])
    monkeypatch.setattr(B.Kopru, "DONMA", 1.5, raising=False)
    izler = []
    monkeypatch.setattr(izleme, "olay", lambda ad, seviye="info", /, **k: izler.append((ad, k)))
    beyinler = []

    class FF(SimpleNamespace):
        def kur(self, istemciler, yanitlar):
            (tmp_path / "senaryo.json").write_text(json.dumps(istemciler))
            (tmp_path / "uygulama.json").write_text(json.dumps(dict(alan="", sonuc="No search yet", gonderilen=0, adim=0)))

            def saglayici(*_):
                p = FakeProvider(script=yanitlar[min(len(beyinler), len(yanitlar) - 1)])
                beyinler.append(p)
                return p
            monkeypatch.setattr(session, "get_provider", saglayici)
            self.kopru = B.Kopru.al()
            return self

        def calistir(self, gorev="Search for fatura", sorucu=lambda *a: True, zaman_asimi=30, beklenen=BEKLENEN, **k):
            return self.kopru.gorev(gorev, sorucu, "FixtureApp", zaman_asimi, beklenen=beklenen, **k)

        @property
        def pidler(self):
            y = tmp_path / "acilis"
            return [int(x) for x in y.read_text().split()] if y.exists() else []

        @property
        def komutlar(self):
            y = tmp_path / "komutlar"
            return [json.loads(s) for s in y.read_text().splitlines()] if y.exists() else []

        @property
        def uygulama(self):
            return json.loads((tmp_path / "uygulama.json").read_text())

        def istem(self, i):
            return "\n".join(str(m.content) for m in beyinler[i].calls[0]["messages"])
    f = FF(izler=izler, beyinler=beyinler, kopru=None)
    yield f
    for p in f.pidler:
        try:
            os.kill(p, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if f.kopru:
        f.kopru.loop.call_soon_threadsafe(f.kopru.loop.stop)


def _yasiyor(pid):
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(r) and not r.startswith("Z")


def test_saglam_istemci_tek_seferde_bitirir(ff):
    r = ff.kur(["saglam"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "done" and r["kanit"] == "AX", r
    assert len(ff.pidler) == 1 and not r.get("yeniden_acildi")
    assert [k for _, k in ff.komutlar] == ['type #1 "fatura"', "press #2"]


@pytest.mark.parametrize("bozulma,neden", [("ol:1", "kapandı"), ("don:1", "yanıt vermiyor")])
def test_istemci_ortada_bozulursa_yeniden_acilir_ve_is_biter(ff, bozulma, neden):
    """Çökme ve donma aynı yoldan onarılır: yeni istemci, kalınan yerden."""
    haber = []
    t = time.monotonic()
    r = ff.kur([bozulma, "saglam"], [ARA, "press #2\n"]).calistir(bildir=haber.append)
    assert r["ekran_sonucu"] == "done" and r["kanit"] == "AX", r
    assert r["yeniden_acildi"] == 1 and len(ff.pidler) == 2
    assert ff.komutlar == [[1, 'type #1 "fatura"'], [2, "press #2"]]  # yazma yinelenmedi
    assert r["eylemler"] == ['type #1 "fatura"', "press #2"]  # rapor iki istemcinin adımlarını birlikte verir
    assert 'type #1 \\"fatura\\"' in ff.istem(1) and "Do not repeat" in ff.istem(1)
    assert "Do not repeat" not in ff.istem(0)
    assert len(haber) == 1 and "yeniden aç" in haber[0]
    assert [k["neden"] for ad, k in ff.izler if ad == "freefall_koptu"] == [neden]
    assert not _yasiyor(ff.pidler[0]) and time.monotonic() - t < 12


def test_ekran_yakalama_durursa_yeniden_acilir_ve_sonuc_gorulur(ff):
    """İstemci yaşıyor, komutları uyguluyor ama artık kare göndermiyor: yeni istemci sonucu görür, adımlar yinelenmez."""
    r = ff.kur(["kare_kes:1", "saglam"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "done" and r["kanit"] == "AX" and r["yeniden_acildi"] == 1, r
    assert ff.komutlar == [[1, 'type #1 "fatura"'], [1, "press #2"]] and not _yasiyor(ff.pidler[0])
    assert [k["neden"] for ad, k in ff.izler if ad == "freefall_koptu"] == ["yanıt vermiyor"]


@pytest.mark.parametrize("bozulma", ["baslarken_ol", "baglanip_ol"])
def test_hic_komut_calismadan_olen_istemci_sessizce_yeniden_acilir(ff, bozulma):
    r = ff.kur([bozulma, "saglam"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "done" and r["yeniden_acildi"] == 1, r
    assert "Do not repeat" not in ff.istem(0)
    assert [k for _, k in ff.komutlar] == ['type #1 "fatura"', "press #2"]


def test_yaniti_gelmeyen_komut_ekranda_gorunuyorsa_yinelenmez(ff):
    """Düğmeye basıldı, sonuç çıktı, istemci onay gönderemeden öldü: ikinci istemci yalnız bakar."""
    r = ff.kur(["yanitsiz_ol:2", "saglam"], [ARA, "press #2\n"]).calistir()
    assert r["ekran_sonucu"] == "done" and r["kanit"] == "AX" and r["yeniden_acildi"] == 1, r
    assert ff.komutlar == [[1, 'type #1 "fatura"'], [1, "press #2"]]


def test_yaniti_gelmeyen_komut_beyne_belirsiz_diye_soylenir(ff):
    ff.kur(["yanitsiz_ol:1", "saglam"], [ARA, "press #2\n"]).calistir()
    assert "effect unknown" in ff.istem(1) and 'type #1 \\"fatura\\"' in ff.istem(1)


def test_surekli_olen_istemci_sinirli_kez_denenir_ve_durust_bildirilir(ff):
    r = ff.kur(["ol:1"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "koptu" and r["yeniden_acildi"] == 2, r
    assert len(ff.pidler) == 3 and r["eylemler"] == ['type #1 "fatura"'] * 3
    assert ff.kopru.istemci is None and not any(map(_yasiyor, ff.pidler))


def test_hic_acilamayan_istemci_hizla_ve_nedeniyle_bildirilir(ff):
    t = time.monotonic()
    with pytest.raises(AracHatasi, match="Freefall"):
        ff.kur(["baslarken_ol"], [ARA]).calistir()
    assert len(ff.pidler) == 3 and time.monotonic() - t < 12


def test_basarisiz_gorevden_sonra_kopru_kullanilabilir_kalir(ff):
    ff.kur(["ol:1", "ol:1", "ol:1", "saglam"], [ARA])
    assert ff.calistir()["ekran_sonucu"] == "koptu"
    assert B.Kopru.al() is ff.kopru
    assert ff.calistir()["ekran_sonucu"] == "done"


# ---- Güvenlik: yeniden açılma hiçbir şeyi iki kez yaptırmaz ----

def test_onaylanmis_adim_gonderildiyse_kendiliginden_surdurulmez(ff):
    sorular = []
    r = ff.kur(["ol:1", "saglam"], ["press #3\n"]).calistir(
        "Send it", sorucu=lambda *a: sorular.append(a) or True, beklenen=None)
    assert r["ekran_sonucu"] == "koptu" and r["belirsiz_onay"] == ["press #3"], r
    assert len(ff.pidler) == 1 and len(sorular) == 1 and ff.uygulama["gonderilen"] == 1


def test_uzun_onayli_adim_da_gonderilmis_sayilir(ff, monkeypatch):
    """Kısaltılan ya da temizlenen komut metni yüzünden onaylı adımın gönderildiği gözden kaçmaz."""
    asil = B.temiz
    monkeypatch.setattr(B, "temiz", lambda m, n=300: asil(m, n) if len(str(m)) > 60 else "kısaltılmış " + asil(m, n))
    r = ff.kur(["ol:1", "saglam"], ["press #3\n"]).calistir("Send it", beklenen=None)
    assert r["ekran_sonucu"] == "koptu" and r["belirsiz_onay"] and len(ff.pidler) == 1, r
    assert ff.uygulama["gonderilen"] == 1


@pytest.mark.parametrize("istemci,istem,beklenen,sonuc,kanit", [
    ("yanitsiz_ol:2", 'type #1 "fatura"\npress #2\n', BEKLENEN, "done", "AX"), ("ol:1", "press #3\n", "Sent", "koptu", None)],
    ids=["gorunuyor", "gorunmuyor"])
def test_onaylanmis_adimdan_sonra_beklenen_biliniyorsa_yalniz_bakilir(ff, monkeypatch, istemci, istem, beklenen, sonuc, kanit):
    """Beklenen sonuç ekranda görünüyorsa iş bitmiştir. Görünmüyorsa belirsiz bildirilir. İki durumda da yeni komut gitmez."""
    monkeypatch.setattr("freefall.decide.local.risk_level", lambda *a: 5)  # düğmeye basmak sorulur
    r = ff.kur([istemci, "saglam"], [istem]).calistir(beklenen=beklenen)
    assert r["onay_istenen"] and (r["ekran_sonucu"], r.get("kanit")) == (sonuc, kanit), r
    assert len(ff.pidler) == 2 and {i for i, _ in ff.komutlar} == {1}
    assert bool(r.get("belirsiz_onay")) == (sonuc == "koptu")


def test_kullanici_onayi_dusunurken_cokme_ret_sayilmaz(ff):
    """Soru ekrandayken istemci ölürse yanıt beklenir; komut hiç gitmediği için yeni istemcide yeniden sorulur."""
    sorular = []

    def sor(tur, baslik, ayrinti):
        sorular.append((ayrinti, len(ff.pidler)))
        time.sleep(1.2 if len(sorular) == 1 else 0)
        return True
    r = ff.kur(["sorarken_ol", "ol:1"], ["press #3\n"]).calistir("Send it", sorucu=sor, beklenen=None)
    assert [n for _, n in sorular] == [1, 2]  # ikinci istemci ilk yanıt gelmeden açılmadı
    assert "yeniden aç" in sorular[1][0] and "yeniden aç" not in sorular[0][0]
    assert ff.uygulama["gonderilen"] == 1 and r["ekran_sonucu"] == "koptu", r


def test_cokme_sirasinda_gelen_ret_gecerlidir(ff):
    r = ff.kur(["sorarken_ol", "saglam"], ["press #3\n"]).calistir(
        "Send it", sorucu=lambda *a: time.sleep(1) or False, beklenen=None)
    assert r["ekran_sonucu"] == "onay_verilmedi" and len(ff.pidler) == 1
    assert ff.uygulama["gonderilen"] == 0


def test_kullanici_devraldiysa_yeniden_acilmaz(ff):
    r = ff.kur(["devral:1", "saglam"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "kullanici_devraldi" and len(ff.pidler) == 1


def test_durdurulan_gorev_yeniden_acilmaz(ff):
    iptal = threading.Event()
    r = ff.kur(["ol:1", "saglam"], [ARA]).calistir(iptal=iptal, bildir=lambda _: iptal.set())
    assert r["ekran_sonucu"] == "kesildi" and len(ff.komutlar) == 1, r


def test_izin_eksigi_yeniden_denenmez(ff, monkeypatch):
    monkeypatch.setattr(B.Kopru, "KARE_BEKLE", 1, raising=False)
    r = ff.kur(["izin_yok"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "izin_yok" and len(ff.pidler) == 1


def test_ekran_kilitlendiyse_yeniden_acilmaz(ff, monkeypatch):
    monkeypatch.setattr(B, "ekran_kilitli", lambda: True)
    r = ff.kur(["don:1", "saglam"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "koptu" and len(ff.pidler) == 1 and "kilit" in " ".join(r["neden"])


# ---- Köprünün kendisi ----

def test_asili_kalan_baslangic_sureyi_asmaz(ff, monkeypatch):
    monkeypatch.setattr(B.Kopru, "BAGLANTI_BEKLE", 1, raising=False)
    r = ff.kur(["asili_kal", "saglam"], [ARA]).calistir()
    assert r["ekran_sonucu"] == "done" and r["yeniden_acildi"] == 1
    assert not _yasiyor(ff.pidler[0])


@pytest.mark.parametrize("ariza", ["durdu", "kilitli", "istemci_kaldi"])
def test_bozulan_kopru_sonraki_gorevde_yenilenir(ff, monkeypatch, ariza):
    """Eskiden bozulan köprü uygulama kapanana dek her ekran görevini reddediyordu."""
    monkeypatch.setattr(B.Kopru, "SAGLIK_BEKLE", 1, raising=False)
    eski = ff.kur(["saglam"], [ARA]).kopru
    kalan, birak = subprocess.Popen(["/bin/sleep", "60"]), threading.Event()
    try:
        if ariza == "durdu":
            eski.loop.call_soon_threadsafe(eski.loop.stop)
            time.sleep(.2)
        elif ariza == "kilitli":
            eski.loop.call_soon_threadsafe(birak.wait, 30)
        eski.istemci = SimpleNamespace(pid=kalan.pid, returncode=None)
        ff.kopru = B.Kopru.al()
        assert ff.kopru is not eski and kalan.wait(5) == -signal.SIGKILL
        assert ff.calistir()["ekran_sonucu"] == "done"
    finally:
        birak.set()
        kalan.kill()


def test_gorev_ortasinda_kilitlenen_kopru_sonraki_gorevi_engellemez(ff, monkeypatch):
    """Kilitli döngü Freefall'ın "aynı anda tek ajan" kilidini de elinde tutar: yeni köprü onu devralabilmeli."""
    monkeypatch.setattr(B.Kopru, "SAGLIK_BEKLE", 1, raising=False)
    monkeypatch.setattr(B.Kopru, "IPTAL_PAYI", .5)
    birak, iptal = threading.Event(), threading.Event()

    def sor(*_):
        ff.kopru.loop.call_soon_threadsafe(birak.wait, 30)
        iptal.set()
        return False
    try:
        r = ff.kur(["saglam"], ["press #3\n", ARA]).calistir("Send it", sorucu=sor, beklenen=None, iptal=iptal)
        assert r["ekran_sonucu"] == "kesildi"
        eski, ff.kopru = ff.kopru, B.Kopru.al()
        assert ff.kopru is not eski and not _yasiyor(ff.pidler[0])
        assert ff.calistir()["ekran_sonucu"] == "done"
    finally:
        birak.set()


def test_calistirilamayan_istemci_ne_yapilacagini_soyler(ff, monkeypatch, tmp_path):
    (tmp_path / "bozuk").write_text("x")
    monkeypatch.setattr(B, "_istemci_args", lambda *a: [str(tmp_path / "bozuk")])
    with pytest.raises(AracHatasi, match="alterego kur"):
        ff.kur(["saglam"], [ARA]).calistir()


@pytest.mark.parametrize("surus,beklenen", [(True, 1), (False, 0)])
def test_suruste_olen_istemcinin_basili_tuslari_birakilir(ff, monkeypatch, surus, beklenen):
    cagri = []
    monkeypatch.setattr(B, "_basili_birak", lambda: cagri.append(1), raising=False)
    monkeypatch.setattr(B, "_asn", lambda ad=None: "ASN:0x0-0x1")
    ff.kur(["ol:1", "saglam"], [ARA, "press #2\n"]).calistir(surus=surus)
    assert len(cagri) == beklenen


# ---- Aracın ajana söylediği ----

@pytest.mark.parametrize("ek,gecen,gecmeyen", [
    ({"eylemler": ["click #1"], "yeniden_acildi": 2}, "sadece_oku=true", "yeniden gönderme"),
    ({"eylemler": ["press #3"], "belirsiz_onay": ["press #3"]}, "yeniden gönderme", "kez yeniden açıldı"),
])
def test_arac_kopmayi_acikca_anlatir(monkeypatch, ek, gecen, gecmeyen):
    from alterego import ajan
    monkeypatch.setattr(B, "ekran_kilitli", lambda: False)
    monkeypatch.setattr(B, "izinler", lambda: None)
    verilen = {}
    monkeypatch.setattr(B.Kopru, "al", lambda: SimpleNamespace(
        gorev=lambda *a, **k: verilen.update(k) or {"ekran_sonucu": "koptu", "neden": ["kapandı"], **ek}))
    b = Baglam(izin=Izin(lambda *a: True), llm=None, dizin=TMP / "is")
    b.mod, durumlar = "test", []
    b.ek.update(bilgisayar_test=True)
    b.durum = durumlar.append
    r = A.KAYIT["bilgisayar"].fn(b, gorev="Ara", uygulama="FixtureApp")
    assert gecen in r["not"] and gecmeyen not in r["not"] and r["dogrulandi"] is False
    assert "koptu" in ajan.EKRAN_DURUMLARI
    verilen["bildir"]("Freefall yeniden açılıyor")
    assert "Freefall yeniden açılıyor" in durumlar[-1] and durumlar[-1].lstrip().startswith("🖥")


def test_basili_birak_yalniz_basili_olani_birakir(monkeypatch):
    """Gerçek CoreGraphics işlevleri çağrılır; olay gönderimi kaydedilir, sisteme gitmez."""
    giden = []
    B._basili_birak(durum=lambda tur, kod: (tur, kod) in {("tus", 55), ("fare", 0)}, gonder=lambda tur, kod: giden.append((tur, kod)))
    assert giden == [("tus", 55), ("fare", 0)]
    giden.clear()
    B._basili_birak(durum=lambda *a: False, gonder=lambda *a: giden.append(a))
    assert not giden
