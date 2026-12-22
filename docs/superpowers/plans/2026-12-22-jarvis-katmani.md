# Jarvis Katmanı Uygulama Planı

> Tarihsel belge (22 Aralık 2026). Buradaki "V1" o zamanki eski kurulum klasörüdür; bugün AlterEgo bağımsız çalışır, model sunucusu ve Whisper `runtime/` altındadır (bkz. KULLANIM.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** AlterEgo'yu her an hazır, ⌃Space ile çağrılan, sesli, onayları kaçırmayan ve sohbeti hatırlayan bir masaüstü asistanına çevirmek. Önce denetimde bulunan backend hataları kapatılır.

**Architecture:** Mevcut Python backend (`alterego/`, stdio JSONL köprüsü `alterego/stdio.py`) ve SwiftUI uygulaması (`macos/`: `AlterEgoCore` mantık, `AlterEgoApp` görünüm) korunur. Yeni yetenekler şöyle gelir:
- stdio protokolüne yeni mesajlar: `ses`, `bugun`, `gecmis_yukle`, `model_baslat`;
- uygulamaya iki AppKit paneli: komut çubuğu ve kapsül.

Saf mantık `AlterEgoCore` içinde test edilir. Freefall'a tek küçük yama yapılır (`vendor/freefall`, kendi git deposu).

**Tech Stack:** Python 3 (.venv, pytest), Swift 6.3 / SwiftUI / AppKit / Carbon HotKey / AVFoundation / UserNotifications, swift-testing, launchd.

**Spec:** `docs/superpowers/specs/2026-12-22-jarvis-katmani-design.md`

## Global Constraints

- **Dal:** iş V3'te `jarvis-katmani` dalında yapılır (`git switch -c jarvis-katmani`). Freefall yaması `vendor/freefall` içinde `alterego-yamalari` dalına commit'lenir. Push yok.
- **Platform:** macOS 26.7, yalnız Command Line Tools.
  - Swift derleme: `macos/scripts/build-app.sh`.
  - Swift test: `macos/scripts/test.sh`.
  - Üçüncü parti Swift paketi eklenmez.
- **Python testleri:**
  - Görev içi: `cd ~/AlterEgo && .venv/bin/python -m pytest -q tests/test_birim.py -k <ad>`.
  - Görev sonu: `tests/test_birim.py` tamamı.
  - Gece testi (`bin/gece-testi`) yalnız Task 11'de koşar.
- **Dil:** arayüz metinleri Türkçe.
- **Hız:** "Bugün", durum yenileme ve ses yazıya dökme LLM çağırmaz. Model hızı ~150 tok/s korunur.
- **Arka plan servisleri:** yalnız ikisi var, model sunucusu (`tr.alterego.model`) ve uygulama (`tr.alterego.ui`).
- **Dokunulmayacaklar:**
  - `~/.alterego` içindeki kullanıcı verisi;
  - `private/` klasörleri;
  - Keychain;
  - OAuth dosyaları.
  - Testler geçici dizin kullanır (`ALTEREGO_EV` ortam değişkeni veya `tmp_path`).
- **Onay süresi** 120 sn, backend'deki `Kopru.sor` ile aynı.
- **Sohbet arşivi:**
  - `~/.alterego/sohbetler/<uuid>.json`, izin 0600, ömür 30 gün.
  - Hassas tur metni diske yazılmaz, yerine `"(hassas tur saklanmadı)"` yazılır.
- **Ses dosyaları:** `~/.alterego/tmp/ses-<uuid>.wav`, 16 kHz mono 16 bit. Backend yalnız bu dizindeki dosyayı kabul eder ve işledikten sonra siler.
- **Bundle id:** uygulama `tr.alterego.app`, kurulu yol `~/Applications/AlterEgo.app`.

## Review Focus

1. **Tam ekran uygulama başka Space'teyken gelen onay.** Kapsül o Space'te görünmeli. Task 8'de elle doğrulanır.
2. **Mikrofon izni reddedilmişken ⌃Space basılı tutulursa.** Uygulama çökmez, "Mikrofon izni yok" uyarısı gösterir. Task 9'da test var.
3. **Onay beklerken backend çökerse.** `pendingApproval` temizlenir; kapsülde eski bir Onayla düğmesi kalmaz. Task 5'te test var.
4. **Bozuk veya yarım arşiv dosyası.** Liste o dosyayı atlar, uygulama açılır. Task 10'da test var.
5. **Oturum açılışında model daha yüklenirken (~20–40 sn).** Arayüz "Model başlatılıyor…" der, gönderme pasif kalır, hata yığılmaz. Task 5'te test var.

---

### Task 1: Freefall'da karar modeli hata verince Enter

**Files:**
- Modify: `vendor/freefall/src/freefall/safety/gate.py`. Bizim fail-closed yamamız şu satırların altında: `except Exception as exc:` / `backend = f"local (decider failed: …)"`. `return None, …, backend + " (fail-closed)"` dahil 4 satırı silin.
- Test: `vendor/freefall/tests/test_gate_focus_holds.py` (mevcut).

**Interfaces:** yok, davranış değişikliği. Karar modeli hata verince kapı Freefall'un özgün sözcük listesine düşer. Bu liste bizim Türkçe sözcüklerimizi zaten içeriyor (`src/freefall/decide/local.py`).

- [ ] **Step 1:** Mevcut testleri koşun ve düştüğünü görün.
  - Komut: `cd vendor/freefall && ~/AlterEgo/.venv/bin/python -m pytest -q tests/test_gate_focus_holds.py`
  - Beklenen: 2 FAILED (`test_return_in_a_compose_box_asks_in_a_send_task_when_the_decider_fails`, `test_return_in_a_search_field_runs_in_a_neutral_task_when_the_decider_fails`).
- [ ] **Step 2:** Fail-closed `return` bloğunu ve yorumunu silin.
- [ ] **Step 3:** Aynı komutu, ardından `tests/` altındaki `test_gate*` dosyalarının tamamını koşun.
  - Komut: `ls tests | grep '^test_gate' | sed 's|^|tests/|' | xargs ~/AlterEgo/.venv/bin/python -m pytest -q`
  - Beklenen: hepsi PASS.
- [ ] **Step 4:** Türkçe gönderme sözcüğüyle sorma davranışını sabitleyen bir test ekleyin.
  - Test adı: `test_turkce_gonder_dugmesi_karar_modeli_dusunce_sorar`, dosyası `tests/test_gate_focus_holds.py`.
  - Kurulum: aynı dosyadaki "compose box … send task" testinin yapısını kopyalayın. Görev metni `"Ali'ye e-posta gönder"`, düğme adı `"Gönder"`, karar modeli istisna atar.
  - Assert: kararın eylemi `"confirm"`.
  - Koşun; PASS beklenir. Düşerse `decide/local.py`'deki Türkçe listeye `gönder` ekleyin.
- [ ] **Step 5:** Commit (Freefall deposunda): `git -C vendor/freefall commit -am "Karar modeli hatasında özgün sözcük listesi (arama Enter'ı serbest, gönderme sorar)"`

### Task 2: Google sonuç sınıflandırması ve tek politika

**Files:**
- Modify: `alterego/mcp_istemci.py`. `"Google işlemi tamamlamadı"` satırında yeni `MCPBelirsiz(MCPRed)` atın; sınıfı `MCPRed`'in yanında tanımlayın.
- Modify: `alterego/araclar/google.py`. Bu değişiklikler `_canli` içinde yapılır:
  - `b.izin.kritik(...)` çağrısı `onay_gerekli=politika(ad, args)[0]` alır.
  - `yap()` içinde `except MCPBelirsiz` → `BelirsizSonuc`.
  - Genel `except Exception` → `_belirsiz_mi(exc)` doğruysa `BelirsizSonuc`, değilse `AracHatasi("Google'a ulaşılamadı; işlem yapılmadı.")`.
- Modify: `alterego/izin.py`, `kritik`. `belirsiz` ve `basladi` kilitleri yalnız `time.time() - son[1] < 86400` iken engeller.
- Test: `tests/test_birim.py`.

**Interfaces:**
- Produces: `mcp_istemci.MCPBelirsiz(MCPRed)`.
- `_canli(b, urun, ad, args)` dönüşü değişmez.

- [ ] **Step 1:** Testleri yazın. `_canli` için `google.istemci` sahte bir nesneyle değiştirilir (`monkeypatch.setattr(google, "istemci", lambda urun: Sahte())`). `Sahte.cagir(islem, veri, **k)`, `create_draft` için `{"id": "d1"}`, `get_draft` için alıcı ve gövdeli taslak döndürür. Bağlam: mevcut `Baglam(izin=Izin(SayanSorucu()), llm=None, mod="etkilesimli", dizin=IS)`. Sayan sorucu çağrıları sayar, `True` döner.
  - `test_canli_taslak_onaysiz`: `create_draft {"to":"a@b.co","subject":"s","body":"m"}` → sorucu 0 kez çağrılır, sonuçta `"d1"` var.
  - `test_canli_takvim_katilimcisiz_onaysiz`: `create_event` primary, katılımcı yok → 0 soru.
  - `test_canli_gonderme_onayli`: `send_message {"to":"a@b.co","body":"m"}` → 1 soru.
  - `test_canli_tamamlanmayan_yazma_belirsiz`: `Sahte.cagir`, `send_message` için `MCPBelirsiz` atar. Sonuç `durum == "belirsiz"`. Aynı çağrı ikinci kez yapılınca `durum == "durduruldu"`.
  - `test_canli_baglanti_kurulamazsa_tekrar_denenebilir`: ilk çağrı `httpx.ConnectError("x")` atar, ikincisi başarılı. İkinci çağrı çalışır ve `durduruldu` dönmez.
  - `test_belirsiz_kilit_24_saat_sonra_kalkar`: `Izin.kritik`'e, 90000 sn önceki zamanla bir `belirsiz` kayıt bırakılır (doğrudan `iz._yaz` ve `UPDATE zaman`). Ardından `kritik(...)` fonksiyonu çalıştırır.
- [ ] **Step 2:** Komut: `.venv/bin/python -m pytest -q tests/test_birim.py -k "canli or belirsiz_kilit"`. Beklenen: FAIL.
- [ ] **Step 3:** Yukarıdaki üç değişikliği uygulayın.
- [ ] **Step 4:** Aynı komut → PASS. Ardından `tests/test_birim.py` tamamı → PASS.
- [ ] **Step 5:** Commit: `git commit -am "Google: tek politika, belirsiz/kesin hata ayrımı, belirsiz kilidine 24 saat"`

### Task 3: Hafıza düzeltmeleri

**Files:**
- Modify: `alterego/araclar/cekirdek.py`.
  - `HATIRLA`'dan `bundan sonra|artık|her zaman` ve çıplak `remember` çıkar; `remember this` kalır.
  - `hafiza_kaydet` onayında başlık `f"Hafızaya kaydedilsin mi? [{kategori}] {konu}"`, ayrıntı `bilgi`nin tamamı ve ardından mevcut açıklama.
- Modify: `alterego/hafiza.py`.
  - `_ayristir`: `type: is_akisi` ise yalnız `is_akisi` gözlemini döndürür, `GOZLEM` satırlarını ayrıştırmaz.
  - Yazmalar (`kaydet`, `unut`, `guncelle`, `is_akisi_kaydet`) `kasa/.kilit` üzerinde `fcntl.flock(LOCK_EX)` içinde çalışır.
  - `ara()` ve `baglam()` başında `self._degistiyse_esitle()` çağrılır.
- Modify: `alterego/ajan.py`, `_is_akisi_ogren`. Kaydedilen `adimlar`, araç adlarının numaralı listesidir (`adimlar` değişkeni zaten bu). LLM'den yalnız `genel` ve `baslik` alınır.
- Test: `tests/test_birim.py`.

**Interfaces:** Produces `Hafiza._degistiyse_esitle() -> None`. Kasa dizinlerinin `st_mtime_ns` en büyüğü son eşitlemeden yeniyse `esitle()` çağırır.

- [ ] **Step 1:** Testler.
  - `test_artik_harici_okununca_sorar`: `b.ek = {"istek": "artık kahvemi şekersiz içiyorum", "harici_okundu": True}` → `hafiza_kaydet` sorucuyu 1 kez çağırır.
  - `test_hatirla_harici_okununca_sormaz`: `"bunu hatırla: …"` → 0 soru.
  - `test_hafiza_onayi_tum_metni_gosterir`: 380 karakterlik `bilgi` → sorucuya giden `ayrinti` bu metnin tamamını içerir.
  - `test_is_akisi_gozlem_satiri_ayristirilmaz`: `type: is_akisi` dosyasının gövdesinde `- [tercih] kahve şekersiz (2026-12-22)` var → `_ayristir` yalnız 1 gözlem döndürür, kategorisi `"is_akisi"`.
  - `test_iki_hafiza_birbirini_gorur`: aynı `tmp_path` kasasında `a = Hafiza(kasa=…, arkaplan=False)` ve `b = Hafiza(…)`. `a.kaydet("kahve","şekersiz","tercih")` sonrası `b.ara("kahve")` sonucu boş değil.
- [ ] **Step 2:** Komut `-k "artik_harici or hatirla_harici or tum_metni or is_akisi_gozlem or birbirini"` → FAIL.
- [ ] **Step 3:** Uygulayın.
- [ ] **Step 4:** Aynı komut → PASS. Tüm birim testleri → PASS.
- [ ] **Step 5:** Commit: `git commit -am "Hafıza: dar onaysız kayıt, tam onay metni, iş akışında yalnız araç adları, süreçler arası kilit ve eşitleme"`

### Task 4: stdio sağlamlığı, hassas bayrağı, Çince sızıntı

**Files:**
- Modify: `alterego/stdio.py`.
  - `baslat()` protokol için fd 0 ve 1'in kopyasını alır (`os.dup`), ardından `os.dup2(devnull, 0)` ve `os.dup2(2, 1)` yapar. Böylece alt süreçler protokol borularını miras almaz.
  - İşçi beklemesi `k.isci.join(timeout=15)`; ardından `k.ajan.bekle()`.
  - `_calis` `sonuc` olayına `hassas=bool(getattr(self.ajan, "ozel", False))` ekler.
  - `taslak` metni `cjk_temizle`'den geçer (koşul aşağıda).
- Modify: `alterego/ajan.py`.
  - Yeni fonksiyon `cjk_temizle(metin: str) -> str`.
  - `_calistir` istekte CJK yoksa son `yanit`ı ve akış parçalarını bu fonksiyondan geçirir.
- Test: `tests/test_birim.py`.

**Interfaces:**
- Produces: `ajan.cjk_temizle(metin: str) -> str`. Silinen aralıklar: `\u3040-\u30ff`, `\u3400-\u4dbf`, `\u4e00-\u9fff`, `\uac00-\ud7af`, `\uf900-\ufaff`.
- Produces: `sonuc` olayında `hassas: bool`.

- [ ] **Step 1:** Testler.
  - `test_cjk_temizle`: `cjk_temizle("Günde约 +%0,05") == "Günde +%0,05"`, ayrıca `cjk_temizle("İstanbul 15°C") == "İstanbul 15°C"`.
  - `test_stdio_sonuc_hassas`: `Kopru`, `kur_ajan` yerine sahte bir ajanla kurulur (`monkeypatch.setattr(stdio, "kur_ajan", …)`). Sahte ajanın `calistir`'i `{"durum":"tamam","yanit":"x"}` döndürür ve `ozel=True` ayarlar. Bir `sohbet` gönderilir, işçi beklenir. Çıktıdaki `sonuc` satırında `"hassas": true` var.
  - `test_stdio_alt_surec_protokol_borusunu_gormez`: alt süreçte `bin/alterego stdio` yerine `python -c "from alterego import stdio; …"` çalışır. Sahte ajan `subprocess.run(["/bin/echo","SIZINTI"])` yapar. Ana süreç stdout'unda `SIZINTI` geçmez, geçerli JSON satırları kalır.
- [ ] **Step 2:** Komut `-k "cjk or stdio_sonuc_hassas or protokol_borusu"` → FAIL.
- [ ] **Step 3:** Uygulayın.
- [ ] **Step 4:** Aynı komut → PASS. Tüm birim testleri → PASS.
- [ ] **Step 5:** Commit: `git commit -am "stdio: protokol boruları alt süreçlerden ayrıldı, hassas bayrağı, CJK sızıntı filtresi"`

### Task 5: Uygulama yaşam döngüsü ve model durumu

**Files:**
- Modify: `macos/Sources/AlterEgoApp/AlterEgoApp.swift`.
  - Bağlantı `AppLifecycleDelegate.applicationDidFinishLaunching` içinde kurulur, pencereden bağımsızdır.
  - `applicationShouldTerminate` → `.terminateLater`; `Task { await store.shutdown(); NSApp.reply(toApplicationShouldTerminate: true) }`.
  - Semafor kaldırılır.
  - `--arkaplan` argümanı varsa `WindowGroup` `.defaultLaunchBehavior(.suppressed)` alır.
- Modify: `macos/Sources/AlterEgoCore/SessionStore.swift`.
  - Taşıma beklenmedik biterse bir kez kendiliğinden `reconnect()`; ikinci bitişte `.disconnected`.
  - Bitişte `pendingApproval = nil`.
  - `public var modelState: ModelState` (`.hazir`, `.baslatiliyor`, `.kapali`). `canSendMessage`, `modelState == .hazir` ister.
  - `public func startModel() async`: `model_baslat` gönderir, `modelState = .baslatiliyor` yapar.
  - Pencere görünürken `refreshSystemStatus` 30 sn'de bir çağrılır (görünüm `.task` döngüsü).
- Modify: `macos/Sources/AlterEgoCore/StdioTransport.swift`. stderr'in son 200 satırı `~/.alterego/ui-backend.log` dosyasına yazılır (dosya 0600, yalnız son 200 satır tutulur).
- Modify: `macos/Sources/AlterEgoCore/StdioModels.swift`. Yeni komut `.modelBaslat(istek:)` (`"model_baslat"`).
- Modify: `alterego/stdio.py`, `_sistem_durumu`. Yeni alan `"omlx_surec": bool`: `pgrep -x omlx-server` başarılıysa `True`.
- Modify: `alterego/stdio.py`. `model_baslat`, `subprocess.Popen([str(ayar.V1/"bin/alterego"), "start"], stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True)` çalıştırır ve `{"tur":"model_baslat","istek":…}` ile yanıt verir.
- Modify: `macos/Resources/Info.plist`. `LSMultipleInstancesProhibited = true`.
- Modify: `macos/Sources/AlterEgoApp/WorkspaceView.swift` ve kenar çubuğu durum alanı.
  - Model kapalıyken: "Model kapalı" ve "Başlat" düğmesi.
  - Başlatılırken: "Model başlatılıyor…".
- Test: `macos/Tests/AlterEgoCoreTests/ProtocolAndStoreTests.swift` (mevcut `MockStdioTransport`).

**Interfaces:**
- Produces: `public enum ModelState: Sendable, Equatable { case hazir, baslatiliyor, kapali }`.
  - `omlx:true` → `.hazir`.
  - `omlx:false` ve `omlx_surec:true` → `.baslatiliyor`.
  - İkisi de `false` → `.kapali`.
- Produces: `SessionStore.modelState`, `SessionStore.startModel()`, `ClientCommand.modelBaslat(istek:)`.

- [ ] **Step 1:** Swift testleri.
  - `transportEndClearsPendingApproval`: onay olayı, ardından taşıma biter → `pendingApproval == nil`.
  - `autoReconnectsOnce`: ilk bitişte `connect` iki kez çağrılır (sayaç); ikinci bitişte `connectionState` `.disconnected`.
  - `modelOffDisablesSend`: `sistem_durumu omlx:false` → `canSendMessage == false`, `modelState == .kapali`.
  - `modelLoadingShowsStarting`: `omlx:false, omlx_surec:true` → `modelState == .baslatiliyor`, `canSendMessage == false`.
  - `startModelSetsStarting`: `startModel()` → gönderilen komut `model_baslat`, `modelState == .baslatiliyor`. Ardından `omlx:true` → `.hazir`.
- [ ] **Step 2:** Komut: `macos/scripts/test.sh`. Beklenen: yeni testler FAIL.
- [ ] **Step 3:** Uygulayın (Python `model_baslat` dahil).
- [ ] **Step 4:** `macos/scripts/test.sh` → PASS. Sonra:
  - `macos/scripts/build-app.sh` ile derleyin;
  - uygulamayı `open macos/build/AlterEgo.app` ile açın;
  - `osascript -e 'tell application id "tr.alterego.app" to quit'` ile kapatın.
  - Beklenen: kapanma < 1,5 sn ve `pgrep -f "alterego.*stdio"` boş.
- [ ] **Step 5:** Commit: `git commit -am "Arayüz: açılışta bağlantı, hızlı kapanış, tek sefer yeniden bağlanma, model durumu ve başlatma"`

### Task 6: Her an hazır olma (kurulum)

**Files:**
- Modify: `bin/alterego-ui`. Yeni seçenekler `--kur` ve `--kaldir`.
  - `--kur` şu sırayla çalışır:
    1. `macos/scripts/build-app.sh`;
    2. `rsync -a --delete macos/build/AlterEgo.app ~/Applications/`;
    3. iki plist yazar;
    4. `launchctl bootout` (varsa) ve `launchctl bootstrap gui/$UID` çalıştırır.
  - `--kaldir` iki ajanı `bootout` eder ve plist'leri siler. `~/Applications/AlterEgo.app` kalır.
- **İki plist:**
  - `~/Library/LaunchAgents/tr.alterego.model.plist`: `ProgramArguments=[<V1>/bin/alterego, start]`, `RunAtLoad=true`. `<V1>` kurulum anında `.venv/bin/python -c "from alterego import ayar; print(ayar.V1)"` ile okunur.
  - `~/Library/LaunchAgents/tr.alterego.ui.plist`: `ProgramArguments=[/usr/bin/open, -g, -a, ~/Applications/AlterEgo.app, --args, --arkaplan]`, `RunAtLoad=true`.
- Modify: `alterego/__main__.py` (`durum`). Yeni satır "Otomatik başlatma":
  - ✓, iki plist de var ve model plist'indeki yol mevcutsa.
  - Aksi hâlde `alterego-ui --kur` önerisi.
- Modify: `bin/alterego-ui`'deki `export ALTEREGO_BIN` satırı silinir; `open` bunu uygulamaya geçirmez, uygulama zaten `~/AlterEgo/bin/alterego` yoluna düşüyor.

**Interfaces:** Consumes Task 5'in `--arkaplan` davranışı.

- [ ] **Step 1:** `bin/alterego-ui --kur` çalıştırın.
- [ ] **Step 2:** Doğrulayın:
  - `launchctl print gui/$UID/tr.alterego.model | grep -q "state"`;
  - `launchctl print gui/$UID/tr.alterego.ui | grep -q "state"`;
  - `ls ~/Applications/AlterEgo.app`;
  - `bin/alterego durum` çıktısında "Otomatik başlatma" ✓.
- [ ] **Step 3:** Yeniden başlatmanın yerine: önce `pkill -x AlterEgo`, ardından `launchctl kickstart gui/$UID/tr.alterego.ui`.
  - Beklenen: 10 sn içinde `pgrep -x AlterEgo` dolu, ama pencere açılmaz. Kontrol: `osascript -e 'tell application "System Events" to count windows of process "AlterEgo"'` → 0.
  - Menü çubuğu simgesi var.
- [ ] **Step 4:** `bin/alterego-ui --kaldir`, sonra `--kur` → ikisi de hatasız. Tekrar kurulum aynı sonucu verir.
- [ ] **Step 5:** Commit: `git commit -am "Otomatik başlatma: model ve arayüz LaunchAgent'ları, alterego-ui --kur/--kaldir"`

### Task 7: ⌃Space komut çubuğu ve Markdown

**Files:**
- Create: `macos/Sources/AlterEgoCore/HoldDetector.swift`. Saf mantık: kısa basış ya da basılı tutma.
- Create: `macos/Sources/AlterEgoCore/MarkdownBlocks.swift`. Blok ayrıştırıcı.
- Create: `macos/Sources/AlterEgoApp/GlobalHotKey.swift`. Carbon `RegisterEventHotKey` (⌃Space: `kVK_Space`, `controlKey`), basma ve bırakma olayları.
- Create: `macos/Sources/AlterEgoApp/CommandBarPanel.swift`. `NSPanel` alt sınıfı (`canBecomeKey = true`, kenarlıksız, ~640 pt, ekranın üst üçte birinde ortalı) ve SwiftUI `CommandBarView`:
  - tek satır giriş;
  - son turun akan yanıtı, en fazla 8 satır, `MarkdownText`;
  - araç adımları;
  - "Pencerede aç ⌘O".
  - Esc veya `resignKey` paneli kapatır.
- Create: `macos/Sources/AlterEgoApp/MarkdownText.swift`. `MarkdownBlocks` → SwiftUI.
  - Satır içi biçimler: `AttributedString(markdown:options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))`.
  - Kod bloğu eş aralıklı, kopyala düğmeli.
- Modify: `ChatPaneView.swift`. Yanıt ve taslak `Text(...)` yerine `MarkdownText`.
- Modify: `AlterEgoApp.swift`. Delegate, `GlobalHotKey` ve `CommandBarPanel`'i kurar.
- Test: `macos/Tests/AlterEgoCoreTests/JarvisLogicTests.swift` (yeni).

**Interfaces:**
- Produces: `public enum HotKeyGesture: Equatable { case tap, holdBegan, holdEnded }`.
- Produces: `public struct HoldDetector { public init(threshold: TimeInterval = 0.3); public mutating func press(at: TimeInterval); public mutating func tick(at: TimeInterval) -> HotKeyGesture?; public mutating func release(at: TimeInterval) -> HotKeyGesture }`.
  - `tick` eşik aşılınca bir kez `.holdBegan` döndürür.
  - `release`, tutma başladıysa `.holdEnded`, başlamadıysa `.tap` döndürür.
- Produces: `public enum MarkdownBlock: Equatable { case heading(Int, String), paragraph(String), bullets([String]), numbered([String]), code(String) }` ve `public enum MarkdownBlocks { public static func parse(_ s: String) -> [MarkdownBlock]; public static func plainText(_ s: String) -> String }`.
  - `plainText`, `**`, `` ` ``, `#` ve liste işaretlerini atar.
- Produces (App): `final class CommandBarController { func toggle(); func show(); func hide(); var isVisible: Bool { get } }`.

- [ ] **Step 1:** Testler.
  - `tapUnderThreshold`: `press(0)`, `release(0.2)` → `.tap`.
  - `holdBeganOnce`: `press(0)`, `tick(0.31)` → `.holdBegan`, `tick(0.5)` → `nil`, `release(1.0)` → `.holdEnded`.
  - `parsesListsAndCode`: `"**Hava:** iyi\n- a\n- b\n```\nx=1\n```"` → `[.paragraph("**Hava:** iyi"), .bullets(["a","b"]), .code("x=1")]`.
  - `plainTextStripsMarkup`: `plainText("**Dolar/TL: ~51** `x`")` == `"Dolar/TL: ~51 x"`.
- [ ] **Step 2:** `macos/scripts/test.sh` → FAIL.
- [ ] **Step 3:** Uygulayın.
- [ ] **Step 4:** `macos/scripts/test.sh` → PASS. Derleyip açın ve elle kontrol edin:
  - başka bir uygulama öndeyken ⌃Space → çubuk açılır, imleç giriş satırında;
  - Esc → kapanır, odak önceki uygulamaya döner;
  - "Merhaba" gönderin → kalın yazı biçimli görünür, `**` görünmez.
- [ ] **Step 5:** Commit: `git commit -am "⌃Space komut çubuğu ve Markdown yanıtlar"`

### Task 8: Kapsül, onay kartı, bildirim, Freefall dışlama ve göstergesi

**Files:**
- Create: `macos/Sources/AlterEgoCore/CapsuleLogic.swift`. Görünürlük kuralı ve onay geri sayımı.
- Create: `macos/Sources/AlterEgoApp/ApprovalCard.swift`. Ortak onay görünümü:
  - başlık;
  - tam `ayrinti`, kaydırılabilir;
  - geri sayım;
  - Onayla ve Vazgeç. Onayla, içerik sonuna kadar görüldüğünde etkin olur; içerik sığıyorsa baştan etkindir.
  - Süre dolunca "Süre doldu" yazar, düğmeler pasifleşir.
  - `ApprovalSheetView` bu kartı kullanacak biçimde sadeleşir.
- Create: `macos/Sources/AlterEgoApp/CapsulePanel.swift`.
  - `NSPanel`: `.nonactivatingPanel`, `level = .statusBar`, `collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]`.
  - Konum: sağ üst, menü çubuğunun 8 pt altı.
  - Kompakt mod: "adım metni · Durdur", ~360×44.
  - Onay modu: `ApprovalCard`, ~420×320.
- Modify: `AlterEgoApp.swift`.
  - Kapsül denetleyicisi, `SessionStore` değişimlerini `CapsuleLogic.mode(...)` ile izler.
  - `UNUserNotificationCenter` kullanılır; izin ilk onayda istenir.
  - Uygulama etkin değilken onay gelince "Onay bekleniyor: <başlık>" bildirimi gider. Bildirime tıklamak kapsülü `orderFrontRegardless` ile öne getirir.
- Modify: `macos/Sources/AlterEgoApp/CommandBarPanel.swift`. Bekleyen onay varsa çubuk `ApprovalCard`'ı gösterir.
- Modify: `vendor/freefall/app/Sources/FreefallClient/Capture.swift`, `displayFilter`.
  - `own` listesine `bundleIdentifier == "tr.alterego.app"` olan uygulamalar eklenir.
  - `.excludeWindows` dalında bu uygulamanın pencereleri de dışlanır.
  - İstemciyi yeniden derleyin: `cd vendor/freefall/app && swift build`. `ayar.FREEFALL_CLIENT` debug ikilisini kullanıyor.
- Modify: `alterego/araclar/bilgisayar.py`.
  - İstemci argümanları yeni bir fonksiyonda üretilir: `_istemci_args(port, uygulama, surus) -> list[str]`.
  - Üç modda da `--overlay` eklenir.
- Test: `JarvisLogicTests.swift` ve `tests/test_birim.py`.

**Interfaces:**
- Produces: `public enum CapsuleMode: Equatable { case hidden, compact, approval }`.
- Produces: `public enum CapsuleLogic { public static func mode(isBusy: Bool, hasApproval: Bool, mainWindowKey: Bool, commandBarVisible: Bool) -> CapsuleMode }`. Kural:
  - ana pencere `key` ya da komut çubuğu görünürse → `.hidden`;
  - değilse onay varsa → `.approval`;
  - değilse meşgulse → `.compact`;
  - değilse → `.hidden`.
- Produces: `public struct ApprovalCountdown { public init(receivedAt: Date, seconds: Int = 120); public func remaining(at: Date) -> Int; public func expired(at: Date) -> Bool }`.
- Produces (Python): `bilgisayar._istemci_args(port: int, uygulama: str | None, surus: bool) -> list[str]`.

- [ ] **Step 1:** Testler.
  - `capsuleRules`: dört kural, artı `hasApproval && commandBarVisible` → `.hidden` (onay çubukta gösterilir).
  - `countdown`: `receivedAt = t`, `remaining(t+30) == 90`, `expired(t+120) == true`.
  - Python `test_istemci_args_overlay`: üç modda da `"--overlay" in args`. Sürüş+uygulama modunda `--target-app` ve `--interrupt-on-input yes` korunur.
- [ ] **Step 2:** `macos/scripts/test.sh` ve `pytest -k istemci_args` → FAIL.
- [ ] **Step 3:** Uygulayın. Freefall yamasını `vendor/freefall` deposunda ayrı commit'leyin.
- [ ] **Step 4:** Testler PASS. Elle doğrulama:
  - Uygulama penceresi arkadayken terminalden stdio'ya `dosya_sil` onayı isteyen bir görev verin (izole `~/AlterEgoTest` dosyası).
    - Kapsül sağ üstte onay modunda açılır.
    - Bildirim gelir.
    - Vazgeç → dosya yerinde.
  - Tam ekran bir uygulama Space'inde aynısını yapın → kapsül görünür.
  - Freefall ile Hesap Makinesi görevinde (`bilgisayar`) ekranda Freefall göstergesi görünür. Kapsül modele görünmez: istemci günlüğünde `capture` satırında bundle hariç tutulur, ya da görev başarıyla biter.
- [ ] **Step 5:** Commit: `git commit -am "Kapsül: her Space'te görev durumu ve onay kartı, bildirim, Freefall göstergesi"`

### Task 9: Ses (bas-konuş ve sesli yanıt)

**Files:**
- Modify: `alterego/stdio.py`. Yan kanal: `ses` ve `bugun` (Task 10) mesajları görev sürerken de kabul edilir.
  - `al()` içinde `self.istek` kontrolünden **önce** ele alınır.
  - `threading.Thread(daemon=True)` ile çalışır; okuyucu iş parçacığı kilidi tutarak beklemez.
  - `ses`: `dosya`, `ayar.EV/"tmp"` altında ve adı `ses-*.wav` olmalı, yoksa `hata kod="ses_yolu"`.
  - `medya.transkript(Path)` çağrılır, dosya `finally` içinde silinir.
  - Yanıt: `{"tur":"ses_metin","istek":id,"metin":…}`. Hata olursa `hata kod="ses_hatasi"`.
- Create: `macos/Sources/AlterEgoCore/WAVWriter.swift`. `public enum WAVWriter { public static func header(sampleRate: Int, channels: Int, bitsPerSample: Int, dataBytes: Int) -> Data }`.
- Create: `macos/Sources/AlterEgoApp/VoiceRecorder.swift`.
  - `AVAudioEngine` girdisi `AVAudioConverter` ile 16 kHz mono Int16'ya çevrilir.
  - `start() throws` ve `stop() -> URL?`. 0,4 sn'den kısa kayıtlar atılır.
  - İzin yoksa `VoiceError.permissionDenied` atar.
- Create: `macos/Sources/AlterEgoApp/Speaker.swift`.
  - `AVSpeechSynthesizer`, ses `AVSpeechSynthesisVoice(language: "tr-TR")`.
  - `speak(markdown:)`: `MarkdownBlocks.plainText` ile ilk 300 karakteri okur. `stop()`.
  - Ayar: `UserDefaults` anahtarı `"sesliYanit"`, varsayılan `false`.
- Modify: `StdioModels.swift`.
  - Komut `.ses(istek:dosya:)`.
  - Olay `.sesMetin(istek:metin:)`.
- Modify: `SessionStore.swift`. `public func submitVoice(fileURL: URL) async`. `ses_metin` gelince:
  - `canSendMessage` ise `sendMessage(metin)`;
  - değilse `voiceDraft = metin` ve `statusNotice` "Görev sürüyor" ya da "Model kapalı".
- Modify: `AlterEgoApp.swift`.
  - `HoldDetector`'dan `.holdBegan` gelince komut çubuğu açılır, dalga göstergesi görünür, kayıt başlar.
  - `.holdEnded` gelince kayıt biter ve `submitVoice` çağrılır.
  - Her ⌃Space basışında `Speaker.stop()`.
  - Menü çubuğuna "Sesli yanıt" aç/kapa eklenir.
  - `sonuc` gelince ayar açıksa yanıt okunur.
- Modify: `macos/Resources/Info.plist`. `NSMicrophoneUsageDescription` = "Bas-konuş komutlarını yerel olarak yazıya dökmek için."
- Test: Python ve Swift.

**Interfaces:**
- Produces: `ClientCommand.ses(istek: String, dosya: String)`.
- Produces: `ServerEvent.sesMetin(istek: String, metin: String)`.
- Produces: `SessionStore.submitVoice(fileURL:)`, `SessionStore.voiceDraft: String?` ve `SessionStore.recordingFailed(_ error: Error)`. Sonuncusu `statusNotice` alanını izin hatasında `"Mikrofon izni yok"`, diğer hatalarda `"Ses kaydı başlatılamadı"` yapar.

- [ ] **Step 1:** Testler.
  - `test_stdio_ses_gorev_surerken_calisir`: `medya.transkript` sahte (`"merhaba"`). `Kopru.istek` dolu (meşgul). `ses` mesajı → `ses_metin` olayında `"merhaba"` var ve dosya silinmiş.
  - `test_stdio_ses_disaridaki_dosyayi_reddeder`: `/tmp/x.wav` → `hata kod="ses_yolu"`, `transkript` çağrılmaz.
  - Swift `wavHeader`: 44 bayt, `"RIFF"` ve `"WAVE"`, `sampleRate` alanı 16000 (little-endian, ofset 24).
  - Swift `voiceWhileBusyGoesToDraft`: meşgul store'a `ses_metin` → `voiceDraft == metin`, `sohbet` gönderilmez.
  - Swift `micPermissionDeniedShowsNotice`: `submitVoice` yerine kayıt başlatma hatası `statusNotice = "Mikrofon izni yok"` olur. Mantık store'da `recordingFailed(_:)` ile test edilir.
- [ ] **Step 2:** Testler FAIL.
- [ ] **Step 3:** Uygulayın.
- [ ] **Step 4:** Testler PASS. Elle doğrulama:
  - ⌃Space'i 1 sn basılı tutup "saat kaç" deyin → metin gönderilir, yanıt gelir.
  - "Sesli yanıt" açıkken yanıt Yelda ile okunur.
  - ⌃Space'e basmak sesi keser.
- [ ] **Step 5:** Commit: `git commit -am "Bas-konuş (yerel Whisper) ve Türkçe sesli yanıt"`

### Task 10: Sohbet geçmişi ve "Bugün"

**Files:**
- Create: `alterego/bugun.py`. `def bugun_ozeti() -> dict`, LLM kullanmaz. Üç bölüm döner, her biri `{"durum": "tamam"|"hata"|"kapali", ...}`:
  - `takvim`: `etkinlikler: [{"saat","baslik","yer"}]`. Bugünkü etkinlikler, `google.istemci("takvim").cagir(...)` ile.
  - `posta`: `sayi`, `ilk: [{"gonderen","konu"}]` (en fazla 3). Sorgu `is:unread is:important newer_than:2d`.
  - `hatirlatici`: `ogeler: [{"baslik","tarih"}]`. Bugün ve süresi geçmiş olanlar; `mac.py`'deki AppleScript betiği yeniden kullanılır.
  - Google bağlı değilse takvim ve posta `{"durum":"kapali"}`.
  - Her bölüm kendi `try`'ı içinde çalışır.
  - Araç ve argüman adları için `google.araclar()` şemalarına bakın.
- Modify: `alterego/stdio.py`.
  - `bugun`: yan kanal (Task 9'daki gibi) → `{"tur":"bugun","istek":id, **bugun_ozeti()}`.
  - `gecmis_yukle`: yalnız boştayken çalışır. `turlar` en fazla 12 `{"kullanici":str,"asistan":str}` (her biri ≤16000) kabul eder. `self.ajan.gecmis` role biçiminde kurulur, `ozel_gecmis=False`. Yanıt `{"tur":"gecmis_yuklendi","istek":id,"adet":n}`.
- Create: `macos/Sources/AlterEgoCore/ConversationArchive.swift`.
- Create: `macos/Sources/AlterEgoApp/TodayView.swift`.
  - Üç bölüm; her birinde hata veya "Google bağlı değil" durumu ayrı gösterilir.
  - Satıra tıklamak isteği giriş kutusuna yazar (ör. `"\(konu) mailine yanıt taslağı hazırla"`).
  - "Günümü özetle" şu isteği gönderir: `"Bugünkü takvimimi, önemli maillerimi ve hatırlatıcılarımı kısaca özetle."`
  - Görünürken açılışta ve 10 dk'da bir yenilenir.
- Modify: `AlterEgoApp.swift` / `WorkspaceView.swift`.
  - Kenar çubuğu: Bugün (varsayılan), Sohbetler (arşiv listesi, yeniden eskiye), Hafıza.
  - "Geçmişi temizle" onay diyaloğuyla `deleteAll()` çağırır.
  - "Örnek istekler" kaldırılır.
- Modify: `SessionStore.swift`.
  - `currentConversationID`; her `sonuc`ta arşive kaydedilir.
  - `openConversation(id:)` `yeni` ve `gecmis_yukle` gönderir (son 12 hassas olmayan tur) ve turları gösterir.
  - Açılışta `purge` çağrılır.
- Modify: `StdioModels.swift`.
  - Komutlar `.bugun(istek:)` ve `.gecmisYukle(istek:turlar:)`.
  - Olaylar `.bugun(istek:ozet:)` ve `.gecmisYuklendi(istek:adet:)`.
  - `sonuc` olayına `hassas: Bool` (yoksa `false`).

**Interfaces:**
- Produces: `public struct StoredTurn: Codable, Equatable { public var prompt: String; public var answer: String; public var hassas: Bool; public var date: Date }`.
- Produces: `public struct StoredConversation: Codable, Identifiable { public var id: UUID; public var title: String; public var updatedAt: Date; public var turns: [StoredTurn] }`.
- Produces: `public final class ConversationArchive { public init(directory: URL); public func save(_ c: StoredConversation) throws; public func list() -> [StoredConversation]; public func load(id: UUID) -> StoredConversation?; public func purge(olderThan days: Int = 30, now: Date = .now); public func deleteAll() }`.
  - `save`, hassas turun `prompt` ve `answer` alanlarını `"(hassas tur saklanmadı)"` yazar.
  - Dosya izni 0600.
  - Başlık, ilk hassas olmayan istemin ilk 60 karakteri; yoksa `"Sohbet"`.
- Produces: `bugun.bugun_ozeti() -> dict`.

- [ ] **Step 1:** Testler.
  - `test_bugun_google_kapali`: `google.bagli_mi` → `False`, hatırlatıcı fonksiyonu sahte → takvim/posta `durum=="kapali"`, `hatirlatici.durum=="tamam"`.
  - `test_bugun_bolum_hatasi_digerlerini_bozmaz`: takvim çağrısı istisna atar → `takvim.durum=="hata"`, posta `"tamam"`.
  - `test_stdio_gecmis_yukle`: 2 tur → `ajan.gecmis` 4 öğe; 13 tur → `hata`; meşgulken → `hata kod="mesgul_veya_gecersiz_kimlik"`.
  - Swift `archiveRedactsSensitive`: hassas tur kaydedilir → dosya içeriğinde istem metni geçmez, `"(hassas tur saklanmadı)"` geçer, izin 0600.
  - `archivePurges30Days`: 31 günlük sohbet silinir, 29 günlük kalır.
  - `archiveSkipsCorruptFile`: dizinde bozuk bir JSON var → `list()` diğerlerini döndürür, çökmez.
  - `openConversationSendsLast12NonSensitive`: 15 tur, 2'si hassas → `gecmis_yukle` 12 tur içerir, hiçbiri hassas değil.
- [ ] **Step 2:** Testler FAIL.
- [ ] **Step 3:** Uygulayın.
- [ ] **Step 4:** Testler PASS. Elle doğrulama:
  - Uygulama açılınca Bugün ekranı dolar (gerçek hesap, yalnız okuma).
  - Bir sohbet yapın, uygulamayı kapatıp açın → sohbet listede; açınca "az önce ne konuştuk" sorusuna bağlamlı yanıt gelir.
- [ ] **Step 5:** Commit: `git commit -am "Kalıcı sohbet geçmişi ve Bugün ekranı"`

### Task 11: Belgeler ve son doğrulama

**Files:**
- Modify: `KULLANIM.md`. En başa kısa bir "Arayüz" bölümü:
  - ⌃Space;
  - basılı tutup konuşma;
  - kapsül ve onay;
  - Bugün;
  - sohbet geçmişi ve temizleme;
  - `alterego-ui --kur/--kaldir`.
  - UI_* ve MVP.md'den hâlâ geçerli olan kısa bilgiler buraya taşınır.
- Delete: `UI_DESIGN.md`, `UI_ARCHITECTURE.md`, `UI_TEST_REPORT.md`, `MVP.md`.
- Modify: `macos/Tests/AlterEgoCoreTests/LiveMacVerificationTests.swift`. Sabit `AlterEgo` yolu yerine `~/AlterEgo/bin/alterego`.

- [ ] **Step 1:** Komut: `.venv/bin/python -m pytest -q tests/test_birim.py` ve `macos/scripts/test.sh`. Beklenen: hepsi PASS.
- [ ] **Step 2:** Komut: `bin/gece-testi 1`. Beklenen: uçtan uca ≥ önceki başarı oranı (41/43). Gerilemeler düzeltilir.
- [ ] **Step 3:** `bin/alterego-ui --kur` (son sürümü kurar) ve `bin/alterego durum` → hepsi ✓.
- [ ] **Step 4:** Commit: `git commit -am "Belgeler tek KULLANIM.md'de; son doğrulama"`. `main`'e birleştirme için kullanıcıya sorun.
