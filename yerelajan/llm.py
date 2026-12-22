"""oMLX (OpenAI uyumlu) istemcisi: akış, araç çağrıları, profil (hızlı/genel/derin), iptal."""
import json, threading, time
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

    def sohbet(self, mesajlar, araclar=None, profil="genel", max_tokens=4096, akis=None, sicaklik=None):
        """Bir model çağrısı. Dönüş: dict(icerik, cagrilar=[{id,ad,arguman(str)}], kullanim, bitis).
        `akis(parca)` görünür metin parçalarını alır."""
        veri = dict(
            model=f"{ayar.MODEL}:{profil}", messages=mesajlar, max_tokens=max_tokens, stream=True,
            stream_options={"include_usage": True},
        )
        if sicaklik is not None:
            veri["temperature"] = sicaklik
        if araclar:
            veri["tools"] = araclar
        icerik, cagrilar, kullanim, bitis = [], {}, {}, None
        t0 = time.monotonic()
        self.iptal.clear()
        for deneme in range(2):
            try:
                with self._c.stream("POST", "/chat/completions", json=veri) as r:
                    if r.status_code != 200:
                        r.read()
                        raise LLMHatasi(f"oMLX {r.status_code}: {r.text[:300]}")
                    for satir in r.iter_lines():
                        if self.iptal.is_set():
                            raise Iptal()
                        if not satir.startswith("data:"):
                            continue
                        satir = satir[5:].strip()
                        if satir == "[DONE]":
                            break
                        x = json.loads(satir)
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
                break
            except (httpx.TransportError, httpx.RemoteProtocolError) as e:
                # Hiçbir parça gelmeden düşen bağlantıyı bir kez yeniden dene (oMLX yeniden başlıyor olabilir).
                if deneme == 0 and not icerik and not cagrilar:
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
