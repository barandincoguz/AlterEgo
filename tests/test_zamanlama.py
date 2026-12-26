"""Takvim kayıtlarını gerçek launchd veya kişisel verilere dokunmadan sına."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from alterego import __main__ as cli, ayar
from alterego.araclar import zamanla as z
from alterego.baglam import AracHatasi


@pytest.fixture
def plan(tmp_path, monkeypatch):
    monkeypatch.setattr(ayar, "EV", tmp_path)
    monkeypatch.setattr(z, "LA", tmp_path / "agents")
    monkeypatch.setattr(z.subprocess, "run", Mock(return_value=SimpleNamespace(returncode=0)))
    return SimpleNamespace(mod="etkilesimli", izin=SimpleNamespace(kritik=lambda tur, baslik, ayrinti, veri, fn: {"sonuc": fn()}))  # onaylandı


def test_tam_gun_adlari(plan):
    import plistlib
    z.gorev_zamanla(plan, "Özet", "09:00", ["Pazartesi", "Cumartesi", "Pazar", "cum"])
    plist = plistlib.loads(next(z.LA.glob("*.plist")).read_bytes())
    assert [d["Weekday"] for d in plist["StartCalendarInterval"]] == [1, 6, 0, 5]


@pytest.mark.parametrize("tarih", ["2030-02-30", "2030-13-01", "bozuk"])
def test_gecersiz_tarih_kayit_yaratmaz(plan, tarih):
    with pytest.raises(AracHatasi):
        z.gorev_zamanla(plan, "Özet", "09:00", tarih=tarih)
    assert not list(ayar.EV.rglob("*.json"))
    z.subprocess.run.assert_not_called()


def test_ileri_yil_erken_tetik(plan, monkeypatch):
    from alterego.araclar import mac
    monkeypatch.setattr(mac, "osa", Mock())
    kur = Mock()
    kur.return_value.calistir.return_value = {"durum": "yanit", "yanit": "ok"}
    monkeypatch.setattr(cli, "kur_ajan", kur)
    r = z.gorev_zamanla(plan, "Özet", "09:00", tarih="2099-01-01")
    gid = r["zamanlandi"]
    cli.zamanli(gid)
    kur.assert_not_called()
    assert (z.dizin() / f"{gid}.json").exists()
    assert r["zaman"] == "2099-01-01 09:00"
