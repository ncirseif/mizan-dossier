"""Acceptance proofs for the README table (owner: B): F8 restart and audit content."""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.contracts import DecisionIn
from app.core.db import make_engine
from app.core.models import Case, Event, ProposalKind, User
from app.dossiers import checks, journal, service
from tests.dossiers.factory import A101, A102, A103_R, A103_V1, BANK, add_bank, add_doc, add_invoice, new_case
from tests.dossiers.test_journal import DEMO, xlsx_rows

SECRET_BODY = "Corps-du-message-confidentiel-7f3a"


def _full_case(db, seeded):
    """Real scenario: 3/3 justified, old A-103 superseded, photo duplicate, journal v1 gap then corrected by the
    accountant, one rejected and one approved proposal."""
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = new_case(db, sami)
    lines = add_bank(db, case, sami, BANK)
    a101 = add_invoice(db, case, sami, **A101)
    add_invoice(db, case, sami, **A103_V1)
    a102 = add_invoice(db, case, sami, **A102)
    add_invoice(db, case, sami, name="Photo.jpg", mime="image/jpeg", **A102)
    a103r = add_invoice(db, case, sami, **A103_R)
    jdoc = add_doc(db, case, sami, name="journal.xlsx", family="journal")
    jl = journal.import_journal(db, case, jdoc, xlsx_rows(DEMO / "01-depart" / "journal_achats_novembre.xlsx"))
    db.commit()
    journal.correct_journal_line(db, expert, case, jl[2].id, "596,000", "Vérifié sur A-103-R")

    def analyse():
        checks.classify_scope(db, case)
        checks.resolve_versions(db, case)
        for line, doc in zip(lines[:3], (a101, a102, a103r)):
            checks.check_link(db, case, line.id, doc.id, "rapprochement")
        journal.check_journal(db, case)

    analyse()
    p = service.create_proposal(db, case, ProposalKind.SUMMARY, "Synthèse", SECRET_BODY, case.revision)
    db.commit()
    service.decide(db, expert, case, p.id, DecisionIn(action="reject", seen_content_hash=p.content_hash,
                                                      reason="Ton à revoir"))
    p = service.create_proposal(db, case, ProposalKind.SUMMARY, "Synthèse", SECRET_BODY + " v2", case.revision)
    db.commit()
    service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))
    return case


def test_f8_restart_same_sqlite_file_gives_identical_case(db, seeded):
    """Recette 5: a brand-new engine/connection on the same SQLite file sees exactly the same statuses,
    decisions, proofs (fields, checks, links, journal) and totals."""
    case = _full_case(db, seeded)
    expert_id, case_id = seeded["users"]["expert"].id, case.id
    before = service.build_case_view(db, db.get(User, expert_id), case).model_dump(mode="json")
    assert before["totals"]["total_payable"] == 2_026_000 and before["case"]["status"] == "done"
    assert before["case"]["counters"]["justified"] == 3 and before["case"]["counters"]["journal_open"] == 0
    db.close()

    eng = make_engine()
    try:
        s2 = sessionmaker(bind=eng)()
        after = service.build_case_view(s2, s2.get(User, expert_id), s2.get(Case, case_id)).model_dump(mode="json")
        s2.close()
    finally:
        eng.dispose()
    diff = {k: (before["case"][k], after["case"][k]) for k in before["case"] if before["case"][k] != after["case"][k]}  # noqa: E501
    assert after == before, diff
    assert sorted(p["status"] for p in after["proposals"]) == ["approved", "rejected"]
    assert len(after["messages"]) == 1 and len(after["journal_lines"]) == 4


def test_audit_events_have_actor_time_inputs_and_no_raw_text(db, seeded):
    """Recette 7: every journal / correction / decision event has an actor, a time and structured inputs, and
    never carries document text or the message body."""
    case = _full_case(db, seeded)
    events = list(db.execute(select(Event).where(Event.case_id == case.id).order_by(Event.seq)).scalars())
    actions = {e.action for e in events}
    assert {"journal.imported", "journal.corrected", "proposal.rejected", "proposal.approved"} <= actions
    for e in events:
        assert e.actor and (e.actor in ("agent", "system") or e.actor.startswith("user:")), e.action
        datetime.fromisoformat(e.ts)                                     # parseable time
        assert isinstance(json.loads(e.inputs_json), dict), e.action
        blob = e.inputs_json + e.result
        assert SECRET_BODY not in blob, e.action                         # message body never in the audit
        for raw in ("Services Cap Démo", "Atelier Atlas Démo", "Papier Sahel Démo", "1 191,000"):
            assert raw not in blob, (e.action, raw)                      # document / journal text never either
    corr = next(e for e in events if e.action == "journal.corrected")
    ins = json.loads(corr.inputs_json)
    assert ins["old_millimes"] == 696_000 and ins["new_millimes"] == 596_000 and corr.actor.startswith("user:")
    dec = next(e for e in events if e.action == "proposal.approved")
    assert dec.actor.startswith("user:")
