"""oMLX (OpenAI uyumlu) istemcisi: akış, araç çağrıları, profil (hızlı/genel/derin), iptal."""
import json, socket, threading, time
import httpx
from . import ayar

PROFILLER = ("hizli", "genel", "derin")


class Iptal(Exception):
    pass


class LLMHatasi(Exception):
    pass


class LLM:
    def __init__(self, base=None):
        self.base = base or ayar.OMLX
        self.iptal = threading.Event()
        self._c = httpx.Client(
            base_url=self.base, timeout=httpx.Timeout(600, connect=5),
            headers={"Authorization": "Bearer " + ayar.anahtar()}, trust_env=False,
        )
        self.son_kullanim = {}

    def sohbet(self, mesajlar, araclar=None, profil="genel", max_tokens=4096, akis=None, sicaklik=None, iptal=None):
        """Bir model çağrısı. Dönüş: dict(icerik, cagrilar=[{id,ad,arguman(str)}], kullanim, bitis).
        `akis(parca)` görünür metin parçalarını alır. `iptal` (threading.Event) kurulunca akış hemen kapatılır;
        sunucu hiç veri göndermiyorken (kuyruk, uzun ön doldurma) bile."""
        olay = iptal or self.iptal
        veri = dict(
            model=f"{ayar.MODEL}:{profil}", messages=mesajlar, max_tokens=max_tokens, stream=True,
            stream_options={"include_usage": True},
        )
        if sicaklik is not None:
            veri["temperature"] = sicaklik
        if araclar:
            veri["tools"] = araclar
        t0 = time.monotonic()
        for deneme in range(2):
            icerik, cagrilar, kullanim, bitis, tamam, bozuk = [], {}, {}, None, False, 0
            if olay.is_set():
                raise Iptal()
            try:
                with self._c.stream("POST", "/chat/completions", json=veri) as r:
                    bitti = threading.Event()

                    def bekci():
                        while not bitti.is_set():
                            if olay.wait(0.2):
                                # Başka iş parçacığında bekleyen recv, close() ile uyanmaz (macOS): soketi kes.
                                try:
                                    ns = r.extensions.get("network_stream")
                                    sk = ns.get_extra_info("socket") if ns is not None else None
                                    if sk is not None:
                                        sk.shutdown(socket.SHUT_RDWR)
                                except Exception:
                                    pass
                                try:
                                    r.close()
                                except Exception:
                                    pass
                                return
                    threading.Thread(target=bekci, daemon=True).start()
                    try:
                        if r.status_code != 200:
                            r.read()
                            raise LLMHatasi(f"oMLX {r.status_code}: {r.text[:300]}")
                        for satir in r.iter_lines():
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
                    finally:
                        bitti.set()
                if olay.is_set():
                    raise Iptal()
                if not tamam and bitis is None:
                    raise LLMHatasi("model yanıtı yarıda kesildi (akış bitiş işareti gelmedi)")
                break
            except (httpx.TransportError, httpx.StreamError) as e:
                if olay.is_set():
                    raise Iptal() from None
                # Yalnız bağlantı hiç kurulamadıysa bir kez yeniden dene (oMLX yeniden başlıyor olabilir). Okuma zaman
                # aşımında yeniden deneme yok: tek model yuvasına ikinci yük bindirir.
                if deneme == 0 and isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
                    time.sleep(3)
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
                        profil=profil, max_tokens=max_tokens, sicaklik=0)
        t = y["icerik"]
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b < 0:
            raise LLMHatasi("JSON yok")
        return json.loads(t[a:b + 1])
