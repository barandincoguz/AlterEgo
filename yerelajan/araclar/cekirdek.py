"""Çekirdek araçlar: dosyalar, terminal, uygulama/URL açma, hafıza, araç yükleme."""
import fnmatch, hashlib, os, shutil, subprocess, time
from pathlib import Path
from . import arac, GRUPLAR, KAYIT
from .. import ayar, terminal as T
from ..baglam import AracHatasi

METIN_UZANTI = {".txt", ".md", ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".yaml", ".yml", ".toml", ".csv", ".tsv",
                ".sh", ".zsh", ".swift", ".c", ".h", ".cpp", ".rs", ".go", ".java", ".kt", ".rb", ".php", ".sql", ".ini",
                ".cfg", ".log", ".xml", ".css", ".scss", ".tex", ".bib", ".r", ".m", ".env.example", ".gitignore", ""}
DONUSTUR = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".html", ".htm", ".epub", ".rtf", ".odt", ".msg"}
GORSEL = {".png", ".jpg", ".jpeg", ".heic", ".tiff", ".gif", ".bmp", ".webp"}


def yol(b, p, var=False):
    q = Path(os.path.expanduser(str(p).strip()))
    if not q.is_absolute():
        q = Path(b.dizin) / q
    if ayar.sir_mi(q):
        raise AracHatasi(f"{q} gizli/kimlik bilgisi içeren bir konum; erişim yok.")
    if var and not q.exists():
        raise AracHatasi(f"Bulunamadı: {q}")
    return q


def yedekle(b, p: Path):
    if p.exists() and p.is_file() and str(p) not in b.olusturulan:
        hedef = ayar.EV / "yedek" / time.strftime("%Y%m%d") / (time.strftime("%H%M%S_") + p.name)
        hedef.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, hedef)
        return str(hedef)


@arac("cekirdek", "Başka bir araç grubunu yükler. Gruplar: " + "; ".join(f"{k}: {v}" for k, v in GRUPLAR.items() if k != "cekirdek"),
      gruplar=("array", "yüklenecek grup adları"))
def araclari_yukle(b, gruplar):
    bilinmeyen = [g for g in gruplar if g not in GRUPLAR]
    if bilinmeyen:
        raise AracHatasi(f"Bilinmeyen grup: {bilinmeyen}. Geçerli: {list(GRUPLAR)}")
    b.gruplar.update(gruplar)
    return {"yuklendi": gruplar, "araclar": sorted(a.ad for a in KAYIT.values() if a.grup in gruplar)}


@arac("cekirdek", "Klasör içeriğini listeler (boyut, değişiklik tarihi). Desen ile süz (ör. *.pdf), derinlik ≤3.",
      yol=("string", "klasör yolu (~ kullanılabilir)"), desen=("string", "glob deseni", False),
      derinlik=("integer", "alt klasör derinliği (varsayılan 1)", False))
def dosya_listele(b, yol, desen="*", derinlik=1):
    kok = globals()["yol"](b, yol, var=True)
    derinlik = max(1, min(int(derinlik or 1), 3))
    satirlar = []
    for dp, dn, fn in os.walk(kok):
        d = Path(dp)
        seviye = len(d.relative_to(kok).parts)
        dn[:] = sorted(x for x in dn if not x.startswith(".") and not ayar.sir_mi(d / x)) if seviye + 1 < derinlik else []
        for ad in sorted(dn) + sorted(fn):
            if ad.startswith(".") or not fnmatch.fnmatch(ad.lower(), (desen or "*").lower()) and not (d / ad).is_dir():
                continue
            p = d / ad
            try:
                st = p.stat()
            except OSError:
                continue
            tur = "klasör" if p.is_dir() else f"{st.st_size} B"
            satirlar.append(f"{p.relative_to(kok)}{'/' if p.is_dir() else ''}\t{tur}\t{time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))}")
            if len(satirlar) >= 300:
                return {"kok": str(kok), "ogeler": satirlar, "not": "ilk 300 öğe"}
    return {"kok": str(kok), "ogeler": satirlar}


@arac("cekirdek", "Dosya okur. Metin/kod doğrudan; PDF, Word, Excel, PowerPoint, HTML Markdown'a çevrilir; görsellerde "
      "yazılar OCR ile okunur. Uzun dosyalarda baslangic (satır) ile devam et.",
      yol=("string", "dosya yolu"), baslangic=("integer", "başlangıç satırı (0)", False))
def dosya_oku(b, yol, baslangic=0):
    p = globals()["yol"](b, yol, var=True)
    if p.is_dir():
        raise AracHatasi("Bu bir klasör; dosya_listele kullan.")
    uz = p.suffix.lower()
    if uz in GORSEL:
        from .mac import ocr_dosya
        return {"dosya": str(p), "ocr": ocr_dosya(p)}
    if uz in DONUSTUR:
        from markitdown import MarkItDown
        metin = MarkItDown(enable_plugins=False).convert(str(p)).text_content
    else:
        ham = p.read_bytes()[:5_000_000]
        if b"\x00" in ham[:4096] and uz not in METIN_UZANTI:
            raise AracHatasi(f"İkili dosya ({uz or 'uzantısız'}, {len(ham)} B); metin değil.")
        metin = ham.decode("utf-8", errors="replace")
    satirlar = metin.splitlines()
    bas = max(0, int(baslangic or 0))
    parca, toplam = [], 0
    for i in range(bas, len(satirlar)):
        toplam += len(satirlar[i]) + 1
        if toplam > 12000:
            break
        parca.append(satirlar[i])
    son = bas + len(parca)
    r = {"dosya": str(p), "satirlar": f"{bas}-{son}/{len(satirlar)}", "icerik": "\n".join(parca)}
    if son < len(satirlar):
        r["devam"] = f"dosya_oku(baslangic={son})"
    return r


@arac("cekirdek", "Dosya yazar (yoksa oluşturur, klasörleri açar). Var olan dosyanın üzerine yazmadan önce otomatik yedek alınır. "
      "ekle=true ile sona ekler.", yazar=True,
      yol=("string", "dosya yolu"), icerik=("string", "dosyanın tam içeriği"), ekle=("boolean", "sona ekle", False))
def dosya_yaz(b, yol, icerik, ekle=False):
    p = globals()["yol"](b, yol)
    vardi = p.exists()
    yedek = yedekle(b, p) if vardi else None
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a" if ekle else "w", encoding="utf-8") as f:
        f.write(icerik)
    if not vardi:
        b.olusturulan.add(str(p))
    ok = p.read_text(encoding="utf-8").endswith(icerik) if ekle else p.read_text(encoding="utf-8") == icerik
    return {"dosya": str(p), "boyut": p.stat().st_size, "yedek": yedek, "dogrulandi": ok}


@arac("cekirdek", "Dosyada tam metin değiştirme (eski metin birebir ve tek olmalı; hepsi=true ile tüm geçişler). Yedek alınır.",
      yazar=True, yol=("string", "dosya yolu"), eski=("string", "değişecek metin (birebir)"),
      yeni=("string", "yeni metin"), hepsi=("boolean", "tüm geçişleri değiştir", False))
def dosya_duzenle(b, yol, eski, yeni, hepsi=False):
    p = globals()["yol"](b, yol, var=True)
    s = p.read_text(encoding="utf-8")
    n = s.count(eski)
    if n == 0:
        raise AracHatasi("Eski metin dosyada yok (boşluk/girinti dahil birebir olmalı). Önce dosya_oku ile bak.")
    if n > 1 and not hepsi:
        raise AracHatasi(f"Eski metin {n} kez geçiyor; daha fazla bağlam ekle ya da hepsi=true kullan.")
    yedek = yedekle(b, p)
    p.write_text(s.replace(eski, yeni) if hepsi else s.replace(eski, yeni, 1), encoding="utf-8")
    return {"dosya": str(p), "degisen": n if hepsi else 1, "yedek": yedek, "dogrulandi": yeni in p.read_text(encoding="utf-8")}


@arac("cekirdek", "Dosya/klasör taşır veya yeniden adlandırır. Hedefte aynı adlı dosya varsa üzerine yazmaz.", yazar=True,
      kaynak=("string", "kaynak yol"), hedef=("string", "hedef yol (klasörse içine taşınır)"))
def dosya_tasi(b, kaynak, hedef):
    k = yol(b, kaynak, var=True)
    h = yol(b, hedef)
    if h.is_dir():
        h = h / k.name
    if h.exists():
        raise AracHatasi(f"Hedef zaten var: {h}. Farklı bir ad seç.")
    h.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(k), str(h))
    if str(k) in b.olusturulan:
        b.olusturulan.add(str(h))
    return {"tasindi": str(h), "dogrulandi": h.exists() and not k.exists()}


@arac("cekirdek", "Dosya/klasörü Çöp Sepeti'ne taşır (geri alınabilir). Ajanın bu görevde oluşturmadığı dosyalar için "
      "kullanıcı onayı istenir.", yazar=True, yol=("string", "silinecek yol"))
def dosya_sil(b, yol):
    p = globals()["yol"](b, yol, var=True)
    if Path(p).resolve() in (Path.home().resolve(), Path("/")) or p.resolve() in [k.resolve() for k in ayar.KORUNAN]:
        raise AracHatasi("Ana klasörler silinemez.")

    def cop():
        r = subprocess.run(["/usr/bin/trash", str(p)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AracHatasi("Çöp'e taşınamadı: " + (r.stderr or r.stdout)[:200])
        return {"cope_tasindi": str(p), "dogrulandi": not p.exists()}

    if str(p) in b.olusturulan:
        return cop()
    boyut = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size
    adet = sum(1 for _ in p.rglob("*")) if p.is_dir() else 1
    r = b.izin.kritik("sil", f"Çöp'e taşı: {p}", f"{adet} öğe, {boyut // 1024} KB. Çöp Sepeti'nden geri alınabilir.",
                      {"yol": str(p), "mtime": p.stat().st_mtime}, cop)
    return r.get("sonuc") or r


@arac("cekirdek", "zsh komutu çalıştırır (çalışma dizini varsayılan ana klasör). Okuma/derleme/test/kurulum serbest; "
      "silme, push, ağ üzerinden veri gönderme, sistem değişikliği onaya tabidir; sudo yok. Uzun süren işler için zaman_asimi ver.",
      yazar=True, komut=("string", "komut"), dizin=("string", "çalışma dizini", False),
      zaman_asimi=("integer", "saniye (varsayılan 120, en çok 1800)", False))
def terminal(b, komut, dizin=None, zaman_asimi=120):
    d = yol(b, dizin or b.dizin, var=True)
    karar, neden = T.degerlendir(komut, str(d))
    b.iz("terminal_karar", komut=komut[:300], karar=karar, neden=neden)
    zaman_asimi = max(5, min(int(zaman_asimi or 120), 1800))
    if karar == "red":
        raise AracHatasi(f"Bu komut çalıştırılmadı: {neden}")
    calis = lambda: T.calistir(komut, str(d), zaman_asimi, b.iptal)  # noqa: E731
    if karar == "sor":
        bas = T._git_kok(d)
        sha = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() if bas else ""
        r = b.izin.kritik("terminal", f"Komut: {komut[:200]}", f"Neden soruluyor: {neden}\nDizin: {d}",
                          {"komut": komut, "dizin": str(d), "head": sha}, calis)
        return r.get("sonuc") or r
    return calis()


@arac("cekirdek", "Uygulama, web adresi ya da dosyayı varsayılan programla açar (ör. 'Safari', 'https://…', '~/x.pdf'). "
      "Sekme açmak için URL ver; tarayıcı=Chrome/Safari/Firefox seçilebilir.",
      hedef=("string", "uygulama adı, URL ya da dosya yolu"), tarayici=("string", "URL için tarayıcı", False))
def uygulama_ac(b, hedef, tarayici=None):
    h = hedef.strip()
    if b.mod == "test":  # gözetimsiz testte gerçek uygulama/sekme açılmaz
        b.ek.setdefault("acilan", []).append(h)
        return {"acildi": h, "test": True, "dogrulandi": True}
    if "://" in h or h.startswith("www."):
        url = h if "://" in h else "https://" + h
        args = ["open", "-a", {"chrome": "Google Chrome"}.get((tarayici or "").lower(), tarayici), url] if tarayici else ["open", url]
    elif h.startswith(("/", "~", ".")):
        args = ["open", str(yol(b, h, var=True))]
    else:
        args = ["open", "-a", h]
    r = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise AracHatasi((r.stderr or "açılamadı").strip()[:200])
    return {"acildi": h, "dogrulandi": True}


@arac("cekirdek", "Kişisel hafızada arar: tercihler, projeler, kişiler, kararlar, geçmiş görevler, öğrenilmiş iş akışları. "
      "gecmis=true eski (geçerliliği bitmiş) bilgileri de getirir.",
      sorgu=("string", "ne aranıyor"), gecmis=("boolean", "eski bilgiler de", False))
def hafiza_ara(b, sorgu, gecmis=False):
    if not b.hafiza:
        raise AracHatasi("Hafıza kapalı.")
    return {"sonuclar": b.hafiza.ara(sorgu, k=8, gecmis=bool(gecmis))}


@arac("cekirdek", "Kalıcı hafızaya bilgi kaydeder: kullanıcı tercihi, proje bilgisi, kişi bilgisi, önemli karar. "
      "Yalnız kalıcı değeri olan, kısa, tek bir olgu yaz (ham konuşma, parola, kimlik bilgisi YOK). "
      "Eski bir bilgiyle çelişirse eskisi otomatik olarak geçmişe alınır.", yazar=True,
      konu=("string", "kime/neye ait (ör. 'Kullanıcı', 'Proje X', 'Ahmet Yılmaz')"),
      bilgi=("string", "tek cümlelik olgu"),
      kategori={"type": "string", "enum": ["tercih", "proje", "kisi", "karar", "bilgi"], "description": "tür"})
def hafiza_kaydet(b, konu, bilgi, kategori):
    if not b.hafiza:
        raise AracHatasi("Hafıza kapalı.")
    return b.hafiza.kaydet(konu, bilgi, kategori, kaynak="kullanici")


@arac("cekirdek", "Hafızadaki bir bilginin geçerliliğini bitirir (artık doğru değilse). Geçmişte kayıtlı kalır.", yazar=True,
      konu=("string", "konu"), bilgi=("string", "artık geçerli olmayan bilgi"))
def hafiza_unut(b, konu, bilgi):
    if not b.hafiza:
        raise AracHatasi("Hafıza kapalı.")
    return b.hafiza.unut(konu, bilgi)
