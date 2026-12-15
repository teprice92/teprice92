"""FastAPI application: REST API under /api, the web UI at /."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import router
from .db import init_engine
from .settings import get_settings

STATIC = Path(__file__).resolve().parent / "static"
log = logging.getLogger("contrail")

API_DESCRIPTION = """
Contrail's REST API: everything the web UI does, plus hooks for building your own tools.

**Auth.** Send `Authorization: Bearer ct_...` (create keys with `contrail api-key create` or
`POST /api/v1/admin/api-keys`). Behind the toolset's SSO proxy, browser calls are identified
by the proxy header automatically.

**Events.** Subscribe a URL with `POST /api/v1/webhooks` to receive signed JSON for
`entry.published`, `release.published` (with dependents) and more. Verify
`X-Contrail-Signature` = `sha256=HMAC_SHA256(secret, raw_body)`.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_engine()
    from .db import session_scope
    from .directory import release_managed, sync_from_file
    with session_scope() as s:  # config-as-code: teams, AD groups and AI connections
        sync_from_file(s) if get_settings().directory_file else release_managed(s)
    worker = None
    if get_settings().run_worker and os.environ.get("CONTRAIL_DISABLE_WORKER") != "1":
        from .jobs import Worker
        worker = Worker()
        worker.start()
    yield
    if worker:
        worker.stop()


def create_app() -> FastAPI:
    s = get_settings()
    logging.basicConfig(level=os.environ.get("CONTRAIL_LOG_LEVEL", "INFO"))
    app = FastAPI(
        title=f"{s.app_title} API", version=__version__, description=API_DESCRIPTION, lifespan=lifespan,
        docs_url="/api/docs", redoc_url="/api/redoc", openapi_url="/api/openapi.json",
    )
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                           allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        # Browsers can't add custom headers cross-site without a CORS preflight, so requiring
        # one on writes blocks CSRF when the SSO proxy authenticates by cookie. Same rule as Elsewhere.
        if (request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/")
                and not request.url.path.startswith("/api/v1/webhooks/gitlab")
                and not request.headers.get("authorization") and not request.headers.get("x-api-key")
                and not request.headers.get("x-requested-with")):
            return JSONResponse({"detail": "Missing X-Requested-With header"}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    app.include_router(router)
    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
