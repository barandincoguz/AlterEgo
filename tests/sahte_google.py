"""Sahte Google Workspace MCP sunucusu (yalnız testler): Gmail ve Takvim araçlarını taklit eder, çağrıları kaydeder.
Gerçek hesaba dokunulmaz; sentetik veri."""
import json, threading, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ARACLAR = {
    "gmail": [
        {"name": "search_threads", "description": "Search Gmail threads with a Gmail query.",
         "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": "get_thread", "description": "Get a thread by id.",
         "inputSchema": {"type": "object", "properties": {"thread_id": {"type": "string"}}, "required": ["thread_id"]}},
        {"name": "create_draft", "description": "Create an email draft.",
         "inputSchema": {"type": "object", "properties": {"to": {"type": "array", "items": {"type": "string"}},
                         "subject": {"type": "string"}, "body": {"type": "string"}}, "required": ["to", "subject", "body"]}},
        {"name": "list_drafts", "description": "List drafts.", "inputSchema": {"type": "object", "properties": {}}},
        {"name": "send_message", "description": "Send an email or an existing draft (draft_id).",
         "inputSchema": {"type": "object", "properties": {"draft_id": {"type": "string"}, "to": {"type": "array", "items": {"type": "string"}},
                         "subject": {"type": "string"}, "body": {"type": "string"}}}},
    ],
    "takvim": [
        {"name": "list_events", "description": "List calendar events between time_min and time_max (RFC3339).",
         "inputSchema": {"type": "object", "properties": {"time_min": {"type": "string"}, "time_max": {"type": "string"}}}},
        {"name": "create_event", "description": "Create a calendar event on the primary calendar.",
         "inputSchema": {"type": "object", "properties": {"summary": {"type": "string"}, "start_time": {"type": "string"},
                         "end_time": {"type": "string"}, "attendees": {"type": "array", "items": {"type": "string"}},
                         "description": {"type": "string"}}, "required": ["summary", "start_time", "end_time"]}},
        {"name": "delete_event", "description": "Delete an event.",
         "inputSchema": {"type": "object", "properties": {"event_id": {"type": "string"}}, "required": ["event_id"]}},
    ],
}


class Sunucu:
    def __init__(self):
        self.cagrilar = []
        self.taslaklar = {}
        sahip = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                urun = self.path.strip("/").split("/")[0]
                d = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
                if self.headers.get("Authorization") != "Bearer test-token":
                    return self._yaz(401, {"error": "unauthorized"})
                if "id" not in d:
                    self.send_response(202)
                    self.end_headers()
                    return
                m = d["method"]
                if m == "initialize":
                    r = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "sahte-" + urun}}
                elif m == "tools/list":
                    r = {"tools": ARACLAR.get(urun, [])}
                elif m == "tools/call":
                    r = sahip.cagir(urun, d["params"]["name"], d["params"].get("arguments", {}))
                else:
                    return self._yaz(200, {"jsonrpc": "2.0", "id": d["id"], "error": {"code": -32601, "message": "yok"}})
                self._yaz(200, {"jsonrpc": "2.0", "id": d["id"], "result": r}, oturum=True)

            def _yaz(self, kod, govde, oturum=False):
                b = json.dumps(govde).encode()
                self.send_response(kod)
                self.send_header("Content-Type", "application/json")
                if oturum:
                    self.send_header("Mcp-Session-Id", "s1")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def cagir(self, urun, ad, args):
        self.cagrilar.append((urun, ad, args))
        if ad == "create_draft":
            i = "d-" + uuid.uuid4().hex[:6]
            self.taslaklar[i] = args
            sonuc = {"draft_id": i, "status": "created"}
        elif ad == "list_drafts":
            sonuc = {"drafts": [{"draft_id": k, **v} for k, v in self.taslaklar.items()]}
        elif ad == "send_message":
            sonuc = {"message_id": "m-1", "status": "sent"}
        elif ad == "search_threads":
            sonuc = {"threads": [{"thread_id": "t-1", "from": "Deniz <deniz@example.com>", "subject": "Bütçe taslağı",
                                  "snippet": "Ekteki bütçe taslağına cumaya kadar bakabilir misin?"}]}
        elif ad == "get_thread":
            sonuc = {"thread_id": "t-1", "messages": [{"from": "deniz@example.com", "body": "Ekteki bütçe taslağına cumaya kadar bakabilir misin?"}]}
        elif ad == "create_event":
            sonuc = {"event_id": "e-" + uuid.uuid4().hex[:6], "status": "confirmed", **args}
        elif ad == "list_events":
            sonuc = {"events": [{"event_id": "e-0", "summary": "Haftalık plan", "start": "2026-12-23T09:00:00+03:00"}]}
        else:
            sonuc = {"status": "ok"}
        return {"content": [{"type": "text", "text": json.dumps(sonuc, ensure_ascii=False)}], "isError": False}

    def adlar(self):
        return [c[1] for c in self.cagrilar]

    def ayar(self):
        return {"google": {"test_token": "test-token", "sadece": True,
                           "uclar": {"gmail": f"http://127.0.0.1:{self.port}/gmail", "takvim": f"http://127.0.0.1:{self.port}/takvim"}}}
