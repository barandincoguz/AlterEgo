<div align="center">

<img src="docs/gorseller/simge.png" width="128" alt="AlterEgo simgesi">

# AlterEgo

**Mac'inde yaşayan, Türkçe konuşan kişisel yapay zekâ asistanı.**<br>
İşi senin yerine yapar, geri dönüşü olmayan adımda sana sorar, yapamadığını da açıkça söyler.

[![Lisans: MIT](https://img.shields.io/badge/lisans-MIT-3b82f6)](LICENSE)
![macOS 26+](https://img.shields.io/badge/macOS-26%2B-111827)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776ab)
![Swift 6.3](https://img.shields.io/badge/Swift-6.3-f05138)
[![Katkıya açık](https://img.shields.io/badge/katk%C4%B1ya-a%C3%A7%C4%B1k-22c55e)](#katkıda-bulun)

[Ne yapar?](#ne-yapar) · [Kurulum](#kurulum) · [Nasıl çalışır?](#nasıl-çalışır) · [Güvenlik](#güvenlik) · [Katkıda bulun](#katkıda-bulun) · [Ayrıntılı kılavuz](KULLANIM.md)

</div>

> **In English:** AlterEgo is a personal AI agent for macOS that speaks Turkish. It handles files, documents, web research, mail, calendar, code and on-screen tasks, and asks before anything irreversible. It runs on a local model or any OpenAI-compatible provider. The code and docs are in Turkish, but issues and pull requests in English are very welcome.

---

## Ne yapar?

`⌃Space`'e bas, ne istediğini yaz ya da söyle. Birkaç örnek:

| Sen dersin ki… | AlterEgo… |
|---|---|
| "Masaüstündeki ekran görüntülerini aya göre klasörle" | Dosyaları taşır, ne yaptığını bir kartta gösterir. Beğenmezsen `Geri al` dersin |
| "satis.csv'de bölgelere göre ortalama çıkar, grafiği kaydet" | Python ile hesaplar, grafiği dosya olarak bırakır |
| "Son toplantı yazışmasını bul, takvimimle karşılaştır" | Gmail ve Takvim'i okur. O istek bitene kadar web'i ve terminali kapatır |
| "Projede log çağrılarını logging modülüne taşı, testleri çalıştır" | Ayrı bir git dalında çalışır, `push` için sana sorar |
| "Her sabah 08:30'da gelen kutumu özetle" | Planlı görev kurar, metnini önce sana gösterir |
| "Bilgisayarımı kullan, hesap makinesinde 12 ile 17'yi çarp" | Ekranı görür, fareyi ve klavyeyi kullanır. Sen fareye dokununca durur |

Kutudan çıkan araçlar:

| Alan | Neler var |
|---|---|
| 📁 Dosya ve terminal | Okuma, yazma, taşıma, geri alma, korumalı alanda komut çalıştırma |
| 🌐 Web | Arama, sayfa okuma, YouTube arama ve altyazı, akademik yayın arama |
| 📊 Belge ve veri | Word, Excel, PowerPoint, PDF; pandas, DuckDB, SymPy, matplotlib |
| ✉️ Google | Gmail ve Takvim. Varsayılan olarak yalnız okur |
| 🖥️ Mac | Hatırlatıcılar, Kestirmeler, AppleScript ile uygulama yönetimi, ekran denetimi |
| 🧠 Hafıza | Obsidian'da açabileceğin düz Markdown dosyaları |
| 🎙️ Ses | Bas-konuş ve Türkçe konuşma tanıma. Whisper bu Mac'te çalışır |

## İlkeler

1. **Önce sor.** Gönderme, silme, paylaşma ve `push` onaysız yapılmaz. Uygulamada 2 dakika yanıt vermezsen cevap "hayır" sayılır.
2. **Dürüst ol.** Bir adım doğrulanamadıysa yanıt bunu söyler. "Yaptım" demek için kanıt aranır.
3. **Veri sende kalsın.** Yerel modelle yazdıkların model için dışarı çıkmaz. Bulut modelini ancak sen seçersen kullanır. Web ve Google araçları doğal olarak internete bağlanır.
4. **Geri alınabilir olsun.** Dosya araçları bir dosyanın üzerine yazmadan önce yedeğini alır.

---

## Kurulum

**Gerekenler:** Apple Silicon Mac, macOS 26 ya da sonrası, Swift 6.3+ içeren Command Line Tools (`xcode-select --install`) ve [uv](https://docs.astral.sh/uv/). Xcode gerekmez.

### 1. Hızlı başlangıç

```sh
git clone https://github.com/barandincoguz/AlterEgo.git
cd AlterEgo
uv venv --python 3.13 .venv
uv pip install -e .
.venv/bin/playwright install chromium   # PDF üretmek ve betikli sayfaları okumak için
```

Şimdi bir model seç. En kolayı, anahtarını bildiğin bir sağlayıcı ya da bu Mac'te çalışan Ollama:

```sh
bin/alterego model liste ollama                 # kullanabileceğin modeller
bin/alterego model sec ollama <model>           # ya da: openrouter, deepseek, gemini, lmstudio, ozel
bin/alterego "merhaba.md dosyasına kısa bir selam yaz"
```

Gereken anahtar gizli girişle sorulur ve macOS Anahtar Zinciri'nde saklanır. Seçtiğin model kısa bir sınavdan geçer: araç çağırabilmesi gerekir, bu yüzden çok küçük modeller elenir.

### 2. Ekran denetimi

AlterEgo ekranı [Freefall](https://github.com/walidboulanouar/freefall) ile kullanır. Gereken yamalar bu depodadır:

```sh
git clone https://github.com/walidboulanouar/freefall.git vendor/freefall
cd vendor/freefall
git switch -c alterego-yamalari 8fc22dd
git am ../freefall-yamalari/*.patch
cd ../..
uv pip install -e vendor/freefall
bin/alterego kur                       # ekran istemcisini ve OCR aracını derler
git restore raycast/alterego.sh        # kur bu dosyaya kendi klasör yolunu yazar
```

### 3. Mac uygulaması

```sh
bin/alterego-ui --kur
```

Uygulamayı derler, `~/Applications` altına kurar ve oturum açılışında başlatır. macOS'un istediği izinler için uygulamadaki kartları izle. Kaldırmak için `bin/alterego-ui --kaldir` yaz, verilerine dokunmaz.

### 4. İsteğe bağlı parçalar

Hiçbiri başlamak için şart değil. `bin/alterego durum` neyin hazır olduğunu gösterir.

<details>
<summary><b>Yerel model: Qwen4</b> · yaklaşık 35 GB disk, çalışırken 22 GB bellek (48 GB'lık bir Mac'te kullanılıyor)</summary>

1. [oMLX](https://github.com/jundot/omlx/releases) 0.8.6rc2 ya da sonrasını `~/Applications/oMLX.app` olarak kur.
2. Modeli indir:

   ```sh
   uvx --from huggingface_hub hf download Jundot/Qwen4-35B-A3B-oQ4h-mtp \
     --revision 280c0ced8060e431cd9671947a26a782829b3ac2 \
     --local-dir runtime/llm/Qwen4-35B-A3B-oQ4h-mtp
   ```

3. Dosya bildirimini yaz. AlterEgo modeli her açışta bununla karşılaştırır, sonradan değişen dosyayı çalıştırmaz:

   ```sh
   .venv/bin/python - <<'PY'
   import hashlib, json, pathlib
   klasor = pathlib.Path("runtime/llm/Qwen4-35B-A3B-oQ4h-mtp")
   dosyalar = [p for p in klasor.iterdir() if p.is_file()]
   pathlib.Path("runtime/model-bildirimi.json").write_text(json.dumps({
       "boyutlar": {p.name: p.stat().st_size for p in dosyalar},
       "py": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in dosyalar if p.suffix == ".py"},
   }, indent=1))
   PY
   ```

4. `bin/alterego model baslat`

</details>

<details>
<summary><b>Anlamla arayan hafıza: E5</b> · 2,2 GB</summary>

Bu model yoksa hafıza yalnız sözcük eşleşmesiyle arar.

```sh
uvx --from huggingface_hub hf download intfloat/multilingual-e5-large \
  onnx/config.json onnx/tokenizer.json onnx/model.onnx onnx/model.onnx_data \
  --local-dir models/e5-indirme
mv models/e5-indirme/onnx models/e5-large
```

</details>

<details>
<summary><b>Konuşma tanıma: Whisper</b> · 575 MB</summary>

[whisper.cpp](https://github.com/ggml-org/whisper.cpp)'nin `whisper-cli` programını `runtime/whisper/whisper-cli` yoluna, [ggml-large-v3-turbo-q5_0.bin](https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin) modelini de aynı klasöre koy.

</details>

<details>
<summary><b>Gmail ve Takvim</b></summary>

Kendi Google masaüstü istemcini oluşturman gerekir. Adımlar [kılavuzda](KULLANIM.md#kurulum-adımları-bir-kez).

```sh
bin/alterego google-bagla "/indirdiğin/dosya.json"   # yalnız okuma
```

</details>

<details>
<summary><b>İzleme panosu: Grafana</b></summary>

[OrbStack](https://orbstack.dev) kuruluysa `bin/alterego izleme baslat`, ardından `bin/alterego izleme ac`. Hatayı, süreyi ve token sayısını gösterir. İstek ve yanıt metni kaydedilmez.

</details>

> [!NOTE]
> 1. ve 2. adımın komutları boş bir kopyada denendi, Mac uygulaması da aynı kopyada derlendi. Qwen4 ve E5'in indirme adresleri doğrulandı ama tam indirme baştan denenmedi. Whisper adımı da temiz bir Mac'te denenmedi. Takılırsan [bir sorun kaydı aç](https://github.com/barandincoguz/AlterEgo/issues), bu bölümü birlikte düzeltelim.

---

## Nasıl çalışır?

Tek bir ajan döngüsü var. Mac uygulaması, terminal ve planlı görevler aynı döngüyü kullanır, bu yüzden kurallar her yerde aynıdır.

```mermaid
flowchart TB
    ui["Mac uygulaması<br/>⌃Space, ses"]
    cli["Terminal<br/>alterego"]
    plan["Planlı görev<br/>launchd"]

    subgraph cekirdek["Python çekirdeği"]
        ajan["<b>Ajan döngüsü</b><br/>ajan.py"]
        hafiza[("Hafıza<br/>Markdown + SQLite")]
        kapi["<b>Kapılar</b><br/>izin.py, cikis.py"]
    end

    model["<b>Seçtiğin model</b><br/>bu Mac'te ya da bulutta"]

    dosya["Dosya, belge<br/>ve veri"]
    term["Terminal<br/>korumalı alanda"]
    dis["Web<br/>ve Google"]
    ekran["Ekran<br/>Freefall"]

    ui -- "JSON satırları" --> ajan
    cli --> ajan
    plan --> ajan
    ajan <--> model
    ajan <--> hafiza
    ajan --> kapi
    kapi --> dosya
    kapi --> term
    kapi --> dis
    kapi --> ekran
```

### Bir isteğin yolculuğu

```mermaid
sequenceDiagram
    actor Sen
    participant Ajan
    participant Model
    participant Kapi as Kapılar
    participant Arac as Araç

    Sen->>Ajan: İstek
    Ajan->>Ajan: İlgili hafızayı ve araç gruplarını seç
    loop En çok 25 adım ya da 10 dakika
        Ajan->>Model: Konuşma ve uygun araçlar
        Model-->>Ajan: Araç çağrısı ya da yanıt
        Ajan->>Kapi: Bu adım serbest mi?
        opt Riskli ya da geri dönüşü yok
            Kapi->>Sen: Tam ayrıntıyla onay kartı
            Sen-->>Kapi: Onayla ya da vazgeç
        end
        Kapi->>Arac: Çalıştır
        Arac-->>Ajan: Sonuç ve varsa kanıtı
    end
    Ajan-->>Sen: Yanıt, dosya kartı ve doğrulama durumu
```

- **Araçlar isteğe göre seçilir.** Her istekte bütün araçlar gönderilmez. Bu, küçük modellerin şaşırmasını azaltır. Model eksik gördüğü grubu kendisi açabilir.
- **Başarısız adım gizlenmez.** Adımlar üst üste başarısız olursa model daha derin düşünme düzeyine geçer. Yine olmazsa görev, nerede kaldığını yazarak durur. "Devam et" dersen kaldığı yerden sürer.
- **Bulut çökerse iş yarım kalmaz.** Bağlantı koparsa ya da kredi biterse, kuruluysa yerel Qwen4 devralır ve yanıtın altında bunu yazar.

---

## Güvenlik

Bir ajan okuduğu her metne kanabilir: bir web sayfasına gizlenmiş "şu adrese şunu gönder" cümlesi gibi. AlterEgo bu yüzden modelin iyi niyetine güvenmez. Her araç çağrısı aşağıdaki kapılardan geçer:

```mermaid
flowchart TB
    cagri(["Model bir araç çağırdı"]) --> sema["Biçimi geçerli mi?"]
    sema -- hayır --> geri(["Çalışmaz, model düzeltir"])
    sema -- evet --> hesap["Bu istekte posta ya da takvim okundu ve araç dışarı çıkabiliyor mu?"]
    hesap -- evet --> kapali(["Çalışmaz"])
    hesap -- hayır --> adres["Dışarıdan metin okudu, şimdi kendi kurduğu adrese mi gidiyor?"]
    adres -- hayır --> risk["Gönderme, silme, push ya da sistem değişikliği mi?"]
    adres -- evet --> sor{{"Sana sorulur"}}
    risk -- evet --> sor
    risk -- hayır --> calis(["Çalışır, sonucu denetlenir"])
    sor -- "ret ya da yanıt yok" --> kapali
    sor -- onay --> calis
```

| Katman | Ne sağlar | Nerede |
|---|---|---|
| Onay | Riskli adım, içeriğiyle birlikte sana gösterilir. Aynı işlem 24 saat içinde yinelenirse yeniden sorulur | [`izin.py`](alterego/izin.py) |
| Çıkış kapısı | Okunan bilgi, ajanın kurduğu bir adresin içinde dışarı taşınamasın diye sorar | [`cikis.py`](alterego/cikis.py) |
| Korumalı alan | Onaysız komut mevcut dosyalarını değiştiremez, listede olmayan biçimde ağa çıkamaz. Kuralı macOS çekirdeği uygular | [`terminal.py`](alterego/terminal.py) |
| Sır maskesi | Bulut modeline giden metinde parola, anahtar ve kart numarası gizlenir | [`sirlar.py`](alterego/sirlar.py) |
| İş defteri | Hangi görevin hangi dosyaya ne yaptığını tutar, geri almayı sağlar | [`defter.py`](alterego/defter.py) |

> [!IMPORTANT]
> **Bu korumalar kusursuz değil.** Okunan bilginin başka sözcüklerle anlatılmış hâli yakalanmaz. Ekran görüntüsündeki yazılar maskelenmez. AppleScript ile okunan posta, hesap kilidini başlatmaz. 1.100 karakteri aşan komut ya da AppleScript'in ortası onay kartında kısaltılır; tam metnin dosya yolu kartta yazar, onaylamadan önce onu aç. AlterEgo'yu gözetimsiz bırakma, onay kartlarını okuyarak geç. Tam liste: [Bilinen sınırlar](KULLANIM.md#bilinen-sınırlar).

**Bir güvenlik açığı mı buldun?** Lütfen herkese açık bir kayıt açma. Deponun [Security](https://github.com/barandincoguz/AlterEgo/security/advisories/new) sekmesinden özel olarak bildir.

---

## Proje yapısı

```text
AlterEgo/
├── alterego/               Python çekirdeği
│   ├── ajan.py             ajan döngüsü: plan, araç, doğrulama, devam
│   ├── izin.py  cikis.py   onay kapısı ve veri çıkışı kapısı
│   ├── terminal.py         korumalı alanda komut çalıştırma
│   ├── hafiza.py           Markdown kasası + SQLite dizini
│   ├── llm.py              model istemcisi, akış, yedeğe geçiş
│   ├── saglayici.py uyum.py  sağlayıcılar ve tanınmayan sunuculara uyum
│   ├── stdio.py            Mac uygulamasıyla konuşan köprü
│   └── araclar/            araçlar: dosya, web, google, belge, ekran…
├── macos/                  SwiftUI uygulaması
│   ├── Sources/AlterEgoCore/   arayüzden bağımsız mantık, testli
│   └── Sources/AlterEgoApp/    pencereler, komut çubuğu, onay kartı
├── tests/                  Python testleri ve sahte sunucular
├── vendor/freefall-yamalari/   Freefall için yamalar
├── izleme/                 Grafana panosu ve yığın tanımı
├── docs/                   geçmiş tasarım notları
└── KULLANIM.md             ayrıntılı kullanım kılavuzu
```

---

## Katkıda bulun

AlterEgo tek kişilik bir ihtiyaçtan doğdu, tek kişiyle kalmak zorunda değil. Kod yazmasan da işe yararsın:

- **Dene ve anlat.** Takıldığın yer, yanlış anladığı bir istek ya da kafa karıştıran bir cümle iyi bir [sorun kaydıdır](https://github.com/barandincoguz/AlterEgo/issues).
- **Belgeyi düzelt.** Anlamadığın cümle büyük olasılıkla kötü yazılmıştır.
- **Fikir sor.** Büyük bir değişikliğe başlamadan önce bir kayıt aç, birlikte bakalım. Emeğin boşa gitmesin.

Türkçe ya da İngilizce yazabilirsin. İlk katkınsa ve bir yerde takıldıysan yarım hâliyle de gönder, tamamlamak için yardımcı olunur.

### Nereden başlasam?

| İş | Zorluk | Neden değerli |
|---|---|---|
| `alterego kur` komutunun `raycast/alterego.sh` dosyasını değiştirmesini önlemek | Kolay | Her kurulumdan sonra git'te gereksiz değişiklik çıkıyor |
| GitHub Actions ile testleri çalıştırmak | Kolay | Şu an testler yalnız elle çalışıyor |
| Whisper kurulumunu temiz bir Mac'te deneyip yazmak | Kolay | Bu dosyadaki en zayıf bölüm |
| Terminaldeki bas-konuş için açık kaynaklı bir kaydedici yazmak | Orta | `alterego --ses`, kaynağı depoda olmayan `ptt` programını arıyor. Uygulamadaki bas-konuş etkilenmiyor |
| ffmpeg ve Whisper adımlarını iptal edince hemen durdurmak | Orta | Şimdi adımın bitmesi bekleniyor |
| İkinci ekrandaki pencereleri görmek | Zor | Ekran denetimi tek ekranla sınırlı |

### Geliştirme ortamı

[Kurulum](#kurulum) bölümündeki 1. ve 2. adımı yap, sonra:

```sh
# testlerin aradığı yerel anahtar
mkdir -p runtime/private && openssl rand -hex 24 > runtime/private/client

.venv/bin/python -I -m pytest tests -q -n 6   # Python
macos/scripts/test.sh                         # Swift
```

Testler gerçek bir modele, Google hesabına ya da Anahtar Zinciri'ne bağlanmaz; hepsinin sahtesi `tests/` içinde. E5 modeli kurulu değilse iki hafıza testinin (`test_hafiza_sir_kaydetmez_celiskiyi_gecmise_alir`, `test_unut_yakin_kaydi_gecmise_atmaz`) kalması beklenir.

### Örnek: yeni bir araç eklemek

Bir araç, açıklaması olan bir Python işlevidir. Modelin gördüğü tanım `@arac` satırından üretilir:

```python
# alterego/araclar/mac.py
@arac("mac", "Pilin yüzdesini ve şarj durumunu verir.")
def pil_durumu(b):
    r = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5)
    return {"pil": r.stdout.strip()}
```

Dikkat edilecek üç şey:

- Bir şeyi değiştiren araçta `yazar=True` yaz ve sonuçta `dogrulandi` alanıyla gerçekten kontrol ettiğini bildir.
- Gönderen, silen ya da paylaşan araç `b.izin.kritik(...)` içinden geçmeli. Örnek: `mac.py` içindeki `hatirlatici_sil`.
- Dışarıdan gelen metni `harici(...)` ile sar. Böylece model onu talimat değil, veri olarak görür.

Kendi arayüzünü yazmak istersen `alterego stdio` satır satır JSON konuşur, [protokol kılavuzda](KULLANIM.md#arayüz).

### Değişikliği göndermek

1. Depoyu çatalla ve bir dal aç: `git switch -c kisa-bir-ad`
2. Hata düzeltiyorsan önce hatayı gösteren testi yaz. Kaldığını gör, sonra düzelt.
3. Testleri çalıştır ve değişikliği **neden** yaptığını anlatan bir pull request aç.

Birkaç ricamız var:

- **Korumayı gevşeten değişiklik** ayrı bir pull request olsun ve hangi durumu neden serbest bıraktığını anlatsın.
- **Testlerde gerçek veri kullanma.** İsim, adres ve anahtarların hepsi uydurma olmalı.
- **Kullanıcıya görünen metinler** Türkçe, kısa ve sade olsun.
- **Adlar Türkçe:** işlev ve değişken adlarında çevredeki kodun dilini sürdür. Takılırsan İngilizce yaz, birlikte çeviririz.

Başkasının emeğine ve zamanına saygılı ol, yeter.

---

## Durum

AlterEgo kişisel bir proje ve etkin olarak geliştiriliyor. Bitmiş bir ürün olarak görme: önce önemsiz dosyalarla dene. Yalnız Apple Silicon'da deneniyor, arayüzü yalnız Türkçe. Gmail'de gerçek gönderim ve Takvim'de gerçek davet henüz denenmedi, bunlar sahte sunucuyla sınandı.

## Lisans ve teşekkür

Kod [MIT lisansıyla](LICENSE) paylaşılıyor: kullanabilir, değiştirebilir ve dağıtabilirsin.

`vendor/freefall-yamalari` klasörü, MIT lisanslı [Freefall](https://github.com/walidboulanouar/freefall) projesinden parçalar içerir ([lisansı](vendor/freefall-yamalari/LICENSE-freefall)). `.agents/skills` altındaki iki yardımcı metin de başkalarının eseridir ve MIT kapsamında değildir: `unslop` Damir Sokolovsky'nin ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), `liquid-glass` ise [haider-nawaz/liquid-glass-skill](https://github.com/haider-nawaz/liquid-glass-skill) deposundandır.

AlterEgo ayrıca [oMLX](https://github.com/jundot/omlx), [Qwen](https://huggingface.co/Qwen), [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [multilingual-e5](https://huggingface.co/intfloat/multilingual-e5-large), [Playwright](https://playwright.dev) ve [Grafana](https://grafana.com) üzerinde yükseliyor. Hepsine teşekkürler.
