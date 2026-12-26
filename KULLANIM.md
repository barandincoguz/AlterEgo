# AlterEgo — kullanım

Varsayılan model bu Mac'te çalışan Qwen4'tür (oMLX). İstersen **Model** sayfasından bir bulut modeli seçersin ([Model seçimi](#model-seçimi)).
Konuşma tanıma her durumda yerel Whisper ile çalışır. Web araştırması
dış sitelere ve seçilen arama sağlayıcılarına sorgu gönderir. Google araçları ayrı OAuth izni gerektirir.
[Önceki denetim raporu](DENETIM.md) ilk sürümü kapsar.

## Arayüz

Menü çubuğunda **AlterEgo** uygulaması çalışır (macOS 26+, yalnız Command Line Tools ile derlenir).
Aynı `alterego stdio` oturumunu kullanır, ikinci bir model veya servis başlatmaz.

**Kurulum:** `bin/alterego-ui --kur` uygulamayı derler, `~/Applications/AlterEgo.app` olarak kurar ve üç LaunchAgent
ekler: `tr.alterego.model` (model), `tr.alterego.izleme` (izleme yığını) ve `tr.alterego.ui` (uygulama, arka planda).
Uygulama bu Mac'e özgü sabit bir yerel imzayla imzalanır (`macos/scripts/imza.sh`); böylece macOS izinleri yeniden derlemede düşmez.
`bin/alterego-ui --kaldir` üçünü kaldırır, çalışan uygulamayı kapatır ve `~/Applications/AlterEgo.app`'i Finder ile Çöp Sepeti'ne taşır
(`rm` kullanmaz). `~/.alterego` verisine dokunmaz. Tek kopya çalışır: `alterego-ui` kuruluysa kurulu kopyayı açar.
Yalnız derlemek için `bin/alterego-ui --derle`, ana pencereyi açmak için `alterego-ui`.

**Komut çubuğu (⌃Space):**
- Kısa bas: çubuk açılır. `Esc` kapatır, `⌘O` konuşmayı ana pencerede açar.
- 0,3 sn'den uzun basılı tut: bas-konuş. Konuşma yazıya dökülünce otomatik gönderilir. Bir görev sürüyorsa
  veya model kapalıysa gönderilmez, taslak olarak çubukta kalır.
- Menü çubuğundaki **Sesli yanıt** (varsayılan kapalı) açılırsa yanıtlar Yelda sesiyle okunur. Herhangi bir ⌃Space basışı konuşmayı durdurur.
- Raycast'teki ⌃Space atamasıyla çakışırsa birini kaldır (Raycast artık gerekmez).
- Klavye giriş kaynağı kısayolu da ⌃Space olabilir: Sistem Ayarları → Klavye → Klavye Kısayolları → Giriş Kaynakları'nda kapat ya da değiştir.
- Model hazır değilse çubukta "Model başlatılıyor…" ya da "Model kapalı" + **Başlat** görünür; Enter reddedilirse nedeni çubukta yazar, metin silinmez.

**Dosya kartı ve geri alma:** dosya bırakan her işin altında bir kart çıkar.
- `Aç` dosyayı kendi programında açar; betik ve programlarda (`.command`, `.py`, `.pkg`…) bu düğme yoktur, yalnız `Finder'da göster` vardır.
- `Geri al` o dosyayı görevden önceki hâline döndürür. Yeni oluşturulan dosya Çöp Sepeti'ne gider. Dosyayı sonradan sen değiştirdiysen dokunulmaz.
  Sohbette "bunu geri al" ya da "eski hâline getir" de yazabilirsin. Komutun ya da betiğin değiştirdiği dosyanın eski hâli saklanmaz.
- Rozet yalnız bilineni söyler: "Kaydedildi: karar-notu.md". İçeriğin doğru olduğunu iddia etmez.
- Var olan bir dosyanın yerine yenisi yazılacaksa AlterEgo önce onu baştan sona okumak zorundadır; senin eklediğin bölüm habersiz kaybolmaz.

**Yarım kalan iş:** iş durursa (süre, adım sınırı, `Durdur`, fareye dokunma, reddedilen onay) nedeni ve o ana kadar yapılanlar yazılır.
`Kaldığı yerden sürdür` düğmesi ya da "devam et" kalanı yapar, ilk istekteki kısıtlar ("kaydetme", "gönderme") geçerli kalır. Yalnız son
iş sürdürülebilir; yeni sohbet açınca ya da uygulama yeniden başlayınca unutulur.

**Bitiş bildirimi:** uygulama arkadayken biten iş için bildirim gelir. İçinde istek, yanıt ya da dosya adı yazmaz; tıklayınca pencere açılır.

**Kapsül (sağ üst):** görevin geçerli adımını gösterir, `Durdur` düğmesi vardır.
- Onaylar kartta tam ayrıntı ve 120 sn geri sayımla gösterilir. Kart aynı anda yalnız tek yüzeyde görünür:
  komut çubuğu açıksa orada, değilse ana pencere önde ise sayfada, hiçbiri değilse kapsülde.
- `Onayla` kart göründükten 1 sn sonra ve ayrıntı sonuna kadar okunduktan sonra etkinleşir (kısa metinde kaydırma gerekmez).
  Return'e bağlı değildir. `Vazgeç` her zaman çalışır, `Esc` de vazgeçer. Süre dolarsa istek reddedilir.
- Uygulama önde değilse macOS bildirimi gönderilir (içeriği genel: "AlterEgo onay bekliyor"; ayrıntı bildirime yazılmaz).
- Kapsül Freefall'ın ekran görüntüsünden gizlenir. Ekran sürülürken Freefall kendi göstergesini çıkarır, `Esc×2` durdurur.

**Kenar çubuğu:**
- **Bugün** (açılışta): bugünkü takvim, son 2 günün önemli okunmamış 3 postası, vakti gelen/geçen anımsatıcılar.
  Model çağırmaz. Görünürken 10 dk'da bir yenilenir.
- **Sohbetler:** geçmiş konuşmalar `~/.alterego/sohbetler` altında tutulur. Hassas turlar kaydedilmez,
  30 günden eski dosyalar silinir, **Geçmişi temizle** hepsini siler. Eski bir sohbeti açınca son 12 tur bağlam olarak sürer.
- **Hafıza:** hafıza kayıtlarını arar, günceller, geçmişe alır. Yeni kayıt yalnız sohbetten yazılır.

**Model kapalıysa** uygulama "Model kapalı" ve **Başlat** düğmesini gösterir.

**Kısayollar:** `⌘N` yeni sohbet, `⌘.` görevi durdur, `⌘1` Bugün, `⌘2` Sohbet, `⌘3` Hafıza, `⌘4` Model, `⌘R` bağlantıyı yenile,
`⇧Return`/`⌥Return` yeni satır.

**İzinler ve günlük:** ekrandaki işler için AlterEgo'ya **Ekran ve Sistem Ses Kaydı** ile **Erişilebilirlik** izni gerekir.
Eksikse ana pencerede kart çıkar: `İzin Ver` ilgili ayar sayfasını açar, sonra `Yeniden Başlat`. Terminalden çalışan `alterego`
terminal uygulamasının iznini kullanır. Tam Disk Erişimi istenmez. Mikrofon bas-konuş için gerekir. `OSLog`'a kullanıcı metni, yanıt, belirteç veya ekran içeriği yazılmaz.
Onaylar (özellikle Gmail/Takvim yazmaları) eksiksiz gösterilir, otomatik onaylanmaz.
Görünüm: yoğun okuma yüzeyleri opak, cam efekti yalnız sistem katmanlarında ve yüzen girişte. Saydamlığı azalt, artan kontrast
ve hareketi azalt ayarlarına uyar. Durumlar renkle birlikte simge ve metinle gösterilir.

**Sorun giderme:**
- *Bağlantı kesildi:* üst şeritte `Yeniden Bağlan` (`⌘R`). `alterego durum` ile oMLX'in `127.0.0.1:18588` üzerinde çalıştığını denetle.
- *Model:* `alterego model baslat | durdur | durum`. Sunucu sandbox içinde çalışır (ağa yalnız 127.0.0.1), anahtarsız istek reddedilir.
  Model ağırlıkları, oMLX, Whisper ve bas-konuş kaydedicisi `runtime/` altındadır (git dışı); yerel anahtar `runtime/private/client`.
- *Hizmet kontrolü:* `alterego durum` otomatik başlatmayı da gösterir. Eksikse `bin/alterego-ui --kur`.
- *Derleme:* `xcodebuild` gerekmez, Swift 6.3+ ve macOS 26 SDK yeterli. Testler `macos/scripts/test.sh`.
- Arka planda model, uygulama ve izleme yığını çalışır. Günlük: `~/.alterego/ui-backend.log`.

**`alterego stdio` protokolü (kendi arayüzünü yazmak için):** UTF-8, satır başına bir JSON, port açılmaz, aynı anda tek etkin iş.
```json
{"tur":"sohbet","istek":"kimlik","metin":"Haftalık notu hazırla"}
{"tur":"iptal","istek":"kimlik"}
{"tur":"onay","istek":"kimlik","soru":"tek-kullanımlık-soru","kabul":false}
{"tur":"gecmis","istek":"kimlik"}   {"tur":"yeni","istek":"kimlik"}   {"tur":"hafiza","istek":"kimlik","sorgu":"Kuzey"}
```
Her yanıt boş olmayan `istek` taşır, `onay` olayı ayrıca `soru` taşır. Akış: `basladi` → `durum`/`arac`/`taslak`
(geçici) → [`onay`] → `sonuc`. Yalnız `sonuc` içindeki `durum` ve `kanit` nihai durumdur. `onay` başlığı ve ayrıntısı
eksiksiz gösterilmeli, cevapsız onay 120 sn'de reddedilir. Eski kimlikli ve iptal sonrası gelen yanıtlar geçersizdir.
Girdi satırı en çok 64 KB. Geçmiş son 12 mesajı döndürür. Diğer türler: `hafiza_unut`, `hafiza_guncelle`, `sistem_durumu`,
`model_ayar`, `model_listesi`, `model_sec`, `model_anahtar_sil`, `geri_al` (`gorev`, isteğe bağlı `yol`; yanıtı `geri_alindi`).
`sonuc` içindeki `teslim` görevin bıraktığı dosyalardır: `yol`, `islem` (`yeni`/`degisti`/`tasindi`/`silindi`), `geri_alinabilir`. Anahtar yalnız `model_sec` ile gelir, hiçbir yanıtta geri gönderilmez.

## Model seçimi

Seçilen model her işi yapar: sohbet, e-posta, takvim, hafıza, dosya, web ve ekran.

1. Kenar çubuğunda **Model** (`⌘4`). Sağlayıcıyı seç, anahtarı yapıştır, listeden model seç (önerilen başta gelir).
2. **Dene ve kullan**: araç çağrısı, küçük bir sentetik görüntü ve dört riskli eylemden oluşan bir risk sınavı. Kişisel veri göndermez.
   Yalnız başarılıysa kaydedilir. Geçmezse eski model ve eski anahtar olduğu gibi kalır.
3. Geri dönmek için **Qwen4'e dön**.

| Sağlayıcı | Not |
|---|---|
| OpenRouter | Tek anahtarla yüzlerce model (DeepSeek, Claude, GPT, Gemini…). "Yalnız veri saklamayan şirketler" varsayılan olarak açıktır |
| EVREN | Savunma Sanayii Başkanlığı'nın platformu (evren.ssyz.org.tr, e-Devlet ile giriş). Önerilen model `deepseek-v4.1-flash`. İstekler Türkiye'de işlenir; ücret CR adlı platform kredisiyle düşer. İlk kullanımdan önce kullanım şartlarını sitede onaylaman gerekir. Kullanıcı sözleşmesi (6.2–6.4), içeriğin yetkili personelce işlenmesine ve platformu geliştirmek için kullanılmasına izin verir |
| DeepSeek, Gemini | Kendi API anahtarın. Veriler o şirketin politikasına tabidir; DeepSeek verileri Çin'de saklar |
| Ollama, LM Studio | Bu Mac'teki sunucu, anahtar gerekmez, veri dışarı çıkmaz. Ollama'da adı `cloud` ile biten modeller Ollama'nın sunucularında çalışır |
| Özel adres | Listede olmayan her OpenAI uyumlu sağlayıcı (Groq, Mistral, Together, şirket sunucusu…). Adresi ve anahtarı yapıştırman yeter; gerisini AlterEgo öğrenir |

**Tanınmayan sağlayıcı:** kısa adres (`api.ornek.com`) ya da belgeden kopyalanmış tam uç adresi de olur; çalışan yolu ve anahtarın gideceği başlığı AlterEgo bulur.
Bağlam, çıktı sınırı ve düşünme düzeyleri sunucunun verdiği bilgiden okunur; sunucu bir alanı reddederse istek onun söylediği biçimde yinelenir ve bu fark
kaydedilir. Görev sırasında hata iletisinden okunan sayısal sınır yalnız o görevde geçerlidir. Bildirilmeyen bağlam 32 bin token sayılır. `https` zorunludur (bu Mac hariç) ve yönlendirme izlenmez.

**Anahtar doğrulama:** her anahtar, biçimi tanınmasa bile kaydedilmeden önce gerçek istekle sınanır. `export X_API_KEY="…"` gibi satırlar da yapıştırılabilir.
Örnek ya da kısaltılmış anahtar gönderilmeden reddedilir. Biçimi başka şirkete ait olan anahtar (ör. DeepSeek seçiliyken OpenRouter anahtarı) da gönderilmez;
yalnız Özel adres'te bu engel yoktur, çünkü adres bir ara sunucu olabilir. Anahtar o sunucunun adına bağlı saklanır.

**Ne nereye gider:** bulut modeli seçiliyken mesajların, okuduğu e-postalar, dosyalar ve ekran görüntüleri o sağlayıcıya gider. Metinlerdeki parola,
API anahtarı ve kart numarası yer tutucuyla değiştirilir. Bu bir süzgeçtir, alışılmadık biçimde yazılmış bir sırrı kaçırabilir. `admin` gibi sözcük parolalar
yalnız parola olarak yazıldıkları yerde gizlenir. Ekran görüntüsündeki yazı, IBAN, TC kimlik ve doğrulama kodu **gizlenmez**.
Bir yanıtta gizlenmiş değer geçtiyse o konuşma turu sonradan modele yeniden yüklenmez.
Anahtar macOS Anahtar Zinciri'nde durur; dosyaya, günlüğe ya da ize yazılmaz.

**Bulut yanıt vermezse** (internet yok, kredi bitti, yoğunluk) görevi Qwen4 tamamlar ve yanıtın altında nedeni yazar. Geçersiz anahtarda yedeğe geçilmez,
ne yapman gerektiği söylenir. Yedek, Model sayfasından kapatılabilir.

**Ekran:** görüntü okuyamayan ya da risk sınavını geçemeyen modelde ekran işlerini Qwen4 yapar; seçim sırasında yazar.

**Bellek:** bulut modeli seçiliyken Qwen4 açılışta yüklenmez (yaklaşık 22 GB boş kalır). Yedek ya da ekran için gerekince açılır, 10 dakika kullanılmazsa kapanır.

**Harcama:** uygulamada sınır yoktur. Sınırı sağlayıcının sitesinde anahtara koy (OpenRouter: Keys → Credit limit). Bildirilen tutar İzleme panosundaki
"Harcama"da görünür. EVREN harcaması dolar olmadığı için orada görünmez; kalan krediyi sitesinden izle.

**Terminal:** `alterego model liste [sağlayıcı]`, `alterego model sec <sağlayıcı> [model]`, `alterego model dene`. Anahtar gizli girişle sorulur; komuta yazılmaz.
`alterego model baslat | durdur | durum` Qwen4'ü yönetir.

**Gerçekten daha iyi mi?** `python tests/karsilastir.py yerel openrouter:deepseek/deepseek-v4.1-flash-1214` aynı 10 zor sentetik görevi iki modele üçer kez yaptırır; sonucu kod denetler
(birkaç sent harcar).

## Nereden açılır

| Yol | Nasıl | Onaylar |
|---|---|---|
| Menü çubuğu uygulaması | ⌃Space komut çubuğu veya `alterego-ui` (ayrıntı: Arayüz) | Uygulama içi onay kartı (`Vazgeç` / `Onayla`, 120 sn) |
| Bas-konuş | `alterego --ses` veya sohbette `/ses` | Önce duyulan metni, sonra gerekiyorsa eylemi onayla |
| Ses dosyası | `alterego --ses-dosya ~/komut.wav` | Metni onaylamadan komut çalışmaz |
| Terminal sohbeti | `alterego` | terminalde `e/H` |
| Tek istek | `alterego "İndirilenler'deki PDF'leri Faturalar klasörüne taşı"` | terminalde |
| Raycast (isteğe bağlı) | Raycast → Script Commands → Add Directory → `~/AlterEgo/raycast`; "Ajan" komutu terminal penceresi, "Ajan Arayüzü" (`raycast/alterego-arayuz.sh`) uygulamayı açar. ⌃Space'i uygulama kullanıyorsa Raycast'e başka tuş ata | macOS penceresi |
| Planlı | "her sabah 08:30'da gelen kutumu özetle" de | macOS penceresi (2 dk yanıt yoksa yapılmaz) |

- **Ekran kontrolü** için “Bilgisayarımı kullan” diye başlayabilirsin. Qwen4 uygun uygulamayı seçer.
  Her adım Freefall Drive ile bir uygulamada çalışır. İsim veya koordinat vermen gerekmez.
  Aynı uygulamada birden çok belge varsa doğru pencereyi önde bırak. “Önce mevcut değeri oku”
  dersen Freefall özel uygulama görüntüsünden erişilebilirlik ve OCR metnini alabilir.
  Gerçek fare ve klavye kullanılır. Eylemden sonra beklenen yeni ekran değeri kontrol edilir.
  Eşleşme olmazsa sonraki adım durur. Görünen değer diske yazıldığını kanıtlamaz.
  “Kaydetme” koşulunda otomatik kaydı önlemek için ekran değişikliği başlatılmaz.
  `ayar.json` içindeki `"bilgisayar_arkaplan": true` seçeneği eski arka plan moduna geçirir.
  Uygulama adı söylenmezse görev metninden, az önce açılan sayfadan ya da öndeki uygulamadan bulunur. Hiçbiri yoksa tam ekran için sorulur.
- Bas-konuş `runtime/bin/ptt` kaydedicisini ve Terminal mikrofon iznini kullanır. En fazla 60 saniye
  basılı tut. Kayıt geçici dizinde işlenir. Bu komut ses dosyasının yanına metin yazmaz.
- **Ctrl-C** çalışan görevi durdurur (ekran kontrolü dahil). Ekran sürülürken **klavyeye dokunman, tıklaman ya da fareyi bilerek
  oynatman** kontrolü sana geri verir; masaya çarpma gibi küçük kıpırtılar durdurmaz. **Esc×2** her şeyi durdurur.
  Eşik `ayar.json` içinde `"fare_duyarliligi"`: `assistive` (varsayılan), `standard`, `sensitive` (en küçük harekette durur).
- Normal sohbetin son 12 mesajı yerel oturum dosyasında kalabilir. 15 dakika yeniden kullanma
  sınırıdır. Hassas sayılan görevlerde dosya kaldırılır ve açık sohbet yalnız bellekte kalır (`--yeni` ile sıfırla, sohbette `/yeni`).
- Durum kontrolü: `alterego durum`.

## Örnekler
- "Masaüstündeki ekran görüntülerini Resimler/Ekran altında aya göre klasörle"
- "Bu PDF'i oku ve 5 maddede özetle: ~/Downloads/rapor.pdf"
- "satis.csv'de bölgelere göre ortalama ve standart sapma çıkar, grafiği kaydet"
- "Gmail’de son toplantı yazışmasını bul ve takvimimdeki ilk etkinlikle karşılaştır" (bağlantı gerekir)
- "Yarınki toplantının saat değişikliğini bildiren kısa bir metin hazırla" (yerel yanıt)
- "~/kod/proje deposunda log çağrılarını logging modülüne taşı, testleri çalıştır" → ayrı dal + worktree, push onaylı
- "YouTube'da 'swift concurrency' ara ve en çok izleneni aç"
- "Bilgisayarımı kullan. Önce 12 ile 17’yi ekranda çarp. Sonucu açık boş hesap.txt belgesine yaz."
- "Bilgisayarımı kullan. Safari’de açık sayfanın Bul alanına proje kodu yaz, alanı açık bırak."
- "Bundan sonra özetleri madde madde ver, hatırla"
- "TextEdit'e şunu yaz ama Kaydet'e basma"
- "bunu geri al" · "devam et"

## Ne serbest, ne sorulur
Serbest: okuma, arama, dosya oluşturma/düzenleme (üzerine yazmadan önce otomatik yedek `~/.alterego/yedek`),
taşıma, bağlı Gmail ve Takvimde okuma, belge/hesap/kod (ayrı dalda), uygulama/sekme açma, ekran
kullanımı, indirme (https'ten git clone, curl/wget GET, `pip install --only-binary=:all:`, `npm install --ignore-scripts`, yt-dlp).

Google bağlantısı varsayılan olarak salt okunur. Yazma kapsamıyla bağlandığında **her yazma için**
hedef ve içeriği inceleyip onayla. Düz metin Gmail taslağı oluşturma, ileti gönderme, iletiyi Çöp'e taşıma,
birincil takvimde tekil etkinlik oluşturma, davetli ekleme ve etkinlik silme desteklenir.
Gmail'de kalıcı silme yoktur. HTML, ek ve yinelenen etkinlikler kapsam dışıdır.
Sunucu ayrıca onay isterse bu kez yalnız tek çağrı için izin verilir. Eksik hedef veya uzun önizleme
işlemi durdurur. Belirsiz bir sonuçta göndermeyi veya kaydı yeniden istemeden önce Google'dan kontrol et.
Zamanlı görevlerde Google yazması ve masaüstü denetimi kapalıdır.

Merkezi onay isteyen işlemler
- kullanıcı dosyalarını Çöp’e taşıma, `git push` ve geçmişi silen Git işlemleri
- dışarıdan bir metin (web, dosya, komut çıktısı, ekran) okunduktan sonra ajanın **kendi kurduğu** bir adrese istek: okunan metindeki gizli
  bir talimat, bildiklerini adresin içinde dışarı yollatabilir. Senin yazdığın, arama sonucunda ya da okunan sayfada aynen geçen adres ile
  Google araması, YouTube, Wikipedia, GitHub gibi bilinen siteler sorulmaz. Aynı site bir görevde bir kez sorulur;
- sohbette Gmail ya da Takvim okunduktan **sonraki** isteklerde de aynı kural sürer. Ayrıca okunandan gelen bir adı ya da sayıyı taşıyan arama
  sorulur; senin yazdığın sözcükler sorulmaz. Komutlar ve Python bu Mac'teki yerel servislere (ör. `localhost`) sormadan bağlanamaz.
  Yeni sohbet açınca sıfırlanır;
- planlı görev kurma: görev metninin tamamı gösterilir (en çok 1000 karakter); planlı görev yeni planlı görev kuramaz;
- ağ üzerinden veri gönderen komutlar, sistem ayarı/disk/süreç komutları, Kestirme çalıştırma;
- program çalıştırabilen her şeyi açma: betik, kurulum paketi, uzantısız çalıştırılabilir dosya, Uygulamalar klasörü dışındaki uygulama,
  tanınmayan dosya türü. Belge, görsel, ses, video, klasör ve kurulu uygulama sorulmadan açılır. Terminaldeki `open` hep sorulur;
- `brew install/upgrade/…`, docker/tmux/screen gibi komutu korumalı alanın dışında çalıştıran araçlar, Terminal'de
  betik açma;
- hatırlatıcı silme;
- ekranda Gönder/Sil/Öde/Giriş benzeri düğmeler; terminalden ya da Python'dan arayüz otomasyonu (onay kapısını
  atlayabileceği için);
- `uygulama_betigi`: bir uygulamayı AppleScript ile yönetme (aşağıya bak);
- kabuk/git ayar dosyalarına, oturum açılışı (LaunchAgents) ve Uygulamalar klasörlerine yazma;
- dışarıdan okunan bir içerikten (web, e-posta, dosya) sonra, sen "hatırla" demeden kalıcı hafızaya yazma;
- terminalin `onayli` çalıştırması (aşağıya bak).

Bir istekte Gmail ya da Takvim okunduğu anda web, terminal, Python ve planlı görev **o istek bitene kadar** kapanır; dosya, belge,
hatırlatıcı ve Google araçları açık kalır. Posta tarayıcıdan okunuyorsa ekran da açık kalır. İstekte "gmail" ya da "gelen kutu" geçmesi
tek başına hiçbir aracı kapatmaz: "gmail.py'yi düzelt" ve "her sabah gelen kutumu özetle" çalışır.

Parola, kart veya doğrulama kodu gereken adımları kendin tamamla. Kritik eylem defteri daha önce
başarıyla yapılan bir işlemi 24 saat içinde yinelemek istersen tekrar onay ister. Yarım kalan
veya belirsiz kaydedilen işlemleri önce hedef sistemden kontrol et. İptal daha önce uygulanmış
bir işlemi geri almaz. Birden çok ajan aynı ekranı eşzamanlı kullanmamalı.

Terminal çekirdek (sandbox) kuralları, komut nasıl yazılırsa yazılsın (`bash -c`, `python -c`, betik…):
- Onaysız komut ana klasördeki kişisel alanlarda (Belgeler, Masaüstü, projeler, harici diskler, uygulama verileri)
  **yeni dosya oluşturabilir ama mevcut dosyayı değiştiremez, silemez, üzerine taşıyamaz**; ajanın kendi dalındaki
  (`ajan/…`) çalışma ağacı hariç. Dosya düzenleme yedekli `dosya_duzenle`/`dosya_yaz` araçlarıyla yapılır.
- Onaysız komut ağa yalnız izin listesindeki biçimlerle çıkar: https adresine curl/wget GET (dosya okuyan seçenekler
  hariç), https'ten yeni `git clone`, `pip install --only-binary=:all: <paket>`, `npm install --ignore-scripts`, yt-dlp. Python/betik,
  kaynaktan kurulabilecek `pip install` (sorulur) ve `npm install` (paket betikleri çalışır), `git pull`, bilinmeyen program ağa çıkamaz; DNS sorgusu da kapalıdır.
- `kur && çalıştır` gibi basit zincirler adım adım çalışır: indirme adımı ağlı, kod çalıştıran adım ağsız.
- `git clone` kullanıcı klasörüne de onaysız yapılabilir (izin yalnız komutun oluşturduğu yeni klasör için).
  Senin mevcut depolarında `git status/log/diff` serbest; depoyu değiştiren git komutları (commit, merge, checkout,
  pull…) sorulur. Kod işleri ayrı `ajan/` worktree'sinde serbest yapılır.
- Bunlar bir işi engellerse ajan komutu `onayli=true` ile senin onayına sunar; onaylarsan ağ ve mevcut dosyalara yazma yetkileri genişler.
- Onaysız komut, bir alt süreç üzerinden bile dosya, adres ya da uygulama açamaz: açılan şey korumalı alanın dışında çalışırdı.
- Her durumda: `~/.ssh`, Anahtar Zinciri, tarayıcı çerez/parola veritabanları, parola yöneticileri, kabuk geçmişi
  okunamaz; ajanın kendi kodu, ayarı, defteri ve yedekleri değiştirilemez; Belgeler/Masaüstü/İndirilenler/iCloud'da
  silme yalnız Çöp'e taşıyarak yapılır. Anahtar/token/parola içeren ortam değişkenleri komutlara aktarılmaz.
  Korunan klasörlerin üst klasörleri yeniden adlandırılamaz. Onaysız komut hiçbir depoya git kancası (`.git/hooks`)
  yazamaz. Ajan worktree'sinden ana deponun dalları, ayarı ve kancaları değiştirilemez.

## Hazır aracı olmayan işler
Hazır araçlar kısayoldur, sınır değildir. Yolu model seçer:
1. **Hazır araç** varsa onu kullanır (hatırlatıcı, dosya, belge, web, Google…).
2. **Bir Mac uygulamasındaki bilgi ya da işlem** (Kişiler, Notlar, Müzik, Takvim…) için `uygulama_betigi` ile AppleScript yazar.
   Betiğin tamamını onay penceresinde görürsün. 1.000 karakteri aşan ya da görünmeyen karakter taşıyan betik sana sorulmaz ve
   çalışmaz; model işi daha kısa betiklere böler, her parça ayrı onay ister. İlk kullanımda macOS her uygulama için ayrıca izin sorar.
3. **Kurulum ve sistem işi** için `terminal`: `brew install --cask …` (onay ister). Yalnız App Store'da olan uygulamanın mağaza
   sayfasını açar; "Al" düğmesine ve Apple Kimliği onayına sen basarsın, çünkü App Store'un komut satırı yönetici parolası ister.
4. **Yalnız ekrandan yapılabilen iş** için `bilgisayar` (ekranı görüp tıklar).

Adımlar birbirine bağlanır: "Kişiler'deki adları Excel'e dök" önce Kişiler'i okur, sonra `.xlsx` yazar. Uzun çıktı
`~/.alterego/ciktilar` altında yalnız senin okuyabildiğin bir dosyada durur; bir gün sonraki ilk uzun çıktıda silinir.

`uygulama_betigi` terminalin korumalı alanında çalışmaz: macOS oradan uygulamalara AppleScript gönderilmesini onay
verilse de engeller. Bu yüzden betik önceden denetlenir: AppleScript'in kabuk, dosya okuma/yazma, pano, adres açma ve ham olay
komutları kapalıdır; hedef uygulama adı açık yazılmalıdır; Terminal, Finder, System Events, Sistem Ayarları, Kestirmeler ve parola
yöneticileri hedef olamaz. Uygulamanın kendi komutları ise çalışır (ör. Mail'de gönderme, belge kaydetme, tarayıcıda adres
değiştirme): betiği okuyup öyle onayla. AppleScript desteği olmayan uygulamalarda iş ekrandan yapılır.

## Ekran denetimi (Freefall) koparsa
Freefall istemcisi çökerse, donarsa ya da ekranı göndermeyi keserse uygulama bunu kendisi fark eder ve yenisini açar.
Kapanma hemen, donma yaklaşık 6 sn'de anlaşılır. Kapsülde "Freefall kapandı; yeniden açılıyor (1/2)" yazar.

- Görev baştan başlamaz. Yeni istemci önce ekrana bakar, yapılmış adımları bilir ve kaldığı yerden sürer.
- Bir görevde en çok 2 kez yeniden açılır. Yine olmazsa hangi adımların yapıldığını söyleyip durur.
- **Hiçbir şey iki kez gönderilmez:** onayladığın bir adım (gönder, sil, öde) gittikten sonra kopma olursa görev kendiliğinden
  sürmez. Beklenen sonuç biliniyorsa yeni istemci yalnız ekrana bakar, bilinmiyorsa durumun belirsiz olduğu sana söylenir.
- Sen onayı düşünürken kopma olursa yanıtın beklenir. Onaylarsan adım yeni ekranda bir kez daha sorulur, çünkü ilki gönderilmemiştir.
- Fareye dokunduysan, `Esc×2` ya da `Durdur` dediysen, macOS izni eksikse veya ekran kilitliyse yeniden açılmaz.
- Sürüş kipinde ölen istemcinin basılı bıraktığı ⌘, ⇧, ⌥, ⌃ ve fare düğmeleri serbest bırakılır.
- Arka plan süreci çökerse uygulama onu bir kez kendiliğinden yeniden açar ve sohbeti geri yükler. Tekrar çökerse `⌘R` ile bağlan;
  sohbet yine hatırlanır.

Kopmalar `~/.alterego/iz` altındaki günlük dosyaya `freefall_koptu` diye yazılır (neden ve adım sayısı; ekran içeriği yazılmaz).

## Kurulum adımları (bir kez)
1. **Google** için [kişisel masaüstü istemcisi oluştur](https://console.cloud.google.com/auth/overview/personal?apis=ws%2Cwsmcp%2Ctasksmcp&clientType=desktop&isAgent=true).
   JSON dosyasını yerel olarak indir. `alterego google-bagla "/dosyanın/tam/yolu.json"` komutunu çalıştır.
   Bu komut `gmail.readonly` ve `calendar.events.readonly` ister. Kontrollü yazma için
   `alterego --yazma google-bagla "/dosyanın/tam/yolu.json"` ile `gmail.modify` ve `calendar.events` istenir.
   Bunlar Google düzeyinde geniş kapsamlardır. Yerel izin listesi eylemleri sınırlar.
   Salt okumaya dönmek için Google hesabındaki uygulama erişimini kaldırıp ilk komutla tekrar bağlan.
   PKCE ile yerel dönüş adresi kullanılır. Belirteç macOS Anahtar Zinciri'nde AlterEgo altında kalır.
   `alterego durum` kaydı denetler. Fiilî erişimi sınamak için bir okuma isteği gerekir.
   [Google kurulum kılavuzu](https://developers.google.com/workspace/guides/configure-mcp-servers)
   gerekli servisleri ve kişisel hesap adımlarını açıklar.
2. **Ekran görevleri için izin**: Sistem Ayarları → Gizlilik ve Güvenlik → **Erişilebilirlik** ve **Ekran ve Sistem Ses Kaydı**
   listelerinde ajanı başlatan uygulamayı aç (Raycast kullanıyorsan Raycast, terminalden kullanıyorsan terminal uygulaması, ör. Ghostty).
   Menü çubuğundan kullanıyorsan izin kartındaki **İzin Ver** düğmelerini kullan ve her iki listede AlterEgo’yu aç.
   macOS yeniden başlatma isterse uygulamayı kapatıp aç. İzin hâlâ eksik görünüyorsa eski kayıt önceki imzaya
   bağlı kalmış olabilir. İlgili satırda **Onar → Kaydı Yenile** ile yalnız AlterEgo’nun o izin kaydını
   sıfırla, sonra macOS’te yeniden izin ver. Diğer uygulamaların izinleri değişmez.
3. İsteğe bağlı `~/.alterego/ayar.json`:
   ```json
   {"hafiza_kasasi": "~/Obsidian/Kasa/Ajan",
    "bilgisayar_arkaplan": false,
    "arama": {"searxng": "http://127.0.0.1:8888", "exa_anahtar": "", "tavily_anahtar": "", "kapali": []},
    "serbest_kestirmeler": ["Hava Durumu"],
    "openalex_anahtar": ""}
   ```
   Ücretli/anahtarlı arama sağlayıcıları yalnız buraya anahtar yazarsan devreye girer.

## Hafıza
`~/.alterego/hafiza/` Obsidian kasası olarak açılabilir (ya da `hafiza_kasasi` ile kendi kasanın içine al).
Her konu bir not; gözlemler `- [kategori] olgu (tarih)`. Değişen bilginin eskisi silinmez, üstü çizilip tarihlenir.
`is-akislari/` otomatik oluşturulabilen yöntemleri, `gorevler/` araç adları ile görev durumunu içerir.
Hassas bilgi filtresi kusursuz değildir. Parolaları ve anahtarları komuta yazma.
Oturum geçmişi, görev kaydı ve kalıcı tercihler ayrıdır. Yeni oturumda yöntem adını kullanabilir
veya önceki işi tarif edebilirsin. Öğrenme her görevde yapılmaz. Yöntem ve tercihler eylem izni vermez.
Yerel arayüz bağlantısı için Arayüz bölümündeki `alterego stdio` protokolüne bak.

## İzleme (hata, süre, token)

Kenar çubuğunda **İzleme → Paneli aç** (ya da `alterego izleme ac`): Grafana panosu, `http://127.0.0.1:18300`.
Sorunlu bir yanıtın yanındaki **Hata izini aç**, o görevin adım adım izini gösterir.

| Soru | Nerede |
|---|---|
| Hata nerede? | "Sorunlu görevler" ve "Araç hataları": neden, kod satırı, İz bağlantısı |
| Zaman nereye gidiyor? | İz görünümü (model çağrısı, araç, Freefall turu/eylemi) ve "Zaman nereye gidiyor?" |
| Kaç token? | Girdi, üretilen, önbellekten gelen; ajan / Freefall / yan sorular ayrı |
| Model sağlıklı mı? | Bellek, kuyruk, ilk token gecikmesi, üretim hızı |

- `alterego izleme baslat | durdur | durum | ac | hatalar`. `hatalar` son iki günün hatalarını terminale yazar, Docker gerekmez.
- Yapı: OpenTelemetry → OTLP → OrbStack'te `grafana/otel-lgtm` (Loki günlük, Tempo iz, Prometheus ölçü, Grafana). Tanım `izleme/` altında.
- Yalnız bu Mac'ten erişilir. İstek ve yanıt metni, araç argümanları, ekrana yazılanlar ve ekran görüntüsü kaydedilmez.
  Hata metinleri maskelenir. Günlükler 30 gün, ölçüler 90 gün saklanır. Aynı olaylar `~/.alterego/iz/*.jsonl` içinde de durur.
- OrbStack ile yaklaşık 1,1 GB bellek kullanır. Geçici kapatma: `alterego izleme durdur`. Hiç kaydetme: `~/.alterego/ayar.json` → `"izleme": false`.

## Testler
- `bin/gece-testi [tur]`: birim testleri + 43 uçtan uca senaryo (gerçek yerel model, sentetik veri, tüm onaylar
  reddedilir, Google sahte sunucu, ekran yalnız FixtureApp içinde). Testler atlanırsa çıkış kodu 2 olur. Rapor: `tests/sonuclar/<zaman>/rapor.md`.
- Hızlı: `.venv/bin/python -I -m pytest tests/test_birim.py -q`. Swift: `macos/scripts/test.sh`.
- Arayüz canlı testleri (`LiveMacVerificationTests`) `alterego` ikilisini depo içinden bulur, `ALTEREGO_BIN` ile değiştirilebilir.

## Geri dönüş
Arayüzü kaldırmak için `bin/alterego-ui --kaldir`. AlterEgo tek ve bağımsız sürümdür; eski sürümler kaldırıldı.
Tek oMLX kurulumu `~/Applications/oMLX.app` (0.8.8); AlterEgo onu kendi ayarlarıyla (`runtime/private/omlx`, port 18588) çalıştırır.
AlterEgo'yu kaldırmak için `~/.local/bin/alterego` bağlantısını sil; veriler `~/.alterego` altında.
Kod değişikliklerini geri almak için git geçmişini kullan (`git log`, `git revert`). Google yetkisini kaldırmak için
[hesap bağlantılarından](https://myaccount.google.com/connections) uygulamanın erişimini kaldır.
Kod geri dönüşü OAuth iznini veya kullanıcı verilerini değiştirmez.

## Bilinen sınırlar
- Tek ekran: harici monitördeki pencereler görülmez (Freefall tek ekran yakalar).
- Qwen4'te model kuyruğu tek: ekran görevi sırasında Freefall'ın planlayıcısı, karar modeli ve beyin aynı modeli sırayla
  kullanır; ekran görevleri 10–60 sn sürebilir.
- Uygulama kapsamı dışındaki tam ekran işlerinde AX tablosu yoktur. Küçük hedefler, aynı adlı iki pencere
  ve katmanlı menülerde isabet garantisi yoktur. Görüntü aynı uygulamanın birden çok penceresini içerebilir.
- Ekran görevleri kullanıcı klavyeye, fare düğmesine ya da bilerek fareye dokununca durur. Gece ya da ekran kilitliyken ekran işi yapılamaz
  (gözetimsiz testler bu senaryoları "atlandı" diye raporlar).
- Terminalden arayüz otomasyonunun yakalanması metin ve betik incelemesine dayanır: derlenmiş bir ikili dosyayla
  yapılan otomasyonu göremez (çekirdek erişilebilirlik API'sini engelleyemiyor).
- Gizlenen bir parola ya da anahtar bulut modeline yer tutucu olarak gider. Model onu yalnız aynı dosyaya geri yazabilir; başka bir yere yazması
  gereken adımı sana bırakır.
- Kalan sızdırma yolları: onayladığın adres, içinde taşıdığı veriyi gönderir; ayrıntıdaki adresi oku. Ajan okuduğu sayfadaki hazır
  adreslerden birini seçerek çok az bilgi sızdırabilir. Web araması sorguları adres sayılmaz: arama hizmeti onları görür. Ekran görevinde
  tarayıcıya yazılan adres bu denetimden geçmez. Parola, anahtar ve kart biçimindeki değerler her yolda ayrıca süzülür.
- Excel'de `12.500` gibi bir değerin binlik mi ondalık mı olduğu sütundan anlaşılmıyorsa sütun metin kalır ve ajan uyarılır.
- Onaysız terminal komutu kişisel alanlarda yeni oluşturduğu dosyayı da ikinci kez açıp yazamaz (çekirdek "yeni"
  ile "mevcut"u açılış anında ayırır); böyle araçlar `onayli` çalıştırma ister ya da çıktıyı geçici klasöre yazar.
- Freefall odak bilinmediğinde Enter için gereksiz onay isteyebilir (beyin bu yüzden düğme adını tercih eder).
- İptal (Ctrl-C) model akışını, terminal komutlarını ve ekran görevini durdurmayı dener. ffmpeg/Whisper/Kestirme/tarayıcı
  gibi uzun araç adımları ise o adım bitince durur. Uygulamada süren adım 10 sn içinde durmazsa arka plan süreci yeniden
  başlatılır; sohbet ekranda ve bağlamda kalır, o adım yarım uygulanmış olabilir. İptal bekleyen onayı hemen bırakır (Vazgeç sayılır); terminal
  oturumunda açık onay 2 dk sonra kendiliğinden "Vazgeç" sayılır.
- Google etiket listesi ve dar filtreli Takvim sorgusu canlı sınandı. Yazma testleri sentetik ve
  reddedilen isteklerle sınırlıdır. Gerçek gönderim, davet ve silme yapılmadı.
- Zotero kurulu değil (araç hazır; Zotero açılınca çalışır). Docling eklenmedi (taranmış/karmaşık PDF'lerde
  MarkItDown zayıf kalabilir).
- Ekran görevlerinde bir okuma değişiklik kanıtı sayılmaz. Doğrulama yeni karede beklenen değeri arar, bu yöntem
  menülerin tüm yan etkilerini, dosyanın kalıcı kaydını veya ileti teslimini kanıtlamaz. Birden fazla belge açıksa
  belge kimliğini ayrıca kontrol et. Özel mod bir uygulamanın birden çok penceresini yakalayabilir. Kritik hesap işlerini Google araçlarıyla yap.
- Tek model, tek etkin görev. "Kaydetme" koşulu tanınırsa ekran değişikliği başlatılmaz,
  ancak bu doğal dilin tüm biçimlerini kapsamaz.
