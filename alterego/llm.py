"""Model istemcisi (yerel oMLX ya da seçilen sağlayıcı): akış, araç çağrıları, profil (hızlı/genel/derin), iptal."""
from dataclasses import replace
import asyncio, json, re, threading, time
import httpx
from . import ayar, izleme, saglayici, uyum
from .saglayici import LLMHatasi
from .sirlar import Maske

PROFILLER = ("hizli", "genel", "derin")


class Iptal(Exception):
    pass


BELLEK_REDDI = re.compile(r"memory guard|prefill_memory", re.I)
KESIK = ("length", "content_filter", "error")  # yanıtın tamamlanmadan bittiğini bildiren işaretler
OGRENME = 4  # tek istekte sunucudan öğrenilebilecek fark sayısı
BEKLEME = (1, 3)  # bulutta yoğunluk, sunucu ve bağlantı hatasında yeniden deneme araları (sn)


class Akis:
    """Sağlayıcı akışını biriktirir. Sunucular arasındaki küçük farklar burada giderilir."""

    def __init__(self):
        self.icerik, self.ham, self.dusunce_metni, self.ayrintilar = [], [], [], []
        self.dusunce_alani, self.kullanim, self.bitis = "", {}, None
        self.t0, self.ilk = time.monotonic(), None

    @property
    def basladi(self):
        return bool(self.icerik or self.ham or self.dusunce_metni or self.ayrintilar)

    def ekle(self, x, akis):
        if x.get("usage"):
            self.kullanim = x["usage"]
        for ch in x.get("choices") or []:
            d = ch.get("delta") or {}
            for a in d.get("reasoning_details") or []:
                son = self.ayrintilar[-1] if self.ayrintilar else None
                if son and all(son.get(k) == a.get(k) for k in ("type", "index")):
                    son.update({k: (son.get(k) or "") + v if k in ("text", "summary", "data") and isinstance(v, str) else v
                                for k, v in a.items() if v is not None})
                else:
                    self.ayrintilar.append(dict(a))
            for alan in ("reasoning_content", "reasoning"):
                if isinstance(d.get(alan), str) and d[alan]:
                    self.dusunce_alani = self.dusunce_alani or alan
                    if alan == self.dusunce_alani:
                        self.dusunce_metni.append(d[alan])
            if d.get("content"):
                self.icerik.append(d["content"])
                if akis:
                    akis(d["content"])
            for it in d.get("tool_calls") or []:
                self._cagri(it)
            if self.ilk is None and self.basladi:
                self.ilk = time.monotonic() - self.t0
            if ch.get("finish_reason"):
                self.bitis = ch["finish_reason"]

    def _cagri(self, it):
        f, kimlik = it.get("function") or {}, it.get("id") or ""
        rec = None
        if it.get("index") is not None:
            rec = next((c for c in self.ham if c["sira"] == it["index"] and not (kimlik and c["id"] and kimlik != c["id"])), None)
        elif self.ham and not f.get("name"):
            rec = self.ham[-1]  # indissiz devam parçası
        if rec is None:
            rec = {"sira": it.get("index"), "id": "", "ad": "", "arguman": "", "ek": {}}
            self.ham.append(rec)
        rec["id"] = rec["id"] or kimlik
        rec["ad"] = rec["ad"] or f.get("name") or ""
        rec["arguman"] += f.get("arguments") or ""
        rec["ek"].update({k: v for k, v in it.items() if k not in ("index", "id", "type", "function") and v is not None})

    def cagrilar(self):
        damga = int(time.time() * 1000)
        kesik = {"kesik": True} if self.bitis in KESIK else {}  # argümanı eksik olabilir: ajan çalıştırmaz, modele söyler
        return [{"id": c["id"] or f"cagri_{damga}_{i}", "ad": c["ad"], "arguman": c["arguman"] or "{}", "ek": c["ek"], **kesik}
                for i, c in enumerate(self.ham)]

    def olc(self):
        """oMLX'in kendi bildirdiği hız alanlarını bulut için hesaplar (izleme aynı adları okur)."""
        self.kullanim = dict(self.kullanim, sure=round(time.monotonic() - self.t0, 2))
        if self.ilk is not None:
            self.kullanim["time_to_first_token"] = round(self.ilk, 3)
            uretim = self.kullanim["sure"] - self.ilk
            if uretim > .05 and self.kullanim.get("completion_tokens"):
                self.kullanim["generation_tokens_per_second"] = round(self.kullanim["completion_tokens"] / uretim, 1)

    def gecerli(self):
        """Çağrılar eksiksiz geldi mi? Bitişi bildirilmiş yanıttaki geçersiz JSON kopma değil model hatasıdır; ajan düzelttirir."""
        kimlikler = [c["id"] for c in self.ham if c["id"]]
        return all(c["ad"] and (self.bitis or _json_nesnesi(c["arguman"])) for c in self.ham) and len(set(kimlikler)) == len(kimlikler)

    def dusunce(self, s):
        """Sonraki istekte yardımcı mesajına aynen eklenecek alanlar."""
        if self.ayrintilar:
            return {"reasoning_details": self.ayrintilar}
        if self.dusunce_metni:
            return {self.dusunce_alani: "".join(self.dusunce_metni)}
        return {"reasoning_content": ""} if s.saglayici == "deepseek" else {}


async def _satirlar(metin):
    for satir in metin.splitlines():
        yield satir


def _parca(x):
    """Akış parçasının yalnız beklenen türdeki alanları: bilinmeyen sunucu metni parça listesi, argümanı nesne olarak verebilir."""
    if not isinstance(x, dict):
        return {}
    secenekler = []
    for c in x["choices"] if isinstance(x.get("choices"), list) else ():
        if not isinstance(c, dict):
            continue
        d = dict(c["delta"]) if isinstance(c.get("delta"), dict) else {}
        if isinstance(d.get("content"), list):  # düşünme parçaları gösterilmez
            d["content"] = "".join(p["text"] for p in d["content"] if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str))
        elif not isinstance(d.get("content"), str):
            d["content"] = None
        d["tool_calls"] = [_cagri_parcasi(k) for k in d.get("tool_calls") or () if isinstance(k, dict)] if isinstance(d.get("tool_calls"), list) else []
        d["reasoning_details"] = [k for k in d["reasoning_details"] if isinstance(k, dict)] if isinstance(d.get("reasoning_details"), list) else []
        secenekler.append({**c, "delta": d})
    return {**x, "choices": secenekler, "usage": x["usage"] if isinstance(x.get("usage"), dict) else None}


def _cagri_parcasi(k):
    f = dict(k["function"]) if isinstance(k.get("function"), dict) else {}
    if isinstance(f.get("arguments"), dict):
        f["arguments"] = json.dumps(f["arguments"], ensure_ascii=False)
    return {**k, "id": k["id"] if isinstance(k.get("id"), str) else "", "function": {a: v for a, v in f.items() if isinstance(v, str)}}


def _json_nesnesi(x):
    try:
        return isinstance(json.loads(x), dict)
    except (TypeError, ValueError):
        return False


def _gecmis_cagrilari(m):
    """Geçmişteki geçersiz argüman boş nesne olur: bazı sunucular bozuk JSON içeren geçmişi reddeder."""
    if not m.get("tool_calls") or all(_json_nesnesi(c["function"]["arguments"]) for c in m["tool_calls"]):
        return m
    return dict(m, tool_calls=[c if _json_nesnesi(c["function"]["arguments"]) else dict(c, function=dict(c["function"], arguments="{}"))
                               for c in m["tool_calls"]])


def _yerele_uyarla(mesajlar):
    """Buluta özgü alanları (düşünme, imza) ayıklar; sistem mesajına devri yazar."""
    out = []
    for m in map(_gecmis_cagrilari, mesajlar):
        m = {k: v for k, v in m.items() if k in ("role", "content", "tool_calls", "tool_call_id")}
        if m.get("tool_calls"):
            m["tool_calls"] = [{k: c[k] for k in ("id", "type", "function")} for c in m["tool_calls"]]
        out.append(m)
    if out and out[0]["role"] == "system":
        out[0]["content"] += "\nBağlantı sorunu nedeniyle bu görevi artık bu Mac'teki Qwen4 olarak sen sürdürüyorsun. Yapılmış adımları tekrarlama."
    return out


class LLM:
    def __init__(self, base=None):
        self.base = ayar.yerel_url(base or ayar.OMLX)
        self.iptal = threading.Event()
        self.secim = saglayici.yerel_secim() if base else saglayici.secim()
        self.maske = Maske() if self.secim.bulut else None
        self.son_kullanim = {}
        self.anahtar = None  # Dene, henüz kaydedilmemiş anahtarla çalışır
        self.deneme = False  # Dene sürerken öğrenilenler kayıtlı seçime yazılmaz
        self.yedek_nedeni = ""  # doluysa bu görevi Qwen4 sürdürüyor
        self.yedek_olayi = None  # (olay adı, hata kodu): ajan arayüzü ve izi bilgilendirir

    def gorev_basla(self):
        """Seçimi görev boyunca sabitler; sır tablosu görevler arasında taşınmaz."""
        self.secim, self.yedek_nedeni = saglayici.secim(), ""
        self.maske = Maske() if self.secim.bulut else None
        return self.secim

    def sohbet(self, mesajlar, araclar=None, profil="genel", max_tokens=4096, akis=None, sicaklik=None, iptal=None, hassas=False, yedek=True):
        """Bir model çağrısı. Dönüş: dict(icerik, cagrilar=[{id,ad,arguman(str),ek}], kullanim, bitis, dusunce).
        `dusunce` ve çağrılardaki `ek` gösterilmez; bazı sağlayıcılar sonraki istekte aynen geri ister.
        `akis(parca)` görünür metin parçalarını alır. `iptal` (threading.Event) kurulunca akış hemen kapatılır;
        sunucu hiç veri göndermiyorken (kuyruk, uzun ön doldurma) bile."""
        olay = iptal or self.iptal
        if olay.is_set():
            raise Iptal()
        gerisi = (araclar, profil, max_tokens, akis, sicaklik, hassas)
        try:
            return self._cagir(olay, mesajlar, *gerisi)
        except LLMHatasi as e:
            if not (yedek and self.secim.bulut and self.secim.yedek and e.kod in saglayici.YEDEK_NEDENI):
                raise
            self._yedege_gec(e, olay)
        # Araçlar yalnız eksiksiz yanıttan sonra çalışır: yarım kalan çağrıdan hiçbir eylem yapılmadı, yeniden sormak güvenli.
        return self._cagir(olay, mesajlar, *gerisi)

    def _cagir(self, olay, mesajlar, araclar, profil, *gerisi):
        if self.yedek_nedeni:
            mesajlar = _yerele_uyarla(mesajlar)
        with izleme.span(f"chat {profil}", tur="istemci", **izleme.chat_alani(profil, self.secim)) as s:
            y = asyncio.run(self._istek(olay, mesajlar, araclar, profil, *gerisi))
            izleme.model_niteligi(s, y["kullanim"], y["bitis"])
            return y

    def _yedege_gec(self, e, olay):
        from . import model
        bildir = self.yedek_olayi or (lambda *a: None)
        try:
            model.hazirla(olay, lambda: bildir("yedek_aciliyor", e.kod))
        except RuntimeError as neden:
            raise LLMHatasi(f"{e} Yedek Qwen4 de açılamadı: {neden}", "yedek") from e
        if olay.is_set():
            raise Iptal() from None
        self.yedek_nedeni = f"{self.secim.baslik} {saglayici.YEDEK_NEDENI[e.kod]}"
        self.secim = saglayici.yerel_secim()
        bildir("yedek", e.kod)

    async def _istek(self, olay, *args):
        # Başlık beklerken de akışı okurken de aynı döngüde iptal et. Başka iş parçacığından
        # soketi kapatmak macOS'ta bekleyen recv çağrısını her zaman uyandırmıyor.
        from . import model
        gorev = asyncio.current_task()

        async def bekci():
            while not olay.is_set():
                await asyncio.sleep(0.05)
            gorev.cancel()

        kontrol = asyncio.create_task(bekci())
        try:
            if self.secim.bulut:
                return await self._bulut(self.secim, olay, *args)
            async with httpx.AsyncClient(base_url=self.base, timeout=httpx.Timeout(600, connect=5), trust_env=False,
                                         headers={"Authorization": "Bearer " + ayar.anahtar()}) as istemci:
                model.kullanildi()
                try:
                    return await self._akis(istemci, olay, *args)
                finally:
                    model.kullanildi()
        except asyncio.CancelledError:
            raise Iptal() from None
        finally:
            kontrol.cancel()

    async def _akis(self, istemci, olay, mesajlar, araclar, profil, max_tokens, akis, sicaklik, hassas):
        veri = dict(
            model=f"{ayar.MODEL}:{profil}", messages=mesajlar, max_tokens=max_tokens, stream=True,
            stream_options={"include_usage": True},
        )
        if sicaklik is not None:
            veri["temperature"] = sicaklik
        if araclar:
            veri["tools"] = araclar
        t0 = time.monotonic()
        for deneme in range(3):
            icerik, cagrilar, kullanim, bitis, tamam, bozuk = [], {}, {}, None, False, 0
            if olay.is_set():
                raise Iptal()
            try:
                async with istemci.stream("POST", "/chat/completions", json=veri) as r:
                    if r.status_code != 200:
                        await r.aread()
                        raise LLMHatasi(f"oMLX {r.status_code}: {r.text[:300]}", "baglam" if r.status_code in (400, 413) else "")
                    async for satir in r.aiter_lines():
                        if olay.is_set():
                            raise Iptal()
                        if not satir.startswith("data:"):
                            continue
                        satir = satir[5:].strip()
                        if satir == "[DONE]":
                            tamam = True
                            break
                        try:
                            x = json.loads(satir)
                        except ValueError:
                            bozuk += 1
                            if bozuk > 3:
                                raise LLMHatasi("oMLX bozuk akış satırları gönderiyor")
                            continue
                        if "error" in x:
                            raise LLMHatasi(str(x["error"])[:300])
                        if x.get("usage"):
                            kullanim = x["usage"]
                        for ch in x.get("choices", []):
                            d = ch.get("delta") or {}
                            if d.get("content"):
                                icerik.append(d["content"])
                                if akis:
                                    akis(d["content"])
                            for it in d.get("tool_calls") or []:
                                idx = 0 if it.get("index") is None else it.get("index")
                                rec = cagrilar.setdefault(idx, {"id": "", "ad": "", "arguman": ""})
                                f = it.get("function") or {}
                                rec["id"] += it.get("id") or ""
                                rec["ad"] += f.get("name") or ""
                                rec["arguman"] += f.get("arguments") or ""
                            if ch.get("finish_reason"):
                                bitis = ch["finish_reason"]
                if olay.is_set():
                    raise Iptal()
                if cagrilar and (not tamam or bozuk or bitis not in ("tool_calls", "stop")
                                or any(not c["ad"] or not c["id"] or not c["arguman"] for c in cagrilar.values())
                                or len({c["id"] for c in cagrilar.values()}) != len(cagrilar)):
                    raise LLMHatasi("Eksik veya bozuk araç çağrısı. Hiçbir adım çalıştırılmadı.")
                if not tamam and bitis is None:
                    raise LLMHatasi("model yanıtı yarıda kesildi (akış bitiş işareti gelmedi)")
                break
            except LLMHatasi as e:
                # Bellek koruması istemi işlemeden reddeder: hiçbir şey üretilmedi, tavan da saniyede bir yeniden hesaplanır.
                if not BELLEK_REDDI.search(str(e)) or icerik or cagrilar:
                    raise
                if deneme < 2:
                    izleme.olay("bellek_reddi", "uyari", deneme=deneme + 1)
                    await asyncio.sleep(2)
                    continue
                raise LLMHatasi("Mac'in boş belleği modele yetmedi. Ağır uygulamaları ya da sekmeleri kapatıp yeniden dene.") from e
            except (httpx.TransportError, httpx.StreamError) as e:
                if olay.is_set():
                    raise Iptal() from None
                # Yalnız bağlantı hiç kurulamadıysa bir kez yeniden dene (oMLX yeniden başlıyor olabilir). Okuma zaman
                # aşımında yeniden deneme yok: tek model yuvasına ikinci yük bindirir.
                if deneme == 0 and isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
                    await asyncio.sleep(3)
                    continue
                raise LLMHatasi(f"oMLX bağlantısı koptu: {type(e).__name__}") from e
        self.son_kullanim = dict(kullanim, sure=round(time.monotonic() - t0, 2))
        liste = []
        for i in sorted(cagrilar):
            c = cagrilar[i]
            liste.append({"id": c["id"] or f"cagri_{int(time.time()*1000)}_{i}", "ad": c["ad"], "arguman": c["arguman"]})
        return {"icerik": "".join(icerik).strip(), "cagrilar": liste, "kullanim": self.son_kullanim, "bitis": bitis, "dusunce": {}}

    async def _bulut(self, s, *args):
        try:
            yanit = await self._bulut_iste(s, *args)
        except LLMHatasi as e:
            if not self.anahtar:  # denenen yeni anahtar, kayıtlı bağlantının durumunu değiştirmez
                saglayici.baglanti_yaz(s, e.kod)
            raise
        if not self.anahtar:
            saglayici.baglanti_yaz(s, "")
        return yanit

    async def _bulut_iste(self, s, olay, mesajlar, araclar, profil, max_tokens, akis, sicaklik, hassas):
        """Seçilen sağlayıcı. Yalnız yanıt başlamadan gelen geçici hatalar aynı modele yeniden sorulur."""
        mesajlar = [_gecmis_cagrilari(m) for m in mesajlar]
        basliklar = saglayici.basliklar(s, self.anahtar)
        if self.maske and s.disari:  # kullanılan anahtar, biçimi tanınmasa da konuşma içeriğinde gizlenir
            self.maske.bilinen = [k.removeprefix("Bearer ") for k in basliklar.values()]
        if self.maske:  # yalnız içerik: düşünme ve imza alanları değiştirilirse sağlayıcı reddeder
            mesajlar = [dict(m, content=self.maske.gizle(m["content"])) if m.get("content") else m for m in mesajlar]
        veri = dict(messages=mesajlar, max_tokens=max_tokens, stream=True, stream_options={"include_usage": True})
        if sicaklik is not None:
            veri["temperature"] = sicaklik
        if araclar:
            veri["tools"] = araclar
        govde = saglayici.govde(s, veri, profil)
        ayarlar = dict(base_url=s.adres, headers=basliklar, trust_env=False, follow_redirects=False,
                       timeout=httpx.Timeout(180, connect=10))
        beklemeler, ogrenilen = list(BEKLEME), 0
        while True:
            y = Akis()
            try:
                async with httpx.AsyncClient(**ayarlar) as istemci:
                    await self._bulut_akisi(istemci, s, olay, govde, y, akis, basliklar)
                break
            except LLMHatasi as e:
                yeni = uyum.uyarla(s, e.ham, govde) if e.kod in ("istek", "baglam") and not y.basladi and ogrenilen < OGRENME else None
                if yeni:  # istek işlenmeden reddedildi: sunucunun söylediği biçimde hemen yeniden sor
                    s, ogrenilen = self._ogren(yeni), ogrenilen + 1
                    govde = saglayici.govde(s, veri, profil)
                    continue
                if e.kod not in ("sinir", "sunucu", "ag") or y.basladi or not beklemeler:
                    raise
            except (httpx.TransportError, httpx.StreamError) as e:
                if y.basladi:
                    raise saglayici.akis_hatasi(s) from e
                if isinstance(e, httpx.ReadTimeout):  # istek işleniyor olabilir: yinelemek hem beklemeyi hem ücreti katlar
                    raise LLMHatasi(f"{s.baslik} zamanında yanıt vermedi.", "sunucu") from e
                if not beklemeler:
                    raise saglayici.ag_hatasi(s) from e
            await asyncio.sleep(beklemeler.pop(0))
        self.son_kullanim = y.kullanim
        return {"icerik": "".join(y.icerik).strip(), "cagrilar": y.cagrilar(), "kullanim": y.kullanim, "bitis": y.bitis,
                "dusunce": y.dusunce(s)}

    def _ogren(self, s):
        """Öğrenilen her şey bu görev boyunca geçerlidir. Kalıcı olan yalnız alan farklarıdır: tek iletiden okunan sayı sonraki görevleri kısıtlamasın."""
        izleme.olay("saglayici_uyum", saglayici=s.saglayici, uyum=",".join(s.uyum), cikti=s.cikti, baglam=s.baglam, dusunme=",".join(s.dusunme))
        self.secim = s
        kayitli = saglayici.secim()
        yeni = replace(kayitli, uyum=s.uyum, dusunme=s.dusunme)
        if not self.deneme and yeni != kayitli and (kayitli.saglayici, kayitli.model, kayitli.adres) == (s.saglayici, s.model, s.adres):
            try:
                saglayici.kaydet(yeni)
            except (OSError, ValueError):
                izleme.olay("saglayici_uyum_yazilamadi", "uyari")
        return s

    async def _bulut_akisi(self, istemci, s, olay, veri, y, akis, basliklar):
        tamam, bozuk = False, 0
        async with istemci.stream("POST", "chat/completions", json=veri) as r:
            if r.status_code != 200:
                await r.aread()
                raise saglayici.hata(s, r.status_code, saglayici.hata_metni(r.text, basliklar))
            tur, satirlar = r.headers.get("content-type", ""), r.aiter_lines()
            if "html" in tur:
                raise LLMHatasi(f"{s.baslik} adresi OpenAI uyumlu yanıt vermiyor, bir web sayfası açıyor. Adresi denetle.", "yok")
            if "application/json" in tur:  # akışı desteklemeyen sunucu yanıtı tek parça verir; bazıları akışı da böyle etiketler
                await r.aread()
                if not r.text.lstrip().startswith(("data:", ":", "event:")):
                    return self._tek_parca(s, r.text, y, akis, basliklar)
                satirlar = _satirlar(r.text)
            async for satir in satirlar:
                if olay.is_set():
                    raise Iptal()
                if not satir.startswith("data:"):
                    continue  # boş satır ve ": bekleyin" yorumları
                satir = satir[5:].strip()
                if satir == "[DONE]":
                    tamam = True
                    break
                try:
                    x = _parca(json.loads(satir))
                except (ValueError, RecursionError):
                    bozuk += 1
                    continue
                self._hata_mi(s, x, y, basliklar)
                y.ekle(x, akis)
        # Yarım kalan ya da bozuk satır içeren yanıttan araç çalıştırılmaz.
        if not (tamam or y.bitis) or bozuk or not y.gecerli():
            raise saglayici.akis_hatasi(s)
        y.olc()

    @staticmethod
    def _hata_mi(s, x, y, basliklar):
        """200 ile gelen yanıtın içindeki hata."""
        h = x.get("error")
        if h:
            kod = h.get("code") if isinstance(h, dict) and type(h.get("code")) is int else 500
            raise saglayici.akis_hatasi(s) if y.basladi else saglayici.hata(s, kod, saglayici.hata_metni(json.dumps({"error": h}), basliklar))

    def _tek_parca(self, s, ham, y, akis, basliklar):
        try:
            x = json.loads(ham)
            if isinstance(x, dict) and isinstance(x.get("choices"), list):
                x = {**x, "choices": [{"delta": c.get("message"), "finish_reason": c.get("finish_reason") or "stop"} for c in x["choices"][:1] if isinstance(c, dict)]}
            x = _parca(x)
        except (ValueError, RecursionError):
            raise saglayici.akis_hatasi(s) from None
        self._hata_mi(s, x, y, basliklar)
        y.ekle(x, akis)
        if not (y.bitis and y.gecerli()):
            raise saglayici.akis_hatasi(s)
        y.olc()

    def json_sor(self, sistem, soru, profil="hizli", max_tokens=400, iptal=None):
        """Kısa, yapılandırılmış yan sorular (çelişki kontrolü, iş akışı özeti...)."""
        y = self.sohbet([{"role": "system", "content": sistem}, {"role": "user", "content": soru}],
                        profil=profil, max_tokens=max_tokens, sicaklik=0, iptal=iptal, hassas=True, yedek=False)  # yan soru için 22 GB'lık model açılmaz
        izleme.model_olayi("yan", profil, y["kullanim"], self.secim.saglayici, self.secim.model, sure=y["kullanim"].get("sure"))
        t = y["icerik"]
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b < 0:
            raise LLMHatasi("JSON yok")
        d = json.loads(t[a:b + 1])
        return self.maske.ac(d) if self.maske else d
