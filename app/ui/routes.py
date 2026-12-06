"""HTML pages (server-rendered Jinja). Owner: D.

Pages call app.dossiers.service directly (same rules as the JSON API: load_case_for + csrf_protect).
Baseline written by A; D builds the final screens (see team/TASK-D-UI.md and docs/DESIGN.md).
"""
from __future__ import annotations

import csv
import io
import json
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
from app.core.models import Decision, Document, Event, Export, ExtractedField, Proposal, ProposalKind, Role, User
from app.core.money import AmountFormatError, format_tnd, parse_tnd
from app.core.security import (
    actor_of,
    csrf_protect,
    csrf_token,
    current_user_optional,
    load_case_for,
)
from app.core.storage import UploadRejected
from app.dossiers import checks, service
from app.ui.i18n import intent_label, t, tool_label, upload_error
from app.ui.review import MONEY_FIELDS, PHOTO_FIELDS, _local, apply_comparison, build_review, client_doc_state

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.globals.update(format_tnd=format_tnd, t=t, tool_label=tool_label, intent_label=intent_label,
                             client_doc_state=client_doc_state)
# Readable JSON (accents as letters, not \u00e9); the result is still HTML-escaped by Jinja's autoescape
templates.env.filters["local"] = _local   # UTC in the database -> local time on screen
templates.env.filters["pretty_json"] = lambda v: json.dumps(v, ensure_ascii=False, indent=2, default=str)


def _b(name: str):
    """A function B announced (REQUESTS-B.md) and may not have merged yet: None until it exists."""
    from app.dossiers import export as export_mod
    for mod in (service, checks, export_mod):
        fn = getattr(mod, name, None)
        if callable(fn):
            return fn
    return None

CLIENT_STEPS = ["received", "waiting_validation", "waiting_documents", "done"]


def _lang(request: Request, user: User | None) -> str:
    q = request.query_params.get("lang")
    if q in {"fr", "ar", "en"}:
        request.session["lang"] = q
    return request.session.get("lang") or (user.lang if user else "fr")


def render(request: Request, name: str, user: User | None, **ctx) -> HTMLResponse:
    lang = _lang(request, user)
    flashes = request.session.pop("flash", None) or []
    if isinstance(flashes, dict):
        flashes = [flashes]
    return templates.TemplateResponse(request, name, {
        "user": user, "lang": lang, "dir": "rtl" if lang == "ar" else "ltr",
        "csrf": csrf_token(request), "flashes": flashes, **ctx})


def flash(request: Request, kind: str, text: str, **where) -> None:
    """Queue a message for the next page (several messages can stack, e.g. one per refused file).
    `where` (e.g. export_id=3) also shows it next to the thing it is about, where the page scrolls to."""
    request.session["flash"] = [*(request.session.get("flash") or []), {"kind": kind, "text": text, **where}]


def need(user: User | None, role: str | None = None) -> User:
    if user is None:   # logged out, session expired, or never logged in: say it on the login page
        raise HTTPException(status_code=303, headers={"Location": "/login?expired=1"})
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
    return render(request, "login.html", None, error=request.query_params.get("error"),
                  info="logout" if request.query_params.get("logout") else
                       "expired" if request.query_params.get("expired") else None)


# ---- Client portal ----------------------------------------------------------------------
@router.get("/client", response_class=HTMLResponse)
def client_home(request: Request, user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.CLIENT)
    return render(request, "client_home.html", user, cases=service.list_cases(db, user),
                  inbox=service.client_messages(db, user), default_period=date.today().strftime("%Y-%m"))


async def _save_files(request: Request, db: Session, user: User, case, files: list[UploadFile]) -> int:
    lang = _lang(request, user)
    n = 0
    for f in files:
        if not f.filename:
            continue
        data = await f.read(settings.max_upload_bytes + 1)
        try:
            service.add_document(db, user, case, f.filename, data)
            n += 1
        except (UploadRejected, HTTPException) as e:
            reason = str(e.detail) if isinstance(e, HTTPException) else str(e)
            db.rollback()
            log_event(db, actor=actor_of(user), action="document.rejected", case_id=case.id,
                      inputs={"name": f.filename[:100]}, result=reason)
            db.commit()
            flash(request, "error", t("fl_refused", lang, name=f.filename[:100], reason=upload_error(reason, lang)))
    if n:
        flash(request, "ok", t("fl_files_received", lang, n=n))
    elif not any(f.filename for f in files):
        flash(request, "error", t("fl_no_file", lang))
    return n


@router.post("/client/cases", dependencies=[Depends(csrf_protect)])
async def client_create_case(request: Request, background: BackgroundTasks, request_text: str = Form(""),
                             period: str = Form(""), files: list[UploadFile] = File(default=[]),
                             user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.CLIENT)
    case = service.create_case(db, user, request_text, period or None, _lang(request, user))
    if not any(f.filename for f in files):
        flash(request, "ok", t("fl_request_sent", _lang(request, user)))
    elif await _save_files(request, db, user, case, files):
        rev = service.mark_analyzing(db, user, case)
        background.add_task(service.run_analysis_job, case.id, rev)
    return RedirectResponse(f"/client/cases/{case.id}", status_code=303)


@router.get("/client/cases/{case_id}", response_class=HTMLResponse)
def client_case(case_id: int, request: Request, user: User | None = Depends(current_user_optional),
                db: Session = Depends(get_db)):
    user = need(user, Role.CLIENT)
    case = load_case_for(user, case_id, db)
    view = service.build_case_view(db, user, case)
    # B decides which exports the client may download (approved, own case, current revision); no link until then
    mine = _b("client_exports")
    exports = list(mine(db, user, case)) if mine else []
    return render(request, "client_case.html", user, view=view, steps=CLIENT_STEPS, exports=exports,
                  step_index=CLIENT_STEPS.index(view.case.client_status)
                  if view.case.client_status in CLIENT_STEPS else 0,
                  analyzing=case.status == "analyzing")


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
    review = build_review(view, _int_param(request, "line"), _int_param(request, "doc"), _int_param(request, "journal"))
    compare = _b("compare_versions")
    for v in review.versions if compare else []:
        try:
            apply_comparison(v, compare(db, case, v.old.id, v.new.id), MONEY_FIELDS, format_tnd)
        except Exception:  # noqa: BLE001 — display only: keep the fields read on each version
            db.rollback()
    exports = list(db.execute(select(Export).where(Export.case_id == case.id).order_by(Export.id.desc())).scalars())
    rejected = dict(db.execute(select(Decision.proposal_id, Decision.reason).join(Proposal, Proposal.id == Decision.proposal_id)
                               .where(Proposal.case_id == case.id, Decision.action == "reject")).all())
    allowed = _b("export_allowed")
    export_block = None if allowed is None else allowed(db, case)[1]
    return render(request, "cabinet_case.html", user, view=view, r=review, exports=exports,
                  reject_reasons=rejected, can_confirm=_b("confirm_version") is not None,
                  export_block=export_block)


def _int_param(request: Request, name: str) -> int | None:
    v = request.query_params.get(name, "")
    return int(v) if v.isdigit() else None


@router.post("/cabinet/cases/{case_id}/analyze", dependencies=[Depends(csrf_protect)])
def cabinet_analyze(case_id: int, request: Request, background: BackgroundTasks,
                    user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    try:
        rev = service.mark_analyzing(db, user, case)
        background.add_task(service.run_analysis_job, case.id, rev)
        flash(request, "ok", t("fl_analysis_started", _lang(request, user)))
    except service.Conflict as e:
        flash(request, "error", e.detail)
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


@router.post("/cabinet/cases/{case_id}/proposals/{proposal_id}", dependencies=[Depends(csrf_protect)])
def cabinet_decide(case_id: int, proposal_id: int, request: Request, background: BackgroundTasks,
                   action: str = Form(...),
                   seen_content_hash: str = Form(...), subject: str | None = Form(None),
                   body: str | None = Form(None), reason: str | None = Form(None),
                   user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    lang = _lang(request, user)
    if action == "reject" and len((reason or "").strip()) < 3:
        flash(request, "error", t("fl_reject_need_reason", lang))
        return RedirectResponse(f"/cabinet/cases/{case_id}#proposal", status_code=303)
    prop = db.get(Proposal, proposal_id)
    kind = prop.kind if prop is not None and prop.case_id == case.id else None
    try:
        out = service.decide(db, user, case, proposal_id,
                             DecisionIn(action=action, seen_content_hash=seen_content_hash,
                                        subject=subject, body=body, reason=reason))
        if action == "reject":
            # nothing reached the client; the agent drafts a new proposal that reads the reason (B / C)
            again = kind != ProposalKind.EXPORT and _restart_analysis(request, db, user, case, background,
                                                                       announce=False)
            flash(request, "ok", t("fl_rejected_new" if again else "fl_rejected", lang))
        else:
            flash(request, "ok", t("fl_sent", lang) if out.message_id else t("fl_export_ready", lang)
                  if out.export_id else t("fl_decided", lang))
    except HTTPException as e:
        db.refresh(case)
        if e.status_code == 409 and str(e.detail).startswith("Export bloqué"):
            # B: a piece arrived after the approved summary; said as is, it is not a stale proposal
            flash(request, "error", str(e.detail))
        elif e.status_code == 409 and (case.status == "analyzing" or "en cours" in str(e.detail).lower()):
            # the agent is still working on this case: nothing decided, try again when it is done
            flash(request, "error", t("fl_wait_analysis", _lang(request, user)))
        elif e.status_code == 409:
            # stale or already decided: say it in the firm's words, nothing was sent
            flash(request, "stale", t("stale_text", _lang(request, user)))
        else:
            flash(request, "error", upload_error(str(e.detail), lang))
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


@router.post("/cabinet/cases/{case_id}/fields/{field_id}", dependencies=[Depends(csrf_protect)])
def cabinet_correct_field(case_id: int, field_id: int, request: Request, value: str = Form(...),
                          reason: str = Form(...), user: User | None = Depends(current_user_optional),
                          db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    try:
        service.correct_field(db, user, case, field_id, value, reason)
        flash(request, "ok", t("fl_field_corrected", _lang(request, user)))
    except HTTPException as e:
        flash(request, "error", str(e.detail))
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


def _restart_analysis(request: Request, db: Session, user: User, case, background: BackgroundTasks,
                      announce: bool = True) -> bool:
    """After a decision or correction by the firm: analyse again at once, so the screen never stays on stale
    counters. Callers refuse to act while an analysis runs, so 'analyzing' here means B's service already
    marked the case (its new revision): only the job is started. False = not restarted (e.g. closed case)."""
    db.refresh(case)
    try:
        rev = case.revision if case.status == "analyzing" else service.mark_analyzing(db, user, case)
        background.add_task(service.run_analysis_job, case.id, rev)
        if announce:
            flash(request, "ok", t("fl_analysis_restarted", _lang(request, user)))
        return True
    except service.Conflict as e:
        if announce:
            flash(request, "error", upload_error(str(e.detail), _lang(request, user)))
        return False


@router.post("/cabinet/cases/{case_id}/documents/{doc_id}/photo-fields", dependencies=[Depends(csrf_protect)])
def cabinet_photo_fields(case_id: int, doc_id: int, request: Request, background: BackgroundTasks,
                         reason: str = Form(""), supplier_name: str = Form(""), invoice_number: str = Form(""),
                         invoice_date: str = Form(""), total_ht: str = Form(""), vat_rate: str = Form(""),
                         vat_amount: str = Form(""), total_ttc: str = Form(""), stamp_duty: str = Form(""),
                         amount_payable: str = Form(""), user: User | None = Depends(current_user_optional),
                         db: Session = Depends(get_db)):
    """The firm types the 9 values of a photo in one go: validated first (nothing written on error),
    then one service.correct_field per changed value (B: new revision, audited), then the analysis restarts."""
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    lang = _lang(request, user)
    back = RedirectResponse(f"/cabinet/cases/{case_id}?doc={doc_id}#photo-{doc_id}", status_code=303)
    doc = db.get(Document, doc_id)
    if doc is None or doc.case_id != case.id:
        raise HTTPException(status_code=404, detail="Pièce introuvable")
    if case.status == "analyzing":
        flash(request, "error", t("fl_wait_analysis", lang))
        return back
    if len(reason.strip()) < 3:
        flash(request, "error", t("fl_photo_need_reason", lang))
        return back
    typed = {"supplier_name": supplier_name, "invoice_number": invoice_number, "invoice_date": invoice_date,
             "total_ht": total_ht, "vat_rate": vat_rate, "vat_amount": vat_amount, "total_ttc": total_ttc,
             "stamp_duty": stamp_duty, "amount_payable": amount_payable}
    current: dict[str, ExtractedField] = {}
    for f in db.execute(select(ExtractedField).where(ExtractedField.document_id == doc.id)
                        .order_by(ExtractedField.id)).scalars():
        current[f.name] = f   # the latest row per name wins (corrections are new rows)

    errors, changes = [], []
    for name in PHOTO_FIELDS:
        value = (typed[name] or "").strip()
        if not value:
            continue
        label = t("f_" + name, lang)
        old = current.get(name)
        if name in MONEY_FIELDS:
            try:
                mm = parse_tnd(value)
            except AmountFormatError:
                errors.append(t("err_amount", lang, field=label, value=value))
                continue
            if old is not None and old.value_millimes == mm:
                continue
        elif name == "invoice_date":
            d = checks.parse_date(value)
            if d is None:
                errors.append(t("err_date", lang, field=label, value=value))
                continue
            value = d.strftime("%d/%m/%Y")
        elif name == "vat_rate":
            if checks.parse_rate(value) is None:
                errors.append(t("err_rate", lang, field=label, value=value))
                continue
        if old is not None and name not in MONEY_FIELDS and (old.value_text or "") == value:
            continue
        if old is None:
            errors.append(t("err_no_field", lang, field=label))
            continue
        changes.append((old.id, value))
    if errors:
        flash(request, "error", " · ".join(errors))
        return back
    if not changes:
        flash(request, "error", t("fl_photo_nothing", lang))
        return back
    try:
        for field_id, value in changes:
            service.correct_field(db, user, case, field_id, value, reason.strip())
    except HTTPException as e:
        db.rollback()
        flash(request, "error", str(e.detail))
        return back
    flash(request, "ok", t("fl_photo_saved", lang, n=len(changes)))
    _restart_analysis(request, db, user, case, background)
    return back


@router.post("/cabinet/cases/{case_id}/journal/{line_id}/correction", dependencies=[Depends(csrf_protect)])
def cabinet_correct_journal(case_id: int, line_id: int, request: Request, background: BackgroundTasks,
                            amount: str = Form(""),
                            reason: str = Form(""), user: User | None = Depends(current_user_optional),
                            db: Session = Depends(get_db)):
    """Accountant corrects one journal line: B writes a NEW line (replaces_id), the original stays visible."""
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    lang = _lang(request, user)
    if case.status == "analyzing":
        flash(request, "error", t("fl_wait_analysis", lang))
        return RedirectResponse(f"/cabinet/cases/{case_id}?journal={line_id}#proof", status_code=303)
    if not amount.strip() or len(reason.strip()) < 3:
        flash(request, "error", t("fl_journal_need_reason", lang))
        return RedirectResponse(f"/cabinet/cases/{case_id}?journal={line_id}#proof", status_code=303)
    try:
        from app.dossiers.journal import correct_journal_line
    except ImportError:  # B's journal module not merged yet
        flash(request, "error", t("fl_journal_unavailable", lang))
        return RedirectResponse(f"/cabinet/cases/{case_id}?journal={line_id}#proof", status_code=303)
    try:
        new = correct_journal_line(db, user, case, line_id, amount.strip(), reason.strip())
        db.commit()
        flash(request, "ok", t("fl_journal_corrected", lang))
        _restart_analysis(request, db, user, case, background)
        return RedirectResponse(f"/cabinet/cases/{case_id}?journal={new.id}#proof", status_code=303)
    except (HTTPException, ValueError) as e:
        db.rollback()
        flash(request, "error", str(getattr(e, "detail", e)))
    return RedirectResponse(f"/cabinet/cases/{case_id}?journal={line_id}#proof", status_code=303)


@router.post("/cabinet/cases/{case_id}/request-statement", dependencies=[Depends(csrf_protect)])
def cabinet_request_statement(case_id: int, request: Request, background: BackgroundTasks,
                              user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    """Month in progress, invoices gathered: the accountant asks for the bank statement now instead of waiting
    for the end of the month. Audited; the analysis then prepares the reminder (to approve, as always)."""
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    lang = _lang(request, user)
    if case.status == "analyzing":
        flash(request, "error", t("fl_wait_analysis", lang))
    else:
        from app.agent.compose import STATEMENT_ASKED
        log_event(db, actor=actor_of(user), action=STATEMENT_ASKED, case_id=case.id, inputs={"period": case.period})
        db.commit()
        _restart_analysis(request, db, user, case, background)
    return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)


@router.post("/cabinet/cases/{case_id}/documents/{doc_id}/confirm-version", dependencies=[Depends(csrf_protect)])
def cabinet_confirm_version(case_id: int, doc_id: int, request: Request, background: BackgroundTasks,
                            reason: str = Form(""), user: User | None = Depends(current_user_optional),
                            db: Session = Depends(get_db)):
    """The firm says which invoice version is kept (cahier §2). B's confirm_version: the other one becomes
    superseded (never deleted), revision +1, audited. Then the analysis restarts."""
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    lang = _lang(request, user)
    back = RedirectResponse(f"/cabinet/cases/{case_id}#version-{doc_id}", status_code=303)
    doc = db.get(Document, doc_id)
    if doc is None or doc.case_id != case.id:
        raise HTTPException(status_code=404, detail="Pièce introuvable")
    if case.status == "analyzing":
        flash(request, "error", t("fl_wait_analysis", lang))
        return back
    if len(reason.strip()) < 3:
        flash(request, "error", t("fl_version_need_reason", lang))
        return back
    confirm = _b("confirm_version")
    if confirm is None:   # B's function not merged yet
        flash(request, "error", t("fl_version_unavailable", lang))
        return back
    try:
        confirm(db, user, case, doc.id, reason.strip())
        db.commit()
    except (HTTPException, ValueError) as e:
        db.rollback()
        detail = str(getattr(e, "detail", e))
        flash(request, "stale" if getattr(e, "status_code", 0) == 409 else "error", upload_error(detail, lang))
        return back
    flash(request, "ok", t("fl_version_confirmed", lang, name=doc.original_name))
    _restart_analysis(request, db, user, case, background)
    return back


def _local_verify_export(db: Session, case, exp: Export) -> dict:
    """Read-only check used until B's verify_export is merged: re-read the CSV really written, count its
    lines and add up 'net_a_payer', then compare with the retained totals (B's checks.totals)."""
    problems: list[str] = []
    path = settings.export_dir / exp.stored_name
    try:
        rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig")), delimiter=";"))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        return {"lines": 0, "totals": {}, "ok": False, "problems": [f"CSV illisible ({type(e).__name__})"]}
    paid = 0
    for i, row in enumerate(rows, start=2):
        try:
            paid += parse_tnd(row.get("net_a_payer") or "")
        except AmountFormatError:
            problems.append(f"ligne {i} : net_a_payer illisible « {row.get('net_a_payer')} »")
    expected = checks.totals(db, case)
    want = getattr(expected, "total_payable", None)
    if want is not None and paid != want:
        problems.append(f"total relu {format_tnd(paid)} ≠ total retenu {format_tnd(want)}")
    return {"lines": len(rows), "totals": {"total_payable": paid}, "ok": not problems, "problems": problems}


@router.get("/cabinet/cases/{case_id}/exports/{export_id}/verify")
def cabinet_verify_export(case_id: int, export_id: int, request: Request,
                          user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    """« Vérifier l'export » (F11): re-read the generated file and compare it with the retained totals.
    Read-only (GET): nothing is written except B's own audit event."""
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    lang = _lang(request, user)
    exp = db.get(Export, export_id)
    if exp is None or exp.case_id != case.id:
        raise HTTPException(status_code=404, detail="Export introuvable")
    verify = _b("verify_export")
    try:
        res = verify(db, case, exp.id) if verify else _local_verify_export(db, case, exp)
        db.commit()
    except (HTTPException, ValueError, OSError) as e:
        db.rollback()
        res = {"lines": 0, "totals": {}, "ok": False, "problems": [str(getattr(e, "detail", e))]}
    res = res if isinstance(res, dict) else dict(res)
    paid = (res.get("totals") or {}).get("total_payable")
    paid = format_tnd(paid) if isinstance(paid, int) else (paid or "?")
    if res.get("ok"):
        flash(request, "ok", t("fl_export_verified", lang, n=res.get("lines", 0), total=paid), export_id=exp.id)
    else:
        flash(request, "error", t("fl_export_problems", lang, n=res.get("lines", 0),
                                  problems=" · ".join(str(x) for x in res.get("problems") or []) or "?"),
              export_id=exp.id)
    return RedirectResponse(f"/cabinet/cases/{case_id}#exports", status_code=303)


@router.post("/cabinet/cases/{case_id}/export", dependencies=[Depends(csrf_protect)])
def cabinet_prepare_export(case_id: int, request: Request, user: User | None = Depends(current_user_optional),
                           db: Session = Depends(get_db)):
    user = need(user, Role.ACCOUNTANT)
    case = load_case_for(user, case_id, db)
    allowed = _b("export_allowed")
    ok, why = allowed(db, case) if allowed else (True, None)
    if not ok:
        flash(request, "error", why)
        return RedirectResponse(f"/cabinet/cases/{case_id}", status_code=303)
    view = service.build_case_view(db, user, case)
    n = view.case.counters.justified
    service.create_proposal(db, case, ProposalKind.EXPORT, subject=f"Export comptable — dossier {case.id}",
                            body=f"Export CSV de {n} ligne(s) justifiée(s). Total payé {view.totals.display.get('total_payable', '0,000')} TND.",
                            revision=case.revision, created_by=actor_of(user))
    db.commit()
    flash(request, "ok", t("fl_export_prepared", _lang(request, user)))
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
    from app.agent.llm import OUTGOING, endpoint_label
    return render(request, "cabinet_sent_data.html", user, outgoing=list(OUTGOING)[::-1],
                  provider=settings.llm_provider, endpoint=endpoint_label(), model=settings.llm_model,
                  key_set=bool(settings.llm_api_key or settings.anthropic_api_key))
