"""FastAPI application. Owner: A.

Run:  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.core.config import settings
from app.core.db import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Mizan Dossier", version="0.1.0", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    if not request.url.path.startswith("/api/docs") and request.url.path != "/openapi.json":
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "frame-ancestors 'self'; form-action 'self'; base-uri 'none'; object-src 'self'")
    return resp


# Signed session cookie: HttpOnly, SameSite=Lax, 8h. Secure flag when served over HTTPS.
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="mizan_session",
                   max_age=8 * 3600, same_site="lax", https_only=settings.https_only)

app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "ui" / "static")), name="static")

from app.core.routes import router as core_router  # noqa: E402
from app.core.security_page import router as security_router  # noqa: E402
from app.dossiers.routes import router as dossiers_router  # noqa: E402
from app.ui.routes import router as ui_router  # noqa: E402

app.include_router(core_router)
app.include_router(security_router)
app.include_router(dossiers_router)
app.include_router(ui_router)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}
