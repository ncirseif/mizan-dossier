"""demo/batch/ (25 debits, 24 PDF) against tests/agent/batch_truth.json. Owner: C. Fake model, no network."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from app.agent.service import run_analysis
from app.core.models import AgentStep, BankLine, Document, Link
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import DEMO, make_case, pending

TRUTH = json.loads((Path(__file__).parent / "batch_truth.json").read_text(encoding="utf-8"))


def compare(db, case) -> list[str]:
    """Differences between the agent's links and the truth (empty list = identical)."""
    names = {d.id: d.original_name for d in db.execute(select(Document).where(Document.case_id == case.id)).scalars()}
    got = {}
    for lk in db.execute(select(Link).where(Link.case_id == case.id, Link.revision == case.revision)).scalars():
        bl = db.get(BankLine, lk.bank_line_id)
        got[bl.row_index] = (lk.status, names.get(lk.document_id))
    diffs = []
    for t in TRUTH["lines"]:
        status, doc = got.get(t["row"], ("(non traité)", None))
        if status != t["status"] or (t["invoice"] and doc != t["invoice"]):
            diffs.append(f"ligne {t['row']} {t['label']}: attendu {t['status']} {t['invoice']}, obtenu {status} {doc}")
    return diffs


def test_batch_matches_the_truth(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    files = sorted((DEMO / "batch").glob("*.pdf")) + [DEMO / "batch" / "releve_bancaire_novembre_25_lignes.csv"]
    case = make_case(db, seeded, files)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    assert out.ok
    assert compare(db, case) == []
    steps = [s for s in db.execute(select(AgentStep).where(AgentStep.case_id == case.id)).scalars()]
    assert any(s.tool == "rapprochement_evident" for s in steps)
    [p] = pending(db, case)
    assert p.kind == "reminder" and "239,000" in p.body and "100,000" in p.body
