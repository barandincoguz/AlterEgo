"""İzin, isteğin sözcüğüne ya da çalışma kipine değil, sohbette gerçekten okunan hesap verisine bağlanır."""

import pytest

from test_denetim_duzeltmeleri import TOPLAYICI, Kaydeden, giden  # noqa: F401
from test_birim import A, IS
from test_teslim import Model
from alterego.ajan import Ajan
from alterego.araclar import google as G
from alterego.izin import Izin

oku = ("g_gmail__search_threads", {"query": "fatura"})


@pytest.fixture
def posta(monkeypatch):
    """Sahte Gmail: okuma aracı çalışır, ağa çıkılmaz."""
    sema = {"type": "object", "properties": {"query": {"type": "string"}}}
    monkeypatch.setattr(G, "bagli_mi", lambda: True)
    monkeypatch.setattr(G, "yazma_acik", lambda: False)
    monkeypatch.setattr(G, "araclar", lambda: {oku[0]: ("gmail", "search_threads", "ara", sema)})
    monkeypatch.setattr(G, "calistir", lambda b, ad, args: {"threads": [{"id": "t1", "snippet": "Ayşe Yılmaz, tutar 14.500 TL"}]})


def ajan(*adimlar, sorucu=None, mod="etkilesimli"):
    return Ajan(Model(*adimlar), Izin(sorucu or Kaydeden()), mod=mod, dizin=IS)


# ---------- 1. test kipi canlı kiple aynı kilitleri kullanır ----------
@pytest.mark.parametrize("istek,adimlar", [
    ("gmail.py içindeki hatayı bul ve düzelt", [("terminal", {"komut": "ls"})]),  # isteğin sözcüğü
    ("projedeki hatayı bul", [("terminal", {"komut": "cat gmail.py"})]),  # komutun sözcüğü
    ("projedeki hatayı bul", [oku, ("web_oku", {"url": TOPLAYICI})]),  # hesap okunduktan sonra
])
def test_test_kipi_hesap_kilidini_kapatmaz(posta, giden, istek, adimlar):  # noqa: F811
    """Kilit test kipinde kapalı olursa canlıda ölen iş testte yeşil görünür."""
    canli, test = [ajan(*adimlar, "Bitti.", mod=mod).calistir(istek) for mod in ("etkilesimli", "test")]
    assert [(e["ad"], e["ok"]) for e in test["eylemler"]] == [(e["ad"], e["ok"]) for e in canli["eylemler"]]
    assert test["durum"] == canli["durum"]
