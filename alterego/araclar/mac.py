"""macOS: Hatırlatıcılar, bildirim, Kestirmeler, OCR (ekran_oku bilgisayar.py'de)."""
import subprocess
from pathlib import Path
from . import arac
from .. import ayar
from ..baglam import AracHatasi


def osa(betik, *argv, zaman=30):
    r = subprocess.run(["osascript", "-e", betik, "--", *argv], capture_output=True, text=True, timeout=zaman)
    if r.returncode != 0:
        raise AracHatasi("AppleScript: " + r.stderr.strip()[:300] + " (Otomasyon izni gerekebilir: Sistem Ayarları → Gizlilik → Otomasyon)")
    return r.stdout.strip()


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
    import re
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
    rid = osa(betik, baslik, zaman or "", liste or "", notlar or "")
    return {"eklendi": baslik, "zaman": zaman, "id": rid, "dogrulandi": bool(rid)}


def hatirlatici_satirlari(liste=None, bugune_kadar=False):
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
    return osa(betik, liste or "", zaman=60).splitlines()[:100]


@arac("mac", "Hatırlatıcılar'daki tamamlanmamış öğeleri listeler.", liste=("string", "liste adı (isteğe bağlı)", False))
def hatirlaticilari_listele(b, liste=None):
    if b.mod == "test":
        return {"hatirlaticilar": [f"{x[2] or 'Anımsatıcılar'} | {x[0]} | {x[1]}" for x in b.ek.get("hatirlaticilar", [])]}
    return {"hatirlaticilar": hatirlatici_satirlari(liste)}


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
