"""WSGI entry point (mod_wsgi, gunicorn, waitress...). Optional; CGI works out of the box."""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ooo_core import STATUS_TEXT, handle  # noqa: E402


def application(environ, start_response):
    query = urllib.parse.parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    body = environ["wsgi.input"].read(min(length, 1_000_000)) if length > 0 else b""
    headers = {k[5:].replace("_", "-").lower(): v for k, v in environ.items() if k.startswith("HTTP_")}
    env = {"REMOTE_USER": environ.get("REMOTE_USER", "")}
    status, out_headers, payload = handle(environ.get("REQUEST_METHOD", "GET"), query, body, headers, env)
    start_response(f"{status} {STATUS_TEXT.get(status, '')}", out_headers + [("Content-Length", str(len(payload)))])
    return [payload]
