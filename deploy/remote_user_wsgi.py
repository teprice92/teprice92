"""Wraps Elsewhere's WSGI app so the SSO user nginx passes (X-Remote-User) becomes REMOTE_USER,
exactly as Apache auth would set it. Only nginx can reach this container, and nginx always
overwrites the header, so it can't be forged from a browser."""
from wsgi import application as _app


def application(environ, start_response):
    user = environ.get("HTTP_X_REMOTE_USER", "").strip()
    if user:
        environ["REMOTE_USER"] = user
    return _app(environ, start_response)
