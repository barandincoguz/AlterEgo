"""Batch 5 regresyon testleri: zamanla, bugun, stdio köprüsü, CLI ve betikler."""
import atexit
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

(Path.home() / "AlterEgoTest").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="stdio-zam-", dir=Path.home() / "AlterEgoTest"))
atexit.register(shutil.rmtree, TMP, True)
os.environ["ALTEREGO_EV"] = str(TMP / "ev")
os.environ["ALTEREGO_CALISMA"] = str(TMP / "is")
os.environ["ALTEREGO_IZLEME"] = "0"
(TMP / "ev").mkdir(parents=True, exist_ok=True)
(TMP / "is").mkdir(parents=True, exist_ok=True)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from alterego import __main__ as M  # noqa: E402
from alterego import ayar, bugun, stdio  # noqa: E402
from alterego.araclar import zamanla  # noqa: E402
from alterego.baglam import AracHatasi, Baglam  # noqa: E402


def _bag(mod="test"):
    return Baglam(izin=None, llm=None, mod=mod, dizin=TMP / "is")


def _satirlar(k):
    with k.kilit:
        return [json.loads(s) for s in k.cikis.getvalue().splitlines() if s.strip()]


# ---------- Z1, D10, Z2 ----------
@pytest.mark.parametrize("kotu_id", ["../ayar", "a/b", "", "x" * 65, "a b", "..", "id;rm"])
def test_z1_zamanli_sil_ve_cli_traversal_reddedilir(kotu_id, monkeypatch, capsys):
    # Dışarıda hedef dosya oluştur; asla silinmemeli / okunmamalı.
    dis = ayar.EV / "ayar.json"
    dis.parent.mkdir(parents=True, exist_ok=True)
    dis.write_text(json.dumps({"istek": "kotu"}))
    with pytest.raises(AracHatasi):
        zamanla.zamanli_sil(_bag("test"), kotu_id)
    assert dis.exists()
    monkeypatch.setattr(M, "kur_ajan", lambda *a: pytest.fail("ajan çalışmamalı"))
    assert M.zamanli(kotu_id) != 0
    assert dis.exists()


@pytest.mark.parametrize("kotu_tarih", ["2026-02-30", "2026-13-01", "bozuk", "2020-01-01", "2026-1-5", "+2030-01-01"])
def test_d10_gorev_zamanla_gecersiz_ve_gecmis_tarihi_reddeder(kotu_tarih):
    with pytest.raises(AracHatasi):
        zamanla.gorev_zamanla(_bag("test"), "Özetle", "09:00", tarih=kotu_tarih)


def test_d10_ileri_tarihli_gorev_erken_calismaz_ve_kayit_kalir(monkeypatch):
    hedef = (dt.date.today() + dt.timedelta(days=365)).isoformat()
    cagrilar = []
    monkeypatch.setattr(M, "kur_ajan", lambda *a: cagrilar.append("kur") or SimpleNamespace(calistir=lambda x: {"durum": "yanit", "yanit": "ok"}, bekle=lambda: None))
    monkeypatch.setattr(M.subprocess, "run", lambda *a, **k: cagrilar.append(("sp", a[0])) or SimpleNamespace(returncode=0, stderr=""))
    r = zamanla.gorev_zamanla(_bag("test"), "Gelecek görev", "10:30", tarih=hedef)
    gid = r["zamanlandi"]
    kayit = zamanla.dizin() / f"{gid}.json"
    assert M.zamanli(gid) == 0
    assert cagrilar == []
    assert kayit.exists()


def test_d10_bugunku_tek_seferlik_gorev_once_calisir_sonra_silinir(monkeypatch, tmp_path):
    from alterego.araclar import mac
    monkeypatch.setattr(zamanla, "LA", tmp_path / "LaunchAgents")
    zamanla.LA.mkdir(parents=True)
    bugun_str = dt.date.today().isoformat()
    olaylar = []
    monkeypatch.setattr(M.subprocess, "run", lambda cmd, **kw: (
        olaylar.append(("bootout", cmd)) if "bootout" in cmd else None
    ) or SimpleNamespace(returncode=0, stderr=""))
    monkeypatch.setattr(mac, "osa", lambda *a, **k: None)

    r = zamanla.gorev_zamanla(_bag("test"), "Bugünkü görev", "23:59", tarih=bugun_str)
    gid = r["zamanlandi"]
    kayit = zamanla.dizin() / f"{gid}.json"
    plist = zamanla.LA / f"tr.alterego.gorev.{gid}.plist"
    plist.write_bytes(b"plist")

    def sahte_kur(*a):
        def calistir(istek):
            olaylar.append(("calisti", kayit.exists(), plist.exists()))
            return {"durum": "yanit", "yanit": "tamam"}
        return SimpleNamespace(calistir=calistir, bekle=lambda: None)

    monkeypatch.setattr(M, "kur_ajan", sahte_kur)
    assert M.zamanli(gid) == 0
    assert olaylar[0] == ("calisti", False, False)
    assert any(x[0] == "bootout" for x in olaylar)
    assert not kayit.exists()
    assert not plist.exists()


def test_d10_zamanli_eski_ve_bozuk_tarih(monkeypatch, tmp_path):
    from alterego.araclar import mac
    monkeypatch.setattr(zamanla, "LA", tmp_path / "LaunchAgents")
    zamanla.LA.mkdir(parents=True)
    monkeypatch.setattr(mac, "osa", lambda *a, **k: None)

    # Eski YYYY-M-D biçiminde gelecekteki tarih: çalışmaz ve kayıt kalır.
    ileri = dt.date.today() + dt.timedelta(days=365)
    gid_eski_ileri = "eski-ileri-1"
    kayit_ileri = zamanla.dizin() / f"{gid_eski_ileri}.json"
    kayit_ileri.write_text(json.dumps({"id": gid_eski_ileri, "istek": "Gelecek", "tarih": f"{ileri.year}-{ileri.month}-{ileri.day}"}), encoding="utf-8")
    monkeypatch.setattr(M, "kur_ajan", lambda *a: pytest.fail("gelecek görev çalışmamalı"))
    assert M.zamanli(gid_eski_ileri) == 0
    assert kayit_ileri.exists()

    # Eski YYYY-M-D biçiminde bugünkü tarih: çalışır ve ardından silinir.
    bugun_t = dt.date.today()
    gid_eski_bugun = "eski-bugun-1"
    kayit_bugun = zamanla.dizin() / f"{gid_eski_bugun}.json"
    kayit_bugun.write_text(json.dumps({"id": gid_eski_bugun, "istek": "Bugün", "tarih": f"{bugun_t.year}-{bugun_t.month}-{bugun_t.day}"}), encoding="utf-8")
    bootoutlar = []
    monkeypatch.setattr(M.subprocess, "run", lambda cmd, **kw: bootoutlar.append(cmd) or SimpleNamespace(returncode=0, stderr=""))
    calisti = []
    monkeypatch.setattr(M, "kur_ajan", lambda *a: SimpleNamespace(calistir=lambda i: calisti.append(i) or {"durum": "yanit", "yanit": "ok"}, bekle=lambda: None))
    assert M.zamanli(gid_eski_bugun) == 0
    assert calisti == ["Bugün"]
    assert not kayit_bugun.exists()
    assert bootoutlar

    # Gerçekten geçersiz tarihler: çökmeden hata sonucu yazılır, kayıt temizlenir ve bootout çağrılır.
    monkeypatch.setattr(M, "kur_ajan", lambda *a: pytest.fail("bozuk tarihli görev çalışmamalı"))
    for idx, bozuk in enumerate(("bozuk", "2026-02-30", 12345)):
        gid_bozuk = f"bozuk-tarih-{idx}"
        kayit_bozuk = zamanla.dizin() / f"{gid_bozuk}.json"
        kayit_bozuk.write_text(json.dumps({"id": gid_bozuk, "istek": "Bozuk", "tarih": bozuk}), encoding="utf-8")
        bootoutlar.clear()
        assert M.zamanli(gid_bozuk) == 1
        assert not kayit_bozuk.exists()
        assert bootoutlar
        sonuclar = list((ayar.EV / "sonuclar").glob(f"*-{gid_bozuk}.md"))
        assert sonuclar and "Zamanlanmış görev tarihi geçersiz." in sonuclar[0].read_text(encoding="utf-8")


def test_z2_bootstrap_hatasinda_dosyalar_temizlenir(monkeypatch, tmp_path):
    monkeypatch.setattr(zamanla, "LA", tmp_path / "LaunchAgents")
    monkeypatch.setattr(zamanla.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=5, stderr="hata"))
    once = set(zamanla.dizin().glob("*.json"))
    with pytest.raises(AracHatasi, match="launchd"):
        b = _bag("etkilesimli")
        b.izin = SimpleNamespace(kritik=lambda tur, baslik, ayrinti, veri, fn: {"sonuc": fn()})  # onaylandı
        zamanla.gorev_zamanla(b, "Test görev", "09:00")
    assert set(zamanla.dizin().glob("*.json")) == once
    assert list(zamanla.LA.glob("*.plist")) == []


# ---------- D11 ----------
def test_d11_bugun_beklenmeyen_sema_hata_doner(monkeypatch):
    from alterego.araclar import google, mac

    # Google boş listeyi yanıta koymaz: {} ve yalnız takvim bilgisi boş gündür (test_teslim.py).
    for kotu in ({"newEvents": [{"title": "X"}]}, {"events": ["kotu"]}, "metin", None):
        class Sahte:
            def __init__(self, u):
                self.u = u

            def cagir(self, ad, veri, **k):
                return kotu if self.u == "takvim" else {}

        monkeypatch.setattr(google, "bagli_mi", lambda: True)
        monkeypatch.setattr(google, "istemci", Sahte)
        monkeypatch.setattr(mac, "hatirlatici_satirlari", lambda **k: [])
        o = bugun.bugun_ozeti()
        assert o["takvim"] == {"durum": "hata"}, kotu
        assert o["posta"] == {"durum": "tamam", "sayi": 0, "ilk": []}

    # Teyitli boş takvim tamam döner.
    class Bos:
        def __init__(self, u):
            self.u = u

        def cagir(self, ad, veri, **k):
            return {"events": []} if self.u == "takvim" else {"unknown": []}

    monkeypatch.setattr(google, "istemci", Bos)
    o = bugun.bugun_ozeti()
    assert o["takvim"] == {"durum": "tamam", "etkinlikler": []}
    assert o["posta"] == {"durum": "hata"}

    # Posta listesi tamamen geçersiz elemanlardan oluşursa hata döner.
    with pytest.raises(ValueError, match="şema"):
        bugun._liste({"x": 1}, "events")

    class BozukPosta:
        def __init__(self, u):
            self.u = u

        def cagir(self, ad, veri, **k):
            return {"events": []} if self.u == "takvim" else {"threads": ["kotu"]}

    monkeypatch.setattr(google, "istemci", BozukPosta)
    assert bugun.bugun_ozeti()["posta"] == {"durum": "hata"}


# ---------- S1..S7 + BUG-10 ----------
def _sahte_kopru(monkeypatch, ajan=None):
    if ajan is None:
        ajan = SimpleNamespace(
            gecmis=[],
            oturum_gruplar=set(),
            ozel=False,
            ozel_gecmis=False,
            hafiza=None,
            bekle=lambda: None,
            calistir=lambda *a, **k: {"durum": "yanit", "yanit": "ok"},
        )
    monkeypatch.setattr(stdio, "kur_ajan", lambda *a: ajan)
    k = stdio.Kopru(io.StringIO())
    return k, ajan


def test_s1_seciliyor_sohbet_ve_anahtar_sil_reddedilir(monkeypatch):
    from alterego import deneme, saglayici
    k, _ = _sahte_kopru(monkeypatch)
    dur = threading.Event()
    bitti = threading.Event()
    baslat_cagri = []
    monkeypatch.setattr(stdio, "_model_baslat", lambda: baslat_cagri.append(True))

    def sahte_sec(*a, **kw):
        try:
            dur.wait(3)
            return saglayici.yerel_secim()
        finally:
            bitti.set()

    monkeypatch.setattr(deneme, "sec", sahte_sec)
    k.al({"tur": "model_sec", "istek": "m1", "saglayici": "openrouter", "model": "a/b"})
    k.al({"tur": "sohbet", "istek": "s1", "metin": "merhaba"})
    k.al({"tur": "model_anahtar_sil", "istek": "d1", "saglayici": "openrouter"})
    sat = {s["istek"]: s for s in _satirlar(k)}
    assert sat["s1"]["tur"] == "hata"
    assert sat["d1"]["tur"] == "hata"
    dur.set()
    assert bitti.wait(3)
    son = time.monotonic() + 3
    while time.monotonic() < son:
        if any(s["istek"] == "m1" for s in _satirlar(k)):
            break
        time.sleep(0.01)
    assert any(s["istek"] == "m1" and s["tur"] == "model_secildi" for s in _satirlar(k))
    assert baslat_cagri == [True]

    # Görev sürerken anahtar silme reddedilir.
    k2, _ = _sahte_kopru(monkeypatch)
    k2.istek = "aktif"
    k2.al({"tur": "model_anahtar_sil", "istek": "d2", "saglayici": "openrouter"})
    assert _satirlar(k2)[-1]["tur"] == "hata"


def test_s2_gecmis_yukle_buyuk_satir_ve_transport_hata_kimligi(monkeypatch):
    k, ajan = _sahte_kopru(monkeypatch)
    buyuk_gecmis = {
        "tur": "gecmis_yukle",
        "istek": "gy1",
        "turlar": [{"kullanici": "a" * 15000, "asistan": "b" * 15000}] * 3,
    }
    satir_gy = json.dumps(buyuk_gecmis)
    assert len(satir_gy) > stdio._MAX_SATIR
    assert len(satir_gy) <= 524288
    normal_uzun = json.dumps({"tur": "yeni", "istek": "u1", "ek": "z" * (stdio._MAX_SATIR + 100)})
    cok_uzun = json.dumps({"tur": "gecmis_yukle", "istek": "gy2", "ek": "z" * 524288})
    giris = io.StringIO(satir_gy + "\n" + normal_uzun + "\n" + cok_uzun + "\n{bozuk\n{\"tur\":\"yeni\",\"istek\":\"ok\"}\n")
    cikis = io.StringIO()
    monkeypatch.setattr(sys, "stdin", giris)
    monkeypatch.setattr(sys, "stdout", cikis)
    stdio.baslat()
    sat = [json.loads(s) for s in cikis.getvalue().splitlines() if s.strip()]
    assert sat[0]["tur"] == "gecmis_yuklendi" and sat[0]["istek"] == "gy1"
    assert sat[1]["tur"] == "hata" and sat[1]["kod"] == "cok_uzun"
    assert sat[2]["tur"] == "hata" and sat[2]["kod"] == "cok_uzun"
    assert sat[3]["tur"] == "hata" and sat[3]["kod"] == "gecersiz_json"
    assert sat[4]["tur"] == "yeni" and sat[4]["istek"] == "ok"


def test_s2_transport_hatasi_aktif_istegi_ezmez(monkeypatch):
    monkeypatch.setattr(stdio, "kur_ajan", lambda *a: SimpleNamespace(
        gecmis=[], oturum_gruplar=set(), ozel=False, ozel_gecmis=False, hafiza=None, bekle=lambda: None,
        calistir=lambda *a, **k: (time.sleep(0.2) or {"durum": "yanit", "yanit": "ok"}),
    ))
    giris = io.StringIO('{"tur":"sohbet","istek":"gorev9","metin":"selam"}\n{bozuk\n' + ("x" * (stdio._MAX_SATIR + 5)) + "\n")
    cikis = io.StringIO()
    monkeypatch.setattr(sys, "stdin", giris)
    monkeypatch.setattr(sys, "stdout", cikis)
    stdio.baslat()
    sat = [json.loads(s) for s in cikis.getvalue().splitlines() if s.strip()]
    hatalar = [s for s in sat if s["tur"] == "hata"]
    assert len(hatalar) == 2
    assert all(h["istek"] != "gorev9" for h in hatalar)


def test_s3_gec_is_akisi_olayi_yeni_gorevi_calmaz(monkeypatch):
    k, _ = _sahte_kopru(monkeypatch)
    k.istek = "i1"
    k.olay("istek", {"gorev": "g1"})
    k.istek = "i2"
    k.olay("istek", {"gorev": "g2"})
    k.olay("is_akisi", {"gorev": "g1"})
    k.olay("is_akisi_hata", {"gorev": "bilinmeyen"})
    sat = [s for s in _satirlar(k) if s.get("olay") in ("is_akisi", "is_akisi_hata")]
    assert sat[0]["istek"] == "i1"
    assert sat[1]["istek"] not in ("i1", "i2")


def test_s4_sistem_durumu_ve_hafiza_kilidi_tutmaz(monkeypatch):
    basladi = threading.Event()
    birak = threading.Event()

    def yavas_durum():
        basladi.set()
        birak.wait(3)
        return {"omlx": False}

    class YavasHafiza:
        def ara(self, *a, **kw):
            basladi.set()
            birak.wait(3)
            return []

    k, _ = _sahte_kopru(monkeypatch, ajan=SimpleNamespace(
        gecmis=[], oturum_gruplar=set(), ozel=False, ozel_gecmis=False, hafiza=YavasHafiza(), bekle=lambda: None,
    ))
    monkeypatch.setattr(stdio, "_sistem_durumu", yavas_durum)

    for mesaj in ({"tur": "sistem_durumu", "istek": "sd1"}, {"tur": "hafiza", "istek": "h1", "sorgu": "test"}):
        basladi.clear()
        birak.clear()
        t = threading.Thread(target=k.al, args=(mesaj,))
        t.start()
        assert basladi.wait(2)
        alinabilir = k.kilit.acquire(timeout=0.3)
        if alinabilir:
            k.kilit.release()
        birak.set()
        t.join(2)
        assert alinabilir, f"{mesaj['tur']} self.kilit'i bloke etti"


def test_s5_s7_daemon_thread_broken_pipe_ve_istek_temizligi(monkeypatch):
    basla = threading.Event()
    cik = threading.Event()

    def yavas(*a, **k):
        basla.set()
        cik.wait(3)
        return {"durum": "yanit", "yanit": "ok"}

    k, _ = _sahte_kopru(monkeypatch, ajan=SimpleNamespace(
        gecmis=[], oturum_gruplar=set(), ozel=False, ozel_gecmis=False, hafiza=None, bekle=lambda: None, calistir=yavas,
    ))
    k.al({"tur": "sohbet", "istek": "t1", "metin": "merhaba"})
    assert k.isci.daemon is True
    assert basla.wait(2)
    cik.set()
    k.isci.join(2)
    assert k.istek is None

    # BrokenPipeError yayin'i cokertmez ve iptali tetikler.
    class KirikBoru:
        def write(self, s):
            raise BrokenPipeError("boru kapandı")

        def flush(self):
            pass

    k2, _ = _sahte_kopru(monkeypatch)
    k2.cikis = KirikBoru()
    k2.al({"tur": "sohbet", "istek": "t2", "metin": "merhaba"})
    k2.isci.join(2)
    assert k2.istek is None


def test_s6_eski_iptal_ve_onay_mesgul_hatasi_vermez(monkeypatch):
    k, _ = _sahte_kopru(monkeypatch)
    k.istek = "aktif"
    k.al({"tur": "iptal", "istek": "eski"})
    k.al({"tur": "onay", "istek": "eski", "soru": "q1", "kabul": True})
    assert _satirlar(k) == []
    assert not k.iptal.is_set()
    assert k.karar is None


def test_bug10_gecmis_ve_oturum_24_mesaj(monkeypatch):
    msj = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(30)]
    k, ajan = _sahte_kopru(monkeypatch, ajan=SimpleNamespace(
        gecmis=list(msj), oturum_gruplar=set(), ozel=False, ozel_gecmis=False, hafiza=None, bekle=lambda: None,
    ))
    k.al({"tur": "gecmis", "istek": "g1"})
    assert len(_satirlar(k)[-1]["veriler"]) == 24
    assert _satirlar(k)[-1]["veriler"][0]["content"] == "m6"

    M.oturum_kaydet(ajan)
    hedef = SimpleNamespace(gecmis=[], oturum_gruplar=set(), ozel=False, ozel_gecmis=False)
    M.oturum_yukle(hedef)
    assert len(hedef.gecmis) == 24
    assert hedef.gecmis[0]["content"] == "m6"


# ---------- CLI & betikler ----------
def test_m1_m2_kesilen_gorev_oturum_kaydetmez_ve_tmp_temizlenir(monkeypatch):
    oturum = ayar.EV / "oturum.json"
    oturum.unlink(missing_ok=True)
    sahte = SimpleNamespace(gecmis=[{"role": "user", "content": "a"}], oturum_gruplar=set(), ozel=False, ozel_gecmis=False, bekle=lambda: None)
    monkeypatch.setattr(M, "kur_ajan", lambda *a: sahte)
    monkeypatch.setattr(M, "calistir_kesilebilir", lambda a, i: {})
    assert M.tek("test") == 1
    assert not oturum.exists()

    monkeypatch.setattr(M.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk dolu")))
    with pytest.raises(OSError):
        M.oturum_kaydet(sahte)
    assert list(ayar.EV.glob("oturum.*.tmp")) == []


def test_m3_alt_komut_eslesmesi_tam(monkeypatch):
    cagrilar = []
    monkeypatch.setattr(M, "durum", lambda: cagrilar.append("durum") or 0)
    monkeypatch.setattr(M, "kur", lambda: cagrilar.append("kur") or 0)
    monkeypatch.setattr(M, "tek", lambda istek, p=False: cagrilar.append(("tek", istek)) or 0)
    monkeypatch.setattr(sys, "argv", ["alterego", "durum", "nedir"])
    M.main()
    monkeypatch.setattr(sys, "argv", ["alterego", "kur", "bunu"])
    M.main()
    monkeypatch.setattr(sys, "argv", ["alterego", "durum"])
    M.main()
    assert cagrilar == [("tek", "durum nedir"), ("tek", "kur bunu"), "durum"]


def test_betik_guvenlik_ve_parametre_denetimleri():
    # alterego-ui eksik argüman ve bilinmeyen bayrakları reddeder.
    for args in (["--sor"], ["--appearance"], ["--bilinmeyen"]):
        r = subprocess.run(["bash", str(ROOT / "bin/alterego-ui"), *args], capture_output=True, text=True)
        assert r.returncode != 0, args

    ray = (ROOT / "raycast/alterego.sh").read_text()
    assert 'dirname' in ray and '-- "$1"' in ray and '$HOME/AlterEgo' not in ray

    ui = (ROOT / "bin/alterego-ui").read_text()
    assert "on run argv" in ui and "pkill" in ui

    gece = (ROOT / "bin/gece-testi").read_text()
    assert "on run argv" in gece

    build = (ROOT / "macos/scripts/build-app.sh").read_text()
    assert 'if [ "$#" -gt 0 ]; then security list-keychains' in build

    imza = (ROOT / "macos/scripts/imza.sh").read_text()
    assert '-passout "file:' in imza and '-passout "pass:' not in imza

    main_py = (ROOT / "alterego/__main__.py").read_text()
    assert '--pencere -- "$1"' in main_py


def test_s1_model_anahtar_sil_sohbeti_engeller(monkeypatch):
    from alterego import saglayici, stdio
    basladi = threading.Event()
    dur = threading.Event()
    bitti = threading.Event()
    cikis = io.StringIO()
    ajan = SimpleNamespace(gecmis=[], oturum_gruplar=set(), ozel_gecmis=False, hafiza=None, llm=None)
    k = stdio.Kopru(cikis)
    k.ajan = ajan

    def yavas_sil(ad):
        basladi.set()
        dur.wait(3)
        bitti.set()

    monkeypatch.setattr(saglayici, "anahtar_sil", yavas_sil)
    monkeypatch.setattr(stdio, "_model_ayari", lambda: {"saglayicilar": [], "secim": {}})

    k.al({"tur": "model_anahtar_sil", "istek": "sil1", "saglayici": "openrouter"})
    assert basladi.wait(2)
    k.al({"tur": "sohbet", "istek": "soh1", "metin": "merhaba"})
    dur.set()
    assert bitti.wait(2)
    deadline = time.time() + 2
    while time.time() < deadline and "sil1" not in cikis.getvalue():
        time.sleep(0.01)
    olaylar = [json.loads(s) for s in cikis.getvalue().splitlines() if s.strip()]
    assert any(o.get("istek") == "soh1" and o.get("tur") == "hata" and o.get("kod") == "model_seciliyor" for o in olaylar)
    assert any(o.get("istek") == "sil1" and o.get("tur") == "model_ayar" for o in olaylar)
