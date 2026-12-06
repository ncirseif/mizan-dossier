"""No bank statement received (A, v2.5): the agent asks for the statement, never a « dossier complet » on 0 debit."""
from __future__ import annotations

from app.agent.service import run_analysis
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import DEMO, START, make_case, pending


def _run(db, case):
    db.refresh(case)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    return out


def test_invoices_without_bank_statement_ask_for_the_statement(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, [DEMO / "01-depart" / "Facture_A-101_Atlas.pdf"])
    _run(db, case)
    [p] = pending(db, case)
    assert p.kind == "reminder"
    assert "Relevé bancaire" in p.body and "CSV" in p.body
    assert "complet" not in p.body.lower() and "Après analyse de votre relevé" not in p.body


def test_with_the_statement_the_usual_reminder_comes_back(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START)
    _run(db, case)
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Relevé bancaire" not in p.body and "239,000" in p.body
