#!/usr/bin/env python3
"""
Local preview server: serves the static files and the API on one port.

    python3 dev_server.py            # http://localhost:8080
    python3 dev_server.py 9000       # another port

Production should use Apache (see README.md); this is only for trying it out.
"""
import mimetypes
import os
import sys
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "api"))
from wsgi import application as api_app  # noqa: E402

BLOCKED = ("data", "config", "tests")


def app(environ, start_response):
    path = environ.get("PATH_INFO", "/")
    if path.startswith("/api/ooo.cgi") or path.rstrip("/") == "/api":
        return api_app(environ, start_response)
    rel = os.path.normpath(path.lstrip("/")) if path != "/" else "index.html"
    if rel.startswith("..") or rel.split(os.sep)[0] in BLOCKED or rel.endswith(".py"):
        start_response("404 Not Found", [("Content-Type", "text/plain")])
        return [b"Not found"]
    full = os.path.join(ROOT, rel)
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    if not os.path.isfile(full):
        start_response("404 Not Found", [("Content-Type", "text/plain")])
        return [b"Not found"]
    ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
        ctype += "; charset=utf-8"
    with open(full, "rb") as fh:
        data = fh.read()
    start_response("200 OK", [("Content-Type", ctype), ("Content-Length", str(len(data))),
                              ("Cache-Control", "no-cache")])
    return [data]


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        if "--verbose" in sys.argv:
            super().log_message(*args)


if __name__ == "__main__":
    port = int(next((a for a in sys.argv[1:] if a.isdigit()), 8080))
    print(f"OOO Calendar running at http://localhost:{port}  (Ctrl+C to stop)")
    make_server("", port, app, handler_class=QuietHandler).serve_forever()
