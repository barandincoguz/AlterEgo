"""OpenAI uyumlu sahte sağlayıcı (127.0.0.1). Her POST sıradaki senaryoyu alır; son senaryo yinelenir."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def parca(delta=None, bitis=None, **ek):
    return {"choices": [{"index": 0, "delta": delta or {}, "finish_reason": bitis}], **ek}


def metin(*parcalar, kullanim=None):
    return dict(olaylar=[parca({"content": p}) for p in parcalar] + [parca(bitis="stop"), {"choices": [], "usage": kullanim or {
        "prompt_tokens": 100, "completion_tokens": 10}}, "[DONE]"])


def cagri(ad, arguman, kimlik="c1", once=(), **ek):
    return dict(olaylar=[*once, parca({"tool_calls": [{"index": 0, "id": kimlik, "type": "function",
                                                       "function": {"name": ad, "arguments": ""}, **ek}]}),
                         parca({"tool_calls": [{"index": 0, "function": {"arguments": json.dumps(arguman, ensure_ascii=False)}}]}),
                         parca(bitis="tool_calls"), "[DONE]"])


class Sahte:
    """senaryo: dict(durum=200, olaylar=[dict | "[DONE]" | ham satır], basliklar={}, govde=str) ya da (gövde)->senaryo."""

    def __init__(self, *senaryolar, get=None):
        self.senaryolar, self.gelen, self.get, self.kilit = list(senaryolar), [], get or {}, threading.Lock()
        dis = self

        class H(BaseHTTPRequestHandler):
            def _yaz(self, durum, govde, basliklar=()):
                self.send_response(durum)
                for k, v in dict(basliklar).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(govde.encode())

            def do_GET(self):
                with dis.kilit:
                    dis.gelen.append(dict(yol=self.path, basliklar=dict(self.headers), govde=None))
                x = dis.get.get(self.path)
                x = x(dict(self.headers)) if callable(x) else x  # (durum, gövde) ya da gövde; metin gövde HTML sayılır
                durum, x = x if isinstance(x, tuple) else (404 if x is None else 200, x)
                self._yaz(durum, x if isinstance(x, str) else json.dumps(x), {"content-type": "text/html" if isinstance(x, str) else "application/json"})

            def do_POST(self):
                g = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
                with dis.kilit:
                    sira = sum(x["govde"] is not None for x in dis.gelen)
                    dis.gelen.append(dict(yol=self.path, basliklar=dict(self.headers), govde=g))
                s = dis.senaryolar[min(sira, len(dis.senaryolar) - 1)]
                s = s(g) if callable(s) else s
                if "olaylar" not in s:
                    return self._yaz(s["durum"], s.get("govde", "{}"), s.get("basliklar", {}))
                self._yaz(200, "", {"content-type": "text/event-stream"})
                try:
                    for o in s["olaylar"]:
                        satir = o if isinstance(o, str) and o.startswith(":") else "data: " + (o if isinstance(o, str) else json.dumps(o, ensure_ascii=False))
                        self.wfile.write((satir + "\n\n").encode())
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *a):
                pass
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.adres = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"
        threading.Thread(target=self.srv.serve_forever, args=(.02,), daemon=True).start()

    @property
    def istekler(self):
        with self.kilit:
            return [x["govde"] for x in self.gelen if x["govde"] is not None]

    def kapat(self):
        self.srv.shutdown()
        self.srv.server_close()
