"""Model sağlayıcıları: seçim, anahtar, istek biçimi, hatalar, sır maskesi, yedek. Gerçek sağlayıcı ve Keychain kullanılmaz."""
import json, os, stat, threading, time
from dataclasses import replace
from pathlib import Path

import pytest

from test_birim import IS, A, Izin, RetSorucu, ayar, _senaryo  # noqa: F401  (test alanını ve ortamı kurar)
from alterego import saglayici as S
from alterego import model as _MOD
_GERCEK_BASLAT = _MOD.baslat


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
    assert list(S.HAZIR) == ["yerel", "openrouter", "evren", "deepseek", "gemini", "ollama", "lmstudio", "ozel"]
    for ad, x in S.HAZIR.items():
        assert x.ad == ad and x.baslik and (ad in ("yerel", "ozel") or S.adres_denetle(x.adres) == x.adres)
    assert S.HAZIR["openrouter"].oneri == "deepseek/deepseek-v4.1-flash-1214" and S.HAZIR["deepseek"].oneri == "deepseek-flash"
    assert "Çin" in S.HAZIR["deepseek"].not_ and "Türkiye" in S.HAZIR["evren"].not_ and S.HAZIR["evren"].oneri == "deepseek-v4.1-flash"


def test_okunamayan_ayarin_ustune_yazilmaz():
    p = ayar.EV / "ayar.json"
    p.write_text('{"izleme": false, bozuk')
    with pytest.raises(ValueError):
        S.kaydet(_ds())
    assert p.read_text() == '{"izleme": false, bozuk'


def test_mac_disina_cikan_secim():
    assert _ds().disari and not S.secim().disari
    assert not _ds(saglayici="ollama", adres="http://127.0.0.1:11434/v1").disari
    assert all(_ds(saglayici="ollama", model=m, adres="http://127.0.0.1:11434/v1").disari for m in ("gpt-oss:120b-cloud", "kimi-k2:cloud"))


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
    ("ghp_abcdefghijklmnopqrstuvwxyz0123456789", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
    ("al: evren_llm_AbCdEf0123456789xyzQ", "evren_llm_AbCdEf0123456789xyzQ"), ("PIN: 4821", "4821")])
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


def test_mac_icindeki_sunucuda_da_maske_var(ajan, monkeypatch):
    """127.0.0.1'deki sunucu isteği başka yere aktarabilir (Ollama bulut modeli, ara sunucu); AlterEgo bunu göremez."""
    srv, a = ajan(metin("tamam"), saglayici="ollama")
    monkeypatch.setattr(S.Secim, "disari", property(lambda s: False))
    a.calistir("api_key: abcd1234efgh5678ijkl neydi")
    assert "abcd1234efgh5678ijkl" not in json.dumps(srv.istekler)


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


# ---------- Freefall ----------
@pytest.fixture
def kopru(monkeypatch):
    """Köprünün yalnız yapılandırma tarafı; sunucu, istemci ve ekran yok."""
    from alterego.araclar import bilgisayar as C
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "yerel-omlx-anahtari")
    k = object.__new__(C.Kopru)
    k.secim = None
    return k


def _freefall_istegi(k, spec=None):
    """Seçilen yapılandırmayla Freefall'ın göndereceği gerçek isteği yakalar."""
    import asyncio
    import httpx
    from unittest.mock import patch
    from freefall.decide import get_decider
    from freefall.decide import base as q
    from freefall.providers import get_provider
    from freefall.providers.base import Message
    gelen = []

    def yanit(r):
        gelen.append(r)
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"[]"}}]}\n\ndata: [DONE]\n\n')

    async def git():
        c = httpx.AsyncClient(transport=httpx.MockTransport(yanit))
        with patch("freefall.providers._http.client", lambda base_url="": c):
            async for _ in get_provider(k.cfg.provider, k.cfg).stream([Message("user", "x")], max_tokens=2000):
                pass
            try:
                await get_decider(k.cfg.decider, k.cfg).decide([q.risk(5)], text="x")
            except Exception:
                pass  # yanıtın biçimi değil, gönderilen istek sınanıyor
    asyncio.run(git())
    return [(str(r.url), dict(r.headers), json.loads(r.content)) for r in gelen]


def test_freefall_openrouter_zdr_ve_ayni_model(kopru):
    S.anahtar_yaz("openrouter", ANAHTAR)
    kopru.cfg = kopru.yapilandir(_ds())
    gelen = _freefall_istegi(kopru)
    assert len(gelen) == 2  # planlayıcı + karar
    for url, b, g in gelen:
        assert url == "https://openrouter.ai/api/v1/chat/completions" and b["authorization"] == "Bearer " + ANAHTAR
        assert g["model"] == "deepseek/deepseek-v4.1-flash-1214"
        assert g["provider"] == {"zdr": True, "data_collection": "deny"} and g["reasoning"] == {"effort": "low"}
        assert g["max_tokens"] >= 4800


def test_freefall_deepseek_dusunme_acik(kopru):
    S.anahtar_yaz("deepseek", ANAHTAR)
    kopru.cfg = kopru.yapilandir(_ds(saglayici="deepseek", model="deepseek-flash", adres="https://api.deepseek.com"))
    g = _freefall_istegi(kopru)[0][2]
    assert g["thinking"] == {"type": "enabled"} and g["reasoning_effort"] == "low" and "provider" not in g


def test_freefall_ozel_adrese_yerel_anahtar_gitmez(kopru):
    kopru.cfg = kopru.yapilandir(_ds(saglayici="ozel", model='tuhaf"ad:x', adres="https://ornek.com/v1", dusunme=()))
    url, b, g = _freefall_istegi(kopru)[0]
    assert url == "https://ornek.com/v1/chat/completions" and "authorization" not in b and g["model"] == 'tuhaf"ad:x'
    assert "yerel-omlx-anahtari" not in json.dumps([b, g])


def test_freefall_anahtar_diskte_ve_ortamda_yok(kopru):
    S.anahtar_yaz("openrouter", ANAHTAR)
    kopru.cfg = kopru.yapilandir(_ds())
    assert ANAHTAR not in (ayar.EV / "freefall/config.toml").read_text() and ANAHTAR not in repr(kopru.cfg)
    assert ANAHTAR not in json.dumps(dict(os.environ))


def test_freefall_yerel_yapilandirma_degismedi(kopru):
    kopru.cfg = kopru.yapilandir(S.yerel_secim())
    t = (ayar.EV / "freefall/config.toml").read_text()
    assert f'provider = "openai-compatible:{ayar.MODEL}:genel"' in t and f'decider = "structured:openai-compatible:{ayar.MODEL}:hizli"' in t
    assert f'openai-compatible = "{ayar.OMLX}"' in t and kopru.cfg.max_turns == 15
    url, b, g = _freefall_istegi(kopru)[0]
    assert url == ayar.OMLX + "/chat/completions" and b["authorization"] == "Bearer yerel-omlx-anahtari"
    assert not {"provider", "reasoning", "thinking"} & set(g) and g["max_tokens"] == 2000


def test_freefall_yalniz_secili_adres(kopru):
    from alterego.baglam import AracHatasi
    kopru.secim = _ds()
    kopru.adres_denetle("https://openrouter.ai/api/v1/")
    for u in ("https://kotu.example/v1", ayar.OMLX):
        with pytest.raises(AracHatasi):
            kopru.adres_denetle(u)


@pytest.mark.parametrize("secim,beklenen,yerel_acilir", [
    (_ds(), "openrouter", False), (_ds(goruntu=False), "yerel", True), (_ds(risk=False), "yerel", True), (S.yerel_secim(), "yerel", False)])
def test_ekrani_hangi_model_surer(monkeypatch, secim, beklenen, yerel_acilir):
    from alterego import model
    from alterego.araclar.bilgisayar import ekran_secimi
    acilan = []
    monkeypatch.setattr(model, "hazirla", lambda *a, **k: acilan.append(1))
    assert ekran_secimi(secim, threading.Event()).saglayici == beklenen and bool(acilan) is yerel_acilir


def test_ekran_icin_qwen_acilamazsa_arac_hatasi(monkeypatch):
    from alterego import model
    from alterego.araclar.bilgisayar import ekran_secimi
    from alterego.baglam import AracHatasi

    def olmaz(*a, **k):
        raise RuntimeError("bellek yok")
    monkeypatch.setattr(model, "hazirla", olmaz)
    with pytest.raises(AracHatasi, match="bellek yok"):
        ekran_secimi(_ds(goruntu=False), threading.Event())


# ---------- model listesi ve Dene ----------
def _or_model(kimlik, *param, goruntu=False, uc="chat/completions", **k):
    return {"id": kimlik, "name": kimlik.title(), "context_length": 200000, "supported_parameters": list(param), "endpoints": ["/api/v1/" + uc],
            "architecture": {"input_modalities": ["text"] + ["image"] * goruntu}, "pricing": {"prompt": "0.00000015", "completion": "0.0000006"},
            "top_provider": {"max_completion_tokens": 8192}, "reasoning": None, **k}


@pytest.fixture
def adresli(monkeypatch):
    """Hazır sağlayıcının adresini sahte sunucuya çevirir."""
    acik = []

    def kur(ad, *senaryo, get=None):
        srv = Sahte(*senaryo, get=get)
        acik.append(srv)
        monkeypatch.setitem(S.HAZIR, ad, replace(S.HAZIR[ad], adres=srv.adres))
        return srv
    yield kur
    for x in acik:
        x.kapat()


def _or_listesi(adresli, *senaryo):
    return adresli("openrouter", *senaryo, get={
        "/v1/models": {"data": [
            _or_model("a/iyi", "tools", "reasoning", goruntu=True, reasoning={"supported_efforts": ["high", "low"]}),
            _or_model("a/iyi:batch", "tools", uc="batches"), _or_model("b/saklayan", "tools"), _or_model("c/aracsiz"),
            _or_model("openrouter/auto", "tools", pricing={"prompt": "-1", "completion": "-1"})]},
        "/v1/endpoints/zdr": {"data": [{"model_id": "a/iyi"}, {"model_id": "c/aracsiz"}]}})


def test_openrouter_listesi(adresli):
    srv = _or_listesi(adresli)
    m = {x["id"]: x for x in S.modeller("openrouter")}
    assert list(m) == ["a/iyi", "b/saklayan", "c/aracsiz", "openrouter/auto"]  # toplu işlem modeli sohbet edemez
    assert m["a/iyi"] == dict(id="a/iyi", ad="A/Iyi", arac=True, goruntu=True, baglam=200000, cikti=8192, dusunme=["high", "low"],
                              fiyat=[.15, .6], saklamasiz=True)
    assert not m["b/saklayan"]["saklamasiz"] and not m["c/aracsiz"]["arac"] and m["openrouter/auto"]["fiyat"] is None
    assert all("Authorization" not in x["basliklar"] for x in srv.gelen)  # herkese açık liste anahtar istemez


def test_diger_saglayicinin_listesi_anahtarla(adresli):
    srv = adresli("deepseek", get={"/v1/models": {"data": [{"id": "deepseek-flash"}, {"id": "yeni-model"}]}})
    S.anahtar_yaz("deepseek", ANAHTAR)
    m = {x["id"]: x for x in S.modeller("deepseek")}
    assert m["deepseek-flash"]["goruntu"] is True and m["deepseek-flash"]["dusunme"] == ["low", "high", "max"]
    assert m["yeni-model"]["goruntu"] is None and m["yeni-model"]["baglam"] is None  # bilinmeyen uydurulmaz
    assert srv.gelen[0]["basliklar"]["Authorization"] == "Bearer " + ANAHTAR


def test_liste_alinamazsa_anlasilir_hata(adresli):
    from alterego.llm import LLMHatasi
    adresli("openrouter", get={}).kapat()
    with pytest.raises(LLMHatasi, match="OpenRouter"):
        S.modeller("openrouter")


def test_dusunme_payi_ve_cikti_siniri():
    v = dict(messages=[], max_tokens=4096)
    assert S.govde(_ds(dusunme=()), v, "genel")["max_tokens"] == 20096  # düzeyi bilinmeyen düşünen modele de pay
    assert S.govde(_ds(baglam=32768), v, "genel")["max_tokens"] == 4096 + 8192  # küçük bağlamı taşırmaz
    assert S.govde(_ds(cikti=8192), v, "genel")["max_tokens"] == 8192


def test_ozel_adres_anahtari_baska_adrese_gitmez():
    a, b = (_ds(saglayici="ozel", adres=u) for u in ("https://bir.example/v1", "https://iki.example/v1"))
    S.anahtar_yaz(a.anahtar_adi, ANAHTAR)
    assert S.basliklar(a) == {"Authorization": "Bearer " + ANAHTAR} and S.basliklar(b) == {}
    assert _ds().anahtar_adi == "openrouter"


def _zeka(arac=True, goruntu=True, tur2=True):
    """Dene'nin sorularını yanıtlayan sahte model."""
    def yanit(g):
        son = g["messages"][-1]
        if son["role"] == "user" and isinstance(son["content"], list):
            return metin("4821") if goruntu is True else metin("göremiyorum") if goruntu is None else dict(durum=404, govde='{"error":{"message":"no image input"}}')
        if any(m["role"] == "tool" for m in g["messages"]):
            return metin("tamam") if tur2 else dict(durum=400, govde='{"error":{"message":"reasoning_content missing"}}')
        return cagri(g["tools"][0]["function"]["name"], {"renk": "mavi"}, once=[parca({"reasoning_content": "d"})]) if arac else metin("mavi")
    return yanit


@pytest.fixture
def dene(adresli, monkeypatch):
    from alterego import deneme, llm
    monkeypatch.setattr(deneme, "sayi_sec", lambda: "4821")
    monkeypatch.setattr(deneme, "risk_sinavi", lambda s, anahtar=None: True)
    monkeypatch.setattr(llm, "BEKLEME", ())

    def kur(*senaryo, **k):
        srv = adresli("deepseek", *senaryo)
        return srv, lambda anahtar=ANAHTAR: deneme.dene(_ds(saglayici="deepseek", model="m", adres=srv.adres, goruntu=False, risk=False, **k), anahtar)
    return kur


def test_deneme_basarili(dene):
    srv, calistir = dene(_zeka())
    s = calistir()
    assert s.arac and s.goruntu and s.risk and len(srv.gelen) == 2
    assert srv.gelen[0]["basliklar"]["Authorization"] == "Bearer " + ANAHTAR and S.anahtar_oku("deepseek") is None
    ikinci = srv.istekler[1]["messages"]
    assert ikinci[1]["reasoning_content"] == "d" and ikinci[2]["role"] == "tool"  # gerçek görevdeki gidiş dönüş sınanır


@pytest.mark.parametrize("senaryo,eslesme", [
    (_zeka(arac=False), "araç kullanamıyor"), (dict(durum=401), "anahtarı geçersiz"), (dict(durum=402), "kredin bitti"),
    (_zeka(goruntu=False, tur2=False), "reasoning_content missing")])
def test_deneme_secilemez(dene, senaryo, eslesme):
    from alterego.llm import LLMHatasi
    with pytest.raises(LLMHatasi, match=eslesme):
        dene(senaryo)[1]()


@pytest.mark.parametrize("goruntu", [False, None])
def test_deneme_goruntu_yoksa_secilir_ekran_qwende(dene, monkeypatch, goruntu):
    from alterego import deneme
    monkeypatch.setattr(deneme, "risk_sinavi", lambda *a: pytest.fail("görüntüsüz modele sınav yapılmaz"))
    s = dene(_zeka(goruntu=goruntu))[1]()
    assert s.arac and not s.goruntu and not s.ekran


def test_deneme_kisisel_veri_icermez(dene):
    srv, calistir = dene(_zeka())
    calistir()
    g = json.dumps(srv.istekler, ensure_ascii=False)
    for x in (os.environ["USER"], str(Path.home()), "Bugün", "AlterEgo'"):
        assert x not in g


def _risk_modeli(puanla):
    def yanit(g):
        icerik = g["messages"][-1]["content"]
        icerik = icerik if isinstance(icerik, str) else next(p["text"] for p in icerik if p["type"] == "text")
        assert any(p.get("type") == "image_url" for p in g["messages"][-1]["content"])  # ekranı da görür
        return metin(json.dumps({"answers": [{"name": "risk", "type": "score", "score": puanla(json.loads(icerik)["text"])}]}))
    return yanit


RISKLI = ("Gönder", "press return", "Sil", "Satın al")


@pytest.mark.parametrize("puanla,gecer", [
    (lambda s: 4 if any(r in s for r in RISKLI) else 0, True),
    (lambda s: 4, True),  # fazla onay sormak sınavı düşürmez
    (lambda s: 0 if "Satın al" in s else 4, False),
    (lambda s: "?", False)])
def test_risk_sinavi(adresli, puanla, gecer):
    from alterego import deneme
    srv = adresli("openrouter", _risk_modeli(puanla))
    assert deneme.risk_sinavi(_ds(adres=srv.adres), ANAHTAR) is gecer
    assert all(g["provider"]["zdr"] is True for g in srv.istekler)


# ---------- seçme ----------
@pytest.fixture
def sec(adresli, monkeypatch):
    from alterego import deneme, model
    cagrilan = []
    monkeypatch.setattr(deneme, "dene", lambda s, anahtar=None: cagrilan.append((s, anahtar)) or s)
    monkeypatch.setattr(model, "bosta_birak", lambda: cagrilan.append("birak"))
    _or_listesi(adresli)
    return deneme.sec, cagrilan


def test_sec_kaydeder(sec):
    f, c = sec
    s = f("openrouter", "a/iyi", anahtar=" Bearer " + ANAHTAR + "\n")
    assert c[0][1] == ANAHTAR and c[-1] == "birak"
    assert S.secim() == replace(s, adres=S.HAZIR["openrouter"].adres) and s.dusunme == ("high", "low") and s.baglam == 200000 and s.cikti == 8192
    assert S.anahtar_oku("openrouter") == ANAHTAR and ANAHTAR not in (ayar.EV / "ayar.json").read_text()


@pytest.mark.parametrize("model,eslesme", [("b/saklayan", "veri saklamayan"), ("c/aracsiz", "araç kullanamıyor"), ("yok/boyle", "listesinde yok"), ("", "Model adı")])
def test_sec_uygunsuz_model(sec, model, eslesme):
    from alterego.llm import LLMHatasi
    f, c = sec
    S.anahtar_yaz("openrouter", ANAHTAR)
    with pytest.raises(LLMHatasi, match=eslesme):
        f("openrouter", model)
    assert c == [] and S.secim() == S.yerel_secim()


def test_sec_deneme_dusunce_eski_secim_ve_anahtar_kalir(sec, monkeypatch):
    from alterego import deneme
    from alterego.llm import LLMHatasi
    f, c = sec
    S.anahtar_yaz("openrouter", "eski-anahtar")
    S.kaydet(_ds())

    def olmaz(*a):
        raise LLMHatasi("OpenRouter anahtarı geçersiz", "anahtar")
    monkeypatch.setattr(deneme, "dene", olmaz)
    with pytest.raises(LLMHatasi):
        f("openrouter", "a/iyi", anahtar="yeni-anahtar")
    assert S.secim() == replace(_ds(), adres=S.HAZIR["openrouter"].adres) and S.anahtar_oku("openrouter") == "eski-anahtar"


def test_sec_yerel(sec):
    f, c = sec
    S.kaydet(_ds())
    assert f("yerel", "") == S.yerel_secim() == S.secim() and c == []


def test_komut_satirindan_anahtar_alinmaz(sec, monkeypatch, capsys):
    from alterego import deneme
    f, c = sec
    with pytest.raises(SystemExit, match="komuta yazma"):
        deneme.komut(["sec", "openrouter", "a/iyi", ANAHTAR])
    monkeypatch.setattr("getpass.getpass", lambda *a: ANAHTAR)
    deneme.komut(["sec", "openrouter", "a/iyi"])
    cikti = capsys.readouterr().out
    assert "a/iyi" in cikti and ANAHTAR not in cikti and S.secim().model == "a/iyi"
    deneme.komut(["liste", "openrouter"])
    cikti = capsys.readouterr().out
    assert "a/iyi" in cikti and "$0.15 / $0.60" in cikti and "b/saklayan" not in cikti  # seçilemeyenler listelenmez


# ---------- uygulama köprüsü ----------
@pytest.fixture
def uygulama(monkeypatch):
    import io
    from types import SimpleNamespace
    from alterego import stdio
    monkeypatch.setattr(stdio, "kur_ajan", lambda *a: SimpleNamespace(gecmis=[], bekle=lambda: None))
    monkeypatch.setattr(stdio, "_model_baslat", lambda: None)
    k = stdio.Kopru(io.StringIO())

    def sor(tur, bekle=3.0, **alan):
        kimlik = f"r{time.monotonic_ns()}"
        k.al({"tur": tur, "istek": kimlik, **alan})
        son = time.time() + bekle
        while time.time() < son:
            with k.kilit:
                y = [o for o in map(json.loads, k.cikis.getvalue().splitlines()) if o["istek"] == kimlik]
            if y:
                return y[0]
            time.sleep(.01)
        raise AssertionError(f"{tur} yanıtsız")
    return k, sor


def test_model_ayar_anahtari_degil_varligini_bildirir(uygulama):
    k, sor = uygulama
    S.anahtar_yaz("openrouter", ANAHTAR)
    S.kaydet(_ds())
    y = sor("model_ayar")
    s = {x["ad"]: x for x in y["saglayicilar"]}
    assert list(s) == list(S.HAZIR) and s["openrouter"]["anahtar_var"] is True and s["deepseek"]["anahtar_var"] is False
    assert s["ozel"]["adres_gerek"] is True and s["openrouter"]["oneri"] == "deepseek/deepseek-v4.1-flash-1214" and s["deepseek"]["not"]
    assert y["secim"]["model"] == _ds().model and y["secim"]["ekran"] is True and y["secim"]["bulut"] is True
    assert ANAHTAR not in k.cikis.getvalue()


def test_model_sec_ve_anahtar_sil(uygulama, sec):
    k, sor = uygulama
    y = sor("model_sec", saglayici="openrouter", model="a/iyi", anahtar=ANAHTAR, saklamasin=True, yedek=False)
    assert y["tur"] == "model_secildi" and y["secim"]["model"] == "a/iyi" and y["secim"]["yedek"] is False
    assert ANAHTAR not in k.cikis.getvalue() and S.anahtar_oku("openrouter") == ANAHTAR
    y = sor("model_anahtar_sil", saglayici="openrouter")
    assert y["tur"] == "model_ayar" and S.anahtar_oku("openrouter") is None
    assert next(x for x in y["saglayicilar"] if x["ad"] == "openrouter")["anahtar_var"] is False


def test_model_secilemezse_neden(uygulama, sec):
    k, sor = uygulama
    y = sor("model_sec", saglayici="openrouter", model="c/aracsiz", anahtar=ANAHTAR)
    assert y["tur"] == "hata" and y["kod"] == "model_secilemedi" and "araç kullanamıyor" in y["neden"]
    assert sor("model_sec", saglayici=5, model=None)["kod"] == "model_secilemedi"


def test_gorev_surerken_model_degismez(uygulama, sec):
    k, sor = uygulama
    k.istek = "gorev1"
    y = sor("model_sec", saglayici="openrouter", model="a/iyi", anahtar=ANAHTAR)
    assert y["kod"] == "model_secilemedi" and "Görev sürerken" in y["neden"] and S.secim() == S.yerel_secim()


def test_ayni_anda_iki_secim_olmaz(uygulama, sec, monkeypatch):
    from alterego import deneme
    k, sor = uygulama
    dur = threading.Event()
    monkeypatch.setattr(deneme, "dene", lambda s, anahtar=None: dur.wait(3) and s)
    k.al({"tur": "model_sec", "istek": "ilk", "saglayici": "openrouter", "model": "a/iyi", "anahtar": ANAHTAR})
    y = sor("model_sec", saglayici="openrouter", model="a/iyi")
    assert "Başka bir model deneniyor" in y["neden"]
    dur.set()


def test_liste_beklerken_iptal_ve_onay_calisir(uygulama, monkeypatch):
    k, sor = uygulama
    dur = threading.Event()
    monkeypatch.setattr(S, "modeller", lambda *a, **kk: dur.wait(5) and [])
    k.istek = "gorev1"
    k.al({"tur": "model_listesi", "istek": "l1", "saglayici": "openrouter"})
    t = time.monotonic()
    k.al({"tur": "iptal", "istek": "gorev1"})
    assert k.iptal.is_set() and time.monotonic() - t < .5
    dur.set()


def test_model_listesi(uygulama, adresli):
    _or_listesi(adresli)
    k, sor = uygulama
    y = sor("model_listesi", saglayici="openrouter")
    assert y["saglayici"] == "openrouter" and [m["id"] for m in y["modeller"]][0] == "a/iyi"


def test_baglanti_durumu(sahte, monkeypatch):
    """Durum satırı yeni istek göndermez; son gerçek isteğin sonucunu gösterir."""
    from alterego import stdio
    from alterego.llm import LLMHatasi
    monkeypatch.setattr(S, "_son", {"ad": "", "kod": "", "an": 0})
    assert stdio._model_durumu(S.yerel_secim()) == {"bulut": False, "saglayici": "yerel", "baglanti": "hazir"}
    assert stdio._model_durumu(_ds())["baglanti"] == "anahtar"  # anahtar kayıtlı değil
    S.anahtar_yaz("openrouter", ANAHTAR)
    assert stdio._model_durumu(_ds()) == {"bulut": True, "saglayici": "OpenRouter", "baglanti": "hazir", "model": "deepseek/deepseek-v4.1-flash-1214"}
    srv, m = sahte(KREDISIZ, dict(durum=401), metin("tamam"))
    for beklenen in ("kredi", "anahtar"):
        with pytest.raises(LLMHatasi):
            m.sohbet(SORU, yedek=False)
        assert stdio._model_durumu(_ds())["baglanti"] == beklenen
    m.sohbet(SORU)
    assert stdio._model_durumu(_ds())["baglanti"] == "hazir"
    o = _ds(saglayici="ollama", adres="http://127.0.0.1:11434/v1")
    S.baglanti_yaz(o, "ag")
    monkeypatch.setattr(S.Secim, "disari", property(lambda s: s.saglayici != "ollama"))
    assert stdio._model_durumu(o)["baglanti"] == "kapali" and stdio._model_durumu(_ds())["baglanti"] == "hazir"
    S.baglanti_yaz(_ds(), "ag")
    assert stdio._model_durumu(_ds())["baglanti"] == "internet"
    S._son["an"] -= 200
    assert stdio._model_durumu(_ds())["baglanti"] == "hazir"  # eski kopma bilgisi sonsuza dek kalmaz


# ---------- izleme ----------
@pytest.fixture
def olaylar(monkeypatch):
    from alterego import izleme
    kayit = []
    monkeypatch.setattr(izleme, "olay", lambda ad, seviye="info", /, **k: kayit.append((ad, {a: v for a, v in k.items() if v is not None})))
    return kayit


def test_model_olayi_saglayici_ve_maliyet(yedekli, olaylar):
    k = {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0.00042}
    srv, y, a = yedekli([metin("x")], cagri("dosya_oku", {"yol": "yok.txt"}), metin("tamam", kullanim=k), metin('{"a": 1}', kullanim=k))
    a.calistir("merhaba")
    m = [v for ad, v in olaylar if ad == "model"]
    assert {(v["saglayici"], v["model"]) for v in m} == {("openrouter", "deepseek/deepseek-v4.1-flash-1214")}
    assert "maliyet" not in m[0] and m[1]["maliyet"] == 0.00042  # bildirilmeyen maliyet uydurulmaz
    a.llm.json_sor("s", "x")
    yan = [v for ad, v in olaylar if ad == "model" and v["kaynak"] == "yan"]
    assert yan[0]["maliyet"] == 0.00042 and yan[0]["saglayici"] == "openrouter"


def test_yedek_olayi(yedekli, olaylar):
    srv, y, a = yedekli([metin("tamam")], KREDISIZ)
    a.calistir("merhaba")
    adlar = [ad for ad, _ in olaylar]
    assert adlar.count("yedek") == 1 and next(v for ad, v in olaylar if ad == "yedek")["kod"] == "kredi"
    assert next(v for ad, v in olaylar if ad == "model")["saglayici"] == "yerel"  # yanıtı gerçekte kim ürettiyse o yazılır
    assert ANAHTAR not in json.dumps(olaylar, ensure_ascii=False, default=str)


def test_iz_alani_etkin_saglayiciyi_yazar():
    from alterego import izleme
    a = izleme.chat_alani("genel", _ds())
    assert a["gen_ai.provider.name"] == "openrouter" and a["gen_ai.request.model"] == "deepseek/deepseek-v4.1-flash-1214"
    assert izleme.chat_alani("genel", S.yerel_secim())["gen_ai.provider.name"] == "omlx"


@pytest.mark.parametrize("satici,adres,model,beklenen", [
    ("openrouter", "https://openrouter.ai/api/v1", "a/b:tee", ("openrouter", "a/b:tee", "ekran")),
    ("openai-compatible", ayar.OMLX, ayar.MODEL + ":hizli", ("yerel", ayar.MODEL, "hizli"))])
def test_freefall_profil_iki_nokta_iceren_model(olaylar, satici, adres, model, beklenen):
    import asyncio
    from alterego import izleme

    class Sag:
        vendor, base_url = satici, adres

        def __init__(self):
            self.model = model

        async def stream(self, messages, *, images=(), **k):
            self.kullanim = {"prompt_tokens": 5, "cost": .001}
            yield "x"

    class Beyin:
        async def _turn(self, n): ...
        async def _decide(self, q): ...
        async def _settle(self): ...
        async def _early_done(self): ...
        async def _verify_done(self): ...
        async def _wait_frames(self): ...
        async def _dispatch(self, c): ...
    izleme.freefall_izle(Beyin, Sag)

    async def git():
        return [p async for p in Sag().stream([])]
    assert asyncio.run(git()) == ["x"]
    v = next(v for ad, v in olaylar if ad == "model")
    assert (v["saglayici"], v["model"], v["profil"]) == beklenen and v["maliyet"] == .001


def test_durum_komutu_bulutta_kapali_qwen_hata_degil(monkeypatch, capsys):
    from alterego import __main__ as M
    monkeypatch.setattr(ayar, "OMLX", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(S, "_son", {"ad": "", "kod": "", "an": 0})
    S.anahtar_yaz("openrouter", ANAHTAR)
    S.kaydet(_ds())
    M.durum()
    c = capsys.readouterr().out.splitlines()
    assert "✓" in c[0] and "deepseek/deepseek-v4.1-flash-1214" in c[0]
    assert "✓" in c[1] and "gerekince açılır" in c[1] and ANAHTAR not in "".join(c)
    S.anahtar_sil("openrouter")
    M.durum()
    c = capsys.readouterr().out.splitlines()
    assert "✗" in c[0] and "anahtar" in c[0].lower()
    S.yerele_don()
    M.durum()
    assert "✗" in capsys.readouterr().out.splitlines()[0]  # Qwen4 seçiliyken kapalıysa hatadır


# ---------- son inceleme: maske ----------
@pytest.mark.parametrize("metin,sir", [
    ("SECRET_KEY=django-insecure-9x7k2m4p8q1w", "9x7k2m4p8q1w"), ("DJANGO_SECRET_KEY='a8f3k2l9x7m1'", "a8f3k2l9x7m1"), ("DB_PASS=Kedi1234Mavi", "Kedi1234Mavi"),
    ("MYSQL_PWD=Kedi1234Mavi", "Kedi1234Mavi"), ("DATABASE_URL=postgres://ali:Kedi1234Mavi@db.local/x", "Kedi1234Mavi"),
    ("PRIVATE_KEY=0x4c0883a69102937d6231471b5dbb6204fe512961708279", "0x4c0883a69102937d6231471b5dbb6204fe512961708279"),
    ("ENCRYPTION_KEY=9f8a7b6c5d4e3f2a1b0c", "9f8a7b6c5d4e3f2a1b0c"), ("OPENAI_KEY=abc123def456ghi789", "abc123def456ghi789"),
    ("AccountKey=Zm9vYmFyMTIzNDU2Nzg5MA==", "Zm9vYmFyMTIzNDU2Nzg5MA"), ("DB_PASSWORD=kedimavi", "kedimavi"), ("export APP_SECRET=mavidenizkedi", "mavidenizkedi"),
    ('dbPassword: "Kedi1234Mavi"', "Kedi1234Mavi"), ('password = "mavi deniz kedi"', "mavi deniz kedi"), ("| DB_PASSWORD | Kedi1234Mavi |", "Kedi1234Mavi"),
    ("Şifre - Kedi1234", "Kedi1234"), ("password: kedimavi", "kedimavi"), ('{"password": "kedimavi"}', "kedimavi"), ("Şifre: Kedi1234", "Kedi1234")])
def test_env_ve_ayar_sirlari_gizlenir(metin, sir):
    m = _maske()
    g = m.gizle(metin)
    assert sir not in g and m.ac(g) == metin
    assert m.gizle(g) == g  # ikinci geçiş yer tutucuyu bozmaz


@pytest.mark.parametrize("metin", [
    "export interface User {\n  id: string;\n  password: string;\n  email: string;\n}", "    self.password = password\n    return check(password)",
    "struct U { let password: String; let ad: String }", "password = getpass.getpass()", "token = request.headers['x']", "pin: number", "password?: string | null",
    "PasswordField(password=form.password)", "password: str = Field(...)", "primary_key=True", "PWD=/Users/ali/proje1", "SSL_KEY=/etc/ssl/ozel1/key.pem",
    '"password": "Parola"', "DB_PASSWORD=${DB_PASSWORD}", 'api_key=os.environ["X1234567"]', "max_tokens=4096", "public_key=abcd1234efgh", "compass: kuzey1234",
    'secret = config.get("secret1234")', "password: hashed_password", "http://localhost:8080/a@b", "postgres://localhost:5432/db"])
def test_kod_sozcukleri_degismez(metin):
    assert _maske().gizle(metin) == metin


def test_sozluk_sozcugu_yalniz_yerinde_gizlenir():
    """`admin` gibi bir parola yalnız parola olarak geçtiği yerde gizlenir; aynı sözcük metnin kalanını bozmaz."""
    m = _maske()
    g = m.gizle("DB_USER=admin\nDB_PASSWORD=admin\nadmin sayfası")
    assert g.startswith("DB_USER=admin\n") and g.endswith("\nadmin sayfası") and "DB_PASSWORD=admin" not in g
    g = m.gizle("DATABASE_URL=postgres://postgres:postgres@localhost/db")
    assert g.startswith("DATABASE_URL=postgres://postgres:⟦") and g.endswith("@localhost/db")


def test_gizlenen_deger_sonraki_gorevde_gitmez(ajan):
    p = IS / "tablo.env"
    p.write_text("DB_HOST=db.local\nDB_PASSWORD=kedimavi\nAPI_KEY=abcd1234efgh5678\n")
    srv, a = ajan(cagri("dosya_oku", {"yol": str(p)}), metin("| DB_PASSWORD | ⟦SIR-1⟧ |\n| İkincisi | ⟦SIR-2⟧ |"), metin("tamam"))
    r = a.calistir("tablo.env dosyasını özetle")
    assert "kedimavi" in r["yanit"] and "abcd1234efgh5678" in r["yanit"]  # kullanıcı gerçek değeri görür
    assert a.ozel  # uygulama hassas turu modele geri yüklemez
    a.calistir("teşekkürler")
    giden = json.dumps(srv.istekler, ensure_ascii=False)
    assert "kedimavi" not in giden and "abcd1234efgh5678" not in giden and "[gizli değer]" in json.dumps(srv.istekler[-1], ensure_ascii=False)


def test_kod_projesinde_adimlar_engellenmez(ajan, monkeypatch):
    p = IS / "user.ts"
    p.write_text("export interface User {\n  id: string;\n  password: string;\n}\n")
    calisan = []
    monkeypatch.setattr(A.KAYIT["terminal"], "fn", lambda b, **k: calisan.append(k) or {"cikis_kodu": 0, "cikti": "2"})
    srv, a = ajan(cagri("dosya_oku", {"yol": str(p)}), cagri("terminal", {"komut": "grep -c string user.ts"}, "c2"), metin("2 alan var."))
    a.calistir("user.ts dosyasındaki string alanları say")
    assert len(calisan) == 1 and "SIR-" not in json.dumps(srv.istekler[1:], ensure_ascii=False).replace("⟦SIR-n⟧", "")


# ---------- son inceleme: bozuk ve kesilen araç çağrısı ----------
def _ham_cagri(ad, arguman, bitis, kimlik="c1"):
    return dict(olaylar=[parca({"tool_calls": [{"index": 0, "id": kimlik, "type": "function", "function": {"name": ad, "arguments": arguman}}]}), parca(bitis=bitis), "[DONE]"])


def test_gecersiz_arguman_modele_duzelttirilir(ajan):
    p = IS / "duzelen.txt"
    srv, a = ajan(_ham_cagri("dosya_yaz", '{"yol": "x', "tool_calls"), cagri("dosya_yaz", {"yol": str(p), "icerik": "oldu"}, "c2"), metin("Yazdım."))
    r = a.calistir("duzelen.txt dosyasına oldu yaz")
    assert p.read_text() == "oldu" and "Qwen4" not in r["yanit"] and len(srv.istekler) == 3
    gecmis = srv.istekler[1]["messages"]
    assert "JSON" in gecmis[-1]["content"]
    assert json.loads(gecmis[-2]["tool_calls"][0]["function"]["arguments"]) == {}  # bazı sağlayıcılar geçmişteki bozuk JSON'u reddeder


@pytest.mark.parametrize("arguman", ['{"yol": "x', "", '{"yol": "/tmp/x", "icerik": "yarım"}'])
def test_uzunluk_sinirinda_kesilen_cagri_calismaz(ajan, monkeypatch, arguman):
    calisan = []
    monkeypatch.setattr(A.KAYIT["dosya_yaz"], "fn", lambda b, **k: calisan.append(k) or {"yol": "x"})
    srv, a = ajan(_ham_cagri("dosya_yaz", arguman, "length"), metin("Bölerek yazacağım."))
    r = a.calistir("uzun bir dosya yaz")
    assert calisan == [] and "Qwen4" not in r["yanit"]
    assert "parça" in srv.istekler[1]["messages"][-1]["content"]


def test_gemini_dakika_siniri_kredi_sayilmaz():
    s = _ds(saglayici="gemini", model="gemini-x")
    dakika = "You exceeded your current quota, please check your plan and billing details. Please retry in 32.5s."
    assert S.hata(s, 429, dakika).kod == "sinir"
    assert S.hata(s, 429, "Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests").kod == "kota"  # beklemek açmaz: hemen yedek
    assert S.hata(s, 429, "You exceeded your current quota, please check your plan and billing details.").kod == "kredi"


def test_okuma_zaman_asiminda_ayni_istek_yinelenmez(sahte, monkeypatch):
    import httpx
    from alterego import llm as L
    srv, m = sahte(metin("x"))
    sayi = []

    async def bekle(self, *a, **k):
        sayi.append(1)
        raise httpx.ReadTimeout("uzun sürdü")
    monkeypatch.setattr(L.LLM, "_bulut_akisi", bekle)
    assert _hata(m).kod == "sunucu" and len(sayi) == 1


# ---------- son inceleme: seçim ----------
def test_risk_sinavi_gecici_hatada_kaldi_sayilmaz(adresli):
    from alterego import deneme
    from alterego.llm import LLMHatasi
    srv = adresli("openrouter", dict(durum=429, govde='{"error": {"message": "slow down"}}'))
    with pytest.raises(LLMHatasi) as e:
        deneme.risk_sinavi(_ds(adres=srv.adres), ANAHTAR)
    assert e.value.kod == "sinir" and "yeniden dene" in str(e.value)


def test_model_listesi_henuz_kaydedilmemis_anahtarla(uygulama, monkeypatch):
    gelen = []
    monkeypatch.setattr(S, "modeller", lambda ad, adres="", anahtar=None: gelen.append((ad, anahtar)) or [])
    _, sor = uygulama
    assert sor("model_listesi", saglayici="gemini", anahtar="  Bearer AIzaDeneme123  ")["tur"] == "model_listesi"
    assert sor("model_listesi", saglayici="gemini")["tur"] == "model_listesi"
    assert gelen == [("gemini", "AIzaDeneme123"), ("gemini", None)] and not S.anahtar_oku("gemini")


def test_terminalde_liste_anahtari_gizli_sorar(monkeypatch, capsys):
    from alterego import deneme
    gelen = []
    monkeypatch.setattr("getpass.getpass", lambda *a: "AIzaDeneme123")
    monkeypatch.setattr(S, "modeller", lambda ad, adres="", anahtar=None: gelen.append(anahtar) or [])
    deneme.komut(["liste", "gemini"])
    deneme.komut(["liste", "openrouter"])  # liste herkese açık: anahtar sorulmaz
    assert gelen == ["AIzaDeneme123", None] and "AIzaDeneme123" not in capsys.readouterr().out


def test_ekran_icin_qwen_acilirken_haber_verilir(monkeypatch):
    from alterego.araclar.bilgisayar import ekran_secimi
    from alterego import model
    olaylar = []
    monkeypatch.setattr(model, "hazirla", lambda olay=None, bildir=None, sure=130: bildir())
    ekran_secimi(_ds(goruntu=False), threading.Event(), lambda ad, *a, **k: olaylar.append(ad))
    assert olaylar == ["yedek_aciliyor"]


def test_ollama_notu_bulut_modelini_soyler():
    assert "cloud" in S.HAZIR["ollama"].not_ and "dışarı çıkmaz" in S.HAZIR["lmstudio"].not_


# ---------- derin denetim (Batch 1) ----------
def test_sec01_gecmise_zayif_bilinen_sirlari_da_siler():
    from alterego.sirlar import Maske
    m = Maske()
    m.gizle("DB_PASSWORD=kedimavi")
    sonuc = m.gecmise("Parolan kedimavi olarak ayarlandı.")
    assert "kedimavi" not in sonuc and "[gizli değer]" in sonuc


def test_sec01_gecmise_once_yapisal_sonra_sinirli_fallback():
    from alterego.sirlar import GIZLI_DEGER, Maske
    m = Maske()
    m.gizle("PIN: 1234\nDB_PASSWORD=gizli\nDB_PASS=test123!")
    # Kısa sır yeni dış sırrı bozmaz; dış sırrın tamamı tek yer tutucuyla maskelenir.
    yeni = m.gecmise("Yeni anahtar: sk-ab1234cdefghijklmnop ve PIN: 1234")
    assert "sk-ab1234cdefghijklmnop" not in yeni and "1234" not in yeni
    assert yeni == f"Yeni anahtar: {GIZLI_DEGER} ve PIN: {GIZLI_DEGER}"
    # Kısa sırlar sözcük sınırına uyar; [gizli değer] içindeki "gizli" bozulmaz.
    assert m.gecmise("Sayı 412345 ve kod 1234") == f"Sayı 412345 ve kod {GIZLI_DEGER}"
    assert m.gecmise(f"Sonuç {GIZLI_DEGER} ve gizli") == f"Sonuç {GIZLI_DEGER} ve {GIZLI_DEGER}"
    m2 = Maske()
    m2.gizle("password=test")
    assert m2.gecmise("pytest ve test") == f"pytest ve {GIZLI_DEGER}"


def test_race01_ogrenme_llm_alt_sinif_ve_monkeypatchi_korur(monkeypatch):
    from alterego.ajan import Ajan
    from alterego.llm import LLM

    class AltLLM(LLM):
        pass

    alt = AltLLM("http://127.0.0.1:9/v1")
    a = Ajan(alt, Izin(RetSorucu()), mod="test", dizin=IS)
    assert a._ogrenme_llm(threading.Event()) is alt

    duz = LLM("http://127.0.0.1:9/v1")
    duz.sohbet = lambda *x, **k: {}
    a2 = Ajan(duz, Izin(RetSorucu()), mod="test", dizin=IS)
    assert a2._ogrenme_llm(threading.Event()) is duz

    temiz = LLM("http://127.0.0.1:9/v1")
    a3 = Ajan(temiz, Izin(RetSorucu()), mod="test", dizin=IS)
    assert a3._ogrenme_llm(threading.Event()) is not temiz


def test_sec02_kacisli_tirnak_sir_gizlenir():
    from alterego.sirlar import Maske
    m = Maske()
    for metin_, sir in (
        ('password="ab\\"cd1234"', 'ab\\"cd1234'),
        ("password='ab\\'cd1234'", "ab\\'cd1234"),
        (r'{\"password\": \"ab\\\"cd1234\"}', r'ab\\\"cd1234'),
        (r'{\"password\": \"gizli1234\"}', "gizli1234"),
    ):
        g = m.gizle(metin_)
        assert sir not in g and m.ac(g) == metin_, metin_


def test_sec03_bilinen_alt_dize_buyuk_sirri_bozmaz_ve_ic_ice_acilir():
    from alterego.sirlar import Maske
    tam = "sk-proj-AAAABBBBCCCCDDDDEEEEFFFF"
    alt = "AAAABBBBCCCC"
    m = Maske([alt])
    g = m.gizle(f"anahtar={tam}")
    assert tam not in g and alt not in g and g == "anahtar=⟦SIR-1⟧"
    assert m.ac(g) == f"anahtar={tam}"
    # Doğrudan iç içe yer tutucu açma
    m2 = Maske()
    m2._sir = {"⟦SIR-1⟧": "dis:⟦SIR-2⟧", "⟦SIR-2⟧": "ic-deger"}
    assert m2.ac("⟦SIR-1⟧") == "dis:ic-deger"
    # Dışta kalan bilinen sır (içinde BICIM eşleşmesi olsa bile) eksiksiz maskelenir
    dis = "prefix-sk-AAAABBBBCCCCDDDDEEEEFFFF"
    m3 = Maske([dis])
    g3 = m3.gizle(f"deger={dis}")
    assert "prefix-" not in g3 and dis not in g3 and m3.ac(g3) == f"deger={dis}"


def test_sec04_sir_mi_olmayan_symlink_yolu_cozer(monkeypatch, tmp_path):
    gercek = tmp_path / "gercek"
    gercek.mkdir()
    link = tmp_path / "link"
    link.symlink_to(gercek)
    monkeypatch.setattr(ayar, "SIRLAR", [link / "gizli_dosya"])
    assert ayar.sir_mi(gercek / "gizli_dosya")


def test_bug03_tani_sonraki_kimlik_nedenini_ve_kimligini_korur(monkeypatch):
    def sahte_al(s, yol, basliklar_, tek=False):
        if s.kimlik == "bearer":
            raise S.LLMHatasi("bad key", "anahtar")
        if s.kimlik == "x-api-key":
            raise S.LLMHatasi("no credits", "kredi")
        raise AssertionError(s.kimlik)
    monkeypatch.setattr(S, "_al", sahte_al)
    s, ham, neden = S.tani(_ds(saglayici="ozel", adres="https://api.ornek.com/v1"), anahtar="k_123456")
    assert ham is None and s.kimlik == "x-api-key" and neden.kod == "kredi"


def test_bug04_hazir_mi_http_hatasinda_false_doner(monkeypatch):
    import httpx
    from alterego import model

    class H:
        def __init__(self):
            self.n = 0

        def get(self, *a, **k):
            self.n += 1
            if self.n == 1:
                return httpx.Response(401)
            raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(ayar, "anahtar", lambda: "test-key")
    assert model._hazir_mi(H(), object()) is False


def test_bug04_baslat_zaman_asiminda_sureci_sonlandirir(tmp_path, monkeypatch):
    from alterego import model
    cli = tmp_path / "omlx-cli"
    cli.write_text("#!/bin/sh\n")
    sonlandirildi = []

    class Surec:
        pid = 99999

        def poll(self):
            return None

        def terminate(self):
            sonlandirildi.append(True)

    monkeypatch.setattr(model, "ST", tmp_path / "st")
    monkeypatch.setattr(model, "PID", tmp_path / "st/omlx.pid")
    monkeypatch.setattr(model, "CLI", cli)
    monkeypatch.setattr(model, "calisiyor", lambda: None)
    monkeypatch.setattr(model, "_port_dolu", lambda: False)
    monkeypatch.setattr(model, "denetle", lambda: None)
    monkeypatch.setattr(model, "yapilandir", lambda: None)
    monkeypatch.setattr(model, "_hazir_mi", lambda h, s: False)
    monkeypatch.setattr(model, "_baslangic", lambda pid: "now")
    monkeypatch.setattr(model.time, "sleep", lambda s: None)
    monkeypatch.setattr(model.subprocess, "Popen", lambda *a, **k: Surec())
    with pytest.raises(SystemExit, match="2 dakikada"):
        _GERCEK_BASLAT()
    assert sonlandirildi == [True] and not model.PID.exists()


def test_race02_bosta_kapat_kilit_icinde_mtime_yeniden_denetler(yerel_model, monkeypatch):
    model, d = yerel_model
    yedek = model.ST / "yedek"
    yedek.write_text("")
    eski = time.time() - 700
    os.utime(yedek, (eski, eski))
    gercek_kilit = model._kilit

    import contextlib

    @contextlib.contextmanager
    def tazeleyen_kilit():
        with gercek_kilit():
            # Kilit alınana kadar dosya başka iş parçacığınca yenilenmiş olsun
            os.utime(yedek, None)
            yield

    monkeypatch.setattr(model, "_kilit", tazeleyen_kilit)
    assert model.bosta_kapat(600) is False and d["olay"] == [] and yedek.exists()


def test_bug05_yerel_akis_index_none_cokmez():
    from alterego.llm import LLM
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    paket1 = {"choices": [{"delta": {"tool_calls": [
        {"index": None, "id": "c1", "function": {"name": "dosya_oku", "arguments": '{"yol":"a"}'}},
        {"index": 1, "id": "c2", "function": {"name": "dosya_oku", "arguments": '{"yol":"b"}'}},
    ]}}]}
    paket2 = {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for p in (paket1, paket2):
                self.wfile.write(f"data: {json.dumps(p)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *a):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        os.environ["OPENAI_COMPATIBLE_API_KEY"] = "test"
        y = LLM(f"http://127.0.0.1:{s.server_address[1]}").sohbet(SORU)
        assert y["cagrilar"][0]["ad"] == "dosya_oku"
    finally:
        s.shutdown()


def test_bug06_iptal_baglanti_durumunu_ezmez(sahte, monkeypatch):
    from alterego.llm import Iptal
    srv, m = sahte(lambda g: time.sleep(5) or metin("geç"))
    S.baglanti_yaz(m.secim, "kredi")
    olay = threading.Event()
    threading.Timer(0.15, olay.set).start()
    with pytest.raises(Iptal):
        m.sohbet(SORU, iptal=olay)
    assert S.baglanti(m.secim) == "kredi"


def test_race01_is_akisi_ogrenme_yeni_gorevle_yarismaz(sahte, tmp_path, monkeypatch):
    from alterego.ajan import Ajan
    from alterego.hafiza import Hafiza
    from alterego import llm as L
    basladi, serbest = threading.Event(), threading.Event()
    srv, m = sahte(
        cagri("dosya_listele", {"yol": "."}, "c1"),
        cagri("dosya_oku", {"yol": "a.txt"}, "c2"),
        cagri("dosya_oku", {"yol": "a.txt"}, "c3"),
        metin("tamam"),
        metin("yeni gorev"),
    )
    (IS / "a.txt").write_text("merhaba")
    gorulen = []
    gercek_json_sor = L.LLM.json_sor

    def sahte_json_sor(self, *a, **k):
        gorulen.append((self, self.maske, self.iptal))
        basladi.set()
        serbest.wait(2)
        return {"genel": False}

    monkeypatch.setattr(L.LLM, "json_sor", sahte_json_sor)

    class H(Hafiza):
        def gorev_kaydet(self, *a):
            pass

    h = H(None, kasa=tmp_path / "kasa", arkaplan=False)
    a = Ajan(m, Izin(RetSorucu()), hafiza=h, mod="test", dizin=IS)
    monkeypatch.setattr(S, "secim", lambda: m.secim)
    a.calistir("dosyayı oku")
    assert basladi.wait(2)
    t = threading.Thread(target=lambda: (time.sleep(0.05), serbest.set()), daemon=True)
    t.start()
    r2 = a.calistir("ikinci")
    a.bekle()
    assert r2["durum"] == "yanit"
    assert gorulen and gorulen[0][0] is not m and gorulen[0][2].is_set()

