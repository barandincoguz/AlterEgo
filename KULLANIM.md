# Yerel Ajan V3 — kullanım

Mac'inde tamamen yerel çalışan kişisel ajan. Beyin: Qwen4-35B-A3B (oMLX). Eller: Freefall (ekran + fare/klavye).
Söylediğini **yapar**: dosyalar, terminal, web, Gmail/Takvim/Drive, belgeler, hesaplama, kod, hatırlatıcılar,
ses/video, planlı görevler ve gerektiğinde ekrandaki herhangi bir uygulamayı gerçekten kullanır.

## Nereden açılır

| Yol | Nasıl | Onaylar |
|---|---|---|
| Terminal sohbeti | `ajan` | terminalde `e/H` |
| Tek istek | `ajan "İndirilenler'deki PDF'leri Faturalar klasörüne taşı"` | terminalde |
| Kısayol (⌃Space) | Raycast → Script Commands → Add Directory → `~/YerelAjan-V3/raycast`, "Ajan" komutuna ⌃Space ata | macOS penceresi |
| Planlı | "her sabah 08:30'da gelen kutumu özetle" de | macOS penceresi (2 dk yanıt yoksa yapılmaz) |

- **Ekran kontrolü** gerçek fare ve klavyeyle yapılır (Freefall Drive modu). Görevde bir uygulama adı geçiyorsa
  ("Notlar'da…", "Chrome'da…") tıklanacak yerler o uygulamanın erişilebilirlik ağacından bulunur, kapalıysa uygulama
  açılır; adı geçmiyorsa ya da birden çok uygulama varsa tüm ekran kullanılır. İmlecin oynamasını istemiyorsan
  `ayar.json`'a `"bilgisayar_arkaplan": true` yaz: o zaman ekran işleri arka planda yapılır.
- **Ctrl-C** çalışan görevi durdurur (ekran kontrolü dahil). Ekran sürülürken **fareye/klavyeye dokunman** kontrolü
  sana geri verir; **Esc×2** her şeyi durdurur.
- 15 dk içinde verilen istekler aynı sohbetin devamı sayılır (`--yeni` ile sıfırla, sohbette `/yeni`).
- Durum kontrolü: `ajan durum`.

## Örnekler
- "Masaüstündeki ekran görüntülerini Resimler/Ekran altında aya göre klasörle"
- "Bu PDF'i oku ve 5 maddede özetle: ~/Downloads/rapor.pdf"
- "satis.csv'de bölgelere göre ortalama ve standart sapma çıkar, grafiği kaydet"
- "Ali'ye yarınki toplantının 14:00'e alındığını bildiren taslak hazırla" → taslak serbest; "gönder" dersen onay sorar
- "Yarın 15:00'e diş hekimi ekle" (serbest) · "Ayşe'yi de davet et" (onaylı)
- "~/kod/proje deposunda log çağrılarını logging modülüne taşı, testleri çalıştır" → ayrı dal + worktree, push onaylı
- "YouTube'da 'swift concurrency' ara ve en çok izleneni aç"
- "Safari'de açık formda Ad alanına Ali, Soyad alanına Yılmaz yaz" → ekranda gerçekten yapar
- "Bundan sonra özetleri madde madde ver, hatırla"

## Ne serbest, ne sorulur
Serbest: okuma, arama, dosya oluşturma/düzenleme (üzerine yazmadan önce otomatik yedek `~/.yerelajan/yedek`),
taşıma, Gmail taslağı, katılımcısız takvim etkinliği, belge/hesap/kod (ayrı dalda), uygulama/sekme açma, ekran kullanımı.

Sorulur (tek merkezden): e-posta gönderme/yanıtlama/iletme, paylaşma, davetli etkinlik ve etkinlik değişikliği,
silme (her zaman Çöp'e), `git push`, ağ üzerinden veri gönderen komutlar, sistem ayarı/disk/süreç komutları,
Kestirme çalıştırma, ekranda Gönder/Sil/Öde/Giriş benzeri düğmeler, terminalden ya da Python'dan arayüz otomasyonu
(AppleScript, erişilebilirlik API'si, sahte tuş/fare olayı, ekran yakalama; bunlar ekranın onay kapısını
atlayabileceği için). Ekran kilitliyken ya da ekran koruyucu açıkken ajan ekranda iş yapmaz, sana bildirir. **Parola, kart, doğrulama kodu**: ajan yazmaz,
kontrolü sana bırakır. Aynı kritik işlem 24 saat içinde tekrar istenirse "TEKRAR" diye uyarır; sonucu belirsiz
kalan işlemi (ör. gönderirken bağlantı koptu) asla kendiliğinden yeniden denemez.

Çekirdek koruma (komut ne olursa olsun): `~/.ssh`, Anahtar Zinciri, tarayıcı çerez/parola veritabanları, parola
yöneticileri okunamaz; Belgeler/Masaüstü/İndirilenler/Resimler/iCloud'da terminalden silme yapılamaz.

## Kurulum adımları (bir kez)
1. **Google** (Gmail/Takvim/Drive/Docs/Sheets/Kişiler, Google'ın resmî MCP sunucuları üzerinden):
   Google Cloud'da "Desktop app" OAuth istemcisi oluştur (AI agent kullanımı işaretli), JSON'u indir, sonra
   `ajan google-bagla ~/Downloads/client_secret.json`. Belirteç Anahtar Zinciri'nde durur.
2. **Raycast kısayolu**: yukarıdaki tablo.
3. İsteğe bağlı `~/.yerelajan/ayar.json`:
   ```json
   {"hafiza_kasasi": "~/Obsidian/Kasa/Ajan",
    "bilgisayar_arkaplan": false,
    "arama": {"searxng": "http://127.0.0.1:8888", "exa_anahtar": "", "tavily_anahtar": "", "kapali": []},
    "serbest_kestirmeler": ["Hava Durumu"],
    "openalex_anahtar": ""}
   ```
   Ücretli/anahtarlı arama sağlayıcıları yalnız buraya anahtar yazarsan devreye girer.

## Hafıza
`~/.yerelajan/hafiza/` Obsidian kasası olarak açılabilir (ya da `hafiza_kasasi` ile kendi kasanın içine al).
Her konu bir not; gözlemler `- [kategori] olgu (tarih)`. Değişen bilginin eskisi silinmez, üstü çizilip tarihlenir.
`is-akislari/` başarılı görevlerden öğrenilen yollar, `gorevler/` tek satırlık görev günlüğü. Ham konuşma ve
parola/anahtar/kart/IBAN gibi bilgiler yazılmaz.

## Testler
- `bin/gece-testi [tur]`: birim testleri + 23 uçtan uca senaryo (gerçek yerel model, sentetik veri, tüm onaylar
  reddedilir, Google sahte sunucu, ekran yalnız FixtureApp'te). Rapor: `tests/sonuclar/<zaman>/rapor.md`.
- Hızlı: `.venv/bin/python -I -m pytest tests/test_birim.py -q`

## Geri dönüş
V1 (`~/YerelAjan-20261221`), V2 (`~/YerelAjan-V2`) ve oMLX ayarlarına dokunulmadı. V3'ü kaldırmak için
`~/.local/bin/ajan` bağlantısını sil; veriler `~/.yerelajan` altında.

## Bilinen sınırlar
- Tek ekran: harici monitördeki pencereler görülmez (Freefall tek ekran yakalar).
- Model kuyruğu tek: ekran görevi sırasında Freefall'ın planlayıcısı, karar modeli ve beyin aynı modeli sırayla
  kullanır; ekran görevleri 10–60 sn sürebilir.
- Uygulama adı geçmeyen tam ekran görevlerinde Freefall tıklama noktasını yalnız ekran görüntüsünden tahmin eder;
  Retina ekranda bu tahmin ~70 pt şaşabildi. Bu yüzden görevde uygulamanın adını söylemek doğruluğu çok artırır.
- Ekran görevleri kullanıcı fareye/klavyeye dokununca durur. Gece ya da ekran kilitliyken ekran işi yapılamaz
  (gözetimsiz testler bu senaryoları "atlandı" diye raporlar).
- Terminalden arayüz otomasyonunun yakalanması metin ve betik incelemesine dayanır, çekirdek düzeyinde engel yok:
  derlenmiş bir ikili dosyayla yapılan otomasyonu göremez.
- Freefall odak bilinmediğinde Enter için gereksiz onay isteyebilir (beyin bu yüzden düğme adını tercih eder).
- Google bağlantısı kurulmadan Gmail/Takvim araçları görünmez; gerçek Google MCP sunucularıyla uçtan uca test
  henüz yapılmadı (sahte sunucuyla test edildi).
- Zotero kurulu değil (araç hazır; Zotero açılınca çalışır). Docling eklenmedi (taranmış/karmaşık PDF'lerde
  MarkItDown zayıf kalabilir).
