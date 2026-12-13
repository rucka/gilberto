import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

NAV = {"name": "browser_navigate", "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}}}}
CONTENT = {"name": "browser_get_markdown", "inputSchema": {"type": "object", "properties": {}}}
PAGE = "# Members Page\n\nOnly visible when logged in.\n"


class Stub:
    """Real HTTP MCP server on 127.0.0.1 (streamable-HTTP shape). `tools` -> tools/list; `results[name]` -> text or (text, isError); `delay` seconds before answering."""

    def __init__(self, tools=(NAV, CONTENT), results=None, delay=0, sse=False, session_id="sess-1", http_status=None):
        self.tools, self.delay, self.sse, self.sid, self.http_status = list(tools), delay, sse, session_id, http_status
        self.results = {"browser_navigate": "ok", "browser_get_markdown": PAGE, **(results or {})}
        self.requests = []
        stub = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                stub.requests.append((body, self.headers.get("Mcp-Session-Id")))
                if stub.delay:
                    import time

                    time.sleep(stub.delay)
                if stub.http_status:
                    self.send_response(stub.http_status)
                    self.end_headers()
                    return
                if "id" not in body:
                    self.send_response(202)
                    self.end_headers()
                    return
                m, p = body["method"], body.get("params") or {}
                if m == "initialize":
                    res = {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}}, "serverInfo": {"name": "stub"}}
                elif m == "tools/list":
                    res = {"tools": stub.tools}
                elif m == "tools/call":
                    out = stub.results.get(p["name"], ("no such tool", True))
                    if isinstance(out, dict):  # structuredContent-only result
                        res = {"content": [{"type": "text", "text": "ok"}], "isError": False, "structuredContent": out}
                    else:
                        text, err = out if isinstance(out, tuple) else (out, False)
                        res = {"content": [{"type": "text", "text": text}], "isError": err}
                else:
                    res = {}
                msg = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": res})
                if stub.sse:
                    data, ctype = f"event: message\ndata: {msg}\n\n", "text/event-stream"
                else:
                    data, ctype = msg, "application/json"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                if m == "initialize":
                    self.send_header("Mcp-Session-Id", stub.sid)
                self.send_header("Content-Length", str(len(data.encode())))
                self.end_headers()
                self.wfile.write(data.encode())

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}/mcp"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()

    @property
    def methods(self):
        return [b["method"] for b, _ in self.requests]

    @property
    def calls(self):
        return [(b["params"]["name"], b["params"]["arguments"]) for b, _ in self.requests if b["method"] == "tools/call"]
