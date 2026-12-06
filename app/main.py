"""FastAPI application. Owner: A.

Run:  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import asyncio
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
    # B: a case left "analyzing" by a crash/restart goes to manual review instead of staying stuck
    try:
        from app.core.db import SessionLocal
        from app.dossiers.service import recover_interrupted_analyses
        with SessionLocal() as db:
            recover_interrupted_analyses(db)
    except ImportError:  # dossiers module missing during a partial merge
        pass
    watch = asyncio.create_task(_month_end_watch())
    yield
    watch.cancel()


def _close_collections() -> None:
    from app.core.db import SessionLocal
    from app.dossiers.service import close_finished_collections, run_analysis_job
    with SessionLocal() as db:
        due = close_finished_collections(db)
    for case_id, revision in due:
        run_analysis_job(case_id, revision)


async def _month_end_watch() -> None:
    """Month over and no bank statement yet: the statement reminder is prepared (cabinet approval)."""
    while True:
        try:
            await asyncio.to_thread(_close_collections)
        except asyncio.CancelledError:
            raise
        except Exception:   # never take the app down for this
            logging.getLogger(__name__).exception("month-end check failed")
        await asyncio.sleep(600)


app = FastAPI(title="Mizan Dossier", version="0.1.0", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    if not request.url.path.startswith("/static/") and             resp.headers.get("content-type", "").startswith(("text/html", "application/json")):
        # pages and API answers carry case data: never kept by the browser. After « Déconnexion », the Back
        # button asks the server again -> no session -> login page « session expirée », not a cached case page.
        resp.headers["Cache-Control"] = "no-store, private"
        resp.headers["Pragma"] = "no-cache"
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

from html import escape  # noqa: E402

from fastapi.exception_handlers import http_exception_handler  # noqa: E402
from fastapi.responses import HTMLResponse  # noqa: E402
from starlette.exceptions import HTTPException as StarletteHTTPException  # noqa: E402


@app.exception_handler(StarletteHTTPException)
async def friendly_errors(request: Request, exc: StarletteHTTPException):
    """API calls keep JSON. A browser page (not /api) gets a readable page with the SAME status code."""
    wants_html = "text/html" in request.headers.get("accept", "") and not request.url.path.startswith("/api")
    if not wants_html or exc.status_code < 400:
        return await http_exception_handler(request, exc)
    titles = {401: "Connexion requise", 403: "Accès refusé", 404: "Page ou dossier introuvable", 409: "Conflit"}
    title = titles.get(exc.status_code, "Erreur")
    detail = escape(str(exc.detail)) if exc.detail and str(exc.detail) != title else ""
    body = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{title} · Mizan</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="/static/mizan.css"><link rel="stylesheet" href="/static/premium.css">
<link rel="stylesheet" href="/static/app.css"></head><body class="guest">
<header class="guestbar"><a class="brand" href="/"><span class="brand-mark" aria-hidden="true"><span class="ico ico-scale"></span></span>
<span class="brand-name">Mizan</span><small>ميزان</small></a></header>
<main class="guest-main"><section class="card error-card"><p class="error-code num">{exc.status_code}</p><h1>{exc.status_code} · {title}</h1><p>{detail}</p>
<p>Ce compte n'a pas accès à cette page. Rien n'a été modifié.</p>
<p class="actions"><a class="btn btn-primary" href="/">Retour à l'accueil</a> <a class="btn btn-ghost" href="/login">Changer de compte</a></p>
</section></main></body></html>"""
    return HTMLResponse(body, status_code=exc.status_code, headers=getattr(exc, "headers", None))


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
