"""Kodlama: değişiklikler ayrı dal + worktree üzerinde yapılır; ana dala commit ve push onaysız yapılmaz."""
import re, subprocess
from pathlib import Path
from . import arac
from .cekirdek import yol as _yol
from ..baglam import AracHatasi


def git(d, *a, zaman=60):
    r = subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, timeout=zaman)
    if r.returncode != 0:
        raise AracHatasi("git " + " ".join(a[:2]) + ": " + (r.stderr or r.stdout).strip()[:300])
    return r.stdout.strip()


@arac("kod", "Bir git deposunda kod değişikliği için ayrı dal ve worktree açar (ana çalışma kopyasına dokunulmaz). "
      "Değişiklikleri dönen klasörde yap, testleri orada çalıştır, commit'i bu dalda at. Push onaya tabidir.", yazar=True,
      depo=("string", "depo klasörü"), ad=("string", "kısa görev adı (ör. 'log-temizligi')"))
def kod_calisma_alani(b, depo, ad):
    d = _yol(b, depo, var=True)
    kok = Path(git(d, "rev-parse", "--show-toplevel"))
    s = re.sub(r"[^a-z0-9-]+", "-", ad.lower()).strip("-")[:40] or "gorev"
    dal = f"ajan/{s}"
    hedef = kok.parent / f"{kok.name}-ajan-{s}"
    if hedef.exists():
        return {"worktree": str(hedef), "dal": git(hedef, "branch", "--show-current"), "not": "zaten vardı", "dogrulandi": True}
    mevcut = git(kok, "branch", "--list", dal)
    git(kok, "worktree", "add", *([str(hedef), dal] if mevcut else ["-b", dal, str(hedef)]))
    b.dizin = hedef
    return {"worktree": str(hedef), "dal": dal, "temel": git(kok, "rev-parse", "--short", "HEAD"),
            "kirli_ana_kopya": bool(git(kok, "status", "--porcelain")), "dogrulandi": hedef.exists(),
            "sonraki": "Değişiklikleri bu klasörde yap; terminal dizin=worktree ile test et; git add/commit bu dalda serbest."}
