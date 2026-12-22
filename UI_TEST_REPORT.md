# Yerel Ajan V3 — Native macOS 26 UI Doğrulama Raporu (`UI_TEST_REPORT.md`)

**Tarih:** 22 Aralık 2026  
**Ortam:** macOS 26.7 (Tahoe, Build `25G229`, Apple Silicon `arm64`), Apple Swift `6.3.3` (`arm64-apple-macosx26.0`), Command Line Tools SDK `26.5` (tam Xcode kurulu değil), yerel `oMLX` (`127.0.0.1:18588`, `Qwen4-35B-A3B-oQ4h-mtp`).  
**Güvenlik sınırı:** Tüm canlı testler izole `YERELAJAN_EV` / `YERELAJAN_CALISMA` dizinlerinde (`~/YerelAjanTest/ui-jarvis-20261222/`) çalıştırıldı. Gerçek Gmail/Takvim hesabına hiçbir yazma, gönderme, davet veya silme yapılmadı; kişisel `~/.yerelajan` kasasına dokunulmadı.

---

## 1. Birim ve Mock Testleri (Deterministik, Model Gerektirmez)

| Test Paketi | Komut | Sonuç | Not |
|---|---|---|---|
| V3 Python birim testleri (mevcut 186 + 3 yeni `stdio`/`hafiza` testi) | `.venv/bin/python -I -m pytest -p no:cacheprovider tests/test_birim.py -q` | **189 / 189 geçti** (`14.54 sn`) | Yeni testler: `test_stdio_istek_kimligi_ve_hafiza_islemleri`, `test_stdio_uzun_ve_bozuk_satir_cokmez`, `test_stdio_freefall_kullanici_devraldi_durumu`. |
| Swift `YerelAjanCoreTests` (protokol, framer, durum makinesi, yarış testleri) | `macos/scripts/test.sh` | **10 / 10 birim testi geçti** (`0.093 sn`) | UTF-8 parçalı satırlar, >256 KB aşırı boyutlu satır reddi, eksik `istek`/`soru` kimliği reddi, `(durum, kanit, ekran_sonucu)` eşlemesi (`tamam+eksik → Doğrulanamadı`), hızlı çift gönderim kilidi, tek kullanımlık onay & üst üste onay reddi, iptal sonrası gecikmiş taslak düşürme, aktif görevde yeni sohbet + sonraki oturum akışı, Freefall `kullanici_devraldi`, beklenmeyen EOF ve yeniden bağlanma. |
| Freefall Python güvenlik ve protokol testleri (`vendor/freefall`, değiştirilmedi) | `.venv/bin/python -m pytest -p no:cacheprovider vendor/freefall/tests/test_gate_*.py vendor/freefall/tests/test_commands.py vendor/freefall/tests/test_local_decider*.py vendor/freefall/tests/test_protocol_spec.py -q` | **728+ geçti, 2 mevcut başarısız** (`3 dk 8 sn`) | Başarısız olan 2 test dokunulmayan `vendor/freefall/tests/test_gate_focus_holds.py` dosyasındaki `test_return_in_a_compose_box_asks_in_a_send_task_when_the_decider_fails` ve `test_return_in_a_search_field_runs_in_a_neutral_task_when_the_decider_fails` vakalarıdır (önceki V3 güvenlik sıkılaştırmasından kalan bilinen fark, UI değişikliğinden bağımsız). |

---

## 2. Gerçek Mac Canlı Gözlemleri (Gerçek `bin/ajan stdio` + Yerel `Qwen4` + `YerelAjan.app`)

Önceden yazılı beklenen davranışlar `~/YerelAjanTest/ui-jarvis-20261222/test-plani.md` içinde kayıtlıdır. Aşağıdaki gözlemler gerçek `SubprocessStdioTransport` + `SessionStore` + gerçek `bin/ajan stdio` ve açılmış `YerelAjan.app` penceresi üzerinden alınmıştır:

| # | Senaryo | Beklenen | Gerçek Mac Gözlemi | Durum |
|---|---|---|---|---|
| 1 | Türkçe + İngilizce mesaj ve streaming yanıt | `basladi` → canlı `taslak` parçaları → `sonuc` (`yanit`), `Yanıtlandı` | Türkçe: `draftObserved=true`, `status=Yanıtlandı`, yanıt 32 karakter (`Ankara`). İngilizce: `status=Yanıtlandı`, yanıt 74 karakter. | **Geçti** |
| 2 | Basit görev bitişi, boş oturum ve yeni sohbet | Boş başlangıç → `dosya_yaz` (`Tamamlandı · Doğrulandı`) → `yeni` sonrası boş oturum | `merhaba.txt` izole klasörde oluştu ve içeriği doğrulandı (`kanit=dogrulandi`, `status=Tamamlandı · Doğrulandı`). `startNewSession()` sonrası `turns.isEmpty == true`. | **Geçti** |
| 3A | Onay isteği, ret, eski kimlik reddi, onay sonrası gerçek bitiş (yerel `dosya_sil`) | Ret sonrası dosya durur (`Onay verilmedi`), eski `soru` reddedilir; ikinci istekte onay ile dosya Çöp'e gider (`Tamamlandı · Doğrulandı`) | İlk `onay` başlığı `Çöp'e taşı: .../sil-deneme.txt` ve ayrıntısı eksiksiz geldi. `Vazgeç` → `status=Onay verilmedi`, dosya yerinde kaldı, eski `soru` tekrar yanıtı `false` döndü. İkinci `onay` yeni `soru` ile geldi, `Onayla` → `status=Tamamlandı · Doğrulandı`, dosya silindi. | **Geçti** |
| 3B | Google yazma onay kapısı (yerel sahte MCP `127.0.0.1`, gerçek hesaba yazma yok) | `send_message` yerel onay kapısında durur, alıcı görünür, ret sonrası sahte sunucuda çağrı olmaz | `onay_count=1`, `has_recipient=True` (`ali@example.com`), `durum=reddedildi`, `mock_calls=[]` (`send_message` çalışmadı). | **Geçti** |
| 4 | Uzun akış iptali ve gecikmiş parça koruması | İlk `taslak` parçaları gelince `iptal(istek)` → `oMLX` akışı durur, `İptal edildi`, gecikmiş parça sohbeti değiştirmez | İptal `0.06 sn` içinde `status=İptal edildi` ile kapandı; `draftText` boş kaldı ve 1 sn ek beklemede hiçbir gecikmiş parça sohbeti değiştirmedi. | **Geçti** |
| 5 | Freefall ekran göstergesi ve iptal | `bilgisayar` aracı başlayınca `Ekran kontrolü etkin` göstergesi açılır ve `Durdur` iptal eder | `SCENARIO_5_TRIGGERED=true`, `sawActiveIndicator=true` (`state=active(app: "Calculator", readOnly: true, driveMode: false)`), `Durdur` → `stopped=true`, `status=İptal edildi` (`2.75 sn`). `kullanici_devraldi` durum geçişi ayrıca hem Python `stdio` hem Swift `SessionStore` birim testlerinde doğrulandı. | **Geçti** |
| 6 | Kalıcı hafıza sorgusu, sonuç yok hali, güncelleme ve geçmişe alma | Kayıtlı tercih bulunur, olmayan terim boş döner, `Düzenle` günceller, `Geçmişe Al` aktiften çıkarıp geçmişte gösterir | Arama `count=1`; olmayan sorgu (`ZumrutOlgu999Benzersiz`) `count=0`; `updateMemory` `ok=true`; `retireMemory` `ok=true`; `includeRetired=true` ile geçmiş kaydı doğrulandı (`ok=true`). | **Geçti** |
| 7 | Backend kapanması, yeniden bağlanma ve UI toparlanması | `ajan stdio` `SIGTERM` → çökmeden `Bağlantı kesildi` → `Yeniden Bağlan` → yeni PID + normal sohbet | `oldPID=366` sonlandırıldı → `DISCONNECT ok=true` → `reconnect()` sonrası `newPID=416` (`Hazır`) → takip mesajı `status=Yanıtlandı`. | **Geçti** |
| 8 | Light/Dark görünüm, AX/VoiceOver etiketleri, klavye ve temiz kapanış | `YerelAjan.app` Light ve Dark modda açılır, çocuk `ajan stdio` bağlanır, AX öğeleri okunur, kapanışta yetim süreç kalmaz | Light (`app-light-final.png`, `596 KB`) ve Dark (`app-dark-final.png`, `542 KB`) gerçek pencere görüntüleri alınıp incelendi. `AXWindow ("Yerel Ajan")`, `SidebarNavigationSplitView`, `AXTextField (id=chat-composer-input, desc="Mesaj giriş alanı")`, `AXButton (id=composer-send-button, desc="Gönder")`, `AXButton (id=toolbar-new-chat-button, desc="Yeni Sohbet")`, `AXGroup ("Sistem bağlantısı")` canlı AX ağacında doğrulandı. `SIGTERM` sonrası `AFTER_QUIT_APP_ALIVE=no`, `AFTER_QUIT_CHILD_ALIVE=none`. | **Geçti** |

### Canlı Testte Yakalanan ve Giderilen Gerçek Hata
İlk canlı turda (`live-scenarios.log`), `Yeni Sohbet` (`startNewSession`) sonrası `sessionEpoch` artarken `listenerTask` bağlantı anındaki eski epoch değerini taşıdığı için sonraki turlardaki `taslak` ve `sonuc` olayları eleniyordu. `SessionStore` içinde epoch takibi istek başına (`requestEpochs`) taşındı, birim testi eklendi ve sonraki canlı turda tüm senaryolar `16.25 sn` içinde eksiksiz geçti.

---

## 3. Bilinçli Olarak Doğrulanmayan / Kapsam Dışı Özellikler

- **Canlı Gmail gönderimi, çöp taşıma ve canlı Takvim oluşturma/davet/silme:** Kullanıcı hesabında dış yan etki oluşturmamak için canlı Google yazmaları bilinçli olarak çalıştırılmadı; onay kapısı yerel sahte Google MCP sunucusu (`127.0.0.1`) ve yerel `dosya_sil` onay akışı ile doğrulandı.
- **Gerçek kullanıcı fare/klavye hareketiyle canlı Freefall `kullanici_devraldi` kesintisi:** Otomatik test sırasında masaüstü imlecini ele geçirmemek için canlı Freefall testi salt okunur arka plan gözlem + `Durdur` iptali ile doğrulandı; `kullanici_devraldi` olay zinciri (`ajan.py` → `stdio.py` → `SessionStore` → `WorkspaceView`) deterministik birim testleriyle doğrulandı.
- **Çoklu fiziksel monitör ve canlı ekran okuyucu (VoiceOver sesi):** Tek ekranlı Mac üzerinde AX hiyerarşisi, erişilebilirlik etiketleri/tanımlayıcıları ve `accessibilityReduceMotion` / `accessibilityReduceTransparency` / `colorSchemeContrast` kod yolları doğrulandı; fiziksel ikinci ekran ve sesli VoiceOver oturumu ayrı ölçülmedi.
- **Raycast içinden manuel tetikleme:** `raycast/ajan.sh` dosyasına hiç dokunulmadığı (`git diff main -- raycast/ajan.sh` boş) ve `raycast/ajan-arayuz.sh` betiğinin sözdizimi/yürütülebilirliği doğrulandı; Raycast GUI uygulaması içinden manuel kısayol basımı kullanıcı oturumuna bırakıldı.
