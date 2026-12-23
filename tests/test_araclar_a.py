"""Batch 3 regresyon testleri: araclar/__init__.py, belge, veri, cekirdek, kod."""
import atexit, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from unittest.mock import patch

import pytest

(Path.home() / "AlterEgoTest").mkdir(exist_ok=True)
_TMP = Path(tempfile.mkdtemp(prefix="araclar-a-", dir=Path.home() / "AlterEgoTest"))
atexit.register(shutil.rmtree, _TMP, True)
(_TMP / "is").mkdir(exist_ok=True)
os.environ["ALTEREGO_EV"] = str(_TMP / "ev")
os.environ["ALTEREGO_CALISMA"] = str(_TMP / "is")
os.environ["ALTEREGO_IZLEME"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alterego import araclar as A, ayar  # noqa: E402
from alterego.baglam import AracHatasi, Baglam  # noqa: E402
from alterego.izin import Izin, RetSorucu  # noqa: E402

A.yukle_hepsi()


class EvetSorucu:
    def __init__(self):
        self.sorular = []

    def __call__(self, b, a):
        self.sorular.append(b)
        return True


def _bag(dizin, sorucu=None):
    return Baglam(izin=Izin(sorucu or RetSorucu()), llm=None, mod="test", dizin=dizin)


def _izole(tmp_path, monkeypatch):
    ev = tmp_path / "ev"
    is_ = tmp_path / "is"
    ev.mkdir(exist_ok=True)
    is_.mkdir(exist_ok=True)
    monkeypatch.setattr(ayar, "EV", ev)
    monkeypatch.setattr(ayar, "CALISMA", is_)
    return ev, is_


# ---------- araclar/__init__.py: Türkçe birleşik nokta (i\u0307) ----------
@pytest.mark.parametrize("metin,grup", [
    ("İSTATİSTİK".lower(), "veri"),
    ("VİDEO".lower(), "medya"),
    ("vi\u0307deo", "medya"),
    ("GİT".lower(), "kod"),
])
def test_sec_turkce_birlesik_nokta(metin, grup):
    assert grup in A.sec(metin)


# ---------- belge.py: D04 remaining, B01, B02 ----------
def test_tablo_ayristir_dict_olmayan_satir_ve_bos_sayfalar():
    from alterego.araclar.belge import _tablo_ayristir

    r = _tablo_ayristir(json.dumps([{"a": 1}, "bozuk", {"a": 2, "b": 3}]))
    assert r == {"Sayfa1": [["a", "b"], [1, None], ["bozuk"], [2, 3]]}

    with pytest.raises(AracHatasi):
        _tablo_ayristir(json.dumps({"sayfalar": []}))


def test_xlsx_hucre_degeri_tipleri_ve_buyuk_tamsayi(tmp_path):
    from openpyxl import load_workbook
    from alterego.araclar.belge import _xlsx

    p = tmp_path / "tipler.xlsx"
    veri = [
        ["00123", "-007", "0", "42", "-15", "0.25", "123456789012345", "1234567890123456", "-1234567890123456"],
    ]
    _xlsx(p, json.dumps(veri))
    row = list(load_workbook(p).active.values)[0]
    assert row == ("00123", "-007", 0, 42, -15, 0.25, 123456789012345, "1234567890123456", "-1234567890123456")
    assert type(row[2]) is int
    assert type(row[3]) is int
    assert type(row[5]) is float
    assert type(row[6]) is int
    assert type(row[7]) is str
    assert type(row[8]) is str


def test_belge_olustur_gecersiz_uzanti_yedek_almaz(tmp_path, monkeypatch):
    from alterego.araclar import belge

    ev, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    p = is_ / "dosya.bilinmeyen"
    p.write_text("eski içerik", encoding="utf-8")
    with pytest.raises(AracHatasi, match="Desteklenen türler"):
        belge.belge_olustur(b, str(p), "yeni")
    yedekler = list((ev / "yedek").rglob("*")) if (ev / "yedek").exists() else []
    assert yedekler == []
    assert p.read_text(encoding="utf-8") == "eski içerik"


def test_belge_olustur_symlink_reddeder(tmp_path, monkeypatch):
    from alterego.araclar import belge

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    hedef = is_ / "hedef.md"
    hedef.write_text("koru", encoding="utf-8")
    link = is_ / "bag.md"
    link.symlink_to(hedef)
    with pytest.raises(AracHatasi):
        belge.belge_olustur(b, str(link), "uzerine")
    assert hedef.read_text(encoding="utf-8") == "koru"


def test_belge_olustur_inode_kaydeder(tmp_path, monkeypatch):
    from alterego.araclar import belge, cekirdek

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    p = is_ / "yeni.md"
    belge.belge_olustur(b, str(p), "# Merhaba")
    assert cekirdek.kendi_mi(b, p)
    p.unlink()
    p.write_text("kullanici", encoding="utf-8")
    assert not cekirdek.kendi_mi(b, p)


def test_html_tablo_ve_sirali_liste():
    from alterego.araclar.belge import _html

    md = (
        "# Başlık\n\n"
        "| Ad | Sayı |\n"
        "|---|---|\n"
        "| A | <b>1</b> |\n"
        "| B | 2 |\n\n"
        "1. Birinci\n"
        "2. İkinci\n\n"
        "- Madde\n"
    )
    h = _html(md)
    assert "<table>" in h and "<th>Ad</th>" in h and "<td>&lt;b&gt;1&lt;/b&gt;</td>" in h
    assert "<ol>" in h and "<li>Birinci</li>" in h and "<li>İkinci</li>" in h and "</ol>" in h
    assert "<ul>" in h and "<li>Madde</li>" in h and "</ul>" in h


# ---------- veri.py: D02 ----------
def test_python_calistir_eski_grafikleri_bildirmez(tmp_path, monkeypatch):
    from alterego.araclar import veri

    ev, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    cikti = ev / "ciktilar"
    cikti.mkdir(parents=True, exist_ok=True)
    eski = cikti / "onceki.png"
    eski.write_bytes(b"eski")

    with patch.object(veri.T, "calistir", return_value={"cikis_kodu": 0}):
        r = veri.python_calistir(b, "print(1)")
    assert "yeni_dosyalar" not in r

    def yaz_yeni(*args, **kwargs):
        time.sleep(0.01)
        (cikti / "yeni.png").write_bytes(b"yeni")
        return {"cikis_kodu": 0}

    with patch.object(veri.T, "calistir", side_effect=yaz_yeni):
        r2 = veri.python_calistir(b, "print(2)")
    assert [Path(x).name for x in r2.get("yeni_dosyalar", [])] == ["yeni.png"]


# ---------- cekirdek.py: C1, C2, C3, C4, C5 ----------
def test_dosya_oku_5mb_kesme_notu(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    p = is_ / "buyuk.txt"
    p.write_bytes(b"a" * 5_000_010)
    r = cekirdek.dosya_oku(b, str(p))
    assert "5 MB" in r.get("not", "")

    kucuk = is_ / "kucuk.txt"
    kucuk.write_bytes(b"merhaba")
    r2 = cekirdek.dosya_oku(b, str(kucuk))
    assert "not" not in r2


def test_dosya_sil_ve_tasi_ust_klasoru_korur(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_, sorucu=EvetSorucu())
    ust = is_ / "ust"
    ic = ust / "Belgeler"
    ic.mkdir(parents=True)
    (ic / "onemli.txt").write_text("sakla", encoding="utf-8")
    monkeypatch.setattr(ayar, "KORUNAN", [ic])

    with pytest.raises(AracHatasi):
        cekirdek.dosya_sil(b, str(ust))
    with pytest.raises(AracHatasi):
        cekirdek.dosya_tasi(b, str(ust), str(is_ / "baska"))
    assert (ic / "onemli.txt").exists()


def test_dosya_tasi_kaliciliktan_daima_korunana_ve_kaliciliga(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    ev, is_ = _izole(tmp_path, monkeypatch)
    korunan_kok = ev / "hafiza"
    korunan_kok.mkdir(parents=True)
    monkeypatch.setattr(ayar, "DAIMA_KORUNAN", [korunan_kok])

    kal1 = is_ / "kal1"
    kal2 = is_ / "kal2"
    kal1.mkdir()
    kal2.mkdir()
    src = kal1 / "a.txt"
    src.write_text("x", encoding="utf-8")
    monkeypatch.setattr(ayar, "kalicilik", lambda: [kal1, kal2])

    # kal1 -> DAIMA_KORUNAN her koşulda reddedilmeli (onay sorucu Evet olsa bile!)
    evet = EvetSorucu()
    b_evet = _bag(is_, sorucu=evet)
    with pytest.raises(AracHatasi):
        cekirdek.dosya_tasi(b_evet, str(src), str(korunan_kok / "a.txt"))
    assert src.exists()

    # kal1 -> kal2 için HEM kaynak HEM hedef onayı sorulmalı
    evet2 = EvetSorucu()
    b_evet2 = _bag(is_, sorucu=evet2)
    r = cekirdek.dosya_tasi(b_evet2, str(src), str(kal2 / "a.txt"))
    assert r["dogrulandi"]
    assert len(evet2.sorular) == 2

    # Üst klasör kalicilik() içeriyorsa da onay sorulmalı (kaynak)
    ust = is_ / "ust_kal"
    ic_kal = ust / "rc"
    ic_kal.mkdir(parents=True)
    monkeypatch.setattr(ayar, "kalicilik", lambda: [ic_kal])
    b_ret = _bag(is_, sorucu=RetSorucu())
    r_ret = cekirdek.dosya_tasi(b_ret, str(ust), str(is_ / "tasinan_ust"))
    assert r_ret["durum"] == "reddedildi"
    assert ust.exists()


def test_dosya_tasi_hedef_iceriyor_korunur(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    ev, is_ = _izole(tmp_path, monkeypatch)
    src = is_ / "tasinacak"
    src.mkdir()
    (src / "a.txt").write_text("x", encoding="utf-8")

    # Hedef DAIMA_KORUNAN/SIRLAR/KORUNAN içeriyorsa reddedilmeli
    h_ust = is_ / "hedef_ust"
    monkeypatch.setattr(ayar, "DAIMA_KORUNAN", [h_ust / "hafiza"])
    with pytest.raises(AracHatasi):
        cekirdek.dosya_tasi(_bag(is_, sorucu=EvetSorucu()), str(src), str(h_ust))
    assert src.exists()

    # Hedef SIRLAR içeriyorsa reddedilmeli
    monkeypatch.setattr(ayar, "DAIMA_KORUNAN", [ev / "yok"])
    monkeypatch.setattr(ayar, "SIRLAR", [h_ust / "gizli"])
    with pytest.raises(AracHatasi):
        cekirdek.dosya_tasi(_bag(is_, sorucu=EvetSorucu()), str(src), str(h_ust))
    assert src.exists()

    # Hedef kalicilik() içeriyorsa (doğrudan _altinda olmasa bile) onay sorulmalı
    monkeypatch.setattr(ayar, "SIRLAR", [ev / "yok_sir"])
    monkeypatch.setattr(ayar, "kalicilik", lambda: [h_ust / "rc"])
    r_ret = cekirdek.dosya_tasi(_bag(is_, sorucu=RetSorucu()), str(src), str(h_ust))
    assert r_ret["durum"] == "reddedildi"
    assert src.exists()

    # Hem kaynak hem hedef kalicilik() içeriyorsa (_iceriyor) ikisi için de onay sorulmalı
    k_ust = is_ / "kaynak_ust"
    k_ust.mkdir()
    monkeypatch.setattr(ayar, "kalicilik", lambda: [k_ust / "rc", h_ust / "rc"])
    evet = EvetSorucu()
    r_ok = cekirdek.dosya_tasi(_bag(is_, sorucu=evet), str(k_ust), str(h_ust))
    assert r_ok["dogrulandi"]
    assert len(evet.sorular) == 2


def test_dosya_yaz_ve_duzenle_kendi_inode_gunceller(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    p = is_ / "kendi.txt"
    cekirdek.dosya_yaz(b, str(p), "ilk")
    assert cekirdek.kendi_mi(b, p)

    # Atomik üzerine yazma sonrası kendi_mi korunmalı
    cekirdek.dosya_yaz(b, str(p), "ikinci")
    assert cekirdek.kendi_mi(b, p)

    # Atomik düzenleme sonrası kendi_mi korunmalı
    cekirdek.dosya_duzenle(b, str(p), "ikinci", "ucuncu")
    assert cekirdek.kendi_mi(b, p)

    # Kullanıcı dosyası düzenlendiğinde kendi_mi False kalmalı
    u = is_ / "kullanici.txt"
    u.write_text("eski", encoding="utf-8")
    cekirdek.dosya_duzenle(b, str(u), "eski", "yeni")
    assert not cekirdek.kendi_mi(b, u)


def test_dosya_yaz_ve_duzenle_symlink_reddeder(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    hedef = is_ / "hedef.txt"
    hedef.write_text("orijinal", encoding="utf-8")
    link = is_ / "link.txt"
    link.symlink_to(hedef)

    with pytest.raises(AracHatasi):
        cekirdek.dosya_yaz(b, str(link), "degisti")
    with pytest.raises(AracHatasi):
        cekirdek.dosya_duzenle(b, str(link), "orijinal", "degisti")
    assert hedef.read_text(encoding="utf-8") == "orijinal"


def test_dosya_yaz_ve_duzenle_atomik(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    p = is_ / "atom.txt"
    p.write_text("eski", encoding="utf-8")
    cekirdek.dosya_oku(b, str(p))  # var olan dosya okunmadan üzerine yazılmaz

    with patch("alterego.araclar.cekirdek.os.replace", side_effect=OSError("disk dolu")):
        with pytest.raises(OSError, match="disk dolu"):
            cekirdek.dosya_yaz(b, str(p), "yeni")
    assert p.read_text(encoding="utf-8") == "eski"
    assert list(is_.glob("*.tmp")) == []

    with patch("alterego.araclar.cekirdek.os.replace", side_effect=OSError("disk dolu")):
        with pytest.raises(OSError, match="disk dolu"):
            cekirdek.dosya_duzenle(b, str(p), "eski", "yeni")
    assert p.read_text(encoding="utf-8") == "eski"
    assert list(is_.glob("*.tmp")) == []


def test_dosya_listele_sir_dosyalarini_gizler(tmp_path, monkeypatch):
    from alterego.araclar import cekirdek

    _, is_ = _izole(tmp_path, monkeypatch)
    b = _bag(is_)
    (is_ / "normal.txt").write_text("ok", encoding="utf-8")
    (is_ / "client_secret_123.json").write_text("gizli", encoding="utf-8")
    (is_ / "credentials.json").write_text("gizli", encoding="utf-8")
    r = cekirdek.dosya_listele(b, str(is_))
    adlar = [satir.split("\t")[0] for satir in r["ogeler"]]
    assert "normal.txt" in adlar
    assert "client_secret_123.json" not in adlar
    assert "credentials.json" not in adlar


# ---------- kod.py: K1 & K2 ----------
def _init_repo(d):
    d.mkdir(parents=True, exist_ok=True)
    (d / "README.md").write_text("test\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True)
    subprocess.run(["git", "-C", str(d), "add", "."], check=True)
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "ilk"], check=True)


def test_kod_calisma_alani_turkce_dal_adi_ve_uzunluk(tmp_path, monkeypatch):
    from alterego.araclar import kod

    _, is_ = _izole(tmp_path, monkeypatch)
    depo = is_ / "repo"
    _init_repo(depo)
    b = _bag(is_)

    r = kod.kod_calisma_alani(b, str(depo), "İlk görev")
    assert r["dal"] == "ajan/ilk-g-rev" or r["dal"].startswith("ajan/ilk-")
    assert not r["dal"].startswith("ajan/i-")

    r2 = kod.kod_calisma_alani(b, str(depo), "a" * 39 + "-uzun-devam")
    slug = r2["dal"].removeprefix("ajan/")
    assert not slug.endswith("-")
    assert len(slug) <= 40


def test_kod_calisma_alani_korunan_ve_kalicilik(tmp_path, monkeypatch):
    from alterego.araclar import kod

    ev, is_ = _izole(tmp_path, monkeypatch)
    depo = is_ / "repo_kor"
    _init_repo(depo)
    monkeypatch.setattr(ayar, "DAIMA_KORUNAN", [depo])
    b = _bag(is_, sorucu=EvetSorucu())
    with pytest.raises(AracHatasi):
        kod.kod_calisma_alani(b, str(depo), "deneme")

    depo2 = is_ / "repo_kal"
    _init_repo(depo2)
    monkeypatch.setattr(ayar, "DAIMA_KORUNAN", [ev / "yok"])
    monkeypatch.setattr(ayar, "kalicilik", lambda: [depo2])
    b_ret = _bag(is_, sorucu=RetSorucu())
    r = kod.kod_calisma_alani(b_ret, str(depo2), "kalici-test")
    assert r["durum"] == "reddedildi"
    assert not (is_ / "repo_kal-ajan-kalici-test").exists()


def test_kaydet_calisma_alani_bozuk_jsonu_ezmez(tmp_path, monkeypatch):
    from alterego.araclar import kod

    ev, is_ = _izole(tmp_path, monkeypatch)
    p = ev / "calisma_alanlari.json"
    p.write_text("{bozuk json", encoding="utf-8")
    with pytest.raises(ValueError):
        kod.kaydet_calisma_alani(is_ / "yeni")
    assert p.read_text(encoding="utf-8") == "{bozuk json"


def test_kod_calisma_alani_kayit_hatasinda_worktree_temizler(tmp_path, monkeypatch):
    from alterego.araclar import kod

    _, is_ = _izole(tmp_path, monkeypatch)
    depo = is_ / "repo_fail"
    _init_repo(depo)
    b = _bag(is_)
    with patch.object(kod, "kaydet_calisma_alani", side_effect=RuntimeError("yazma hatasi")):
        with pytest.raises(RuntimeError, match="yazma hatasi"):
            kod.kod_calisma_alani(b, str(depo), "temizle")
    assert not (is_ / "repo_fail-ajan-temizle").exists()
    wt_list = subprocess.run(["git", "-C", str(depo), "worktree", "list"], capture_output=True, text=True).stdout
    assert "repo_fail-ajan-temizle" not in wt_list


def test_kod_calisma_alani_rev_parse_hatasinda_kayit_olmaz(tmp_path, monkeypatch):
    from alterego.araclar import kod

    ev, is_ = _izole(tmp_path, monkeypatch)
    depo = is_ / "repo_revfail"
    _init_repo(depo)
    b = _bag(is_)
    gercek_git = kod.git

    def sahte_git(d, *a, **kw):
        if a[:2] == ("rev-parse", "--short"):
            raise AracHatasi("rev-parse patladi")
        return gercek_git(d, *a, **kw)

    with patch.object(kod, "git", side_effect=sahte_git):
        with pytest.raises(AracHatasi, match="rev-parse patladi"):
            kod.kod_calisma_alani(b, str(depo), "revfail")
    kayit_p = ev / "calisma_alanlari.json"
    assert not kayit_p.exists() or "repo_revfail-ajan-revfail" not in kayit_p.read_text(encoding="utf-8")
    assert not (is_ / "repo_revfail-ajan-revfail").exists()
