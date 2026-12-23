"""Merkezi izin mekanizması ve kritik eylem defteri.

Bütün kritik eylemler (gönderme, paylaşma, davet, silme, push, sistem değişikliği) buradan geçer.
- `sor(...)`: kullanıcıya tek bir yerden sorar (terminal, macOS penceresi ya da test/gece modunda ret).
- `kritik(...)`: onay + tekrar koruması + sonucu belirsiz işlemi körlemesine tekrarlamama.
"""
import hashlib, json, re, sqlite3, subprocess, sys, threading, time, unicodedata
from . import ayar


def temiz(s, n=600):
    """Onay metinleri ve günlükler için: kontrol karakterleri (\\r, ESC, C1), yön değiştiren (RLO) ve sıfır
    genişlikli karakterler atılır; satır sonu ve sekme korunur. Sahte "Onayla" satırı ya da gizli metin çizilemez."""
    out = []
    for c in str(s)[: n * 2]:
        k = unicodedata.category(c)
        if c in "\n\t":
            out.append(c)
        elif k in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp"):
            out.append(" " if k in ("Cc", "Zl", "Zp") else "")
        else:
            out.append(c)
    return "".join(out)[:n]


def harici(kaynak, metin, n=None):
    """Dışarıdan gelen metni (web, e-posta, dosya, ekran) veri olarak işaretle. İçerikteki etiket taklitleri kaçışlanır;
    böylece içerik sarmalayıcıyı kapatıp kendini talimat gibi gösteremez."""
    metin = str(metin)
    if n:
        metin = metin[:n]
    metin = re.sub(r"(?i)<(/?)\s*harici_icerik", r"‹\1harici_icerik", metin)
    kaynak = re.sub(r'[^\w:/.\-?=&%#@~+ ]', "", str(kaynak))[:200]
    return f'<harici_icerik kaynak="{kaynak}">\n{metin}\n</harici_icerik>'


def _normal(v):
    """Tekrar defteri anahtarı için: boş alanlar atılır, boşluklar sadeleşir, e-posta benzeri değerler küçük harfe
    iner. Gövdeye bir boşluk eklemek ya da alıcıyı büyük harfle yazmak aynı işlemi 'yeni' yapmasın."""
    if isinstance(v, dict):
        return {k: _normal(x) for k, x in v.items() if x not in (None, "", [], {})}
    if isinstance(v, (list, tuple)):
        return [_normal(x) for x in v]
    if isinstance(v, str):
        t = re.sub(r"\s+", " ", unicodedata.normalize("NFC", v)).strip()
        return t.lower() if re.fullmatch(r"[^@\s]+@[^@\s]+", t) else t
    return v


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

    def __call__(self, baslik, ayrinti, olay=None):
        if olay is not None and olay.is_set():
            return False
        metin = (baslik + ("\n\n" + ayrinti if ayrinti else ""))[:1400]
        betik = (
            'on run argv\n'
            'display dialog (item 1 of argv) with title "AlterEgo — onay" buttons {"Vazgeç", "Onayla"} '
            f'default button "Vazgeç" cancel button "Vazgeç" giving up after {self.sure} with icon caution\n'
            'return button returned of result\nend run'
        )
        p = subprocess.Popen(["osascript", "-e", betik, metin], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        son = time.monotonic() + self.sure + 10
        try:
            while p.poll() is None:
                if (olay is not None and olay.is_set()) or time.monotonic() > son:
                    try:
                        p.terminate()
                        p.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait(timeout=2)
                    except OSError:
                        pass
                    return False
                time.sleep(0.1)
            out, _ = p.communicate(timeout=2)
            return p.returncode == 0 and out.strip() == "Onayla"
        except BaseException:
            if p.poll() is None:
                try:
                    p.terminate()
                    p.wait(timeout=2)
                except Exception:
                    try:
                        p.kill()
                        p.wait(timeout=2)
                    except Exception:
                        pass
            raise
        finally:
            for akim in (p.stdout, p.stderr):
                if akim is not None:
                    try:
                        akim.close()
                    except Exception:
                        pass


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
        self._db_kilit = threading.RLock()
        self.iptal = threading.Event()
        self.bekleme = 0.0  # kullanıcının yanıtını bekleyerek geçen toplam süre; görev süresinden düşülür
        self.db = sqlite3.connect(ayar.EV / "eylemler.db", check_same_thread=False, timeout=30)
        self.db.execute("pragma journal_mode=wal")  # aynı anda çalışan iki `alterego` birbirini kilitlemesin
        self.db.execute(
            "create table if not exists eylem(anahtar text, tur text, ozet text, durum text, zaman real, ayrinti text)"
        )
        self.db.commit()

    def sor(self, tur, baslik, ayrinti="", olay=None):
        olay = self.iptal if olay is None else olay
        with self._kilit:
            t0 = time.time()
            try:
                if olay.is_set() or self.iptal is not olay:
                    ok = False
                else:
                    t_bas, t_ayr = temiz(baslik, 300), temiz(ayrinti, 1500)
                    if isinstance(self.sorucu, PencereSorucu):
                        cevap = self.sorucu(t_bas, t_ayr, olay=olay)
                    else:
                        cevap = self.sorucu(t_bas, t_ayr)
                    ok = bool(cevap) and not olay.is_set() and self.iptal is olay
            finally:
                self.bekleme += max(0.0, time.time() - t0)
        self.iz("izin", tur=tur, onay=ok)
        return ok

    @staticmethod
    def anahtar(tur, veri):
        return hashlib.sha256((tur + json.dumps(_normal(veri), sort_keys=True, ensure_ascii=False, default=str)).encode()).hexdigest()[:32]

    def _son(self, anahtar):
        with self._db_kilit:
            return self.db.execute(
                "select durum, zaman, rowid from eylem where anahtar=? and durum not in ('reddedildi','iptal') "
                "order by rowid desc limit 1", (anahtar,)
            ).fetchone()

    def _yaz(self, anahtar, tur, ozet, durum, ayrinti=""):
        # Başlık, komut, hedef ve içerik kalıcı deftere girmez.
        with self._db_kilit, self.db:
            self.db.execute("insert into eylem values(?,?,?,?,?,?)", (anahtar, tur, "", durum, time.time(), ""))

    def kritik(self, tur, baslik, ayrinti, veri, fn, onay_gerekli=True):
        """Onaylı, tekrar korumalı kritik eylem. Dönüş: dict(durum=..., sonuc|hata|mesaj)."""
        k = self.anahtar(tur, veri)
        olay = self.iptal
        dur = {"durum": "durduruldu", "mesaj": "İptal veya eşzamanlı işlem nedeniyle çalıştırılmadı."}
        if olay.is_set():
            return dur
        son = self._son(k)
        if son and son[0] in ("belirsiz", "basladi") and time.time() - son[1] < 86400:
            # "basladi" en son kayıtsa önceki deneme yarıda kesilmiş (süreç öldü, başka süreçte hâlâ sürüyor):
            # yan etki olmuş olabilir.
            return {"durum": "durduruldu", "mesaj": "Aynı işlem daha önce denendi ve sonucu belirsiz kaldı (ya da yarıda "
                    "kesildi). Körlemesine tekrarlanmadı; kullanıcı sonucu kontrol etmeli (ör. Gönderilenler klasörü)."}
        # Onaylı işlemde 24 saat, serbest işlemde (taslak, etkinlik) 30 dk içinde aynısı yeniden istenirse sorulur.
        tekrar = son and son[0] == "tamam" and time.time() - son[1] < (86400 if onay_gerekli else 1800)
        if tekrar:
            baslik = "TEKRAR: bu işlem " + time.strftime("%H:%M", time.localtime(son[1])) + " saatinde zaten yapıldı. " + baslik
        if (onay_gerekli or tekrar) and not self.sor(tur, baslik, ayrinti, olay=olay):
            if olay.is_set() or self.iptal is not olay:
                return dur
            self._yaz(k, tur, baslik, "reddedildi")
            return {"durum": "reddedildi", "mesaj": "Onay verilmedi; işlem yapılmadı."}
        # Onay beklerken veritabanını kilitleme. Başlatma hakkını tek işlemde al.
        with self._db_kilit, self.db:
            self.db.execute("begin immediate")
            if self._son(k) != son or olay.is_set() or self.iptal is not olay:
                return dur
            self.db.execute("insert into eylem values(?,?,?,?,?,?)", (k, tur, "", "basladi", time.time(), ""))
        if olay.is_set() or self.iptal is not olay:
            self._yaz(k, tur, baslik, "iptal_oncesi")
            return dur
        try:
            sonuc = fn()
        except BelirsizSonuc as e:
            self._yaz(k, tur, baslik, "belirsiz", str(e))
            return {"durum": "belirsiz", "mesaj": f"İşlemin sonucu belirsiz ({e}). Tekrar DENEME; kullanıcıya bildir."}
        except Exception as e:
            self._yaz(k, tur, baslik, "hata", f"{type(e).__name__}: {e}")
            raise
        if isinstance(sonuc, dict) and (sonuc.get("dogrulandi") is False or
                                       ("cikis_kodu" in sonuc and sonuc["cikis_kodu"] is None)):
            self._yaz(k, tur, baslik, "belirsiz")
            return {"durum": "belirsiz", "mesaj": "Sonuç doğrulanamadı. Tekrar çalıştırılmayacak."}
        self._yaz(k, tur, baslik, "tamam")
        return {"durum": "tamam", "sonuc": sonuc}


class BelirsizSonuc(Exception):
    """İstek gitti ama yanıt alınamadı (zaman aşımı, bağlantı koptu): yan etki olmuş olabilir."""
