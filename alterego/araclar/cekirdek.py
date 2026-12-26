"""Çekirdek araçlar: dosyalar, terminal, uygulama/URL açma, hafıza, araç yükleme."""
import json, fnmatch, hashlib, os, re, shutil, subprocess, time
from pathlib import Path
from urllib.parse import unquote
from . import arac, GRUPLAR, KAYIT
from .. import acma, ayar, defter, terminal as T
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


def _altinda(p, koklar):
    r = str(T._r(p)).casefold()
    return any(r == str(T._r(k)).casefold() or r.startswith(str(T._r(k)).casefold() + "/") for k in koklar)


def _iceriyor(p, koklar):
    r = str(T._r(p)).casefold().rstrip("/")
    if not r:
        return bool(koklar)
    return any((rk := str(T._r(k)).casefold().rstrip("/")) == r or rk.startswith(r + "/") for k in koklar)


def _atomik_yaz(p: Path, veri: bytes):
    import tempfile
    p.parent.mkdir(parents=True, exist_ok=True)
    mod = None
    if p.exists():
        try:
            mod = p.stat().st_mode & 0o777
        except OSError:
            pass
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(veri)
            f.flush()
            os.fsync(f.fileno())
        if mod is not None:
            os.chmod(tmp, mod)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _yer_denetimi(b, p, eylem, fn):
    """Ajanın kendi kodu/ayarı/defteri/yedekleri asla; kalıcılık noktaları (oturum açılışı, kabuk/git ayarı) onayla.
    Diğer her yer serbest."""
    if _altinda(p, ayar.DAIMA_KORUNAN):
        raise AracHatasi("Ajanın kendi kodu, ayarları, defteri ve yedekleri araçlarla değiştirilemez.")
    if _altinda(p, ayar.kalicilik()):
        r = b.izin.kritik("kalici", f"{eylem}: {p}", "Bu dosya oturum açılışında ya da her komut/git işleminde çalışan bir "
                          "ayar ya da kurulu bir uygulama. Değişiklik kalıcı davranış değişikliği demek.", {"yol": str(p), "eylem": eylem}, fn)
        return r.get("sonuc") or r
    return fn()


def yazma_denetimi(b, p, eylem, fn, tam=False):
    """Yazan dosya araçları için yer denetimi; yazılan sürüm iş defterine girer.
    tam: dosyanın bütün içeriği yenisiyle değişiyor. Ajanın görmediği bir şey silinecekse yazılmaz."""
    def engelle():
        engel = tam and defter.ustune_yazma_engeli(b, p)
        if engel:
            raise AracHatasi(engel)

    def yap():
        engelle()  # onay beklenirken kullanıcı dosyayı değiştirmiş olabilir
        once = defter.surum(p)
        r = fn()
        if defter.surum(p) != once:
            defter.kaydet(b, "yaz", p, once, r.get("yedek") if isinstance(r, dict) else None, tam=tam or once is None)
        return r
    if not _altinda(p, ayar.DAIMA_KORUNAN):
        engelle()
    return _yer_denetimi(b, p, eylem, yap)


def kendi_mi(b, p: Path):
    """Ajan bu dosyayı bu görevde mi oluşturdu? Yol + inode birlikte: aynı ada sonradan taşınan kullanıcı dosyası sayılmaz."""
    try:
        return str(p) in b.olusturulan and b.ek.get("inode", {}).get(str(p)) == p.stat().st_ino
    except OSError:
        return False


def olusturdu(b, p: Path):
    b.olusturulan.add(str(p))
    try:
        b.ek.setdefault("inode", {})[str(p)] = p.stat().st_ino
    except OSError:
        pass


def yedekle(b, p: Path):
    # Ajanın kendi dosyası yedeklenmez; ama son yazdığından beri değiştiyse içinde kullanıcının eki vardır.
    if p.exists() and p.is_file() and not (kendi_mi(b, p) and defter.kendi_surumu(p)):
        hedef = ayar.EV / "yedek" / time.strftime("%Y%m%d") / (str(time.time_ns()) + "_" + p.name)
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
            p = d / ad
            if ad.startswith(".") or ayar.sir_mi(p) or (not fnmatch.fnmatch(ad.lower(), (desen or "*").lower()) and not p.is_dir()):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            tur = "klasör" if p.is_dir() else f"{st.st_size} B"
            satirlar.append(f"{p.relative_to(kok)}{'/' if p.is_dir() else ''}\t{tur}\t{time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))}")
            if len(satirlar) >= 300:
                return {"kok": str(kok), "not": "ilk 300 öğe; devamı var, desen ya da alt klasörle daralt", "ogeler": satirlar}  # not önce: kesilirse kaybolmasın
    return {"kok": str(kok), "ogeler": satirlar}


@arac("cekirdek", "Dosya okur. Metin/kod doğrudan; PDF, Word, Excel, PowerPoint, HTML Markdown'a çevrilir; görsellerde "
      "yazılar OCR ile okunur. Yanıtta `devam` varsa dosya bitmemiştir: içindeki değerlerle yeniden çağır.",
      yol=("string", "dosya yolu"), baslangic=("integer", "başlangıç satırı (0)", False),
      karakter=("integer", "o satırda başlanacak karakter (0); yalnız `devam` verirse", False))
def dosya_oku(b, yol, baslangic=0, karakter=0):
    p = globals()["yol"](b, yol, var=True)
    if p.is_dir():
        raise AracHatasi("Bu bir klasör; dosya_listele kullan.")
    uz = p.suffix.lower()
    kesildi = False
    if uz in GORSEL:
        from .mac import ocr_dosya
        from ..izin import harici
        o = ocr_dosya(p)
        return {"dosya": str(p), "ocr": harici(f"ocr:{p.name}", o) if isinstance(o, str) else o}
    if uz in (".xlsx", ".xlsm"):
        from .belge import excel_metni
        metin = excel_metni(p)
    elif uz in DONUSTUR:
        from markitdown import MarkItDown
        metin = MarkItDown(enable_plugins=False).convert(str(p)).text_content
    else:
        with open(p, "rb") as f:
            ham = f.read(5_000_001)
        kesildi = len(ham) > 5_000_000
        ham = ham[:5_000_000]
        if b"\x00" in ham[:4096] and uz not in METIN_UZANTI:
            raise AracHatasi(f"İkili dosya ({uz or 'uzantısız'}, {len(ham)} B); metin değil.")
        metin = ham.decode("utf-8", errors="replace")
    satirlar = metin.splitlines()
    bas, kar = max(0, int(baslangic or 0)), max(0, int(karakter or 0))
    kar0 = kar
    parca, kalan, i = [], 12000, bas
    while i < len(satirlar) and kalan > 0:
        satir = satirlar[i][kar:]
        # Bütçe JSON'a çevrilmiş uzunlukla ölçülür: tırnak ve sekme kaçışla büyür, ajan sonucu 14.000'de keser.
        boy = len(json.dumps(satir, ensure_ascii=False))
        if boy > kalan:
            if not parca:  # tek satır sığmıyor: satırın içinden devam edilir
                n = len(satir)
                while len(json.dumps(satir[:n], ensure_ascii=False)) > kalan:
                    n = n * 9 // 10
                parca.append(satir[:n])
                kar += n
            else:
                kar = 0
            break
        parca.append(satir)
        kalan, i, kar = kalan - boy, i + 1, 0
    from ..izin import harici
    r = {"dosya": str(p), "satirlar": f"{bas}-{i}/{len(satirlar)}"}
    if kesildi:
        r["not"] = "dosya 5 MB sınırında kesildi"
    if i < len(satirlar):  # içerikten önce: sonuç kesilse bile kaybolmaz
        r["devam"] = {"baslangic": i, **({"karakter": kar} if kar else {})}
    r["icerik"] = harici(f"dosya:{p.name}", "\n".join(parca))
    defter.okundu(b, p, bas, kar0, r.get("devam"))
    return r


@arac("cekirdek", "Dosya yazar (yoksa oluşturur, klasörleri açar). Var olan dosyanın üzerine yazmadan önce onu dosya_oku ile oku; otomatik yedek alınır. "
      "ekle=true ile sona ekler.", yazar=True,
      yol=("string", "dosya yolu"), icerik=("string", "dosyanın tam içeriği"), ekle=("boolean", "sona ekle", False))
def dosya_yaz(b, yol, icerik, ekle=False):
    p = globals()["yol"](b, yol)
    if p.is_symlink():
        raise AracHatasi("Sembolik bağlantıya yazılamaz.")

    def yap():
        vardi = p.exists()
        kendi = kendi_mi(b, p) if vardi else False
        beklenen = (p.read_bytes() if ekle and vardi else b"") + icerik.encode("utf-8")
        yedek = yedekle(b, p) if vardi else None
        p.parent.mkdir(parents=True, exist_ok=True)
        if ekle:
            with open(p, "a", encoding="utf-8") as f:
                f.write(icerik)
        else:
            _atomik_yaz(p, beklenen)
        if not vardi or kendi:
            olusturdu(b, p)
        ok = p.read_bytes() == beklenen
        return {"dosya": str(p), "boyut": p.stat().st_size, "yedek": yedek, "dogrulandi": ok}
    return yazma_denetimi(b, p, "Dosya yazılıyor", yap, tam=not ekle)


@arac("cekirdek", "Dosyada tam metin değiştirme (eski metin birebir ve tek olmalı; hepsi=true ile tüm geçişler). Yedek alınır.",
      yazar=True, yol=("string", "dosya yolu"), eski=("string", "değişecek metin (birebir)"),
      yeni=("string", "yeni metin"), hepsi=("boolean", "tüm geçişleri değiştir", False))
def dosya_duzenle(b, yol, eski, yeni, hepsi=False):
    p = globals()["yol"](b, yol, var=True)
    if p.is_symlink():
        raise AracHatasi("Sembolik bağlantı düzenlenemez.")
    if not eski:
        raise AracHatasi("Değiştirilecek metin boş olamaz.")
    s = p.read_bytes().decode("utf-8")
    n = s.count(eski)
    if n == 0:
        raise AracHatasi("Eski metin dosyada yok (boşluk/girinti dahil birebir olmalı). Önce dosya_oku ile bak.")
    if n > 1 and not hepsi:
        raise AracHatasi(f"Eski metin {n} kez geçiyor; daha fazla bağlam ekle ya da hepsi=true kullan.")

    def yap():
        if p.read_bytes() != s.encode("utf-8"):
            raise AracHatasi("Dosya değişti. Önce yeniden oku.")
        kendi = kendi_mi(b, p)
        yedek = yedekle(b, p)
        beklenen = s.replace(eski, yeni, -1 if hepsi else 1).encode("utf-8")
        _atomik_yaz(p, beklenen)
        if kendi:
            olusturdu(b, p)
        return {"dosya": str(p), "degisen": n if hepsi else 1, "yedek": yedek, "dogrulandi": p.read_bytes() == beklenen}
    return yazma_denetimi(b, p, "Dosya düzenleniyor", yap)


@arac("cekirdek", "Dosya/klasör taşır veya yeniden adlandırır. Hedefte aynı adlı dosya varsa üzerine yazmaz.", yazar=True,
      kaynak=("string", "kaynak yol"), hedef=("string", "hedef yol (klasörse içine taşınır)"))
def dosya_tasi(b, kaynak, hedef):
    k = yol(b, kaynak, var=True)
    h = yol(b, hedef)
    if h.is_dir():
        h = h / k.name
    if h.exists() or h.is_symlink():
        raise AracHatasi(f"Hedef zaten var: {h}. Farklı bir ad seç.")
    if _altinda(k, ayar.DAIMA_KORUNAN) or _iceriyor(k, ayar.DAIMA_KORUNAN + ayar.SIRLAR + ayar.KORUNAN):
        raise AracHatasi("Bu klasör/dosya taşınamaz.")
    if _altinda(h, ayar.DAIMA_KORUNAN) or _iceriyor(h, ayar.DAIMA_KORUNAN + ayar.SIRLAR + ayar.KORUNAN):
        raise AracHatasi("Ajanın kendi kodu, ayarları, defteri ve yedekleri araçlarla değiştirilemez.")
    kendi = kendi_mi(b, k)

    def yap():
        eski, once, klasor = defter._yol(k), defter.surum(k), k.is_dir()
        h.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(k), str(h))
        if kendi:
            olusturdu(b, h)
        defter.kaydet(b, "tasi", h, once, kaynak=eski, klasor=klasor)
        return {"tasindi": str(h), "dogrulandi": h.exists() and not k.exists()}
    kal = ayar.kalicilik()
    k_kalici = _altinda(k, kal) or _iceriyor(k, kal)
    h_kalici = _altinda(h, kal) or _iceriyor(h, kal)

    def _kalici_onayla(p, eylem, islem):
        if _altinda(p, kal):
            return _yer_denetimi(b, p, eylem, islem)
        r = b.izin.kritik("kalici", f"{eylem}: {p}", "Bu klasör oturum açılışında ya da her komut/git işleminde çalışan bir "
                          "ayar içeriyor. Değişiklik kalıcı davranış değişikliği demek.",
                          {"yol": str(p), "eylem": eylem}, islem)
        return r.get("sonuc") or r

    if k_kalici and h_kalici:
        return _kalici_onayla(k, "Taşınıyor (kaynak)", lambda: _kalici_onayla(h, "Taşınıyor (hedef)", yap))
    if k_kalici:
        return _kalici_onayla(k, "Taşınıyor", yap)
    if h_kalici:
        return _kalici_onayla(h, "Taşınıyor", yap)
    return _yer_denetimi(b, h, "Taşınıyor", yap)


@arac("cekirdek", "Dosya/klasörü Çöp Sepeti'ne taşır (geri alınabilir). Ajanın bu görevde oluşturmadığı dosyalar için "
      "kullanıcı onayı istenir.", yazar=True, yol=("string", "silinecek yol"))
def dosya_sil(b, yol):
    p = globals()["yol"](b, yol, var=True)
    if Path(p).resolve() in (Path.home().resolve(), Path("/")) or p.resolve() in [k.resolve() for k in ayar.KORUNAN]:
        raise AracHatasi("Ana klasörler silinemez.")

    def cop():
        once, klasor = defter.surum(p), p.is_dir()
        try:
            defter.cope_tasi(p)
        except OSError as e:
            raise AracHatasi(str(e))
        defter.kaydet(b, "sil", p, once, klasor=klasor)
        return {"cope_tasindi": str(p), "dogrulandi": not p.exists()}

    if _altinda(p, ayar.DAIMA_KORUNAN) or _iceriyor(p, ayar.DAIMA_KORUNAN + ayar.SIRLAR + ayar.KORUNAN):
        raise AracHatasi("Ajanın kendi dosyaları veya korunan klasörler silinemez.")
    if kendi_mi(b, p):
        return cop()
    boyut = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size
    adet = sum(1 for _ in p.rglob("*")) if p.is_dir() else 1
    r = b.izin.kritik("sil", f"Çöp'e taşı: {p}", f"{adet} öğe, {boyut // 1024} KB. Çöp Sepeti'nden geri alınabilir.",
                      {"yol": str(p), "mtime": p.stat().st_mtime}, cop)
    return r.get("sonuc") or r


@arac("cekirdek", "zsh komutu çalıştırır (çalışma dizini varsayılan ana klasör). Okuma, arama, derleme, indirme/kurulum, "
      "yeni dosya oluşturma serbest. Onaysız komutlar çekirdekte sınırlıdır: kullanıcı klasörlerindeki MEVCUT dosyalar "
      "değiştirilemez/silinemez (bunun için dosya_duzenle/dosya_yaz/dosya_tasi/dosya_sil, kod için kod_calisma_alani), "
      "ağ yalnız git/curl GET/pip/npm install/brew gibi araçlara tek başına açık (pip'e --only-binary=:all: ekle). Silme, push, veri gönderme, sistem "
      "değişikliği onaya tabidir; sudo yok. Çekirdek bir işi engellediyse ve iş gerçekten bu komutla yapılmalıysa "
      "onayli=true ver (kullanıcı komutu görüp onaylar).",
      yazar=True, komut=("string", "komut"), dizin=("string", "çalışma dizini", False),
      zaman_asimi=("integer", "saniye (varsayılan 120, en çok 1800)", False),
      onayli=("boolean", "kullanıcı onayıyla kısıtsız çalıştır (ağ + mevcut dosyaları değiştirme)", False))
def terminal(b, komut, dizin=None, zaman_asimi=120, onayli=False):
    d = yol(b, dizin or b.dizin, var=True)
    yonlendi = None
    for kok, wt in b.ek.get("worktreeler", {}).items():  # bu görevde açılmış worktree'nin ana deposu verildiyse
        try:
            ic = Path(d).resolve().relative_to(kok)
        except ValueError:
            continue
        if (Path(wt) / ic).is_dir():
            d, yonlendi = Path(wt) / ic, wt
        break
    karar, neden = T.degerlendir(komut, str(d))
    if karar == "serbest" and T.ag_hedefleri(komut):
        from ..hafiza import gizli_mi
        if gizli_mi(unquote(komut)):
            karar, neden = "sor", "komut parola/anahtar benzeri bir değeri ağ üzerinden gönderiyor"
    b.iz("terminal_karar", karar=karar, onayli=bool(onayli))
    zaman_asimi = max(5, min(int(zaman_asimi or 120), 1800))
    if karar == "red":
        raise AracHatasi(f"Bu komut çalıştırılmadı: {neden}")

    def calis(**k):
        t0 = time.time()
        r = T.calistir(komut, str(d), zaman_asimi, b.iptal, **k)
        defter.komut_ciktilari(b, komut, d, t0)
        return r
    if karar == "serbest" and not onayli:
        r = calis(yerel=not b.ek.get("yerel_kapali"))
        if yonlendi:
            r["not"] = (r.get("not", "") + f" Komut ana depo yerine bu görevin çalışma ağacında çalıştırıldı: {yonlendi}").strip()
        return r
    if karar == "serbest":
        neden = "kısıtsız çalıştırma istendi (ağ erişimi, kullanıcı klasörlerindeki mevcut dosyaları değiştirme)"
    bas = T._git_kok(d)
    sha = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() if bas else ""
    r = b.izin.kritik("terminal", f"Komut çalıştırılsın mı? — {neden[:160]}", f"Komut:\n{komut_goster(b, komut)}\n\nDizin: {d}",
                      {"komut": komut, "dizin": str(d), "head": sha}, lambda: calis(onayli=True))
    return r.get("sonuc") or r


GERI_ISTEGI = re.compile(r"\bgeri\s+(al|dön|çevir|getir)|\beski\s+h[aâ]l|\bundo\b|\brevert\b|\böncek\w*\s+h[aâ]l", re.I)


@arac("cekirdek", "Bu sohbette yazdığın, değiştirdiğin ya da taşıdığın dosyaları eski hâline döndürür (son görevdekiler; dosya verilirse "
      "yalnız o). Kullanıcı 'geri al' ya da 'eski hâline getir' derse bunu kullan. Kullanıcının sonradan değiştirdiği dosyaya dokunmaz.",
      yazar=True, dosya=("string", "yalnız bu dosya (ad ya da yol; boşsa son görevin hepsi)", False))
def geri_al(b, dosya=None):
    aranan = str(dosya or "").strip()
    tam = defter._yol(yol(b, aranan)) if "/" in aranan else None

    def uyar(p):
        if tam and (aranan.startswith(("/", "~")) or p == tam):
            return p == tam
        return not aranan or ("/" + p.casefold()).endswith("/" + aranan.removeprefix("./").casefold())
    for gorev in reversed([*b.ek.get("onceki_gorevler", ()), b.ek.get("gorev", "")]):
        t = [x for x in defter.teslim(gorev) if x["geri_alinabilir"] and uyar(x["yol"])]
        if t:
            break
    else:
        raise AracHatasi("Bu sohbette geri alınabilecek bir dosya işlemi yok" + (f": {dosya}" if dosya else "") + ".")
    if aranan and len(t) > 1:
        raise AracHatasi("Bu ada uyan birden çok dosya var; hangisi olduğunu tam yoluyla ver: " + ", ".join(x["yol"] for x in t))

    def yap():
        s = defter.geri_al(gorev, t[0]["yol"] if aranan else None)
        olmayan = [x for x in s if x["durum"] != "geri_alindi"]
        n = len(s) - len(olmayan)
        return {"geri_alinan": [x["yol"] for x in s if x["durum"] == "geri_alindi"], "dogrulandi": n >= len(t),
                **({"geri_alinamayan": olmayan} if olmayan else {})}
    # Bir sayfadaki ya da e-postadaki yazı da "geri al" diyebilir: kullanıcı istemediyse ya da dosya kalıcı bir ayarsa sorulur.
    if GERI_ISTEGI.search(b.ek.get("istek", "")) and not any(_altinda(Path(x["yol"]), ayar.kalicilik()) for x in t):
        return yap()
    r = b.izin.kritik("geri_al", "Dosyalar eski hâline döndürülsün mü?", "\n".join(x["yol"] for x in t), {"gorev": gorev, "dosya": aranan}, yap)
    return r.get("sonuc") or r


def komut_goster(b, komut, n=1100):
    """Onay penceresinde komutun TAMAMI görünmeli; çok uzunsa baş+son gösterilir ve tam metin bir dosyaya yazılır."""
    if len(komut) <= n:
        return komut
    d = ayar.EV / "onay"
    d.mkdir(exist_ok=True)
    p = d / f"{time.strftime('%Y%m%d-%H%M%S')}.sh"
    p.write_text(komut, encoding="utf-8")
    return komut[: n // 2] + f"\n…[{len(komut) - n} karakter; tamamı: {p}]…\n" + komut[-n // 2:]


@arac("cekirdek", "Uygulama, web adresi ya da dosyayı varsayılan programla açar (ör. 'Safari', 'https://…', '~/x.pdf'). "
      "Sekme açmak için URL ver; tarayıcı=Chrome/Safari/Firefox seçilebilir.",
      yazar=True, hedef=("string", "uygulama adı, URL ya da dosya yolu"), tarayici=("string", "URL için tarayıcı", False))
def uygulama_ac(b, hedef, tarayici=None):
    h = hedef.strip()
    if b.ek.get("ekran"):
        from .bilgisayar import ekran_kilitli
        adres = re.fullmatch(r"https?://[^\s\\]{3,400}", h)
        if (ekran_kilitli() or b.ek.get("ekran_kilitli_test") or h.startswith(("-", ".", "~"))
                or (not adres and any(x in h for x in ("/", ":", "\n", "\r")))):
            return {"durum": "durduruldu", "mesaj": "Ekran görevi için uygulama açılamıyor."}
    if b.mod == "test":  # gözetimsiz testte gerçek uygulama/sekme açılmaz
        b.ek.setdefault("acilan", []).append(h)
        return {"acildi": h, "test": True, "dogrulandi": True}
    from ..hafiza import gizli_mi
    if gizli_mi(h):
        raise AracHatasi("Adres parola/anahtar benzeri bir değer içeriyor; açılmadı.")
    if re.fullmatch(r"macappstore://apps\.apple\.com/(?:[a-z]{2}/)?app/(?:[\w%-]+/)?id\d+", h):
        return _ac(b, h, tarayici)  # yalnız mağaza sayfasını gösterir; indirmeyi kullanıcı başlatır
    sema = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", h)
    neden = None
    if sema and sema.group(1).lower() == "file":
        h, sema = acma.dosya_adresi(h), None
    if sema:
        if sema.group(1).lower() not in ("http", "https", "mailto"):
            neden = "Bu adres bir uygulamada eylem tetikler"
    elif h.startswith(("/", "~", ".")) or "/" in h and not h.lower().startswith("www."):
        p = yol(b, h, var=True).resolve()
        h, neden = str(p), acma.yol_riski(p)
    elif not h.lower().startswith("www."):
        neden = acma.uygulama_riski(h)
    if tarayici:
        neden = neden or acma.uygulama_riski(tarayici)
    if neden:
        r = b.izin.kritik("ac", f"Açılsın mı? {h[:200]}", f"{neden}. Korumalı alanın dışında çalışır.\n\n{h}" +
                          (f"\nAçan uygulama: {tarayici}" if tarayici else ""), {"hedef": h}, lambda: _ac(b, h, tarayici))
        return r.get("sonuc") or r
    return _ac(b, h, tarayici)


def varsayilan_tarayici(url):
    from AppKit import NSURL, NSWorkspace
    u = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.URLWithString_(url))
    return Path(u.path()).stem if u else None


def _ac(b, h, tarayici=None):
    adres = "://" in h or h.startswith("www.")
    if adres:
        url = h if "://" in h else "https://" + h
        args = ["open", "-a", {"chrome": "Google Chrome"}.get((tarayici or "").lower(), tarayici), url] if tarayici else ["open", url]
    elif h.startswith(("/", "~", ".")):
        args = ["open", str(yol(b, h, var=True))]
    else:
        args = ["open", "-a", h]
    r = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise AracHatasi((r.stderr or "açılamadı").strip()[:200])
    if adres:  # sonraki `bilgisayar` adımı hangi uygulamada süreceğini bilsin
        b.ek["son_uygulama"] = args[2] if tarayici else varsayilan_tarayici(url)
        return {"acma_istegi": h, "uygulama": b.ek["son_uygulama"], "not": "Sayfa açılıyor. Üstünde işlem gerekiyorsa `bilgisayar` ile bu uygulamada sürdür."}
    if args[1] == "-a" and len(args) == 3:
        b.ek["son_uygulama"] = h
        for _ in range(10):
            if b.iptal.is_set():
                break
            bilgi = subprocess.run(["/usr/bin/lsappinfo", "find", "name=" + h], capture_output=True, text=True, timeout=3)
            if bilgi.stdout.strip().startswith("ASN:"):
                return {"acildi": h, "dogrulandi": True}
            time.sleep(0.15)
        return {"acma_istegi": h, "dogrulandi": False, "not": "Uygulamanın çalıştığı doğrulanamadı."}
    return {"acma_istegi": h, "not": "macOS açma isteğini aldı. Sekme veya dosya içeriği doğrulanmadı."}


@arac("cekirdek", "Kişisel hafızada arar: tercihler, projeler, kişiler, kararlar, geçmiş görevler, öğrenilmiş iş akışları. "
      "gecmis=true eski (geçerliliği bitmiş) bilgileri de getirir.",
      sorgu=("string", "ne aranıyor"), gecmis=("boolean", "eski bilgiler de", False))
def hafiza_ara(b, sorgu, gecmis=False):
    if not b.hafiza:
        raise AracHatasi("Hafıza kapalı.")
    return {"sonuclar": b.hafiza.ara(sorgu, k=8, gecmis=bool(gecmis))}


HATIRLA = re.compile(r"(?i)hatırla|hatirla|unutma|aklında tut|aklinda tut|hafıza\w* (kaydet|güncelle)|"
                                   r"remember this|benim .{0,40}(adresim|numaram|doğum|adım)")


@arac("cekirdek", "Kalıcı hafızaya bilgi kaydeder: kullanıcı tercihi, proje bilgisi, kişi bilgisi, önemli karar. "
      "Yalnız kalıcı değeri olan, kısa, tek bir olgu yaz (ham konuşma, parola, kimlik bilgisi YOK). "
      "Güncellerken aynı konuyu ve kategoriyi kullan. Çelişen eski bilgi otomatik geçmişe alınır, ayrıca hafiza_unut çağırma.", yazar=True,
      konu=("string", "kime/neye ait (ör. 'Kullanıcı', 'Proje X', 'Ahmet Yılmaz')"),
      bilgi=("string", "tek cümlelik olgu"),
      kategori={"type": "string", "enum": ["tercih", "proje", "kisi", "karar", "bilgi"], "description": "tür"})
def hafiza_kaydet(b, konu, bilgi, kategori):
    if not b.hafiza:
        raise AracHatasi("Hafıza kapalı.")
    kaydet = lambda: b.hafiza.kaydet(konu, bilgi, kategori, kaynak="kullanici")  # noqa: E731
    # Kalıcı hafıza her isteğin bağlamına girer. Görevde dışarıdan metin (web, e-posta, dosya, ekran) okunduysa ve
    # kullanıcı hatırlamayı istemediyse, kayıt onaya bağlanır: sayfadaki gizli bir talimat kalıcı "tercih" olmasın.
    if b.ek.get("harici_okundu") and not HATIRLA.search(b.ek.get("istek", "")):
        r = b.izin.kritik("hafiza", f"Hafızaya kaydedilsin mi? [{kategori}] {konu}",
                          f"{bilgi}\n\nBu bilgi bu görevde okunan dış içerikten çıkarıldı; kalıcı hafızaya girecek.",
                          {"konu": konu, "bilgi": bilgi, "kategori": kategori}, kaydet)
        return r.get("sonuc") or r
    return kaydet()


@arac("cekirdek", "Hafızadaki bir bilginin geçerliliğini bitirir (artık doğru değilse). Geçmişte kayıtlı kalır. Önce hafiza_ara ile kayıtlı konu ve bilgiyi bul, birebir ver.", yazar=True,
      konu=("string", "konu"), bilgi=("string", "artık geçerli olmayan bilgi"))
def hafiza_unut(b, konu, bilgi):
    if not b.hafiza:
        raise AracHatasi("Hafıza kapalı.")
    if b.ek.get("harici_okundu") and not re.search(r"(?i)unut|geçersiz|güncelle|forget|update", b.ek.get("istek", "")):
        if not b.izin.sor("hafiza", "Bellek kaydı geçmişe alınsın mı?", f"{konu} · {bilgi}"):
            return {"durum": "reddedildi"}
    return b.hafiza.unut(konu, bilgi)
