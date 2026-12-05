"""Regression tests for what the REAL qwen3:8b trials of demo/tests exposed (5 Dec 2026). Owner: C. Fake model."""
from __future__ import annotations

import re

from sqlalchemy import select

from app.agent.service import run_analysis
from app.core.models import AgentStep
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import DEMO, START, make_case, pending


def _run(db, case):
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    return out


def test_month_without_year_takes_the_statement_year_not_the_model_guess(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, period="2023-11")              # what qwen3 answered for « novembre »
    case = make_case(db, seeded, START, request="chouf el relevé mta3 novembre, chnouwa nakes mel fatourat ?",
                     period=None)
    out = _run(db, case)
    assert out.period == "2026-11"


def test_month_number_in_darija(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, period="")
    case = make_case(db, seeded, START, request="n7eb na3ref el factures elli mazelou ma tb3athouch, chhar 11",
                     period=None)
    assert _run(db, case).period == "2026-11"


def test_last_month_is_ambiguous_even_if_the_statement_has_one_month(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, period="2026-11")
    case = make_case(db, seeded, START, request="Bonjour, il me manque des factures du mois dernier ?", period=None)
    out = _run(db, case)
    [p] = pending(db, case)
    assert p.kind == "clarification" and out.period is None
    assert p.body.startswith("Bonjour") and "Cordialement" in p.body     # wrapped by the code


def test_english_case_never_gets_a_french_text(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)            # the fake writes a FRENCH intro, like qwen3 did for an English case
    case = make_case(db, seeded, START, request="Which invoices are missing for November 2026?", lang="en")
    _run(db, case)
    [p] = pending(db, case)
    assert p.body.startswith("Hello") and "Bonjour" not in p.body and "merci" not in p.body.lower()
    assert "· HT" not in p.body                 # French control details are not mixed into an English message
    assert "239,000" in p.body and "100,000" in p.body
    assert any("langue du dossier" in s.output_summary for s in db.execute(
        select(AgentStep).where(AgentStep.case_id == case.id)).scalars())


def test_arabic_case_has_no_french_detail_lines(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START, request="ما هي الفواتير الناقصة لشهر نوفمبر 2026؟", lang="ar")
    _run(db, case)
    [p] = pending(db, case)
    assert "السلام عليكم" in p.body and "TTC imprimé" not in p.body and "Bonjour" not in p.body
    assert not re.search(r"\b(?:merci|nous|vous)\b", p.body, re.I)


def test_invoice_of_another_month_is_flagged_but_kept(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START[:2] + [DEMO / "tests" / "Facture_A-301_decembre_mauvais_mois.pdf"],
                     request="Novembre 2026 : quelles pièces manquent ?", period=None)
    _run(db, case)
    tr = [s for s in db.execute(select(AgentStep).where(AgentStep.case_id == case.id)).scalars()]
    assert any(s.tool == "controle_periode" and "A-301" in s.output_summary for s in tr)
    [p] = pending(db, case)
    assert "A-301" in p.body and "ne relève pas de la période" in p.body and "03/12/2026" in p.body
