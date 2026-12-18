"""Local-only HTTP server. No external services or JavaScript dependencies."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .store import Store

STATIC = Path(__file__).with_name("static")
MAX_BODY = 32 * 1024 * 1024

def handler_for(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            # Request paths may contain personal data.
            pass

        def reply(self, status, body, content_type="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def trusted(self):
            host = self.headers.get("Host", "")
            port = self.server.server_port
            allowed = {f"localhost:{port}", f"127.0.0.1:{port}"}
            if port == 80:
                allowed.update(("localhost", "127.0.0.1"))
            if host not in allowed:
                return False
            origin = self.headers.get("Origin")
            return not origin or origin in {f"http://{h}" for h in allowed}

        def do_GET(self):
            if not self.trusted():
                return self.reply(403, {"error": "Untrusted host or origin"})
            url = urlsplit(self.path)
            try:
                if url.path == "/api/state":
                    return self.reply(200, store.export())
                if url.path == "/api/backup":
                    return self.reply(200, store.export())
                if url.path == "/api/records":
                    q = parse_qs(url.query)
                    return self.reply(200, store.list(q.get("collection", [""])[0], q.get("from", [None])[0], q.get("to", [None])[0]))
                files = {"/": ("index.html", "text/html; charset=utf-8"),
                         "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                         "/style.css": ("style.css", "text/css; charset=utf-8")}
                if url.path in files:
                    filename, mime = files[url.path]
                    return self.reply(200, (STATIC / filename).read_bytes(), mime)
                return self.reply(404, {"error": "Not found"})
            except (ValueError, OSError) as exc:
                return self.reply(400, {"error": str(exc)})

        def do_POST(self):
            if not self.trusted():
                return self.reply(403, {"error": "Untrusted host or origin"})
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "Expected application/json"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    return self.reply(413, {"error": "Invalid request size"})
                body = json.loads(self.rfile.read(length))
                path = urlsplit(self.path).path
                if path == "/api/record":
                    result = store.put(body["collection"], body["record"], create=bool(body.get("create", False)))
                elif path == "/api/import":
                    result = store.import_backup(body)
                elif path == "/api/preferences":
                    result = store.preferences(body)
                elif path == "/api/custom-fields":
                    result = store.set_custom_fields(body["recordType"], body["recordId"], body["values"])
                else:
                    return self.reply(404, {"error": "Not found"})
                return self.reply(200, result)
            except (ValueError, TypeError, KeyError, UnicodeError) as exc:
                return self.reply(400, {"error": str(exc)})
    return Handler

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="activity-tracker.sqlite3")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(Store(args.db)))
    print(f"Activity Tracker at http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
