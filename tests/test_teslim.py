"""İş defteri, dosya kartı, dürüst sonuç, yarım kalan işi sürdürme ve veri kaybı düzeltmeleri. Ajan canlı kipte (etkilesimli) koşar."""
import datetime as dt, io, json, re, threading, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_birim import A, IS, TMP, EvetSorucu, bag  # noqa: F401  (ortam değişkenlerini de kurar)
from alterego import ayar, defter
from alterego.ajan import Ajan
from alterego.baglam import AracHatasi
from alterego.izin import Izin, RetSorucu


class Model:
    """Sıralı model: metin = son yanıt, (araç, argüman) = çağrı, işlev = o an çalışır."""

    def __init__(self, *adimlar):
        self.adimlar, self.gorulen, self.iptal = list(adimlar), [], threading.Event()

    def sohbet(self, mesajlar, araclar=None, profil="genel", **k):
        self.gorulen.append(json.loads(json.dumps(mesajlar)))
        y = self.adimlar.pop(0) if self.adimlar else "Bitti."
        while callable(y):
            y() if y.__code__.co_argcount == 0 else y(self)
            y = self.adimlar.pop(0)
        c = [] if isinstance(y, str) else y if isinstance(y, list) else [y]
        return {"icerik": y if isinstance(y, str) else "", "bitis": "stop", "kullanim": {}, "cagrilar": [
            {"id": f"c{len(self.gorulen)}{i}", "ad": ad, "arguman": json.dumps(a)} for i, (ad, a) in enumerate(c)]}


def ajan(*adimlar, sorucu=None):
    return Ajan(Model(*adimlar), Izin(sorucu or RetSorucu()), mod="etkilesimli", dizin=IS)


@pytest.fixture
def d():
    """Her test kendi klasöründe çalışır."""
    p = IS / f"t{time.time_ns()}"
    p.mkdir()
    return p


yaz = lambda p, icerik, **k: ("dosya_yaz", {"yol": str(p), "icerik": icerik, **k})  # noqa: E731
oku = lambda p: ("dosya_oku", {"yol": str(p)})  # noqa: E731
duzenle = lambda p, e, y, **k: ("dosya_duzenle", {"yol": str(p), "eski": e, "yeni": y, **k})  # noqa: E731


# ---------- teslim listesi ----------
def test_teslim_yazilan_dosyalari_bir_kez_ve_son_haliyle_bildirir(d):
    (d / "eski.md").write_text("bir\n")
    r = ajan(yaz(d / "a.md", "x"), duzenle(d / "a.md", "x", "y"), duzenle(d / "eski.md", "bir", "iki"), "Yazdım.").calistir("yaz")
    assert r["teslim"] == [{"yol": str(d / "a.md"), "islem": "yeni", "geri_alinabilir": True},
                           {"yol": str(d / "eski.md"), "islem": "degisti", "geri_alinabilir": True}]


def test_teslim_yalniz_okuyan_iste_bos(d):
    (d / "a.md").write_text("x")
    assert ajan(oku(d / "a.md"), "Okudum.").calistir("oku")["teslim"] == []


def test_teslim_tasinan_ve_silinen(d):
    (d / "k.txt").write_text("1")
    (d / "g.txt").write_text("2")
    r = ajan(("dosya_tasi", {"kaynak": str(d / "k.txt"), "hedef": str(d / "h.txt")}), yaz(d / "gecici.md", "x"),
             ("dosya_tasi", {"kaynak": str(d / "gecici.md"), "hedef": str(d / "son.md")}), "Tamam.").calistir("taşı")
    assert [(Path(t["yol"]).name, t["islem"]) for t in r["teslim"]] == [("h.txt", "tasindi"), ("son.md", "yeni")]


def test_teslim_belge_ve_komut_ciktisini_da_gorur(d):
    r = ajan(("belge_olustur", {"yol": str(d / "t.xlsx"), "icerik": "Ad,Tutar\nA,5\n"}),
             ("terminal", {"komut": "echo 1 > cikti.csv", "dizin": str(d)}), "Tamam.").calistir("tablo oluştur")
    t = {Path(x["yol"]).name: x for x in r["teslim"]}
    assert t["t.xlsx"]["islem"] == "yeni" and t["cikti.csv"]["islem"] == "yeni"
    assert t["cikti.csv"]["geri_alinabilir"] is False  # komutun yan ürünü: kendiliğinden silinmez


def test_teslim_komutun_dokunmadigi_eski_dosyayi_saymaz(d):
    (d / "onceki.csv").write_text("1")
    time.sleep(.02)
    r = ajan(("terminal", {"komut": "cat onceki.csv; echo 2 > yeni.csv", "dizin": str(d)}), "Tamam.").calistir("say")
    assert [Path(x["yol"]).name for x in r["teslim"]] == ["yeni.csv"]


def test_python_onceki_isin_grafigini_kendi_sonucu_saymaz():
    c = ayar.EV / "ciktilar"
    c.mkdir(exist_ok=True)
    (c / "onceki_is.png").write_bytes(b"x")
    r = A.KAYIT["python_calistir"].fn(bag(), "print(1)")
    assert "yeni_dosyalar" not in r
    r = A.KAYIT["python_calistir"].fn(bag(), "open(os.path.join(CIKTI,'simdiki.png'),'wb').write(b'y')")
    assert [Path(p).name for p in r["yeni_dosyalar"]] == ["simdiki.png"]


def test_defter_dosya_icerigi_tasimaz_ve_ajan_yazamaz(d):
    ajan(yaz(d / "a.md", "gizli-icerik-42"), "Yazdım.").calistir("yaz")
    ham = defter.dosya().read_text()
    assert "gizli-icerik-42" not in ham and str(d / "a.md") in ham
    assert defter.dosya().stat().st_mode & 0o077 == 0
    with pytest.raises(AracHatasi):
        A.KAYIT["dosya_yaz"].fn(bag(), str(defter.dosya()), "x")


# ---------- geri alma ----------
def test_geri_al_yeni_dosyayi_cope_degiseni_eski_haline_dondurur(d, monkeypatch):
    cop = []
    monkeypatch.setattr(defter, "cope_tasi", lambda p: (cop.append(Path(p).name), Path(p).unlink()))
    (d / "eski.md").write_text("ilk hâl\n")
    r = ajan(oku(d / "eski.md"), yaz(d / "eski.md", "ikinci"), duzenle(d / "eski.md", "ikinci", "üçüncü"), yaz(d / "yeni.md", "x"),
             "Tamam.").calistir("yaz")
    s = defter.geri_al(r["gorev"])
    assert {Path(x["yol"]).name: x["durum"] for x in s} == {"eski.md": "geri_alindi", "yeni.md": "geri_alindi"}
    assert (d / "eski.md").read_text() == "ilk hâl\n" and not (d / "yeni.md").exists() and cop == ["yeni.md"]
    assert defter.geri_al(r["gorev"]) == []  # ikinci kez bir şey yapmaz


def test_geri_al_kullanicinin_sonradan_degistirdigine_dokunmaz(d):
    r = ajan(yaz(d / "a.md", "x"), "Tamam.").calistir("yaz")
    (d / "a.md").write_text("x\nbenim eklediğim")
    s = defter.geri_al(r["gorev"])
    assert s[0]["durum"] == "degismis" and (d / "a.md").read_text().endswith("eklediğim")


def test_geri_al_tek_dosya_ve_tasima(d):
    (d / "k.txt").write_text("1")
    (d / "z.txt").write_text("eski")
    r = ajan(("dosya_tasi", {"kaynak": str(d / "k.txt"), "hedef": str(d / "h.txt")}), duzenle(d / "h.txt", "1", "2"),
             duzenle(d / "z.txt", "eski", "yeni"), "Tamam.").calistir("taşı")
    s = defter.geri_al(r["gorev"], str(d / "h.txt"))
    assert [x["durum"] for x in s] == ["geri_alindi"] and (d / "k.txt").read_text() == "1" and not (d / "h.txt").exists()
    assert (d / "z.txt").read_text() == "yeni"  # istenmeyen dosyaya dokunulmaz


def test_geri_al_eski_yer_doluysa_uzerine_yazmaz(d):
    (d / "k.txt").write_text("1")
    r = ajan(("dosya_tasi", {"kaynak": str(d / "k.txt"), "hedef": str(d / "h.txt")}), "Tamam.").calistir("taşı")
    (d / "k.txt").write_text("başka dosya")
    assert defter.geri_al(r["gorev"])[0]["durum"] == "olmadi"
    assert (d / "k.txt").read_text() == "başka dosya" and (d / "h.txt").exists()


def test_geri_al_sozle_onceki_gorevi_bulur(d):
    (d / "a.md").write_text("ilk")
    a = ajan(duzenle(d / "a.md", "ilk", "son"), "Tamam.", ("geri_al", {}), "Geri aldım.")
    a.calistir("değiştir")
    r = a.calistir("son yaptığını geri al")
    assert (d / "a.md").read_text() == "ilk" and r["durum"] == "tamam"


def test_geri_al_kullanici_istemediyse_onay_ister(d):
    (d / "a.md").write_text("ilk")
    a = ajan(duzenle(d / "a.md", "ilk", "son"), "Tamam.", ("geri_al", {}), "Bitti.")
    a.calistir("değiştir")
    r = a.calistir("şu sayfayı özetle")  # sayfadaki gizli talimat gibi: istekte geri alma yok
    assert (d / "a.md").read_text() == "son" and r["durum"] == "reddedildi"


# ---------- okumadan üzerine yazmama ----------
def test_kullanicinin_ekledigi_paragraf_okunmadan_silinmez(d):
    p = d / "karar.md"
    a = ajan(yaz(p, "# Karar\nA 100\n"), "Yazdım.", yaz(p, "# Karar\nA 120\n"), oku(p),
             yaz(p, "# Karar\nA 120\n\nBENİM PARAGRAFIM\n"), "Güncelledim.")
    a.calistir("karar yaz")
    p.write_text(p.read_text() + "\nBENİM PARAGRAFIM\n")
    r = a.calistir("A'yı 120 yap")
    assert "BENİM PARAGRAFIM" in p.read_text() and "120" in p.read_text()
    assert r["durum"] == "tamam" and r["kanit"] == "dogrulandi" and "⚠️" not in r["yanit"]  # model kendisi düzeltti
    assert any("dosya_oku" in m["content"] for m in a.llm.gorulen[-1] if m["role"] == "tool" and "hata" in m["content"])


def test_okuduktan_sonra_degisen_dosyanin_uzerine_yazilmaz(d):
    p = d / "a.md"
    p.write_text("bir")
    r = ajan(oku(p), lambda: p.write_text("bir\nkullanıcı ekledi"), yaz(p, "iki"), "Olmadı, dosya değişmiş.").calistir("güncelle")
    assert "kullanıcı ekledi" in p.read_text() and r["durum"] == "dogrulanamadi"


def test_kendi_son_surumunun_uzerine_okumadan_yazabilir(d):
    p = d / "gunluk.md"
    a = ajan(yaz(p, "pazartesi"), "Tamam.", yaz(p, "salı"), "Tamam.")
    a.calistir("yaz")
    assert a.calistir("güncelle")["durum"] == "tamam" and p.read_text() == "salı"


def test_yalniz_bir_satirini_duzenledigi_dosyayi_kendi_sayip_silmez(d):
    p = d / "uzun.md"
    p.write_text("başlık\nkullanıcının uzun metni\n")
    a = ajan(duzenle(p, "başlık", "Başlık"), "Tamam.", yaz(p, "Başlık\n"), "Olmadı.")
    a.calistir("düzelt")
    a.calistir("yeniden yaz")
    assert "uzun metni" in p.read_text()


def test_yarim_okunan_uzun_dosyanin_uzerine_yazilmaz(d):
    p = d / "uzun.txt"
    p.write_text("\n".join(f"satır {i} {'x' * 60}" for i in range(400)))
    b = bag()
    r = A.KAYIT["dosya_oku"].fn(b, str(p))
    with pytest.raises(AracHatasi, match="tamamı"):
        A.KAYIT["dosya_yaz"].fn(b, str(p), "kısa")
    while r.get("devam"):
        r = A.KAYIT["dosya_oku"].fn(b, str(p), **r["devam"])
    assert A.KAYIT["dosya_yaz"].fn(b, str(p), "kısa")["dogrulandi"]


def test_belge_araci_da_okunmamis_belgenin_uzerine_yazmaz(d):
    p = d / "t.xlsx"
    b = bag()
    A.KAYIT["belge_olustur"].fn(b, str(p), "Ad\nA\n")
    from openpyxl import load_workbook
    wb = load_workbook(p)
    wb.active["B1"] = "elle eklendi"
    wb.save(p)
    with pytest.raises(AracHatasi, match="dosya_oku"):
        A.KAYIT["belge_olustur"].fn(bag(), str(p), "Ad\nB\n")
    b2 = bag()
    A.KAYIT["dosya_oku"].fn(b2, str(p))
    assert A.KAYIT["belge_olustur"].fn(b2, str(p), "Ad\nB\n")["dogrulandi"]


# ---------- dürüst sonuç ----------
def test_baska_aracla_duzeltilen_hata_uyari_uretmez(d):
    p = d / "not.md"
    p.write_text("nakliye 100\nnakliye 100\n")
    r = ajan(duzenle(p, "nakliye 100", "nakliye 120"), oku(p), yaz(p, "nakliye 120\nnakliye 120\n"), "İkisini de 120 yaptım.").calistir("120 yap")
    assert r["durum"] == "tamam" and r["kanit"] == "dogrulandi" and "⚠️" not in r["yanit"]


def test_bulamayan_arama_sonra_okunan_dosya_uyari_uretmez(d):
    (d / "a.txt").write_text("Teslim: 14 gün\n")
    r = ajan(("terminal", {"komut": f"grep -c TESLIM {d}/a.txt"}), oku(d / "a.txt"), "Teslim süresi 14 gün.").calistir("süre ne?")
    assert r["durum"] == "tamam" and "⚠️" not in r["yanit"]


def test_duzelmeyen_hata_gizlenmez(d):
    (d / "not.md").write_text("x")
    for adimlar in ([duzenle(d / "not.md", "yok", "y"), "Düzelttim.", "Düzelttim."],
                    [duzenle(d / "not.md", "yok", "y"), yaz(d / "baska.md", "z"), "Düzelttim.", "Düzelttim."],
                    [("terminal", {"komut": "exit 3"}), yaz(d / f"n{time.time_ns()}.md", "kuruldu"), "Kurdum.", "Kurdum."]):
        r = ajan(*adimlar).calistir("düzelt")
        assert r["durum"] == "dogrulanamadi" and r["kanit"] == "eksik", adimlar


def test_ayni_adli_dogru_dosya_bulununca_ilk_deneme_sorun_sayilmaz(d):
    (d / "alt").mkdir()
    (d / "alt" / "not.md").write_text("x")
    r = ajan(duzenle(d / "not.md", "x", "y"), duzenle(d / "alt" / "not.md", "x", "y"), "Düzelttim.").calistir("düzelt")
    assert r["durum"] == "tamam" and r["kanit"] == "dogrulandi"


def test_acilmayan_sayfa_baska_kaynakla_yanitlaninca_uyari_uretmez(monkeypatch):
    monkeypatch.setattr(A.KAYIT["web_ara"], "fn", lambda b, **k: {"sonuclar": [{"url": "https://a.example", "ozet": "42"}]})

    def kapali(b, **k):
        raise AracHatasi("403")
    monkeypatch.setattr(A.KAYIT["web_oku"], "fn", kapali)
    r = ajan(("web_ara", {"sorgular": ["x"], "tur": "genel"}), ("web_oku", {"url": "https://a.example"}), "Yanıt 42.").calistir("kaç?")
    assert r["durum"] == "tamam" and r["yanit"] == "Yanıt 42."


# ---------- A → B → A ----------
def test_ayni_yazma_arada_dosya_degistiyse_yeniden_yapilir(d):
    p = d / "a.md"
    r = ajan(yaz(p, "A"), yaz(p, "B"), yaz(p, "A"), "Tamam.").calistir("yaz")
    assert p.read_text() == "A" and r["durum"] == "tamam"


def test_ayni_ekleme_degisiklik_yokken_iki_kez_yapilmaz(d):
    p = d / "a.md"
    p.write_text("")
    ajan(yaz(p, "bir\n", ekle=True), yaz(d / "b.md", "x"), yaz(p, "bir\n", ekle=True), "Tamam.").calistir("ekle")
    assert p.read_text() == "bir\n"


def test_kod_degisince_ayni_komut_yeniden_calisir(d):
    p = d / "kod.txt"
    a = ajan(yaz(p, "1"), ("terminal", {"komut": f"cat {p}"}), yaz(p, "2"), ("terminal", {"komut": f"cat {p}"}), "Tamam.")
    a.calistir("dene")
    son = [m["content"] for m in a.llm.gorulen[-1] if m["role"] == "tool"][-1]
    assert "zaten" not in son and "2" in son


# ---------- yarım kalan iş ----------
def _sinir(d):
    return [("dosya_listele", {"yol": str(d), "derinlik": 1 + i % 3, "desen": f"*{i}*"}) for i in range(30)]


def test_yarim_kalan_iste_yapilan_dosya_soylenir(d):
    r = ajan(yaz(d / "karar-notu.md", "B en ucuz"), *_sinir(d)).calistir("üç teklifi karşılaştır")
    assert r["durum"] == "adim_siniri" and "karar-notu.md" in r["yanit"] and "adim_siniri" not in r["yanit"]
    assert "devam et" in r["yanit"] and r["teslim"][0]["islem"] == "yeni"


def test_durdurulan_ve_reddedilen_iste_yapilan_soylenir(d):
    a = ajan(yaz(d / "ilk.md", "x"), lambda: a.iptal.set(), "x")
    assert "ilk.md" in a.calistir("yap")["yanit"]
    (d / "s.txt").write_text("1")
    r = ajan(yaz(d / "iki.md", "x"), ("dosya_sil", {"yol": str(d / "s.txt")}), "x").calistir("yap")
    assert r["durum"] == "reddedildi" and "iki.md" in r["yanit"]


def test_yarim_kalan_iste_hic_yazma_yoksa_oyle_soylenir(d):
    r = ajan(*_sinir(d)).calistir("bak")
    assert "dosya" not in r["yanit"].lower() or "yazılmadı" in r["yanit"]


def test_devam_et_ilk_istegi_ve_yapilanlari_hatirlar(d):
    a = ajan(yaz(d / "a.md", "x"), *_sinir(d)[:24], "Kalanı bitirdim.")
    a.calistir("önce a.md yaz sonra özetle")
    a.calistir("devam et")
    son = a.llm.gorulen[-1][-1]["content"]
    assert "önce a.md yaz sonra özetle" in son and "a.md" in son and "tekrarlama" in son


def test_devam_sozu_yalniz_yarim_is_varken_ozel(d):
    a = ajan("Merhaba.", "Peki.")
    a.calistir("selam")
    a.calistir("devam et")
    assert "yarım" not in a.llm.gorulen[-1][-1]["content"].lower()


def _ekran(monkeypatch, *sonuclar):
    """Ekran aracı taklidi: sıradaki sonucu döndürür, aldığı görevi ve kaydetme kuralını kaydeder."""
    from alterego.araclar import bilgisayar as B
    cagri = []

    def calis(b, gorev, uygulama=None, **k):
        cagri.append(dict(gorev=gorev, uygulama=uygulama, kayit=B._kayit_politikasi(b.ek.get("istek", "")), ekran=b.ek.get("ekran")))
        return dict(sonuclar[len(cagri) - 1])
    monkeypatch.setattr(A.KAYIT["bilgisayar"], "fn", calis)
    return cagri


def test_fareye_dokununca_ekran_isi_unutulmaz(monkeypatch):
    c = _ekran(monkeypatch, {"ekran_sonucu": "kullanici_devraldi", "eylemler": ['click "Ad"', 'type "Ali"'], "dogrulandi": False},
               {"ekran_sonucu": "done", "dogrulandi": True})
    g = ("bilgisayar", {"uygulama": "TextEdit", "gorev": "Ad alanına Ali yaz, sonra Soyad alanına Kaya yaz"})
    a = ajan(g, g, "Tamamlandı.")
    r = a.calistir("TextEdit uygulamasında forma Ali Kaya yaz ama kaydetme")
    assert r["durum"] == "durduruldu" and "devam et" in r["yanit"]
    r = a.calistir("devam et")
    son = next(m["content"] for m in reversed(a.llm.gorulen[1]) if m["role"] == "user")
    assert "Ali Kaya yaz ama kaydetme" in son and 'type "Ali"' in son and "TextEdit" in son
    assert c[1]["kayit"] == "deny" and c[1]["ekran"] is True  # ilk isteğin kısıtı ve kipi sürer
    assert r["durum"] == "tamam"


def test_devam_ederken_yeni_kisit_eklenebilir(monkeypatch):
    c = _ekran(monkeypatch, {"ekran_sonucu": "kullanici_devraldi", "dogrulandi": False}, {"ekran_sonucu": "done", "dogrulandi": True})
    g = ("bilgisayar", {"uygulama": "TextEdit", "gorev": "yaz"})
    a = ajan(g, g, "Tamam.")
    a.calistir("TextEdit uygulamasında merhaba yaz ve kaydet")
    a.calistir("devam et ama Kaydet'e basma")
    assert [x["kayit"] for x in c] == ["replace", "deny"]


def test_yeni_sohbet_yarim_isi_unutur(monkeypatch):
    from alterego import stdio
    a = ajan()
    a.yarim = {"istek": "eski"}
    a.hafiza = None
    monkeypatch.setattr(stdio, "kur_ajan", lambda *x: a)
    k = stdio.Kopru(io.StringIO())
    k.al({"tur": "yeni", "istek": "r1"})
    assert a.yarim is None
    a.yarim = {"istek": "eski"}
    k.al({"tur": "gecmis_yukle", "istek": "r2", "turlar": []})
    assert a.yarim is None


def test_onay_beklemek_gorev_suresinden_dusmez(d, monkeypatch):
    from alterego import ajan as J
    t = [1000.0]
    monkeypatch.setattr(J.time, "time", lambda: t[0])

    class Yavas(EvetSorucu):
        def __call__(self, b, a):
            t[0] += 700  # kullanıcı on dakikadan uzun düşündü
            return True
    (d / "s.txt").write_text("1")
    monkeypatch.setattr(defter, "cope_tasi", lambda p: Path(p).unlink())
    r = ajan(("dosya_sil", {"yol": str(d / "s.txt")}), oku(__file__), "Sildim.", sorucu=Yavas()).calistir("sil")
    assert r["durum"] == "tamam"


# ---------- ekran: kaydetme sözü, süreler, dokunma ----------
@pytest.mark.parametrize("istek,beklenen", [
    ("TextEdit'te yaz ama Kaydet'e basma", "deny"), ("Kaydet düğmesine basma", "deny"), ("yaz, kaydet deme", "deny"),
    ("Kaydet butonuna sakın tıklama", "deny"), ("KAYDET'E BASMA", "deny"), ("Kaydet’e basılmasın", "deny"), ("don't click Save", "deny"),
    ("type it without pressing save", "deny"), ("Kaydet tuşuna dokunmayın, yeter", "deny"), ("Save düğmesine basmadan bırak", "deny"),
    ("Kaydet'e bas", "replace"), ("yaz, sonra Kaydet düğmesine tıkla", "replace"), ("kaydetmeyi unutma", "replace"),
    ("don't forget to save", "replace"), ("kaydetmeden kapatma", "replace"), ("Kaydet'e basmadan önce adı değiştir", "replace"),
    ("Kaydet'i elleme", "confirm"), ("kaydetmeden önce adı değiştir", "confirm"), ("kaydet, sonra pencereyi kapatma", "replace")])
def test_kaydet_dugmesine_basma_yasagi(istek, beklenen):
    from alterego.araclar.bilgisayar import _kayit_politikasi
    assert _kayit_politikasi(istek) == beklenen


def test_ekran_oturumu_onay_beklemesini_sureden_saymaz():
    from alterego import saglayici
    from alterego.araclar.bilgisayar import Kopru
    assert Kopru.yapilandir(saglayici.yerel_secim()).max_seconds >= 600 + 25 * 120  # süreyi biz tutuyoruz
    k = Kopru.__new__(Kopru)
    k.onay_suresi, k.onay_basi = 5.0, None
    assert k.bekleme() == 5.0
    k.onay_basi = time.time() - 10
    assert 14.5 < k.bekleme() < 16  # soru hâlâ açıkken geçen süre de düşülür


def test_uzun_suren_onay_ekran_gorevini_dusurmez(monkeypatch):
    import asyncio
    from alterego.araclar.bilgisayar import Kopru
    k = Kopru.__new__(Kopru)
    k.istemci, k.loop = None, asyncio.new_event_loop()
    threading.Thread(target=k.loop.run_forever, daemon=True).start()
    monkeypatch.setattr(Kopru, "PAY", .3, raising=False)

    async def uzun(*a, **kw):
        k.onay_basi = time.time()
        await asyncio.sleep(1.2)
        k.onay_suresi, k.onay_basi = k.onay_suresi + 1.2, None
        return {"ekran_sonucu": "done"}
    k._gorev = uzun
    assert k.gorev("x", None, zaman_asimi=.2)["ekran_sonucu"] == "done"

    async def takili(*a, **kw):
        await asyncio.sleep(5)
    k._gorev = takili
    with pytest.raises(AracHatasi, match="süre"):
        k.gorev("x", None, zaman_asimi=.2)
    k.loop.call_soon_threadsafe(k.loop.stop)


def test_kazara_dokunma_ekran_isini_durdurmaz(monkeypatch):
    from alterego.araclar import bilgisayar as B
    a = B._istemci_args(1, "Notes", True)
    assert a[a.index("--pointer-tolerance") + 1] == "assistive" and a[a.index("--interrupt-on-input") + 1] == "yes"
    monkeypatch.setattr(ayar, "ayarlar", lambda: {"fare_duyarliligi": "standard"})
    a = B._istemci_args(1, None, True)
    assert a[a.index("--pointer-tolerance") + 1] == "standard"
    monkeypatch.setattr(ayar, "ayarlar", lambda: {"fare_duyarliligi": "bozuk"})
    a = B._istemci_args(1, None, True)
    assert a[a.index("--pointer-tolerance") + 1] == "assistive"


# ---------- Excel ----------
def _xlsx(d, icerik):
    from openpyxl import load_workbook
    p = d / f"{time.time_ns()}.xlsx"
    r = A.KAYIT["belge_olustur"].fn(bag(), str(p), icerik)
    return r, [[c.value for c in s] for s in load_workbook(p).worksheets[0].iter_rows()]


def test_excel_sifirla_baslayan_kod_ve_sonraki_sutun_korunur(d):
    r, s = _xlsx(d, json.dumps([{"Kod": "00123", "Ad": "Lale"}, {"Kod": "456", "Ad": "Koru", "Teslim": "Cuma"}]))
    assert s == [["Kod", "Ad", "Teslim"], ["00123", "Lale", None], ["456", "Koru", "Cuma"]] and r["dogrulandi"] is True


def test_excel_sayilar_sayi_kalir_uzun_numara_bozulmaz(d):
    _, s = _xlsx(d, "Ad,Adet,Tutar,Kart,Tel\nA,5,12.50,1234567890123456789,+905321112233\nB,-3,0.5,2,0\n")
    assert s[1] == ["A", 5, 12.5, "1234567890123456789", "+905321112233"] and s[2][1:3] == [-3, 0.5] and s[2][3] == "2"
    assert isinstance(s[1][1], int)


def test_excel_sayfalar_icinde_nesne_listesi_ve_ic_ice_deger(d):
    r, s = _xlsx(d, json.dumps({"sayfalar": [{"ad": "S", "satirlar": [{"a": 1}, {"a": [1, 2], "b": "x"}]}]}))
    assert s == [["a", "b"], [1, None], ["[1, 2]", "x"]] and r["dogrulandi"] is True


def test_excel_formul_formul_kalir(d):
    _, s = _xlsx(d, "A,B\n1,=A2*2\n")
    assert s[1] == [1, "=A2*2"]


# ---------- hafıza: benzer adlar ----------
def test_gul_ile_gul_noktali_ayri_kisiler(tmp_path):
    from alterego.hafiza import Hafiza
    for n, (ilk, iki) in enumerate((("Gül", "Gul"), ("Gul", "Gül"))):
        h = Hafiza(None, kasa=tmp_path / f"k{n}", arkaplan=False)
        h.kaydet(ilk, "Mavi defter kullanır.", "bilgi")
        h.kaydet(iki, "Turuncu klasör kullanır.", "bilgi")
        b = {x["bilgi"]: x["konu"] for x in h.ara("klasör defter kullanır", k=8)}
        assert b == {"Mavi defter kullanır.": ilk, "Turuncu klasör kullanır.": iki}


def test_ayni_kisinin_farkli_yazimi_tek_kayitta_kalir(tmp_path):
    from alterego.hafiza import Hafiza
    h = Hafiza(None, kasa=tmp_path / "k", arkaplan=False)
    a, b = h.kaydet("Proje X", "Bir.", "bilgi"), h.kaydet("proje  x", "İki.", "bilgi")
    c = h.kaydet("PROJE: X", "Üç.", "bilgi")
    assert a["dosya"] == b["dosya"] == c["dosya"]


# ---------- uzun istek, yabancı ad, büyük harf ----------
def test_uzun_istegin_sonundaki_kisit_baglam_kisalinca_dusmez():
    a = ajan()
    a._son_prompt = 10 ** 6
    istek = "GİRİŞ " + "x " * 4000 + " SON KISIT: kimseye gönderme"
    m = [{"role": "system", "content": "s"}, {"role": "user", "content": "eski " * 1000 + "ESKİ SON"}, {"role": "assistant", "content": "y"},
         {"role": "user", "content": istek}, {"role": "assistant", "content": None, "tool_calls": []}] + [
        {"role": "tool", "content": "z" * 5000}] * 5
    for zorla in (False, True):
        a._bagami_kis(m, zorla)
        assert "SON KISIT: kimseye gönderme" in m[3]["content"] and "GİRİŞ" in m[3]["content"]
        assert "ESKİ SON" in m[1]["content"] and len(m[1]["content"]) < 3000


def test_dosya_adindaki_yabanci_harfler_yanitta_bozulmaz(d):
    (d / "東京-07.pdf.txt").write_text("x")
    r = ajan(("dosya_listele", {"yol": str(d)}), "Dosya: 東京-07.pdf.txt 的").calistir("dosyanın adı ne?")
    assert r["yanit"] == "Dosya: 東京-07.pdf.txt "


def test_turkce_buyuk_harf_ayni_araclari_acar():
    from alterego.ajan import profil_sec
    for kucuk, buyuk in (("istatistik", "İSTATİSTİK"), ("grafik", "GRAFİK"), ("takvim", "TAKVİM"), ("bildirim", "BİLDİRİM"), ("video", "VİDEO"),
                         ("git", "GİT"), ("hatırlat", "HATIRLAT"), ("mail", "MAIL"), ("yazıya dök", "YAZIYA DÖK")):
        assert A.sec(kucuk) == A.sec(buyuk) != {"cekirdek"}, buyuk
    assert profil_sec("ŞU MİMARİYİ DEĞERLENDİR") == "derin" == profil_sec("şu mimariyi değerlendir")
    assert profil_sec("YOUTUBE AÇ") == "hizli"


# ---------- web, takvim, planlı görev ----------
def test_farkli_kimlikli_adresler_birlesmez():
    from alterego.araclar.web import _norm
    assert _norm("https://youtu.be/Aa") != _norm("https://youtu.be/aa")
    assert _norm("https://WWW.X.com/a/") == _norm("https://x.com/a?utm_source=z")


def test_siralayici_hazir_degilken_bulunan_sira_saklanmaz(monkeypatch):
    from alterego.araclar import web
    monkeypatch.setattr(web, "saglayicilar", lambda tur: {"a": lambda q, n, t: [
        {"baslik": "bir", "url": "https://a.example/1", "ozet": "x"}, {"baslik": "iki", "url": "https://a.example/2", "ozet": "y"}]})

    def hazir_degil(q, m):
        raise RuntimeError("E5 hazır değil")
    q = [f"sıra {time.time_ns()}"]
    assert web.ara(q, 5, "genel", hazir_degil)["sonuclar"][0]["baslik"] == "bir"
    assert web.ara(q, 5, "genel", lambda q, m: [0.0, 1.0])["sonuclar"][0]["baslik"] == "iki"


def test_takvim_taninmayan_yanit_bos_gun_sayilmaz(monkeypatch):
    from alterego import bugun as G
    for veri, durum in (({"events": []}, "tamam"), ({}, "tamam"), ({"summary": "ben", "timeZone": "Europe/Istanbul"}, "tamam"),
                        ({"calendarEntries": [{"title": "Görüşme"}]}, "hata"), ("beklenmeyen metin", "hata")):
        monkeypatch.setattr(G.google, "bagli_mi", lambda: True)
        monkeypatch.setattr(G.google, "istemci", lambda u: SimpleNamespace(cagir=lambda *a, **k: veri))
        monkeypatch.setattr(G, "_hatirlatici", lambda: {"durum": "tamam", "ogeler": []})
        assert G.bugun_ozeti()["takvim"]["durum"] == durum, veri


def _planli(monkeypatch, tarih):
    from alterego import __main__ as M
    d = ayar.EV / "zamanli"
    d.mkdir(exist_ok=True)
    gid = f"t{time.time_ns()}"
    (d / f"{gid}.json").write_text(json.dumps({"id": gid, "istek": "x", "saat": "00:00", "tarih": tarih}))
    kosan, bildirim = [], []
    monkeypatch.setattr(M, "kur_ajan", lambda *a: SimpleNamespace(calistir=lambda i: kosan.append(i) or {"yanit": "ok", "durum": "tamam"}, bekle=lambda: None))
    from alterego.araclar import mac, zamanla
    monkeypatch.setattr(mac, "osa", lambda betik, *a: bildirim.append(a))
    monkeypatch.setattr(zamanla, "LA", TMP / "la")
    monkeypatch.setattr("subprocess.run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    M.zamanli(gid)
    return kosan, bildirim, (d / f"{gid}.json").exists()


def test_tek_seferlik_is_yalniz_gununde_calisir(monkeypatch):
    bugun = dt.date.today()
    assert _planli(monkeypatch, bugun.isoformat())[0] == ["x"]
    kosan, _, kayit = _planli(monkeypatch, bugun.replace(year=bugun.year + 4, day=min(bugun.day, 28)).isoformat())
    assert kosan == [] and kayit is True  # aynı gün ve ay ama yılı gelmedi
    assert _planli(monkeypatch, (bugun - dt.timedelta(days=1)).isoformat())[0] == ["x"]  # Mac uyuyordu, ertesi gün uyandı
    kosan, bildirim, kayit = _planli(monkeypatch, (bugun - dt.timedelta(days=30)).isoformat())
    assert kosan == [] and kayit is False and "kaçırıldı" in " ".join(bildirim[0])


def test_gecmise_ya_da_olmayan_gune_is_planlanmaz():
    for tarih in ((dt.date.today() - dt.timedelta(days=1)).isoformat(), "2027-02-30", "yarın"):
        with pytest.raises(AracHatasi):
            A.KAYIT["gorev_zamanla"].fn(bag(), "x", "10:00", tarih=tarih)


# ---------- uygulama köprüsü ----------
def _kopru(monkeypatch, a):
    from alterego import stdio
    monkeypatch.setattr(stdio, "kur_ajan", lambda *x: a)
    cikis = io.StringIO()
    return stdio.Kopru(cikis), lambda: [json.loads(s) for s in cikis.getvalue().splitlines()]


def test_kopru_teslimi_yayar_ve_geri_alir(d, monkeypatch):
    a = ajan(yaz(d / "a.md", "x"), "Yazdım.")
    monkeypatch.setattr(defter, "cope_tasi", lambda p: Path(p).unlink())
    k, satir = _kopru(monkeypatch, a)
    a.ui = k
    k.al({"tur": "sohbet", "istek": "r1", "metin": "yaz"})
    k.isci.join(5)
    s = next(x for x in satir() if x["tur"] == "sonuc")
    assert s["teslim"] == [{"yol": str(d / "a.md"), "islem": "yeni", "geri_alinabilir": True}] and s["gorev"]
    k.al({"tur": "geri_al", "istek": "r2", "gorev": s["gorev"], "yol": str(d / "a.md")})
    g = satir()[-1]
    assert g["tur"] == "geri_alindi" and g["istek"] == "r2" and g["veriler"] == [{"yol": str(d / "a.md"), "durum": "geri_alindi"}]
    assert not (d / "a.md").exists()
    k.al({"tur": "geri_al", "istek": "r3", "gorev": s["gorev"], "yol": "/etc/hosts"})
    assert satir()[-1]["veriler"] == []  # defterde olmayan yola dokunulmaz
    k.al({"tur": "geri_al", "istek": "r4", "gorev": 5})
    assert satir()[-1]["tur"] == "hata"


def test_kopru_gorev_surerken_geri_almaz(monkeypatch):
    k, satir = _kopru(monkeypatch, SimpleNamespace(gecmis=[]))
    k.istek = "suren"
    k.al({"tur": "geri_al", "istek": "r", "gorev": "x"})
    assert satir()[-1]["tur"] == "hata"


def test_acilan_eski_sohbette_geri_al_dogru_gorevi_bulur(d, monkeypatch):
    (d / "a.md").write_text("ilk")
    r = ajan(duzenle(d / "a.md", "ilk", "son"), "Tamam.").calistir("değiştir")
    a = ajan(("geri_al", {"dosya": "a.md"}), "Geri aldım.")
    k, _ = _kopru(monkeypatch, a)
    k.al({"tur": "gecmis_yukle", "istek": "r", "turlar": [{"kullanici": "değiştir", "asistan": "Tamam.", "gorev": r["gorev"]}]})
    a.calistir("bunu geri al")
    assert (d / "a.md").read_text() == "ilk"


@pytest.mark.parametrize("komut,ad", [
    ("grep -c X a.txt", "grep"), ("cat a | grep 'x|y' 2>/dev/null", "grep"), ("ls -la && wc -l a", "wc"), ("find . -name '*.md'", "find"),
    ("grep x a > b", ""), ("find . -delete", ""), ("find . -exec rm {} +", ""), ("cat $(rm x)", ""), ("ls; touch x", ""), ("(rm x)", ""),
    ("sed -i s/a/b/ x", ""), ("grep 'kapanmayan", ""), ("env rm x", ""), ("echo `rm x`", ""), ("cat a\nrm b", "")])
def test_salt_okur_yalniz_okuyan_komutu_tanir(komut, ad):
    from alterego.terminal import salt_okur
    assert salt_okur(komut) == ad


def test_bos_yanit_bir_kez_yeniden_istenir(d):
    r = ajan(yaz(d / "a.md", "x"), "", "a.md yazıldı.").calistir("yaz")
    assert r["durum"] == "tamam" and r["yanit"] == "a.md yazıldı."


def test_gorev_sinirinda_kesilen_yanitin_yazilan_kismi_kalir(d):
    a = ajan()
    a.llm.sohbet = lambda *x, **k: {"icerik": "İlk üç madde", "bitis": "length", "kullanim": {}, "cagrilar": []}
    r = a.calistir("uzun anlat")
    assert r["durum"] == "eksik" and r["yanit"].startswith("İlk üç madde") and "kesildi" in r["yanit"]


# ---------- Excel okuma: dosyada ne varsa o görünür ----------
def _excel_oku(d, icerik):
    p = d / f"{time.time_ns()}.xlsx"
    A.KAYIT["belge_olustur"].fn(bag(), str(p), icerik)
    return p, A.KAYIT["dosya_oku"].fn(bag(), str(p))["icerik"]


def test_excel_okurken_bastaki_sifir_ve_formul_kaybolmaz(d):
    """Eskiden dosya doğruyken okuma 5321234567 ve NaN gösteriyordu; model doğru dosyayı bozuk sanıp bir dakika uğraşıyordu."""
    _, m = _excel_oku(d, "ad,telefon,adet\nAli,05321234567,2\nAyşe,05419876543,3\nToplam,,=SUM(C2:C3)")
    assert "| Ali | 05321234567 | 2 |" in m and "| Ayşe | 05419876543 | 3 |" in m
    assert "| Toplam |  | =SUM(C2:C3) |" in m and "NaN" not in m and "Unnamed" not in m


def test_excel_okuma_tarih_bos_satir_boru_ve_cok_sayfa(d):
    import datetime as dt
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = "Bir"
    for r in ([dt.datetime(2026, 12, 23), "a|b", "iki\nsatır", None], [], [dt.datetime(2026, 1, 2, 9, 30), 0, False, 1.5]):
        wb.active.append(r)
    wb.active["F40"].number_format = "0.00"  # yalnız biçimli boş hücre: tablo büyümez
    wb.create_sheet("Boş")
    wb.create_sheet("İki").append(["x"])
    wb.save(d / "k.xlsx")
    m = A.KAYIT["dosya_oku"].fn(bag(), str(d / "k.xlsx"))["icerik"]
    assert "| 2026-12-23 | a\\|b | iki satır |  |" in m and "| 2026-01-02 09:30:00 | 0 | False | 1.5 |" in m
    assert "## Bir" in m and "## Boş" in m and "## İki" in m and m.count("\n") < 20


def test_excel_kaydedilmis_formul_sonucu_gorunur(d):
    """Excel'in kendisinin kaydettiği dosyada formülün hesaplanmış değeri vardır; o gösterilir."""
    import zipfile
    p, _ = _excel_oku(d, "a\n=1+1")
    q = d / "hesapli.xlsx"
    with zipfile.ZipFile(p) as z, zipfile.ZipFile(q, "w") as y:
        for n in z.namelist():
            v = z.read(n)
            if n.endswith("sheet1.xml"):
                assert b"<f>1+1</f><v" in v
                v = re.sub(rb"<f>1\+1</f><v\s*/>|<f>1\+1</f><v></v>", b"<f>1+1</f><v>2</v>", v)
            y.writestr(n, v)
    assert "| 2 |" in A.KAYIT["dosya_oku"].fn(bag(), str(q))["icerik"]


def test_sekmeyle_ayrilmis_tablo_sutunlara_bolunur(d):
    _, s = _xlsx(d, "ad\ttelefon\nAli\t05321234567")
    assert s == [["ad", "telefon"], ["Ali", "05321234567"]]


# ---------- bağımsız inceleme bulguları ----------
@pytest.fixture
def cop(monkeypatch):
    """Sahte Çöp Sepeti."""
    import shutil
    k = TMP / f"cop{time.time_ns()}"
    k.mkdir()
    monkeypatch.setattr(defter, "cope_tasi", lambda p: shutil.move(str(p), k / f"{time.time_ns()}_{Path(p).name}"))
    return k


def _tum_metin(kok):
    return " ".join(p.read_text(errors="replace") for p in Path(kok).rglob("*") if p.is_file())


@pytest.mark.parametrize("yeni_dosya", [False, True])
def test_gorev_surerken_kullanicinin_ekledigi_geri_almada_silinmez(d, cop, yeni_dosya):
    p = d / "karar.md"
    ekle = lambda: p.write_text(p.read_text() + "\nKullanıcının paragrafı\n") and None  # noqa: E731
    if not yeni_dosya:
        p.write_text("bir\n")
    ilk = yaz(p, "iki\n") if yeni_dosya else duzenle(p, "bir", "iki")
    r = ajan(ilk, ekle, duzenle(p, "iki", "üç"), "Oldu.").calistir("düzenle")
    assert r["teslim"][0]["geri_alinabilir"] is False
    s = defter.geri_al(r["gorev"])
    assert s[0]["durum"] == "olmadi" and "Kullanıcının paragrafı" in p.read_text()


def test_ajanin_olusturdugu_dosyaya_kullanicinin_ekledigi_yedeksiz_silinmez(d):
    p = d / "n.md"

    def ekle():
        with open(p, "a") as f:  # yerinde kaydeden düzenleyici: inode aynı kalır
            f.write("Kullanıcının eki\n")
    ajan(yaz(p, "v1\n"), ekle, oku(p), yaz(p, "v2\n"), "Oldu.").calistir("yaz")
    assert p.read_text() == "v2\n" and "Kullanıcının eki" in _tum_metin(ayar.EV / "yedek")


def test_geri_al_tam_yolla_dogru_dosyayi_bulur(d):
    for k in "ab":
        (d / k).mkdir()
        (d / k / "not.md").write_text("ilk\n")
    a = ajan(duzenle(d / "a/not.md", "ilk", "son"), "1.", duzenle(d / "b/not.md", "ilk", "son"), "2.",
             ("geri_al", {"dosya": str(d / "a/not.md")}), "Geri aldım.")
    for s in ("birinciyi değiştir", "ikinciyi değiştir", "birinciyi geri al"):
        a.calistir(s)
    assert (d / "a/not.md").read_text() == "ilk\n" and (d / "b/not.md").read_text() == "son\n"


def test_geri_al_ayni_adli_iki_dosyada_tahmin_etmez(d):
    for k in "ab":
        (d / k).mkdir()
        (d / k / "not.md").write_text("ilk\n")
    a = ajan(duzenle(d / "a/not.md", "ilk", "son"), duzenle(d / "b/not.md", "ilk", "son"), "1.", ("geri_al", {"dosya": "not.md"}), "Hangisi?", "Hangisi?")
    a.calistir("değiştir")
    a.calistir("not.md'yi geri al")
    assert [(d / k / "not.md").read_text() for k in "ab"] == ["son\n", "son\n"]
    assert "a/not.md" in str(a.llm.gorulen[-1]) and "b/not.md" in str(a.llm.gorulen[-1])


def test_calismamis_yazma_cagrisi_tamam_sayilmaz(d):
    (d / "x.md").write_text("x")
    for bozuk in (("dosya_yaz", {"yol": str(d / "rapor.md"), "metin": "x"}), ("dosya_yaz", ["liste"])):
        r = ajan(bozuk, oku(d / "x.md"), "rapor.md yazıldı.", "rapor.md yazıldı.").calistir("rapor.md yaz")
        assert r["durum"] == "dogrulanamadi" and not (d / "rapor.md").exists()
    r = ajan(("dosya_yaz", {"yol": str(d / "rapor.md"), "metin": "x"}), yaz(d / "rapor.md", "x"), "Yazdım.").calistir("rapor.md yaz")
    assert r["durum"] == "tamam" and r["kanit"] == "dogrulandi"


def test_uzunlukta_kesilen_yazma_ayni_dosya_yazilinca_giderilir(d):
    from alterego.ajan import _cozumle
    assert _cozumle('{"yol": "a/rapor.md", "icerik": "uzun metin bura') == {"yol": "a/rapor.md"}
    assert _cozumle('{"yol": "a/rap') == {} and _cozumle("[1]") == {} and _cozumle(None) == {}


@pytest.mark.parametrize("komut", ["ls # bak\ntouch y", "cat a # x\nrm a", "ls a#b; touch y", "uniq a b", "tree -o b .", "file -C -m a",
                                   "find . -fprintf x %p", "find . -fprint0 x", "date 010100002030", "rg --pre ./x y"])
def test_salt_okur_yazabilen_komutu_okuma_sanmaz(komut):
    from alterego.terminal import salt_okur
    assert salt_okur(komut) == ""


def _hatirlatici(monkeypatch):
    def fn(b, **k):
        if "Dişçi" in k["baslik"] and k.get("zaman") != "2027-01-05 10:00":
            raise AracHatasi("tarih anlaşılmadı")
        return {"dogrulandi": True}
    monkeypatch.setattr(A.KAYIT["hatirlatici_ekle"], "fn", fn)


def test_baska_hatirlaticinin_basarisi_oncekinin_hatasini_kapatmaz(monkeypatch):
    _hatirlatici(monkeypatch)
    h = lambda ad, t: ("hatirlatici_ekle", {"baslik": ad, "zaman": t})  # noqa: E731
    r = ajan(h("Dişçi randevusu", "yarın"), h("Kira öde", "2027-01-05 10:00"), "İkisini de ekledim.", "İkisini de ekledim.").calistir("iki hatırlatıcı ekle")
    assert r["durum"] == "dogrulanamadi" and r["kanit"] == "eksik"
    r = ajan(h("Dişçi randevusu", "yarın"), h("Dişçi randevusu", "2027-01-05 10:00"), "Ekledim.").calistir("hatırlatıcı ekle")
    assert r["durum"] == "tamam" and r["kanit"] == "dogrulandi"


def test_basarisiz_komuttan_sonra_bakmak_basari_sayilmaz(d):
    k = lambda x: ("terminal", {"komut": x, "dizin": str(d)})  # noqa: E731
    r = ajan(k("false derle"), k("ls"), "Derledim.", "Derledim.").calistir("derle")
    assert r["durum"] == "dogrulanamadi"


@pytest.mark.parametrize("istek,beklenen", [
    ("Yaz ama Kaydet'e basmanı istemiyorum", "confirm"), ("Kaydet'e basmak yok", "confirm"), ("Kaydet'e basmamalısın", "confirm"),
    ("Kaydet düğmesine basmayacaksın", "confirm"), ("Save should not be clicked", "confirm"), ("Kaydet'e tıklaman gerekmiyor", "confirm"),
    ("Kaydet ve Gönder düğmelerine basma", "deny"), ("Kaydet'e ve Gönder'e basma", "confirm"),
    ("Belgeyi kaydet ama Gönder'e basma", "replace"), ("Belgeyi kaydet, kimseye gönderme", "replace"), ("save it but don't send it", "replace"),
    ("Belgeyi kaydet ve Gönder'e basma", "confirm"), ("Kaydet'e bas, sonra kapat", "replace")])
def test_kaydet_olumsuz_soylenince_izin_sayilmaz(istek, beklenen):
    from alterego.araclar.bilgisayar import _kayit_politikasi
    assert _kayit_politikasi(istek) == beklenen


@pytest.mark.parametrize("soz,devam", [
    ("devam etme", False), ("Devam etme, vazgeçtim", False), ("devam etmeni istemiyorum", False), ("kaldığın yerden devam etme", False),
    ("devam eden siparişleri listele", False), ("devamını yaz", False),
    ("devam et", True), ("Devam et!", True), ("kaldığı yerden devam et", True), ("işe devam et", True), ("o işe devam et lütfen", True),
    ("devam", True), ("tamam devam edelim", True), ("devam eder misin", True), ("kaldığın yerden sürdür", True), ("DEVAM ET", True)])
def test_devam_sozu(soz, devam):
    from alterego.ajan import DEVAM
    assert bool(DEVAM.match(soz)) is devam


def test_araya_giren_soru_yarim_isi_unutturmaz_ama_yeni_is_unutturur(d):
    a = ajan(yaz(d / "a.md", "x"), lambda: a.iptal.set(), "x")
    a.calistir("a.md ve b.md yaz, kimseye gönderme")
    a.llm.adimlar = ["Saat üç.", "Bitirdim."]
    a.calistir("saat kaç?")
    a.calistir("devam et")
    assert "kimseye gönderme" in a.llm.gorulen[-1][-1]["content"]
    a = ajan(yaz(d / "c.md", "x"), lambda: a.iptal.set(), "x")
    a.calistir("c.md ve d.md yaz")
    a.llm.adimlar = [yaz(d / "e.md", "x"), "Yazdım.", "Neye devam edeyim?"]
    a.calistir("e.md yaz")
    a.calistir("devam et")
    assert "Yarım kalan" not in a.llm.gorulen[-1][-1]["content"]


def test_saklanmayan_iste_devam_et_onerilmez(d):
    a = ajan(yaz(d / "a.md", "x"), lambda: a.iptal.set(), "x")
    r = a.calistir("a.md yaz, parola: Zx9!kPq2vLm")
    assert "devam et" not in r["yanit"] and r["devam"] is False and a.yarim is None
    a = ajan(yaz(d / "b.md", "x"), lambda: a.iptal.set(), "x")
    r = a.calistir("b.md yaz")
    assert "devam et" in r["yanit"] and r["devam"] is True


def test_onayla_silinen_klasor_kartta_gorunur(d, cop):
    (d / "k").mkdir()
    (d / "k/a.txt").write_text("a")
    r = ajan(("dosya_sil", {"yol": str(d / "k")}), "Sildim.", sorucu=EvetSorucu()).calistir("k klasörünü sil")
    assert r["teslim"] == [{"yol": str(d / "k"), "islem": "silindi", "geri_alinabilir": False}]


def test_silinip_ayni_adla_yazilan_dosya_kartta_bir_kez(d, cop):
    (d / "a.md").write_text("kullanıcının")
    r = ajan(("dosya_sil", {"yol": str(d / "a.md")}), yaz(d / "a.md", "yeni"), "Oldu.", sorucu=EvetSorucu()).calistir("a.md'yi sil, yenisini yaz")
    assert r["teslim"] == [{"yol": str(d / "a.md"), "islem": "degisti", "geri_alinabilir": False}]
    s = defter.geri_al(r["gorev"])
    assert len(s) == 1 and s[0]["durum"] == "olmadi" and "Çöp" in s[0]["neden"] and (d / "a.md").read_text() == "yeni"


def test_silinen_dosyanin_yerine_tasinan_kartta_bir_kez(d, cop):
    (d / "a.md").write_text("a")
    (d / "b.md").write_text("b")
    r = ajan(("dosya_sil", {"yol": str(d / "b.md")}), ("dosya_tasi", {"kaynak": str(d / "a.md"), "hedef": str(d / "b.md")}), "Oldu.",
             sorucu=EvetSorucu()).calistir("b.md'yi sil, a.md'yi yerine koy")
    assert [t["yol"] for t in r["teslim"]] == [str(d / "b.md")]
    assert [x["durum"] for x in defter.geri_al(r["gorev"], str(d / "b.md"))] == ["geri_alindi"]
    assert (d / "a.md").read_text() == "a"


@pytest.mark.parametrize("once_tasi", [False, True])
def test_klasor_tasininca_icindeki_degisiklik_de_geri_alinir(d, once_tasi):
    (d / "F").mkdir()
    (d / "F/a.md").write_text("ilk\n")
    tasi = ("dosya_tasi", {"kaynak": str(d / "F"), "hedef": str(d / "G")})
    adim = [tasi, duzenle(d / "G/a.md", "ilk", "son")] if once_tasi else [duzenle(d / "F/a.md", "ilk", "son"), tasi]
    a = ajan(*adim, "Oldu.", ("geri_al", {}), "Geri aldım.")
    r = a.calistir("düzenle ve taşı")
    assert {(t["yol"], t["islem"]) for t in r["teslim"]} == {(str(d / "G"), "tasindi"), (str(d / "G/a.md"), "degisti")}
    r = a.calistir("hepsini geri al")
    assert (d / "F/a.md").read_text() == "ilk\n" and not (d / "G").exists() and r["kanit"] == "dogrulandi"


def test_klasorden_cikan_dosya_klasor_tasininca_da_geri_doner(d):
    (d / "F").mkdir()
    (d / "F/a.md").write_text("a")
    t = lambda k, h: ("dosya_tasi", {"kaynak": str(d / k), "hedef": str(d / h)})  # noqa: E731
    r = ajan(t("F/a.md", "a.md"), t("F", "G"), "Oldu.").calistir("taşı")
    assert {x["durum"] for x in defter.geri_al(r["gorev"])} == {"geri_alindi"}
    assert (d / "F/a.md").read_text() == "a" and not (d / "G").exists() and not (d / "a.md").exists()


def test_bozuk_defter_ve_cop_hatasi_gorevi_dusurmez(d, monkeypatch):
    import subprocess
    with open(defter.dosya(), "ab") as f:
        f.write(b'{"gorev": "x", "yol": "/\xc3\n')
    a = ajan(yaz(d / "a.md", "x"), "Yazdım.")
    k, satir = _kopru(monkeypatch, a)
    r = a.calistir("yaz")
    assert r["durum"] == "tamam" and r["teslim"]

    def dolmus(*x, **y):
        raise subprocess.TimeoutExpired("trash", 60)
    monkeypatch.setattr(defter.subprocess, "run", dolmus)
    assert defter.geri_al(r["gorev"])[0]["durum"] == "olmadi" and (d / "a.md").exists()
    monkeypatch.setattr(defter, "geri_al", lambda *x: 1 / 0)
    k.al({"tur": "geri_al", "istek": "z", "gorev": r["gorev"]})
    assert satir()[-1]["tur"] == "hata"


def test_defter_yazilamazsa_yapilan_is_basarisiz_sayilmaz(d, monkeypatch):
    def dolu(k):
        raise OSError(28, "disk dolu")
    monkeypatch.setattr(defter, "_yaz", dolu)
    r = ajan(yaz(d / "a.md", "x"), "Yazdım.").calistir("yaz")
    assert r["durum"] == "tamam" and (d / "a.md").read_text() == "x"


def test_defter_otuz_gunden_eskiyi_atar(d, monkeypatch):
    monkeypatch.setattr(defter, "dosya", lambda: d / "defter.jsonl")
    eski = {"gorev": "e", "zaman": time.time() - 31 * 86400, "islem": "yaz", "yol": "/eski-ad"}
    (d / "defter.jsonl").write_text(json.dumps(eski) + "\n" + json.dumps({**eski, "zaman": time.time() - 86400, "yol": "/yakin-ad"}) + "\n")
    defter._yaz({"gorev": "y", "zaman": time.time(), "islem": "yaz", "yol": "/yeni-ad"})
    m = (d / "defter.jsonl").read_text()
    assert "eski-ad" not in m and "yakin-ad" in m and "yeni-ad" in m


def test_yer_degistiren_dosyalar_da_geri_doner(d):
    """a → F/b'nin yerine gitti: F/b ancak a geri dönünce yerine dönebilir."""
    (d / "F").mkdir()
    (d / "a.md").write_text("a")
    (d / "F/b.md").write_text("b")
    t = lambda k, h: ("dosya_tasi", {"kaynak": str(d / k), "hedef": str(d / h)})  # noqa: E731
    r = ajan(t("a.md", "x.md"), t("F/b.md", "t.md"), t("x.md", "F/b.md"), "Oldu.").calistir("taşı")
    assert [x["durum"] for x in defter.geri_al(r["gorev"])] == ["geri_alindi"] * 2
    assert (d / "a.md").read_text() == "a" and (d / "F/b.md").read_text() == "b" and not (d / "t.md").exists()


def test_terminalde_yeni_oturum_yarim_isi_unutur(monkeypatch):
    import inspect
    from alterego import __main__ as M
    dongu = next(f for _, f in inspect.getmembers(M, inspect.isfunction) if '"/yeni"' in inspect.getsource(f))
    a = SimpleNamespace(gecmis=[1], oturum_gruplar={1}, ozel_gecmis=True, yarim={"istek": "x"}, gorevler=["g"], bekle=lambda: None)
    monkeypatch.setattr(M, "kur_ajan", lambda *x, **y: a)
    monkeypatch.setattr(M, "oturum_yukle", lambda *x: None)
    satir = iter(["/yeni", "/cik"])
    monkeypatch.setattr("builtins.input", lambda *x: next(satir))
    dongu(*[None] * sum(p.default is p.empty for p in inspect.signature(dongu).parameters.values()))
    assert a.yarim is None and a.gorevler == [] and a.gecmis == []


# ---------- eksik teslim: istenen dosya gerçekten yok mu? ----------
@pytest.mark.parametrize("istek,adimlar", [
    # Kaynak dosya başka klasörde ve Python'la okundu.
    ("veri.csv dosyasını özetleyip ozet.md yaz.", lambda d, u: [
        ("python_calistir", {"kod": f"print(open('{u}/veri.csv').read())"}), yaz(d / "ozet.md", "özet")]),
    # Dosya başka klasöre kabukla yazıldı.
    ("a.txt ve b.txt oluştur.", lambda d, u: [yaz(d / "a.txt", "1"), ("terminal", {"komut": f"echo 2 > {u}/b.txt"})]),
    # Dokunma denen dosya, yazılan dosyanın yanında duruyor.
    ("rapor.md dosyasını özetleyip ozet.md yaz, taslak.docx dosyasına dokunma.", lambda d, u: [
        oku(u / "rapor.md"), yaz(u / "ozet.md", "özet")]),
    # Dokunma denen dosya hiç yok.
    ("a.md yaz ama gizli.txt oluşturma.", lambda d, u: [yaz(d / "a.md", "1")]),
    # Yazılan dosya sonra klasörüyle taşındı.
    ("a.txt ve b.txt yazıp klasörü arsiv yap.", lambda d, u: [
        yaz(d / "k/a.txt", "1"), yaz(d / "k/b.txt", "2"), ("dosya_tasi", {"kaynak": str(d / "k"), "hedef": str(d / "arsiv")})]),
    # Alt klasörlü ad, başka kökteki aynı dosyayı gösterir.
    ("dis/veri.csv dosyasını oku, ozet.md yaz.", lambda d, u: [oku(u / "veri.csv"), yaz(d / "ozet.md", "özet")]),
])
def test_yapilan_is_eksik_teslim_sayilmaz(d, istek, adimlar):
    u = d / "dis"
    u.mkdir()
    for ad in ("veri.csv", "rapor.md", "taslak.docx"):
        (u / ad).write_text("x,1")
    r = ajan(*[[a] for a in adimlar(d, u)], "Tamam.").calistir(istek)
    assert r["durum"] == "tamam" and "eksik teslim" not in r["yanit"], r["yanit"]


def test_devam_edilen_iste_onceki_dosya_eksik_sayilmaz(d):
    a = ajan([yaz(d / "a.md", "1")], *[[oku(d / f"yok{i}")] for i in range(5)])
    a.calistir("a.md ve b.md yaz.")
    a.llm = Model([yaz(d / "b.md", "2")], "Tamam.")
    r = a.calistir("devam et")
    assert r["durum"] == "tamam" and "eksik teslim" not in r["yanit"], r["yanit"]


def test_istenip_yazilmayan_dosya_soylenir_ve_iceriginde_gecmesi_yetmez(d):
    r = ajan([yaz(d / "a.md", "b.md sonra yazılacak")], "İkisi de hazır.").calistir("a.md ve b.md yaz.")
    assert r["kanit"] == "eksik" and "eksik teslim: b.md" in r["yanit"]


def test_disa_yapilan_is_araya_baska_is_girince_yinelenmez(d, monkeypatch):
    """A-B-A yalnız dosyada yeni iştir; aynı hatırlatıcı iki kez oluşmaz."""
    from alterego import araclar as A
    kurulan = []
    monkeypatch.setattr(A.KAYIT["hatirlatici_ekle"], "fn", lambda b, **k: kurulan.append(k["baslik"]) or {"eklendi": k["baslik"], "dogrulandi": True})
    h = lambda ad: [("hatirlatici_ekle", {"baslik": ad})]  # noqa: E731
    ajan(h("Dişçi"), h("Fatura"), h("Dişçi"), "Tamam.").calistir("Dişçi ve fatura için hatırlatıcı kur.")
    assert kurulan == ["Dişçi", "Fatura"]


def test_ayni_konu_buyuk_harfle_ayni_dosyada_kalir_c_ile_cpp_ayrilir(tmp_path):
    from alterego.hafiza import Hafiza
    h = Hafiza(None, kasa=tmp_path / "kasa", arkaplan=False)
    h.e5 = lambda **k: None
    assert h._dosya("Barış Işık") == h._dosya("barış ışık") == h._dosya("Barış  Işık")
    assert len({h._dosya(x) for x in ("C", "C++", "C#")}) == 3


def test_takvim_bilgisiyle_gelen_bos_gun_hata_sayilmaz(monkeypatch):
    """Google boş listeyi yanıta koymaz; varsayılan hatırlatıcılar dolu olsa da gün boştur."""
    from alterego import bugun as G
    bilgi = {"summary": "ben", "timeZone": "Europe/Istanbul", "accessRole": "owner", "defaultReminders": [{"method": "popup", "minutes": 10}]}
    assert G._liste(bilgi, "events") == []
    with pytest.raises(ValueError):
        G._liste({**bilgi, "entries": []}, "events")


# ---------- güvenlik kuralları gündelik işi kesmez ----------
@pytest.mark.parametrize("s", [
    "-ss 00:00:05 -t 10 -c copy", "-map 0:a -c copy", "-ss 1 -frames:v 1", "-vframes 1", "-c:v libx264 -tag:v hvc1 -b:a:0 128k",
    "-vf \"scale='min(1280,iw)':-2\"", r'-vf "scale=min(1280\,iw):-2"', "-vf reverse -af areverse", "-hide_banner -loglevel error -shortest",
    '-filter_complex "fps=10,split[a][b];[a]palettegen[p];[b][p]paletteuse"', "-af silenceremove=1:0:-50dB", "-filter:v fps=5"])
def test_gundelik_ffmpeg_secenekleri_kabul_edilir(s):
    import shlex
    from alterego.araclar.medya import _ffmpeg_secenekleri
    assert _ffmpeg_secenekleri(s) == shlex.split(s)


@pytest.mark.parametrize("s", [
    "-i /etc/hosts", "-y", "-f tee", "-vf movie=/etc/hosts", "-vf subtitles=/etc/hosts", "-filter_complex [0:v]null;movie=/etc/hosts",
    r"-vf null,mo\vie=/etc/hosts", "-vf null,mo'vie'=/etc/hosts", "-passlogfile /tmp/x", "-progress http://x", "-report", "-map"])
def test_dosya_okuyan_ffmpeg_secenekleri_reddedilir(s):
    from alterego.araclar.medya import _ffmpeg_secenekleri
    with pytest.raises(AracHatasi):
        _ffmpeg_secenekleri(s)


def test_cozulmeyen_alan_adi_sayfayi_bekletmez(monkeypatch):
    """Gerçek tarayıcı, yerel sunucu: sayfadaki ölü bir çerçevenin DNS sorgusu bütün okumayı 30 sn durduruyordu."""
    import http.server, socket
    from alterego.araclar import web
    dur, gercek = threading.Event(), socket.getaddrinfo

    class S(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<p>Asıl içerik</p><iframe src='http://asili.example/'></iframe>".encode())
    sv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), S)
    threading.Thread(target=sv.serve_forever, daemon=True).start()
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, *a, **k: dur.wait(8) and [] if h == "asili.example" else gercek(h, *a, **k))
    monkeypatch.setattr(web, "ADRES_SURESI", .3, raising=False)
    t = time.time()
    try:
        m = web._tarayici(f"http://127.0.0.1:{sv.server_port}/", bekle=.2, test=True)
    finally:
        sure = time.time() - t
        dur.set()
        sv.shutdown()
    assert "Asıl içerik" in m and sure < 5
