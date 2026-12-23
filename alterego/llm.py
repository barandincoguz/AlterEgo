"""oMLX (OpenAI uyumlu) istemcisi: akış, araç çağrıları, profil (hızlı/genel/derin), iptal."""
import asyncio, json, re, threading, time
import httpx
from . import ayar, izleme

PROFILLER = ("hizli", "genel", "derin")


class Iptal(Exception):
    pass


BELLEK_REDDI = re.compile(r"memory guard|prefill_memory", re.I)


class LLMHatasi(Exception):
    pass


class LLM:
    def __init__(self, base=None):
        self.base = ayar.yerel_url(base or ayar.OMLX)
        self.iptal = threading.Event()
        self._istemci = dict(
            base_url=self.base, timeout=httpx.Timeout(600, connect=5),
            headers={"Authorization": "Bearer " + ayar.anahtar()}, trust_env=False,
        )
        self.son_kullanim = {}

    def sohbet(self, mesajlar, araclar=None, profil="genel", max_tokens=4096, akis=None, sicaklik=None, iptal=None, hassas=False):
        """Bir model çağrısı. Dönüş: dict(icerik, cagrilar=[{id,ad,arguman(str)}], kullanim, bitis).
        `akis(parca)` görünür metin parçalarını alır. `iptal` (threading.Event) kurulunca akış hemen kapatılır;
        sunucu hiç veri göndermiyorken (kuyruk, uzun ön doldurma) bile."""
        olay = iptal or self.iptal
        if olay.is_set():
            raise Iptal()
        with izleme.span(f"chat {profil}", tur="istemci", **izleme.chat_alani(profil)) as s:
            y = asyncio.run(self._istek(olay, mesajlar, araclar, profil, max_tokens, akis, sicaklik, hassas))
            izleme.model_niteligi(s, y["kullanim"], y["bitis"])
            return y

    async def _istek(self, olay, *args):
        # Başlık beklerken de akışı okurken de aynı döngüde iptal et. Başka iş parçacığından
        # soketi kapatmak macOS'ta bekleyen recv çağrısını her zaman uyandırmıyor.
        gorev = asyncio.current_task()

        async def bekci():
            while not olay.is_set():
                await asyncio.sleep(0.05)
            gorev.cancel()

        kontrol = asyncio.create_task(bekci())
        try:
            async with httpx.AsyncClient(**self._istemci) as istemci:
                return await self._akis(istemci, olay, *args)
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
                        raise LLMHatasi(f"oMLX {r.status_code}: {r.text[:300]}")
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
                                rec = cagrilar.setdefault(it.get("index", 0), {"id": "", "ad": "", "arguman": ""})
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
        return {"icerik": "".join(icerik).strip(), "cagrilar": liste, "kullanim": self.son_kullanim, "bitis": bitis}

    def json_sor(self, sistem, soru, profil="hizli", max_tokens=400):
        """Kısa, yapılandırılmış yan sorular (çelişki kontrolü, iş akışı özeti...)."""
        y = self.sohbet([{"role": "system", "content": sistem}, {"role": "user", "content": soru}],
                        profil=profil, max_tokens=max_tokens, sicaklik=0, hassas=True)
        izleme.model_olayi("yan", profil, y["kullanim"], sure=y["kullanim"].get("sure"))
        t = y["icerik"]
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b < 0:
            raise LLMHatasi("JSON yok")
        return json.loads(t[a:b + 1])
