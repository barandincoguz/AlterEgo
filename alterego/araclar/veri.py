"""Hesaplama: Python (SymPy, NumPy, pandas, SciPy, DuckDB, matplotlib) — sandbox içinde, zaman sınırlı."""
import tempfile, textwrap, sys
from pathlib import Path
from . import arac
from .. import ayar, terminal as T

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
    once = {}
    for p in cikti.glob("*.png"):
        try:
            if p.is_file():
                once[p] = p.stat().st_mtime_ns
        except OSError:
            pass
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, dir=ayar.EV / "ciktilar") as f:
        f.write(ON + "\n" + kod)
        yol = f.name
    try:
        r = T.calistir(f"CIKTI_DIZINI={T.shlex.quote(str(cikti))} {T.shlex.quote(sys.executable)} -I {T.shlex.quote(yol)}",
                       str(b.dizin), max(5, min(int(zaman_asimi or 120), 900)), b.iptal)
    finally:
        Path(yol).unlink(missing_ok=True)
    yeni = []
    for p in cikti.glob("*.png"):
        try:
            if p.is_file():
                mt = p.stat().st_mtime_ns
                if p not in once or mt > once[p]:
                    yeni.append((mt, str(p)))
        except OSError:
            pass
    yeni.sort()
    if yeni:
        r["yeni_dosyalar"] = [ad for _, ad in yeni[-5:]]
    return r
