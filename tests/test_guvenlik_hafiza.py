"""Batch 2 regresyon testleri: terminal, izin, hafiza, embed."""
import atexit, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

(Path.home() / "AlterEgoTest").mkdir(exist_ok=True)
_TMP = Path(tempfile.mkdtemp(prefix="guv-haf-", dir=Path.home() / "AlterEgoTest"))
atexit.register(shutil.rmtree, _TMP, True)
(_TMP / "is").mkdir(exist_ok=True)
os.environ["ALTEREGO_EV"] = str(_TMP / "ev")
os.environ["ALTEREGO_CALISMA"] = str(_TMP / "is")
os.environ["ALTEREGO_IZLEME"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alterego import ayar, terminal as T  # noqa: E402
from alterego.embed import E5  # noqa: E402
from alterego.hafiza import Hafiza, gizli_mi  # noqa: E402
from alterego.izin import Izin, PencereSorucu, RetSorucu  # noqa: E402

IS = _TMP / "is"


# ---------- TRM-01: export/env sandbox & ağ atlatmaları ----------
@pytest.mark.parametrize("arac", ["export", "set", "unset"])
def test_trm01_yerel_arac_cikarildi(arac):
    assert arac not in T.YEREL_ARAC


@pytest.mark.parametrize("komut,beklenen", [
    ("env PIP_CONFIG_FILE=/tmp/pip.conf pip install x", "sor"),
    ("env -i CURL_HOME=/tmp curl https://example.com", "sor"),
    ("export PYTHONPATH=/tmp/evil", "sor"),
    ("export PYTHONSTARTUP=/tmp/evil.py", "sor"),
    ("export NODE_OPTIONS=--require=/tmp/evil.js", "sor"),
    ("export RUBYOPT=-r/tmp/evil", "sor"),
    ("export PERL5OPT=-M/tmp/evil", "sor"),
    ("export PATH=/tmp/bin:$PATH", "sor"),
    ("export HOME=/tmp/fake", "sor"),
    ("env LD_PRELOAD=/tmp/x.so ls", "sor"),
    ("env DYLD_INSERT_LIBRARIES=/tmp/x.dylib ls", "sor"),
    ("nohup env PIP_CONFIG_FILE=/tmp/p pip install requests", "sor"),
    ("FOO=1 env rm x", "sor"),
    ("ls -la", "serbest"),
    ("git status && git log --oneline -5", "serbest"),
    ("python3 -c 'print(1)'", "serbest"),
    ("curl https://example.com", "serbest"),
])
def test_trm01_degerlendir_ortam_atamalari(komut, beklenen):
    assert T.degerlendir(komut, str(IS))[0] == beklenen, komut


@pytest.mark.parametrize("komut,ag", [
    ("env FOO=1 curl https://example.com", False),
    ("env -i PIP_CONFIG_FILE=/tmp/p pip install requests", False),
    ("nohup env CURL_HOME=/tmp curl https://example.com", False),
    ("export FOO=1 && curl https://example.com", False),
    ("unset HOME && curl https://example.com", False),
    ("set -e && curl https://example.com", False),
    ("curl https://example.com", True),
])
def test_trm01_ag_izni_ortam_ve_export(komut, ag):
    assert T.ag_izni(komut) is ag, komut


# ---------- TRM-02: satır devamı ve zsh ayırıcı atlatmaları ----------
@pytest.mark.parametrize("komut,beklenen", [
    ("r\\\nm notlar.txt", "sor"),
    ("s\\\nudo ls", "red"),
    ("echo a |& bash", "sor"),
    ("echo a |& python3", "sor"),
    ("(rm notlar.txt)", "sor"),
    ("echo ok && (rm notlar.txt)", "sor"),
    ("{ rm notlar.txt; }", "sor"),
    ("! rm notlar.txt", "sor"),
    ("echo ok ;| rm notlar.txt", "sor"),
    ("echo ok ;; rm notlar.txt", "sor"),
    ("echo 'a\\\nb'", "serbest"),
])
def test_trm02_satir_devami_ve_ayiricilar(komut, beklenen):
    assert T.degerlendir(komut, str(IS))[0] == beklenen, komut


def test_trm02_parcala_pipe_ve_yonlendirme():
    komutlar, borular = T._parcala("echo a |& bash")
    assert komutlar == [["echo", "a"], ["bash"]]
    assert borular == [1]

    komutlar2, borular2 = T._parcala("curl https://example.com 2>&1 | jq .")
    assert komutlar2 == [["curl", "https://example.com", "2>&1"], ["jq", "."]]
    assert borular2 == [1]

    komutlar3, borular3 = T._parcala("curl 'https://example.com?a=1&b=2'")
    assert komutlar3 == [["curl", "https://example.com?a=1&b=2"]]
    assert borular3 == []

    assert T.ag_izni("echo gizli |& curl https://example.com") is False
    assert T.ag_izni("echo ok; (curl https://example.com)") is True


# ---------- TRM-03: _secenekler_izinli --url ve birleşik -X ----------
@pytest.mark.parametrize("komut,ag", [
    ("curl --url file:///etc/passwd", False),
    ("curl --url=file:///etc/passwd", False),
    ("curl --url ftp://example.com/a", False),
    ("curl --url https://example.com", True),
    ("curl --url=https://example.com", True),
    ("curl -sX POST https://example.com", False),
    ("curl -sX DELETE https://example.com", False),
    ("curl -sX", False),
    ("curl -sX GET https://example.com", True),
    ("curl -sX HEAD https://example.com", True),
])
def test_trm03_secenekler_izinli(komut, ag):
    assert T.ag_izni(komut) is ag, komut


# ---------- TRM-04: git -C / --git-dir ve _dal hata koruması ----------
def test_trm04_git_c_ve_git_dir_commit_korumasi(tmp_path):
    depo = tmp_path / "ana_depo"
    baska = tmp_path / "baska"
    baska.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(depo)], check=True)
    assert T.degerlendir(f"git -C {depo} commit -am x", str(baska))[0] == "red"
    assert T.degerlendir(f"git -C{depo} commit -am x", str(baska))[0] == "red"
    assert T.degerlendir(f"git --git-dir={depo}/.git commit -am x", str(baska))[0] == "red"
    assert T.degerlendir(f"git --git-dir {depo}/.git commit -am x", str(baska))[0] == "red"

    with patch.object(T.subprocess, "run", side_effect=OSError("git yok")):
        assert T._dal(depo) == ""


# ---------- TRM-05: geçersiz yol/NUL/ENAMETOOLONG koruması ----------
def test_trm05_dosya_sorgulari_guvenli():
    uzun = "a" * 500
    assert T.degerlendir(f"cp {uzun} x", str(IS))[0] in ("serbest", "sor", "red")
    assert T.degerlendir("cp 'a\x00b' x", str(IS))[0] in ("serbest", "sor", "red")
    assert isinstance(T.klon_hedefleri(f"git clone https://example.com/a.git {'b' * 500}", str(IS)), list)
    assert T.klon_hedefleri("git clone https://example.com/a.git 'b\x00c'", str(IS)) == []
    with patch.object(Path, "exists", side_effect=OSError(63, "File name too long")):
        assert T.klon_hedefleri("git clone https://example.com/a.git yeni", str(IS)) == []


# ---------- TRM-06: calistir killpg / wait / stdout close ----------
def test_trm06_calistir_temizlik_ve_process_lookup():
    class SahteStdout:
        def __init__(self):
            self.kapali = False

        def read1(self, n):
            return b""

        def close(self):
            self.kapali = True

    class SahteProc:
        def __init__(self):
            self.pid = 999999
            self.returncode = None
            self.stdout = SahteStdout()
            self.beklendi = False

        def poll(self):
            return self.returncode

        def wait(self):
            self.beklendi = True
            self.returncode = -9
            return self.returncode

    proc = SahteProc()
    iptal = threading.Event()
    iptal.set()
    with patch.object(T.subprocess, "Popen", return_value=proc), \
         patch.object(T.os, "killpg", side_effect=ProcessLookupError):
        # İlk iptal kontrolünü geçmek için iptal'i poll sırasında set et
        iptal2 = threading.Event()
        orig_poll = proc.poll

        def poll_iptal():
            iptal2.set()
            return orig_poll()

        proc.poll = poll_iptal
        r = T.calistir("sleep 10", str(IS), 5, iptal=iptal2)
        assert r["cikis_kodu"] is None
        assert proc.beklendi is True
        assert proc.stdout.kapali is True

    proc2 = SahteProc()
    with patch.object(T.subprocess, "Popen", return_value=proc2), \
         patch.object(T.os, "killpg", side_effect=ProcessLookupError), \
         patch.object(T.time, "sleep", side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            T.calistir("sleep 10", str(IS), 5)
        assert proc2.beklendi is True
        assert proc2.stdout.kapali is True


# ---------- HAF-01 / D03: slug çakışması ----------
def test_haf01_konu_ve_is_akisi_slug_cakismasi(tmp_path):
    h = Hafiza(None, kasa=tmp_path / "kasa", arkaplan=False)
    with patch.object(h, "e5", return_value=None):
        one = h.kaydet("Gül", "Mavi klasör", "kisi")
        two = h.kaydet("Gul", "Turuncu klasör", "kisi")
        assert one["dosya"] != two["dosya"]
        assert one["dogrulandi"] and two["dogrulandi"]

        hits = [r["konu"] for r in h.ara("Turuncu") if r["bilgi"] == "Turuncu klasör"]
        assert hits == ["Gul"]

        # Tekrar kaydetme aynı dosyaya gitmeli
        three = h.kaydet("Gul", "İkinci not", "kisi")
        assert three["dosya"] == two["dosya"]

        # Unut doğru kaydı kapatmalı
        assert h.unut("Gul", "Turuncu klasör")["durum"] == "gecmise_alindi"
        assert any(r["bilgi"] == "Mavi klasör" for r in h.ara("Mavi"))

        # İş akışı çakışması: Atlas vs Atlas+
        w1 = h.is_akisi_kaydet("Atlas", "Atlas isteği", "Adım 1")
        w2 = h.is_akisi_kaydet("Atlas+", "Atlas+ isteği", "Adım 2")
        assert w1 != w2
        assert Path(w1).read_text(encoding="utf-8").find("title: Atlas\n") >= 0
        assert Path(w2).read_text(encoding="utf-8").find("title: Atlas+\n") >= 0
        w2_b = h.is_akisi_kaydet("Atlas+", "Atlas+ isteği", "Adım 2 güncel")
        assert w2_b == w2
        assert "kullanim: 2" in Path(w2).read_text(encoding="utf-8")
        assert "kullanim: 1" in Path(w1).read_text(encoding="utf-8")
    h.db.close()


# ---------- HAF-02: SQLite thread safety ve re-entrant flock ----------
def test_haf02_esitle_rollback_ve_coklu_is_parcacigi(tmp_path):
    h = Hafiza(None, kasa=tmp_path / "kasa", arkaplan=False)
    h.kaydet("Konu", "Kalıcı bilgi", "bilgi")
    eski_ns = h._son_esitleme_ns

    # _dizinle hata fırlatırsa transaction rollback olmalı ve _son_esitleme_ns ilerlememeli
    (tmp_path / "kasa" / "bozuk.md").write_text("---\ntitle: Bozuk\n---\n- [bilgi] yeni (2026-12-20)\n")
    with patch.object(h, "_dizinle", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError, match="boom"):
            h.esitle()
    assert h._son_esitleme_ns == eski_ns
    assert h.db.execute("select 1 from gozlem where icerik='Kalıcı bilgi'").fetchone() is not None

    # Normal esitle() başarılı olmalı ve iç içe çağrı deadlock yapmamalı
    with h._yazim_kilidi():
        h.esitle()

    # ara() silinmiş rowid'yi atlamalı
    gercek_db = h.db

    class DbSarmal:
        def execute(self, sql, *args):
            if "where id=?" in sql:
                return SimpleNamespace(fetchone=lambda: None)
            return gercek_db.execute(sql, *args)

        def __getattr__(self, ad):
            return getattr(gercek_db, ad)

    with patch.object(h, "e5", return_value=None), patch.object(h, "db", DbSarmal()):
        assert h.ara("Kalıcı") == []

    # Çoklu thread okuma/yazma çökmemeli
    hatalar = []

    def okuyucu():
        try:
            for _ in range(10):
                h.ara("Kalıcı")
                h.baglam("Kalıcı")
                h.is_akisi_bul("Kalıcı")
        except Exception as e:
            hatalar.append(e)

    def yazici():
        try:
            for i in range(5):
                with patch.object(h, "e5", return_value=None):
                    h.kaydet("Konu", f"Bilgi {i}", "bilgi")
        except Exception as e:
            hatalar.append(e)

    ts = [threading.Thread(target=okuyucu) for _ in range(3)] + [threading.Thread(target=yazici)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert not hatalar
    h.db.close()


# ---------- HAF-03: frontmatter ve gözlem ayrıştırma ----------
def test_haf03_frontmatter_ustucizili_ve_gozlemler_basligi(tmp_path):
    h = Hafiza(None, kasa=tmp_path / "kasa", arkaplan=False)
    yol = tmp_path / "kasa" / "ozel.md"
    yol.write_text(
        "---\ntitle: A---B\ntype: not\n---\n"
        "- [bilgi] ~~aktif kalsin~~ (2026-12-20)\n"
        "- [bilgi] ~~bitmis~~ (2026-12-19 → 2026-12-20)\n",
        encoding="utf-8",
    )
    meta, gozlemler = h._ayristir(yol)
    assert meta["title"] == "A---B"
    assert gozlemler[0][1] == "~~aktif kalsin~~" and gozlemler[0][3] is None
    assert gozlemler[1][1] == "bitmis" and gozlemler[1][3] == "2026-12-20"

    # Unicode satır sonları ve --- temizlenmeli
    temiz_konu = "Başlık\u2028satır---sonu\r\n"
    with patch.object(h, "e5", return_value=None):
        r = h.kaydet(temiz_konu, "Deneme bilgi", "bilgi")
    icerik = Path(r["dosya"]).read_text(encoding="utf-8")
    assert "\u2028" not in icerik
    assert "title: Başlık satır—sonu" in icerik

    # "## Gözlemler" gözlem metni içindeyse başlık olarak bölünmemeli
    ic_yol = tmp_path / "kasa" / "baslik-test.md"
    ic_yol.write_text(
        "---\ntitle: BaslikTest\ntype: not\n---\n"
        "# BaslikTest\n\n"
        "Açıklamada \"## Gözlemler\" geçiyor.\n\n"
        "## Gözlemler\n"
        "- [bilgi] ilk (2026-12-20)\n\n"
        "## Ek\nnotlar\n",
        encoding="utf-8",
    )
    yeni = h._gozlem_ekle(ic_yol.read_text(encoding="utf-8"), "- [bilgi] ikinci (2026-12-20)")
    assert yeni.index("- [bilgi] ilk") < yeni.index("- [bilgi] ikinci") < yeni.index("## Ek")
    assert 'Açıklamada "## Gözlemler" geçiyor.' in yeni
    h.db.close()


# ---------- HAF-04: gizli_mi ve gorev_kaydet ----------
@pytest.mark.parametrize("metin,beklenen", [
    ("şifre yöneticisi kullanıyor", False),
    ("şifremi unuttum", False),
    ("pinterest'i aç", False),
    ("şifre yöneticisi: Kedi1234!", True),
    ("şifre yöneticisi=hunter2x", True),
    ("şifre politikası sk-abcdefghijklmnopqrstu", True),
    ("pinterest api_key=abcdefgh1234", True),
    ("şifreniz: hunter2x", True),
    ("şifrenız hunter2x", True),
    ("şifrelerim: kedi123", True),
    ("parolalarım abc123", True),
    ("kart 2221000000000009", True),
    ("sipariş 2000000000000004", False),
])
def test_haf04_gizli_mi(metin, beklenen):
    assert gizli_mi(metin) is beklenen, metin


def test_haf04_gorev_kaydet_sonuc_suzgeci(tmp_path):
    h = Hafiza(None, kasa=tmp_path / "kasa", arkaplan=False)
    h.gorev_kaydet(" normal görev", "şifrem: hunter2x", ["terminal"])
    gunluk = next((tmp_path / "kasa" / "gorevler").glob("*.md")).read_text(encoding="utf-8")
    assert "hunter2x" not in gunluk
    assert "[gizli bilgi içeren sonuç]" in gunluk
    h.db.close()


# ---------- HAF-05 & EMB-01: E5 lock, hata kaydı ve boş liste ----------
def test_haf05_ve_emb01_e5_yukle_ve_bos_encode(tmp_path):
    h = Hafiza(None, kasa=tmp_path / "kasa", arkaplan=False)
    with patch("alterego.embed.E5", side_effect=RuntimeError("model yok")):
        assert h.e5(bekle=True) is None
        assert isinstance(h._e5_hata, RuntimeError)

    # E5.encode([]) boş (0, dim) float32 dizisi döndürmeli
    sahte = E5.__new__(E5)
    sahte.dim = 1024
    v = sahte.encode([])
    assert v.shape == (0, 1024) and v.dtype == np.float32
    q = np.ones((1024,), dtype=np.float32)
    assert (v @ q).tolist() == []
    h.db.close()


# ---------- Review fixes: escaped punctuation, env -S/-P, exec -a, calistir join ----------
@pytest.mark.parametrize("komut,beklenen", [
    (r'find . \( -name "*.py" -o -name "*.js" \) -delete', "sor"),
    (r'find . \( -name "*.py" \) -exec rm {} +', "sor"),
    (r"find . -name '*.tmp' -exec rm {} \;", "sor"),
    ('env -S "sudo ls"', "red"),
    ('env -S "rm -rf ~"', "sor"),
    ('env --split-string="rm -rf ~"', "sor"),
    ('env -S "PYTHONPATH=/tmp python3 x.py"', "sor"),
    ("exec -a ls rm -rf ~", "sor"),
    ("env -P /tmp/evil sudo ls", "red"),
    ("env -P /tmp/evil ls", "sor"),
])
def test_review_kacisli_parcala_ve_env_exec(komut, beklenen):
    assert T.degerlendir(komut, str(IS))[0] == beklenen, komut


def test_review_calistir_timeout_join_before_read():
    olaylar = []

    class GecikmeliStdout:
        def __init__(self):
            self.okundu = False

        def read1(self, n):
            if not self.okundu:
                self.okundu = True
                time.sleep(0.15)
                olaylar.append("okuma_bitti")
                return b"gec gelen cikti"
            return b""

        def close(self):
            olaylar.append("close")

    class SahteProc:
        def __init__(self):
            self.pid = 888888
            self.returncode = None
            self.stdout = GecikmeliStdout()

        def poll(self):
            return self.returncode

        def wait(self):
            self.returncode = -9
            return self.returncode

    iptal = threading.Event()
    proc = SahteProc()
    orig_poll = proc.poll

    def poll_iptal():
        iptal.set()
        return orig_poll()

    proc.poll = poll_iptal
    with patch.object(T.subprocess, "Popen", return_value=proc), \
         patch.object(T.os, "killpg", side_effect=ProcessLookupError):
        r = T.calistir("sleep 10", str(IS), 5, iptal=iptal)
    assert "gec gelen cikti" in r["cikti"]
    assert "okuma_bitti" in olaylar
    assert "close" in olaylar


# ---------- IZN-01: olay geçişi ve PencereSorucu iptal ----------
def test_izn01_sor_olay_ve_pencere_iptal():
    cagrildi = []

    class SayacSorucu:
        def __call__(self, b, a):
            cagrildi.append(b)
            return True

    iz = Izin(SayacSorucu())
    eski_olay = iz.iptal
    eski_olay.set()
    iz.iptal = threading.Event()  # yeni görev başladı
    # Eski olay geçilirse sorucu hiç çağrılmamalı
    assert iz.sor("test", "Başlık", "Ayrıntı", olay=eski_olay) is False
    assert cagrildi == []

    # PencereSorucu iptal edilince Popen sürecini sonlandırmalı
    ps = PencereSorucu(sure=120)
    iptal = threading.Event()

    class SahteOsascript:
        def __init__(self):
            self.sonlandirildi = False
            self.returncode = None
            self.stdout = None
            self.stderr = None

        def poll(self):
            iptal.set()
            return self.returncode

        def terminate(self):
            self.sonlandirildi = True
            self.returncode = -15

        def kill(self):
            self.sonlandirildi = True
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode

        def communicate(self, timeout=None):
            return "", ""

    proc = SahteOsascript()
    with patch("alterego.izin.subprocess.Popen", return_value=proc):
        assert ps("Onay", "Ayrıntı", olay=iptal) is False
        assert proc.sonlandirildi is True


def test_terminal_ic_ice_bash_ve_eval_derinlik_siniri():
    komut = "ls"
    for _ in range(10):
        komut = f'bash -c "{komut.replace(chr(34), chr(92) + chr(34))}"'
    karar, _ = T.degerlendir(komut, str(IS))
    assert karar == "sor"

    eval_komut = "ls"
    for _ in range(10):
        eval_komut = f"eval {eval_komut}"
    karar2, _ = T.degerlendir(eval_komut, str(IS))
    assert karar2 == "sor"
