"""Purchase journal (XLSX, docs/CONTRACT.md §6). Owner: C. Fake model, no network.

The decision of the cahier: 3/3 justified BUT the journal still says 696,000 for a 596,000 debit -> a reminder
asking ONLY for the corrected journal (never a summary while a journal gap is open); journal v2 -> summary."""
from __future__ import annotations

import importlib
import io
import sys
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.agent.ingest import cell_amount, parse_journal_xlsx
from app.agent.service import run_analysis
from app.core.models import AgentStep, JournalLine
from tests.agent import journal_stub
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import (DEMO, START, add, confirm_rectificative, links_by_label, make_case,
                                             pending)

J1 = DEMO / "01-depart" / "journal_achats_novembre.xlsx"
J2 = DEMO / "02-reponse" / "journal_achats_novembre_v2.xlsx"
JDUP = DEMO / "tests" / "journal_ligne_dupliquee.xlsx"
ANSWER = [DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf", DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"]


@pytest.fixture()
def journal_module(monkeypatch):
    """B's real module if delivered, else the contract stub."""
    try:
        return importlib.import_module("app.dossiers.journal")
    except ImportError:
        mod = journal_stub.as_module()
        monkeypatch.setitem(sys.modules, "app.dossiers.journal", mod)
        return mod


def _run(db, case):
    db.refresh(case)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    db.refresh(case)
    return out


def _trace(db, case):
    return [s for s in db.execute(select(AgentStep).where(AgentStep.case_id == case.id,
                                                          AgentStep.revision == case.revision)
                                  .order_by(AgentStep.id)).scalars()]


# ---- reading ---------------------------------------------------------------------------------------
def test_reader_keeps_the_source_cell():
    rows, problems = parse_journal_xlsx(J1.read_bytes())
    assert problems == []
    cap = rows[-1]
    assert (cap["sheet"], cap["cell"], cap["row_index"]) == ("Achats novembre", "D4", 4)
    assert (cap["supplier"], cap["reference"], cap["amount_millimes"]) == ("Services Cap Démo", "A-103", 696_000)
    assert cap["op_date"].isoformat() == "2026-11-23"


def test_reader_real_excel_types_never_float_money(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Feuil1"
    ws.append(["Journal des achats — novembre"])            # a title row above the header
    ws.append(["Date facture", "Tiers", "N° facture", "Net à payer", "Devise"])
    ws.append([datetime(2026, 11, 6), "Atlas", "A-101", 1191.0, "TND"])
    ws.append([datetime(2026, 11, 7), "Beta", "B-1", 1191.5, "TND"])
    ws.append([datetime(2026, 11, 8), "Gamma", "G-1", 12.3456, "TND"])   # 4 decimals: ambiguous
    ws.append(["", "TOTAL", "", 2395.0, ""])                             # total row: not an entry
    buf = io.BytesIO()
    wb.save(buf)
    rows, problems = parse_journal_xlsx(buf.getvalue())
    assert [(r["cell"], r["amount_millimes"]) for r in rows] == [("D3", 1_191_000), ("D4", 1_191_500), ("D5", None)]
    assert rows[0]["op_date"].isoformat() == "2026-11-06"
    assert any("D5" in p for p in problems)
    assert cell_amount(Decimal("0.001")) == ("0.001", 1) and cell_amount(True) == (None, None)


# ---- the agentic decision ----------------------------------------------------------------------------
def test_three_of_three_but_journal_gap_asks_only_for_the_journal_then_summary(db, seeded, monkeypatch,
                                                                                 journal_module):
    fake = install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + [J1])
    _run(db, case)
    assert db.execute(select(func.count(JournalLine.id)).where(JournalLine.case_id == case.id)).scalar_one() == 3
    assert any(s.tool == "read_journal" and "D4" in s.output_summary for s in _trace(db, case))
    [p] = pending(db, case)
    assert p.kind == "reminder" and "239,000" in p.body          # grouped: invoice problems + journal

    add(db, seeded, case, ANSWER)
    _run(db, case)                                                   # A-103-R waits for the expert (v1.8)
    confirm_rectificative(db, seeded, case)
    out = _run(db, case)
    assert out.ok
    assert {k: v.status for k, v in links_by_label(db, case).items()} == {
        "VIR ATLAS ATEL": "justified", "PRLV SAHEL PAP": "justified", "VIR CAP SERVICES": "justified"}   # 3/3
    tr = _trace(db, case)
    assert any(s.tool == "check_journal" and "D4" in s.output_summary and "100,000" in s.output_summary for s in tr)
    [p] = pending(db, case)
    assert p.kind == "reminder"                                      # NOT a summary while the journal gap is open
    assert "Journal des achats" in p.subject
    assert "D4" in p.body and "696,000" in p.body and "596,000" in p.body and "100,000" in p.body
    assert "transmettre la facture" not in p.body and "rectificative" not in p.body   # journal ONLY
    assert all("propose_summary" not in names for names in fake.offered[-3:])

    add(db, seeded, case, [J2])                                       # the client sends the corrected journal
    out = _run(db, case)
    assert out.ok
    [p] = pending(db, case)
    assert p.kind == "summary" and "2 026,000" in p.body     # format_tnd: narrow no-break space
    active = list(db.execute(select(JournalLine).where(JournalLine.case_id == case.id, JournalLine.active.is_(True)))
                  .scalars())
    assert len(active) == 3 and {j.amount_millimes for j in active} == {1_191_000, 239_000, 596_000}


def test_duplicated_journal_line_is_reported(db, seeded, monkeypatch, journal_module):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + ANSWER + [JDUP])
    _run(db, case)
    confirm_rectificative(db, seeded, case)
    _run(db, case)
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Journal des achats" in p.subject
    assert "D5" in p.body and "deux fois" in p.body


def test_without_b_journal_module_the_agent_still_works(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    monkeypatch.setitem(sys.modules, "app.dossiers.journal", None)   # import -> ImportError
    case = make_case(db, seeded, START + ANSWER + [J1])
    _run(db, case)
    confirm_rectificative(db, seeded, case)
    out = _run(db, case)
    assert out.ok
    assert any(s.tool == "read_journal" and "absent" in s.output_summary for s in _trace(db, case))
    [p] = pending(db, case)
    assert p.kind == "summary"
