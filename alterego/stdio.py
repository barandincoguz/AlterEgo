"""Yerel arayüzün başlattığı sürece özel JSON Lines. Port, kalıcı geçmiş veya otomatik onay yok."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid
from . import ayar, defter, izleme
from .ajan import Sessiz, _hata_yeri
from .izin import temiz
from .__main__ import kur_ajan

_ISTEK_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MAX_SATIR = 65536
_MAX_GECMIS_SATIR = 524288


def _kimlik(g):
    v = g.get("istek")
    return v if isinstance(v, str) and _ISTEK_RE.fullmatch(v) else None


def _omlx_surec():
    try:
        return subprocess.run(["pgrep", "-x", "omlx-server"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2).returncode == 0
    except Exception:
        return False


def _model_baslat():
    subprocess.Popen([str(ayar.ROOT / "bin/alterego"), "model", "baslat"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _model_durumu(s):
    from . import saglayici
    return {"bulut": s.bulut, "saglayici": s.baslik if s.bulut else "yerel", "baglanti": saglayici.baglanti(s),
            **({"model": s.model} if s.bulut else {})}


def _secim_verisi(s):
    from .deneme import ozet
    return {**{a: getattr(s, a) for a in ("saglayici", "model", "saklamasin", "yedek", "goruntu", "baglam", "bulut", "ekran", "baslik")},
            "adres": s.adres if s.saglayici == "ozel" else "", "ozet": ozet(s)}


def _model_ayari():
    """Anahtarın kendisi hiçbir zaman gönderilmez, yalnız kayıtlı olup olmadığı."""
    from . import saglayici
    s = saglayici.secim()
    return {"secim": _secim_verisi(s), "saglayicilar": [
        {"ad": h.ad, "baslik": h.baslik, "anahtar_gerek": h.anahtar_gerek, "adres_gerek": h.ad == "ozel", "oneri": h.oneri, "not": h.not_,
         "anahtar_var": h.ad != "yerel" and bool(saglayici.anahtar_oku(s.anahtar_adi if h.ad == s.saglayici else h.ad))}
        for h in saglayici.HAZIR.values()]}


def _sistem_durumu():
    import httpx
    from . import saglayici
    from .araclar import bilgisayar, google
    omlx = False
    try:
        r = httpx.get(
            ayar.OMLX + "/models",
            headers={"Authorization": "Bearer " + ayar.anahtar()},
            timeout=2.5,
            trust_env=False,
        )
        omlx = r.status_code == 200
    except Exception:
        omlx = False
    bagli = google.bagli_mi()
    google_durum = "yazma" if (bagli and google.yazma_acik()) else "okuma" if bagli else "kapali"
    return {
        "omlx": omlx,
        "omlx_surec": omlx or _omlx_surec(),
        "model": ayar.MODEL,
        **_model_durumu(saglayici.secim()),
        "freefall": ayar.FREEFALL_CLIENT.exists(),
        "ocr": (ayar.ROOT / "bin/ocr").exists(),
        "whisper": ayar.WHISPER.exists() and ayar.WHISPER_MODEL.exists(),
        "google": google_durum,
        "izinler": bilgisayar.izinler(),
        "izleme": {"pano": izleme.PANO + "/d/alterego", "iz": izleme.IZ_ADRESI}
                  if izleme.acik_mi() and izleme.ulasilabilir(izleme.PANO) else None,
    }


def _ses_yolu(ham):
    """Yalnız ayar.EV/tmp altındaki ses-*.wav dosyası; sembolik bağlar çözülür."""
    if not isinstance(ham, str) or not ham:
        return None
    try:
        yol = Path(ham).resolve()
        return yol if yol.parent == (ayar.EV / "tmp").resolve() and re.fullmatch(r"ses-.+\.wav", yol.name) else None
    except (OSError, ValueError, RuntimeError):
        return None


class Kopru(Sessiz):
    def __init__(self, cikis):
        self.cikis = cikis
        self.kilit = threading.RLock()
        self.bekle = threading.Condition(self.kilit)
        self.model_kilit = threading.Lock()
        self.ajan = kur_ajan("etkilesimli", self, self.sor)
        self.isci = self.istek = self.soru = self.karar = None
        self.iptal = threading.Event()
        self.seciliyor = False
        self._gorev_istek = {}

    def yayin(self, tur, istek=None, **veri):
        with self.kilit:
            hedef = istek or self.istek or uuid.uuid4().hex
            try:
                self.cikis.write(json.dumps(dict(tur=tur, istek=hedef, **veri), ensure_ascii=False) + "\n")
                self.cikis.flush()
            except BrokenPipeError:
                self.iptal.set()
                self.bekle.notify_all()
                return False
            return True

    def durum(self, s):
        with self.kilit:
            if self.istek and not self.iptal.is_set():
                self.yayin("adim_notu", istek=self.istek, ekran=bool(str(s).lstrip().startswith("🖥")))

    def olay(self, ad, veri):
        with self.kilit:
            gorev = veri.get("gorev") if isinstance(veri, dict) else None
            if ad == "istek" and gorev and self.istek:
                self._gorev_istek[gorev] = self.istek
                while len(self._gorev_istek) > 32:
                    self._gorev_istek.pop(next(iter(self._gorev_istek)))
                hedef = self.istek
            elif gorev and gorev in self._gorev_istek:
                hedef = self._gorev_istek[gorev]
            elif ad in ("is_akisi", "is_akisi_hata"):
                hedef = self._gorev_istek.get(gorev) or uuid.uuid4().hex
            else:
                hedef = self.istek or uuid.uuid4().hex
            self.yayin("durum", istek=hedef, olay=ad, veri=veri)

    def arac(self, ad, args):
        if ad == "bilgisayar":
            ek = {
                "sadece_oku": bool(isinstance(args, dict) and args.get("sadece_oku") is True),
                "surus": not bool(ayar.ayarlar().get("bilgisayar_arkaplan", False)),
            }
            uyg = temiz(str(args.get("uygulama") or ""), 60).strip() if isinstance(args, dict) else ""
            if uyg:
                ek["uygulama"] = uyg
            self.yayin("arac", ad=ad, **ek)
        else:
            self.yayin("arac", ad=ad)

    def arac_sonuc(self, ad, ok, dog, sure):
        self.yayin("arac_sonuc", ad=ad, ok=bool(ok), dogrulandi=dog, sure=sure)

    def taslak(self, gorev, adim, metin):
        if not self.iptal.is_set():
            self.yayin("taslak", gorev=gorev, adim=adim, metin=metin)

    def sor(self, baslik, ayrinti):
        with self.bekle:
            if self.iptal.is_set() or self.soru or not self.istek:
                return False
            self.soru = uuid.uuid4().hex
            self.karar = None
            t0 = time.monotonic()
            try:
                self.yayin("onay", soru=self.soru, baslik=baslik, ayrinti=ayrinti)
                self.bekle.wait_for(lambda: self.karar is not None or self.iptal.is_set(), 120)
                izleme.olay("onay", sonuc="iptal" if self.iptal.is_set() else {True: "kabul", False: "ret", None: "sure_doldu"}[self.karar],
                            sure=round(time.monotonic() - t0, 1))
                return self.karar is True and not self.iptal.is_set()
            finally:
                self.soru = self.karar = None

    def _calis(self, metin, istek_id=None):
        hedef = istek_id or self.istek
        sonuc = {"durum": "hata", "yanit": "Çalışma kesildi. Son eylemi kontrol edin.", "kanit": "eksik", "ekran_sonucu": None}
        normal = False
        try:
            sonuc = self.ajan.calistir(metin, self.iptal)
            normal = True
        except Exception as e:  # İstisnanın içinde hassas veri bulunabilir: arayüze gitmez, kayda maskelenmiş girer.
            izleme.olay("gorev_istisna", "hata", tip=type(e).__name__, hata_metni=izleme.guvenli(e), yer=_hata_yeri(e))
        finally:
            with self.kilit:
                try:
                    # Dönüş normal değilse ozel bayrağı güvenilmez: gizli kabul et.
                    self.yayin("sonuc", istek=hedef, **{k: sonuc.get(k) for k in ("gorev", "durum", "yanit", "kanit", "sure", "ekran_sonucu")},
                               teslim=sonuc.get("teslim") or [], devam=bool(sonuc.get("devam")),
                               hassas=True if not normal else bool(getattr(self.ajan, "ozel", False)))
                finally:
                    if self.istek == hedef:
                        self.istek = None

    def _ses(self, g, k_istek):
        if k_istek is None:
            self.yayin("hata", istek=uuid.uuid4().hex, kod="gecersiz")
            return
        yol = _ses_yolu(g.get("dosya"))
        if yol is None:
            self.yayin("hata", istek=k_istek, kod="ses_yolu")
            return
        threading.Thread(target=self._ses_yaz, args=(yol, k_istek), daemon=True).start()

    def _ses_yaz(self, yol, k_istek):
        try:
            from .araclar import medya
            t0 = time.monotonic()
            with izleme.span("ses.yaziya_dokme"):
                metin = medya.transkript(yol, "tr")
            izleme.olay("ses", sure=round(time.monotonic() - t0, 2), uzunluk=len(metin or ""))
            self.yayin("ses_metin", istek=k_istek, metin=str(metin or "").strip())
        except Exception as e:
            izleme.olay("ses_hatasi", "hata", tip=type(e).__name__, yer=_hata_yeri(e))
            self.yayin("hata", istek=k_istek, kod="ses_hatasi")
        finally:
            try:
                yol.unlink()
            except OSError:
                pass

    def _bugun(self, g, k_istek):
        if k_istek is None:
            self.yayin("hata", istek=uuid.uuid4().hex, kod="gecersiz")
            return
        threading.Thread(target=self._bugun_yaz, args=(k_istek,), daemon=True).start()

    def _bugun_yaz(self, k_istek):
        try:
            from .bugun import bugun_ozeti
            self.yayin("bugun", istek=k_istek, **bugun_ozeti())
        except Exception as e:
            izleme.olay("bugun_hatasi", "hata", tip=type(e).__name__, yer=_hata_yeri(e))
            self.yayin("hata", istek=k_istek, kod="bugun_hatasi")

    # Model işleri ağa ve Anahtar Zinciri'ne çıkar: ayrı iş parçacığında çalışır, onay ve iptal beklemez.
    def _model(self, g, k_istek):
        if k_istek is None:
            return self.yayin("hata", istek=uuid.uuid4().hex, kod="gecersiz")
        tur = g["tur"]
        secme = tur == "model_sec"
        anahtar_sil = tur == "model_anahtar_sil"
        with self.bekle:
            if secme and (self.istek or self.seciliyor):
                return self.yayin("hata", istek=k_istek, kod="model_secilemedi", neden="Görev sürerken model değiştirilemez." if self.istek
                                  else "Başka bir model deneniyor.")
            if anahtar_sil and (self.istek or self.seciliyor):
                return self.yayin("hata", istek=k_istek, kod="model_hatasi",
                                  neden="Görev sürerken anahtar silinemez." if self.istek else "Başka bir model deneniyor.")
            if secme or anahtar_sil:
                self.seciliyor = True
        threading.Thread(target=self._model_yaz, args=(g, k_istek, secme, anahtar_sil), daemon=True).start()

    def _model_yaz(self, g, k_istek, secme, anahtar_sil=False):
        from . import deneme, saglayici
        from .llm import LLMHatasi
        ad, adres = (g[a] if isinstance(g.get(a), str) else "" for a in ("saglayici", "adres"))
        anahtar = g["anahtar"] if isinstance(g.get("anahtar"), str) and g["anahtar"].strip() else None  # henüz kaydedilmemiş olabilir
        try:
            if g["tur"] == "model_listesi":
                y = dict(tur="model_listesi", saglayici=ad, modeller=saglayici.modeller(ad, adres, anahtar and saglayici.anahtar_temizle(anahtar)))
            else:
                with self.model_kilit:
                    if secme:
                        s = deneme.sec(ad, g.get("model"), adres, g.get("saklamasin") is not False, g.get("yedek") is not False, anahtar)
                        if not s.bulut:
                            _model_baslat()  # açıksa hemen döner
                        y = dict(tur="model_secildi", secim=_secim_verisi(s))
                    else:
                        if g["tur"] == "model_anahtar_sil" and ad in saglayici.HAZIR:
                            s = saglayici.secim()
                            saglayici.anahtar_sil(s.anahtar_adi if ad == s.saglayici else ad)
                        y = dict(tur="model_ayar", **_model_ayari())
        except (Exception, SystemExit) as e:
            bilinen = isinstance(e, (LLMHatasi, ValueError)) and str(e)
            if not bilinen:
                izleme.olay("model_ayar_hatasi", "hata", tip=type(e).__name__, yer=_hata_yeri(e))
            y = dict(tur="hata", kod="model_secilemedi" if secme else "model_hatasi", neden=bilinen or "Beklenmeyen bir hata oldu.")
        finally:
            if secme or anahtar_sil:
                with self.bekle:
                    self.seciliyor = False
        self.yayin(istek=k_istek, **y)

    _YAN_KANAL = {"ses": _ses, "bugun": _bugun, "model_ayar": _model, "model_listesi": _model, "model_sec": _model, "model_anahtar_sil": _model}

    def al(self, g):
        tur = g.get("tur")
        k_istek = _kimlik(g)
        yap = None
        hafiza = None
        sorgu = ""
        gecmis_mi = False
        with self.bekle:
            yan = self._YAN_KANAL.get(tur) if isinstance(tur, str) else None
            if yan:
                yan(self, g, k_istek)
                return
            if tur == "onay":
                if self.soru and g.get("istek") == self.istek and g.get("soru") == self.soru and self.karar is None:
                    self.karar = g.get("kabul") is True
                    self.bekle.notify_all()
                return
            if tur == "iptal":
                if self.istek and g.get("istek") == self.istek:
                    self.durdur()
                return
            if self.istek:
                self.yayin("hata", istek=k_istek or self.istek, kod="mesgul_veya_gecersiz_kimlik")
            elif tur == "sohbet" and self.seciliyor:
                self.yayin("hata", istek=k_istek or uuid.uuid4().hex, kod="model_seciliyor",
                           neden="Model değiştirilirken görev başlatılamaz.")
            elif tur == "sohbet" and isinstance(g.get("metin"), str) and g["metin"].strip() and len(g["metin"]) <= 16000:
                self.istek = k_istek or uuid.uuid4().hex
                self.iptal = threading.Event()
                self.yayin("basladi")
                self.isci = threading.Thread(target=self._calis, args=(g["metin"], self.istek), daemon=True)
                self.isci.start()
            elif tur == "hafiza" and isinstance(g.get("sorgu"), str) and g["sorgu"].strip():
                sorgu, gecmis_mi = g["sorgu"][:400], bool(g.get("gecmis"))
                hafiza = self.ajan.hafiza
                yap = "hafiza"
            elif tur == "hafiza_unut" and isinstance(g.get("konu"), str) and isinstance(g.get("bilgi"), str):
                r = self.ajan.hafiza.unut(g["konu"][:80], g["bilgi"][:400])
                self.yayin("hafiza_sonuc", istek=k_istek, islem="unut",
                           **{k: r.get(k) for k in ("durum", "bilgi", "hata") if k in r})
            elif (tur == "hafiza_guncelle" and isinstance(g.get("konu"), str) and isinstance(g.get("kategori"), str)
                  and isinstance(g.get("eski_bilgi"), str) and isinstance(g.get("yeni_bilgi"), str)):
                r = self.ajan.hafiza.guncelle(g["konu"][:80], g["kategori"], g["eski_bilgi"][:400], g["yeni_bilgi"][:400])
                self.yayin("hafiza_sonuc", istek=k_istek, islem="guncelle",
                           **{k: r.get(k) for k in ("durum", "dogrulandi", "konu", "kategori", "bilgi", "gecmise_alinan", "neden", "hata") if k in r})
            elif tur == "gecmis":
                self.yayin("gecmis", istek=k_istek, veriler=self.ajan.gecmis[-24:],
                           ozel=bool(getattr(self.ajan, "ozel_gecmis", False)))
            elif tur == "gecmis_yukle":
                turlar = g.get("turlar")
                if (isinstance(turlar, list) and len(turlar) <= 12 and all(
                        isinstance(t, dict) and isinstance(t.get("kullanici"), str) and isinstance(t.get("asistan"), str)
                        and len(t["kullanici"]) <= 16000 and len(t["asistan"]) <= 16000 for t in turlar)):
                    self.ajan.gecmis[:] = [{"role": r, "content": t[a]} for t in turlar
                                           for r, a in (("user", "kullanici"), ("assistant", "asistan"))]
                    self.ajan.oturum_gruplar.clear()
                    self.ajan.ozel_gecmis = self.ajan.hesap_sohbeti = False  # uygulama hassas turları yollamaz
                    self.ajan.yarim = None
                    self.ajan.gorevler = [t["gorev"] for t in turlar if isinstance(t.get("gorev"), str)]  # açılan sohbette de "geri al"
                    self.yayin("gecmis_yuklendi", istek=k_istek, adet=len(turlar))
                else:
                    self.yayin("hata", istek=k_istek, kod="gecersiz")
            elif tur == "yeni":
                self.ajan.gecmis.clear()
                self.ajan.oturum_gruplar.clear()
                self.ajan.ozel_gecmis = False
                self.ajan.yarim, self.ajan.gorevler = None, []
                self.yayin("yeni", istek=k_istek)
            elif tur == "geri_al" and isinstance(g.get("gorev"), str) and g["gorev"] and isinstance(g.get("yol"), (str, type(None))):
                # Kullanıcı kartta bastı. Yalnız defterdeki, o günden beri değişmemiş dosyalara dokunulur.
                try:
                    veriler = defter.geri_al(g["gorev"], g.get("yol"))
                except Exception as e:  # köprü süreci bir dosya hatası yüzünden kapanmaz
                    self.yayin("hata", istek=k_istek, kod="geri_alinamadi", neden=type(e).__name__)
                else:
                    self.yayin("geri_alindi", istek=k_istek, gorev=g["gorev"], veriler=veriler)
            elif tur == "sistem_durumu":
                yap = "sistem_durumu"
            elif tur == "model_baslat":
                try:
                    _model_baslat()
                    self.yayin("model_baslat", istek=k_istek)
                except Exception:
                    self.yayin("hata", istek=k_istek, kod="model_baslatilamadi")
            else:
                self.yayin("hata", istek=k_istek, kod="gecersiz")
        if yap == "hafiza":
            ham = hafiza.ara(sorgu, k=12, gecmis=gecmis_mi)
            temiz_liste = [
                {k: item.get(k) for k in ("konu", "kategori", "bilgi", "tarih", "gecerli")}
                for item in ham
            ]
            self.yayin("hafiza", istek=k_istek, veriler=temiz_liste)
        elif yap == "sistem_durumu":
            self.yayin("sistem_durumu", istek=k_istek, **_sistem_durumu())

    def durdur(self):
        with self.bekle:
            self.iptal.set()
            self.bekle.notify_all()


def _fd_ayir(akim, fd, mod, hedef):
    """Gerçek fd'nin kopyasını protokol akımı yapar; fd'yi alt süreçlerin göreceği hedefe çevirir."""
    try:
        gercek = akim.fileno() == fd
    except (AttributeError, OSError, ValueError):
        gercek = False
    if not gercek:
        return akim
    kopya = os.dup(fd)
    os.dup2(hedef, fd)
    return os.fdopen(kopya, mod, encoding="utf-8", closefd=True)


def bosta_bekcisi(aralik=60):
    """Bulut modeli seçiliyken yedek için açılmış Qwen4'ü boşta kapatır."""
    def dongu():
        from . import model
        while True:
            time.sleep(aralik)
            try:
                if model.bosta_kapat():
                    izleme.olay("yedek_kapandi")
            except (Exception, SystemExit):
                pass  # işaret yerinde kalır, sonraki turda yeniden denenir
    threading.Thread(target=dongu, daemon=True, name="bosta").start()


def baslat():
    # Alt süreçler (Freefall, screencapture) protokol borularını miras almasın: fd 0 /dev/null, fd 1 stderr.
    sys.stdout.flush()
    bos = os.open(os.devnull, os.O_RDONLY)
    try:
        giris = _fd_ayir(sys.stdin, 0, "r", bos)
    finally:
        os.close(bos)
    cikis = _fd_ayir(sys.stdout, 1, "w", 2)
    # Kütüphanelerin print çıktısı protokole karışmasın.
    sys.stdin, sys.stdout = giris, sys.stderr
    izleme.kur("arayuz")
    izleme.olay("surec", asama="basladi", pid=os.getpid())
    k = Kopru(cikis)
    bosta_bekcisi()
    try:
        while True:
            satir = giris.readline(_MAX_GECMIS_SATIR + 1)
            if not satir:
                break
            if len(satir) > _MAX_GECMIS_SATIR or (not satir.endswith("\n") and len(satir) == _MAX_GECMIS_SATIR + 1):
                while satir and not satir.endswith("\n"):
                    satir = giris.readline(_MAX_GECMIS_SATIR + 1)
                k.yayin("hata", istek=uuid.uuid4().hex, kod="cok_uzun")
                continue
            try:
                g = json.loads(satir)
                if len(satir) > _MAX_SATIR and not (isinstance(g, dict) and g.get("tur") == "gecmis_yukle"):
                    k.yayin("hata", istek=uuid.uuid4().hex, kod="cok_uzun")
                    continue
                k.al(g if isinstance(g, dict) else {})
            except (TypeError, ValueError):
                k.yayin("hata", istek=uuid.uuid4().hex, kod="cok_uzun" if len(satir) > _MAX_SATIR else "gecersiz_json")
    finally:
        k.durdur()
        if k.isci:
            k.isci.join(timeout=15)
        k.ajan.bekle()
        izleme.olay("surec", asama="bitti", pid=os.getpid())
