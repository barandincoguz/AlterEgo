# Model sağlayıcıları — tasarım (23 Aralık 2026)

## Neden

Kullanıcının sözü: "zekası yeterince akıllı gelmedi … deepseek v4.1 gibi modelleri entegre edip daha kusursuz işler çıkarmaya çalışıyorum."

AlterEgo bugün yalnız bu Mac'teki Qwen4 (oMLX) ile çalışır. DeepSeek V4.1 Flash yaklaşık 510 GB'tır, bu Mac'e sığmaz ve ancak
bulutta çalışır. Başarı ölçüsü daha çok seçenek değil, **aynı gündelik işlerin daha sık doğru bitmesidir**.

## Kullanıcının kararları

1. Sağlayıcı ve model seçilebilir olacak ("herhangi bir provider ile ve modellerle").
2. Seçilen model **her işi** yapar: sohbet, e-posta, takvim, hafıza, dosya, web ve ekran görüntüleri dahil ("hepsi").
   Bu karar, önceki "bulut modeli yok" kararının yerine geçer.
3. AlterEgo'nun kendi bağlantı katmanı yazılır (1. yaklaşım).
4. Süren kurallar:
   - Ücretli servis onaysız açılmaz. Onay, kullanıcının anahtarı kendisinin girmesi ve modeli seçmesidir.
   - Az koruma: yeni onay adımı eklenmez. Gönderme, silme, ödeme, davet ve push onayları aynen kalır.
   - Sırlar korunur, anahtarlar hiçbir çıktıda görünmez.
   - Arayüz ve bütün mesajlar Türkçedir.

## Hedefler

- Kullanıcı uygulamadan sağlayıcı seçer, anahtarı yapıştırır, modeli listeden alır ve bir sonraki görevde onu kullanır.
- Ajan döngüsü, yan sorular (hafıza çelişkisi, iş akışı özeti), zamanlı görevler ve Freefall aynı modeli kullanır.
- Bulut çalışmazsa iş yarıda kalmaz, Qwen4 devralır.
- Hangi modelin yanıt verdiği, kaç token ve (bildiriliyorsa) kaç dolar harcadığı görünür.
- Qwen4 seçiliyken davranış bugünküyle aynıdır.

## Hedef dışı

- İşe göre otomatik model seçimi, profil başına ayrı model, iki modelin birlikte çalışması.
- Claude, Gemini ya da başka servislerin kendi özel API biçimleri. Bunlara OpenRouter ya da OpenAI uyumlu adresleri üzerinden erişilir.
- Konuşma tanıma (Whisper), vektör dizini (E5) ve OCR'ın buluta taşınması. Üçü de Mac'te kalır.
- Uygulama içi harcama sınırı. Sınır, sağlayıcının anahtar ayarından konur; uygulama bunu anahtar ekranında önerir.

## Olursa başarısız sayılacağı şeyler

- Kullanıcının anlamadan başka bir modele ya da veri saklayan bir şirkete geçmesi.
- Bulut hatasında aynı eylemin iki kez yapılması.
- Anahtarın günlüğe, ize, ekrana, alt süreç ortamına ya da ajanın okuyabildiği bir dosyaya düşmesi.
- Model değişince onay ya da korumaların gevşemesi.

## Yaklaşımlar

| Yol | Artısı | Eksisi |
|---|---|---|
| **1. Kendi bağlantı katmanımız (seçilen)** | Her sağlayıcı ve yerel sunucu; yeni servis yok | Sağlayıcı farklarını biz yazar ve test ederiz |
| 2. Yalnız OpenRouter | En kısa iş, tek anahtar | %5,5 kart komisyonu; doğrudan DeepSeek ya da Ollama yok |
| 3. LiteLLM | Farkları hazır çözer | Sürekli açık bir servis; paketi 2026'da iki kez anahtar çalan kodla yayımlandı |

## Tasarım

### Sağlayıcılar

Bir sağlayıcı kaydı şunlardan oluşur: ad, adres, anahtar gerekip gerekmediği, model listesinin nasıl okunduğu, istek farkları.
Hazır gelenler: **Bu Mac (Qwen4)**, **OpenRouter**, **DeepSeek**, **Gemini** (OpenAI uyumlu adresi), **Ollama**, **LM Studio** ve **Özel adres**.

**OpenAI ve Claude modelleri OpenRouter üzerinden gelir.** OpenAI'nin kendi `chat/completions` ucu GPT-5.4'ten beri araçlarla birlikte
yalnız `reasoning_effort: none` kabul ediyor (OpenAI geçiş kılavuzu, 23 Aralık 2026'da okundu). Doğrudan bağlansa düşünmeden çalışırdı.
Düşünen bir OpenAI bağlantısı ayrı bir bağdaştırıcı ister ve bu sürümde yoktur.

- Hepsi OpenAI `chat/completions` biçimini akışla kullanır. Yeni bir hazır sağlayıcı eklemek tek kayıt eklemektir.
- Adres kuralı: `https://`, ya da yalnız `127.0.0.1`/`localhost` için `http://`. Yönlendirme izlenmez.
- Model adları ve fiyatlar koda yazılmaz, sağlayıcının listesinden okunur. Tek istisna, ilk kurulumda öne çıkarılan öneridir:
  OpenRouter'da `deepseek/deepseek-v4.1-flash-1214`, DeepSeek'te `deepseek-flash`. İkisi de bugün aynı 14 Aralık sürümüdür.
  OpenRouter'ın `deepseek/deepseek-v4.1-flash` adı 10 Eylül sürümünü gösterir, bu yüzden önerilmez.

### Seçim ve anahtar

- Seçim `~/.alterego/ayar.json` içinde durur. Bu dosyayı ajan okuyamaz ve değiştiremez; model kendi sağlayıcısını değiştiremez.
- Anahtar macOS Anahtar Zinciri'nde, `AlterEgo` servisinde sağlayıcı başına ayrı durur. Google anahtarıyla aynı yöntemdir.
- Uygulama anahtarı arka uca var olan özel boruyla bir kez iletir. Arka uç geri göndermez, yalnız "kayıtlı" der. Ortam değişkenine yazılmaz.
- Seçim görev başında okunur, süren görevin ortasında değişmez.

### Yetenekler ve "Dene"

Her model için üç bilgi tutulur: **araç kullanabiliyor mu**, **görüntü okuyor mu**, **bağlamı kaç token**.
- Sağlayıcı listesi bildiriyorsa oradan gelir.
- Bildirmiyorsa **Dene** düğmesi öğrenir: bir araç çağrısı ve küçük sentetik bir görüntü içeren kısa bir istek. Kişisel veri içermez.
- Seçim ancak Dene başarılıysa kaydedilir. Böylece yanlış anahtar ya da biten kredi görev sırasında değil, burada görülür.

| Eksik yetenek | Davranış |
|---|---|
| Araç yok | Seçilemez, nedeni yazılır |
| Görüntü yok ya da risk sınavı geçilmedi | Seçilebilir; ekran işlerini Qwen4 yapar ve bu seçimde söylenir |
| Bağlam bilinmiyor | 32K varsayılır |

Bağlam kısaltma eşiği etkin modelin bağlamına göre hesaplanır, üst sınırı 128K'dır (maliyet ve gecikme için).

### Düşünme düzeyi

Bugünkü üç profil korunur: hızlı → düşük, genel → yüksek, derin → modelin desteklediği en yüksek düzey. Düşünmeyi desteklemeyen modele bu alan gönderilmez.

Bazı sağlayıcılar düşünme metninin sonraki isteklerde geri gönderilmesini ister. DeepSeek, araçlı isteklerde önceki **bütün** turlar için bunu
şart koşar, yoksa 400 döner. Bu yüzden:
- Görev içinde düşünme alanı (`reasoning_content` ya da `reasoning_details`) mesajda saklanır ve değiştirilmeden geri gönderilir.
- Araç çağrılarındaki tanınmayan ek alanlar da (Gemini'nin düşünce imzası gibi) aynen geri gönderilir.
- Önceki görevlerden kalan sohbet geçmişinde bu metin yoktur ve diske yazılmaz. **Yalnız bulut modellerinde** geçmiş, yardımcı turu olarak değil, tek bir
  "önceki konuşma" bağlamı olarak gider. Qwen4'e bugünkü gibi ayrı turlar olarak gider; yedeğe geçişte istek bu biçime çevrilir.
- Düşünme metni kullanıcıya gösterilmez, günlüğe ve ize yazılmaz. Model değişince atılır.

### Veri saklama

- OpenRouter isteklerinde varsayılan olarak yalnız veri saklamayan uçlar kabul edilir (`provider.zdr: true`, `data_collection: "deny"`).
  Ayar ekranındaki anahtarla kapatılabilir. Böyle bir ucu olmayan model listede işaretlenir ve ayar açıkken seçilemez.
- **Aynı şart Freefall isteklerine de eklenir.** Freefall'ın bugünkü OpenRouter bağlantısı bunu göndermiyor; eklenmezse ekran görüntüleri başka yere gidebilir.
- DeepSeek doğrudan seçilirse bir kez bilgi verilir: politikasına göre veriler Çin'de saklanır, API verisinin eğitimde kullanılmayacağına dair açık bir güvence bulunamadı.
- Gemini ve Özel adres için ekran, verinin o şirketin kendi politikasına tabi olduğunu söyler ve doğrulanmamış bir güvence vermez.
  Ollama ve LM Studio bu Mac'teyse "Mac'ten çıkmaz" yazar; Ollama'nın `cloud` modelleri bunun dışındadır.
- **Sırlar buluta gitmez:** metinlerdeki API anahtarı, özel anahtar, parola ve kart numarası yer tutucuyla değiştirilir (`⟦SIR-1⟧`).
  - Yer tutucu tablosu yalnız görev süresince bellektedir. Konuşma geçmişine gerçek değer değil `[gizli değer]` yazılır.
  - Qwen4 dışındaki her seçimde açıktır: bu Mac'teki bir sunucu da isteği başka yere aktarabilir.
  - Güçlü biçimli sır her yerde, sözcük parola yalnız parola olarak yazıldığı yerde gizlenir (kod işleri bozulmasın).
  - Model bir dosyayı geri yazarsa (`dosya_yaz`, `dosya_duzenle`) gerçek değer yerine konur; dosyaya maske yazılmaz.
  - Yer tutucu başka bir araca (e-posta, web, terminal, ekran) giderse çağrı çalışmaz ve model o adımı kullanıcıya bırakır.
  - IBAN, TC kimlik ve doğrulama kodu **maskelenmez**: "faturadaki IBAN'ı bul" gibi işler bunlara bağlıdır ve kullanıcının kararı "hepsi"dir.
  - Ekran görüntüsündeki yazı maskelenemez; ayar ekranı bunu söyler.
- E-posta içeriği okunduktan sonra ekranın ve dış adreslerin kapanması aynen sürer. Model sağlayıcısı bu kuralda dış adres sayılmaz.

### Yedek: Qwen4

- **Ne zaman:** bağlantı kurulamadı, akış koptu, 402 (kredi bitti), 429 ya da 5xx iki kısa denemeden sonra sürüyor.
- **Ne olur:** o model çağrısı Qwen4 ile yeniden yapılır ve görev onunla biter. Araçlar yalnız eksiksiz bir yanıttan sonra çalıştığı için hiçbir eylem iki kez yapılmaz.
  Bağlam 32K'ya sığacak biçimde kısaltılır.
- **Kullanıcı ne görür:** yanıtın altında tek satır, örneğin "ⓘ OpenRouter kredisi bitti, bu yanıtı Qwen4 hazırladı."
- **Yedeğe geçilmeyen durum:** geçersiz anahtar (401/403) ve geçersiz istek (400/422). Bunlar açık bir hatadır ve düzeltme yolu söylenir.
- Freefall görevi ortasında hata olursa o ekran adımı durur. Ajan ekranın son durumunu okuyup kalan işi Qwen4 ile planlar; yapılmış adımı körlemesine tekrarlamaz.
- Yedek, ayardan kapatılabilir.

### Yerel modelin belleği

Bulut modeli seçiliyken Qwen4 açılışta yüklenmez ve yaklaşık 22 GB bellek boş kalır. Yedek ya da görüntü için gerektiğinde başlatılır ve kapsül
"Qwen4 başlatılıyor" der. 10 dakika kullanılmazsa kapanır. Bu Mac (Qwen4) seçiliyken davranış bugünküyle aynıdır.

### Freefall

- Planlayıcı ve karar modeli, seçilen sağlayıcının Freefall'daki karşılığına bağlanır (`openrouter`, `deepseek`, `openai-compatible`).
- "Yalnız yerel oMLX" kilidi, "yalnız seçili sağlayıcının adresi" kilidine dönüşür.
- Risk kararı, onay kapısı ve kayıt politikası değişmez. Risk kararı alınamazsa bugünkü gibi onay sorulur.
- **Risk sınavı:** görüntü okuyan bir model ilk seçildiğinde Dene, ona sentetik risk örnekleri de sorar (gönder, sil, satın al ve zararsız eylemler).
  Riskli bir örneği zararsız sayarsa seçilebilir, ama ekran işlerini Qwen4 yapar. Sonuç model başına saklanır.
- Planlayıcı ve karar modeli bulutta düşük düşünmeyle başlar. Freefall'ın OpenRouter ve DeepSeek bağlantıları düşünmeyi bugün tümden kapatıyor;
  kapalı ile düşük arasındaki seçim başarı ve süre ölçülerek yapılır.
- Tek kuyruğa göre ayarlanmış sınırlar (üst üste istek kapalı, 18 sn karar süresi) bulutta ölçülür ve yalnız ölçüm iyileşme gösterirse değiştirilir.

### Arayüz

Kenar çubuğundaki "Model" satırı etkin modeli gösterir ve tıklanınca sayfayı açar:

```
Model
  Sağlayıcı   [ OpenRouter            ▾ ]
  Anahtar     [ ••••••••  kayıtlı ] [Değiştir] [Sil]
  Model       [ ara…  deepseek/deepseek-v4.1-flash-1214 ▾ ]
              araç ✓   görüntü ✓   bağlam 1M   fiyat (listeden)
  [✓] Yalnız veri saklamayan şirketler
  [✓] Bağlantı olmazsa Qwen4'e geç
  Mesajların, e-postaların, dosyaların ve ekran görüntülerin bu sağlayıcıya gider.

              [ Dene ve kullan ]     [ Qwen4'e dön ]
```

- Görev sürerken seçim kapalıdır.
- Bulut seçiliyken durum satırı "Model kapalı / Başlat" yerine bağlantıyı gösterir: "Bağlı", "Anahtar geçersiz", "Kredi bitti", "İnternet yok".
- Aynı işlemler terminalde de vardır: `alterego model liste | sec | dene`. Anahtar gizli girişle alınır, komut satırına yazılmaz.
  Var olan `baslat | durdur | durum` yerel modeli yönetmeyi sürdürür.

### İzleme

- Her model çağrısı sağlayıcı, model adı, token ve yedeğe geçiş nedeniyle kaydedilir. Sağlayıcı maliyet bildiriyorsa (OpenRouter) dolar da yazılır.
- Panoya model seçici, "Harcama" ve "Yedeğe geçiş" eklenir. Maliyet bildirmeyen sağlayıcıda dolar gösterilmez, tahmin yazılmaz.
- oMLX'e özgü paneller (bellek, kuyruk) yalnız yerel model çalışırken doludur.

### Hatalar

Sağlayıcı hataları tek bir hata türüne çevrilir ve kod taşır (bugünkü `"oMLX 400"` metin araması kalkar). Kullanıcı ham JSON değil, ne yapacağını görür:
"OpenRouter kredin bitti. Kredi ekle ya da Model bölümünden başka model seç."

## Gerçekten daha akıllı mı?

İlk bulut modeli bağlanınca aynı 10 sentetik gündelik görev iki modele yaptırılır: başarı, süre, token ve maliyet yan yana verilir. Kişisel veri kullanılmaz,
harcama birkaç sentliktir ve kullanıcı anahtarını girdikten sonra, onun onayıyla çalışır. Yeni model daha çok iş bitirmiyorsa bu açıkça söylenir.

## Doğrulama

- Sahte sağlayıcı sunucusuyla: akış, araç çağrısı, düşünme metninin geri gönderilmesi, 400/401/402/429/5xx, kopan akış, yönlendirme, yedeğe geçiş,
  eylemin iki kez yapılmaması, `.env` dosyası düzenlenince gerçek değerlerin korunması, anahtarın hiçbir çıktıda görünmemesi, `zdr` alanının hem ajanda hem Freefall'da bulunması.
- Qwen4 isteğinin bugünküyle bire bir aynı kaldığını gösteren test.
- Var olan Python, Swift ve Freefall testleri.
- Gerçek sağlayıcıyla doğrulama ancak kullanıcının anahtarıyla yapılabilir.

## Uygulayana bırakılanlar

Dosya ve sınıf bölünmesi, protokol mesajlarının adları, liste önbelleği, tam metinler, Dene isteğinin biçimi, bekleme süreleri.

## Benim verdiğim kararlar

Kullanıcı bunları söylemedi; belgeyi okurken değiştirebilir.
1. OpenAI doğrudan değil, OpenRouter üzerinden.
2. Veri saklamayan şirket şartı varsayılan açık.
3. API anahtarı, parola ve kart maskelenir; IBAN, TC kimlik ve doğrulama kodu maskelenmez.
4. Bulut seçiliyken Qwen4 kapalı durur, gerektiğinde açılır.
5. Bulut hatasında Qwen4'e geçiş varsayılan açık ve yanıtta görünür.
6. Görüntü okuyamayan ya da risk sınavını geçemeyen modelde ekran işlerini Qwen4 yapar.
7. Uygulama içi harcama sınırı yok; sınır sağlayıcının anahtarına konur.

## Ek: tanınmayan sağlayıcılar (23 Aralık)

Kullanıcı isteği: "bilmediğimiz providerlar da olabilir ona göre genel bir kod yaz … bilmediğimiz bir key gelince bile validate etmemiz lazım". EVREN ilk örnek; ona özel kod yok, yalnız `HAZIR` kaydı var.

- **`uyum.py`**: `kart` (model bilgisini bilinen bütün alan adlarından okur, anlaşılmayan değer None), `sohbet_mi`, `uyarla` (hata iletisinden düzeltilmiş seçim), `uygula` (öğrenilen farkları gövdeye işler).
- **`saglayici.tani`**: adres adayları (yazılan kök, `/v1`) × kimlik başlığı (`Bearer`, `x-api-key`, `api-key`). Yalnız Özel adres'te ve yalnız kullanıcının yazdığı sunucuda.
- **Öğrenme**: `max_completion_tokens`, `stream_options`, `temperature`, düşünme düzeyleri, çıktı ve bağlam sınırı. İstek işlenmeden reddedildiği için yinelemek güvenlidir; istek başına en çok 4. Sayı yalnız açık bir sınır ifadesinin ardından gelirse kabul edilir (istem boyu, taşma miktarı, HTTP kodu ve geri yazılan istek gövdesi değildir). Başarılı Dene her şeyi kaydeder; görev sırasında yalnız `uyum` ve `dusunme` kalıcıdır, sayılar o görevle sınırlıdır. Ekran motoru aynı kuralları `provider_adapt` ile uygular.
- **Bağlantı** (`deneme._baglan`): adres, başlık ve düşünme alanı ilk gerçek istekte kesinleşir; sonraki sınavlar yalnız o bağlantıyla yapılır.
- **Hatalar** kod ve iletiden dilden bağımsız sınıflanır. Yeni kodlar: `kota` (günlük sınır; hemen yedek), `izin` (anahtar doğru, sunucu başka nedenle izin vermiyor; sunucunun sözü gösterilir, yedek yok).
- **Sırlar**: kullanılan anahtar, biçimi ne olursa olsun konuşmadan ve hata metninden çıkarılır.
