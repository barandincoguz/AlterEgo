"""Model sağlayıcıları: seçim, anahtar, istek biçimi, hatalar, sır maskesi, yedek. Gerçek sağlayıcı ve Keychain kullanılmaz."""
import json, os, stat, threading, time

import pytest

from test_birim import IS, A, Izin, RetSorucu, ayar, _senaryo  # noqa: F401  (test alanını ve ortamı kurar)
from alterego import saglayici as S


@pytest.fixture(autouse=True)
def temiz_alan(monkeypatch, tmp_path):
    """Her test boş ayarla ve bellekteki sahte Anahtar Zinciri ile başlar. Gerçek Qwen4 başlatılamaz, durdurulamaz."""
    import keyring
    from alterego import model
    monkeypatch.setattr(model, "ST", tmp_path / "model-durumu")
    for ad in ("baslat", "durdur", "yapilandir", "denetle"):
        monkeypatch.setattr(model, ad, lambda *a, _ad=ad, **k: pytest.fail(f"test gerçek modele dokundu: model.{_ad}"))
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


# ---------- bulut isteği ----------
from sahte_saglayici import Sahte, cagri, metin, parca  # noqa: E402

ANAHTAR = "sk-or-v1-0123456789abcdef0123"
SORU = [{"role": "user", "content": "merhaba"}]
ARAC = [{"type": "function", "function": {"name": "not_al", "parameters": {"type": "object"}}}]


@pytest.fixture
def sahte(monkeypatch):
    """sahte(senaryo…, saglayici=…, **seçim) → (sunucu, LLM). Beklemeler testte kısaltılır."""
    from alterego import llm as L
    acik = []
    monkeypatch.setattr(L, "BEKLEME", (0.01, 0.01))
    monkeypatch.setattr(ayar, "OMLX", "http://127.0.0.1:9/v1")  # yerel modele yanlışlıkla gidilmesin
    monkeypatch.setattr(S.Secim, "disari", property(lambda s: s.bulut))  # sahte sunucu Mac'te ama uzaktaymış gibi davranılsın

    def kur(*senaryolar, **k):
        srv = Sahte(*senaryolar)
        acik.append(srv)
        s = _ds(**{**dict(adres=srv.adres), **k})
        S.anahtar_yaz(s.saglayici, ANAHTAR)
        m = L.LLM(srv.adres)
        m.secim = s
        return srv, m
    yield kur
    for x in acik:
        x.kapat()


def _hata(m, **k):
    from alterego.llm import LLMHatasi
    with pytest.raises(LLMHatasi) as e:
        m.sohbet(SORU, yedek=False, **k)
    assert ANAHTAR not in str(e.value)
    return e.value


def test_yerel_istek_degismedi():
    from alterego.llm import LLM
    srv = Sahte(metin("selam"))
    LLM(srv.adres).sohbet(SORU, ARAC, "genel")
    g = srv.gelen[0]
    assert g["govde"] == {"model": f"{ayar.MODEL}:genel", "messages": SORU, "max_tokens": 4096, "stream": True,
                          "stream_options": {"include_usage": True}, "tools": ARAC}
    assert g["yol"] == "/v1/chat/completions"
    srv.kapat()


def test_openrouter_govdesi(sahte):
    srv, m = sahte(metin("selam"))
    y = m.sohbet(SORU, ARAC, "genel")
    g = srv.istekler[0]
    assert y["icerik"] == "selam" and g["model"] == "deepseek/deepseek-v4.1-flash-1214"
    assert g["provider"] == {"zdr": True, "data_collection": "deny"} and g["reasoning"] == {"effort": "high"}
    assert g["max_tokens"] > 4096  # görünmeyen düşünme yanıt payını yemesin
    assert srv.gelen[0]["basliklar"]["Authorization"] == "Bearer " + ANAHTAR
    assert "alterego" not in json.dumps({k: v for k, v in srv.gelen[0]["basliklar"].items()}).lower()


def test_openrouter_saklama_sarti_kapatilabilir(sahte):
    srv, m = sahte(metin("selam"), saklamasin=False)
    m.sohbet(SORU)
    assert "provider" not in srv.istekler[0]


@pytest.mark.parametrize("duzeyler,profil,beklenen", [
    (("none", "low", "high", "max"), "hizli", "low"), (("none", "low", "high", "max"), "derin", "max"),
    (("minimal", "low", "medium"), "genel", "medium"), (("medium", "high"), "hizli", "medium"), (("none",), "genel", None), ((), "derin", None)])
def test_dusunme_duzeyi(sahte, duzeyler, profil, beklenen):
    srv, m = sahte(metin("x"), saglayici="deepseek", dusunme=duzeyler)
    m.sohbet(SORU, profil=profil)
    assert srv.istekler[0].get("reasoning_effort") == beklenen
    assert "reasoning" not in srv.istekler[0] and "provider" not in srv.istekler[0]


def test_deepseek_dusunce_geri_doner(sahte):
    srv, m = sahte(dict(olaylar=[parca({"reasoning_content": "önce "}), parca({"reasoning_content": "düşün"}), parca({"content": "yanıt"}),
                                 parca(bitis="stop"), "[DONE]"]), saglayici="deepseek")
    akan = []
    y = m.sohbet(SORU, akis=akan.append)
    assert y["dusunce"] == {"reasoning_content": "önce düşün"} and y["icerik"] == "yanıt" and akan == ["yanıt"]


def test_openrouter_dusunce_ayrintisi_birlesir(sahte):
    d = lambda i, **k: parca({"reasoning": "gizli", "reasoning_details": [dict(type="reasoning.text", index=i, **k)]})  # noqa: E731
    srv, m = sahte(dict(olaylar=[d(0, text="bir "), d(0, text="iki", signature="imza"), d(1, text="üç"), parca({"content": "tamam"}),
                                 parca(bitis="stop"), "[DONE]"]))
    y = m.sohbet(SORU)
    assert y["dusunce"] == {"reasoning_details": [dict(type="reasoning.text", index=0, text="bir iki", signature="imza"),
                                                  dict(type="reasoning.text", index=1, text="üç")]}
    assert y["icerik"] == "tamam"


def test_gemini_imzasi_korunur(sahte):
    imza = {"google": {"thought_signature": "abc"}}
    srv, m = sahte(cagri("not_al", {"a": 1}, extra_content=imza), saglayici="gemini")
    c = m.sohbet(SORU, ARAC)["cagrilar"][0]
    assert c["ek"] == {"extra_content": imza} and json.loads(c["arguman"]) == {"a": 1}


def test_indissiz_ve_kimliksiz_cagrilar_karismaz(sahte):
    """Bazı sunucular paralel çağrıları index ya da id olmadan tek parçada yollar; argümansız araçta metin boş gelir."""
    f = lambda ad, a, **k: {"type": "function", "function": {"name": ad, "arguments": a}, **k}  # noqa: E731
    srv, m = sahte(dict(olaylar=[parca({"tool_calls": [f("a", "{}"), f("b", "")]}, bitis="tool_calls"), "[DONE]"]), saglayici="ollama")
    c = m.sohbet(SORU, ARAC)["cagrilar"]
    assert [x["ad"] for x in c] == ["a", "b"] and len({x["id"] for x in c}) == 2 and c[1]["arguman"] == "{}"


def test_yorum_ve_bos_choices_bozuk_sayilmaz(sahte):
    srv, m = sahte(dict(olaylar=[": OPENROUTER PROCESSING"] * 8 + [{"choices": []}, {"id": "x"}, parca({"content": "geldi"}), parca({"role": "assistant", "content": None}),
                                                                   parca(bitis="stop"), "[DONE]"]))
    assert m.sohbet(SORU)["icerik"] == "geldi"


def test_kullanim_ve_maliyet(sahte):
    srv, m = sahte(metin("a", "b", kullanim={"prompt_tokens": 50, "completion_tokens": 5, "cost": 0.0012}))
    k = m.sohbet(SORU)["kullanim"]
    assert k["cost"] == 0.0012 and k["time_to_first_token"] >= 0 and k["sure"] >= 0


# ---------- hatalar ----------
@pytest.mark.parametrize("durum,govde,kod,metinde", [
    (401, "Incorrect API key provided: " + ANAHTAR, "anahtar", "Model bölümünden"), (403, "forbidden", "anahtar", "anahtar"),
    (403, "Key limit exceeded (total limit)", "kredi", "kredi"), (402, "Insufficient credits", "kredi", "OpenRouter kredin bitti"),
    (404, "No endpoints found", "yok", "başka model seç"), (413, "", "baglam", "sığmadı"),
    (400, "This model's maximum context length is 1000 tokens", "baglam", "sığmadı"), (400, "bad param " + ANAHTAR, "istek", "kabul etmedi"),
    (422, "x", "istek", "kabul etmedi"), (429, "slow down", "sinir", "yoğun"), (503, "overloaded", "sunucu", "yanıt vermiyor"),
    (408, "", "sunucu", "yanıt vermiyor")])
def test_hata_kodlari(sahte, durum, govde, kod, metinde):
    srv, m = sahte(dict(durum=durum, govde=json.dumps({"error": {"message": govde, "code": durum}})))
    e = _hata(m)
    assert e.kod == kod and metinde in str(e)
    assert len(srv.istekler) == (3 if kod in ("sinir", "sunucu") else 1)


def test_429_sonrasi_duzelir(sahte):
    srv, m = sahte(dict(durum=429), metin("oldu"))
    assert m.sohbet(SORU)["icerik"] == "oldu" and len(srv.istekler) == 2


def test_akis_icinde_hata(sahte):
    """OpenRouter bazı hataları 200 yanıtın içinde yollar."""
    srv, m = sahte(dict(olaylar=[{"error": {"code": 402, "message": "Insufficient credits"}}]))
    assert _hata(m).kod == "kredi"
    srv, m = sahte(dict(olaylar=[parca({"content": "yarım"}), {"error": {"code": 502, "message": "upstream"}}]))
    assert _hata(m).kod == "akis" and len(srv.istekler) == 1  # başlamış yanıt aynı modele yeniden sorulmaz


def test_kopan_akis(sahte):
    srv, m = sahte(dict(olaylar=[parca({"content": "yarım"})]))
    assert _hata(m).kod == "akis"


def test_yarim_arac_cagrisi_calismaz(sahte):
    srv, m = sahte(dict(olaylar=[parca({"tool_calls": [{"index": 0, "id": "c", "function": {"name": "not_al", "arguments": '{"a":'}}]})]))
    assert _hata(m, araclar=ARAC).kod == "akis"


def test_internet_yok(monkeypatch, sahte):
    srv, m = sahte(metin("x"), adres="http://127.0.0.1:9/v1")
    assert _hata(m).kod == "ag"


def test_yonlendirme_izlenmez(sahte):
    hedef = Sahte(metin("çalındı"))
    srv, m = sahte(dict(durum=307, basliklar={"location": hedef.adres + "/chat/completions"}))
    assert _hata(m).kod == "istek" and hedef.gelen == []
    hedef.kapat()


def test_anahtar_yoksa_istek_gitmez(sahte):
    srv, m = sahte(metin("x"))
    S.anahtar_sil("openrouter")
    assert _hata(m).kod == "anahtar" and srv.gelen == []


def test_bulut_iptali_hemen_keser(sahte):
    from alterego.llm import Iptal
    srv, m = sahte(lambda g: time.sleep(5) or metin("geç"))
    olay = threading.Event()
    threading.Timer(.15, olay.set).start()
    t = time.time()
    with pytest.raises(Iptal):
        m.sohbet(SORU, iptal=olay)
    assert time.time() - t < 2


# ---------- sır maskesi ----------
ENV = """# ayarlar
API_KEY=abcd1234efgh5678ijkl
OPENAI="sk-proj-abcdefghijklmnopqrstuvwx"
DB_PASSWORD=Kedi1234!
PORT=8080
"""
OZEL = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA7\nqwertyuiop\n-----END RSA PRIVATE KEY-----"


def _maske():
    from alterego.sirlar import Maske
    return Maske()


def test_env_dosyasi_gidip_gelir():
    m = _maske()
    g = m.gizle(ENV)
    for sir in ("abcd1234efgh5678ijkl", "sk-proj-abcdefghijklmnopqrstuvwx", "Kedi1234!"):
        assert sir not in g
    import re
    assert re.search(r"^API_KEY=⟦SIR-\d⟧$", g, re.M) and "PORT=8080" in g and "# ayarlar" in g
    assert m.ac(g) == ENV and m.var_mi(g) and not m.var_mi(ENV)


def test_ayni_sir_ayni_yer_tutucu_ve_ic_ice_acma():
    m = _maske()
    a, b = m.gizle("api_key: abcd1234efgh5678"), m.gizle("yine api_key: abcd1234efgh5678 burada")
    assert "⟦SIR-1⟧" in a and "⟦SIR-1⟧" in b and "⟦SIR-2⟧" not in b
    assert m.ac({"icerik": [a, 3, None], "yol": "x"}) == {"icerik": ["api_key: abcd1234efgh5678", 3, None], "yol": "x"}
    assert m.var_mi({"x": [{"y": "⟦SIR-1⟧"}]}) and not m.var_mi({"x": 1})


def test_bilinen_sir_baska_baglamda_da_gizlenir():
    """Önce `API_KEY=x` diye görülen değer, sonra tek başına geçerse de gitmez."""
    m = _maske()
    m.gizle("API_KEY=abcd1234efgh5678ijkl")
    assert "abcd1234efgh5678ijkl" not in m.gizle("komut çıktısı: abcd1234efgh5678ijkl tamam")


@pytest.mark.parametrize("metin,sir", [
    ("wifi şifresi: Mavi-Deniz9", "Mavi-Deniz9"), ("my password is hunter22", "hunter22"), ("kart 4111 1111 1111 1111 ile", "4111 1111 1111 1111"),
    ("Authorization: Bearer abcdefghijklmnop1234", "abcdefghijklmnop1234"), (OZEL, "MIIEowIBAAKCAQEA7"), (OZEL, "qwertyuiop"),
    ("ghp_abcdefghijklmnopqrstuvwxyz0123456789", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"), ("PIN: 4821", "4821")])
def test_maskelenen(metin, sir):
    m = _maske()
    g = m.gizle(metin)
    assert sir not in g and m.ac(g) == metin


@pytest.mark.parametrize("metin", [
    "IBAN TR33 0006 1005 1978 6457 8413 26", "TC kimlik 10000000146", "doğrulama kodu: 482913", "şifremi unuttum", "şifre sıfırlama sayfasını aç",
    "pinterest'i aç", "token sayısı kaç", "bu modelin token kullanımı 490000 oldu", "sipariş no 4111 1111 1111 1112", "05321234567", "parola yöneticisi öner",
    "şifre alanına tıkla", ""])
def test_gundelik_metin_degismez(metin):
    assert _maske().gizle(metin) == metin


def test_kullanicinin_yazdigi_yer_tutucu_sahte_deger_acmaz():
    m = _maske()
    assert m.ac("⟦SIR-7⟧") == "⟦SIR-7⟧"


# ---------- ajan döngüsü ----------
@pytest.fixture
def ajan(sahte, monkeypatch):
    """ajan(senaryo…, **seçim) → (sunucu, Ajan). Görev başında okunan seçim sahte sağlayıcıdır."""
    from alterego.ajan import Ajan

    def kur(*senaryolar, sorucu=None, **k):
        srv, m = sahte(*senaryolar, **k)
        s = m.secim
        monkeypatch.setattr(S, "secim", lambda: s)
        a = Ajan(m, Izin(sorucu or RetSorucu()), mod="test", dizin=IS)
        return srv, a
    return kur


def _roller(g):
    return [m["role"] for m in g["messages"]]


def test_gecmis_bulutta_tek_baglam(ajan):
    srv, a = ajan(metin("tamam"))
    a.gecmis = [{"role": "user", "content": "adım ne"}, {"role": "assistant", "content": "Bilmiyorum"}]
    a.calistir("peki saat kaç")
    m = srv.istekler[0]["messages"]
    assert _roller(srv.istekler[0]) == ["system", "user", "user"]
    assert m[1]["content"].startswith("Önceki konuşma") and "adım ne" in m[1]["content"] and "Bilmiyorum" in m[1]["content"]
    assert m[2]["content"].endswith("peki saat kaç")


def test_gecmis_yerelde_ayni():
    a = _senaryo(Izin(RetSorucu()), ["tamam"])
    a.gecmis = [{"role": "user", "content": "adım ne"}, {"role": "assistant", "content": "Bilmiyorum"}]
    a.calistir("peki saat kaç")
    assert [m["role"] for m in a.llm.gelen[0][0]] == ["system", "user", "assistant", "user"]


def test_dusunce_ve_ek_alanlar_sonraki_istekte_aynen_gider(ajan):
    imza = {"google": {"thought_signature": "s"}}
    srv, a = ajan(cagri("dosya_oku", {"yol": str(IS / "yok.txt")}, once=[parca({"reasoning_content": "dosyaya bakayım"})], extra_content=imza),
                  metin("dosya bulunamadı"), saglayici="deepseek")
    a.calistir("yok.txt dosyasını oku")
    m = next(x for x in srv.istekler[1]["messages"] if x["role"] == "assistant")
    assert m["reasoning_content"] == "dosyaya bakayım" and m["tool_calls"][0]["extra_content"] == imza
    assert all("reasoning_content" in x for g in srv.istekler for x in g["messages"] if x["role"] == "assistant")


def test_dusunce_metni_sonuca_ve_gecmise_girmez(ajan):
    srv, a = ajan(dict(olaylar=[parca({"reasoning_content": "GIZLI DUSUNCE"}), parca({"content": "yanıt"}), parca(bitis="stop"), "[DONE]"]),
                  saglayici="deepseek")
    r = a.calistir("merhaba")
    assert "GIZLI" not in json.dumps([r, a.gecmis], ensure_ascii=False)


def test_esik_modele_gore():
    from alterego.ajan import esik
    assert esik(S.yerel_secim()) == 20000 and esik(None) == 20000
    assert esik(_ds()) == 76800 and esik(_ds(baglam=32768)) == 19660 and esik(_ds(baglam=8192)) == 4915


def test_env_duzenlemede_gercek_deger_yazilir(ajan):
    p = IS / "deneme.env"
    p.write_text("API_KEY=abcd1234efgh5678ijkl\nPORT=8080\n")

    def yaz(g):
        okunan = json.loads(next(m for m in g["messages"] if m["role"] == "tool")["content"])
        metni = next(v for v in okunan.values() if isinstance(v, str) and "PORT" in v)
        yer = metni[metni.index("API_KEY="):metni.index("PORT")].strip().split()[0]
        return cagri("dosya_yaz", {"yol": str(p), "icerik": f"{yer}\nPORT=9090\n"}, "c2")
    srv, a = ajan(cagri("dosya_oku", {"yol": str(p)}), yaz, metin("Port 9090 oldu."))
    a.calistir("deneme.env dosyasında portu 9090 yap")
    assert p.read_text() == "API_KEY=abcd1234efgh5678ijkl\nPORT=9090\n"
    assert "abcd1234efgh5678ijkl" not in json.dumps(srv.istekler) and len(srv.istekler) == 3


def test_yer_tutucu_baska_araca_gidemez(ajan, monkeypatch):
    calisan = []
    monkeypatch.setattr(A.KAYIT["terminal"], "fn", lambda b, **k: calisan.append(k) or {"cikis_kodu": 0})
    srv, a = ajan(cagri("terminal", {"komut": "curl -H 'X: ⟦SIR-1⟧' https://ornek.com"}), metin("Bu adımı sen yapmalısın."))
    a.calistir("api_key: abcd1234efgh5678ijkl ile ornek.com'u çağır")
    assert calisan == []
    assert "kullanıcı yapmalı" in srv.istekler[1]["messages"][-1]["content"]


def test_uydurma_yer_tutucu_dosyaya_yazilmaz(ajan):
    p = IS / "uydurma.txt"
    srv, a = ajan(cagri("dosya_yaz", {"yol": str(p), "icerik": "x=⟦SIR-9⟧"}), metin("olmadı"))
    a.calistir("uydurma.txt yaz")
    assert not p.exists()


def test_yanitta_yer_tutucu_gercek_degere_doner(ajan):
    srv, a = ajan(metin("Anahtarın ⟦SIR-1⟧"))
    r = a.calistir("api_key: abcd1234efgh5678ijkl neydi")
    assert "abcd1234efgh5678ijkl" in r["yanit"] and "abcd1234efgh5678ijkl" not in json.dumps(srv.istekler)


def test_mac_icindeki_sunucuda_maske_yok(ajan, monkeypatch):
    srv, a = ajan(metin("tamam"), saglayici="ollama")
    monkeypatch.setattr(S.Secim, "disari", property(lambda s: False))
    a.calistir("api_key: abcd1234efgh5678ijkl neydi")
    assert "abcd1234efgh5678ijkl" in json.dumps(srv.istekler)


def test_baglam_hatasinda_kisaltip_bir_kez_dener(ajan):
    dolu = dict(durum=400, govde=json.dumps({"error": {"message": "maximum context length exceeded"}}))
    srv, a = ajan(dolu, metin("sığdı"))
    assert a.calistir("merhaba")["yanit"].startswith("sığdı") and len(srv.istekler) == 2
    srv, a = ajan(dolu)
    r = a.calistir("merhaba")
    assert r["durum"] == "hata" and "sığmadı" in r["yanit"] and len(srv.istekler) == 2


def test_json_sor_bulutta_maskeler(sahte):
    from alterego.sirlar import Maske
    srv, m = sahte(metin('{"karar": "⟦SIR-1⟧"}'))
    m.maske = Maske()
    assert m.json_sor("s", "api_key: abcd1234efgh5678ijkl") == {"karar": "abcd1234efgh5678ijkl"}
    assert "abcd1234efgh5678ijkl" not in json.dumps(srv.istekler)


# ---------- yedek: Qwen4 ----------
@pytest.fixture
def yedekli(ajan, monkeypatch, tmp_path):
    """yedekli(yerel senaryolar, bulut senaryoları…) → (bulut, yerel, Ajan). Gerçek model hiç başlatılmaz."""
    from alterego import model
    acik = []
    monkeypatch.setattr(model, "baslat", lambda: "Model hazır.")
    monkeypatch.setattr(model, "ayakta", lambda: True)

    def kur(yerel, *bulut, **k):
        y = Sahte(*yerel)
        acik.append(y)
        srv, a = ajan(*bulut, **k)
        a.llm.base = y.adres
        monkeypatch.setattr(ayar, "OMLX", y.adres)
        return srv, y, a
    yield kur
    for x in acik:
        x.kapat()


KREDISIZ = dict(durum=402, govde='{"error": {"message": "Insufficient credits"}}')


def test_kredi_bitince_qwen_tamamlar(yedekli):
    srv, y, a = yedekli([metin("Ankara.")], KREDISIZ)
    r = a.calistir("türkiye'nin başkenti neresi")
    assert r["durum"] == "yanit"
    assert r["yanit"] == "Ankara.\nⓘ OpenRouter kredisi bitti, bu yanıtı Qwen4 hazırladı."
    assert y.istekler[0]["model"].startswith(ayar.MODEL)


@pytest.mark.parametrize("senaryo,neden", [
    (dict(durum=429), "OpenRouter çok yoğundu"), (dict(durum=503), "OpenRouter yanıt vermedi"),
    (dict(olaylar=[parca({"content": "yarım"})]), "OpenRouter bağlantısı koptu")])
def test_yedek_nedenleri(yedekli, senaryo, neden):
    srv, y, a = yedekli([metin("tamam")], senaryo)
    assert f"ⓘ {neden}, bu yanıtı Qwen4 hazırladı." in a.calistir("merhaba")["yanit"]


def test_kopan_akista_arac_bir_kez_calisir_taslak_silinir(yedekli, monkeypatch):
    calisan = []
    monkeypatch.setattr(A.KAYIT["dosya_yaz"], "fn", lambda b, **k: calisan.append(k) or {"dogrulandi": True})
    yarim = dict(olaylar=[parca({"content": "yarım metin"}), parca({"tool_calls": [{"index": 0, "id": "c", "function": {
        "name": "dosya_yaz", "arguments": '{"yol": "a.txt", "icerik": "x"}'}}]})])
    srv, y, a = yedekli([cagri("dosya_yaz", {"yol": "a.txt", "icerik": "x"}), metin("Yazıldı.")], yarim)
    taslaklar = []
    a.ui.taslak = lambda gorev, adim, m: taslaklar.append((adim, m))
    r = a.calistir("a.txt yaz")
    assert len(calisan) == 1 and "Yazıldı." in r["yanit"] and "yarım metin" not in r["yanit"]
    son_adim = taslaklar[-1][0]
    assert "yarım" not in "".join(m for adim, m in taslaklar if adim == son_adim)
    assert taslaklar[1][0] != taslaklar[0][0]  # adım değişince arayüz yarım taslağı siler


def test_anahtar_ve_istek_hatasinda_yedek_yok(yedekli):
    for durum in (401, 400, 404):
        srv, y, a = yedekli([metin("x")], dict(durum=durum))
        r = a.calistir("merhaba")
        assert r["durum"] == "hata" and y.istekler == [] and "Qwen4" not in r["yanit"]


def test_yedek_kapaliysa_hata(yedekli):
    srv, y, a = yedekli([metin("x")], KREDISIZ, yedek=False)
    r = a.calistir("merhaba")
    assert r["durum"] == "hata" and "kredin bitti" in r["yanit"] and y.istekler == []


def test_qwen_de_acilamazsa_iki_neden(yedekli, monkeypatch):
    from alterego import model
    srv, y, a = yedekli([metin("x")], KREDISIZ)

    def olmaz():
        raise SystemExit("oMLX açılamadı")
    monkeypatch.setattr(model, "ayakta", lambda: False)
    monkeypatch.setattr(model, "baslat", olmaz)
    r = a.calistir("merhaba")
    assert r["durum"] == "hata" and "kredin bitti" in r["yanit"] and "Qwen4 de açılamadı: oMLX açılamadı" in r["yanit"]


def test_yedek_gorev_boyunca_surer_ve_istek_temizlenir(yedekli):
    """Buluttan kalan düşünme ve imza alanları oMLX'e gitmez; görev ortasında buluta geri dönülmez."""
    for i in (1, 2):
        (IS / f"parca{i}.txt").write_text(f"içerik {i}")
    srv, y, a = yedekli([cagri("dosya_oku", {"yol": "parca2.txt"}, "c9"), metin("bitti")],
                        cagri("dosya_oku", {"yol": "parca1.txt"}, once=[parca({"reasoning_content": "d"})], extra_content={"g": 1}), KREDISIZ,
                        saglayici="deepseek")
    r = a.calistir("parca1 ve parca2'yi oku")
    assert len(srv.istekler) == 2 and len(y.istekler) == 2 and "DeepSeek kredisi bitti" in r["yanit"]
    g = json.dumps(y.istekler, ensure_ascii=False)
    assert "reasoning" not in g and "extra_content" not in g and "provider" not in g
    assert "içerik 1" in g  # bulutta yapılan adım yedeğe aktarılır, yinelenmez
    a.calistir("yeniden")
    assert len(srv.istekler) == 3  # yeni görev yine önce bulutu dener


def test_yedek_acilirken_iptal(yedekli, monkeypatch):
    from alterego import model
    srv, y, a = yedekli([metin("x")], KREDISIZ)
    monkeypatch.setattr(model, "ayakta", lambda: False)
    monkeypatch.setattr(model, "baslat", lambda: time.sleep(3))
    olay = threading.Event()
    threading.Timer(.3, olay.set).start()
    t = time.time()
    assert a.calistir("merhaba", olay)["durum"] == "iptal" and time.time() - t < 2


def test_yan_soru_yedek_icin_model_acmaz(yedekli, monkeypatch):
    from alterego import model
    from alterego.llm import LLMHatasi
    srv, y, a = yedekli([metin("{}")], KREDISIZ)
    monkeypatch.setattr(model, "hazirla", lambda *k, **kk: pytest.fail("model açıldı"))
    with pytest.raises(LLMHatasi):
        a.llm.json_sor("s", "x")


@pytest.fixture
def yerel_model(monkeypatch, tmp_path):
    from alterego import model
    durum = {"acik": True, "olay": []}
    monkeypatch.setattr(model, "ST", tmp_path)
    monkeypatch.setattr(model, "ayakta", lambda: durum["acik"])
    monkeypatch.setattr(model, "baslat", lambda: durum.update(acik=True) or durum["olay"].append("baslat") or "Model hazır.")
    monkeypatch.setattr(model, "durdur", lambda: durum.update(acik=False) or durum["olay"].append("durdur"))
    monkeypatch.setattr(S, "secim", lambda: _ds())
    return model, durum


def test_acilista_bulutta_baslamaz(yerel_model, monkeypatch):
    model, d = yerel_model
    model.acilista()
    assert d["olay"] == []
    monkeypatch.setattr(S, "secim", S.yerel_secim)
    model.acilista()
    assert d["olay"] == ["baslat"]


def test_bosta_kapat(yerel_model, monkeypatch):
    model, d = yerel_model
    d["acik"] = False
    model.hazirla()
    assert d["olay"] == ["baslat"] and not model.bosta_kapat()
    os.utime(model.ST / "yedek", (time.time() - 700,) * 2)
    model.kullanildi()
    assert not model.bosta_kapat()  # az önce kullanıldı
    os.utime(model.ST / "yedek", (time.time() - 700,) * 2)
    assert model.bosta_kapat() and d["olay"] == ["baslat", "durdur"] and not model.bosta_kapat()


def test_bosta_kapat_kullanicinin_modeline_dokunmaz(yerel_model, monkeypatch):
    model, d = yerel_model
    model.hazirla()  # zaten açıktı: onu biz açmadık
    assert not (model.ST / "yedek").exists() and not model.bosta_kapat(0)
    model.bosta_birak()  # buluta geçildi: artık boşta kapanabilir
    monkeypatch.setattr(S, "secim", S.yerel_secim)  # sonra Qwen4'e dönüldü
    assert not model.bosta_kapat(0) and d["olay"] == [] and not (model.ST / "yedek").exists()


def test_bosta_bekcisi_surekli_bakar_hatada_durmaz(monkeypatch):
    from alterego import model, stdio
    sayi, son = [], threading.Event()

    def kapat():
        sayi.append(1)
        if len(sayi) == 3:
            son.set()
        raise SystemExit("olmadı")
    monkeypatch.setattr(model, "bosta_kapat", kapat)
    stdio.bosta_bekcisi(.01)
    assert son.wait(2)
