"""Kodlama: değişiklikler ayrı dal + worktree üzerinde yapılır; ana dala commit ve push onaysız yapılmaz."""
import re, subprocess
from pathlib import Path
from . import arac
from .. import ayar
from .cekirdek import yol as _yol
from ..baglam import AracHatasi


def git(d, *a, zaman=60):
    r = subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, timeout=zaman)
    if r.returncode != 0:
        raise AracHatasi("git " + " ".join(a[:2]) + ": " + (r.stderr or r.stdout).strip()[:300])
    return r.stdout.strip()


def kaydet_calisma_alani(yol):
    """Terminal çekirdeği mevcut dosyalara yalnız bu kayıttaki worktree'lerde yazma izni verir. Kayıt ajanın korunan
    klasöründe: terminal komutu kendine izin yazamaz (git init + ajan/ dalı hilesi işe yaramaz)."""
    import json
    p = ayar.EV / "calisma_alanlari.json"
    try:
        kayit = json.loads(p.read_text())
    except Exception:
        kayit = []
    r = str(Path(yol).resolve())
    if r not in kayit:
        p.write_text(json.dumps(kayit + [r], ensure_ascii=False, indent=1))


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
        kaydet_calisma_alani(hedef)
        b.dizin = hedef
        b.ek.setdefault("worktreeler", {})[str(kok.resolve())] = str(Path(hedef).resolve())
        return {"worktree": str(hedef), "dal": git(hedef, "branch", "--show-current"), "not": "zaten vardı", "dogrulandi": True}
    mevcut = git(kok, "branch", "--list", dal)
    git(kok, "worktree", "add", *([str(hedef), dal] if mevcut else ["-b", dal, str(hedef)]))
    kaydet_calisma_alani(hedef)
    b.dizin = hedef
    b.ek.setdefault("worktreeler", {})[str(kok.resolve())] = str(Path(hedef).resolve())
    return {"worktree": str(hedef), "dal": dal, "temel": git(kok, "rev-parse", "--short", "HEAD"),
            "kirli_ana_kopya": bool(git(kok, "status", "--porcelain")), "dogrulandi": hedef.exists(),
            "sonraki": "Değişiklikleri bu klasörde yap; terminal dizin=worktree ile test et; git add/commit bu dalda serbest."}
