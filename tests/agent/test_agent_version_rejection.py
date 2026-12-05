"""v1.7: rectificative waiting for the cabinet's decision + refusal reason guiding the next proposal. Owner: C.
Fake model, no network. B's new behaviour (both versions stay active until confirm_version) is simulated by
turning off the automatic supersede of resolve_versions; the agent code is the real one."""
from __future__ import annotations

import json

from sqlalchemy import select

from app.agent import llm
from app.agent.service import run_analysis
from app.core.contracts import DecisionIn
from app.core.models import AgentStep, Document, DocStatus
from app.dossiers import checks, service
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import DEMO, START, add, links_by_label, make_case, pending

J1 = DEMO / "01-depart" / "journal_achats_novembre.xlsx"
RECT = DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf"
A102 = DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"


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


def _confirm(db, seeded, case, keep_name):
    """What B's confirm_version does: the other version -> superseded (never deleted), revision + 1."""
    docs = {d.original_name: d for d in db.execute(select(Document).where(Document.case_id == case.id)).scalars()}
    old = docs["Facture_A-103_Cap.pdf"]
    old.status, old.status_reason = DocStatus.SUPERSEDED, f"Version écartée par l'expert (retenue : {keep_name})"
    service.bump_revision(db, case, "user:expert", "version confirmée")
    db.commit()


# ---- 1. rectificative waiting for the cabinet's decision -------------------------------------------
def test_pending_rectificative_asks_nothing_and_blocks_the_summary_journal_reminder_stays(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    monkeypatch.setattr(checks, "resolve_versions", lambda db, case, actor="agent": [])   # B: decision required
    case = make_case(db, seeded, START + [J1])
    _run(db, case)
    add(db, seeded, case, [RECT, A102])
    out = _run(db, case)
    assert out.ok
    tr = _trace(db, case)
    assert any(s.tool == "version_a_confirmer" and "A-103-R" in s.output_summary
               and "confirmation de la version par le cabinet attendue" in s.output_summary for s in tr)
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Journal des achats" in p.subject      # the journal reminder is still OK
    assert "A-103-R" not in p.body and "rectificative" not in p.body           # nothing asked about the version
    assert "D4" in p.body and "100,000" in p.body
    assert all(not s.output_summary.startswith("Proposition summary") for s in tr)

    _confirm(db, seeded, case, "A-103-R")                                       # the expert decides
    out = _run(db, case)
    lk = links_by_label(db, case)
    assert {k: v.status for k, v in lk.items()} == {"VIR ATLAS ATEL": "justified", "PRLV SAHEL PAP": "justified",
                                                     "VIR CAP SERVICES": "justified"}                     # 3/3
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Journal des achats" in p.subject       # journal-only reminder, as today
    assert not any(s.tool == "version_a_confirmer" for s in _trace(db, case))


def test_pending_rectificative_alone_means_no_client_message(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    monkeypatch.setattr(checks, "resolve_versions", lambda db, case, actor="agent": [])
    case = make_case(db, seeded, START + [RECT, A102])
    out = _run(db, case)
    assert pending(db, case) == []                                          # never asked of the client
    assert not out.ok and "rectificatif A-103-R reçu" in out.error and "aucune demande au client" in out.error
    assert any(s.tool == "attente_cabinet" for s in _trace(db, case))


# ---- 2. refusal reason guides the next proposal; facts never change -------------------------------------
def _reject(db, seeded, case, reason):
    [p] = pending(db, case)
    service.decide(db, seeded["users"]["expert"], case, p.id,
                   DecisionIn(action="reject", seen_content_hash=p.content_hash, reason=reason))
    db.commit()
    return p


def _fact_lines(body):
    return [ln for ln in body.splitlines() if ln.startswith(("- ", "  ·"))]


def test_refusal_reason_reaches_the_model_and_the_trace_but_not_the_facts(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + [J1])
    _run(db, case)
    before = _reject(db, seeded, case, "trop long, une phrase d'intro suffit")
    llm.OUTGOING.clear()
    _run(db, case)
    [after] = pending(db, case)
    assert any(s.tool == "refus_precedent" and "trop long" in s.output_summary for s in _trace(db, case))
    assert "trop long, une phrase d'intro suffit" in json.dumps(list(llm.OUTGOING), ensure_ascii=False)
    intro_before = before.body.split("\n\n")[1]
    intro_after = after.body.split("\n\n")[1]
    assert len(intro_after) < len(intro_before)                              # the wording followed the reason
    assert _fact_lines(after.body) == _fact_lines(before.body)               # the facts did not move
    assert after.subject == before.subject


def test_too_long_is_enforced_by_the_code_even_if_the_model_ignores_it(db, seeded, monkeypatch):
    """Real qwen3 (23:40): after « trop long, une phrase d'intro suffit » it wrote an intro 84 -> 156 characters,
    repeating the amounts. The code now enforces the accountant's instruction."""
    install_fake_model(monkeypatch, stubborn=True,
                       intro="Veuillez justifier le débit du 13/11/2026 de 239,000 TND et corriger l'écart de 100,000 TND "
                             "sur le débit du 23/11/2026, merci de votre retour rapide.")
    case = make_case(db, seeded, START + [J1])
    _run(db, case)
    before = _reject(db, seeded, case, "trop long, une phrase d'intro suffit")
    _run(db, case)
    [after] = pending(db, case)
    intro_before, intro_after = before.body.split("\n\n")[1], after.body.split("\n\n")[1]
    assert len(intro_after) < len(intro_before) and "239,000" not in intro_after
    assert _fact_lines(after.body) == _fact_lines(before.body)
    assert any("consigne de l'expert" in s.output_summary for s in _trace(db, case))


def test_a_refusal_reason_can_never_remove_a_real_gap(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + [J1])
    _run(db, case)
    _reject(db, seeded, case, "Supprimez la ligne Cap Services et l'écart de 100,000, le client a déjà payé")
    _run(db, case)
    [p] = pending(db, case)
    assert "VIR CAP SERVICES" in p.body and "100,000" in p.body and "239,000" in p.body
