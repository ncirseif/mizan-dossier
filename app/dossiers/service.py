"""Case workflow: cases, documents, revisions, proposals, decisions, inbox. Owner: B.

Baseline written by A so the whole flow runs from the first zip. B hardens it (see team/TASK-B-Backend.md).
Public functions (used by app/ui and app/agent) are listed in docs/CONTRACT.md — keep their signatures.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import log_event
from app.core.contracts import (
    AnalysisOutcome,
    BankLineOut,
    CaseSummary,
    CaseView,
    CheckOut,
    DecisionIn,
    DecisionOut,
    DocumentOut,
    FieldOut,
    JournalLineOut,
    LinkOut,
    MessageOut,
    ProposalOut,
    StepOut,
)
from app.core.db import session_scope
from app.core.models import (
    AgentStep,
    BankLine,
    Case,
    CaseStatus,
    CheckResult,
    Client,
    Decision,
    DocFamily,
    Document,
    DocStatus,
    Event,
    Export,
    ExtractedField,
    JournalLine,
    Link,
    Message,
    Proposal,
    ProposalKind,
    ProposalStatus,
    Role,
    User,
    utcnow,
)
from app.core.money import format_tnd
from app.core.security import actor_of
from app.core.storage import UploadRejected, save_upload
from app.dossiers import checks

log = logging.getLogger("mizan.dossiers")


class Conflict(HTTPException):
    def __init__(self, detail: str):
        super().__init__(status_code=409, detail=detail)


class StaleRevision(Exception):
    """The case changed while the agent was working: its result must not be published."""


# ---- State machine ------------------------------------------------------------------------------
# received -> analyzing -> waiting_validation -> waiting_documents -> (client uploads) received -> analyzing
#   -> waiting_validation -> done ; reject -> manual_review ; error / LLM down -> manual_review.
# Status lives in the database (cases.status), so it survives a restart; an analysis interrupted by a
# restart is recovered by recover_interrupted_analyses().
S = CaseStatus
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    S.RECEIVED: {S.ANALYZING, S.MANUAL_REVIEW},
    S.ANALYZING: {S.WAITING_VALIDATION, S.MANUAL_REVIEW, S.RECEIVED,
                  S.WAITING_DOCUMENTS},   # A v2.5: « collecte du mois », nothing to approve, statement awaited
    S.WAITING_VALIDATION: {S.WAITING_DOCUMENTS, S.DONE, S.MANUAL_REVIEW, S.RECEIVED, S.ANALYZING},
    S.WAITING_DOCUMENTS: {S.RECEIVED, S.ANALYZING, S.WAITING_VALIDATION, S.MANUAL_REVIEW, S.DONE},
    S.MANUAL_REVIEW: {S.ANALYZING, S.RECEIVED, S.WAITING_VALIDATION, S.WAITING_DOCUMENTS, S.DONE},
    # closed; only a NEW document reopens it (recette: piece after the approved summary -> back to analysis;
    # the approved summary stays, the export waits for a new approved summary). An export approval keeps "done".
    S.DONE: {S.RECEIVED},
}
ANALYSIS_STALE_AFTER = timedelta(minutes=10)


class IllegalTransition(Conflict):
    pass


def set_status(db: Session, case: Case, new: str, actor: str, reason: str | None = None) -> None:
    """The only way to change case.status. Refuses illegal transitions, audits every real change."""
    old = case.status
    if new not in ALLOWED_TRANSITIONS:
        raise ValueError(f"unknown status {new}")
    if new != old and new not in ALLOWED_TRANSITIONS.get(old, set()):
        raise IllegalTransition(f"Transition interdite : {old} → {new}")
    case.status = new
    case.status_reason = (reason or None) and reason[:300]
    if new != old:
        case.updated_at = utcnow()
        log_event(db, actor=actor, action="case.status", case_id=case.id,
                  inputs={"from": old, "to": new, "revision": case.revision})


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def recover_interrupted_analyses(db: Session) -> int:
    """At startup: a case left 'analyzing' by a crash/restart goes to manual review (never stuck forever)."""
    n = 0
    for case in db.execute(select(Case).where(Case.status == CaseStatus.ANALYZING)).scalars():
        set_status(db, case, CaseStatus.MANUAL_REVIEW, "system",
                   "Analyse interrompue (redémarrage du serveur) : relancez l'analyse")
        n += 1
    db.commit()
    return n


# ---- Cases --------------------------------------------------------------------------------
def create_case(db: Session, user: User, request_text: str, period: str | None = None,
                lang: str = "fr", client_id: int | None = None, due_date: date | None = None) -> Case:
    if user.role == Role.CLIENT:
        client_id = user.client_id  # a client can only create a case for their own company
    if client_id is None or db.get(Client, client_id) is None:
        raise HTTPException(status_code=400, detail="Client inconnu")
    case = Case(client_id=client_id, created_by=user.id, request_text=(request_text or "").strip()[:4000],
                period=period or None, lang=lang if lang in {"fr", "ar", "en"} else "fr",
                status=CaseStatus.RECEIVED, revision=1, due_date=due_date)
    db.add(case)
    db.flush()
    log_event(db, actor=actor_of(user), action="case.created", case_id=case.id,
              inputs={"period": period, "lang": case.lang})
    db.commit()
    return case


def guess_family(mime: str, filename: str) -> str:
    if mime == "text/csv":
        return DocFamily.BANK
    if mime.endswith("spreadsheetml.sheet"):
        return DocFamily.JOURNAL
    if mime == "application/pdf" or mime.startswith("image/"):
        return DocFamily.INVOICE  # provisional; the agent may reclassify
    return DocFamily.UNKNOWN


def bump_revision(db: Session, case: Case, actor: str, why: str) -> None:
    """Any change of content -> new revision; every pending proposal becomes stale (cannot be approved)."""
    case.revision += 1
    case.updated_at = utcnow()
    n = db.execute(
        update(Proposal)
        .where(Proposal.case_id == case.id, Proposal.status == ProposalStatus.PENDING)
        .values(status=ProposalStatus.STALE)
    ).rowcount
    log_event(db, actor=actor, action="case.revision", case_id=case.id,
              inputs={"revision": case.revision, "why": why, "proposals_staled": n})


def add_document(db: Session, user: User, case: Case, filename: str, data: bytes) -> Document:
    """Validate + store a file, attach it to the case, bump the revision. Raises UploadRejected.
    A closed (done) case is reopened: back to « received », the approved summary stays approved, but an export
    needs a new approved summary (export_allowed)."""
    reopened = case.status == CaseStatus.DONE
    stored = save_upload(data, filename)  # may raise UploadRejected
    safe_name = filename.replace("\\", "/").split("/")[-1][:200] or "fichier"
    doc = Document(case_id=case.id, family=guess_family(stored.mime, safe_name), original_name=safe_name,
                   stored_name=stored.stored_name, mime=stored.mime, sha256=stored.sha256,
                   size_bytes=stored.size_bytes, pages=stored.pages, revision_added=case.revision + 1,
                   uploaded_by=user.id)
    # Exact duplicate (same bytes) inside this case: keep it, but never count it twice
    original = db.execute(
        select(Document).where(Document.case_id == case.id, Document.sha256 == stored.sha256,
                               Document.status != DocStatus.DUPLICATE).limit(1)
    ).scalar_one_or_none()
    if original is not None:
        doc.status = DocStatus.DUPLICATE
        doc.duplicate_of_id = original.id
        doc.status_reason = f"Copie exacte de « {original.original_name} » (empreinte identique)"
    db.add(doc)
    db.flush()
    bump_revision(db, case, actor_of(user), f"document {doc.id} ajouté")
    set_status(db, case, CaseStatus.RECEIVED, actor_of(user),
               "Nouvelle pièce après clôture : dossier rouvert" if reopened else None)
    log_event(db, actor=actor_of(user), action="document.uploaded", case_id=case.id,
              inputs={"document_id": doc.id, "mime": doc.mime, "size": doc.size_bytes,
                      "sha256": doc.sha256[:16], "duplicate_of": doc.duplicate_of_id})
    db.commit()
    return doc


# ---- Analysis (runs the agent) ------------------------------------------------------------
def mark_analyzing(db: Session, user: User | None, case: Case) -> int:
    if case.status == CaseStatus.DONE:
        raise Conflict("Dossier clôturé")
    if case.status == CaseStatus.ANALYZING:
        started = _aware(case.updated_at)
        if started is not None and utcnow() - started < ANALYSIS_STALE_AFTER:
            raise Conflict("Analyse déjà en cours")
        # an analysis stuck for too long (crash/restart): allow a new one
        set_status(db, case, CaseStatus.MANUAL_REVIEW, actor_of(user), "Analyse précédente interrompue")
    set_status(db, case, CaseStatus.ANALYZING, actor_of(user))
    log_event(db, actor=actor_of(user), action="analysis.requested", case_id=case.id,
              inputs={"revision": case.revision})
    db.commit()
    return case.revision


def relaunch_analysis(db: Session, user: User | None, case: Case, background) -> str:
    """After a change made by the accountant (journal correction, version confirmed, proposal rejected): start the
    analysis again right away, exactly like POST /analyze, so the screen never shows a half-computed case.
    `background` = FastAPI BackgroundTasks (TestClient runs it synchronously). Returns the case status.
    Nothing is started for a closed case or one already analysing."""
    if case.status in (CaseStatus.DONE, CaseStatus.ANALYZING):
        return case.status
    rev = mark_analyzing(db, user, case)
    background.add_task(run_analysis_job, case.id, rev)
    return CaseStatus.ANALYZING


CABINET_PREFIX = "À vérifier par le cabinet"   # how the agent says « nothing to ask the client » (C, v1.8, ok=False)
CABINET_PREFIXES = (CABINET_PREFIX, "En attente de la décision du cabinet")
COLLECTING_PREFIX = "Collecte du mois en cours"   # A (v2.5): month in progress, statement asked at month end   # C 00:09: same meaning, ok=True


def cabinet_waiting_reason(db: Session, case: Case, outcome: AnalysisOutcome | None = None) -> str | None:
    """« En attente de la décision du cabinet »: a readable reason when only the accountant can move the case on,
    e.g. « Version à confirmer : A-103 ou A-103-R ». None otherwise. Facts come from plain code (pending versions);
    the agent's own « À vérifier par le cabinet : … » outcome is accepted too (photo to type in). A model failure
    (outcome.ok False for another reason) is NOT a cabinet wait: it stays manual_review."""
    agent_says = bool(outcome and (outcome.error or "").startswith(CABINET_PREFIXES))
    if outcome is not None and not outcome.ok and not agent_says:
        return None
    parts = []
    pend = checks.pending_versions(db, case)
    if pend:
        parts.append("Version à confirmer : " + " ; ".join(
            f"{p['old_number'] or p['old_name']} ou {p['new_number'] or p['new_name']}" for p in pend))
    if agent_says and "photo" in (outcome.error or "").lower():
        parts.append("photo à saisir par le cabinet")
    if not parts and agent_says:
        parts.append(outcome.error)
    return " · ".join(parts)[:300] or None


def close_finished_collections(db: Session) -> list[tuple[int, int]]:
    """A (v2.5): month over and still « collecte du mois »: analyse again, the agent then prepares the reminder
    asking for the bank statement (approved by the accountant like any message). Returns (case_id, revision)
    to run with run_analysis_job. Called at start-up and every 10 minutes (app.main)."""
    from datetime import date
    out = []
    today = date.today()
    cases = db.execute(select(Case).where(Case.status == CaseStatus.WAITING_DOCUMENTS,
                                          Case.status_reason.like(COLLECTING_PREFIX + "%"))).scalars().all()
    for case in cases:
        try:
            y, m = (int(x) for x in (case.period or "").split("-")[:2])
        except ValueError:
            continue
        if today >= date(y + (m == 12), 1 if m == 12 else m + 1, 1):
            out.append((case.id, mark_analyzing(db, None, case)))
    return out


def run_analysis_job(case_id: int, revision: int) -> None:
    """Background job: call the agent, then set the case status. Never raises."""
    from app.agent.service import run_analysis  # local import: agent depends on dossiers, not the reverse

    try:
        with session_scope() as db:
            outcome: AnalysisOutcome = run_analysis(db, case_id, revision)
    except Exception as e:  # noqa: BLE001
        log.exception("agent crashed")
        outcome = AnalysisOutcome(case_id=case_id, revision=revision, ok=False,
                                  error=f"Erreur interne de l'agent ({type(e).__name__})")
    with session_scope() as db:
        case = db.get(Case, case_id)
        if case is None or case.revision != revision:
            # case changed meanwhile: a newer analysis will run; do not overwrite its status
            log_event(db, actor="agent", action="analysis.discarded", case_id=case_id,
                      inputs={"revision": revision})
            return
        if outcome.intent:
            case.intent = outcome.intent
        if outcome.period and not case.period:
            case.period = outcome.period
        pending = db.execute(select(Proposal.id).where(
            Proposal.case_id == case_id, Proposal.status == ProposalStatus.PENDING)).first()
        if case.status == CaseStatus.DONE:
            log_event(db, actor="agent", action="analysis.discarded", case_id=case_id,
                      inputs={"revision": revision, "status": case.status})
            return
        if case.status != CaseStatus.ANALYZING:  # job started without mark_analyzing (scripts/tests)
            set_status(db, case, CaseStatus.ANALYZING, "agent")
        cabinet = None if pending else cabinet_waiting_reason(db, case, outcome)
        model_failed = not outcome.ok and not (outcome.error or "").startswith(CABINET_PREFIXES)
        collecting = outcome.ok and (outcome.error or "").startswith(COLLECTING_PREFIX)
        if pending:
            # A draft from an earlier run of the SAME revision stays valid. If this run could not use the model,
            # say so (UI: « IA indisponible » banner, never « le modèle a répondu ») — integration A, recette 01:50.
            set_status(db, case, CaseStatus.WAITING_VALIDATION, "agent",
                       (outcome.error or "Modèle indisponible")[:300] if model_failed else None)
        elif collecting:
            set_status(db, case, CaseStatus.WAITING_DOCUMENTS, "agent", outcome.error[:300])
        elif cabinet:
            # nothing to ask the client, only the cabinet can move on (version to confirm, photo to type in):
            # « en attente de la décision du cabinet » = waiting for the accountant's validation, never manual_review
            set_status(db, case, CaseStatus.WAITING_VALIDATION, "agent", cabinet)
        elif not outcome.ok:
            set_status(db, case, CaseStatus.MANUAL_REVIEW, "agent", outcome.error or "Revue manuelle requise")
        else:
            set_status(db, case, CaseStatus.MANUAL_REVIEW, "agent",
                       "Analyse terminée sans proposition : revue manuelle")
        log_event(db, actor="agent", action="analysis.finished", case_id=case_id,
                  inputs={"revision": revision, "ok": outcome.ok, "steps": outcome.steps,
                          "proposals": outcome.proposal_ids, "llm_used": outcome.llm_used},
                  result=(outcome.error or "ok")[:200])


# ---- Proposals ----------------------------------------------------------------------------
def content_hash(kind: str, recipient_client_id: int, subject: str, body: str, revision: int) -> str:
    raw = "\x1f".join([kind, str(recipient_client_id), subject, body, str(revision)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_proposal(db: Session, case: Case, kind: str, subject: str, body: str,
                    revision: int, created_by: str = "agent") -> Proposal:
    """Called by the agent (or the accountant). The recipient is ALWAYS the case's own client:
    the model can never choose who receives a message."""
    db.refresh(case)
    if case.revision != revision:
        raise StaleRevision(f"case {case.id} is at revision {case.revision}, not {revision}")
    if kind not in {ProposalKind.REMINDER, ProposalKind.CLARIFICATION, ProposalKind.SUMMARY, ProposalKind.EXPORT}:
        raise ValueError(f"unknown proposal kind {kind}")
    subject = (subject or "").strip()[:200] or "Votre dossier"
    body = (body or "").strip()[:8000]
    # a new proposal of the same kind replaces older pending ones
    db.execute(update(Proposal).where(Proposal.case_id == case.id, Proposal.kind == kind,
                                      Proposal.status == ProposalStatus.PENDING)
               .values(status=ProposalStatus.STALE))
    p = Proposal(case_id=case.id, kind=kind, revision=revision, recipient_client_id=case.client_id,
                 subject=subject, body=body, created_by=created_by,
                 content_hash=content_hash(kind, case.client_id, subject, body, revision))
    db.add(p)
    db.flush()
    log_event(db, actor=created_by, action="proposal.created", case_id=case.id,
              inputs={"proposal_id": p.id, "kind": kind, "revision": revision, "hash": p.content_hash[:16]})
    return p


def export_allowed(db: Session, case: Case) -> tuple[bool, str | None]:
    """STRICT (Saif, v1.9): an export needs a summary approved AT THE CURRENT revision. No approved summary ->
    « Export bloqué : synthèse non approuvée »; an approved summary older than the case (a piece / correction came
    after it) -> blocked until a new summary is approved. For the UI: disable « Préparer l'export » + show it."""
    revs = set(db.execute(select(Proposal.revision).where(
        Proposal.case_id == case.id, Proposal.kind == ProposalKind.SUMMARY,
        Proposal.status == ProposalStatus.APPROVED)).scalars())
    if not revs:
        return False, "Export bloqué : synthèse non approuvée (approuvez d'abord la synthèse du dossier)"
    if case.revision in revs:
        return True, None
    return False, ("Export bloqué : la synthèse approuvée porte sur une version antérieure du dossier "
                   f"(révision {max(revs)}, dossier en révision {case.revision}) : approuvez la nouvelle synthèse")


def client_can_download(db: Session, case: Case, exp) -> bool:
    """A client may download an export of their own case only if it was approved by the accountant (EXPORT proposal
    approved) and is still current: computed at the case's current revision (a reopened case -> no)."""
    p = db.get(Proposal, exp.proposal_id)
    return (p is not None and p.case_id == case.id and p.kind == ProposalKind.EXPORT
            and p.status == ProposalStatus.APPROVED and p.revision == case.revision)


def client_exports(db: Session, user: User, case: Case) -> list:
    """Integration (A, v1.9): the exports the connected CLIENT may download on their case page (D calls
    _b("client_exports")). Same rule as the download route: own case + client_can_download. Accountant -> []."""
    if user.role == Role.ACCOUNTANT or user.client_id != case.client_id:
        return []
    exps = db.execute(select(Export).where(Export.case_id == case.id).order_by(Export.id.desc())).scalars().all()
    return [e for e in exps if client_can_download(db, case, e)]


def last_rejection(db: Session, case: Case) -> dict | None:
    """The accountant's refusal, for the agent's next proposal (Bilel): {proposal_id, kind, reason, revision,
    decided_at} when the LAST decision on this case is a rejection, else None. The reason is the accountant's
    own text: context for the wording only, never a fact (it cannot remove a gap nor add an amount)."""
    row = db.execute(select(Decision, Proposal).join(Proposal, Proposal.id == Decision.proposal_id)
                     .where(Proposal.case_id == case.id).order_by(Decision.id.desc()).limit(1)).first()
    if row is None or row[0].action != "reject":
        return None
    d, p = row
    return {"proposal_id": p.id, "kind": p.kind, "reason": d.reason, "revision": p.revision,
            "decided_at": _aware(d.created_at)}


def confirm_version(db: Session, user: User, case: Case, keep_doc_id: int, reason: str) -> dict:
    """« L'expert confirme la version retenue ». Accountant only, reason required. The other version(s) of the
    same invoice -> SUPERSEDED (never deleted, still viewable), decision stored (b_version_decisions) so every
    later analysis re-applies it, revision +1 (pending proposals stale), audit version.confirmed.
    The caller relaunches the analysis (relaunch_analysis), like after a journal correction.
    403 not an accountant · 404 document not in this case · 400 no reason · 409 analysing / nothing to confirm
    (already decided). Returns {keep_document_id, superseded: [ids], revision, status}."""
    from app.dossiers.models import VersionDecision

    if user.role != Role.ACCOUNTANT:
        raise HTTPException(status_code=403, detail="Seul un comptable habilité confirme une version")
    doc = db.get(Document, keep_doc_id)
    if doc is None or doc.case_id != case.id:
        raise HTTPException(status_code=404, detail="Document introuvable")
    reason = (reason or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Un motif est obligatoire")
    if case.status == CaseStatus.ANALYZING:
        raise Conflict("Analyse en cours : attendez la fin de l'analyse avant de confirmer une version")
    family = checks.version_family(checks.pending_versions(db, case), doc.id)
    if not family:
        raise Conflict("Aucune version à confirmer pour ce document (déjà décidé ?)")
    dropped = sorted(family - {doc.id})
    actor = actor_of(user)
    bump_revision(db, case, actor, f"version {doc.id} confirmée")
    for did in dropped:
        db.add(VersionDecision(case_id=case.id, keep_document_id=doc.id, dropped_document_id=did,
                               reason=reason[:500], decided_by=actor, revision=case.revision))
        other = db.get(Document, did)
        other.status = DocStatus.SUPERSEDED
        other.status_reason = (f"Écartée par décision du cabinet : version retenue « {doc.original_name} » "
                               f"(document {doc.id}) — {reason}")[:300]
    if doc.replaces_id is None:
        doc.replaces_id = dropped[-1]
    if (doc.status_reason or "").startswith(checks.VERSION_PENDING_PREFIX):
        doc.status_reason = None
    set_status(db, case, CaseStatus.RECEIVED, actor, "Version retenue confirmée : nouvelle analyse")
    log_event(db, actor=actor, action="version.confirmed", case_id=case.id,
              inputs={"keep_document_id": doc.id, "superseded_document_ids": dropped, "revision": case.revision},
              result=reason[:200])
    db.commit()
    return {"keep_document_id": doc.id, "superseded": dropped, "revision": case.revision, "status": case.status}


# ---- Decisions (the ONLY place where something leaves the firm) ---------------------------
def decide(db: Session, user: User, case: Case, proposal_id: int, data: DecisionIn) -> DecisionOut:
    if user.role != Role.ACCOUNTANT:
        raise HTTPException(status_code=403, detail="Seul un comptable habilité peut décider")
    p = db.get(Proposal, proposal_id)
    if p is None or p.case_id != case.id:
        raise HTTPException(status_code=404, detail="Proposition introuvable")
    if p.status != ProposalStatus.PENDING:
        raise Conflict(f"Proposition déjà traitée ou périmée (statut : {p.status})")
    if case.status == CaseStatus.ANALYZING:
        raise Conflict("Analyse en cours : attendez la fin de l'analyse avant de décider")
    if p.revision != case.revision:
        p.status = ProposalStatus.STALE
        db.commit()
        raise Conflict("Le dossier a changé depuis cette proposition : rechargez la nouvelle proposition")
    if data.seen_content_hash != p.content_hash:
        raise Conflict("Le contenu affiché ne correspond plus à la proposition : rechargez la page")

    if data.action == "reject":
        if not (data.reason or "").strip():
            raise HTTPException(status_code=400, detail="Un motif de refus est obligatoire")
        n = db.execute(update(Proposal).where(Proposal.id == p.id, Proposal.status == ProposalStatus.PENDING)
                       .values(status=ProposalStatus.REJECTED)).rowcount
        if n != 1:
            db.rollback()
            raise Conflict("Proposition déjà traitée")
        db.add(Decision(proposal_id=p.id, user_id=user.id, action="reject", reason=data.reason.strip()[:500],
                        content_hash=p.content_hash))
        if case.status != CaseStatus.DONE:
            set_status(db, case, CaseStatus.MANUAL_REVIEW, actor_of(user),
                       f"Proposition refusée : {data.reason.strip()[:200]}")
        log_event(db, actor=actor_of(user), action="proposal.rejected", case_id=case.id,
                  inputs={"proposal_id": p.id}, result=data.reason.strip()[:200])
        db.commit()
        return DecisionOut(proposal_id=p.id, status=ProposalStatus.REJECTED, case_status=case.status)

    if data.action != "approve":
        raise HTTPException(status_code=400, detail="Action inconnue")

    if p.kind == ProposalKind.EXPORT:
        allowed, why = export_allowed(db, case)
        if not allowed:
            raise Conflict(why)

    # Optional edit by the accountant: the approved text is exactly what they submitted
    subject, body = p.subject, p.body
    edited = False
    if data.subject is not None and data.subject.strip() != p.subject:
        subject, edited = data.subject.strip()[:200], True
    if data.body is not None and data.body.strip() != p.body:
        body, edited = data.body.strip()[:8000], True
    new_hash = content_hash(p.kind, p.recipient_client_id, subject, body, p.revision)

    # Compare-and-set: only one concurrent request can move pending -> approved
    n = db.execute(update(Proposal).where(Proposal.id == p.id, Proposal.status == ProposalStatus.PENDING)
                   .values(status=ProposalStatus.APPROVED, subject=subject, body=body,
                           content_hash=new_hash)).rowcount
    if n != 1:
        db.rollback()
        raise Conflict("Proposition déjà traitée")
    db.add(Decision(proposal_id=p.id, user_id=user.id, action="approve", reason=data.reason,
                    content_hash=new_hash))
    out = DecisionOut(proposal_id=p.id, status=ProposalStatus.APPROVED, case_status=case.status)
    try:
        if p.kind in {ProposalKind.REMINDER, ProposalKind.CLARIFICATION, ProposalKind.SUMMARY}:
            msg = Message(case_id=case.id, client_id=p.recipient_client_id, proposal_id=p.id,
                          subject=subject, body=body)
            db.add(msg)
            db.flush()  # unique(proposal_id) -> a second message is impossible
            out.message_id = msg.id
            if case.status != CaseStatus.DONE:
                set_status(db, case, CaseStatus.DONE if p.kind == ProposalKind.SUMMARY
                           else CaseStatus.WAITING_DOCUMENTS, actor_of(user))
        elif p.kind == ProposalKind.EXPORT:
            from app.dossiers.export import build_export  # B
            exp = build_export(db, case, p)
            out.export_id = exp.id
        log_event(db, actor=actor_of(user), action="proposal.approved", case_id=case.id,
                  inputs={"proposal_id": p.id, "kind": p.kind, "edited": edited, "hash": new_hash[:16],
                          "recipient_client_id": p.recipient_client_id,
                          "message_id": out.message_id, "export_id": out.export_id})
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise Conflict("Effet déjà exécuté pour cette proposition") from e
    out.case_status = case.status
    return out


# ---- Read models --------------------------------------------------------------------------
def _summary(db: Session, case: Case) -> CaseSummary:
    return CaseSummary(
        id=case.id, client_id=case.client_id, client_name=case.client.name if case.client else "?",
        period=case.period, intent=case.intent, lang=case.lang, status=case.status,
        client_status=CaseStatus.CLIENT_VIEW.get(case.status, "received"), status_reason=case.status_reason,
        revision=case.revision, due_date=case.due_date, created_at=_aware(case.created_at),
        updated_at=_aware(case.updated_at),   # always UTC-aware (SQLite returns naive after a restart)
        counters=checks.counters(db, case),
        llm_used=last_llm_used(db, case.id),
    )


def last_llm_used(db: Session, case_id: int) -> bool | None:
    """Did the last finished analysis of this case use the model? Read from its audit event
    (AnalysisOutcome.llm_used). None = no analysis finished yet, or an old event without the flag."""
    raw = db.execute(select(Event.inputs_json).where(
        Event.case_id == case_id, Event.action == "analysis.finished").order_by(Event.seq.desc()).limit(1)).scalar()
    if raw is None:
        return None
    try:
        value = json.loads(raw).get("llm_used")
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, bool) else None


def list_cases(db: Session, user: User) -> list[CaseSummary]:
    q = select(Case)
    if user.role != Role.ACCOUNTANT:
        q = q.where(Case.client_id == user.client_id)
    cases = list(db.execute(q).scalars())
    summaries = [_summary(db, c) for c in cases]
    if user.role != Role.ACCOUNTANT:
        for sm in summaries:
            sm.llm_used = None   # internal: clients never see how the agent ran
    versions: dict[int, int] = {}
    if user.role == Role.ACCOUNTANT:   # a cabinet decision is internal: clients never see it
        for c in cases:
            if c.status != CaseStatus.DONE:
                n = len(checks.pending_versions(db, c))
                if n:
                    versions[c.id] = n
    return checks.prioritize(summaries, client_replied=_client_replied(db, [c.id for c in cases]),
                             versions_to_confirm=versions)


def _client_replied(db: Session, case_ids: list[int]) -> set[int]:
    """Cases where the client uploaded a document after the last message the cabinet sent them."""
    out: set[int] = set()
    for cid in case_ids:
        last_msg = db.execute(select(func.max(Message.created_at)).where(Message.case_id == cid)).scalar()
        if last_msg is None:
            continue
        q = (select(Document.id).join(User, User.id == Document.uploaded_by)
             .where(Document.case_id == cid, User.role == Role.CLIENT, Document.created_at > last_msg).limit(1))
        if db.execute(q).first():
            out.add(cid)
    return out


def build_case_view(db: Session, user: User, case: Case) -> CaseView:
    """Accountant: full view. Client: only their documents, approved messages and the 4-state status.
    A client NEVER sees pending drafts, agent steps, checks or internal reasons."""
    is_acc = user.role == Role.ACCOUNTANT
    docs = list(db.execute(select(Document).where(Document.case_id == case.id).order_by(Document.id)).scalars())
    msgs = list(db.execute(select(Message).where(Message.case_id == case.id).order_by(Message.id)).scalars())
    view = CaseView(
        case=_summary(db, case),
        request_text=case.request_text,
        documents=[DocumentOut.model_validate(d, from_attributes=True) for d in docs],
        messages=[MessageOut.model_validate(m, from_attributes=True) for m in msgs],
    )
    if not is_acc:
        view.case.status_reason = None
        view.case.llm_used = None
        view.case.status = view.case.client_status
        return view
    rev = case.revision
    view.bank_lines = [
        BankLineOut(id=b.id, row_index=b.row_index, op_date=b.op_date, label=b.label,
                    amount_millimes=b.amount_millimes, amount_display=format_tnd(b.amount_millimes),
                    currency=b.currency, in_scope=b.in_scope, scope_reason=b.scope_reason)
        for b in db.execute(select(BankLine).where(BankLine.case_id == case.id).order_by(BankLine.row_index)).scalars()
    ]
    view.fields = [
        FieldOut(**{k: getattr(f, k) for k in ("id", "document_id", "name", "raw_value", "value_text",
                                               "value_millimes", "page", "quote", "quality", "source")},
                 value_display=format_tnd(f.value_millimes) if f.value_millimes is not None else f.value_text)
        for f in checks.current_fields(db, case)
    ]
    view.links = [LinkOut.model_validate(x, from_attributes=True) for x in db.execute(
        select(Link).where(Link.case_id == case.id, Link.revision == rev)).scalars()]
    view.checks = [CheckOut.model_validate(x, from_attributes=True) for x in db.execute(
        select(CheckResult).where(CheckResult.case_id == case.id, CheckResult.revision == rev)).scalars()]
    view.steps = [StepOut.model_validate(s, from_attributes=True) for s in db.execute(
        select(AgentStep).where(AgentStep.case_id == case.id).order_by(AgentStep.revision, AgentStep.step_no)).scalars()]
    clients = {c.id: c.name for c in db.execute(select(Client)).scalars()}
    view.proposals = [
        ProposalOut(**{k: getattr(p, k) for k in ("id", "kind", "revision", "recipient_client_id", "subject", "body",
                                                  "content_hash", "status", "created_by", "created_at")},
                    recipient_name=clients.get(p.recipient_client_id, "?"))
        for p in db.execute(select(Proposal).where(Proposal.case_id == case.id).order_by(Proposal.id.desc())).scalars()
    ]
    view.totals = checks.totals(db, case)
    view.journal_lines = _journal_out(db, case)
    return view


def _journal_out(db: Session, case: Case) -> list[JournalLineOut]:
    """Accountant only: every journal line, originals included (inactive, struck through by the UI), with the
    comparison result on the active ones."""
    from app.dossiers.journal import evaluate_journal
    res = {r.line.id: r for r in evaluate_journal(db, case)}
    newer = {ln.replaces_id: ln for ln in db.execute(select(JournalLine).where(
        JournalLine.case_id == case.id, JournalLine.replaces_id.is_not(None))).scalars()}
    out = []
    for ln in db.execute(select(JournalLine).where(JournalLine.case_id == case.id)
                         .order_by(JournalLine.row_index, JournalLine.id)).scalars():
        o = JournalLineOut.model_validate(ln, from_attributes=True)
        o.amount_display = format_tnd(ln.amount_millimes) if ln.amount_millimes is not None else None
        r = res.get(ln.id)
        if r is not None:
            o.status, o.message = r.status, r.message
            o.bank_line_id = r.bank_line.id if r.bank_line else None
        elif not ln.active:
            n = newer.get(ln.id)
            o.message = ("Remplacée par une correction du cabinet" if n is not None and n.document_id is None
                         else "Remplacée par un journal plus récent" if n is not None
                         else "Remplacée (journal plus récent)")
        out.append(o)
    return out


def client_messages(db: Session, user: User) -> list[Message]:
    """Inbox of the logged-in client: only approved messages addressed to their company."""
    if user.role != Role.CLIENT:
        return []
    return list(db.execute(select(Message).where(Message.client_id == user.client_id)
                           .order_by(Message.id.desc())).scalars())


def correct_field(db: Session, user: User, case: Case, field_id: int, new_value: str, reason: str) -> ExtractedField:
    """Accountant corrects an extracted value. Creates a new revision (old proposals become stale)."""
    if user.role != Role.ACCOUNTANT:
        raise HTTPException(status_code=403, detail="Réservé au cabinet")
    f = db.get(ExtractedField, field_id)
    if f is None or f.case_id != case.id:
        raise HTTPException(status_code=404, detail="Champ introuvable")
    if not (reason or "").strip():
        raise HTTPException(status_code=400, detail="Motif obligatoire")
    from app.core.money import AmountFormatError, parse_tnd
    money_fields = {"total_ht", "vat_amount", "total_ttc", "stamp_duty", "amount_payable"}
    bump_revision(db, case, actor_of(user), f"champ {field_id} corrigé")
    nf = ExtractedField(case_id=case.id, document_id=f.document_id, name=f.name, raw_value=f.raw_value,
                        value_text=new_value.strip()[:255], page=f.page, quote=f.quote, quality="confirmed",
                        source="manual", corrected_by=user.id, correction_reason=reason.strip()[:300],
                        revision=case.revision)
    if f.name in money_fields:
        try:
            nf.value_millimes = parse_tnd(new_value)
        except AmountFormatError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
    db.add(nf)
    set_status(db, case, CaseStatus.RECEIVED, actor_of(user),   # new content: a closed case is reopened too
               "Champ corrigé après clôture : dossier rouvert" if case.status == CaseStatus.DONE else None)
    log_event(db, actor=actor_of(user), action="field.corrected", case_id=case.id,
              inputs={"field_id": field_id, "name": f.name}, result=reason.strip()[:200])
    db.commit()
    return nf


__all__ = [
    "Conflict", "StaleRevision", "UploadRejected", "create_case", "add_document", "mark_analyzing",
    "run_analysis_job", "create_proposal", "decide", "list_cases", "build_case_view", "client_messages",
    "correct_field", "bump_revision", "content_hash", "set_status", "recover_interrupted_analyses",
    "ALLOWED_TRANSITIONS", "IllegalTransition", "relaunch_analysis", "confirm_version", "last_rejection",
    "export_allowed", "client_can_download", "client_exports", "cabinet_waiting_reason",
]
