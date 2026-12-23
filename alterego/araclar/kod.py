"""Kodlama: değişiklikler ayrı dal + worktree üzerinde yapılır; ana dala commit ve push onaysız yapılmaz."""
import fcntl, json, os, re, subprocess, tempfile, unicodedata
from pathlib import Path
from . import arac
from .. import ayar
from .cekirdek import _altinda, _iceriyor, yazma_denetimi, yol as _yol
from ..baglam import AracHatasi


def git(d, *a, zaman=60):
    r = subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, timeout=zaman)
    if r.returncode != 0:
        raise AracHatasi("git " + " ".join(a[:2]) + ": " + (r.stderr or r.stdout).strip()[:300])
    return r.stdout.strip()


def kaydet_calisma_alani(yol):
    """Terminal çekirdeği mevcut dosyalara yalnız bu kayıttaki worktree'lerde yazma izni verir. Kayıt ajanın korunan
    klasöründe: terminal komutu kendine izin yazamaz (git init + ajan/ dalı hilesi işe yaramaz)."""
    p = ayar.EV / "calisma_alanlari.json"
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    kilit_fd = os.open(p.with_suffix(".kilit"), os.O_WRONLY | os.O_CREAT, 0o600)
    with open(kilit_fd, "w") as kilit:
        fcntl.flock(kilit, fcntl.LOCK_EX)
        try:
            kayit = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            kayit = []
        if not isinstance(kayit, list):
            raise AracHatasi("calisma_alanlari.json bozuk (liste değil); üzerine yazılmadı.")
        r = str(Path(yol).resolve())
        if r not in kayit:
            fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(kayit + [r], f, ensure_ascii=False, indent=1)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, p)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise


@arac("kod", "Bir git deposunda kod değişikliği için ayrı dal ve worktree açar (ana çalışma kopyasına dokunulmaz). "
      "Değişiklikleri dönen klasörde yap, testleri orada çalıştır, commit'i bu dalda at. Push onaya tabidir.", yazar=True,
      depo=("string", "depo klasörü"), ad=("string", "kısa görev adı (ör. 'log-temizligi')"))
def kod_calisma_alani(b, depo, ad):
    d = _yol(b, depo, var=True)
    kok = Path(git(d, "rev-parse", "--show-toplevel"))
    norm = unicodedata.normalize("NFC", ad).replace("İ", "i").lower().replace("i\u0307", "i")
    s = re.sub(r"[^a-z0-9-]+", "-", norm).strip("-")[:40].strip("-") or "gorev"
    dal = f"ajan/{s}"
    hedef = kok.parent / f"{kok.name}-ajan-{s}"
    for yol_k in (kok, hedef):
        if _altinda(yol_k, ayar.DAIMA_KORUNAN) or _iceriyor(yol_k, ayar.DAIMA_KORUNAN):
            raise AracHatasi("Ajanın kendi kodu, ayarları, defteri ve yedekleri için çalışma ağacı açılamaz.")

    def yap():
        if hedef.exists() or hedef.is_symlink():
            # Yol benzerliği tek başına mevcut bir depoya yazma yetkisi vermez.
            from ..terminal import calisma_izni
            if (hedef.is_symlink() or not calisma_izni(hedef)
                    or Path(git(hedef, "rev-parse", "--show-toplevel")).resolve() != hedef.resolve()
                    or git(hedef, "branch", "--show-current") != dal
                    or git(hedef, "rev-parse", "--path-format=absolute", "--git-common-dir")
                    != git(kok, "rev-parse", "--path-format=absolute", "--git-common-dir")):
                raise AracHatasi("Bu hedef kayıtlı çalışma ağacı değil. Farklı bir ad seç.")
            b.dizin = hedef
            b.ek.setdefault("worktreeler", {})[str(kok.resolve())] = str(Path(hedef).resolve())
            return {"worktree": str(hedef), "dal": git(hedef, "branch", "--show-current"), "not": "zaten vardı", "dogrulandi": True}
        mevcut = git(kok, "branch", "--list", dal)
        git(kok, "worktree", "add", *([str(hedef), dal] if mevcut else ["-b", dal, str(hedef)]))
        try:
            temel = git(kok, "rev-parse", "--short", "HEAD")
            kirli = bool(git(kok, "status", "--porcelain"))
            kaydet_calisma_alani(hedef)
        except BaseException:
            subprocess.run(["git", "-C", str(kok), "worktree", "remove", "--force", str(hedef)],
                           capture_output=True, text=True, timeout=60)
            raise
        b.dizin = hedef
        b.ek.setdefault("worktreeler", {})[str(kok.resolve())] = str(Path(hedef).resolve())
        return {"worktree": str(hedef), "dal": dal, "temel": temel,
                "kirli_ana_kopya": kirli, "dogrulandi": hedef.exists(),
                "sonraki": "Değişiklikleri bu klasörde yap; terminal dizin=worktree ile test et; git add/commit bu dalda serbest."}

    kal = ayar.kalicilik()
    if _altinda(kok, kal):
        islem = (lambda: yazma_denetimi(b, hedef, "Çalışma ağacı açılıyor (hedef)", yap)) if (_altinda(hedef, kal) and hedef != kok) else yap
        return yazma_denetimi(b, kok, "Çalışma ağacı açılıyor", islem)
    return yazma_denetimi(b, hedef, "Çalışma ağacı açılıyor", yap)
