"""İş defteri: hangi görev hangi dosyaya ne yaptı. Dosya kartı, geri alma, yarım kalan işin özeti ve "okumadan üzerine yazma"
koruması aynı kayıttan üretilir. Yalnız yol, sürüm özeti ve yedek yolu tutulur; içerik tutulmaz."""
import fcntl, hashlib, json, os, re, shutil, subprocess, threading, time
from pathlib import Path
from . import ayar

SAKLA_GUN = 30
_kilit = threading.RLock()


def dosya():
    return ayar.EV / "is-defteri.jsonl"


def surum(p):
    """Dosyanın içerik özeti. Dosya değilse None."""
    try:
        p = Path(p)
        if not p.is_file():
            return None
        st = p.stat()
        if st.st_size > 512_000_000:  # film, disk kalıbı: okumak uzun sürer; boyut ve değişiklik anı yeter
            return f"buyuk:{st.st_size}:{st.st_mtime_ns}"
        with open(p, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        return None


def _yol(p):
    p = Path(p)
    try:
        return str(p.parent.resolve() / p.name)  # son parça bağ olabilir: bağın kendisi hedeflenir
    except (OSError, RuntimeError):
        return str(p)


def _oku():
    try:
        satirlar = dosya().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for s in satirlar:
        try:
            k = json.loads(s)
        except ValueError:
            continue
        if isinstance(k, dict) and isinstance(k.get("yol"), str):
            out.append(k)
    return out


def _eskimis(p):
    """İlk kayıt saklama süresini geçti mi? Kayıtlar zaman sırasındadır, ilk satır yeter."""
    with open(p, encoding="utf-8", errors="replace") as f:
        ilk = f.readline()
    try:
        return bool(ilk) and json.loads(ilk).get("zaman", 0) < time.time() - SAKLA_GUN * 86400
    except (ValueError, AttributeError):
        return True  # bozuk satır da temizlenir


def _yaz(k):
    p = dosya()
    p.parent.mkdir(parents=True, exist_ok=True)
    with _kilit, open(os.open(p, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if _eskimis(p):
            kalan = [x for x in _oku() if x.get("zaman", 0) > time.time() - SAKLA_GUN * 86400]
            f.truncate(0)
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in kalan)
        f.write(json.dumps(k, ensure_ascii=False) + "\n")


def kaydet(b, islem, p, once=None, yedek=None, tam=False, **ek):
    """islem: yaz | tasi | sil | komut. `tam`: dosyanın bütün içeriğini ajan yazdı (kullanıcının metni yok)."""
    y, sonra = _yol(p), surum(p)
    okunan = b.ek.setdefault("okunan", {})
    if islem == "yaz" and once:  # düzenleme ve ekleme, önceki sürüm ne kadar biliniyorsa o kadar bilinir
        if okunan.get(y) == once:
            okunan[y] = sonra
        tam = tam or _tam_mi(y, once)
    try:
        _yaz({"gorev": b.ek.get("gorev", ""), "zaman": round(time.time(), 3), "islem": islem, "yol": y, "once": once, "sonra": sonra,
              "yedek": yedek, "tam": tam, **ek})
    except OSError:
        pass  # disk dolu: yapılan iş yapılmıştır; yalnız kartta görünmez ve geri alınamaz
    if tam:
        okunan[y] = sonra


def _tam_mi(y, v):
    son = next((k for k in reversed(_oku()) if k["yol"] == y), None)
    return bool(son and son.get("tam") and son.get("sonra") == v)


def kendi_surumu(p):
    """Dosyanın şimdiki hâlini baştan sona ajan mı yazdı?"""
    return _tam_mi(_yol(p), surum(p))


# ---------- okumadan üzerine yazmama ----------
def okundu(b, p, bas=0, kar=0, devam=None):
    """Dosyanın baştan sona okunduğunu izler. Uzun dosya parça parça okunur; son parçaya boşluksuz varılırsa okunmuş sayılır."""
    y, v = _yol(p), surum(p)
    zincir = b.ek.setdefault("okuma", {})
    if (bas, kar) != (0, 0) and zincir.get(y) != (v, bas, kar):
        return
    if devam:
        zincir[y] = (v, devam["baslangic"], devam.get("karakter", 0))
    else:
        zincir.pop(y, None)
        b.ek.setdefault("okunan", {})[y] = v


def ustune_yazma_engeli(b, p):
    """Var olan dosyanın yerine yenisi konacaksa: içinde ajanın görmediği bir şey olabilir mi? Engel yoksa None."""
    y, v = _yol(p), surum(p)
    if v is None or Path(p).stat().st_size == 0 or b.ek.get("okunan", {}).get(y) == v or _tam_mi(y, v):
        return None
    if y in b.ek.get("okuma", {}):
        return ("Dosyanın tamamı okunmadı; üzerine yazılırsa görmediğin bölüm kaybolur. `devam` değerleriyle sonuna kadar oku ya da yalnız "
                "gereken yeri dosya_duzenle ile değiştir.")
    return ("Bu dosya var ve güncel hâlini bu görevde okumadın; içinde kullanıcının eklediği bölümler olabilir. Önce dosya_oku ile oku, "
            "kullanıcının eklediklerini koru. Küçük değişiklikte dosya_duzenle kullan.")


def ayni_mi(isaret):
    """`isaret` = (yol, sürüm): dosya o günden beri değişmedi mi?"""
    return surum(isaret[0]) == isaret[1]


# ---------- komutların oluşturduğu dosyalar ----------
def komut_ciktilari(b, metin, dizin, t0):
    """Komutun oluşturduğu dosyalar: komutta adı geçenler ve çalışma klasörünün kendisindekiler. Yalnız t0'dan sonra doğanlar."""
    adaylar = {Path(os.path.expanduser(x)) for x in re.findall(r"['\"]([^'\"\n]{1,300})['\"]", metin) + re.findall(r"[^\s'\"=<>|;&()`,]{1,300}", metin)}
    adaylar = {p if p.is_absolute() else Path(dizin) / p for p in adaylar}
    try:
        adaylar |= {Path(x.path) for x in os.scandir(dizin)}
    except OSError:
        pass
    n = 0
    for p in sorted(adaylar):
        try:
            if p.name.startswith(".") or p.is_symlink() or not p.is_file() or p.stat().st_birthtime < t0 or ayar.sir_mi(p):
                continue
        except (OSError, ValueError):
            continue
        kaydet(b, "komut", p)
        n += 1
        if n >= 20:
            break


# ---------- görevin sonucu ----------
def _yeniden_yerlestir(isler, eski, yeni):
    """Klasör taşınınca içindeki işlerin yolu da taşınır."""
    for i in isler:
        for a in ("ilk", "yol"):
            if i[a].startswith(eski + "/"):
                i[a] = yeni + i[a][len(eski):]


def _isler(gorev, kayitlar=None):
    """Aynı dosyaya yapılan ardışık işlemleri tek işe indirger: ilk hâl, son hâl, ilk yedek. Sonuçta her yol bir kez geçer."""
    isler = []
    for k in _oku() if kayitlar is None else kayitlar:
        if k.get("gorev") != gorev or not gorev:
            continue
        if k["islem"] == "geri_al":
            x = next((i for i in isler if i["yol"] == k["yol"] and not i["silindi"]), None)
            if x:
                isler.remove(x)
                if x["klasor"]:
                    _yeniden_yerlestir(isler, x["yol"], x["ilk"])
            continue
        aranan = k.get("kaynak") if k["islem"] == "tasi" else k["yol"]
        i = next((i for i in reversed(isler) if i["yol"] == aranan), None)
        if i is None:
            i = {"no": (k.get("zaman"), k["yol"]), "ilk": aranan, "yol": aranan, "once": k.get("once"), "yedek": k.get("yedek"), "komut": k["islem"] == "komut",
                 "silindi": False, "klasor": bool(k.get("klasor")), "karisik": False, "copte": False}
            isler.append(i)
        elif k.get("once") != i["sonra"]:
            i["karisik"] = True  # iki adımın arasında dosyayı başkası değiştirmiş: ilk hâle dönmek onun yazdığını silerdi
        if not i["yedek"] and k.get("once") == i["once"]:  # önce taşındı, sonra değişti: ilk hâlin yedeği
            i["yedek"] = k.get("yedek")
        if i["klasor"] and k["islem"] == "tasi":
            _yeniden_yerlestir(isler, aranan, k["yol"])
        elif i["klasor"] and k["islem"] == "sil":
            isler = [x for x in isler if not x["yol"].startswith(aranan + "/")]
        i.update(yol=k["yol"], sonra=k.get("sonra"), silindi=k["islem"] == "sil", copte=i["copte"] or k["islem"] == "sil")
    canli = {i["yol"] for i in isler if not i["silindi"]}
    return list({i["yol"]: i for i in isler
                 # görevin kendi geçici dosyası ve yerine başka dosya gelen silinmiş dosya gösterilmez
                 if not (i["silindi"] and (i["once"] is None and not i["klasor"] or i["yol"] in canli))}.values())


def _tur(i):
    return ("silindi" if i["silindi"] else "yeni" if i["once"] is None and not i["klasor"] else
            "degisti" if i["once"] != i["sonra"] else "tasindi" if i["ilk"] != i["yol"] else None)


def _alinabilir(i):
    if i["silindi"] or i["komut"] or i["karisik"]:
        return False
    return i["once"] is None or i["once"] == i["sonra"] or bool(i["yedek"] and Path(i["yedek"]).is_file())


def teslim(gorev):
    """Görevin bıraktığı dosyalar, her biri bir kez ve son hâliyle."""
    out = []
    for i in _isler(gorev):
        tur = _tur(i)
        if tur and (tur == "silindi" or os.path.lexists(i["yol"])):
            out.append({"yol": i["yol"], "islem": tur, "geri_alinabilir": _alinabilir(i)})
    return out


def cope_tasi(p):
    try:
        r = subprocess.run(["/usr/bin/trash", str(p)], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise OSError("Çöp'e taşıma bir dakikada bitmedi; dosyanın yerini kontrol edin.")
    if r.returncode != 0:
        raise OSError("Çöp'e taşınamadı: " + (r.stderr or r.stdout)[:200])


def _geri(i):
    p = Path(i["yol"])
    if not _alinabilir(i):
        return "olmadi", ("Görev sürerken dosyaya başka bir değişiklik de girmiş; dokunulmadı." if i["karisik"] else
                          "Çöp Sepeti'nden geri alınabilir." if i["silindi"] else "Önceki hâli Çöp Sepeti'nde." if i["copte"] else
                          "Bir komutun oluşturduğu dosya; istersen kendin silebilirsin." if i["komut"] else "Önceki hâli saklanmamış.")
    if (i["klasor"] and not p.is_dir()) or (not i["klasor"] and (i["sonra"] is None or surum(p) != i["sonra"])):
        return "degismis", "Sonradan değişmiş ya da taşınmış; dokunulmadı."
    if i["once"] is None and not i["klasor"]:
        cope_tasi(p)
        return "geri_alindi", None
    if i["ilk"] != i["yol"] and os.path.lexists(i["ilk"]):
        return "dolu", "Eski yerinde başka bir dosya var."
    if i["once"] != i["sonra"]:
        if surum(i["yedek"]) != i["once"]:
            return "olmadi", "Yedek bulunamadı ya da bozulmuş."
        simdiki = ayar.EV / "yedek" / time.strftime("%Y%m%d") / f"{time.time_ns()}_{p.name}"
        simdiki.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, simdiki)  # geri almanın kendisi de geri alınabilsin
        shutil.copyfile(i["yedek"], p)
        if surum(p) != i["once"]:
            return "olmadi", "Eski hâli yazılamadı."
    if i["ilk"] != i["yol"]:
        Path(i["ilk"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(i["yol"], i["ilk"])
    return "geri_alindi", None


def geri_al(gorev, yol=None):
    """Görevin yazdıklarını (ya da yalnız `yol`u) eski hâline döndürür. Yalnız defterdeki ve o günden beri değişmemiş dosyalara
    dokunur; ajanın oluşturduğu dosya Çöp'e gider."""
    out, bakilan, dolu, yol = [], set(), {}, None if yol is None else _yol(yol)
    with _kilit:
        while True:  # her adımdan sonra yeniden bakılır: geri taşınan klasör, içindeki dosyaların yolunu değiştirir
            i = next((i for i in reversed(_isler(gorev)) if i["no"] not in bakilan and _tur(i) and yol in (None, i["yol"])), None)
            if i is None or yol is not None and bakilan:
                return out + list(dolu.values())
            bakilan.add(i["no"])
            try:
                durum, neden = _geri(i)
            except OSError as e:
                durum, neden = "olmadi", str(e)[:200] or type(e).__name__
            if durum == "geri_alindi":
                _yaz({"gorev": gorev, "zaman": round(time.time(), 3), "islem": "geri_al", "yol": i["yol"], "sonra": None})
            if durum == "dolu":
                dolu[i["no"]] = {"yol": i["yol"], "durum": "olmadi", "neden": neden}
                continue
            if durum == "geri_alindi" and dolu:  # yer boşalmış olabilir
                bakilan -= set(dolu)
                dolu.clear()
            out.append({"yol": i["yol"], "durum": durum, **({"neden": neden} if neden else {})})
