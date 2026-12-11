"""Local editor for the personal dashboard.

The MCP server process (started by Claude Desktop) also serves the dashboard on 127.0.0.1, so nothing has to be
started by hand: while Claude Desktop is open, http://127.0.0.1:8765/ shows the dashboard with an editable status
and comment. Saving goes through the same function as update_vacancy.

Protection against other web pages talking to this port: the server listens on the loopback address only, the Host
header must be the loopback name (blocks DNS rebinding), an Origin header must match it, the POST must be JSON
(a cross-origin page cannot send that without a CORS preflight, and no CORS headers are ever sent) and carry the
one-time token that is embedded in the page the server itself delivers.
"""
import hmac
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY = 20_000


def _handler(page_fn, update_fn, token, port):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "dashboard-edit"

        def log_message(self, *args):  # stdout/stderr belong to the MCP transport, stay quiet
            pass

        def _send(self, code, body, ctype="text/html; charset=utf-8"):
            raw = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

        def _host_ok(self):
            return self.headers.get("Host", "") in allowed_hosts

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, "forbidden", "text/plain")
            if self.path.split("?")[0] in ("/", "/index.html"):
                return self._send(200, page_fn())
            self._send(404, "not found", "text/plain")

        def do_POST(self):
            if self.path != "/api/update" or not self._host_ok():
                return self._json(403, {"ok": False, "msg": "forbidden"})
            origin = self.headers.get("Origin")
            if origin and origin.replace("http://", "", 1) not in allowed_hosts:
                return self._json(403, {"ok": False, "msg": "bad origin"})
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                return self._json(415, {"ok": False, "msg": "JSON expected"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= MAX_BODY:
                    raise ValueError
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                key, status, conclusion = body["key"], body.get("status", ""), body.get("conclusion", "")
                tok = str(body.get("token", ""))
                if not (isinstance(key, list) and len(key) == 3 and all(isinstance(x, str) for x in key)
                        and isinstance(status, str) and isinstance(conclusion, str)):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"ok": False, "msg": "bad request"})
            if not hmac.compare_digest(tok, token):
                return self._json(403, {"ok": False, "msg": "bad token"})
            ok, msg = update_fn(key, status, conclusion)
            self._json(200 if ok else 409, {"ok": ok, "msg": msg})

    return Handler


def start(page_fn, update_fn, token, port=PORT):
    """Serve in a daemon thread. Returns the URL, or None if the port is taken (another MCP process serves it)."""
    try:
        srv = ThreadingHTTPServer((HOST, port), _handler(page_fn, update_fn, token, port))
    except OSError as e:
        print(f"dashboard editor not started: {e}", file=sys.stderr)
        return None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://{HOST}:{port}/"
