"""Araç kaydı ve görev bazlı araç seçimi.

Her istekte bütün araçlar modele verilmez: çekirdek her zaman vardır, diğer gruplar istekteki
ipuçlarına göre seçilir; model gerekirse `araclari_yukle` ile başka grup ister.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

KAYIT: dict = {}
GRUPLAR = {
    "cekirdek": "dosyalar, terminal, web arama/okuma, uygulama/URL açma, uygulama betiği, hafıza, bilgisayarı kullanma",
    "google": "Gmail, Google Takvim, Drive, Docs, Sheets, Kişiler",
    "belge": "Word/Excel/PowerPoint/PDF oluşturma ve dönüştürme",
    "veri": "Python ile hesaplama: matematik (SymPy), veri analizi (DuckDB/pandas), istatistik (SciPy), grafik",
    "akademik": "akademik makale arama (OpenAlex, Crossref), DOI→BibTeX, kaynakça, Zotero",
    "mac": "Hatırlatıcılar, bildirim, Kestirmeler (Shortcuts), ekran metnini okuma (OCR)",
    "medya": "ses/video: yazıya dökme (Whisper), dönüştürme/kesme (ffmpeg), YouTube arama",
    "kod": "Git/GitHub, ayrı dal/worktree açma, kod değişikliği",
    "zamanla": "planlanmış ve periyodik görevler",
}
# Grup ipuçları (Türkçe kökler + İngilizce). Bulunmazsa yalnız çekirdek yüklenir.
IPUCLARI = {
    "google": r"gmail|e-?posta|mail|taslak|gelen kutu|takvim|calendar|toplantı|etkinlik|randevu|drive|google doc|"
              r"dokümanı|sheets|e-?tablo|kişiler(?!\w*\s+(?:uygulama|app))|rehber|contacts|davet",
    "belge": r"\b(word|docx|excel|xlsx|powerpoint|pptx|sunum|slayt|pdf|rapor oluştur|belge oluştur|tablo oluştur)",
    "veri": r"hesapla|türev|integral|denklem|çöz|istatistik|ortalama|medyan|standart sapma|regresyon|korelasyon|"
            r"analiz|grafik|csv|veri seti|veriyi|olasılık|matris|sympy|duckdb|pandas|yüzde kaç|kaç eder",
    "akademik": r"makale|akademik|literatür|atıf|kaynakça|referans|doi|openalex|crossref|zotero|bibtex|tez|paper",
    "mac": r"hatırlat|anımsat|reminder|bildirim|kestirme|shortcut|ekranda ne|ekrandaki",
    "medya": r"youtube|video|ses kaydı|sesi|podcast|transkript|yazıya dök|ffmpeg|mp3|mp4|wav|altyazı",
    "kod": r"\bkod|refactor|git\b|github|commit|branch|dal |push|pull request|\bpr\b|repo|depo|fonksiyon|test(ler)?i? (yaz|çalıştır)",
    "zamanla": r"her gün|her sabah|her akşam|her hafta|haftada|her saat|periyodik|zamanla|planla|cron|otomatik olarak",
}


@dataclass
class Arac:
    ad: str
    grup: str
    aciklama: str
    parametreler: dict
    gerekli: list
    fn: Callable
    yazar: bool = False  # durum değiştiren araç (doğrulama/tekrar koruması için)
    ek: dict = field(default_factory=dict)

    def sema(self):
        return {"type": "function", "function": {
            "name": self.ad, "description": self.aciklama,
            "parameters": {"type": "object", "properties": self.parametreler, "required": self.gerekli}}}


def arac(grup, aciklama, yazar=False, **params):
    """params: ad=("string", "açıklama") zorunlu; ad=("string", "açıklama", False) isteğe bağlı;
    ya da ad={json şema} (zorunlu)."""
    def sar(fn):
        props, gerekli = {}, []
        for k, v in params.items():
            if isinstance(v, dict):
                props[k] = v
                gerekli.append(k)
                continue
            tip, acik, *zor = v
            sch = {"type": tip, "description": acik}
            if tip == "array":
                sch["items"] = {"type": "string"}
            props[k] = sch
            if not zor or zor[0]:
                gerekli.append(k)
        KAYIT[fn.__name__] = Arac(fn.__name__, grup, aciklama, props, gerekli, fn, yazar)
        return fn
    return sar


def sec(istek: str, onceki=()):
    """İstek metnine göre grupları seç."""
    t = unicodedata.normalize("NFC", istek).replace("i\u0307", "i")
    gruplar = {"cekirdek", *onceki}
    for g, desen in IPUCLARI.items():
        if re.search(desen, t, re.I):  # .lower() İ'yi iki karaktere böler; re.I dört i'yi de eşler
            gruplar.add(g)
    return gruplar


def semalar(gruplar, ek=()):
    sira = list(GRUPLAR)
    araclar = sorted((a for a in KAYIT.values() if a.grup in gruplar), key=lambda a: (sira.index(a.grup) if a.grup in sira else 99, a.ad))
    return [a.sema() for a in araclar] + list(ek)


def yukle_hepsi():
    from . import cekirdek, web, bilgisayar, belge, veri, akademik, mac, medya, kod, zamanla, google  # noqa: F401
