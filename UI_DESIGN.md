# Yerel Ajan V3 — Native macOS 26 UI Tasarım Sistemi (`UI_DESIGN.md`)

## 1. Ürün Yönü ve Karakter

**Hedef:** Sakin, yetkin ve hızlı bir kişisel macOS yardımcısı ("Yerel Ajan"). Marvel/bilimkurgu hologram estetiğini kopyalamaz; Apple'ın yerel sistem araçlarının (Spotlight, Notes, Finder) sadeliğini, okunabilirliğini ve öngörülebilirliğini benimser.

### Bilinçli Anti-Slop İlkeleri
- **Sıfır yapay AI estetiği:** Mor-mavi/neon geçişler, arka plan parıltıları (`glow`), gradient başlık metinleri, dönen radar/hologram halkaları, her yerde parıltı (`✨`) veya emoji rozetleri, üst başlık üstü büyük harfli etiketler (`ACTIVE SESSION`), iç içe kart yığınları ve tek kenarlı renkli şeritler (`side-stripe border`) **yasaktır**.
- **Sakin çerçeve, net içerik:** Arayüz kromu geri çekilir; asıl odak kullanıcının komutu, aracın adım adım ilerlemesi, onay ayrıntısı ve doğrulanmış sonuçtur.
- **Dürüst ve kısa Türkçe metinler:** Selamlama/abartı cümleleri yok. Her düğme gerçek eylemini söyler (`Gönder`, `Durdur`, `Yeni Sohbet`, `Onayla`, `Vazgeç`, `Düzenle`, `Geçmişe Al`, `Yeniden Bağlan`). Tüm etiketlerde cümle düzeni (sentence case) kullanılır.

---

## 2. Doğrulanmış Platform ve Liquid Glass Kuralları (macOS 26 Tahoe)

Bu uygulama **macOS 26.7 (Build 25G229)** üzerinde **Apple Swift 6.3.3** ve **Command Line Tools SDK 26.5** (`arm64-apple-macosx26.0`, deployment target `macOS 26.0`) ile derlenir ve doğrulanır.

### Yerleşik Liquid Glass Nerede Kullanılır?
Yalnızca Apple SDK'sındaki doğrulanmış yerel API'ler (`SwiftUI.Glass`, `.glassEffect(_:in:)`, `GlassEffectContainer`, `.buttonStyle(.glass)`, `.buttonStyle(.glassProminent)`) kullanılır; özel bulanıklık (custom blur) veya sahte cam taklitleri yazılmaz:

1. **Standart sistem katmanları:** `NavigationSplitView` kenar çubuğu ve pencere araç çubuğu (`toolbar`) özel opak arka planla ezilmez; macOS 26 sistem camını doğal olarak devralır.
2. **Yüzen mesaj giriş çubuğu (`ChatComposerView`):** `.safeAreaInset(edge: .bottom)` içinde `GlassEffectContainer(spacing: 12)` ile sarılı `.glassEffect(.regular, in: .rect(cornerRadius: 14))`. Birincil düğme `.buttonStyle(.glassProminent)`, ikincil macOS cam düğmeleri `.buttonStyle(.glass)` + `.tint(.clear)`.
3. **Etkin Freefall ekran kontrolü şeridi (`WorkspaceView`):** Yalnızca `bilgisayar` / `ekran_oku` çalışırken veya kontrol kullanıcıya geçtiğinde üst güvenli alanda `GlassEffectContainer` içinde `.glassEffect(.regular.tint(Color.orange.opacity(0.16)), in: .rect(cornerRadius: 12))` olarak belirir.

### Liquid Glass Nerede Kullanılmaz?
- Konuşma akışı, mesaj metinleri, araç adım listesi, onay ayrıntı bloğu ve hafıza kayıt listesi gibi **yoğun okuma yüzeylerinde asla cam efekti kullanılmaz**. Bu yüzeyler `Color(nsColor: .windowBackgroundColor)`, `Color(nsColor: .controlBackgroundColor)` ve `Color(nsColor: .textBackgroundColor)` üzerinde yüksek kontrastlı düz zeminlerde oturur.

### Erişilebilirlik Geri Dönüşü (`AdaptiveFloatingSurface`)
- `@Environment(\.accessibilityReduceTransparency) == true` veya `@Environment(\.colorSchemeContrast) == .increased` etkinse `.glassEffect(...)` otomatik olarak devre dışı kalır ve yerine yüksek kontrastlı opak `Color(nsColor: .controlBackgroundColor)` + belirgin `separatorColor` kenarlığı (1.5 pt) kullanılır.

---

## 3. Design Tokens

### Boşluk Ölçeği (4 pt tabanlı)
| Token | Değer | Kullanım |
|---|---:|---|
| `Spacing.xs` | `4 pt` | Rozet iç boşluğu, sıkı metin grupları |
| `Spacing.sm` | `8 pt` | Liste satırı içi, düğme grupları |
| `Spacing.md` | `12 pt` | Kart iç boşluğu, kenar çubuğu alt bilgisi |
| `Spacing.lg` | `16 pt` | Onay ve araç çubuğu bölümleri |
| `Spacing.xl` | `24 pt` | Mesaj turları arası ve ana kenar boşluğu |
| `Spacing.xxl` | `32 pt` | Boş oturum üst nefes payı |

### Köşe Yarıçapları
| Token | Değer | Kullanım |
|---|---:|---|
| `Radius.control` | `8 pt` | Rozetler, araç adım satırları, metin blokları |
| `Radius.card` | `12 pt` | Kullanıcı mesaj kutusu, hafıza kayıtları, Freefall şeridi |
| `Radius.floating` | `14 pt` | Yüzen mesaj giriş çubuğu |

### Tipografi ve Okuma Ölçüsü
- **Dinamik ölçekleme:** Sabit piksel boyutları yerine yalnızca semantik SwiftUI metin stilleri (`.title2`, `.title3`, `.headline`, `.body`, `.callout`, `.subheadline`, `.caption`) kullanılır; macOS metin ölçekleme ayarlarına doğrudan uyar.
- **Ağırlıklar:** Yalnız `.regular`, `.medium`, `.semibold` (kalın `heavy`/`black` başlıklar yok).
- **Okuma genişliği:** `Measure.readingMaxWidth = 720 pt`, onay penceresi `Measure.approvalMaxWidth = 560 pt`.
- **Sabit genişlikli yazı (`.monospaced`):** Yalnızca gerçek araç adları (`dosya_yaz`, `bilgisayar`), süreler (`.monospacedDigit()`) ve ham onay parametreleri için kullanılır.

### Renk ve Durum Kodlaması (Renk Tek Başına Anlam Taşımaz)
Her durum hem benzersiz bir SF Symbol simgesi hem de açık Türkçe etiket taşır:

| Durum | Simge | Türkçe Etiket | Semantik Ton |
|---|---|---|---|
| Çalışıyor | `ProgressView` | `Çalışıyor` | Sistem aksanı (`accentColor`) |
| Onay bekleniyor | `exclamationmark.shield` | `Onay bekleniyor` | Turuncu (`systemOrange`) |
| Durduruluyor | `ProgressView` | `Durduruluyor` | Sistem aksanı |
| Tamamlandı · Doğrulandı | `checkmark.seal.fill` | `Tamamlandı · Doğrulandı` | Yeşil (`systemGreen`) |
| Tamamlandı / Yanıtlandı | `checkmark.circle.fill` | `Tamamlandı` / `Yanıtlandı` | Yeşil (`systemGreen`) |
| Doğrulanamadı / Belirsiz | `questionmark.diamond.fill` | `Doğrulanamadı` / `Sonuç belirsiz` | Turuncu (`systemOrange`) |
| Onay verilmedi | `nosign` | `Onay verilmedi` | İkincil nötr (`secondary`) |
| İptal edildi | `stop.circle.fill` | `İptal edildi` | İkincil nötr (`secondary`) |
| Kontrol kullanıcıya geçti | `hand.raised.fill` | `Kontrol kullanıcıya geçti` | Turuncu (`systemOrange`) |
| Hata | `exclamationmark.triangle.fill` | `Hata` | Kırmızı (`systemRed`) |

### Hareket
- Standart geçişler kısa tek yönlü `easeOut(duration: 0.14–0.16)` eğrisi kullanır.
- `@Environment(\.accessibilityReduceMotion) == true` olduğunda tüm animasyonlar ve kaydırma geçişleri anlık (`nil`) duruma geçer.

---

## 4. Bileşen ve Etkileşim Kuralları

1. **Ana Pencere (`WorkspaceView`) ve Menü Çubuğu Hızlı Paneli (`MenuBarExtra`):**
   - İkisi de aynı tekil `SessionStore` ve aynı tekil `ajan stdio` sürecini paylaşır; ikinci bir paralel beyin başlatılmaz.
   - Sistem geneli global kısayol kaydedilmez; Raycast'in mevcut `⌃Space` akışıyla çakışma oluşmaz.
2. **Onay Penceresi (`ApprovalSheetView`):**
   - `.interactiveDismissDisabled(true)` ile dışarı tıklayarak kazara kapatılamaz.
   - `baslik` ve `ayrinti` backend'den geldiği gibi eksiksiz gösterilir; Gmail/Takvim yazmaları gizlenmez, birleştirilmez veya otomatik kabul edilmez.
   - Dış verinin güvenilmez olduğu ve 120 sn zaman aşımı açıkça yazılır. Varsayılan güvenli kısayol (`Esc`) her zaman `Vazgeç`tir.
3. **Hafıza Görünümü (`MemoryPaneView`):**
   - Arama, sonucu okuma, aktif kaydı güncelleme (`Düzenle`) ve geçmişe alma (`Geçmişe Al`) desteklenir.
   - Arayüz tek başına yeni kalıcı kayıt oluşturmaz; kayıtlar yalnız sohbet akışından backend kurallarıyla yazılır.
4. **Klavye Kısayolları ve Erişilebilirlik:**
   - `Return` gönder, `⇧Return` / `⌥Return` yeni satır, `⌘.` aktif görevi durdur, `⌘N` yeni sohbet, `⌘1` Sohbet, `⌘2` Hafıza, `⌘R` bağlantıyı yenile, `Esc` onayda Vazgeç.
   - Tüm etkileşimli öğelerde açık `.accessibilityIdentifier`, `.accessibilityLabel`, `.accessibilityHint` ve birleştirilmiş durum okumaları bulunur.

---

## 5. Skill Doğrulama ve Güvenlik Kaydı

Çalışmaya başlamadan istenen üç skill kaynağı, yazımları, lisansları ve güvenlik içerikleri denetlendi (kullanıcı genel ayarları `~/.gemini/` değiştirilmedi):

| İstenen Ad | Doğrulanan Kaynak | Durum | Gerekçe ve Uygulama |
|---|---|---|---|
| `unslop` | `heydamir/unslop` (Damir Sokolovsky, CC-BY-4.0) | **Yerel kuruldu** (`.agents/skills/unslop/`) | Yalnızca salt Markdown yönergeleri (`SKILL.md`, `references/signs.md`, `tokens.md`, `visuals.md`) kuruldu. Web tarayıcı betiği (`scripts/snapshot.mjs`) güvenlik ve kapsam gereği dışarıda bırakıldı. |
| `liquid glass UI` | `haider-nawaz/liquid-glass-skill` (MIT) + Apple macOS 26.5 SDK (`SwiftUI.swiftinterface`) | **Yerel kuruldu** (`.agents/skills/liquid-glass/`) | Yalnızca salt Markdown (`SKILL.md`, `references/platform-specifics.md`, `api-reference.md`, `pitfalls-and-solutions.md`) kuruldu; sıfır çalıştırılabilir dosya. macOS 26 Tahoe kuralları (`GlassEffectContainer`, macOS cam düğmelerde `.tint(.clear)`, içerikte cam kullanmama) birebir uygulandı. |
| `impaccable` | Gerçek adı **`impeccable`** (`pbakaus/impeccable`, Paul Bakaus, Apache-2.0). `impaccable` adıyla bir paket yok. | **Skill olarak kurulmadı** (sahte dosya uydurulmadı) | Depodaki `SKILL.src.md` derleme şablonu (`{{scripts_path}}`) ve harici `npx impeccable` / yerel ikili çalıştırıcı gerektiriyor, ayrıca ağırlıklı Web/iOS/Android hedefliyor. Güvenlik ve yerel kapsam kuralı gereği `npx` çalıştırılmadı; `craft-floor.md` ve `audit.native.md` içindeki doğrulanmış erişilebilirlik, kontrast (≥4.5:1), tipografi, tek-vurgulu düzen ve yerli platform uyumu ilkeleri Apache-2.0 atfıyla bu `UI_DESIGN.md` belgesine aktarıldı. |
