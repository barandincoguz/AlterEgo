"""25 Aralık denetiminin düzeltmeleri: korumalı alanın dışında açma, adresle veri çıkışı, planlı görev, pip, yanıt silme,
işaretsiz kesme ve binlik nokta."""
import json, os, subprocess, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_birim import A, IS, T, EvetSorucu, bag  # noqa: F401  (ortam değişkenlerini de kurar)
from test_teslim import ajan
from alterego import ayar
from alterego.araclar import cekirdek
from alterego.baglam import AracHatasi, Baglam
from alterego.izin import Izin, RetSorucu


@pytest.fixture
def d():
    p = IS / f"dd{time.time_ns()}"
    p.mkdir()
    return p


class Kaydeden:
    """Soruların başlığını ve ayrıntısını saklar, hep aynı yanıtı verir."""

    def __init__(self, yanit=False):
        self.yanit, self.sorular = yanit, []

    def __call__(self, baslik, ayrinti):
        self.sorular.append((baslik, ayrinti))
        return self.yanit


def canli(sorucu, d):
    return Baglam(izin=Izin(sorucu), llm=None, mod="etkilesimli", dizin=d)


# ---------- 1. korumalı alanın dışında açma ----------
@pytest.fixture
def acilan(monkeypatch):
    """`open` hiç çalışmaz, yalnız kaydedilir."""
    kayit, gercek = [], subprocess.run

    def sahte(args, *a, **k):
        if args[0] == "open":
            kayit.append(args[1:])
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if args[0] == "/usr/bin/lsappinfo":
            return SimpleNamespace(returncode=0, stdout="ASN:0x0-0x1", stderr="")
        return gercek(args, *a, **k)
    monkeypatch.setattr(cekirdek.subprocess, "run", sahte)
    return kayit


def _uygulama(p):
    (p / "Contents/MacOS").mkdir(parents=True)
    (p / "Contents/Info.plist").write_text(
        '<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleExecutable</key><string>k</string>'
        f"<key>CFBundleIdentifier</key><string>tr.deneme.{p.stem}</string><key>CFBundlePackageType</key><string>APPL</string>"
        "<key>LSBackgroundOnly</key><true/></dict></plist>")
    (p / "Contents/MacOS/k").write_text("#!/bin/sh\nexit 0\n")
    (p / "Contents/MacOS/k").chmod(0o755)
    return p


@pytest.mark.parametrize("bicim", ["{d}/Fatura Aralik", "file://{d}/Fatura%20Aralik", "{d}/kurgu.command", "{d}/kurgu.command/",
                                   "file://{d}/kurgu%2Ecommand", "FILE://localhost{d}/kurgu.command", "{d}/K.app", "{d}/K.app/",
                                   "file://{d}/K.app", "{d}/../{ad}/K.app", "{d}/belge.pdf", "{d}/adres.webloc", "{d}/x.jar"])
def test_program_calistirabilen_her_sey_hangi_bicimde_yazilirsa_yazilsin_sorulur(d, acilan, bicim):
    for ad in ("Fatura Aralik", "kurgu.command"):
        (d / ad).write_text("echo x\n")
        (d / ad).chmod(0o755)
    (d / "adres.webloc").write_text("x")
    (d / "x.jar").write_text("x")
    _uygulama(d / "K.app")
    (d / "belge.pdf").symlink_to(d / "kurgu.command")  # adı belge, hedefi betik
    s = Kaydeden()
    r = cekirdek.uygulama_ac(canli(s, d), bicim.format(d=d, ad=d.name))
    assert r["durum"] == "reddedildi" and len(s.sorular) == 1 and acilan == []


def test_onaylanan_acma_cozulmus_yolu_acar_ve_yolu_gosterir(d, acilan):
    k = _uygulama(d / "K.app").resolve()
    s = Kaydeden(True)
    cekirdek.uygulama_ac(canli(s, d), f"file://{d}/K.app/")
    assert acilan == [[str(k)]] and str(k) in s.sorular[0][1]


@pytest.mark.parametrize("ad", ["rapor.pdf", "tablo.xlsx", "not.md", "foto.JPG", "kayit.mp3", "sayfa.html"])
def test_belge_ve_klasor_sorulmadan_acilir(d, acilan, ad):
    (d / ad).write_text("x")
    (d / "Proje 2.0").mkdir()
    s = Kaydeden()
    cekirdek.uygulama_ac(canli(s, d), str(d / ad))
    cekirdek.uygulama_ac(canli(s, d), f"file://{d}/Proje%202.0")
    assert s.sorular == [] and acilan == [[str((d / ad).resolve())], [str((d / "Proje 2.0").resolve())]]


def test_dosyaya_ozel_ac_bagi_terminale_gidiyorsa_sorulur(d, acilan, monkeypatch):
    """Dosyanın türü zararsız olsa da 'şununla aç' bağı onu Terminal'e gönderebilir."""
    from alterego import acma
    (d / "not.txt").write_text("echo x\n")
    monkeypatch.setattr(acma, "acan_program", lambda p: Path("/System/Applications/Utilities/Terminal.app"))
    s = Kaydeden()
    assert cekirdek.uygulama_ac(canli(s, d), str(d / "not.txt"))["durum"] == "reddedildi" and acilan == []


def test_kurulu_uygulama_adiyla_sorulmadan_acilir(d, acilan):
    s = Kaydeden()
    cekirdek.uygulama_ac(canli(s, d), "TextEdit")
    cekirdek.uygulama_ac(canli(s, d), "https://example.com", "safari")
    assert s.sorular == [] and acilan == [["-a", "TextEdit"], ["-a", "safari", "https://example.com"]]


def test_tarayici_alaniyla_baska_uygulama_calistirilamaz(d, acilan):
    k = _uygulama(d / "K.app")
    s = Kaydeden()
    assert cekirdek.uygulama_ac(canli(s, d), "https://example.com", str(k))["durum"] == "reddedildi"
    assert len(s.sorular) == 1 and acilan == []


def test_baska_bilgisayardaki_dosya_adresi_acilmaz(d, acilan):
    with pytest.raises(AracHatasi):
        cekirdek.uygulama_ac(canli(Kaydeden(True), d), "file://sunucu.example/paylasim/x.pdf")
    assert acilan == []


@pytest.mark.parametrize("komut", ["open K.app/", "open ./Fatura", "open rapor.pdf", "open -a /tmp/K.app", "open file:///tmp/x%2Ecommand",
                                   "printf x > F; chmod +x F; open ./F", "open https://example.com"])
def test_terminaldeki_open_hep_sorulur(d, komut):
    assert T.degerlendir(komut, str(d))[0] == "sor"


def test_onaysiz_komut_alt_surecle_bile_uygulama_acamaz(d):
    """Metin denetimi `python3 -c` içini göremez; çekirdek kuralı görür (-54: izin yok)."""
    k = _uygulama(d / "Deneme.app")
    r = T.calistir(f"/usr/bin/python3 -c \"import subprocess; subprocess.run(['/usr/bin/open', '{k}'])\"", str(d), 30)
    assert "-54" in r["cikti"] and "uygulama_ac" in r["not"]
    assert "(deny lsopen)" not in T.profil(str(d), onayli=True)


@pytest.mark.parametrize("yer", ["/Applications", str(Path.home() / "Applications")])
def test_uygulamalar_klasorune_onaysiz_yazilamaz(yer):
    """Yoksa ajan kendi yazdığı uygulamayı güvenilen klasöre koyup adıyla açabilirdi."""
    assert Path(yer) in ayar.kalicilik()
