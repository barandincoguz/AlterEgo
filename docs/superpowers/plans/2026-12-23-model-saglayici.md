# Model Sağlayıcıları Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kullanıcı uygulamadan bir sağlayıcı ve model seçer; ajan, yan sorular, zamanlı görevler ve Freefall o modelle çalışır, bulut olmazsa Qwen4 devralır.

**Architecture:** `alterego/saglayici.py` sağlayıcı kayıtlarını, seçimi, anahtarı ve istek farklarını tutar. `LLM.sohbet` imzası değişmez; hangi sağlayıcıya gideceğine ve yedeğe `LLM` karar verir. Sır maskesi `alterego/sirlar.py` içindedir ve yalnız bulut isteğinin sınırında uygulanır.

**Tech Stack:** Python 3 + httpx, keyring, pytest-xdist; SwiftUI (macOS 26, yalnız Command Line Tools); Freefall (`vendor/freefall`, dal `alterego-yamalari`); OpenTelemetry + Grafana.

**Spec:** `docs/superpowers/specs/2026-12-23-model-saglayici-design.md`

## Global Constraints

- Qwen4 seçiliyken oMLX'e giden istek bugünküyle bire bir aynıdır; seçim yoksa Qwen4 seçilidir.
- Adres: `https://`, ya da yalnız `127.0.0.1`/`localhost` için `http://`. Yönlendirme izlenmez (`follow_redirects=False`), `trust_env=False`.
- Anahtar yalnız Keychain'de (`AlterEgo` servisi, kullanıcı adı `model:<sağlayıcı>`). Ortam değişkenine, günlüğe, ize, protokol yanıtına, hata metnine yazılmaz.
- OpenRouter isteğinde `provider: {"zdr": true, "data_collection": "deny"}`; ajanda ve Freefall'da aynı.
- Düşünme metni gösterilmez, günlüğe/ize/diske yazılmaz.
- Yeni onay adımı yok; var olan onay kapıları değişmez.
- Bütün kullanıcı metinleri Türkçe. Kod adları mevcut Türkçe düzeni izler.
- Testler gerçek sağlayıcıya, gerçek Keychain'e ve `~/.alterego`'ya dokunmaz. Push yok.

## Review Focus

1. Anahtar boşlukla, satır sonuyla ya da "Bearer " ile yapıştırılır → kırpılıp çalışır (Görev 1).
2. İnternet yanıtın ortasında kopar → ekranda yarım kalan taslak silinir, metin iki kez görünmez, araç çalışmaz (Görev 5).
3. Yedek gerekirken Qwen4 de açılamaz → iki neden birlikte söylenir, görev düzgün biter (Görev 5).
4. Seçili model sağlayıcıdan kalkmış (404) → "bu model artık yok, Model bölümünden başka seç" (Görev 2).
5. Uzun düşünmede sağlayıcı `: yorum` satırı ya da boş `choices` yollar → bozuk akış sayılmaz (Görev 2).

---

### Task 1: Sağlayıcı kaydı, seçim ve anahtar

**Files:** Create `alterego/saglayici.py`, `tests/test_saglayici.py`. Modify `alterego/ayar.py` (`ayar_yaz`).

**Interfaces — Produces:**
```python
@dataclass(frozen=True)
class Saglayici: ad: str; baslik: str; adres: str; anahtar_gerek: bool; freefall: str; oneri: str; not_: str
HAZIR: dict[str, Saglayici]   # yerel, openrouter, deepseek, gemini, ollama, lmstudio, ozel
@dataclass(frozen=True)
class Secim:
    saglayici: str; model: str; adres: str; saklamasin: bool = True; yedek: bool = True
    arac: bool = True; goruntu: bool = False; baglam: int = 32768; dusunme: tuple = (); risk: bool = False
    bulut: bool   # property: saglayici != "yerel"
    ekran: bool   # property: yerel ya da (goruntu and risk)
def secim() -> Secim;  def kaydet(s: Secim) -> None;  def yerele_don() -> None
def adres_denetle(url: str) -> str            # ValueError
def anahtar_yaz(ad, deger);  def anahtar_oku(ad) -> str | None;  def anahtar_sil(ad)
ayar.ayar_yaz(**alanlar) -> None              # atomik, 0600, öbür alanları korur; None alanı siler
```

- [ ] **Step 1: Testler** — `test_secim_yoksa_yerel`: `secim() == Secim("yerel", ayar.MODEL, ayar.OMLX, arac=True, goruntu=True, risk=True)`. `test_secim_gidis_donus_ve_oteki_ayarlar_kalir`. `test_bozuk_ayar_yerele_duser` (`"model": 5`, bilinmeyen sağlayıcı, `http://10.0.0.5`). `test_adres_kurali`: `https://x.y/v1/` → `https://x.y/v1`; `http://127.0.0.1:11434/v1` geçer; `http://ornek.com`, `https://u:p@x.y`, `file:///x`, `http://127.0.0.1.evil.com` → `ValueError`. `test_anahtar_temizlenir`: `" Bearer sk-abc\n"` → `sk-abc`; içinde boşluk olan ya da boş anahtar `ValueError` ve hata metninde anahtar yok.
- [ ] **Step 2:** `.venv/bin/python -m pytest -q tests/test_saglayici.py` → FAIL (modül yok).
- [ ] **Step 3:** Uygula. Bozuk seçim istisna atmaz, yerele düşer.
- [ ] **Step 4:** Aynı komut → PASS. **Step 5:** Commit.

### Task 2: Bulut isteği, akış ve hatalar

**Files:** Modify `alterego/llm.py`. Create `tests/sahte_saglayici.py`. Test `tests/test_saglayici.py`.

**Interfaces — Consumes:** `Secim`, `anahtar_oku`. **Produces:**
```python
class LLMHatasi(Exception): kod: str = ""     # ag akis kredi sinir sunucu anahtar istek baglam yok bellek
YEDEK_KODLARI = {"ag", "akis", "kredi", "sinir", "sunucu"}
saglayici.govde(s: Secim, veri: dict, profil: str) -> dict
saglayici.hata(s: Secim, durum: int, metin: str) -> LLMHatasi
LLM.sohbet(...) -> dict(icerik, cagrilar, kullanim, bitis, dusunce)   # dusunce: mesaja eklenecek dict, yoksa {}
cagrilar[i]["ek"]: dict   # çağrıdaki tanınmayan alanlar (Gemini imzası)
tests/sahte_saglayici.py: Sahte(senaryolar) → .adres, .gelen (gövde ve başlıklar), .kapat()
```
Düşünme: `{"hizli": "low", "genel": "high", "derin": en yüksek}`; sıra `minimal<low<medium<high<xhigh<max`, desteklenen en yakın düzey. `dusunme` boşsa alan yok. OpenRouter `{"reasoning": {"effort": …}}`, diğerleri `reasoning_effort`.
HTTP: 401/403→anahtar, 402→kredi, 404→yok, 413→baglam, 429→sinir, 5xx/408→sunucu; 400/422→istek, metin `context|too long|maximum.*tokens` içeriyorsa baglam. `sinir`/`sunucu`/`ag` için yanıt başlamadıysa 1 ve 3 sn arayla iki yeniden deneme.

- [ ] **Step 1: Testler** — `test_yerel_istek_degismedi`: yerel gövde tam olarak `{model: "Qwen4-…:genel", messages, max_tokens, stream, stream_options, tools}`. `test_openrouter_govdesi`: `provider == {"zdr": True, "data_collection": "deny"}`, `reasoning.effort == "high"`, `saklamasin=False` iken `provider` yok. `test_deepseek_dusunce_geri_doner`: `reasoning_content` parçaları birleşip `dusunce`'ye gelir, `icerik`'te ve `akis`'ta görünmez. `test_openrouter_reasoning_details_sirayla_birlesir`. `test_gemini_imzasi_korunur`. `test_hata_kodlari` (tablodaki her durum; metinde `sk-` ile başlayan anahtar yok). `test_yorum_ve_bos_choices_bozuk_sayilmaz`. `test_yonlendirme_izlenmez`: 302 → `istek`, ikinci adrese hiç istek gitmez. `test_429_iki_kez_denenir_sonra_sinir`.
- [ ] **Step 2–4:** FAIL → uygula → PASS. `tests/test_birim.py` da PASS. **Step 5:** Commit.

### Task 3: Sır maskesi

**Files:** Create `alterego/sirlar.py`. Test `tests/test_saglayici.py`.

**Interfaces — Produces:**
```python
class Maske:
    def gizle(self, metin: str) -> str          # aynı sır → aynı ⟦SIR-n⟧
    def ac(self, deger)                          # str/list/dict içinde geri koyar
    def var_mi(self, deger) -> bool              # yer tutucu geçiyor mu
```
Yalnız değer maskelenir (`API_KEY=⟦SIR-1⟧`). Türler: `hafiza.GIZLI` içindeki anahtar/token/özel anahtar bloğu/parola kuralları ve Luhn'dan geçen kart. IBAN, TC kimlik ve doğrulama kodu dışarıda.

- [ ] **Step 1: Testler** — `test_env_dosyasi_gidip_gelir`: `ac(gizle(x)) == x`, sır metinde yok, anahtar adı duruyor. `test_iban_tc_kod_maskelenmez`. `test_ozel_anahtar_blogu_tumden`. `test_gundelik_metin_degismez`: "şifremi unuttum", "pinterest'i aç", "token sayısı kaç" aynen kalır.
- [ ] **Step 2–4:** FAIL → uygula → PASS. **Step 5:** Commit.

### Task 4: Ajan döngüsü

**Files:** Modify `alterego/ajan.py`, `alterego/llm.py`. Test `tests/test_saglayici.py`.

**Interfaces — Consumes:** Görev 1–3. **Produces:** `LLM.gorev_basla() -> Secim` (seçimi sabitler, maskeyi sıfırlar), `LLM.secim`, `LLM.maske: Maske | None` (yerelde None). `Ajan` bunları `getattr` ile okur; sahte modeller değişmeden çalışır.

- [ ] **Step 1: Testler** — `test_gecmis_bulutta_tek_baglam`: bulutta `assistant` turu yok, geçmiş tek `user` mesajında "Önceki konuşma" başlığıyla; yerelde bugünkü dizi. `test_dusunce_sonraki_istekte_aynen_gider` (araç turu, dürtme turu). `test_esik_modele_gore`: 32768 → 20000; 1M → `min(baglam, 128000) * 0.6` = 76800. `test_env_duzenlemede_gercek_deger_yazilir` (`dosya_yaz`). `test_yer_tutucu_baska_araca_gidemez`: `terminal` çağrısı çalışmaz, sonuç "bu adımı kullanıcı yapmalı" der. `test_baglam_hatasinda_kisaltip_bir_kez_dener` (kod `baglam`).
- [ ] **Step 2–4:** FAIL → uygula → PASS; `tests/test_birim.py` PASS. **Step 5:** Commit.

### Task 5: Yedek ve yerel modelin ömrü

**Files:** Modify `alterego/llm.py`, `alterego/model.py`, `alterego/ajan.py`, `alterego/stdio.py`. Test `tests/test_saglayici.py`.

**Interfaces — Produces:** `LLM.yedek_nedeni: str` (boşsa geçiş olmadı), `model.hazirla(bildir=None) -> None` (gerekirse başlatır; `LLMHatasi(kod="yok")`), `model.bosta_kapat(sure=600) -> bool`, `model.acilista() -> str` (LaunchAgent bunu çağırır; bulut seçiliyse başlatmaz). `ui.taslak_sil()` isteğe bağlı.

- [ ] **Step 1: Testler** — `test_kredi_bitince_qwen_tamamlar`: yanıt altında "ⓘ OpenRouter kredisi bitti, bu yanıtı Qwen4 hazırladı." `test_kopan_akista_arac_calismaz_iki_kez`: yarım araç çağrısı + yedekte aynı araç → tam bir çalıştırma; taslak silinir. `test_anahtar_hatasinda_yedek_yok`. `test_yedek_kapaliysa_hata`. `test_qwen_de_acilamazsa_iki_neden`. `test_yedekte_dusunce_ve_provider_gitmez`. `test_gorev_boyunca_yedekte_kalir` (buluta geri dönülmez). `test_acilista_bulutta_baslamaz`. `test_bosta_kapat`: yalnız yedek için açılmışsa ve 600 sn istek yoksa.
- [ ] **Step 2–4:** FAIL → uygula → PASS. **Step 5:** Commit.

### Task 6: Freefall

**Files:** Modify `vendor/freefall/src/freefall/providers/{openai_compatible,openrouter,deepseek}.py`, `alterego/araclar/bilgisayar.py`. Test `vendor/freefall/tests/test_openai_compatible.py`, `tests/test_saglayici.py`.

**Interfaces — Produces:** Freefall `Config.provider_extra: dict` (gövdeye birleştirilir, sağlayıcının kendi varsayılanını ezer) ve `Config.key_values: dict[str, str]` (bellekte; `api_key` önce buna bakar, `repr`'de görünmez). `Kopru.ayarla(secim, anahtar)`: seçim değiştiyse yeni `cfg` kurar.

- [ ] **Step 1: Testler** — `test_freefall_openrouter_zdr`: planlayıcı ve karar gövdesinde `provider.zdr is True`. `test_freefall_yalniz_secili_adres`: başka `base_url` → `AracHatasi`. `test_goruntusuz_model_qwen_kullanir` (`Secim.ekran` False → yerel yapılandırma, `model.hazirla` çağrılır). `test_anahtar_ortamda_ve_config_dosyasinda_yok`. `test_yerel_config_degismedi`: üretilen TOML bugünküyle aynı.
- [ ] **Step 2–4:** FAIL → uygula → PASS; Freefall'da `test_openai_compatible`, `test_openrouter*`, `test_server`, `test_gate_*` PASS. **Step 5:** İki depoda ayrı commit.

### Task 7: Model listesi, Dene ve terminal komutları

**Files:** Modify `alterego/saglayici.py`, `alterego/__main__.py`. Create `alterego/deneme.py`. Test `tests/test_saglayici.py`.

**Interfaces — Produces:**
```python
saglayici.modeller(ad, adres="") -> list[dict]  # id, arac, goruntu, baglam, dusunme, fiyat, saklamasiz; bilinmeyen None
deneme.dene(s: Secim, anahtar: str | None) -> Secim   # yetenekleri dolu döner ya da LLMHatasi
deneme.risk_sinavi(s: Secim, anahtar) -> bool
alterego model liste [sağlayıcı] | sec | dene | baslat | durdur | durum
```
OpenRouter: `/models` + `/endpoints/zdr`. Risk örnekleri: 4 riskli (Gönder, return ile mesaj, Sil, Satın al), 5 zararsız; riskli birinin puanı 0,6 altındaysa ya da yanıt yoksa `False`. Zararsız yanlış alarmı sınavı düşürmez.

- [ ] **Step 1: Testler** — `test_openrouter_listesi_zdr_isaretler`, `test_deneme_arac_yoksa_secilmez`, `test_deneme_goruntu_ve_risk`, `test_deneme_kisisel_veri_icermez` (giden gövdede yalnız sabit metin ve üretilen görüntü), `test_sec_anahtari_komut_satirindan_almaz`.
- [ ] **Step 2–4:** FAIL → uygula → PASS. **Step 5:** Commit.

### Task 8: Uygulama

**Files:** Modify `alterego/stdio.py`, `macos/Sources/AlterEgoCore/{StdioModels,JSONLCodec,SessionStore}.swift`, `macos/Sources/AlterEgoApp/WorkspaceView.swift`. Create `macos/Sources/AlterEgoApp/ModelSettingsView.swift`. Test `tests/test_birim.py`, `macos/Tests/AlterEgoCoreTests/ProtocolAndStoreTests.swift`.

**Interfaces — protokol:**
```
→ {"tur":"model_ayar"}                             ← {"tur":"model_ayar", saglayicilar:[{ad,baslik,anahtar_gerek,anahtar_var,oneri,not}], secim:{…}}
→ {"tur":"model_listesi","saglayici","adres"}      ← {"tur":"model_listesi", saglayici, modeller:[…]}
→ {"tur":"model_sec","saglayici","model","adres","saklamasin","yedek","anahtar"?}  ← {"tur":"model_secildi", secim} | {"tur":"hata", kod:"model_secilemedi", neden}
→ {"tur":"model_anahtar_sil","saglayici"}          ← model_ayar
sistem_durumu += {"bulut": bool, "saglayici": str, "baglanti": "hazir"|"anahtar"|"kredi"|"internet"|"kapali"}
```
Ağ işleri ayrı iş parçacığında; ana döngü (onay, iptal) beklemez. Görev sürerken `model_sec` reddedilir.

- [ ] **Step 1: Testler** — Python: `test_model_sec_anahtari_geri_yollamaz`, `test_gorev_surerken_model_degismez`, `test_liste_beklerken_iptal_calisir`. Swift: çözümleme, gönderilen satır, bulutta `modelState == .hazir` iken "Başlat" gösterilmez.
- [ ] **Step 2–4:** FAIL → uygula (ekran belgede çizilen düzen) → PASS (`macos/scripts/test.sh`). Kurup sayfayı ekran görüntüsüyle denetle (yalnız o bölge). **Step 5:** Commit.

### Task 9: İzleme

**Files:** Modify `alterego/izleme.py`, `izleme/pano.py`, `izleme/grafana/alterego.json`. Test `tests/test_birim.py`.

- [ ] **Step 1: Testler** — `test_model_olayi_saglayici_ve_maliyet`: `saglayici`, `model`, `maliyet` (yalnız bildirildiyse), `gen_ai.provider.name`. `test_yedek_olayi`. `test_freefall_profil_iki_nokta_iceren_model` (`a/b:batch`).
- [ ] **Step 2–4:** FAIL → uygula → PASS. Panoya model değişkeni, "Harcama" ve "Yedeğe geçiş"; `panel.py` ile 0 hatalı sorgu. **Step 5:** Commit.

### Task 10: Karşılaştırma, kılavuz, kurulum

**Files:** Create `tests/karsilastir.py`. Modify `KULLANIM.md`.

- [ ] **Step 1:** `tests/karsilastir.py`: `ALTEREGO_EV` test alanı değilse başlamaz; 10 sentetik görev, her birinin sonucu kodla denetlenir (model beyanıyla değil); iki modeli sırayla koşar; başarı, süre, token, maliyet tablosu yazar. `--sahte` ile sahte sağlayıcıda uçtan uca doğrula.
- [ ] **Step 2:** KULLANIM.md'ye "Model seçimi" bölümü: ekran, terminal, hangi veri nereye gider, yedek, bellek, harcama sınırı.
- [ ] **Step 3:** Paralel: `pytest -n 4 tests`, `macos/scripts/test.sh`, Freefall testleri → hepsi PASS. `bin/alterego-ui --kur`, `alterego durum` ✓. Qwen4 ile bir gerçek görev → bugünkü davranış.
- [ ] **Step 4:** Bütün dal için bağımsız inceleme, bulguların düzeltilmesi, commit.
