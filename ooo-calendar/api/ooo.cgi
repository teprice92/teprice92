#!/usr/bin/env python3
"""Apache CGI entry point for the OOO Calendar API. See README.md."""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ooo_core import STATUS_TEXT, handle  # noqa: E402


def main():
    env = os.environ
    query = urllib.parse.parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True)
    try:
        length = int(env.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    body = sys.stdin.buffer.read(min(length, 1_000_000)) if length > 0 else b""
    headers = {k[5:].replace("_", "-").lower(): v for k, v in env.items() if k.startswith("HTTP_")}
    status, out_headers, payload = handle(env.get("REQUEST_METHOD", "GET"), query, body, headers, dict(env))
    out = sys.stdout.buffer
    out.write(f"Status: {status} {STATUS_TEXT.get(status, '')}\r\n".encode())
    for k, v in out_headers:
        out.write(f"{k}: {v}\r\n".encode("utf-8"))
    out.write(f"Content-Length: {len(payload)}\r\n\r\n".encode())
    out.write(payload)
    out.flush()


if __name__ == "__main__":
    main()
