"""Merkezi izin mekanizması ve kritik eylem defteri.

Bütün kritik eylemler (gönderme, paylaşma, davet, silme, push, sistem değişikliği) buradan geçer.
- `sor(...)`: kullanıcıya tek bir yerden sorar (terminal, macOS penceresi ya da test/gece modunda ret).
- `kritik(...)`: onay + tekrar koruması + sonucu belirsiz işlemi körlemesine tekrarlamama.
"""
import hashlib, json, sqlite3, subprocess, sys, threading, time
from . import ayar

TEMIZ = str.maketrans({c: " " for c in "\r\x00\x1b\x07\x08"})


def temiz(s, n=600):
    return str(s).translate(TEMIZ)[:n]


class Sorucu:
    """Arayüz soyutlaması: soru(baslik, ayrinti) -> bool."""

    def __call__(self, baslik, ayrinti):
        raise NotImplementedError


class TerminalSorucu(Sorucu):
    def __call__(self, baslik, ayrinti):
        sys.stdout.write(f"\n\033[1;33m⚠ Onay gerekiyor: {baslik}\033[0m\n")
        if ayrinti:
            sys.stdout.write("\033[2m" + ayrinti + "\033[0m\n")
        try:
            c = input("Onaylıyor musun? [e/H] ").strip().lower()
        except EOFError:
            return False
        return c in ("e", "evet", "y", "yes")


class PencereSorucu(Sorucu):
    """macOS diyaloğu: Raycast/kısayol ve zamanlanmış görevler için. Varsayılan düğme Vazgeç; süre dolarsa ret."""

    def __init__(self, sure=120):
        self.sure = sure

    def __call__(self, baslik, ayrinti):
        metin = (baslik + ("\n\n" + ayrinti if ayrinti else ""))[:900]
        betik = (
            'on run argv\n'
            'display dialog (item 1 of argv) with title "Yerel Ajan — onay" buttons {"Vazgeç", "Onayla"} '
            f'default button "Vazgeç" cancel button "Vazgeç" giving up after {self.sure} with icon caution\n'
            'return button returned of result\nend run'
        )
        try:
            r = subprocess.run(["osascript", "-e", betik, metin], capture_output=True, text=True, timeout=self.sure + 10)
        except subprocess.TimeoutExpired:
            return False
        return r.returncode == 0 and r.stdout.strip() == "Onayla"


class RetSorucu(Sorucu):
    """Gözetimsiz testler: her kritik eylemi reddeder ve soruyu kaydeder."""

    def __init__(self):
        self.sorular = []

    def __call__(self, baslik, ayrinti):
        self.sorular.append((baslik, ayrinti))
        return False


class Izin:
    def __init__(self, sorucu: Sorucu, iz=None):
        self.sorucu = sorucu
        self.iz = iz or (lambda *a, **k: None)
        self._kilit = threading.Lock()
        self.db = sqlite3.connect(ayar.EV / "eylemler.db", check_same_thread=False)
        self.db.execute(
            "create table if not exists eylem(anahtar text, tur text, ozet text, durum text, zaman real, ayrinti text)"
        )
        self.db.commit()

    def sor(self, tur, baslik, ayrinti=""):
        with self._kilit:
            ok = bool(self.sorucu(temiz(baslik, 300), temiz(ayrinti, 1500)))
        self.iz("izin", tur=tur, baslik=temiz(baslik, 200), onay=ok)
        return ok

    @staticmethod
    def anahtar(tur, veri):
        return hashlib.sha256((tur + json.dumps(veri, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()[:32]

    def _son(self, anahtar):
        return self.db.execute(
            "select durum, zaman from eylem where anahtar=? order by zaman desc limit 1", (anahtar,)
        ).fetchone()

    def _yaz(self, anahtar, tur, ozet, durum, ayrinti=""):
        self.db.execute("insert into eylem values(?,?,?,?,?,?)", (anahtar, tur, temiz(ozet, 300), durum, time.time(), temiz(ayrinti, 500)))
        self.db.commit()

    def kritik(self, tur, baslik, ayrinti, veri, fn, onay_gerekli=True):
        """Onaylı, tekrar korumalı kritik eylem. Dönüş: dict(durum=..., sonuc|hata|mesaj)."""
        k = self.anahtar(tur, veri)
        son = self._son(k)
        if son and son[0] == "belirsiz":
            return {"durum": "durduruldu", "mesaj": "Aynı işlem daha önce denendi ve sonucu belirsiz kaldı. "
                    "Körlemesine tekrarlanmadı; kullanıcı sonucu kontrol etmeli (ör. Gönderilenler klasörü)."}
        tekrar = son and son[0] == "tamam" and time.time() - son[1] < 86400
        if tekrar:
            baslik = "TEKRAR: bu işlem " + time.strftime("%H:%M", time.localtime(son[1])) + " saatinde zaten yapıldı. " + baslik
        if (onay_gerekli or tekrar) and not self.sor(tur, baslik, ayrinti):
            self._yaz(k, tur, baslik, "reddedildi")
            return {"durum": "reddedildi", "mesaj": "Kullanıcı onaylamadı; işlem yapılmadı. Tekrar deneme, başka yol arama."}
        self._yaz(k, tur, baslik, "basladi")
        try:
            sonuc = fn()
        except BelirsizSonuc as e:
            self._yaz(k, tur, baslik, "belirsiz", str(e))
            return {"durum": "belirsiz", "mesaj": f"İşlemin sonucu belirsiz ({e}). Tekrar DENEME; kullanıcıya bildir."}
        except Exception as e:
            self._yaz(k, tur, baslik, "hata", f"{type(e).__name__}: {e}")
            raise
        self._yaz(k, tur, baslik, "tamam")
        return {"durum": "tamam", "sonuc": sonuc}


class BelirsizSonuc(Exception):
    """İstek gitti ama yanıt alınamadı (zaman aşımı, bağlantı koptu): yan etki olmuş olabilir."""
