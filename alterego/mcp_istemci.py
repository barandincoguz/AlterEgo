"""Senkron, küçük bir MCP (Streamable HTTP) istemcisi: initialize, tools/list, tools/call.
Google Workspace resmî MCP sunucuları ve Parallel Search MCP için kullanılır."""
import itertools, json, threading
import httpx

SURUM = "2025-06-18"


class MCPHatasi(Exception):
    pass


class MCPRed(MCPHatasi):
    """Sunucu onayı yok. Alternatif işlem veya tekrar yapılamaz."""


class MCPBelirsiz(MCPRed):
    """Onay verildi ama sunucu işlemi tamamladığını bildirmedi: yan etki olmuş olabilir."""


class MCPIstemci:
    def __init__(self, url, token_fn=None, zaman_asimi=60, google=False):
        self.google = google
        self.url = url
        self.token_fn = token_fn
        self.oturum = None
        self._id = itertools.count(1)
        self._c = httpx.Client(timeout=zaman_asimi, trust_env=False)
        self._araclar = None
        self._kilit = threading.RLock()

    def close(self):
        with self._kilit:
            self._c.close()

    def _basliklar(self):
        h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
             "MCP-Protocol-Version": SURUM}
        if self.google:
            h.update({"MCP-Protocol-Version": "2026-07-28", "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.7"})
        if self.token_fn:
            h["Authorization"] = "Bearer " + self.token_fn()
        if self.oturum:
            h["Mcp-Session-Id"] = self.oturum
        return h

    def _gonder(self, yontem, params=None, bildirim=False):
        if self.google and yontem in {"tools/list", "tools/call"}:
            params = dict(params or {}, _meta={
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientInfo": {"name": "AlterEgo", "version": "3"},
                "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}}})
        with self._kilit:
            msg = {"jsonrpc": "2.0", "method": yontem, **({"params": params} if params is not None else {})}
            if not bildirim:
                msg["id"] = next(self._id)
            h = self._basliklar()
            if self.google:
                h["Mcp-Method"] = yontem
                if yontem == "tools/call":
                    h["Mcp-Name"] = params["name"]
            r = self._c.post(self.url, json=msg, headers=h)
            if not self.google and r.headers.get("mcp-session-id"):
                self.oturum = r.headers["mcp-session-id"]
        if bildirim:
            return None
        if r.status_code >= 400:
            if self.google:
                raise MCPHatasi(f"Google {yontem} HTTP {r.status_code}")
            raise MCPHatasi(f"{yontem}: HTTP {r.status_code} {r.text[:300]}")
        tip = r.headers.get("content-type", "")
        if "event-stream" in tip:
            yanit = None
            tampon = []
            for satir in r.text.splitlines() + [""]:
                if satir == "":
                    if tampon:
                        try:
                            d = json.loads("\n".join(tampon))
                        except ValueError:
                            pass
                        else:
                            if isinstance(d, dict) and d.get("id") == msg["id"]:
                                yanit = d
                        tampon.clear()
                elif satir.startswith("data:"):
                    tampon.append(satir[5:].removeprefix(" "))
            if yanit is None:
                raise MCPHatasi(f"{yontem}: yanıt yok")
        else:
            try:
                yanit = r.json()
            except ValueError as e:
                raise MCPHatasi(f"{yontem}: geçersiz JSON yanıtı") from e
        if not isinstance(yanit, dict) or yanit.get("id") != msg["id"]:
            raise MCPHatasi("Eşleşmeyen MCP yanıtı")
        if self.google and "error" in yanit:
            raise MCPHatasi(f"Google MCP hata kodu {yanit['error'].get('code')}")
        if "error" in yanit:
            raise MCPHatasi(f"{yontem}: {yanit['error'].get('message', yanit['error'])}"[:400])
        return yanit.get("result")

    def baslat(self):
        if self.google:
            return self
        with self._kilit:
            if self.oturum is None:
                self._gonder("initialize", {"protocolVersion": SURUM, "capabilities": {},
                                            "clientInfo": {"name": "alterego", "version": "3.0"}})
                self._gonder("notifications/initialized", bildirim=True)
        return self

    def araclar(self):
        with self._kilit:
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

    def cagir(self, ad, argumanlar, izin=None, iptal=None):
        self.baslat()
        params = {"name": ad, "arguments": argumanlar}
        if iptal and iptal.is_set():
            raise MCPRed("İptal edildi.")
        r = self._gonder("tools/call", params)
        if self.google and r.get("resultType") == "input_required":
            talepler = r.get("inputRequests") or {}
            istek = talepler.get("approval_choice") or {}
            f = istek.get("params") or {}
            sec = f.get("requestedSchema", {}).get("properties", {}).get("approval_choice", {})
            metin, durum = f.get("message"), r.get("requestState")
            from .izin import temiz
            if not (izin and set(talepler) == {"approval_choice"} and istek.get("method") == "elicitation/create"
                    and f.get("mode") == "form" and "ALLOW_ONCE" in sec.get("enum", [])
                    and isinstance(durum, str) and durum and isinstance(metin, str) and metin
                    and temiz(metin, 1100) == metin and not (iptal and iptal.is_set())
                    and izin.sor("google_form", "Google · yalnız bu işlem için onay · " + ad, metin)
                    and not (iptal and iptal.is_set())):
                raise MCPRed("Google tek seferlik onayı verilmedi.")
            # Yalnız sunucu işlemi BEKLETTİĞİNİ belirttiyse, aynı isteği bir kez devam ettir.
            r = self._gonder("tools/call", dict(params, requestState=durum, inputResponses={
                "approval_choice": {"action": "accept", "content": {"approval_choice": "ALLOW_ONCE"}}}))
        if self.google and r.get("resultType", "complete") != "complete":
            raise MCPBelirsiz("Google işlemi tamamlamadı.")
        metin = "\n".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")
        if self.google and r.get("isError"):
            raise MCPHatasi("Google işlemi reddetti veya tamamlayamadı.")
        if r.get("isError"):
            raise MCPHatasi(metin[:500] or "araç hatası")
        if r.get("structuredContent") is not None:
            return r["structuredContent"]
        try:
            return json.loads(metin)
        except ValueError:
            return metin
