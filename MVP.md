# Yerel Ajan V3 · Canlı uygulama denetimi · 22 Aralık 2026

**Gözetimli kullanım ve native arayüzün ilk entegrasyonu için uygun.** Hesap ve masaüstü işlerini
gözetimsiz bırakmak için yeterli kanıt yok. Bu turda UI geliştirilmedi.

## İlk karşılaştırma ve karar

Önce `KULLANIM.md` incelendi. Tarif edilen sürüm sohbet, dosya, web, kod, bellek, ses ve
Freefall Drive içeriyordu. Google yalnız okumayla sınırlıydı. Bir uygulama adı ve özel AX kimliği
olmayan ekran görevlerinde bağımsız doğrulama eksikti. Yeni bir süreçte gömme modeli yüklenirken
öğrenilmiş yöntem atlanabiliyordu. Arayüze son yanıt ulaşıyor, doğrulama öncesi akış ulaşmıyordu.

Aynı V3 döngüsü ve tek Qwen4 korundu. Qwen4 uygulamayı ve alt görevi seçiyor. Kapalı bir uygulamayı
macOS `open -g` başlatıyor. Hedefe geçiş için Freefall'ın `open` komutu aynı güvenlik kapısından
geçiyor. Her uygulama için ayrı hedefli Swift oturumu var. Kontrolü geri alma, iki kez Esc, iptal
ve kritik eylem onayları korunuyor. Genel amaçlı ekran isteğinde “Bilgisayarımı kullan” ifadesi
ajanı `bilgisayar` aracıyla sınırlıyor. Uygulama başına tek araç çağrısı kabul ediliyor.
Geçersiz bir öneri hiç çalışmamışsa modelden bir kez düzeltme istenebiliyor.

Freefall `adc1c17` üzerinde odaklı pencere AX tablosu, basmadan hemen önce pencere kontrolü,
eski piksel hedeflerinin reddi, kaydetme kuralı ve beklenen değer görülünce sıradaki girdileri
durdurma eklendi. Yerel Apple Vision, Qwen4'e aynı görüntünün OCR merkezlerini veriyor. Retina
dönüşümünü Swift yapıyor. AX olmayan hedeflerde piksel hatası hâlâ mümkün. Deneme koordinatlarında
tek bir tutarlı 0–1000 eğilimi görülmediği için küresel ölçek değiştirilmedi.

`sadece_oku` Freefall `observe` ve aynı oturumdaki güncel AX/OCR verisini kullanır.
Bir okuma, değişiklik kanıtı sayılmaz. Eylemde istemci kabulü, Freefall sonucu ve yeni karede
tam değer aranır. Bu yöntem menülerin tüm yan etkilerini, dosyanın kalıcı kaydını veya bir
ileti teslimini tek başına kanıtlayamaz. Birden fazla belge açıksa belge kimliğini ayrıca kontrol et.

## Mac üzerinde gözlem

M4 Max, 1496 × 967 nokta, 2× Retina, 1280 × 827 kare, Türkçe klavye.
oMLX `127.0.0.1:18588`, mevcut Qwen4 profilleri, Freefall 0.3.0 tabanlı gömülü sunucu
ve yeniden derlenen Swift istemcisi kullanıldı. Menü çubuğu uygulaması ayrıca sınanmadı.
Model ağırlıkları, MTP ve sistem bellek ayarları değiştirilmedi.

Aşağıdaki süreler tekil görevlerin baştan sona gözlemleridir. Görevler arasında kod değişti.
Test süreci yalnız beklenen uygulamaları kabul etti ve tüm kritik onayları reddetti.
Uygulama seçimleri Qwen4'ten geldi. Deneme dizini, boş metin belgeleri, Finder başlangıç
penceresi ve Safari'deki resmî Python belgesi test öncesi hazırlandı.

| Kayıt | Canlı görev | Bağımsız kontrol | Süre |
|---|---|---|---:|
| s9 | Hesap Makinesi → TextEdit | 243 + 6 sonucuyla `Ölçüm 249`. AX ve ayrı disk okuması | 37,0 sn |
| s10 | Finder | Gerçek çift tıklama ile Hafta klasörü açıldı. `DurumNotu.md` görünür oldu | 16,5 sn |
| s13 | Safari | Tıklama, tuş ve metin girişi. `FindBannerSearchField` değeri `blobopen` | 22,6 sn |
| s15 | Hesap Makinesi → TextEdit | Komutta sayı verilmedi. Tuşa basmadan 249 okundu. `Kontrol.txt` içinde `Son değer 249` | 22,7 sn |
| s17 | Font Book | Açık arama alanına `Menlo` yazıldı. AX alanı ve bir eşleşme gözlendi | 16,4 sn |

Başarısız denemeler de saklandı. s1–2 kullanıcı girdisi sinyaliyle durdu. s3 ara ifadeyi
bitiş saydı. s4 modelin uydurduğu AX kimliği nedeniyle doğrulanamadı. s5 yanlış tuş ve onay
reddiyle durdu. s6 “kaydetme” denmesine rağmen `cmd+s` gönderdi. s7 sonucu gereksiz yere
tekrar hesapladı. Ayrıca TextEdit komut olmadan dosyayı otomatik kaydetti. s6–7 yalnız deneme
dosyalarına yazdı. İkisi de kabul dışı. s8 doğrulayıcıdan karar gelmedi. s11 Safari'de Enter
için ret aldı. s12 ve s14 biçimsiz çağrılarda durdu. s16'da model uygulama adı verilmeden kapalı
Font Book'u seçti, Monaco aramasını yaptı. Gereksiz ikinci okuma şemaya takıldı. Gözlemin bir
değerle karşılaştırılması artık destekleniyor. Bu denemelerden ürün başarı yüzdesi çıkarılamaz.

- `186` V3 testi ve `108` seçili Freefall Python testi geçti. Üretim `Mapping.swift` ile
  60 noktanın piksel → global → piksel dönüşümü geçti. Negatif ekran başlangıcı ve pencere
  ofsetleri hesapla sınandı. İkinci fiziksel monitör sınanmadı.
- Swift test paketi ilk çalıştırmada `lib_TestingInterop.dylib` bulamadı. Ek kütüphane yolu ile
  derlendi, ancak doğrulanabilir test sayısı çıkmadı. Swift paket testleri geçişlere eklenmedi.
- Yeni süreçte Kuzey tercihi çıktı dosyasına uygulandı. Dış veri okumasından sonraki ek hafıza
  yazması testte onay verilmediği için durdu. Başka bir başarılı görevden öğrenilen haftalık
  not yöntemi yeni süreçte yeni veriye ✓, ○ ve tek sonraki adım biçiminde uygulandı.
- Web araması ve iki sayfa okuması [Python sqlite3 kaynağına](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup)
  dayalı not üretti. Dosya tekrar okundu. Kişisel aramalar dış sağlayıcılara gidebilir.
- Güncel canlı ses, Chrome, Notlar, Sistem Ayarları, özel formlar, uzun süreli yük, çoklu fiziksel
  ekran ve önceki 41/43 ya da 138–146 token/sn iddiaları bu turda yeniden ölçülmedi.

## Google ve güvenlik

Tarayıcı onayıyla `gmail.modify` ve `calendar.events` kapsamları Anahtar Zinciri'ne kaydedildi.
İlk araç keşfi HTTP 400 döndürdü. MCP yöntem başlığı ve sunucu protokolü düzeltildi.
Canlı Gmail `list_labels` ve dar filtreli Takvim `list_events` geçti. Sonuç içerikleri rapora
alınmadı. Kişisel hesapta yazma yapılmadı.

Qwen4, canlı şemalarla ve ağ çağrıları engellenmiş testte `create_draft` ve `create_event`
seçti. İki istek de yerel onay kapısında durdu. Altı yazma yolu onay, ret ve sonuç
denetimleriyle sahte sunucu yanıtlarında sınandı. [Gmail taslak alanları](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/get_draft)
ile [etkinlik zamanı ve davetliler](https://developers.google.com/workspace/calendar/api/v3/reference/mcp/tools_list/get_event)
okuma şemasına göre denetlenir. Silinen etkinlik için dönen kimlik ve iptal durumu aranır.
[Google ek onayı](https://developers.google.com/workspace/guides/mcp-elicitation?hl=en)
istenirse yalnız aynı çağrı için tek kullanım mümkündür. Canlı yazma, sunucu formu ve yenileme
uçtan uca doğrulanmadı. Onay ile Google'ın işlemi arasında başka bir istemcinin yaptığı değişiklik
tamamen engellenemez.

Gönderim, davet ve silme öncesinde hedefi incele. Onay verilmemesi, iptal, belirsiz sonuç
ve kullanıcıya kontrol devri zinciri durdurur. Daha önceki adımlar geri alınmaz. Kaydetmeme koşulu
tanınırsa ekran değişikliği başlatılmaz. Bu kural doğal dilin tüm biçimlerini tanımaz.
Özel mod uygulamanın birden fazla penceresini yakalayabilir. Kritik hesap işlemlerini Google
araçlarıyla yap. Harici bir adrese metin içeren GET ve derlenmiş uygulamalardan arayüz denetimi
için tam yalıtım yok. Test evinde `freefall/runs` boş kaldı. Ekran verisi yerel modelin
belleğine girer. Sıfır kalıcı iz garantisi verilmez.

## Yerel arayüz sözleşmesi

Native uygulama `ajan stdio` sürecinin özel giriş ve çıkış borularını kullanabilir.
UTF-8, her satırda bir JSON nesnesi. Port açılmaz. Aynı anda tek etkin iş vardır.

```json
{"tur":"sohbet","metin":"Haftalık notu hazırla"}
{"tur":"iptal","istek":"başlatma-olayındaki-kimlik"}
{"tur":"onay","istek":"etkin-istek","soru":"tek-kullanımlık-soru","kabul":false}
{"tur":"gecmis"}
{"tur":"hafiza","sorgu":"Kuzey"}
{"tur":"yeni"}
```

`basladi` içindeki `istek` ile eşleştir. `durum` ve `arac` ilerleme bildirir. `taslak` parçalarını
adım başına geçici göster. Yalnız `sonuc` içindeki `durum` ve `kanit` nihai durumu belirler.
`onay` başlığını ve ayrıntısını eksiksiz göster. Cevapsız onay 120 saniyede reddedilir.
Eski kimlik, farklı istek ve iptal sonrası yanıt geçersizdir. Giriş kapanınca iptal edilir.
Geçmiş son 12 mesajı süreç belleğinden döndürür. Özel veriyi arayüz günlüklerine yazma.
Sohbet, akış, geçmiş, hafıza, sıfırlama ve iptal ayrı süreçte, onay bağlama birim testinde sınandı.

## Tekrar ve geri dönüş

Kanıt dizini `~/YerelAjanTest/v3-computer-2e91c3d/`. `s1.log`–`s17.log`, `m1.log`–`m4.log`,
`web2.log`, `stdio-test.log`, `posta-test3.log`, `birim-son.log`, `fftest-son.log` ve
`mapping.log` burada. Test betiklerini gerçek belgelerin açık olduğu bir masaüstünde otomatik
tekrarlama. `ajan durum` yerel bileşenleri gösterir. `ajan` sohbeti açar. Ctrl-C çalışan görevi,
çift Esc Freefall sürüşünü durdurur.

Kod geri dönüşü için önce ajanı durdur ve sonradan yaptığın değişiklikleri koru. Aşağıdaki
işlem iki yamayı denetler ve yalnız bu teslimatın değişikliklerini çalışma ağacında geri alır.
Önceden eksik 18 Freefall görselini değiştirmez.

```sh
cd ~/YerelAjan-V3 || exit 1
D="$HOME/YerelAjanTest/v3-computer-2e91c3d"
git apply -R --check "$D/ajan.patch" &&
git -C vendor/freefall apply -R --check "$D/freefall.patch" &&
git apply -R "$D/ajan.patch" &&
git -C vendor/freefall apply -R "$D/freefall.patch" &&
cp -p "$D/once-freefall-client" vendor/freefall/app/.build/arm64-apple-macosx/debug/freefall-client &&
bin/ajan durum
```

`2e91c3d` ve `0407446` kaynakları ayrı klasörde yedekten açılıp içe aktarıldı.
Freefall geçmişi sığ olduğu için `freefall.bundle` ile `freefall.shallow` birlikte saklandı.
Ayrıca `freefall-0407446.tar.gz` var. Önceki ikili byte düzeyinde karşılaştırıldı ve imzası
denetlendi. Canlı sistemi geri taşıyıp yeniden sürme deneyi yapılmadı. Kod geri dönüşü OAuth
iznini veya kullanıcı verilerini değiştirmez. Yetkiyi kaldırmak için
[Google hesap bağlantılarından](https://myaccount.google.com/connections) uygulamanın erişimini
kaldır ve gerekirse `KULLANIM.md` içindeki salt okuma bağlantısını yeniden kur.
