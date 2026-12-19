"""Tiny dev server: serves this folder and proxies /api/* to the PayLink API (default http://localhost:8000).
Usage:  python3 serve.py [port] [api_base]      e.g.  python3 serve.py 3000 http://localhost:8000
"""

import http.server
import sys
import urllib.error
import urllib.request

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
API = (sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8000").rstrip("/")


class Handler(http.server.SimpleHTTPRequestHandler):
    def _proxy(self):
        body = None
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            body = self.rfile.read(n)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in {"host", "connection", "accept-encoding"}}
        req = urllib.request.Request(API + self.path, data=body, method=self.command, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError as e:
            resp = e
        except Exception as e:
            self.send_response(502)
            self.end_headers()
            self.wfile.write(str(e).encode())
            return
        data = resp.read()
        self.send_response(resp.status if hasattr(resp, "status") else resp.code)
        for k, v in resp.headers.items():
            if k.lower() not in {"transfer-encoding", "connection", "content-length"}:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._proxy() if (self.path.startswith("/api/") or self.path.split("?")[0] in {"/docs", "/redoc", "/openapi.json", "/health", "/ready"}) else super().do_GET()

    def do_POST(self):
        self._proxy()

    def do_PUT(self):
        self._proxy()

    def do_PATCH(self):
        self._proxy()


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("", PORT), Handler).serve_forever()
