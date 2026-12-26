"""Hesaplama: Python (SymPy, NumPy, pandas, SciPy, DuckDB, matplotlib) — sandbox içinde, zaman sınırlı."""
import tempfile, textwrap, sys, time
from pathlib import Path
from . import arac
from .. import ayar, defter, terminal as T

ON = textwrap.dedent("""
    import matplotlib; matplotlib.use("Agg")
    import os, math, statistics, json
    CIKTI = os.environ.get("CIKTI_DIZINI", ".")
""")


@arac("veri", "Python kodu çalıştırır ve çıktısını döndürür. Kurulu: sympy, numpy, pandas, scipy, duckdb, matplotlib, "
      "openpyxl. Kesin matematik için SymPy, veri dosyaları için pandas/DuckDB (DuckDB doğrudan CSV/Parquet/Excel okur), "
      "istatistik için scipy.stats kullan. Sonucu print et. Grafikleri os.path.join(CIKTI, 'ad.png') yoluna kaydet.",
      kod=("string", "Python kodu"), zaman_asimi=("integer", "saniye (varsayılan 120)", False))
def python_calistir(b, kod, zaman_asimi=120):
    if T.OTOMASYON.search(kod):
        r = b.izin.kritik("terminal", "Python ile arayüz otomasyonu", "Kod ekrandaki uygulamaları doğrudan yönetiyor "
                          "(onay kapısını atlar). Ekran işleri için bilgisayar aracı tercih edilir.", {"kod": kod},
                          lambda: _calistir(b, kod, zaman_asimi))
        return r.get("sonuc") or r
    return _calistir(b, kod, zaman_asimi)


def _calistir(b, kod, zaman_asimi):
    cikti = ayar.EV / "ciktilar"
    cikti.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, dir=ayar.EV / "ciktilar") as f:
        f.write(ON + "\n" + kod)
        yol = f.name
    onceki = {p: p.stat().st_mtime_ns for p in cikti.glob("*") if p.is_file()}
    t0 = time.time()
    try:
        r = T.calistir(f"CIKTI_DIZINI={T.shlex.quote(str(cikti))} {T.shlex.quote(sys.executable)} -I {T.shlex.quote(yol)}",
                       str(b.dizin), max(5, min(int(zaman_asimi or 120), 900)), b.iptal, yerel=not b.ek.get("yerel_kapali"))
    finally:
        Path(yol).unlink(missing_ok=True)
    yeni = sorted(p for p in cikti.glob("*") if p.is_file() and p.stat().st_mtime_ns != onceki.get(p))[:20]
    for p in yeni:
        defter.kaydet(b, "komut", p)
    if yeni:
        r["yeni_dosyalar"] = [str(p) for p in yeni]
    defter.komut_ciktilari(b, kod, b.dizin, t0)
    return r
