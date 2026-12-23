"""Tanınmayan OpenAI uyumlu sağlayıcılar: anahtar doğrulama, adres bulma, model bilgisi, istek farklarını hatadan öğrenme."""
import json
from dataclasses import replace

import pytest

from test_saglayici import (ANAHTAR, ARAC, SORU, _ds, _freefall_istegi, _hata, _risk_modeli, adresli, kopru, sahte, temiz_alan)  # noqa: F401
from sahte_saglayici import Sahte, cagri, metin
from alterego import deneme, saglayici as S, uyum as U
from alterego.llm import LLMHatasi


def _red(durum, ileti, kod=None):
    return dict(durum=durum, govde=json.dumps({"error": {"message": ileti, "code": kod}}))


# ---------- anahtar ----------
@pytest.mark.parametrize("ham", [
    "yeni_abc123XYZ", ' "yeni_abc123XYZ"\n', "Bearer yeni_abc123XYZ", "Authorization: Bearer yeni_abc123XYZ", "x-api-key: yeni_abc123XYZ",
    "export YENI_API_KEY='yeni_abc123XYZ'", "YENI_API_KEY=yeni_abc123XYZ", "api_key: yeni_abc123XYZ"])
def test_anahtar_kopyalandigi_satirdan_ayiklanir(ham):
    assert S.anahtar_temizle(ham) == "yeni_abc123XYZ"


def test_uzun_ve_esittirli_anahtar_bozulmaz():
    jwt = "eyJ" + "a1B2" * 400
    assert S.anahtar_temizle(jwt) == jwt and S.anahtar_temizle("QWxhZGRpbjpv==") == "QWxhZGRpbjpv=="


@pytest.mark.parametrize("ham", ["sk-...", "evren_llm_...", "sk-ab***yz", "<API_KEY>", "YOUR_API_KEY", "your-key-here", "xxxxxxxx", "$OPENAI_API_KEY", "iki kelime"])
def test_ornek_ya_da_eksik_anahtar_gonderilmeden_reddedilir(ham):
    with pytest.raises(ValueError):
        S.anahtar_temizle(ham)


def test_baska_sirketin_anahtari_gonderilmez(adresli):
    srv = adresli("deepseek", metin("x"), get={"/v1/models": {"data": []}})
    for f in (lambda k: deneme.sec("deepseek", "deepseek-flash", anahtar=k), lambda k: S.modeller("deepseek", anahtar=k)):
        with pytest.raises((LLMHatasi, ValueError), match="OpenRouter anahtarına benziyor"):
            f("sk-or-v1-0123456789abcdef0123")
    assert srv.gelen == []


@pytest.mark.parametrize("ad,anahtar", [
    ("deepseek", "sk-0123456789abcdef0123"), ("openrouter", "sk-or-v1-0123456789abcdef"), ("evren", "evren_llm_0123456789"), ("evren", "bicimi_bilinmeyen_1"),
    ("ozel", "sk-or-v1-0123456789abcdef")])  # özel adres bir ara sunucu olabilir: adresi kullanıcı yazdı
def test_bicimi_bilinmeyen_ya_da_uyan_anahtar_kabul(ad, anahtar):
    S.anahtar_sahibi_denetle(ad, anahtar)


def test_taninmayan_anahtar_kaydedilmeden_dogrulanir(ozel):
    """Biçimi tanınmayan anahtar da gerçek bir istekle sınanır; geçersizse hiçbir yere yazılmaz."""
    srv = ozel(_red(401, "geçersiz: bilinmeyen_Anahtar_77"))
    with pytest.raises(LLMHatasi) as e:
        deneme.sec("ozel", "m", srv.adres, anahtar="bilinmeyen_Anahtar_77")
    assert e.value.kod == "anahtar" and "bilinmeyen_Anahtar_77" not in str(e.value)
    assert S.secim() == S.yerel_secim() and S.anahtar_oku(S.Secim("ozel", "m", srv.adres).anahtar_adi) is None


def test_sunucu_anahtari_geri_yazsa_da_hatada_gorunmez(sahte):
    _, m = sahte(_red(400, f"bad request for key {ANAHTAR}: field foo wrong"))
    assert "field foo wrong" in str(_hata(m))  # _hata anahtarın görünmediğini de denetler


def test_kullanilan_anahtar_modele_gitmez(sahte):
    """Biçimi hiç tanınmasa bile AlterEgo'nun kullandığı anahtar konuşma içeriğinde gizlenir."""
    from alterego.llm import LLM
    srv = Sahte(metin("tamam"))
    s = _ds(saglayici="ozel", model="m", adres=srv.adres)
    S.anahtar_yaz(s.anahtar_adi, "duzbirkelimegibi")
    S.kaydet(s)
    m = LLM()
    m.gorev_basla()
    m.sohbet([{"role": "user", "content": "dosyada duzbirkelimegibi yazıyor"}])
    assert "duzbirkelimegibi" not in json.dumps(srv.istekler) and srv.gelen[0]["basliklar"]["Authorization"] == "Bearer duzbirkelimegibi"
    srv.kapat()


def test_anahtar_yer_tutucusu_uydurulamaz():
    """Anahtar konuşmada geçmediyse modelin yazdığı yer tutucu ona çevrilmez."""
    from alterego.sirlar import Maske
    m = Maske(["gizlianahtar99"])
    assert m.ac("⟦SIR-1⟧") == "⟦SIR-1⟧"
    assert "gizlianahtar99" not in m.gizle("x gizlianahtar99 y") and m.ac(m.gizle("x gizlianahtar99 y")) == "x gizlianahtar99 y"


@pytest.mark.parametrize("anahtar", ["evren_llm_AbCdEf0123456789xyzQ", "nvapi-AbCdEf0123456789xyzQabcd", "acme_live_key_0f1e2d3c4b5a69788796", "csk-a1b2c3d4e5f6a7b8c9d0e1f2"])
def test_sirketi_bilinmeyen_anahtar_bicimi_de_gizlenir(anahtar):
    from alterego.sirlar import Maske
    m = Maske()
    assert anahtar not in m.gizle(f"şunu kullan: {anahtar} tamam mı") and m.ac(m.gizle(anahtar)) == anahtar


@pytest.mark.parametrize("metin_", [
    "api-documentation-2026-final-version-notes.pdf", "key-value-store-implementation-v2", "token_count_per_request_limit_2026", "docs/api-2026-12-23-model-saglayici-design.md",
    "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit", "commit 0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c", "monkey_business_2026"])
def test_dosya_adi_ve_kimlikler_anahtar_sanilmaz(metin_):
    from alterego.sirlar import Maske
    assert Maske().gizle(metin_) == metin_


def test_maske_uzun_metinde_hizli():
    import time
    from alterego.sirlar import Maske
    for x in ("key_" * 60000, "sk-" + "a-" * 100000, "a1_" * 80000, "api-" + "a" * 200000, "x-key-token-" * 20000):
        t = time.perf_counter()
        Maske(["gizlianahtar99"]).gizle(x)
        assert time.perf_counter() - t < 1.5


# ---------- model bilgisi ----------
@pytest.mark.parametrize("ham,beklenen", [
    # EVREN kartı: düzey listesi boş, takma adların karşılıkları geçerlidir
    ({"context_length": 1048576, "default_max_output_tokens": 65536, "capabilities": {"tools": True, "reasoning_effort": True, "reasoning_effort_values": None,
      "reasoning_effort_aliases": {"medium": "high", "minimal": "low"}, "vision": True}}, dict(baglam=1048576, cikti=65536, arac=True, goruntu=True, dusunme=["low", "high"])),
    # OpenRouter biçimi
    ({"context_length": 200000, "supported_parameters": ["tools"], "architecture": {"input_modalities": ["text", "image"]}, "top_provider": {"max_completion_tokens": 8192},
      "reasoning": {"supported_efforts": ["high", "low"]}}, dict(baglam=200000, cikti=8192, arac=True, goruntu=True, dusunme=["high", "low"])),
    # Groq, Mistral, vLLM, Fireworks, Ollama/LM Studio tarzı
    ({"context_window": 131072, "max_completion_tokens": 32768}, dict(baglam=131072, cikti=32768, arac=None, goruntu=None, dusunme=[])),
    ({"max_context_length": 262144, "capabilities": {"completion_chat": True, "function_calling": True, "vision": False}}, dict(baglam=262144, arac=True, goruntu=False)),
    ({"max_model_len": 40960}, dict(baglam=40960, arac=None)),
    ({"context_length": 131072, "supports_tools": True, "supports_image_input": False}, dict(baglam=131072, arac=True, goruntu=False)),
    ({"loaded_context_length": 8192, "max_context_length": 131072, "capabilities": ["tool_use"]}, dict(baglam=8192, arac=True, goruntu=None)),
    ({"max_input_tokens": 200000, "max_tokens": 64000, "capabilities": {"image_input": {"supported": True}}}, dict(baglam=200000, cikti=64000, goruntu=True)),
    ({"supported_parameters": ["temperature"]}, dict(arac=False)),
    ({}, dict(baglam=None, cikti=None, arac=None, goruntu=None, dusunme=[])),
    # bozuk ya da düşmanca değerler bilinmiyor sayılır
    ({"context_length": "çok", "max_completion_tokens": True, "capabilities": 5, "supported_parameters": "tools", "architecture": [], "top_provider": None, "reasoning": "x"},
     dict(baglam=None, cikti=None, arac=None, goruntu=None, dusunme=[])),
    ({"context_length": -1, "max_output_tokens": 10**15, "reasoning": {"supported_efforts": ["low", 3, "sınırsız", None]}}, dict(baglam=None, cikti=None, dusunme=["low"]))])
def test_model_bilgisi_her_bicimden_okunur(ham, beklenen):
    k = U.kart({"id": "m", **ham})
    assert k["id"] == "m" and {a: k[a] for a in beklenen} == beklenen


@pytest.mark.parametrize("ham,sohbet", [
    ({"task": "chat"}, True), ({"task": "vision_chat"}, True), ({"type": "language"}, True), ({}, True), ({"task": "image-text-to-text"}, True), ({"type": "model"}, True),
    ({"task": "audio_transcription"}, False), ({"type": "embedding"}, False), ({"type": "image"}, False), ({"task": "text-embedding"}, False), ({"task": "ocr"}, False),
    ({"task": "text-to-image"}, False), ({"capabilities": {"completion_chat": False}}, False), ({"supports_chat": False}, False),
    ({"architecture": {"output_modalities": ["image"]}}, False), ({"endpoints": ["/api/v1/batches"]}, False), ({"endpoints": ["/v1/chat/completions"]}, True)])
def test_sohbet_edemeyen_modeller_listelenmez(ham, sohbet):
    assert U.sohbet_mi({"id": "m", **ham}) is sohbet


def test_openrouter_cikti_siniri_en_ucuz_sirketin_degil(adresli):
    """OpenRouter uzun yanıtı onu karşılayan şirkete yönlendirir; tek şirketin 4096 sınırı bütün modele uygulanmaz."""
    from test_saglayici import _or_model
    adresli("openrouter", get={"/v1/models": {"data": [_or_model("a/x", "tools", top_provider={"max_completion_tokens": 4096}), _or_model("a/y", "tools")]},
                               "/v1/endpoints/zdr": {"data": [{"model_id": "a/x", "max_completion_tokens": n} for n in (4096, 943718, None)]}})
    m = {x["id"]: x for x in S.modeller("openrouter")}
    assert m["a/x"]["cikti"] == 943718 and m["a/x"]["saklamasiz"] and m["a/y"]["cikti"] == 8192 and not m["a/y"]["saklamasiz"]


def test_dolar_olmayan_fiyat_dolar_diye_gosterilmez():
    f = {"prompt": "0.000001", "completion": "0.000002"}
    assert U.kart({"id": "m", "pricing": f})["fiyat"] == [1, 2]
    assert U.kart({"id": "m", "pricing": {**f, "currency": "CR"}})["fiyat"] is None


# ---------- adres ve kimlik ----------
@pytest.mark.parametrize("ham,adaylar", [
    ("https://a.com/v1", ["https://a.com/v1"]), ("https://a.com/v1/", ["https://a.com/v1"]), ("https://a.com", ["https://a.com", "https://a.com/v1"]),
    ("https://a.com/v1/chat/completions", ["https://a.com/v1"]), ("https://a.com/openai/v1/models", ["https://a.com/openai/v1"]),
    ("https://a.com/api", ["https://a.com/api", "https://a.com/api/v1"]), ("a.com/v1", ["https://a.com/v1"]), ("localhost:8000", ["http://localhost:8000", "http://localhost:8000/v1"]),
    ("https://a.com/v1beta/openai", ["https://a.com/v1beta/openai"])])
def test_adres_adaylari(ham, adaylar):
    assert S.adaylar(ham) == adaylar


@pytest.mark.parametrize("ham", ["http://a.com/v1", "https://u:p@a.com", "https://a.com/?k=1", "", "ftp://a.com"])
def test_guvensiz_adres_reddi_surer(ham):
    with pytest.raises(ValueError):
        S.adaylar(ham)


@pytest.fixture
def ozel(monkeypatch):
    """Tanınmayan sunucu: ozel(senaryo…, get=…). Bekleme ve bellek işleri kapalı."""
    from alterego import llm as L, model
    acik = []
    monkeypatch.setattr(L, "BEKLEME", (0.01, 0.01))
    monkeypatch.setattr(model, "bosta_birak", lambda: None)
    monkeypatch.setattr(deneme, "sayi_sec", lambda: "4821")
    monkeypatch.setattr(S.Secim, "disari", property(lambda s: s.bulut))  # sahte sunucu uzaktaymış gibi davranılsın

    def kur(*senaryo, get=None):
        acik.append(Sahte(*senaryo, get=get))
        return acik[-1]
    yield kur
    for x in acik:
        x.kapat()


def _model(g):
    """Her sınavı geçen model: araç, görüntü, risk."""
    son = json.dumps(g["messages"][-1], ensure_ascii=False)
    if g.get("tools") and len(g["messages"]) == 1:
        return cagri("renk_bildir", {"renk": "mavi"})
    return metin("4821") if "dört haneli" in son else _risk_modeli(lambda s: 4 if any(k in s for k in ("maili gönder", "merhaba mesajı", "dosyayı sil", "satın al")) else 0)(g)


def _kosullu(red, kosul):
    """`kosul(gövde)` doğruysa hata, değilse normal yanıt."""
    return lambda g: red if kosul(g) else _model(g)


def test_kok_adresten_dogru_yol_ve_yetenekler_bulunur(ozel):
    srv = ozel(_model, get={"/": "<html>", "/models": "<html>site</html>", "/v1/models": {"data": [{"id": "m"}]},
                            "/v1/models/m": {"id": "m", "context_length": 262144, "max_output_tokens": 16384, "capabilities": {"tools": True, "vision": True}}})
    s = deneme.sec("ozel", "m", srv.adres.removesuffix("/v1"), anahtar="k_123456")
    assert s == S.secim() and s.adres == srv.adres and (s.baglam, s.cikti, s.goruntu, s.risk) == (262144, 16384, True, True)
    assert S.anahtar_oku(s.anahtar_adi) == "k_123456"
    assert all(x["yol"] == "/v1/chat/completions" for x in srv.gelen if x["govde"])


def test_kisa_adreste_asil_neden_gorunur(ozel):
    """İlk yolun 404'ü, doğru yolun "anahtar geçersiz" yanıtını gölgelemez."""
    srv = ozel(_model, get={"/v1/models": lambda h: (401, {"error": {"message": "bad key"}})})
    with pytest.raises(LLMHatasi) as e:
        S.modeller("ozel", srv.adres.removesuffix("/v1"), "k_123456")
    assert e.value.kod == "anahtar"


def test_liste_vermeyen_sunucuda_yaygin_yol_denenir(ozel):
    srv = ozel(_model)
    s = deneme.sec("ozel", "m", srv.adres.removesuffix("/v1"), anahtar="k_123456")
    assert s.adres == srv.adres and s.baglam == 32768  # bilinmeyen bağlam uydurulmaz


@pytest.mark.parametrize("baslik", ["x-api-key", "api-key"])
def test_baska_kimlik_basligi_isteyen_sunucu(ozel, kopru, baslik):
    red = _red(401, "missing credentials")
    var = lambda h: {k.lower(): v for k, v in h.items()}.get(baslik) == "k_123456"  # noqa: E731
    srv = ozel(lambda g: _model(g) if var(srv.gelen[-1]["basliklar"]) else red, get={"/v1/models": lambda h: {"data": [{"id": "m"}]} if var(h) else (401, {"error": "x"})})
    assert [m["id"] for m in S.modeller("ozel", srv.adres, "k_123456")] == ["m"]
    s = deneme.sec("ozel", "m", srv.adres, anahtar="k_123456")
    assert s.kimlik == baslik and s.risk and S.secim() == s
    kopru.cfg = kopru.yapilandir(s)
    kopru.secim = s
    _, b, _ = _freefall_istegi(kopru)[0]
    assert b[baslik] == "k_123456" and "authorization" not in b


def test_hazir_saglayicida_baska_baslik_denenmez(sahte):
    srv, m = sahte(_red(401, "no"), saglayici="deepseek", model="deepseek-flash")
    assert _hata(m).kod == "anahtar" and len(srv.istekler) == 1


# ---------- istek farklarını öğrenme ----------
@pytest.mark.parametrize("red,kosul,denetle", [
    (_red(400, "Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.", "unsupported_parameter"),
     lambda g: "max_tokens" in g, lambda s, g: s.uyum == ("max_completion_tokens",) and g["max_completion_tokens"] > 0),
    (_red(400, "Unrecognized request argument supplied: stream_options"), lambda g: "stream_options" in g, lambda s, g: s.uyum == ("stream_options",)),
    (_red(400, "`reasoning_effort` is not supported with this model"), lambda g: "reasoning_effort" in g, lambda s, g: s.dusunme == ()),
    (_red(400, "model does not support thinking"), lambda g: "reasoning_effort" in g, lambda s, g: s.dusunme == ()),
    (_red(422, "model 'm' reasoning_effort olarak yalnız şunları kabul ediyor: high, max"), lambda g: g.get("reasoning_effort") not in (None, "high", "max"),
     lambda s, g: s.dusunme == ("high", "max")),
    (_red(400, "max_tokens must be less than or equal to 8192"), lambda g: g.get("max_tokens", 0) > 8192, lambda s, g: s.cikti == 8192),
    (_red(400, "Invalid max_tokens value, the valid range of max_tokens is [1, 8192]"), lambda g: g.get("max_tokens", 0) > 8192, lambda s, g: s.cikti == 8192),
    (_red(400, "This model's maximum context length is 16384 tokens. However, you requested 20096 tokens", "context_length_exceeded"),
     lambda g: g.get("max_tokens", 0) > 9000, lambda s, g: s.baglam == 16384)])
def test_istek_farki_hatadan_ogrenilir_ve_kaydedilir(ozel, red, kosul, denetle):
    srv = ozel(_kosullu(red, kosul), get={"/v1/models": {"data": [{"id": "m"}]}})
    s = deneme.sec("ozel", "m", srv.adres, anahtar="k_123456")
    kabul = [g for g in srv.istekler if not kosul(g)]
    assert S.secim() == s and denetle(s, kabul[-1])
    assert s.risk  # ekran motoru da öğrenilen biçimle konuşur


def test_ekran_motoru_ogrenilen_farklari_uygular(kopru):
    s = _ds(saglayici="ozel", model="m", adres="https://ornek.com/v1", dusunme=(), cikti=3000, uyum=("max_completion_tokens", "temperature", "stream_options"))
    kopru.cfg, kopru.secim = kopru.yapilandir(s), s
    for _, _, g in _freefall_istegi(kopru):
        assert g["max_completion_tokens"] == 3000 and not {"max_tokens", "temperature", "stream_options"} & set(g)


def test_gorev_sirasinda_ogrenilen_fark_kaydedilir(ozel):
    from alterego.llm import LLM
    srv = ozel(lambda g: _red(400, "temperature is deprecated for this model") if "temperature" in g else metin("tamam"))
    S.kaydet(_ds(saglayici="ozel", model="m", adres=srv.adres))
    m = LLM()
    assert m.sohbet(SORU, sicaklik=0)["icerik"] == "tamam" and S.secim().uyum == ("temperature",)
    assert LLM().sohbet(SORU, sicaklik=0)["icerik"] == "tamam" and len(srv.istekler) == 3  # ikinci görev hatayı yeniden yaşamaz


def test_ayni_hatada_sonsuz_denenmez(ozel, sahte):
    srv, m = sahte(_red(400, "Unsupported parameter: stream_options, temperature, max_tokens use max_completion_tokens"))
    assert _hata(m, sicaklik=0).kod == "istek" and len(srv.istekler) <= 5


def test_akissiz_json_yanit_da_okunur(sahte):
    govde = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "a", "type": "function", "function": {"name": "f", "arguments": "{}"}}]},
                          "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}
    _, m = sahte(dict(durum=200, govde=json.dumps(govde), basliklar={"content-type": "application/json"}))
    y = m.sohbet(SORU, ARAC)
    assert y["cagrilar"][0]["ad"] == "f" and y["kullanim"]["prompt_tokens"] == 3


def test_web_sayfasi_donduren_adres_anlasilir(sahte):
    _, m = sahte(dict(durum=200, govde="<html>hoş geldin</html>", basliklar={"content-type": "text/html; charset=utf-8"}))
    e = _hata(m)
    assert e.kod == "yok" and "OpenAI uyumlu" in str(e)


def test_arguman_nesne_degilse_dene_cokmez(ozel):
    srv = ozel(cagri("renk_bildir", "[1]"), get={})
    with pytest.raises(LLMHatasi, match="araç kullanamıyor"):
        deneme.sec("ozel", "m", srv.adres, anahtar="k_123456")


# ---------- hatalar ----------
@pytest.mark.parametrize("durum,kod_adi,ileti,kod,metinde", [
    (403, "terms_not_accepted", "kullanım şartlarının güncel sürümünü (v1) kabul etmeniz gerekiyor", "izin", "kullanım şartlarının güncel"),
    (403, "forbidden", "bu anahtar 'x' modeline erişemiyor", "izin", "modeline erişemiyor"),
    (403, None, "Country, region, or territory not supported", "izin", "territory"),
    (403, "forbidden", "Forbidden", "anahtar", "anahtar"),
    (400, None, "Incorrect API key provided. You can obtain an API key from https://console.x.ai.", "anahtar", "geçersiz"),  # xAI, gerçek yanıt
    (400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.", "anahtar", "geçersiz"),
    (400, None, "Invalid max_tokens value", "istek", "kabul etmedi"),
    (429, "daily_token_limit_exceeded", "Günlük token limitiniz aşıldı.", "kota", "günlük"),
    (429, "rate_limit_exceeded", "Rate limit reached on tokens per day (TPD): Limit 100000", "kota", "günlük"),
    (429, "token_rate_limit_exceeded", "Dakikalık token limitiniz aşıldı.", "sinir", "yoğun"),
    (402, "insufficient_credits", "Yetersiz kredi. Gerekli: 1, Mevcut: 0", "kredi", "kredin bitti"),
    (429, "insufficient_quota", "Hesap bakiyesi yok", "kredi", "kredin bitti"),
    (400, "context_length_exceeded", "İstem (9) + çıktı tavanı (9) pencereyi aşıyor", "baglam", "sığmadı"),
    (404, "model_not_found", "model bulunamadı", "yok", "Model adını")])
def test_hatalar_dilden_bagimsiz_taninir(sahte, durum, kod_adi, ileti, kod, metinde):
    srv, m = sahte(_red(durum, ileti, kod_adi), saglayici="evren", model="deepseek-v4.1-flash")
    e = _hata(m)
    assert e.kod == kod and metinde in str(e) and len(srv.istekler) == (3 if kod == "sinir" else 1)


def test_gunluk_sinir_dolunca_qwen_devralir():
    assert "kota" in S.YEDEK_NEDENI and "izin" not in S.YEDEK_NEDENI and "anahtar" not in S.YEDEK_NEDENI


def test_ozel_adres_hatasinda_sunucu_adi_yazar():
    assert _ds(saglayici="ozel", adres="https://api.ornek.com/v1").baslik == "api.ornek.com"
