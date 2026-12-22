# Jarvis katmanı — tasarım (22 Aralık 2026)

> Tarihsel belge (22 Aralık 2026). Buradaki "V1" o zamanki eski kurulum klasörüdür; bugün AlterEgo bağımsız çalışır, model sunucusu ve Whisper `runtime/` altındadır (bkz. KULLANIM.md).

## Neden

Kullanıcının hedefi filmlerdeki Jarvis gibi bir asistan:
- gündelik işleri yapar;
- güzel bir arayüzü vardır;
- gerektiğinde Freefall ile bilgisayarı kullanır.

Bugünkü durum:
- Backend (`alterego/`), Freefall ve SwiftUI uygulaması (`macos/`) çalışıyor ve hızlı: basit işler 2–3 sn, web soruları 6–9 sn.
- Ama asistan **her an hazır değil**:
  - bilgisayar yeniden başlayınca model kapalı kalıyor;
  - iki ayrı giriş kapısı var;
  - ses yok.
- Ekran işi sırasında **onaylar görünmüyor**: 120 sn sonra kendiliğinden reddediliyor.

Kullanıcının ilkesi: "En iyi sistem en az sürtünmeyle en çok işi güvenilir yapan."

## Hedefler

1. **Her an hazır.**
   - Oturum açılınca model sunucusu ve uygulama kendiliğinden başlar.
   - Kullanıcı hiçbir komut çalıştırmadan ⌃Space'e basıp konuşabilir.
2. **Tek giriş kapısı.** ⌃Space her yerden yüzen bir komut çubuğu açar.
   - Kısa basış: yazarak komut.
   - Basılı tutma: bas-konuş.
   - Ana pencere, komut çubuğu ve menü çubuğu aynı oturumu paylaşır.
3. **Ses.**
   - Bas-konuş yerel Whisper ile yazıya dökülür.
   - Sesli yanıt Türkçe sistem sesiyle verilir; isteğe bağlıdır, varsayılan kapalı.
4. **Onay kaçmaz.** Görev sürerken onay gerekirse ekranın üstünde küçük bir kapsül açılır.
   - Kapsül tam ayrıntıyı, Onayla/Vazgeç düğmelerini ve geri sayımı gösterir.
   - Uygulama öndeyse de değilse de görünür.
   - Ayrıca bir macOS bildirimi gelir.
5. **Ajanın ne yaptığı görünür.**
   - Freefall'un kendi ekran göstergesi (`--overlay`) açılır.
   - Kapsül o anki adımı ve Durdur düğmesini gösterir.
   - Esc×2 ve fareye dokunma zaten her şeyi durdurur.
6. **Hatırlayan sohbet.**
   - Sohbetler kalıcıdır ve kenar çubuğunda listelenir.
   - Eski bir sohbete devam edilebilir.
   - Yanıtlar Markdown olarak işlenir.
7. **"Bugün" ekranı.** Ana pencerenin boş durumunda örnek istekler yerine şunlar görünür:
   - bugünkü takvim etkinlikleri;
   - okunmamış önemli mailler (sayı ve ilk 3'ünün göndereni ve konusu);
   - bugünün Apple hatırlatıcıları.
   - Bu ekran LLM çağırmadan, doğrudan okumayla dolar.
   - "Günümü özetle" düğmesi modele sorar.
8. **Denetimde bulunan backend sorunları kapanır** (aşağıdaki "Düzeltme paketi").

## Hedef dışı (bu aşamada yok)

- Sürekli dinleyen uyandırma sözcüğü ("Hey Jarvis").
- Çoklu monitör.
- Kendiliğinden gelen sabah bildirimi gibi proaktif bildirimler. Mevcut `gorev_zamanla` olduğu gibi kalır.
- Ayarlar penceresi. Tek ayar sesli yanıtın açılıp kapanmasıdır, menüden yapılır.
- Ajan döngüsünü yeniden yazmak.
- Model değiştirmek.
- Bulut servisleri.
- V1 klasörünü V3'e taşımak. Model sunucusu V1'de kalır, yalnız kendiliğinden başlatılır.

## Asla olmaması gerekenler

- Ajan, kullanıcı başka işteyken odağı veya klavyeyi çalmamalı. Komut çubuğu yalnız kullanıcı ⌃Space'e basınca odak alır.
- Onay penceresi Freefall'un ekran görüntüsüne girmemeli, ve Freefall'un tıklaması onay düğmesine denk gelmemeli.
- Arayüz modeli yavaşlatmamalı. Hedef ~150 token/sn korunur.
  - "Bugün" ekranı ve durum yenilemesi LLM çağırmaz.
  - Tek model yuvası gereksiz yere meşgul edilmez.
- Yeni arka plan servisi yalnız iki tane olur: model sunucusu ve uygulama.
- Yeni belge çoğalması yok. Yalnız KULLANIM.md güncellenir. UI_* belgeleri ve MVP.md tek KULLANIM.md içinde birleştirilir ya da silinir.
- Ham konuşmalar kontrolsüz saklanmaz. Kurallar "Sohbet geçmişi" bölümünde.

## Kısıtlar

- macOS 26.7, yalnız Command Line Tools: SwiftPM ile derleme, Xcode yok. Uygulama ad-hoc imzalı.
- Mac'te 48 GB bellek var, model sunucusu ~16 GB kullanıyor. Sürekli açık kalması kabul edilebilir.
- **Ses:** Whisper `large-v3-turbo` ve `whisper-cli` V1'de duruyor. `ayar.WHISPER` ve `ayar.WHISPER_MODEL` bunları gösteriyor, backend'deki `transkript()` bunları kullanıyor.
- **Türkçe ses:** Yelda (`tr_TR`) sistemde yüklü.
- **⌃Space:** sistem giriş kaynağı kısayolu (60) kapalı, yani boşta. Raycast'te ⌃Space henüz atanmadı. `raycast/alterego.sh` kalır, kısayolsuz.
- **Freefall istemcisinin hazır özellikleri:**
  - `--overlay` bayrağı (`freefall-client/Connect.swift:51`);
  - kendi pencerelerini ekran yakalamasından dışlama (`Capture.swift:419` `displayFilter`, yalnız kendi PID'i).
- **İzin sistemi:** ad-hoc imzada her derleme cdhash'i değiştirir. Mikrofon ve bildirim izni yeniden sorulabilir. Kurulumdan sonra derleme seyrek olmalı. Kurucu, mümkünse sabit bir yerel imza kimliği kullanır.
- **Testler:** her değişiklikte tam test koşulmaz. Hedefli birim testleri yeter, gece testi yalnız aşama sonunda koşar.

## Yaklaşımlar

- **A. Mevcut SwiftUI uygulamasına Jarvis katmanı. Seçildi.**
  - Bugünkü `SessionStore` / stdio köprüsü korunur.
  - Komut çubuğu, kapsül, ses, kalıcılık ve "Bugün" bu uygulamaya eklenir.
- **B. Yalnız acil düzeltmeler.** Onay görünürlüğü, Markdown ve otomatik başlatma. Reddedildi: Jarvis hissi gelmez, iki giriş kalır.
- **C. Freefall'un kendi menü çubuğu uygulamasını ön yüz yapmak.** Reddedildi:
  - uygulama İngilizce ve üçüncü parti;
  - V3'ün onay, hafıza ve araçlarını içine gömüp her güncellemede yamayı taşımak gerekir.
  - Yalnız `--overlay` göstergesi kullanılır.

## Tasarım

### 1. Her an hazır

- **Model sunucusu:** `~/Library/LaunchAgents/tr.alterego.model.plist`. `RunAtLoad` ile V1 `bin/alterego start` çalışır.
  - Mevcut sunucu çalışıyorsa bu komut bir şey yapmaz (`bin/alterego` zaten bunu kontrol ediyor).
  - `KeepAlive` yok. Sunucu düşerse uygulama yeniden başlatmayı önerir: durum satırındaki düğme aynı komutu çalıştırır.
- **Uygulama:** `SMAppService.mainApp.register()` ile oturum açılışında başlar, ana pencereyi açmadan menü çubuğunda bekler.
  - Ad-hoc imzada SMAppService çalışmazsa yedek olarak ikinci bir LaunchAgent `open -g -a AlterEgo` çalıştırır.
- Kurulum ve kaldırma tek komut olur: `bin/alterego-ui --kur` / `--kaldir`.
- Ajanın kendisi bu dosyalara yazamaz (`kalicilik` koruması). Kurulumu kullanıcı çalıştırır.

### 2. Komut çubuğu ve ⌃Space

- Kısayol Carbon `RegisterEventHotKey` ile ⌃Space olur. Erişilebilirlik izni gerekmez.
  - Basma ve bırakma olayları ayrı gelir.
  - 300 ms'den kısa basış komut çubuğunu açar veya kapatır.
  - Daha uzun basış bas-konuştur: kayıt bırakınca biter.
- **Komut çubuğu:**
  - ~640 pt genişlikte, ekranın üst üçte birinde ortalı, kenarlıksız bir `NSPanel`.
  - Odak alabilmesi için `.nonactivatingPanel` değildir, ama yalnız ⌃Space ile açılır.
  - Esc veya odak kaybında kapanır. Görev sürüyorsa kapanınca görev kapsüle geçer.
  - İçeriği:
    - tek satır giriş;
    - akan yanıt, en fazla ~8 satır, Markdown;
    - araç adımları, kısa;
    - "Pencerede aç" (⌘O).
- **Paylaşım:** ana pencere, komut çubuğu ve menü çubuğu aynı `SessionStore`'u ve aynı backend'i kullanır. Uygulama tek örnektir: ikinci açılış ilkini öne getirir.

### 3. Ses

- **Kayıt:** `AVAudioEngine` ile 16 kHz mono WAV, `~/.alterego/tmp` içinde geçici dosya.
  - Komut çubuğu açılır, dalga göstergesi görünür.
  - `Info.plist`'e `NSMicrophoneUsageDescription` eklenir.
- **Yazıya dökme:** yeni stdio mesajı `{"tur":"ses","istek","dosya"}`.
  - Backend `transkript()` ile metni döndürür, sonra dosyayı siler.
  - Metin giriş satırına yazılır ve **otomatik gönderilir**.
  - Bu tasarımın kararı. Gerekçe: Jarvis hissi, ve kritik işler zaten onaya düşüyor.
- **Sesli yanıt:** `AVSpeechSynthesizer` ve Yelda; menüde aç/kapa, varsayılan kapalı.
  - Yalnız görevin son yanıtı okunur. Markdown temizlenir, en fazla ilk ~300 karakter.
  - ⌃Space'e basmak sesi keser.

### 4. Kapsül: durum ve onay

- Ekranın sağ üstünde, menü çubuğunun altında küçük bir `NSPanel`: `.nonactivatingPanel`, seviye `.statusBar`, tüm Space'lerde.
- **Ne zaman görünür:** görev sürerken ve ne ana pencere ne komut çubuğu öndeyken.
  - O anki adımı gösterir (ör. "Safari'de arıyor · adım 3"), bir de Durdur düğmesi.
- **Onay gelince:**
  - kapsül genişler;
  - başlık ve tam `ayrinti` metni görünür, kaydırılabilir;
  - Onayla/Vazgeç düğmeleri ve 120 sn geri sayım gösterilir.
  - Onayla, metin sonuna kadar görünmeden veya kaydırılmadan etkin olmaz.
  - Aynı anda bir `UNUserNotification` gider. Bildirime tıklamak kapsülü öne getirir. Bildirimin kendisinde onay düğmesi yoktur.
- **Freefall'dan dışlama:** Freefall'a küçük bir yama yapılır. `displayFilter` ve uygulama yakalaması, bundle id'si `tr.alterego.app` olan uygulamanın pencerelerini de dışlar, böylece kapsül modele görünmez.
  - Freefall onay beklerken durur, yani kapsül açıkken tıklama olmaz.
  - Onay yokken kapsül tek satırdır ve köşededir.
- **Freefall göstergesi:** `bilgisayar.py` istemciyi `--overlay` ile başlatır.

### 5. Sohbet geçmişi

- **Saklama:** `~/.alterego/sohbetler/<kimlik>.json` (0600). Uygulama yazar.
- **Hassas turlar diske yazılmaz.** Backend `ajan.py` içinde zaten bir `hassas` değeri hesaplıyor, ama bugün bu yalnız yerel bir değişken. Kapsadığı durumlar:
  - Google araçları;
  - `bilgisayar` ve `ekran_oku` (OCR);
  - sır filtresi;
  - önceki hassas turun devamı (`ozel_gecmis`).
  - Yapılacak: bu değer, önceki turdan taşınması dahil **aynen** `sonuc` olayına `hassas: true` olarak eklenir.
  - Taşınma bilinçli: hassas turdan sonra gelen "onu özetle" gibi bir tur da e-posta içeriği taşıyabilir.
  - Uygulama hassas turu yalnız bellekte tutar ve diskte "(hassas tur saklanmadı)" yazar.
- **Ömür:** 30 günden eski sohbetler açılışta silinir. Kenar çubuğunda "Geçmişi temizle" var.
- **Hafızadan ayrı:** geçmiş hafıza kasasına ve aramaya girmez.
- **Devam etme:** eski bir sohbete dönünce `{"tur":"gecmis_yukle","turlar":[...]}` ile son 12 hassas olmayan tur backend'e verilir. Backend bunları `gecmis` listesine koyar.
- **Kenar çubuğu:** Bugün, Sohbetler (yeniden eskiye) ve Hafıza.

### 6. "Bugün" ekranı

- Yeni stdio mesajı `{"tur":"bugun"}`. Backend LLM çağırmadan, doğrudan okumayla döndürür:
  - **Google takvim:** bugünkü etkinlikler; saat, başlık, yer.
  - **Gmail:** `is:unread is:important newer_than:2d` aramasının sayısı ve ilk 3 sonucun göndereni ve konusu.
  - **Apple Hatırlatıcılar:** bugün ve süresi geçmiş olanlar. Mevcut `hatirlaticilari_listele` aracının işlevi kullanılır.
- Her bölüm kendi hatasını ayrı gösterir: biri gelmezse diğerleri yine görünür.
- **Ne zaman yenilenir:** ana pencere açılınca ve 10 dakikada bir, yalnız pencere görünürken.
- "Günümü özetle" düğmesi bu veriyle normal bir sohbet görevi başlatır (hassas tur).
- Bir satıra tıklamak ilgili isteği giriş kutusuna yazar (ör. "Bu maile yanıt taslağı hazırla").

### 7. Arayüz cilası

- **Markdown:** `AttributedString(markdown:)` ile satır içi biçimler; liste ve kod bloğu için basit blok ayrıştırma. Kod bloğu eş aralıklı yazı ve kopyala düğmesiyle gösterilir.
- **Kapanış kilitlenmesi:** `applicationWillTerminate` ana iş parçacığında semafor beklemesin. Kapanış `applicationShouldTerminate` → `.terminateLater` ile yapılır.
- **Backend düşerse:**
  - bir kez kendiliğinden yeniden başlar, sonra durum satırında düğme çıkar;
  - stderr son 200 satırı `~/.alterego/ui-backend.log` dosyasına yazılır.
- **Model kapalıysa:** gönderme düğmesi pasif olur, "Model başlatılıyor… / Başlat" gösterilir. Durum 30 sn'de bir yenilenir, yalnız uygulama görünürken.

### 8. Düzeltme paketi (backend)

1. **Freefall Enter:**
   - Karar modeli hata verince nötr görevde arama alanındaki Return serbest olur, gönderme içeren görevde onaya düşer (Freefall'un özgün davranışı).
   - `vendor/freefall/tests/test_gate_focus_holds.py`'deki 2 test tekrar geçer.
   - Diğer fail-closed yamaları aynen kalır.
2. **Google sonuç sınıflandırması:**
   - Yazma isteği gönderildikten sonra gelen `MCPRed` → `BelirsizSonuc`.
   - Bağlantı hiç kurulamadıysa ve 4xx → `hata`. Bu durumda tekrar denenebilir.
   - `belirsiz` ve `basladi` kilitleri 24 saat sonra düşer. Bu, onaylı işler için mevcut TEKRAR penceresiyle aynı süre.
3. **Google politikası tek yerde olsun:**
   - Gerçek yol `_canli`, kullanıcının kuralına uyar: taslak serbest; katılımcısız kendi takvim etkinliği serbest; gönderme, davet, önemli değişiklik ve silme onaylı.
   - Birim testleri `_canli` yolunu sahte MCP ile dener.
4. **Hafıza:**
   - Onay ekranı kaydedilecek metnin tamamını gösterir.
   - Onaysız kayıt yalnız açık sözcüklerle olur: "hatırla", "unutma", "remember this".
   - Öğrenilen iş akışları yalnız araç adlarını saklar ve gözlem satırı olarak ayrıştırılmaz.
   - Yazmalar `flock` ile korunur.
   - Kasa değiştiyse aramadan önce `esitle()` çalışır.
5. **stdio sağlamlığı:**
   - Alt süreçler `stdin=DEVNULL` ile başlar.
   - stdio modunda fd 1, protokol için ayrılmış bir kopyaya taşınır; stdout'a giden başıboş baytlar stderr'e gider.
   - İşçi beklemesinin zaman aşımı var.
6. **Çince sızıntı:** Konuşma Türkçe veya İngilizce ise kullanıcıya giden metinden CJK karakterleri silinir. Gözlemlenen örnek: "Günde约".

## Yapım sırası

Her adım kendi başına kullanılabilir. Hedefli testler adım sonunda, gece testi en sonda koşar.

1. Düzeltme paketi (8) ve kapanış/yeniden başlatma (7).
2. Her an hazır olma (1).
3. ⌃Space komut çubuğu (2) ve Markdown (7).
4. Kapsül, bildirim ve Freefall dışlama/göstergesi (4).
5. Ses (3).
6. Sohbet geçmişi (5) ve "Bugün" (6).
7. Belgeleri tek KULLANIM.md'de toplama; gece testi.

## Kurucu sorularına verilen kararlar

Bunlar tasarımcının kararlarıdır; kullanıcı aksini söyleyene kadar geçerli.

- **Görev sürerken gelen yan istekler.** Bugün `stdio.py` görev sürerken `onay` ve `iptal` dışındaki her mesajı `mesgul` diye reddediyor, ve her mesajı tek okuyucu iş parçacığında işliyor.
  - `bugun` ve `ses` model yuvasını kullanmaz. Bu ikisi kısa ömürlü ayrı bir iş parçacığında çalışır ve yanıtları kendi `istek` kimliğini taşır. Böylece görev sürerken de çalışırlar.
  - Okuyucu iş parçacığı hiçbir zaman beklemez, yani `onay` mesajı gecikmez.
  - `gecmis_yukle` ve `sohbet` görev sürerken yine reddedilir.
  - Görev sürerken söylenen sesli komut gönderilmez: metin giriş kutusuna yazılır ve "Görev sürüyor" gösterilir.
- **Model kapalıyken sesli komut.** Metin giriş kutusunda kalır, gönderilmez.
- **Uygulamanın yeri ve imzası.**
  - `bin/alterego-ui --kur` uygulamayı derleyip `~/Applications/AlterEgo.app` yoluna kopyalar. Oturum açılışı ve LaunchAgent hep bu sabit yolu kullanır.
  - Geliştirme derlemesi `macos/build` içinde kalır. Kurulu kopya yalnız `--kur` ile güncellenir.
  - İmza ad-hoc kalır. Kurulumdan sonra her `--kur`, mikrofon, bildirim ve Hatırlatıcılar iznini bir kez daha sorabilir. Kabul edildi, çünkü kurulum seyrek yapılacak.
  - Kurucu sistemde hazır bir imza kimliği bulursa onu kullanır. Yeni sertifika üretmez, anahtar zincirine dokunmaz.
- **V1 yolu.** `--kur`, model LaunchAgent'ının yolunu kurulum anında `ayar.V1`'den okur. V1 klasörü taşınırsa `--kur` yeniden çalıştırılır. `alterego durum` bunu kontrol edip uyarır.
- **"Bugün" okumaları.**
  - Backend süreci yapar. Uygulamanın alt süreci olduğu için izinler uygulamadan gelir, tıpkı bugünkü `hatirlaticilari_listele` gibi.
  - Google okumaları araçların kullandığı istemciyle ve en küçük bir bağlamla yapılır. Ajan döngüsüne veya LLM'e girilmez.
  - Google bağlı değilse o bölüm "Google bağlı değil" der.

## Kurucuya bırakılanlar

- Panel boyutları, animasyonlar, renkler. Mevcut `DesignTokens.swift` ve macOS 26 görünümü korunur.
- Freefall dışlama yamasının yeri; `Capture.swift` içinde en küçük değişiklik.
- SMAppService mı, LaunchAgent yedeği mi: denendikten sonra seçilir.
- Ses kaydında sessizlik kırpma: istenirse yapılır.
