"""HTML pages (server-rendered Jinja). Owner: D.

Pages call app.dossiers.service directly (same rules as the JSON API: load_case_for + csrf_protect).
Baseline written by A; D builds the final screens (see team/TASK-D-UI.md and docs/DESIGN.md).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import log_event, verify_chain
from app.core.config import settings
from app.core.contracts import DecisionIn
from app.core.db import get_db
from app.core.models import Event, ProposalKind, Role, User
from app.core.money import format_tnd
from app.core.security import (
    actor_of,
    csrf_protect,
    csrf_token,
    current_user_optional,
    load_case_for,
)
from app.core.storage import UploadRejected
from app.dossiers import service
from app.ui.i18n import t

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.globals.update(format_tnd=format_tnd, t=t)


def _lang(request: Request, user: User | None) -> str:
    q = request.query_params.get("lang")
    if q in {"fr", "ar", "en"}:
        request.session["lang"] = q
    return request.session.get("lang") or (user.lang if user else "fr")


def render(request: Request, name: str, user: User | None, **ctx) -> HTMLResponse:
    lang = _lang(request, user)
    flash = request.session.pop("flash", None)
    return templates.TemplateResponse(request, name, {
        "user": user, "lang": lang, "dir": "rtl" if lang == "ar" else "ltr",
        "csrf": csrf_token(request), "flash": flash, **ctx})


def flash(request: Request, kind: str, text: str) -> None:
    request.session["flash"] = {"kind": kind, "text": text}


def need(user: User | None, role: str | None = None) -> User:
    if user is None:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    if role and user.role != role:
        raise HTTPException(status_code=403, detail="Accès refusé")
    return user


# ---- Common -----------------------------------------------------------------------------
@router.get("/", include_in_schema=False)
def home(user: User | None = Depends(current_user_optional)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    return RedirectResponse("/cabinet" if user.role == Role.ACCOUNTANT else "/client", status_code=303)


@router.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request, user: User | None = Depends(current_user_optional)):
    return render(request, "login.html", None, error=request.query_params.get("error"))


# ---- Client portal ----------------------------------------------------------------------
@router.get("/client", response_class=HTMLResponse)
def client_home(request: Request, user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.CLIENT)
    return render(request, "client_home.html", user, cases=service.list_cases(db, user),
                  inbox=service.client_messages(db, user), default_period=date.today().strftime("%Y-%m"))


async def _save_files(request: Request, db: Session, user: User, case, files: list[UploadFile]) -> int:
    n = 0
    for f in files:
        if not f.filename:
            continue
        data = await f.read(settings.max_upload_bytes + 1)
        try:
            service.add_document(db, user, case, f.filename, data)
            n += 1
        except UploadRejected as e:
            db.rollback()
            log_event(db, actor=actor_of(user), action="document.rejected", case_id=case.id,
                      inputs={"name": f.filename[:100]}, result=str(e))
            db.commit()
            flash(request, "error", f"« {f.filename} » refusé : {e}")
    return n


@router.post("/client/cases", dependencies=[Depends(csrf_protect)])
async def client_create_case(request: Request, background: BackgroundTasks, request_text: str = Form(""),
                             period: str = Form(""), files: list[UploadFile] = File(default=[]),
                             user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.CLIENT)
    case = service.create_case(db, user, request_text, period or None, _lang(request, user))
    if await _save_files(request, db, user, case, files):
        rev = service.mark_analyzing(db, user, case)
        background.add_task(service.run_analysis_job, case.id, rev)
    return RedirectResponse(f"/client/cases/{case.id}", status_code=303)


@router.get("/client/cases/{case_id}", response_class=HTMLResponse)
def client_case(case_id: int, request: Request, user: User | None = Depends(current_user_optional),
                db: Session = Depends(get_db)):
    user = need(user, Role.CLIENT)
    case = load_case_for(user, case_id, db)
    return render(request, "client_case.html", user, view=service.build_case_view(db, user, case))


@router.post("/client/cases/{case_id}/documents", dependencies=[Depends(csrf_protect)])
async def client_add_files(case_id: int, request: Request, background: BackgroundTasks,
                           files: list[UploadFile] = File(default=[]),
                           user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.CLIENT)
    case = load_case_for(user, case_id, db)
    if await _save_files(request, db, user, case, files):
        db.refresh(case)
        try:
            rev = service.mark_analyzing(db, user, case)
            background.add_task(service.run_analysis_job, case.id, rev)
        except service.Conflict:
            pass
    return RedirectResponse(f"/client/cases/{case.id}", status_code=303)


# ---- Accounting firm ----------------------------------------------------------------------
@router.get("/cabinet", response_class=HTMLResponse)
def cabinet_queue(request: Request, user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    return render(request, "cabinet_queue.html", user, cases=service.list_cases(db, user))


@router.get("/cabinet/cases/{case_id}", response_class=HTMLResponse)
def cabinet_case(case_id: int, request: Request, user: User | None = Depends(current_user_optional),
                 db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    view = service.build_case_view(db, user, case)
    docs = {d.id: d for d in view.documents}
    fields_by_doc: dict[int, list] = {}
    for f in view.fields:
        fields_by_doc.setdefault(f.document_id, []).append(f)
    link_by_line = {lk.bank_line_id: lk for lk in view.links}
    return render(request, "cabinet_case.html", user, view=view, docs=docs, fields_by_doc=fields_by_doc,
                  link_by_line=link_by_line,
                  selected_doc=int(request.query_params.get("doc", 0) or 0) or None)


@router.post("/cabinet/cases/{case_id}/analyze", dependencies=[Depends(csrf_protect)])
def cabinet_analyze(case_id: int, request: Request, background: BackgroundTasks,
                    user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    try:
        rev = service.mark_analyzing(db, user, case)
        background.add_task(service.run_analysis_job, case.id, rev)
    except service.Conflict as e:
        flash(request, "error", e.detail)
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


@router.post("/cabinet/cases/{case_id}/proposals/{proposal_id}", dependencies=[Depends(csrf_protect)])
def cabinet_decide(case_id: int, proposal_id: int, request: Request, action: str = Form(...),
                   seen_content_hash: str = Form(...), subject: str | None = Form(None),
                   body: str | None = Form(None), reason: str | None = Form(None),
                   user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    try:
        out = service.decide(db, user, case, proposal_id,
                             DecisionIn(action=action, seen_content_hash=seen_content_hash,
                                        subject=subject, body=body, reason=reason))
        flash(request, "ok", "Décision enregistrée." + (" Message envoyé au client." if out.message_id else "")
              + (" Export prêt." if out.export_id else ""))
    except HTTPException as e:
        flash(request, "error", str(e.detail))
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


@router.post("/cabinet/cases/{case_id}/fields/{field_id}", dependencies=[Depends(csrf_protect)])
def cabinet_correct_field(case_id: int, field_id: int, request: Request, value: str = Form(...),
                          reason: str = Form(...), user: User | None = Depends(current_user_optional),
                          db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    try:
        service.correct_field(db, user, case, field_id, value, reason)
        flash(request, "ok", "Champ corrigé. Relancez l'analyse pour mettre à jour les contrôles.")
    except HTTPException as e:
        flash(request, "error", str(e.detail))
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


@router.post("/cabinet/cases/{case_id}/export", dependencies=[Depends(csrf_protect)])
def cabinet_prepare_export(case_id: int, request: Request, user: User | None = Depends(current_user_optional),
                           db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    view = service.build_case_view(db, user, case)
    n = view.case.counters.justified
    service.create_proposal(db, case, ProposalKind.EXPORT, subject=f"Export comptable — dossier {case.id}",
                            body=f"Export CSV de {n} ligne(s) justifiée(s). Total payé {view.totals.display.get('total_payable', '0,000')} TND.",
                            revision=case.revision, created_by=actor_of(user))
    db.commit()
    flash(request, "ok", "Export préparé : il attend votre approbation.")
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


@router.get("/cabinet/cases/{case_id}/audit", response_class=HTMLResponse)
def cabinet_audit(case_id: int, request: Request, user: User | None = Depends(current_user_optional),
                  db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    events = list(db.execute(select(Event).where(Event.case_id == case.id).order_by(Event.seq)).scalars())
    return render(request, "cabinet_audit.html", user, case=case, events=events, chain=verify_chain(db))


@router.get("/cabinet/sent-data", response_class=HTMLResponse)
def cabinet_sent_data(request: Request, user: User | None = Depends(current_user_optional)):
    user = need(user, Role.ACCOUNTANT)
    from app.agent.llm import OUTGOING
    from app.agent.llm import endpoint_label
    return render(request, "cabinet_sent_data.html", user, outgoing=list(OUTGOING)[::-1],
                  provider=settings.llm_provider, endpoint=endpoint_label(), model=settings.llm_model,
                  key_set=bool(settings.llm_api_key or settings.anthropic_api_key))
