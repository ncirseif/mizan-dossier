"""Acceptance proofs for the README table (owner: B): F8 restart and audit content."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.contracts import DecisionIn
from app.core.db import make_engine
from app.core.models import Case, Event, ProposalKind, User
from app.dossiers import checks, journal, service
from tests.dossiers.factory import (A101, A102, A103_R, A103_V1, BANK, add_bank, add_doc, add_invoice, keep_version,
                                    new_case)
from tests.dossiers.test_journal import DEMO, xlsx_rows

SECRET_BODY = "Corps-du-message-confidentiel-7f3a"


def _full_case(db, seeded):
    return _scenario(db, seeded)[0]


def _scenario(db, seeded):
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
    keep_version(db, case, a103r, "TTC corrigé, vérifié par le cabinet")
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
    return case, analyse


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


# ---- v1.7 recette additions ---------------------------------------------------------------------------------
def test_new_piece_after_approved_summary_reopens_case_and_blocks_export(db, seeded):
    """A piece arrives AFTER the summary was approved: the approved summary stays (and stays in the client's
    inbox), the case goes back to analysis, and no export is allowed until a new summary is approved."""
    from fastapi import HTTPException

    from app.core.models import Export, Message, Proposal, ProposalStatus
    from tests.core.test_security import PDF
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case, analyse = _scenario(db, seeded)
    assert case.status == "done"
    approved = db.execute(select(Proposal).where(Proposal.case_id == case.id, Proposal.kind == ProposalKind.SUMMARY,
                                                 Proposal.status == ProposalStatus.APPROVED)).scalar_one()

    service.add_document(db, sami, case, "Facture_tardive.pdf", PDF)
    db.refresh(approved)
    assert case.status == "received" and "rouvert" in case.status_reason           # back to analysis
    assert approved.status == ProposalStatus.APPROVED                              # the approved summary stays
    assert db.query(Message).filter(Message.case_id == case.id).count() == 1        # nothing removed, nothing sent
    allowed, why = service.export_allowed(db, case)
    assert allowed is False and "nouvelle synthèse" in why

    analyse()                                                                      # analysis of the new revision
    p = service.create_proposal(db, case, ProposalKind.EXPORT, "Export", "CSV", case.revision)
    db.commit()
    with pytest.raises(HTTPException) as e:
        service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))
    assert e.value.status_code == 409 and "Export bloqué" in e.value.detail
    db.refresh(p)
    assert p.status == ProposalStatus.PENDING and db.query(Export).count() == 0       # nothing written

    s = service.create_proposal(db, case, ProposalKind.SUMMARY, "Synthèse", SECRET_BODY + " v3", case.revision)
    db.commit()
    service.set_status(db, case, "analyzing", "test")
    service.set_status(db, case, "waiting_validation", "agent")
    service.decide(db, expert, case, s.id, DecisionIn(action="approve", seen_content_hash=s.content_hash))
    assert case.status == "done" and service.export_allowed(db, case) == (True, None)
    p = service.create_proposal(db, case, ProposalKind.EXPORT, "Export", "CSV", case.revision)
    db.commit()
    out = service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))
    assert out.export_id is not None


def test_unpaid_invoice_in_journal_is_informative_and_asks_nothing(db, seeded, make_client, monkeypatch, tmp_path):
    """A journal entry without any debit (invoice not paid yet) -> `no_debit`: shown, not an open gap, and the
    agent asks the client nothing for it (3/3 + journal OK -> the summary is proposed, not a reminder)."""
    from openpyxl import load_workbook

    from app.core.models import Proposal, ProposalStatus
    from tests.agent.fakes import install_fake_model
    from tests.conftest import login
    install_fake_model(monkeypatch)
    wb = load_workbook(DEMO / "02-reponse" / "journal_achats_novembre_v2.xlsx")
    wb.active.append(["27/11/2026", "Fournisseur Non Payé Démo", "Z-9", "50,000", "TND"])
    jpath = tmp_path / "journal_achats_novembre_v3.xlsx"
    wb.save(jpath)

    sami = seeded["users"]["sami"]
    case = service.create_case(db, sami, "Novembre", period="2026-11")
    for f in [DEMO / "01-depart" / "releve_bancaire_novembre.csv", DEMO / "01-depart" / "Facture_A-101_Atlas.pdf",
              DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf",
              DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf", jpath]:
        service.add_document(db, sami, case, f.name, f.read_bytes())
    db.commit()
    acc = make_client()
    tok = login(acc, "expert")
    assert acc.post(f"/api/cases/{case.id}/analyze", headers={"X-CSRF-Token": tok}).status_code == 200

    v = acc.get(f"/api/cases/{case.id}").json()
    c = v["case"]["counters"]
    assert (c["justified"], c["bank_lines_in_scope"], c["journal_lines"], c["journal_open"]) == (3, 3, 4, 0)
    unpaid = next(j for j in v["journal_lines"] if j["active"] and "Non Payé" in j["supplier"])
    assert unpaid["status"] == "no_debit" and unpaid["bank_line_id"] is None
    db.expire_all()
    assert not [a for a in checks.case_alerts(db, db.get(Case, case.id)) if a["type"] == "journal_conflict"]
    pending = db.execute(select(Proposal).where(Proposal.case_id == case.id,
                                                Proposal.status == ProposalStatus.PENDING)).scalars().all()
    assert [p.kind for p in pending] == [ProposalKind.SUMMARY]                     # no reminder for an unpaid invoice
    assert "Non Payé" not in pending[0].body and "Z-9" not in pending[0].body
