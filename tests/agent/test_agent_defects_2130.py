"""The 3 defects seen in the full test of 21:30 (team/ETAT-2130.md). Owner: C. Fake model, no network."""
from __future__ import annotations

from sqlalchemy import select

from app.agent.service import run_analysis
from app.core.models import Document, DocStatus
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import (DEMO, START, add, confirm_rectificative, links_by_label, make_case,
                                             pending)

REQ = "Choufli novembre, chnouma les factures elli ne9sin ?"
ANSWER = [DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf", DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"]


def _run(db, case):
    db.refresh(case)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    return out


# 1. photo « à vérifier » ≠ photo illisible ---------------------------------------------------------
def test_photo_to_check_is_never_called_unreadable_but_a_blurred_photo_is(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + [DEMO / "02-reponse" / "Photo_facture_Sahel.jpg",
                                          DEMO / "tests" / "Photo_illisible.jpg"], request=REQ)
    _run(db, case)
    [p] = pending(db, case)
    assert "Photo_facture_Sahel.jpg" not in p.body                    # waiting for the cabinet: not asked
    assert "Photo_illisible.jpg" in p.body and "lisible" in p.body     # truly blurred: copy requested
    assert links_by_label(db, case)["PRLV SAHEL PAP"].status == "review"
    blurred = db.execute(select(Document).where(Document.original_name == "Photo_illisible.jpg")).scalar_one()
    assert blurred.status == DocStatus.UNREADABLE


# 2. subject built by the code, never the client's raw text ------------------------------------------
def test_subject_is_built_by_the_code_from_kind_and_period(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, subject=REQ)                      # the model copies the client's text
    case = make_case(db, seeded, START, request=REQ, period=None)
    _run(db, case)
    [p] = pending(db, case)
    assert p.subject == "Pièces manquantes et écarts — novembre 2026"
    add(db, seeded, case, ANSWER)
    _run(db, case)
    confirm_rectificative(db, seeded, case)
    _run(db, case)
    [p] = pending(db, case)
    assert p.subject == "Dossier complet — novembre 2026" and "Choufli" not in p.subject


def test_subject_in_the_case_language(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, subject="Choufli")
    for lang, expected in (("en", "Missing documents and differences — November 2026"),
                           ("ar", "وثائق ناقصة وفوارق — نوفمبر 2026")):
        case = make_case(db, seeded, START, request="November 2026 / نوفمبر 2026", lang=lang, period="2026-11")
        _run(db, case)
        [p] = pending(db, case)
        assert p.subject == expected


# real-model finding (22:25): after a text-only answer, the nudge names the exact next call -------------------
def test_text_only_answer_gets_the_exact_next_call(db, seeded, monkeypatch):
    fake = install_fake_model(monkeypatch, mode="no_tools")
    case = make_case(db, seeded, START, request=REQ)
    seen = []
    orig = fake.__call__

    def spy(system, messages, tools, max_tokens, **kw):
        seen.append(messages[-1]["content"] if messages[-1]["role"] == "user" else "")
        return orig(system, messages, tools, max_tokens, **kw)
    monkeypatch.setattr("app.agent.llm._chat_openai", spy)
    _run(db, case)
    assert any("understand_request" in s for s in seen[1:])        # concrete next step, not a generic sentence


# 3. summary: the totals appear once (written by the code), never in the model's intro ----------------
def test_summary_totals_appear_once(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, intro="Votre dossier est complet : total payé 2 026,000 TND, HT 1 700,000 TND.")
    case = make_case(db, seeded, START + ANSWER, request=REQ)
    _run(db, case)
    confirm_rectificative(db, seeded, case)
    _run(db, case)
    [p] = pending(db, case)
    assert p.kind == "summary"
    assert p.body.count("026,000") == 1 and p.body.count("700,000") == 1
