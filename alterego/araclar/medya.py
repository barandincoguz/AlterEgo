"""Ses/video: Whisper ile yazıya dökme, ffmpeg ile dönüştürme, ffprobe bilgisi, YouTube altyazısı."""
import json, re, subprocess, tempfile
from pathlib import Path
from . import arac
from .cekirdek import yol as _yol, yazma_denetimi, olusturdu
from .. import ayar
from ..baglam import AracHatasi
from ..izin import harici


@arac("medya", "Ses/video dosyasını yerel Whisper (large-v3-turbo) ile yazıya döker; tam metni dosya yanına .txt olarak da kaydeder.",
      yazar=True, dosya=("string", "ses/video dosyası"), dil=("string", "dil kodu (tr, en…; boşsa otomatik)", False))
def ses_yaziya_dok(b, dosya, dil=None):
    p = _yol(b, dosya, var=True)
    b.durum("🎙  yazıya dökülüyor…")
    metin = transkript(p, dil)
    hedef = p.with_suffix(".txt") if not p.with_suffix(".txt").exists() else p.with_name(p.stem + "-transkript.txt")

    def yaz():
        if b.iptal.is_set():
            return {"durum": "durduruldu"}
        with hedef.open("x", encoding="utf-8") as f:
            f.write(metin)
        olusturdu(b, hedef)
        return {"metin": harici("ses", metin, 12000), "tam_metin_dosyasi": str(hedef), "karakter": len(metin),
                "dogrulandi": hedef.read_bytes() == metin.encode("utf-8")}
    return yazma_denetimi(b, hedef, "Ses dökümü", yaz)


def transkript(p, dil=None):
    """Sesli komut için kalıcı dosya üretmez."""
    if not p.is_file() or ayar.sir_mi(p):
        raise AracHatasi("Ses dosyası kullanılamıyor.")
    if not ayar.WHISPER.exists() or not ayar.WHISPER_MODEL.exists():
        raise AracHatasi("Whisper kurulu değil.")
    with tempfile.TemporaryDirectory() as t:
        wav = Path(t) / "a.wav"
        r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-protocol_whitelist", "file,pipe", "-i", str(p.resolve()), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                           capture_output=True, timeout=600)
        if r.returncode != 0:
            raise AracHatasi("ffmpeg dönüştüremedi: " + r.stderr.decode(errors="replace")[-300:])
        r = subprocess.run([str(ayar.WHISPER), "-m", str(ayar.WHISPER_MODEL), "-f", str(wav), "-l", dil or "auto", "-nt", "-np",
                            "-otxt", "-of", str(Path(t) / "out")], capture_output=True, timeout=3600)
        if r.returncode != 0:
            raise AracHatasi("Whisper hata verdi: " + r.stderr.decode(errors="replace")[-300:])
        metin = (Path(t) / "out.txt").read_text(encoding="utf-8", errors="replace").strip()
    if not metin:
        raise AracHatasi("Konuşma algılanamadı.")
    return metin


# Akış belirteci (":v", ":a:0") atılmış adlar. Dosya ya da ağ adresi alan hiçbir seçenek burada yoktur.
_FFMPEG_BAYRAKSIZ = {"-vn", "-an", "-sn", "-dn", "-shortest", "-hide_banner", "-nostats"}
_FFMPEG_DEGERLI = {
    "-ss", "-to", "-t", "-c", "-codec", "-vcodec", "-acodec", "-map", "-frames", "-vframes", "-aframes",
    "-b", "-ab", "-vb", "-crf", "-preset", "-tune", "-r", "-s", "-ar", "-ac", "-aspect", "-g", "-tag",
    "-pix_fmt", "-movflags", "-q", "-qscale", "-metadata", "-map_metadata", "-disposition", "-loglevel", "-v",
    "-profile", "-level", "-threads", "-fps_mode", "-vsync", "-maxrate", "-bufsize",
}
_FFMPEG_SUZGEC = {"-vf", "-af", "-filter", "-filter_complex", "-lavfi"}
_SUZGEC_IZINLI = {
    "scale", "crop", "pad", "fps", "transpose", "hflip", "vflip", "rotate", "format", "eq", "hue",
    "setsar", "setdar", "fade", "trim", "setpts", "unsharp", "boxblur", "gblur", "yadif", "hqdn3d",
    "colorspace", "negate", "edgedetect", "thumbnail", "tile", "showinfo", "null", "reverse", "split", "drawbox",
    "palettegen", "paletteuse", "overlay", "concat", "hstack", "vstack", "xstack", "select", "zoompan", "vignette",
    "colorbalance", "colorchannelmixer", "minterpolate", "cropdetect", "blackdetect",
    "volume", "atempo", "afade", "atrim", "asetpts", "aresample", "aformat", "highpass", "lowpass",
    "bandpass", "equalizer", "bass", "treble", "loudnorm", "dynaudnorm", "acompressor", "alimiter",
    "pan", "channelmap", "anull", "areverse", "asplit", "amix", "amerge", "aselect", "adelay", "aecho",
    "silenceremove", "silencedetect", "showwaves", "showspectrum",
}


def _suzgec_denetle(val):
    # ffmpeg adları okurken tırnağı ve ters bölüyü atar; ad ve dosya denetimi de onlarsız yapılır.
    sade = re.sub(r"[\\']", "", val)
    if "://" in sade or re.search(r"(?i)(textfile|fontfile|filename|file|model_path|commands)\s*=", sade):
        raise AracHatasi("Dosya okuyan/dış kaynaklı ffmpeg süzgeci kullanılamaz.")
    # Tırnak içindeki ve kaçışlı virgül süzgeç ayırmaz: scale='min(1280,iw)':-2
    ayrik = re.sub(r"'[^']*'|\\.", lambda m: re.sub(r"[,;\\']", "", m[0]), val)
    for parca in re.split(r"[,;]", ayrik):
        ad = re.sub(r"\[[^\]]*\]", "", parca).split("=", 1)[0].strip().lower()
        if ad not in _SUZGEC_IZINLI:
            raise AracHatasi(f"İzin verilmeyen ffmpeg süzgeci: {ad or parca}")


def _ffmpeg_secenekleri(secenekler):
    import shlex
    try:
        ham = shlex.split(secenekler or "")
    except ValueError as e:
        raise AracHatasi("ffmpeg seçenekleri ayrıştırılamadı.") from e
    i = 0
    while i < len(ham):
        ad = ham[i].split(":", 1)[0]
        if ad in _FFMPEG_BAYRAKSIZ:
            i += 1
            continue
        if ad not in _FFMPEG_DEGERLI | _FFMPEG_SUZGEC:
            raise AracHatasi(f"İzin verilmeyen ffmpeg seçeneği: {ham[i]}")
        if i + 1 >= len(ham):
            raise AracHatasi(f"ffmpeg seçeneği eksik değer: {ham[i]}")
        val = ham[i + 1]
        if ad in _FFMPEG_SUZGEC:
            _suzgec_denetle(val)
        elif val.startswith("-") or "://" in val or "\n" in val or "\r" in val:
            raise AracHatasi(f"Güvensiz ffmpeg değer: {ham[i]}")
        i += 2
    return ham


@arac("medya", "ffmpeg ile ses/video dönüştürür, keser, sıkıştırır, sesi ayırır. secenekler ffmpeg argümanlarıdır "
      "(ör. '-ss 00:01:00 -t 30', '-vn -b:a 192k', '-vf scale=1280:-2'). Var olan çıktının üzerine yazmaz.", yazar=True,
      girdi=("string", "girdi dosyası"), cikti=("string", "çıktı dosyası (uzantı biçimi belirler)"),
      secenekler=("string", "ek ffmpeg seçenekleri", False))
def medya_donustur(b, girdi, cikti, secenekler=""):
    g, c = _yol(b, girdi, var=True), _yol(b, cikti)
    if c.exists():
        raise AracHatasi(f"Çıktı zaten var: {c}")
    ek = _ffmpeg_secenekleri(secenekler)

    def calistir():
        if b.iptal.is_set():
            return {"durum": "durduruldu"}
        c.parent.mkdir(parents=True, exist_ok=True)
        b.durum("🎬 ffmpeg çalışıyor…")
        r = subprocess.run(["ffmpeg", "-nostdin", "-n", "-i", str(g), *ek, str(c)], capture_output=True, timeout=3600)
        if r.returncode != 0:
            raise AracHatasi("ffmpeg: " + r.stderr.decode(errors="replace")[-400:])
        olusturdu(b, c)
        return {"cikti": str(c), **medya_bilgi(b, str(c)), "dogrulandi": c.exists() and c.stat().st_size > 0}

    return yazma_denetimi(b, c, "Medya dönüştürme", calistir)


@arac("medya", "Ses/video dosyasının süresi, çözünürlüğü, kodekleri.", dosya=("string", "dosya"))
def medya_bilgi(b, dosya):
    p = _yol(b, dosya, var=True)
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise AracHatasi("ffprobe başarısız: " + r.stderr.strip()[-300:])
    d = json.loads(r.stdout or "{}")
    akis = [{k: s.get(k) for k in ("codec_type", "codec_name", "width", "height", "sample_rate", "channels") if s.get(k)}
            for s in d.get("streams", [])]
    f = d.get("format", {})
    return {"sure_sn": round(float(f.get("duration", 0) or 0), 1), "boyut": int(f.get("size", 0) or 0), "akislar": akis}


@arac("medya", "YouTube videosunun altyazısını/otomatik transkriptini metin olarak getirir (özetlemek için).",
      url=("string", "video adresi"), dil=("string", "tercih edilen dil (tr/en)", False))
def youtube_transkript(b, url, dil="tr"):
    from .web import _adres_denetle
    _adres_denetle(url, b.mod == "test")
    import yt_dlp
    with tempfile.TemporaryDirectory() as t:
        opt = {"quiet": True, "skip_download": True, "writesubtitles": True, "writeautomaticsub": True, "no_warnings": True,
               "subtitleslangs": [dil or "tr", "en", "tr", ".*orig"], "subtitlesformat": "vtt", "outtmpl": str(Path(t) / "v")}
        with yt_dlp.YoutubeDL(opt) as y:
            info = y.extract_info(url, download=True)
        vtt = sorted(Path(t).glob("*.vtt"))
        if not vtt:
            raise AracHatasi("Bu videoda altyazı yok. İndirip ses_yaziya_dok kullanılabilir.")
        satirlar, son = [], None
        for s in vtt[0].read_text(encoding="utf-8", errors="replace").splitlines():
            if "-->" in s or not s.strip() or s.startswith(("WEBVTT", "Kind:", "Language:")):
                continue
            s = re.sub(r"<[^>]+>", "", s).strip()
            if s and s != son:
                satirlar.append(s)
                son = s
    metin = " ".join(satirlar)
    return {"baslik": info.get("title"), "kanal": info.get("channel"), "sure_sn": info.get("duration"),
            "dil": vtt[0].suffixes[-2].strip(".") if len(vtt[0].suffixes) > 1 else None,
            "metin": harici("youtube", metin, 14000)}
