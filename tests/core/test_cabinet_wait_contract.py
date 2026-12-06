"""Integration (A): the agent (C) says « only the cabinet can move on » with ok=True and the prefix
« En attente de la décision du cabinet : » ; B's run_analysis_job must then put the case in waiting_validation
with a readable reason — never manual_review. A real model failure (ok=False, other text) stays manual_review."""
from __future__ import annotations

import pytest

import app.agent.service as agent_service
from app.core.contracts import AnalysisOutcome
from app.core.models import Case, CaseStatus
from app.dossiers import service
from tests.dossiers.factory import new_case


def _run(db, seeded, monkeypatch, ok, error):
    case = new_case(db, seeded["users"]["sami"])
    db.commit()
    monkeypatch.setattr(agent_service, "run_analysis",
                        lambda _db, cid, rev: AnalysisOutcome(case_id=cid, revision=rev, ok=ok, error=error))
    service.run_analysis_job(case.id, case.revision)
    db.expire_all()
    return db.get(Case, case.id)


def test_photo_waiting_for_cabinet_is_waiting_validation(db, seeded, monkeypatch):
    c = _run(db, seeded, monkeypatch, True,
             "En attente de la décision du cabinet : photo A-102.jpg à saisir (aucune demande au client)")
    assert c.status == CaseStatus.WAITING_VALIDATION
    assert "photo" in (c.status_reason or "").lower()


def test_old_prefix_still_accepted(db, seeded, monkeypatch):
    c = _run(db, seeded, monkeypatch, False, "À vérifier par le cabinet : photo A-102.jpg (aucune demande au client)")
    assert c.status == CaseStatus.WAITING_VALIDATION


def test_model_down_with_an_earlier_draft_pending_says_so(db, seeded, monkeypatch):
    """Recette 01:50: relaunch with the model unreachable while a draft of the same revision is pending -> the
    draft stays (waiting_validation) but the reason says the model failed (UI shows « IA indisponible »)."""
    from app.core.models import ProposalKind
    case = new_case(db, seeded["users"]["sami"])
    service.create_proposal(db, case, ProposalKind.REMINDER, "Relance", "Texte", revision=case.revision,
                            created_by="agent")
    db.commit()
    err = "Modèle injoignable (http://127.0.0.1:9/v1) : vérifiez le réseau / Ollama — revue manuelle"
    monkeypatch.setattr(agent_service, "run_analysis",
                        lambda _db, cid, rev: AnalysisOutcome(case_id=cid, revision=rev, ok=False, error=err))
    service.run_analysis_job(case.id, case.revision)
    db.expire_all()
    c = db.get(Case, case.id)
    assert c.status == CaseStatus.WAITING_VALIDATION
    assert "injoignable" in (c.status_reason or "")


def test_model_failure_stays_manual_review(db, seeded, monkeypatch):
    c = _run(db, seeded, monkeypatch, False, "Modèle indisponible : revue manuelle")
    assert c.status == CaseStatus.MANUAL_REVIEW
