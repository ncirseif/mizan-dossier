"""Collect during the month (A, v2.5): invoices are gathered without bothering anyone; at month end (or when the
accountant asks) the agent prepares the reminder asking for the bank statement, approved like any message."""
from __future__ import annotations

import re
from datetime import date

from app.agent import compose
from app.core.models import CaseStatus
from app.dossiers import service as dservice
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import DEMO, START, make_case, pending
from tests.conftest import login

INVOICE = DEMO / "01-depart" / "Facture_A-101_Atlas.pdf"


def _job(db, case):
    db.refresh(case)
    rev = dservice.mark_analyzing(db, None, case)
    dservice.run_analysis_job(case.id, rev)
    db.expire_all()
    db.refresh(case)


def test_mid_month_invoices_are_kept_and_nobody_is_asked(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    monkeypatch.setattr(compose, "_today", lambda: date(2026, 11, 20))
    case = make_case(db, seeded, [INVOICE])
    _job(db, case)
    assert pending(db, case) == []
    assert case.status == CaseStatus.WAITING_DOCUMENTS
    assert case.status_reason.startswith("Collecte du mois en cours")
    assert "1 facture(s) enregistrée(s)" in case.status_reason and "01/12/2026" in case.status_reason


def test_month_over_the_statement_reminder_is_prepared_for_approval(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    monkeypatch.setattr(compose, "_today", lambda: date(2026, 11, 20))
    case = make_case(db, seeded, [INVOICE])
    _job(db, case)
    monkeypatch.setattr(compose, "_today", lambda: date(2026, 12, 1))
    due = dservice.close_finished_collections(db)          # real today (Dec 2026 or later) is after November
    assert [cid for cid, _ in due] == [case.id]
    for cid, rev in due:
        dservice.run_analysis_job(cid, rev)
    db.expire_all()
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Relevé bancaire" in p.body
    db.refresh(case)
    assert case.status == CaseStatus.WAITING_VALIDATION   # nothing leaves before the accountant approves


def test_with_the_statement_the_check_runs_at_once_even_mid_month(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    monkeypatch.setattr(compose, "_today", lambda: date(2026, 11, 20))
    case = make_case(db, seeded, START)
    _job(db, case)
    [p] = pending(db, case)
    assert p.kind == "reminder" and "239,000" in p.body


def test_accountant_asks_for_the_statement_before_month_end(db, seeded, monkeypatch, make_client):
    install_fake_model(monkeypatch)
    monkeypatch.setattr(compose, "_today", lambda: date(2026, 11, 20))
    case = make_case(db, seeded, [INVOICE])
    _job(db, case)
    expert = make_client()
    login(expert, "expert")
    page = expert.get(f"/cabinet/cases/{case.id}").text
    assert "Demander le relevé maintenant" in page
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    expert.post(f"/cabinet/cases/{case.id}/request-statement", data={"csrf_token": csrf})
    db.expire_all()
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Relevé bancaire" in p.body
    sami = make_client()
    login(sami, "sami")
    assert "Relevé bancaire" not in sami.get(f"/client/cases/{case.id}").text   # not sent before approval
