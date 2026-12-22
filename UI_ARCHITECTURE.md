# Yerel Ajan V3 — Native macOS 26 UI Mimarisi (`UI_ARCHITECTURE.md`)

## 1. Gerçek Kaynak Koddan Mimari Notu

UI çalışması başlamadan önce `~/YerelAjan-V3` kaynağı incelendi:

- **Mevcut Swift hedefleri:** Proje kökünde yalnızca `yerelajan/ocr.swift` (tek dosyalı Apple Vision OCR CLI) ve `vendor/freefall/app` (`.macOS(.v14)`, `FreefallCore`, `FreefallClient`, `freefall-client`, `FixtureApp`) vardı; Yerel Ajan'ın kendisine ait native SwiftUI hedefi yoktu.
- **Yeni native hedef (`macos/`):**
  - `Package.swift`: `swift-tools-version: 6.0`, `platforms: [.macOS("26.0")]`, sıfır üçüncü parti bağımlılık.
  - `YerelAjanCore` (kütüphane): `StdioModels.swift`, `JSONLCodec.swift`, `StdioTransport.swift`, `SessionStore.swift`.
  - `YerelAjan` (`YerelAjanApp` yürütülebilir hedefi): `YerelAjanApp.swift`, `WorkspaceView.swift`, `ChatPaneView.swift`, `ApprovalSheetView.swift`, `MemoryPaneView.swift`, `DesignTokens.swift`, `ViewState.swift`.
  - `YerelAjanCoreTests` (birim + isteğe bağlı canlı doğrulama test paketi).
  - Paket çıktısı: `macos/build/YerelAjan.app` (`tr.yerelajan.v3.ui`, `LSMinimumSystemVersion = 26.0`, ad-hoc imzalı, gereksiz entitlement/helper/background daemon yok).
- **Mevcut backend korunumu:** Yeni ajan çerçevesi, ikinci planner, yeni inference servisi veya paralel karar döngüsü eklenmedi. UI doğrudan `bin/ajan stdio` alt sürecine özel stdin/stdout borularıyla bağlanır; tüm model çağrıları (`oMLX` `127.0.0.1:18588`, `Qwen4-35B-A3B-oQ4h-mtp`), merkezi izin defteri (`yerelajan/izin.py`), Freefall güvenlik kapısı (`yerelajan/araclar/bilgisayar.py`), Google OAuth/MCP yazma doğrulaması (`yerelajan/araclar/google.py`) ve hafıza kasası (`yerelajan/hafiza.py`) tek kaynak olarak backend'de kalır.

---

## 2. `ajan stdio` JSONL Protokol Sözleşmesi

UTF-8, satır başına tek JSON nesnesi. Ağ portu açılmaz. `baslat()` içinde `sys.stdout` başlangıçta `sys.stderr`'e yönlendirilir; kütüphane çıktıları protokole karışmaz. Girdi satırı üst sınırı backend'de 64 KB (`_MAX_SATIR = 65536`), UI ayrıştırıcısında 256 KB (`maxLineBytes = 262_144`).

### İstemciden Backend'e (stdin)
| `tur` | Zorunlu Alanlar | Açıklama |
|---|---|---|
| `sohbet` | `istek`, `metin` (≤16000) | Tekil görev başlatır (aynı anda yalnız bir görev). |
| `iptal` | `istek` | Etkin görevle birebir eşleşirse `threading.Event` iptalini tetikler. |
| `onay` | `istek`, `soru`, `kabul` (`bool`) | Bekleyen tek kullanımlık onayı yanıtlar. Eski/farklı kimlik yoksayılır. |
| `gecmis` | `istek` | Süreç belleğindeki son 12 mesajı ve `ozel` oturum bayrağını döndürür. |
| `yeni` | `istek` | `gecmis`, `oturum_gruplar` ve `ozel_gecmis` alanlarını sıfırlar. |
| `hafiza` | `istek`, `sorgu`, opsiyonel `gecmis` (`bool`) | `Hafiza.ara(..., k=12)` çalıştırır; dosya yollarını dışarı vermeden yalnız `{konu, kategori, bilgi, tarih, gecerli}` döndürür. |
| `hafiza_unut` | `istek`, `konu`, `bilgi` | Kullanıcı kontrollü geçmişe alma (`Hafiza.unut`). |
| `hafiza_guncelle` | `istek`, `konu`, `kategori`, `eski_bilgi`, `yeni_bilgi` | Yalnız mevcut tekil aktif kaydı günceller (`Hafiza.guncelle`), sır süzgeci (`gizli_mi`) uygular; sıfırdan kayıt oluşturmaz. |
| `sistem_durumu` | `istek` | Sır/anahtar/token/yol paylaşmadan yalnız bileşen hazır bilgisini (`omlx`, `model`, `freefall`, `ocr`, `whisper`, `google: kapali|okuma|yazma`) döndürür. |

### Backend'den İstemciye (stdout)
**Değişmez kural:** Her yanıt boş olmayan bir `istek` metin kimliği taşır; her `onay` olayı ayrıca tek kullanımlık boş olmayan `soru` kimliği taşır. `StdioDecoder` bu kimliklerden biri eksikse olayı reddeder (`rejectedMissingRequestID` / `rejectedMissingApprovalID`).

### Gerçek Olay Sırası
```text
sohbet(istek=R)
  → basladi(istek=R)
  → durum(istek=R, olay="istek", veri={profil, gruplar, ...})
  → [taslak(istek=R, adim=1, metin=...)]*           # geçici akış parçaları
  → durum(istek=R, olay="model", veri={adim, ...})
  → [arac(istek=R, ad=..., bilgisayar için uygulama/sadece_oku/surus)]
    → [onay(istek=R, soru=S, baslik=..., ayrinti=...)]
      ← onay(istek=R, soru=S, kabul=true|false)     # 120 sn zaman aşımı = ret
    → arac_sonuc(istek=R, ad=..., ok=bool, dogrulandi=bool|null, sure=float)
    → durum(istek=R, olay="arac", veri={..., ekran_sonucu?})
  → durum(istek=R, olay="bitti", veri={durum, kanit, sure})
  → sonuc(istek=R, gorev, durum, yanit, kanit, sure, ekran_sonucu)
```

---

## 3. Süreç Yaşam Döngüsü ve Güvenli Boru Yönetimi (`SubprocessStdioTransport`)

- **Main thread üzerinde sıfır blocking I/O:** Tüm süreç başlatma, pipe okuma/yazma ve kapatma `actor SubprocessStdioTransport` içinde ve `FileHandle.readabilityHandler` geri çağrılarında yürütülür.
- **Sınırlı satır çerçeveleyici (`JSONLLineBuffer`):** Çok baytlı Türkçe UTF-8 karakterlerin parça sınırına denk gelmesini güvenli biçimde birleştirir; 256 KB üstü satırlarda bir sonraki `\n` karakterine kadar belleği şişirmeden atar (`oversized`) ve sonraki geçerli satırları okumaya devam eder. Bozuk JSON satırları uygulamayı çökertmeden atlanır (`malformedJSON`).
- **Temiz kapanış (`shutdown()`):**
  1. `readabilityHandler` ve `terminationHandler` temizlenir.
  2. `stdin` yazma ucu kapatılır (`ajan stdio` `finally:` bloğunu tetikler: `k.durdur()`, işçi thread `join()`, `ajan.bekle()`).
  3. 2.5 sn zarif çıkış beklenir; hâlâ çalışıyorsa `SIGTERM` (1.0 sn), gerekirse `SIGKILL` (0.5 sn) uygulanır ve tüm boru tanımlayıcıları kapatılır.
  4. `AppLifecycleDelegate.applicationWillTerminate` aynı kapatmayı çağırarak arka planda yetim süreç bırakmaz.
- **Beklenmeyen EOF / Süreç Çökmesi:** `terminationHandler` beklenmeyen çıkışı `.terminated(exitCode)` olarak iletir; etkin görev varsa taslak ve onay kapatılır, tur durumu `.error` olarak işaretlenir (asla "Tamamlandı" gösterilmez) ve kullanıcı `Yeniden Bağlan` ile yeni süreç başlatıp oturumu toparlayabilir.

---

## 4. Durum Makinesi, İptal, Onay ve Yarış Koruması (`SessionStore`)

### Tek Görev ve Hızlı Çift Gönderim Koruması
- `sendMessage()` çağrısında ilk `await` öncesinde `@MainActor` üzerinde eşzamanlı olarak `pendingSubmissionRequestID` kilitlenir; `canSendMessage` anında `false` olur. Böylece `basladi` dönmeden gelen çift tıklama veya hızlı `Return` gönderimleri kesin olarak engellenir.

### Bitiş Durumu Eşlemesi (`TaskOutcomeStatus.fromBackend`)
"Tamamlandı" yalnızca backend `sonuc` mesajına göre türetilir:
- `durum == "tamam"`: `kanit == "dogrulandi"` → `Tamamlandı · Doğrulandı`; `kanit == "yok"` → `Tamamlandı`; **`kanit == "eksik"` → `Doğrulanamadı`** (eksik kanıtta asla yeşil tamamlandı gösterilmez).
- `durum == "yanit"` → `Yanıtlandı`.
- `durum == "dogrulanamadi"` / `"belirsiz"` → `Doğrulanamadı` / `Sonuç belirsiz`.
- `durum == "reddedildi"` → `Onay verilmedi`.
- `durum == "iptal"` → `İptal edildi`.
- `durum == "durduruldu"` ve `ekran_sonucu == "kullanici_devraldi"` → `Kontrol kullanıcıya geçti` (ve üst şeritte kullanıcı devralma bildirimi).
- Diğerleri (`hata`, `sure`, `adim_siniri`, `eksik`, `mesgul`) → `Hata`.

### İptal ve Yeni Sohbet Yarışları
- `cancelActiveTask()` etkin `istek` kimliğiyle `{"tur":"iptal","istek":...}` gönderir, `isCancelingActiveTask = true` yapar ve mevcut taslak bloğunu kapatır; ancak son durum `sonuc` (`durum: "iptal"`) gelene kadar `Durduruluyor` olarak kalır.
- İptal veya `sonuc` sonrası `closedRequestIDs` kümesine alınan kimliğe ait gecikmiş `taslak` parçaları düşürülür.
- Aktif görev sürerken `Yeni Sohbet` (`startNewSession`) istenirse `sessionEpoch` artırılır, önce `iptal` gönderilir ve `pendingNewSessionAfterCancel = true` işaretlenir; `sonuc` geldiğinde backend'e `yeni` gönderilir. Eski epoch yanıtları yeni sohbeti etkileyemez.

### Onay Durum Makinesi
- `pendingApproval` doluyken üst üste ikinci `onay` olayı reddedilir.
- `respondToApproval(soru:kabul:)` yanıt göndermeden önce `soru` kimliğini eşzamanlı olarak `consumedApprovalIDs` kümesine ekler; aynı `soru` kimliği ikinci kez kullanılamaz.

### Gizlilik ve Günlükleme Politikası
- `OSLog` günlüklerine (`tr.yerelajan.v3.ui`) yalnızca olay tür etiketleri (`basladi`, `arac`, `sonuc`), istek kimlikleri ve çıkış kodları yazılır. Kullanıcı metni, taslak akışı, model akıl yürütmesi, OAuth verisi, ekran içeriği, hafıza metni veya tam araç argümanları **asla** günlüğe yazılmaz. `stderr` ham metni günlüğe basılmadan tüketilir.
- UI kendi başına shell, AppleScript veya Accessibility otomasyonu çalıştırmaz; ekran kontrolü yalnızca backend'in Freefall güvenlik kapısından yürür.

---

## 5. Raycast Entegrasyonu ve Uyumluluk

- **Mevcut akış korunur:** `raycast/ajan.sh` (`Ajan`, `⌃Space` -> `bin/ajan --pencere "$1"`) değiştirilmedi.
- **İsteğe bağlı UI bağlantısı:** `raycast/ajan-arayuz.sh` (`Ajan Arayüzü`, varsayılan kısayol atamadan) `bin/ajan-ui` üzerinden `YerelAjan.app` uygulamasını açar/öne getirir ve isteğe bağlı metni `--sor` ile giriş kutusuna yerleştirir.
- **URL Şeması (`yerelajan://sor?metin=...`):** Güvenlik gereği dış URL'den gelen metin yalnızca giriş alanına yerleştirilir; kullanıcı açıkça `Return` basmadan otomatik çalıştırılmaz.
