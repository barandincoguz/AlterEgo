"""Model sağlayıcıları: seçim, anahtar, istek biçimi, hatalar, sır maskesi, yedek. Gerçek sağlayıcı ve Keychain kullanılmaz."""
import json, os, stat, threading, time

import pytest

from test_birim import IS, A, Izin, RetSorucu, ayar, _senaryo  # noqa: F401  (test alanını ve ortamı kurar)
from alterego import saglayici as S


@pytest.fixture(autouse=True)
def temiz_alan(monkeypatch):
    """Her test boş ayarla ve bellekteki sahte Anahtar Zinciri ile başlar."""
    import keyring
    kasa = {}
    monkeypatch.setattr(keyring, "get_password", lambda s, u: kasa.get((s, u)))
    monkeypatch.setattr(keyring, "set_password", lambda s, u, p: kasa.__setitem__((s, u), p))
    monkeypatch.setattr(keyring, "delete_password", lambda s, u: kasa.pop((s, u)))
    (ayar.EV / "ayar.json").unlink(missing_ok=True)
    yield kasa
    (ayar.EV / "ayar.json").unlink(missing_ok=True)


def _ds(**k):
    return S.Secim(**{**dict(saglayici="openrouter", model="deepseek/deepseek-v4.1-flash-1214", adres="https://openrouter.ai/api/v1",
                             goruntu=True, risk=True, baglam=1048576, dusunme=("none", "low", "high", "max")), **k})


# ---------- seçim ----------
def test_secim_yoksa_yerel():
    s = S.secim()
    assert s == S.Secim("yerel", ayar.MODEL, ayar.OMLX, arac=True, goruntu=True, risk=True)
    assert not s.bulut and s.ekran


def test_secim_gidis_donus_ve_oteki_ayarlar_kalir():
    ayar.ayar_yaz(izleme=False)
    S.kaydet(_ds(yedek=False))
    assert S.secim() == _ds(yedek=False) and S.secim().bulut
    p = ayar.EV / "ayar.json"
    assert ayar.ayarlar()["izleme"] is False and stat.S_IMODE(p.stat().st_mode) == 0o600
    S.yerele_don()
    assert not S.secim().bulut and ayar.ayarlar() == {"izleme": False}


def test_ekran_icin_goruntu_ve_risk_sinavi_gerekir():
    assert _ds().ekran
    assert not _ds(goruntu=False).ekran and not _ds(risk=False).ekran


@pytest.mark.parametrize("bozuk", [
    5, {"saglayici": "openrouter"}, {"saglayici": "openrouter", "model": 5}, {"saglayici": "yok", "model": "x"},
    {"saglayici": "ozel", "model": "x", "adres": "http://10.0.0.5/v1"}, {"saglayici": "ozel", "model": "x"},
    {"saglayici": "openrouter", "model": "x", "baglam": "çok"},
])
def test_bozuk_ayar_yerele_duser(bozuk):
    ayar.ayar_yaz(model=bozuk)
    assert not S.secim().bulut


def test_hazir_saglayicinin_adresi_ayardan_degistirilemez():
    """Ayar dosyası bozulsa bile OpenRouter anahtarı başka bir adrese gitmez."""
    ayar.ayar_yaz(model={"saglayici": "openrouter", "model": "x", "adres": "https://kotu.example/v1"})
    assert S.secim().adres == "https://openrouter.ai/api/v1"


@pytest.mark.parametrize("ham,beklenen", [
    ("https://x.y/v1/", "https://x.y/v1"), (" https://x.y/v1 ", "https://x.y/v1"),
    ("http://127.0.0.1:11434/v1", "http://127.0.0.1:11434/v1"), ("http://localhost:1234/v1", "http://localhost:1234/v1"),
])
def test_adres_kabul(ham, beklenen):
    assert S.adres_denetle(ham) == beklenen


@pytest.mark.parametrize("ham", ["http://ornek.com/v1", "https://u:p@x.y/v1", "file:///etc/passwd", "http://127.0.0.1.evil.com/v1",
                                 "https://x.y/v1?k=1", "https://", "", "http://localhost@evil.com/v1"])
def test_adres_ret(ham):
    with pytest.raises(ValueError):
        S.adres_denetle(ham)


# ---------- anahtar ----------
@pytest.mark.parametrize("ham", ["sk-abc123", "  sk-abc123\n", "Bearer sk-abc123", '"sk-abc123"'])
def test_anahtar_temizlenir(ham, temiz_alan):
    S.anahtar_yaz("openrouter", ham)
    assert S.anahtar_oku("openrouter") == "sk-abc123"
    assert list(temiz_alan) == [("AlterEgo", "model:openrouter")]
    S.anahtar_sil("openrouter")
    S.anahtar_sil("openrouter")  # ikinci silme hata vermez
    assert S.anahtar_oku("openrouter") is None


@pytest.mark.parametrize("ham", ["", "   ", "sk-gizli deneme", "sk-gizli\nikinci", "sk-gızli"])
def test_anahtar_ret_metinde_anahtar_yok(ham):
    with pytest.raises(ValueError) as e:
        S.anahtar_yaz("openrouter", ham)
    assert "gizli" not in str(e.value) and "gızli" not in str(e.value)
    assert S.anahtar_oku("openrouter") is None


def test_hazir_saglayicilar():
    assert list(S.HAZIR) == ["yerel", "openrouter", "deepseek", "gemini", "ollama", "lmstudio", "ozel"]
    for ad, x in S.HAZIR.items():
        assert x.ad == ad and x.baslik and (ad in ("yerel", "ozel") or S.adres_denetle(x.adres) == x.adres)
    assert S.HAZIR["openrouter"].oneri == "deepseek/deepseek-v4.1-flash-1214" and S.HAZIR["deepseek"].oneri == "deepseek-flash"
    assert "Çin" in S.HAZIR["deepseek"].not_


def test_okunamayan_ayarin_ustune_yazilmaz():
    p = ayar.EV / "ayar.json"
    p.write_text('{"izleme": false, bozuk')
    with pytest.raises(ValueError):
        S.kaydet(_ds())
    assert p.read_text() == '{"izleme": false, bozuk'


def test_mac_disina_cikan_secim():
    assert _ds().disari and not S.secim().disari
    assert not _ds(saglayici="ollama", adres="http://127.0.0.1:11434/v1").disari
