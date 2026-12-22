"""Senkron, küçük bir MCP (Streamable HTTP) istemcisi: initialize, tools/list, tools/call.
Google Workspace resmî MCP sunucuları ve Parallel Search MCP için kullanılır."""
import itertools, json
import httpx

SURUM = "2025-06-18"


class MCPHatasi(Exception):
    pass


class MCPIstemci:
    def __init__(self, url, token_fn=None, zaman_asimi=60):
        self.url = url
        self.token_fn = token_fn
        self.oturum = None
        self._id = itertools.count(1)
        self._c = httpx.Client(timeout=zaman_asimi, trust_env=False)
        self._araclar = None

    def _basliklar(self):
        h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
             "MCP-Protocol-Version": SURUM}
        if self.token_fn:
            h["Authorization"] = "Bearer " + self.token_fn()
        if self.oturum:
            h["Mcp-Session-Id"] = self.oturum
        return h

    def _gonder(self, yontem, params=None, bildirim=False):
        msg = {"jsonrpc": "2.0", "method": yontem, **({"params": params} if params is not None else {})}
        if not bildirim:
            msg["id"] = next(self._id)
        r = self._c.post(self.url, json=msg, headers=self._basliklar())
        if r.headers.get("mcp-session-id"):
            self.oturum = r.headers["mcp-session-id"]
        if bildirim:
            return None
        if r.status_code >= 400:
            raise MCPHatasi(f"{yontem}: HTTP {r.status_code} {r.text[:300]}")
        tip = r.headers.get("content-type", "")
        if "event-stream" in tip:
            yanit = None
            for satir in r.text.splitlines():
                if satir.startswith("data:"):
                    try:
                        d = json.loads(satir[5:].strip())
                    except ValueError:
                        continue
                    if d.get("id") == msg["id"]:
                        yanit = d
            if yanit is None:
                raise MCPHatasi(f"{yontem}: yanıt yok")
        else:
            yanit = r.json()
        if "error" in yanit:
            raise MCPHatasi(f"{yontem}: {yanit['error'].get('message', yanit['error'])}"[:400])
        return yanit.get("result")

    def baslat(self):
        if self.oturum is None:
            self._gonder("initialize", {"protocolVersion": SURUM, "capabilities": {},
                                        "clientInfo": {"name": "yerelajan", "version": "3.0"}})
            self._gonder("notifications/initialized", bildirim=True)
        return self

    def araclar(self):
        if self._araclar is None:
            self.baslat()
            out, imlec = [], None
            while True:
                r = self._gonder("tools/list", {"cursor": imlec} if imlec else {})
                out += r.get("tools", [])
                imlec = r.get("nextCursor")
                if not imlec:
                    break
            self._araclar = out
        return self._araclar

    def cagir(self, ad, argumanlar):
        self.baslat()
        r = self._gonder("tools/call", {"name": ad, "arguments": argumanlar})
        metin = "\n".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")
        if r.get("isError"):
            raise MCPHatasi(metin[:500] or "araç hatası")
        if r.get("structuredContent") is not None:
            return r["structuredContent"]
        try:
            return json.loads(metin)
        except ValueError:
            return metin
