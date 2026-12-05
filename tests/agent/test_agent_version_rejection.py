"""Rectificative waiting for the cabinet's decision + refusal reason guiding the next proposal. Owner: C.
Fake model, no network. Since v1.8 B's real rule is used: both versions stay active until service.confirm_version."""
from __future__ import annotations

import json

from sqlalchemy import select

from app.agent import llm
from app.agent.service import WAITING_CABINET_PREFIX, run_analysis
from app.core.contracts import DecisionIn
from app.core.models import AgentStep
from app.dossiers import service
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import (DEMO, START, add, confirm_rectificative, links_by_label, make_case,
                                             pending)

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


# ---- 1. rectificative waiting for the cabinet's decision (B's real rule since v1.8) ----------------------
def test_pending_rectificative_asks_nothing_and_blocks_the_summary_journal_reminder_stays(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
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

    assert links_by_label(db, case)["VIR CAP SERVICES"].status == "review"
    confirm_rectificative(db, seeded, case)                                    # the expert decides (B's real code)
    out = _run(db, case)
    lk = links_by_label(db, case)
    assert {k: v.status for k, v in lk.items()} == {"VIR ATLAS ATEL": "justified", "PRLV SAHEL PAP": "justified",
                                                     "VIR CAP SERVICES": "justified"}                     # 3/3
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Journal des achats" in p.subject       # journal-only reminder, as today
    assert not any(s.tool == "version_a_confirmer" for s in _trace(db, case))


def test_pending_rectificative_alone_is_a_clear_cabinet_status_not_a_failure(db, seeded, monkeypatch):
    """Defect 2 (v1.8): nothing to ask the client, a version to confirm -> ok=True (no « IA indisponible », not a
    breakdown), no proposal, status line with a stable prefix for B's run_analysis_job and the queue."""
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + [RECT, A102])
    out = _run(db, case)
    assert pending(db, case) == []                                          # never asked of the client
    assert out.ok and out.llm_used and out.proposal_ids == []
    assert out.error == (f"{WAITING_CABINET_PREFIX}confirmer la version de A-103 (rectificatif A-103-R reçu) "
                         "(aucune demande au client)")
    assert any(s.tool == "attente_cabinet" for s in _trace(db, case))
    assert not any(s.tool == "complete_par_regle" for s in _trace(db, case))   # no fallback ran


def test_model_intro_about_the_pending_version_never_reaches_the_client(db, seeded, monkeypatch):
    """Defect 1 (v1.8, real qwen3): the intro said « Veuillez confirmer la version de la facture A-103-R… ».
    The code drops the intro (template) when it mentions a document waiting for the cabinet's decision."""
    install_fake_model(monkeypatch, intro="Veuillez confirmer la version de la facture A-103-R et nous renvoyer "
                                          "votre journal des achats corrigé.")
    case = make_case(db, seeded, START + [J1])
    _run(db, case)
    add(db, seeded, case, [RECT, A102])
    _run(db, case)
    [p] = pending(db, case)
    assert p.kind == "reminder" and "D4" in p.body
    assert "A-103-R" not in p.body and "version" not in p.body.lower() and "rectifi" not in p.body.lower()
    assert "sont justifiées" not in p.body        # one line still waits for the cabinet: not « all justified »
    assert any("décision du cabinet" in s.output_summary and s.output_summary.startswith("Proposition reminder")
               for s in _trace(db, case))


def test_cabinet_mention_unit():
    from app.agent import compose
    f = compose.Facts("fr", "2026-11", [compose.Item("pending_version", number="A-103-R", old_number="A-103",
                                                     doc_name="A-103-R"),
                                        compose.Item("journal_conflict", candidates=["A-101"])],
                      0, [], {}, set(), {"A-103", "A-103-R", "A-101"}, set())
    assert compose.cabinet_mention(f, "Merci de confirmer la facture A-103.")
    assert compose.cabinet_mention(f, "Please confirm which version applies.")
    assert compose.cabinet_mention(f, "Merci de nous renvoyer le journal corrigé (A-101).") is None
    f.items[0] = compose.Item("pending_photo", doc_name="Photo_facture_Sahel.jpg")
    assert compose.cabinet_mention(f, "Votre photo est floue.")
    assert compose.cabinet_mention(f, "Merci de nous renvoyer le journal corrigé.") is None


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
