"""Bir dosya, klasör ya da uygulama kullanıcıya sorulmadan açılabilir mi?

Açılan şey korumalı alanın dışında çalışır. Bu yüzden karar hedefin yazılışına değil, çözülmüş yoluna ve macOS'un onu hangi
programla açacağına bakar. İzin listesi: tanınmayan tür sorulur."""
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from .baglam import AracHatasi
from .terminal import TERMINAL_UYG

BELGE = frozenset(
    "pdf doc docx xls xlsx ppt pptx odt ods odp rtf rtfd pages numbers key epub txt md markdown csv tsv json jsonl yaml yml xml toml "
    "ini cfg log tex bib srt vtt ics vcf html htm ipynb png jpg jpeg heic heif tiff tif gif bmp webp svg mp3 m4a wav aac flac aiff "
    "ogg opus mp4 mov m4v mkv webm avi zip py js ts tsx jsx css scss swift c h cpp rs go java kt rb php sql r".split())
# Yazmak yönetici ya da onay ister (ayar.kalicilik); ajan buraya sorulmadan uygulama koyamaz.
GUVENILIR = [Path(x) for x in ("/Applications", "/System/Applications", "/System/Library/CoreServices", "/System/Cryptexes",
                               "/System/Volumes/Preboot/Cryptexes")]
CALISTIRAN = re.compile(TERMINAL_UYG.pattern + "|launcher|installer")  # kendisine verilen dosyayı çalıştırabilen programlar


def _guvenilir(p):
    p = str(p).casefold()
    return any(p.startswith(str(k).casefold() + "/") for k in GUVENILIR)


def _calisma_alani():
    from AppKit import NSWorkspace
    return NSWorkspace.sharedWorkspace()


def acan_program(p):
    """macOS bu dosyayı hangi uygulamayla açar? Dosyaya özel "şununla aç" bağını da görür. Bilinmiyorsa None."""
    from Foundation import NSURL
    u = _calisma_alani().URLForApplicationToOpenURL_(NSURL.fileURLWithPath_(str(p)))
    return Path(u.path()) if u else None


def dosya_adresi(adres):
    """file: adresini yola çevirir; %2E gibi kaçışlar ve sondaki / kararı yanıltmasın."""
    u = urlsplit(adres)
    if u.netloc.lower() not in ("", "localhost"):
        raise AracHatasi("Yalnız bu Mac'teki dosyalar açılabilir.")
    return unquote(u.path)


def yol_riski(p):
    """Çözülmüş yol sorulmadan açılamıyorsa nedeni, açılabiliyorsa None."""
    tur = p.suffix.lower().lstrip(".")
    if tur == "app":
        return None if _guvenilir(p) else "Uygulamalar klasörünün dışındaki bir uygulama"
    if p.is_dir() and not _calisma_alani().isFilePackageAtPath_(str(p)):
        return None  # Finder'da açılır
    if tur not in BELGE:
        return "Bu tür dosya açılınca program çalıştırabilir"
    acan = acan_program(p)
    if acan and (CALISTIRAN.search(acan.stem) or not _guvenilir(acan)):
        return f"Bu dosya {acan.stem} ile açılıyor; içindekini çalıştırabilir"
    return None


def uygulama_riski(ad):
    """Adıyla ya da yoluyla verilen uygulama sorulmadan açılamıyorsa nedeni, açılabiliyorsa None."""
    p = ad if "/" in ad else _calisma_alani().fullPathForApplication_(ad)
    if not p:
        raise AracHatasi(f"Bu adda kurulu uygulama bulunamadı: {ad[:80]}")
    return yol_riski(Path(p).expanduser().resolve())
