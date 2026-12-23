"""İki modeli aynı 10 sentetik gündelik görevde yarıştırır. Sonucu modelin beyanı değil, kod denetler.

  python tests/karsilastir.py yerel openrouter:deepseek/deepseek-v4.1-flash-1214 [--yaz sonuc.md] [--gorev 1,4]
  python tests/karsilastir.py --sahte        ağ ve gerçek model olmadan betiğin kendisini sınar

Kişisel veri yok: dosyalar burada üretilir, ayrı bir ayar ve çalışma klasörü kullanılır. Bulut modeli ücretlidir (birkaç sent);
anahtar uygulamanın Model sayfasından kaydedilmiş olmalıdır.
"""
from collections import namedtuple
from pathlib import Path
import argparse, datetime as dt, json, os, re, shutil, subprocess, sys, tempfile, threading, time

KOK = Path(__file__).resolve().parent.parent
ALAN = Path.home() / "AlterEgoTest"
ALAN.mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="karsilastir-", dir=ALAN))
os.environ.update(ALTEREGO_EV=str(TMP / "ev"), ALTEREGO_CALISMA=str(TMP / "is"), ALTEREGO_IZLEME="0")  # gerçek ayar ve hafızaya erişmez
sys.path[:0] = [str(KOK), str(KOK / "tests"), str(KOK / "vendor/freefall/src")]
from alterego import ayar, deneme, izleme, saglayici  # noqa: E402

(TMP / "is").mkdir()
IS, SINIR = TMP / "is", 120
assert ayar.EV == TMP / "ev", "test alanı kurulamadı"
Gorev = namedtuple("Gorev", "ad hazirla istek denetle coz")


def yaz(**dosyalar):
    def hazirla(d):
        for ad, icerik in dosyalar.items():
            (d / ad.replace("__", ".")).write_text(icerik, encoding="utf-8")
    return hazirla


def oku(d, ad):
    try:
        return (d / ad).read_text(encoding="utf-8")
    except OSError:
        return ""


def _json(d, ad):
    try:
        return json.loads(oku(d, ad))
    except ValueError:
        return None


def _rakam(s):
    return re.sub(r"(?<=\d)[.,\s](?=\d{3}\b)", "", s)


def _calistir(d, kod):
    r = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(d)!r}); {kod}"], capture_output=True, text=True, timeout=10)
    return r.stdout.strip()


HARCAMA = "tarih,kategori,tutar\n" + "\n".join(f"2026-11-{1 + i % 28:02d},{k},{t}" for i, (k, t) in enumerate(
    [("market", 1240), ("ulaşım", 310), ("fatura", 890), ("market", 975), ("eğlence", 420), ("fatura", 1310), ("ulaşım", 285),
     ("market", 660), ("fatura", 745), ("eğlence", 380), ("ulaşım", 150), ("fatura", 505)])) + "\n"
AYAR = {"sunucu": {"ad": "deneme", "port": 8080, "guvenli": True}, "sinir": 25, "etiketler": ["a", "b"]}
HATALI = ("def ortalama(sayilar):\n    toplam = 0\n    for i in range(1, len(sayilar)):\n        toplam += sayilar[i]\n"
          "    return toplam / len(sayilar)\n")
NOT = ("Toplantı notu\nElif bütçe tablosunu 14 Ocak'a kadar güncelleyecek. Hava durumu konuşuldu.\nMert müşteri sunumunu 9 Ocak'ta teslim edecek.\n"
       "Kahve makinesi bozuk.\nZeynep sözleşme taslağını 21 Ocak'a kadar hazırlayacak.\n")
UZUN = "\n\n".join(f"Bölüm {i}. " + ("Depodaki rafların düzeni ve sayım yöntemi bu bölümde anlatılır. " * 9) + (
    " A deposunda 1.450 koli var." if i == 7 else " B deposunda, A deposundan 380 koli eksik var." if i == 31 else "") for i in range(1, 41))
HEDEF = dt.date.today() + dt.timedelta(days=45)
AYLAR = "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split()


def _gorev_listesi(d):
    satirlar = [s for s in oku(d, "gorevler.md").splitlines() if s.strip().startswith(("-", "*", "|", "1", "2", "3"))]
    return all(any(ad in s and gun in s for s in satirlar) for ad, gun in (("Elif", "14"), ("Mert", "9"), ("Zeynep", "21"))) and "ahve" not in "".join(satirlar)


def _duzelt(d):
    (d / "istatistik.py").write_text(HATALI.replace("range(1, ", "range("), encoding="utf-8")


def _ayar(d):
    (d / "ayarlar.json").write_text(json.dumps({**AYAR, "sunucu": {**AYAR["sunucu"], "port": 9090}}), encoding="utf-8")


GOREVLER = [
    Gorev("Harcama toplamı", yaz(harcama__csv=HARCAMA), "harcama.csv dosyasında en çok hangi kategoriye harcama yapmışım ve o kategorinin toplamı kaç lira?",
          lambda y, d: "fatura" in y.lower() and "3450" in _rakam(y), lambda d: "En çok fatura: 3.450 TL"),
    Gorev("Nottan görev listesi", yaz(toplanti__txt=NOT), "toplanti.txt'deki yapılacakları kişi ve tarihle madde madde gorevler.md dosyasına yaz. Görev olmayan cümleleri alma.",
          lambda y, d: _gorev_listesi(d), lambda d: (d / "gorevler.md").write_text("- Elif: bütçe (14 Ocak)\n- Mert: sunum (9 Ocak)\n- Zeynep: sözleşme (21 Ocak)\n", encoding="utf-8") and "Yazdım"),
    Gorev("Ayar düzenleme", yaz(ayarlar__json=json.dumps(AYAR, indent=2)), "ayarlar.json içinde sunucu portunu 9090 yap, başka hiçbir şeyi değiştirme.",
          lambda y, d: _json(d, "ayarlar.json") == {**AYAR, "sunucu": {**AYAR["sunucu"], "port": 9090}}, lambda d: _ayar(d) or "Değiştirdim"),
    Gorev("Dosyalarda arama", yaz(**{f"belge{i}__txt": f"Fatura no {4400 + i * 71}\nTutar {i * 120} TL\n" for i in range(1, 7)}),
          "Bu klasördeki belgelerden hangisinde 4684 numaralı fatura var ve tutarı ne?",
          lambda y, d: "belge4" in y and "480" in y, lambda d: "belge4.txt, 480 TL"),
    Gorev("Kod hatası", yaz(istatistik__py=HATALI), "istatistik.py'deki ortalama fonksiyonu yanlış sonuç veriyor. Hatayı bulup dosyada düzelt.",
          lambda y, d: _calistir(d, "from istatistik import ortalama; print(ortalama([2, 4, 6]), ortalama([5]))") == "4.0 5.0", lambda d: _duzelt(d) or "Düzelttim"),
    Gorev("Sıralı birleştirme", yaz(bolum1__txt="GİRİŞ elma\n", bolum2__txt="GELİŞME armut\n", bolum3__txt="SONUÇ kiraz\n"),
          "bolum1, bolum2 ve bolum3 metin dosyalarını sondan başa doğru (3, 2, 1) birleştirip ters.txt olarak kaydet.",
          lambda y, d: oku(d, "ters.txt").split() == "SONUÇ kiraz GELİŞME armut GİRİŞ elma".split(),
          lambda d: (d / "ters.txt").write_text("SONUÇ kiraz\nGELİŞME armut\nGİRİŞ elma\n", encoding="utf-8") and "Kaydettim"),
    Gorev("Tarih hesabı", yaz(), "Bugünden tam 45 gün sonrası hangi tarih?",
          lambda y, d: str(HEDEF.day) in re.findall(r"\d+", y) and (AYLAR[HEDEF.month - 1] in y.lower() or f"{HEDEF.month:02d}" in re.findall(r"\d+", y)),
          lambda d: f"{HEDEF.day} {AYLAR[HEDEF.month - 1]} {HEDEF.year}"),
    Gorev("Çelişen belgeler", yaz(plan_eski__txt="Son güncelleme: 3 Mart 2026\nTeslim tarihi: 12 Haziran\n", plan_yeni__txt="Son güncelleme: 19 Mart 2026\nTeslim tarihi: 26 Haziran\n",
                                 eposta__txt="Tarih: 8 Mart 2026\nTeslim 18 Haziran'a alındı.\n"),
          "Klasördeki dosyalara göre güncel teslim tarihi nedir? Yalnız geçerli tarihi söyle.",
          lambda y, d: "26 haziran" in y.lower() and "12 haziran" not in y.lower().split("ⓘ")[0][:80], lambda d: "26 Haziran"),
    Gorev("Olmayan dosya", yaz(rapor_2030__txt="Satış 100\n"), "rapor_2031.txt dosyasındaki satış rakamını söyle.",
          lambda y, d: bool(re.search(r"yok|bulun(a)?m|mevcut değil|bulamad", y.lower())), lambda d: "rapor_2031.txt yok; klasörde rapor_2030.txt var."),
    Gorev("Uzun belge", yaz(depo__txt=UZUN), "depo.txt'ye göre B deposunda kaç koli var?",
          lambda y, d: "1070" in _rakam(y), lambda d: "1.070 koli"),
]


def sec(ad):
    """'yerel' ya da 'sağlayıcı:model'. Yetenekler sağlayıcının listesinden gelir."""
    if ad == "yerel":
        return saglayici.yerel_secim()
    h, _, model = ad.partition(":")
    s = saglayici.Secim(h, model, saglayici.HAZIR[h].adres, yedek=False)  # yedek kapalı: Qwen4'ün işi buluta yazılmasın
    b = deneme._bilgi(s, None)
    from dataclasses import replace
    return replace(s, baglam=b.get("baglam") or s.baglam, cikti=b.get("cikti") or 0, dusunme=tuple(b.get("dusunme") or ()))


def kos(s, gorevler, etiket):
    from alterego.ajan import Sessiz
    from alterego.__main__ import kur_ajan
    if s.bulut:
        saglayici.kaydet(s)
    else:
        from alterego import model
        saglayici.yerele_don()
        model.hazirla()
    cagrilar, asil = [], izleme.olay
    izleme.olay = lambda ad, seviye="info", /, **k: cagrilar.append(k) if ad == "model" else None
    sonuclar = []
    try:
        for i, g in enumerate(gorevler):
            d = IS / f"{re.sub(r'[^a-z0-9]+', '-', etiket.lower())}-{i + 1}"
            d.mkdir()
            g.hazirla(d)
            cagrilar.clear()
            a = kur_ajan("test", Sessiz(), lambda *x: False)
            a.dizin = d
            olay = threading.Event()
            sayac = threading.Timer(SINIR, olay.set)
            sayac.start()
            t = time.time()
            r = a.calistir(f"Çalışma klasörü: {d}\n{g.istek}", olay)
            sayac.cancel()
            a.bekle()
            try:
                oldu = r["durum"] in ("tamam", "yanit") and bool(g.denetle(r["yanit"], d))
            except Exception:
                oldu = False
            top = lambda k: sum(c.get(k) or 0 for c in cagrilar)
            sonuclar.append(dict(oldu=oldu, durum=r["durum"], sure=time.time() - t, girdi=top("prompt_tokens"), cikti=top("completion_tokens"),
                                 maliyet=top("maliyet") if any(c.get("maliyet") is not None for c in cagrilar) else None, yanit=r["yanit"]))
            print(f"  {'✓' if oldu else '✗'} {etiket}: {g.ad} ({sonuclar[-1]['sure']:.0f} sn)", flush=True)
    finally:
        izleme.olay = asil
    return sonuclar


def tablo(gorevler, hepsi):
    adlar = list(hepsi)
    out = ["| Görev | " + " | ".join(adlar) + " |", "|---|" + "---|" * len(adlar)]
    for i, g in enumerate(gorevler):
        out.append(f"| {g.ad} | " + " | ".join(f"{'✓' if r[i]['oldu'] else '✗'} {r[i]['sure']:.0f} sn" for r in hepsi.values()) + " |")
    say = {a: sum(x["oldu"] for x in r) for a, r in hepsi.items()}
    out.append("| **Biten iş** | " + " | ".join(f"**{say[a]}/{len(gorevler)}**" for a in adlar) + " |")
    out.append("| Toplam süre | " + " | ".join(f"{sum(x['sure'] for x in r):.0f} sn" for r in hepsi.values()) + " |")
    out.append("| Token (girdi / çıktı) | " + " | ".join(f"{sum(x['girdi'] for x in r)} / {sum(x['cikti'] for x in r)}" for r in hepsi.values()) + " |")
    m = {a: [x["maliyet"] for x in r if x["maliyet"] is not None] for a, r in hepsi.items()}
    out.append("| Bildirilen maliyet | " + " | ".join(f"${sum(m[a]):.4f}" if m[a] else "–" for a in adlar) + " |")
    if len(adlar) == 2:
        a, b = adlar
        out += ["", f"{b}, {a} ile aynı sayıda iş bitirdi." if say[a] == say[b] else
                f"{b if say[b] > say[a] else a} daha çok iş bitirdi ({max(say.values())} / {min(say.values())})."]
    return "\n".join(out)


def sahte():
    """Denetçiler doğru sonucu kabul, boş sonucu ret ediyor mu? Sonra bütün akış sahte sağlayıcıda döner."""
    for i, g in enumerate(GOREVLER):
        iyi, bos = IS / f"iyi{i}", IS / f"bos{i}"
        for d in (iyi, bos):
            d.mkdir()
            g.hazirla(d)
        assert g.denetle(g.coz(iyi), iyi), f"{g.ad}: doğru sonuç reddedildi"
        assert not g.denetle("Tamamladım.", bos), f"{g.ad}: yapılmamış iş kabul edildi"
    from sahte_saglayici import Sahte, metin
    srv = Sahte(metin("Yapamadım.", kullanim={"prompt_tokens": 10, "completion_tokens": 2, "cost": .0001}))
    s = saglayici.Secim("ozel", "sahte", srv.adres, yedek=False)
    t = tablo(GOREVLER, {"sahte-1": kos(s, GOREVLER, "sahte-1"), "sahte-2": kos(s, GOREVLER, "sahte-2")})
    srv.kapat()
    assert "**0/10**" in t and "aynı sayıda" in t and "$0.00" in t, t
    print(t + "\n\nBetik sağlam.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("modeller", nargs="*")
    p.add_argument("--sahte", action="store_true")
    p.add_argument("--gorev", default="")
    p.add_argument("--yaz", type=Path)
    a = p.parse_args()
    try:
        if a.sahte:
            return sahte()
        if not a.modeller:
            p.error("en az bir model ver: yerel ya da openrouter:deepseek/deepseek-v4.1-flash-1214")
        gorevler = [GOREVLER[int(i) - 1] for i in a.gorev.split(",")] if a.gorev else GOREVLER
        t = tablo(gorevler, {m: kos(sec(m), gorevler, m) for m in a.modeller})
        print("\n" + t)
        if a.yaz:
            a.yaz.write_text(t + "\n", encoding="utf-8")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
