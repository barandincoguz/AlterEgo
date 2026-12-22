"""Yerel arayüzün başlattığı sürece özel JSON Lines. Port, kalıcı geçmiş veya otomatik onay yok."""
import json
import sys
import threading
import uuid
from .ajan import Sessiz
from .__main__ import kur_ajan


class Kopru(Sessiz):
    def __init__(self, cikis):
        self.cikis = cikis
        self.kilit = threading.RLock()
        self.bekle = threading.Condition(self.kilit)
        self.ajan = kur_ajan("etkilesimli", self, self.sor)
        self.isci = self.istek = self.soru = self.karar = None
        self.iptal = threading.Event()

    def yayin(self, tur, **veri):
        with self.kilit:
            self.cikis.write(json.dumps(dict(tur=tur, istek=self.istek, **veri), ensure_ascii=False) + "\n")
            self.cikis.flush()

    def olay(self, ad, veri):
        self.yayin("durum", olay=ad, veri=veri)

    def arac(self, ad, args):
        self.yayin("arac", ad=ad)

    def taslak(self, gorev, adim, metin):
        if not self.iptal.is_set():
            self.yayin("taslak", gorev=gorev, adim=adim, metin=metin)

    def sor(self, baslik, ayrinti):
        with self.bekle:
            if self.iptal.is_set() or self.soru or not self.istek:
                return False
            self.soru = uuid.uuid4().hex
            self.karar = None
            try:
                self.yayin("onay", soru=self.soru, baslik=baslik, ayrinti=ayrinti)
                self.bekle.wait_for(lambda: self.karar is not None or self.iptal.is_set(), 120)
                return self.karar is True and not self.iptal.is_set()
            finally:
                self.soru = self.karar = None

    def _calis(self, metin):
        sonuc = {"durum": "hata", "yanit": "Çalışma kesildi. Son eylemi kontrol edin.", "kanit": "eksik"}
        try:
            sonuc = self.ajan.calistir(metin, self.iptal)
        except Exception:
            pass  # İstisnanın içinde hassas veri bulunabilir.
        finally:
            with self.kilit:
                self.yayin("sonuc", **{k: sonuc.get(k) for k in ("gorev", "durum", "yanit", "kanit", "sure")})
                self.istek = None

    def al(self, g):
        with self.bekle:
            tur = g.get("tur")
            if tur == "onay" and self.soru and g.get("istek") == self.istek and g.get("soru") == self.soru and self.karar is None:
                self.karar = g.get("kabul") is True
                self.bekle.notify_all()
            elif tur == "iptal" and self.istek and g.get("istek") == self.istek:
                self.durdur()
            elif self.istek:
                self.yayin("hata", kod="mesgul_veya_gecersiz_kimlik")
            elif tur == "sohbet" and isinstance(g.get("metin"), str) and g["metin"].strip():
                self.istek = uuid.uuid4().hex
                self.iptal = threading.Event()
                self.yayin("basladi")
                self.isci = threading.Thread(target=self._calis, args=(g["metin"],))
                self.isci.start()
            elif tur == "hafiza" and isinstance(g.get("sorgu"), str) and g["sorgu"].strip():
                self.yayin("hafiza", veriler=self.ajan.hafiza.ara(g["sorgu"][:400], k=8))
            elif tur == "gecmis":
                self.yayin("gecmis", veriler=self.ajan.gecmis[-12:])
            elif tur == "yeni":
                self.ajan.gecmis.clear()
                self.ajan.oturum_gruplar.clear()
                self.ajan.ozel_gecmis = False
                self.yayin("yeni")
            else:
                self.yayin("hata", kod="gecersiz")

    def durdur(self):
        with self.bekle:
            self.iptal.set()
            self.bekle.notify_all()


def baslat():
    # Kütüphanelerin print çıktısı protokole karışmasın.
    cikis, sys.stdout = sys.stdout, sys.stderr
    k = Kopru(cikis)
    try:
        for satir in sys.stdin:
            try:
                g = json.loads(satir)
                k.al(g if isinstance(g, dict) else {})
            except (TypeError, ValueError):
                k.yayin("hata", kod="gecersiz_json")
    finally:
        k.durdur()
        if k.isci:
            k.isci.join()
        k.ajan.bekle()
