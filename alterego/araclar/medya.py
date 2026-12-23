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


@arac("medya", "ffmpeg ile ses/video dönüştürür, keser, sıkıştırır, sesi ayırır. secenekler ffmpeg argümanlarıdır "
      "(ör. '-ss 00:01:00 -t 30', '-vn -b:a 192k', '-vf scale=1280:-2'). Var olan çıktının üzerine yazmaz.", yazar=True,
      girdi=("string", "girdi dosyası"), cikti=("string", "çıktı dosyası (uzantı biçimi belirler)"),
      secenekler=("string", "ek ffmpeg seçenekleri", False))
def medya_donustur(b, girdi, cikti, secenekler=""):
    g, c = _yol(b, girdi, var=True), _yol(b, cikti)
    if c.exists():
        raise AracHatasi(f"Çıktı zaten var: {c}")
    import shlex
    ek = shlex.split(secenekler or "")
    if any(x in ("-y", "-f", "-i", "-attach", "-dump_attachment") or "://" in x or
           re.search(r"(?i)^(concat|pipe|file|tcp|udp|rtmp|ftp|http|data):|textfile=|movie=|amovie=|sendcmd|zmq", x) for x in ek):
        raise AracHatasi("Bu seçenekler kullanılamaz (-y, -f, -i, ek dosya/ağ çıktısı, dosya okuyan süzgeç).")
    c.parent.mkdir(parents=True, exist_ok=True)
    b.durum("🎬 ffmpeg çalışıyor…")

    def yaz():
        r = subprocess.run(["ffmpeg", "-nostdin", "-n", "-i", str(g), *ek, str(c)], capture_output=True, timeout=3600)
        if r.returncode != 0:
            raise AracHatasi("ffmpeg: " + r.stderr.decode(errors="replace")[-400:])
        olusturdu(b, c)
        return {"cikti": str(c), **medya_bilgi(b, str(c)), "dogrulandi": c.exists() and c.stat().st_size > 0}
    return yazma_denetimi(b, c, "Medya yazılıyor", yaz)


@arac("medya", "Ses/video dosyasının süresi, çözünürlüğü, kodekleri.", dosya=("string", "dosya"))
def medya_bilgi(b, dosya):
    p = _yol(b, dosya, var=True)
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
                       capture_output=True, text=True, timeout=60)
    d = json.loads(r.stdout or "{}")
    akis = [{k: s.get(k) for k in ("codec_type", "codec_name", "width", "height", "sample_rate", "channels") if s.get(k)}
            for s in d.get("streams", [])]
    f = d.get("format", {})
    return {"sure_sn": round(float(f.get("duration", 0) or 0), 1), "boyut": int(f.get("size", 0) or 0), "akislar": akis}


@arac("medya", "YouTube videosunun altyazısını/otomatik transkriptini metin olarak getirir (özetlemek için).",
      url=("string", "video adresi"), dil=("string", "tercih edilen dil (tr/en)", False))
def youtube_transkript(b, url, dil="tr"):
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
