"""macOS: uygulama betiği (AppleScript), Hatırlatıcılar, bildirim, Kestirmeler, OCR (ekran_oku bilgisayar.py'de)."""
import os, re, subprocess, tempfile, time
from pathlib import Path
from . import arac
from .. import ayar, terminal as T
from ..baglam import AracHatasi
from ..izin import BelirsizSonuc, harici, temiz
from ..llm import Iptal
from .cekirdek import _altinda


def _osa_hatasi(stderr):
    izin = re.search(r"\(-(?:1743|1744|10004)\)|not (?:authorized|allowed)", stderr, re.I)
    return "AppleScript: " + stderr.strip()[:300] + (
        " (macOS izni gerekiyor: Sistem Ayarları → Gizlilik ve Güvenlik → Otomasyon'da AlterEgo'ya bu uygulama için izin verilmeli)" if izin else "")


def osa(betik, *argv, zaman=30, iptal=None):
    """Süre dolunca ya da kullanıcı durdurunca beklemeden bırakır."""
    p = subprocess.Popen(["osascript", "-e", betik, "--", *argv], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    son = time.monotonic() + zaman
    try:
        while True:
            try:
                out, err = p.communicate(timeout=.1)
                break
            except subprocess.TimeoutExpired:
                if iptal is not None and iptal.is_set():
                    raise Iptal() from None
                if time.monotonic() > son:
                    raise subprocess.TimeoutExpired("osascript", zaman) from None
    except BaseException:
        p.kill()
        p.communicate()
        raise
    if p.returncode != 0:
        raise AracHatasi(_osa_hatasi(err))
    return out.strip()


# ---- Hazır aracı olmayan uygulama işleri ----
# Bu betik korumalı alanda çalışamaz (bkz. terminal.BETIK_GEREK). Güvence: hedef uygulama adı düz yazılmış ve açık olmalı; kabuk,
# dosya, pano, ağ adresi ve ham olay kodu kapalı; betiğin tamamını kullanıcı görüp onaylar.
_PARCA = re.compile(r'"((?:[^"\\]|\\.)*)"|\(\*.*?\*\)|--[^\n]*|#[^\n]*', re.S)
_YASAK = re.compile(r"\b(?:script|javascript|framework|clipboard|machine|eof|write|read(?!\s+status)|administrator|"
                    r"open\s+(?:for\s+access|location)|hidden\s+answer|mount\s+volume|system\s+attribute)\b", re.I)
_KAPALI = {"finder", "system events", "system settings", "system preferences", "keychain access", "passwords", "1password", "bitwarden", "alterego"}
_TR_EK = {"kişiler": "Contacts", "kişilerim": "Contacts", "rehber": "Contacts", "finder": "Finder"}
UZUN_CIKTI, DOSYALIK_CIKTI = 4000, 1000
BETIK_SINIRI = 1000  # onay kartında en uzun başlıkla birlikte tamamı görünür (bkz. izin.PencereSorucu, 1400)


def _kurulu_ad(ad):
    from .bilgisayar import TR_ADLAR, uygulamalar
    ad = Path(ad).name.removesuffix(".app").strip()
    ad = _TR_EK.get(ad.casefold()) or TR_ADLAR.get(ad.casefold()) or ad
    if ad.casefold() in _KAPALI or T.TERMINAL_UYG.search(ad):
        raise AracHatasi(f"{ad} betikle yönetilemez. Dosya işi için dosya araçlarını, komut için terminali, arayüz için `bilgisayar`ı kullan.")
    kurulu = {x.casefold(): x for x in [*uygulamalar(), *(p.stem for p in (ayar.HOME / "Applications").glob("*.app"))]}
    if ad.casefold() not in kurulu:
        yakin = [x for k, x in kurulu.items() if ad.casefold()[:4] in k][:5]
        raise AracHatasi(f"{ad} kurulu değil." + (f" Benzerleri: {', '.join(yakin)}" if yakin else ""))
    return kurulu[ad.casefold()]


def _korunan_yol(metin):
    p = metin.removeprefix("file://")
    if not p.startswith(("/", "~")):
        p = "/" + "/".join(p.split(":")[1:]) if ":" in p else ""  # "Macintosh HD:Users:…"
    return bool(p) and "\0" not in p and "\n" not in p and (ayar.sir_mi(p) or _altinda(Path(p).expanduser(), ayar.DAIMA_KORUNAN))


def betik_denetle(betik):
    """(yorumsuz betik, uygulamalar). Yasak bir şey varsa AracHatasi. Metin sabitleri kod sayılmaz."""
    betik = re.sub(r"\r\n?|[\u2028\u2029\x85]", "\n", str(betik))
    dizgeler = []

    def ayir(m):
        if m[1] is None:
            return " "  # yorum
        dizgeler.append(m[1])
        return f'"{len(dizgeler) - 1}"'
    kod = re.sub(r"¬[ \t]*\n", " ", _PARCA.sub(ayir, betik))
    if re.search(r"[|«»\\]|[\x00-\x08\x0b-\x1f]|\(\*", kod) or re.search(r'"(?!\d+")', re.sub(r'"\d+"', "", kod)):
        raise AracHatasi("Betikte kapanmamış tırnak/yorum, |ad| ya da «ham kod» var; düz AppleScript yaz.")
    if y := _YASAK.search(kod):
        raise AracHatasi(f"Betikte `{y[0]}` kullanılamaz: uygulama betiği kabuk, dosya, pano ve web adresi açamaz. O adımı ilgili araçla yap.")
    if any(_korunan_yol(d) for d in dizgeler):
        raise AracHatasi("Betik gizli ya da korunan bir konumu gösteriyor.")
    hedefler = []
    for m in re.finditer(r'\bapp(?:lication)?\b(?:\s*"(\d+)")?', kod, re.I):
        if m[1] is None:
            raise AracHatasi('Uygulama adını düz yaz: tell application "Contacts".')
        dizgeler[int(m[1])] = ad = _kurulu_ad(dizgeler[int(m[1])])
        if ad not in hedefler:
            hedefler.append(ad)
    if not hedefler:
        raise AracHatasi('Betik bir uygulamayı hedeflemeli: tell application "Contacts" … end tell.')
    temiz = re.sub(r'"(\d+)"', lambda m: f'"{dizgeler[int(m[1])]}"', kod)
    return "\n".join(s.rstrip() for s in temiz.splitlines() if s.strip()), hedefler


def _kartta_gorunur(betik):
    """Kullanıcı yalnız gördüğünü onaylar: kartta kısalacak ya da farklı görünecek betik sorulmadan modele döner."""
    if len(betik) > BETIK_SINIRI:
        raise AracHatasi(f"Betik {len(betik)} karakter; onay kartına en çok {BETIK_SINIRI} sığar. Çalıştırılmadı ve kullanıcıya sorulmadı. "
                         "İşi tek başına çalışan daha kısa betiklere böl ve parça parça çağır.")
    if temiz(betik, BETIK_SINIRI) != betik:
        raise AracHatasi("Betikte onay kartında görünmeyen karakterler var (sıfır genişlikli, yön değiştiren ya da özel). Çalıştırılmadı ve "
                         "kullanıcıya sorulmadı. O karakterleri çıkarıp yeniden dene.")


def _derle(betik):
    """Yazım hatası kullanıcıya sorulmadan modele döner. Derleme uygulamayı açmaz, betiği çalıştırmaz."""
    with tempfile.TemporaryDirectory() as d:
        try:
            r = subprocess.run(["osacompile", "-o", d + "/b.scpt", "-e", betik], capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            return
    if r.returncode != 0:
        raise AracHatasi("Betik derlenmedi, çalıştırılmadı ve kullanıcıya sorulmadı. Düzelt: " + r.stderr.strip()[:300])


def _cikti_yaz(metin):
    d = ayar.EV / "ciktilar"
    d.mkdir(parents=True, exist_ok=True)
    for eski in d.glob("betik-*.txt"):  # kişisel veri birikmesin
        if time.time() - eski.stat().st_mtime > 86400:
            eski.unlink(missing_ok=True)
    p = d / f"betik-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000:06d}.txt"
    with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(metin)
    return p


@arac("cekirdek", "Kurulu bir Mac uygulamasını AppleScript ile yönetir: Contacts (Kişiler), Notes, Calendar, Reminders, Music, Mail, Safari… "
      "Hazır aracı olmayan uygulama işinde ilk yol budur; ekranı kullanmaktan hızlı ve kesindir. Betik tek başına çalışmalı: "
      "tell application \"Contacts\" … end tell; uygulama adı İngilizce. Sonucu return et; listeyi satır satır ver "
      "(set AppleScript's text item delimiters to linefeed, sonra return (name of every person) as text). Değişiklik yapıyorsan sonunda "
      "yeni durumu okuyup return et. Kabuk, dosya, pano, Finder ve System Events kapalı. Kullanıcı betiği görüp onaylar; "
      f"en çok {BETIK_SINIRI} karakter, uzun işi birkaç betiğe böl.",
      yazar=True, betik=("string", "AppleScript"), zaman_asimi=("integer", "saniye (varsayılan 60, en çok 600)", False))
def uygulama_betigi(b, betik, zaman_asimi=60):
    betik, hedefler = betik_denetle(betik)
    _kartta_gorunur(betik)
    _derle(betik)

    def calis():
        if b.mod == "test":
            return {"cikti": "", "test": True}
        try:
            cikti = osa(betik, zaman=max(5, min(int(zaman_asimi or 60), 600)), iptal=b.iptal)
        except (Iptal, subprocess.TimeoutExpired):
            raise BelirsizSonuc("betik yarıda kesildi, bir kısmı uygulanmış olabilir") from None
        r = {"satir": len(cikti.splitlines()), "cikti": harici(hedefler[0], cikti, UZUN_CIKTI)}
        if len(cikti) > DOSYALIK_CIKTI:
            r.update(dosya=str(_cikti_yaz(cikti)), **{"not": (
                "Tamamı `dosya`da (UTF-8, satır satır). Uygulamayı yeniden okuma, satırları elle yazma: tablo ya da belge için "
                "python_calistir(kod=…) ile bu dosyayı oku. Excel: pandas.DataFrame(…).to_excel(yol, index=False).")})
            if len(cikti) > UZUN_CIKTI:
                r["cikti"] = harici(hedefler[0], cikti, 1200) + "\n[yalnız başı]"
        elif not cikti:
            r["not"] = "Betik hatasız bitti ama bir şey döndürmedi; sonucu görmedin."
        if "missing value" in cikti:
            r["not"] = (r.get("not", "") + " Bazı alanlar boş ('missing value'): çıktıda boş bırak, bu sözü yazma.").strip()
        return r
    r = b.izin.kritik("uygulama_betigi", f"{' ve '.join(hedefler)} uygulamasında bu betik çalıştırılsın mı?",
                      "AppleScript:\n" + betik, {"betik": betik}, calis)
    return r.get("sonuc") or r


def ocr_dosya(p: Path):
    from PIL import Image
    import io
    from .bilgisayar import ocr_png
    with Image.open(p) as im:
        im.thumbnail((4096, 4096))
        rgb = im.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, "PNG")
        veri = buf.getvalue()
        if len(veri) > 8 * 1024 * 1024:
            for kalite in (85, 70, 50):
                buf = io.BytesIO()
                rgb.save(buf, "JPEG", quality=kalite)
                veri = buf.getvalue()
                if len(veri) <= 8 * 1024 * 1024:
                    break
            if len(veri) > 8 * 1024 * 1024:
                rgb.thumbnail((2048, 2048))
                buf = io.BytesIO()
                rgb.save(buf, "JPEG", quality=70)
                veri = buf.getvalue()
    return "\n".join(r["text"] for r in ocr_png(veri) if r["confidence"] > 0.3)


@arac("mac", "macOS Hatırlatıcılar'a hatırlatıcı ekler (iPhone ile eşitlenir). zaman: 'YYYY-MM-DD HH:MM'.", yazar=True,
      baslik=("string", "hatırlatıcı"), zaman=("string", "uyarı zamanı (isteğe bağlı)", False),
      liste=("string", "liste adı (isteğe bağlı)", False), notlar=("string", "not", False))
def hatirlatici_ekle(b, baslik, zaman=None, liste=None, notlar=None):
    from datetime import datetime
    if zaman:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", zaman):
            raise AracHatasi("Geçersiz zaman biçimi. 'YYYY-MM-DD HH:MM' kullanın.")
        try:
            datetime.strptime(zaman, "%Y-%m-%d %H:%M")
        except ValueError as e:
            raise AracHatasi("Geçersiz tarih/saat.") from e
    if b.mod == "test":
        b.ek.setdefault("hatirlaticilar", []).append((baslik, zaman, liste))
        return {"eklendi": baslik, "dogrulandi": True, "test": True}
    betik = '''on run argv
set {b, z, l, n} to argv
tell application "Reminders"
  if l is "" then
    set hedef to default list
  else
    set hedef to list l
  end if
  set r to make new reminder at end of reminders of hedef with properties {name:b}
  if n is not "" then set body of r to n
  if z is not "" then
    set d to current date
    set day of d to 1
    set year of d to (text 1 thru 4 of z) as integer
    set month of d to (text 6 thru 7 of z) as integer
    set day of d to (text 9 thru 10 of z) as integer
    set hours of d to (text 12 thru 13 of z) as integer
    set minutes of d to (text 15 thru 16 of z) as integer
    set seconds of d to 0
    set remind me date of r to d
  end if
  return id of r
end tell
end run'''
    rid = osa(betik, baslik, zaman or "", liste or "", notlar or "", iptal=b.iptal)
    return {"eklendi": baslik, "zaman": zaman, "id": rid, "dogrulandi": bool(rid)}


def hatirlatici_satirlari(liste=None, bugune_kadar=False, iptal=None):
    """'liste | ad | tarih' satırları; bugune_kadar: yalnız bugün ve süresi geçmiş, tarihli öğeler."""
    kosul = "completed is false"
    if bugune_kadar:
        kosul += " and remind me date is not missing value and remind me date < sinir"
    betik = f'''on run argv
set l to item 1 of argv
set out to ""
set sinir to (current date)
set time of sinir to 0
set sinir to sinir + 1 * days
tell application "Reminders"
  if l is "" then
    set ls to lists
  else
    set ls to {{list l}}
  end if
  repeat with x in ls
    repeat with r in (reminders of x whose {kosul})
      set out to out & (name of x) & " | " & (name of r) & " | " & ((remind me date of r) as string) & linefeed
    end repeat
  end repeat
end tell
return out
end run'''
    return osa(betik, liste or "", zaman=60, iptal=iptal).splitlines()[:100]


@arac("mac", "Hatırlatıcılar'daki tamamlanmamış öğeleri listeler.", liste=("string", "liste adı (isteğe bağlı)", False))
def hatirlaticilari_listele(b, liste=None):
    if b.mod == "test":
        return {"hatirlaticilar": [f"{x[2] or 'Anımsatıcılar'} | {x[0]} | {x[1]}" for x in b.ek.get("hatirlaticilar", [])]}
    return {"hatirlaticilar": hatirlatici_satirlari(liste, iptal=b.iptal)}


HATIRLATICI_BUL = '''on run argv
set aranan to item 1 of argv
set out to ""
tell application "Reminders"
  repeat with x in lists
    repeat with r in (reminders of x whose completed is false and name contains aranan)
      set z to remind me date of r
      if z is missing value then
        set z to ""
      else
        set z to z as string
      end if
      set out to out & (id of r) & tab & z & tab & (name of x) & tab & (name of r) & linefeed
    end repeat
  end repeat
end tell
return out
end run'''
HATIRLATICI_SIL = '''on run argv
set k to item 1 of argv
tell application "Reminders"
  delete (reminder id k)
  delay 0.3
  if exists (reminder id k) then return "duruyor"
end tell
return "silindi"
end run'''


@arac("mac", "Hatırlatıcılar'dan tamamlanmamış bir öğeyi siler. Adını ver; aynı adda birden çok varsa dönen kimliklerden birini seç. Onayı sistem sorar.",
      yazar=True, baslik=("string", "silinecek hatırlatıcının adı"),
      kimlik=("string", "x-apple-reminder://… (biliyorsan ya da birden çok eşleşme varsa)", False))
def hatirlatici_sil(b, baslik, kimlik=None):
    baslik = baslik.strip()
    if not baslik:
        raise AracHatasi("Silinecek hatırlatıcının adını ver.")
    if b.mod == "test":
        satirlar = [[str(i), x[1] or "", x[2] or "Anımsatıcılar", x[0]] for i, x in enumerate(b.ek.get("hatirlaticilar", [])) if baslik.casefold() in x[0].casefold()]
    else:
        satirlar = [s.split("\t", 3) for s in osa(HATIRLATICI_BUL, baslik, zaman=60, iptal=b.iptal).splitlines()]
        satirlar = [s for s in satirlar if len(s) == 4]
    if kimlik:
        bulunan = [s for s in satirlar if s[0] == kimlik.strip()]
    else:
        bulunan = [s for s in satirlar if s[3].strip().casefold() == baslik.casefold()] or satirlar
    if not bulunan:
        raise AracHatasi(f"“{baslik}” adında tamamlanmamış hatırlatıcı bulunamadı. hatirlaticilari_listele ile adlara bak.")
    if len(bulunan) > 1:
        raise AracHatasi("Birden çok hatırlatıcı uyuyor, hiçbiri silinmedi. Hangisi olduğunu kimlik ile ver: " +
                         "; ".join(f"{i} = {ad} ({liste}{', ' + z if z else ''})" for i, z, liste, ad in bulunan[:10]))
    i, z, liste, ad = bulunan[0]

    def sil():
        if b.mod == "test":
            b.ek["hatirlaticilar"].pop(int(i))
            return {"silindi": ad, "dogrulandi": True, "test": True}
        try:
            tamam = osa(HATIRLATICI_SIL, i, iptal=b.iptal) == "silindi"
        except (Iptal, subprocess.TimeoutExpired):
            raise BelirsizSonuc("silme yarıda kesildi") from None
        return {"silindi": ad, "liste": liste, "dogrulandi": True} if tamam else {"silinemedi": ad, "dogrulandi": False}
    r = b.izin.kritik("hatirlatici_sil", "Hatırlatıcı silinsin mi?", f"{ad}\nListe: {liste}" + (f"\nZaman: {z}" if z else ""), {"kimlik": i, "ad": ad}, sil)
    return r.get("sonuc") or r


@arac("mac", "macOS bildirimi gösterir.", baslik=("string", "başlık"), mesaj=("string", "mesaj"))
def bildirim_gonder(b, baslik, mesaj):
    if b.mod == "test":
        return {"gosterildi": True, "test": True}
    osa('on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run', baslik[:100], mesaj[:400])
    return {"gosterildi": True}


@arac("mac", "Kullanıcının Kestirmeler (Shortcuts) listesini verir.")
def kestirmeleri_listele(b):
    if b.mod == "test":
        return {"kestirmeler": ["Test Kestirmesi"]}
    r = subprocess.run(["shortcuts", "list"], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise AracHatasi("Kestirmeler listelenemedi: " + r.stderr.strip()[:200])
    return {"kestirmeler": r.stdout.splitlines()[:200]}


@arac("mac", "Bir Kestirme (Shortcut) çalıştırır. Kestirmeler mesaj gönderme gibi her şeyi yapabildiği için, "
      "ayarda serbest bırakılmamışsa onay istenir.", yazar=True,
      ad=("string", "kestirme adı"), girdi=("string", "girdi metni (isteğe bağlı)", False))
def kestirme_calistir(b, ad, girdi=None):
    if not ad or ad.startswith("-"):
        raise AracHatasi("Geçersiz kestirme adı.")
    if b.mod == "test":
        r = b.izin.kritik("kestirme", f"Kestirme çalıştır: {ad}", "", {"ad": ad}, lambda: {"cikti": "", "dogrulandi": True})
        return r.get("sonuc") or r
    def calis():
        args = ["shortcuts", "run", ad]
        r = subprocess.run(args, input=(girdi or "").encode(), capture_output=True, timeout=300)
        if r.returncode != 0:
            raise AracHatasi(r.stderr.decode(errors="replace")[:300] or "çalışmadı")
        return {"cikti": r.stdout.decode(errors="replace")[:4000], "dogrulandi": True}
    if ad in ayar.ayarlar().get("serbest_kestirmeler", []):
        return calis()
    r = b.izin.kritik("kestirme", f"Kestirme çalıştır: {ad}", f"Girdi: {(girdi or '')[:200]}", {"ad": ad, "girdi": girdi}, calis)
    return r.get("sonuc") or r
