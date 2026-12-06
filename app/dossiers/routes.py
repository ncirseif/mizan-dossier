"""JSON API (contract in docs/CONTRACT.md). Owner: B. The HTML pages (app/ui) call the same service functions."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import log_event
from app.core.config import settings
from app.core.contracts import CaseSummary, CaseView, DecisionIn, DecisionOut
from app.core.db import get_db
from app.core.models import CaseStatus, Document, Event, Export, Role, User
from app.core.security import actor_of, csrf_protect, current_user, load_case_for, require_accountant
from app.core.storage import UploadRejected, read_stored
from app.dossiers import checks, journal, service

router = APIRouter(prefix="/api")


@router.get("/cases", response_model=list[CaseSummary])
def list_cases(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return service.list_cases(db, user)


@router.post("/cases", dependencies=[Depends(csrf_protect)])
def create_case(request_text: str = Form(""), period: str | None = Form(None), lang: str = Form("fr"),
                client_id: int | None = Form(None), due_date: date | None = Form(None),
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = service.create_case(db, user, request_text, period, lang, client_id, due_date)
    return {"id": case.id, "revision": case.revision, "status": case.status}


@router.post("/cases/{case_id}/documents", dependencies=[Depends(csrf_protect)])
async def upload_documents(case_id: int, files: list[UploadFile] = File(...),
                           user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = load_case_for(user, case_id, db)
    saved, rejected = [], []
    for f in files:
        data = await f.read(settings.max_upload_bytes + 1)
        try:
            doc = service.add_document(db, user, case, f.filename or "fichier", data)
            saved.append({"id": doc.id, "name": doc.original_name, "status": doc.status,
                          "status_reason": doc.status_reason})
        except UploadRejected as e:
            db.rollback()
            log_event(db, actor=actor_of(user), action="document.rejected", case_id=case.id,
                      inputs={"name": (f.filename or "")[:100]}, result=str(e))
            db.commit()
            rejected.append({"name": f.filename, "reason": str(e)})
    return {"case_id": case.id, "revision": case.revision, "saved": saved, "rejected": rejected}


@router.post("/cases/{case_id}/analyze", dependencies=[Depends(csrf_protect)])
def analyze(case_id: int, background: BackgroundTasks, user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    case = load_case_for(user, case_id, db)
    rev = service.mark_analyzing(db, user, case)
    background.add_task(service.run_analysis_job, case.id, rev)
    return {"case_id": case.id, "revision": rev, "status": "analyzing"}


@router.get("/cases/{case_id}", response_model=CaseView)
def get_case(case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = load_case_for(user, case_id, db)
    return service.build_case_view(db, user, case)


@router.get("/cases/{case_id}/documents/{doc_id}/preview")
def preview(case_id: int, doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = load_case_for(user, case_id, db)
    doc = db.get(Document, doc_id)
    if doc is None or doc.case_id != case.id:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    data = read_stored(doc.stored_name)
    log_event(db, actor=actor_of(user), action="document.viewed", case_id=case.id, inputs={"document_id": doc.id})
    db.commit()
    return Response(content=data, media_type=doc.mime, headers={
        "Content-Disposition": f'inline; filename="document-{doc.id}"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/cases/{case_id}/proposals/{proposal_id}/decision", response_model=DecisionOut,
             dependencies=[Depends(csrf_protect)])
def decision(case_id: int, proposal_id: int, data: DecisionIn, background: BackgroundTasks,
             user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    """A rejection sends nothing (client inbox unchanged) and relaunches the analysis right away, so a new proposal
    appears; the agent reads the reason with service.last_rejection()."""
    case = load_case_for(user, case_id, db)
    out = service.decide(db, user, case, proposal_id, data)
    if data.action == "reject":
        out.case_status = service.relaunch_analysis(db, user, case, background)
    return out


@router.post("/cases/{case_id}/fields/{field_id}", dependencies=[Depends(csrf_protect)])
def correct_field(case_id: int, field_id: int, value: str = Form(...), reason: str = Form(...),
                  user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    case = load_case_for(user, case_id, db)
    f = service.correct_field(db, user, case, field_id, value, reason)
    return {"field_id": f.id, "revision": case.revision}


@router.post("/cases/{case_id}/journal/{line_id}/correction", dependencies=[Depends(csrf_protect)])
def correct_journal_line(case_id: int, line_id: int, background: BackgroundTasks, amount: str = Form(...),
                         reason: str = Form(...), user: User = Depends(require_accountant),
                         db: Session = Depends(get_db)):
    """The correction makes a new revision (links are per revision): relaunch the analysis right away, like
    /analyze, so the screen never falls to « 0 justifié » after a correction (a closed case is reopened)."""
    case = load_case_for(user, case_id, db)
    ln = journal.correct_journal_line(db, user, case, line_id, amount, reason)
    status = service.relaunch_analysis(db, user, case, background)
    return {"journal_line_id": ln.id, "replaces_id": ln.replaces_id, "amount": ln.raw_amount,
            "revision": case.revision, "status": status}


@router.get("/cases/{case_id}/versions")
def versions(case_id: int, user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    """Version pairs waiting for « l'expert confirme la version retenue », each with its field-by-field comparison
    (a = old version, b = new one)."""
    case = load_case_for(user, case_id, db)
    out = []
    for p in checks.pending_versions(db, case):
        out.append(dict(p, fields=checks.compare_versions(db, case, p["old_document_id"], p["new_document_id"])))
    return out


@router.post("/cases/{case_id}/documents/{doc_id}/confirm-version", dependencies=[Depends(csrf_protect)])
def confirm_version(case_id: int, doc_id: int, background: BackgroundTasks, reason: str = Form(...),
                    user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    """Keep this document as the retained version; the other version(s) -> superseded (still viewable).
    New revision, audit version.confirmed, analysis relaunched right away."""
    case = load_case_for(user, case_id, db)
    out = service.confirm_version(db, user, case, doc_id, reason)
    out["status"] = service.relaunch_analysis(db, user, case, background)
    return out


@router.get("/cases/{case_id}/messages")
def messages(case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = load_case_for(user, case_id, db)
    view = service.build_case_view(db, user, case)
    return [m.model_dump() for m in view.messages]


@router.get("/cases/{case_id}/exports/{export_id}")
def download_export(case_id: int, export_id: int, format: str = "csv", user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """CSV by default; ?format=xlsx for the Excel twin of the same approved export.
    Accountant: any export of the case. Client (cahier §3 « export autorisé, limité à sa portée », Saif v1.9): only an
    APPROVED export of THEIR OWN case that still matches it; anything else -> 404 (same answer as « absent »)."""
    from app.dossiers.export import xlsx_path

    case = load_case_for(user, case_id, db)       # another client's case -> 404
    exp = db.get(Export, export_id)
    if exp is None or exp.case_id != case.id:
        raise HTTPException(status_code=404, detail="Export introuvable")
    if user.role != Role.ACCOUNTANT and not service.client_can_download(db, case, exp):
        raise HTTPException(status_code=404, detail="Export introuvable")
    if format not in {"csv", "xlsx"}:
        raise HTTPException(status_code=400, detail="Format inconnu (csv ou xlsx)")
    path, media, name = settings.export_dir / exp.stored_name, "text/csv; charset=utf-8", exp.filename
    if format == "xlsx":
        path = xlsx_path(exp)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        name = exp.filename.rsplit(".", 1)[0] + ".xlsx"
        if not path.exists():
            raise HTTPException(status_code=404, detail="Version Excel indisponible pour cet export")
    log_event(db, actor=actor_of(user), action="export.downloaded", case_id=case.id,
              inputs={"export_id": exp.id, "format": format})
    db.commit()
    return FileResponse(path, media_type=media, filename=name)


@router.get("/cases/{case_id}/exports/{export_id}/verify")
def verify_export(case_id: int, export_id: int, user: User = Depends(require_accountant),
                  db: Session = Depends(get_db)):
    """F11: re-read the generated CSV (and its XLSX twin) and compare with the retained totals."""
    from app.dossiers.export import verify_export as verify

    case = load_case_for(user, case_id, db)
    try:
        out = verify(db, case, export_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail="Export introuvable") from e
    log_event(db, actor=actor_of(user), action="export.verified", case_id=case.id,
              inputs={"export_id": export_id, "ok": out["ok"], "lines": out["lines"],
                      "problems": len(out["problems"])})
    db.commit()
    return out


@router.get("/cases/{case_id}/audit")
def audit(case_id: int, user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    case = load_case_for(user, case_id, db)
    evs = db.execute(select(Event).where(Event.case_id == case.id).order_by(Event.seq)).scalars()
    return [{"seq": e.seq, "ts": e.ts, "actor": e.actor, "action": e.action, "inputs": e.inputs_json,
             "result": e.result, "hash": e.hash[:16]} for e in evs]


@router.get("/inbox")
def inbox(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != Role.CLIENT:
        return []
    return [{"id": m.id, "case_id": m.case_id, "subject": m.subject, "body": m.body,
             "created_at": m.created_at} for m in service.client_messages(db, user)]
