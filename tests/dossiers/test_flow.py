"""Approval flow proofs (owner: B — baseline by A). The stub agent creates one pending proposal."""
from __future__ import annotations

import json

from sqlalchemy import func, select

from app.core.models import Case, Event, Message
from app.dossiers import service
from tests.conftest import login
from tests.core.test_security import PDF

import pytest  # noqa: E402
from tests.agent.fakes import install_fake_model  # noqa: E402


@pytest.fixture(autouse=True)
def _fake_model(monkeypatch):
    """Real agent + reactive fake model (no network): the case gets a real pending proposal (REQUESTS-C #1)."""
    install_fake_model(monkeypatch)


def _case_with_pending_proposal(c, cs):
    case_id = c.post("/api/cases", data={"request_text": "Novembre", "period": "2026-11"},
                     headers={"X-CSRF-Token": cs}).json()["id"]
    c.post(f"/api/cases/{case_id}/documents", files={"files": ("f.pdf", PDF, "application/pdf")},
           headers={"X-CSRF-Token": cs})
    r = c.post(f"/api/cases/{case_id}/analyze", headers={"X-CSRF-Token": cs})  # TestClient runs background tasks
    assert r.status_code == 200, r.text
    return case_id


def test_approve_twice_gives_one_message(seeded, make_client, db):
    sami, expert = make_client(), make_client()
    cs = login(sami, "sami")
    ce = login(expert, "expert")
    case_id = _case_with_pending_proposal(sami, cs)
    view = expert.get(f"/api/cases/{case_id}").json()
    assert view["case"]["status"] == "waiting_validation"
    p = next(p for p in view["proposals"] if p["status"] == "pending")
    # the client never sees the pending draft
    assert "proposals" not in sami.get(f"/api/cases/{case_id}").json() or \
        sami.get(f"/api/cases/{case_id}").json()["proposals"] == []
    assert sami.get("/api/inbox").json() == []
    body = {"action": "approve", "seen_content_hash": p["content_hash"]}
    r1 = expert.post(f"/api/cases/{case_id}/proposals/{p['id']}/decision", json=body, headers={"X-CSRF-Token": ce})
    r2 = expert.post(f"/api/cases/{case_id}/proposals/{p['id']}/decision", json=body, headers={"X-CSRF-Token": ce})
    assert r1.status_code == 200 and r2.status_code == 409
    assert db.execute(select(func.count(Message.id))).scalar_one() == 1
    assert len(sami.get("/api/inbox").json()) == 1


def test_reject_has_no_effect(seeded, make_client, db):
    sami, expert = make_client(), make_client()
    cs, ce = login(sami, "sami"), login(expert, "expert")
    case_id = _case_with_pending_proposal(sami, cs)
    p = next(p for p in expert.get(f"/api/cases/{case_id}").json()["proposals"] if p["status"] == "pending")
    r = expert.post(f"/api/cases/{case_id}/proposals/{p['id']}/decision",
                    json={"action": "reject", "seen_content_hash": p["content_hash"]}, headers={"X-CSRF-Token": ce})
    assert r.status_code == 400  # reason required
    r = expert.post(f"/api/cases/{case_id}/proposals/{p['id']}/decision",
                    json={"action": "reject", "seen_content_hash": p["content_hash"], "reason": "Ton trop sec"},
                    headers={"X-CSRF-Token": ce})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert r.json()["case_status"] == "analyzing"                       # back to review: analysis relaunched
    assert db.execute(select(func.count(Message.id))).scalar_one() == 0
    assert sami.get("/api/inbox").json() == []                          # nothing reaches the client
    ev = db.execute(select(Event).where(Event.case_id == case_id, Event.action == "case.status")
                    .order_by(Event.seq)).scalars().all()
    moves = [json.loads(e.inputs_json)["to"] for e in ev]
    assert moves[-3:-1] == ["manual_review", "analyzing"]              # rejected -> manual review -> analysing


def test_reject_then_new_proposal_then_one_message(seeded, make_client, db):
    """Recette §10: refuse a reminder -> client inbox empty; the analysis restarts by itself and a NEW proposal
    appears at the current revision (the agent can read the refusal reason); approving it twice -> 1 message."""
    sami, expert = make_client(), make_client()
    cs, ce = login(sami, "sami"), login(expert, "expert")
    case_id = _case_with_pending_proposal(sami, cs)
    old = next(p for p in expert.get(f"/api/cases/{case_id}").json()["proposals"] if p["status"] == "pending")
    r = expert.post(f"/api/cases/{case_id}/proposals/{old['id']}/decision",
                    json={"action": "reject", "seen_content_hash": old["content_hash"], "reason": "Trop long"},
                    headers={"X-CSRF-Token": ce})
    assert r.status_code == 200
    assert sami.get("/api/inbox").json() == []

    v = expert.get(f"/api/cases/{case_id}").json()                      # TestClient ran the background analysis
    assert v["case"]["status"] == "waiting_validation"
    by_status = {}
    for p in v["proposals"]:
        by_status.setdefault(p["status"], []).append(p)
    assert [p["id"] for p in by_status["rejected"]] == [old["id"]]
    [new] = by_status["pending"]
    assert new["id"] != old["id"] and new["revision"] == v["case"]["revision"]
    case = db.get(Case, case_id)
    db.refresh(case)
    rej = service.last_rejection(db, case)
    assert rej["proposal_id"] == old["id"] and rej["reason"] == "Trop long" and rej["kind"] == old["kind"]

    body = {"action": "approve", "seen_content_hash": new["content_hash"]}
    r1 = expert.post(f"/api/cases/{case_id}/proposals/{new['id']}/decision", json=body, headers={"X-CSRF-Token": ce})
    r2 = expert.post(f"/api/cases/{case_id}/proposals/{new['id']}/decision", json=body, headers={"X-CSRF-Token": ce})
    assert r1.status_code == 200 and r2.status_code == 409
    assert db.execute(select(func.count(Message.id)).where(Message.case_id == case_id)).scalar_one() == 1
    assert len(sami.get("/api/inbox").json()) == 1
    assert service.last_rejection(db, case) is None                     # the last word is now an approval


def test_new_document_makes_proposal_stale(seeded, make_client, db):
    sami, expert = make_client(), make_client()
    cs, ce = login(sami, "sami"), login(expert, "expert")
    case_id = _case_with_pending_proposal(sami, cs)
    p = next(p for p in expert.get(f"/api/cases/{case_id}").json()["proposals"] if p["status"] == "pending")
    # client adds a document after the proposal was computed
    sami.post(f"/api/cases/{case_id}/documents", files={"files": ("g.pdf", PDF + b" ", "application/pdf")},
              headers={"X-CSRF-Token": cs})
    r = expert.post(f"/api/cases/{case_id}/proposals/{p['id']}/decision",
                    json={"action": "approve", "seen_content_hash": p["content_hash"]}, headers={"X-CSRF-Token": ce})
    assert r.status_code == 409
    assert db.execute(select(func.count(Message.id))).scalar_one() == 0   # nothing sent
    assert sami.get("/api/inbox").json() == []


def test_edited_text_is_what_gets_sent(seeded, make_client):
    sami, expert = make_client(), make_client()
    cs, ce = login(sami, "sami"), login(expert, "expert")
    case_id = _case_with_pending_proposal(sami, cs)
    p = next(p for p in expert.get(f"/api/cases/{case_id}").json()["proposals"] if p["status"] == "pending")
    expert.post(f"/api/cases/{case_id}/proposals/{p['id']}/decision",
                json={"action": "approve", "seen_content_hash": p["content_hash"], "body": "Texte corrigé"},
                headers={"X-CSRF-Token": ce})
    assert sami.get("/api/inbox").json()[0]["body"] == "Texte corrigé"


def test_duplicate_upload_not_counted_twice(seeded, make_client):
    sami = make_client()
    cs = login(sami, "sami")
    case_id = sami.post("/api/cases", data={"request_text": "x"}, headers={"X-CSRF-Token": cs}).json()["id"]
    for _ in range(2):
        sami.post(f"/api/cases/{case_id}/documents", files={"files": ("f.pdf", PDF, "application/pdf")},
                  headers={"X-CSRF-Token": cs})
    docs = sami.get(f"/api/cases/{case_id}").json()["documents"]
    assert [d["status"] for d in docs] == ["active", "duplicate"]


def test_stale_revision_blocks_agent_proposal(seeded, db):
    from app.core.models import Case
    from app.core.models import ProposalKind
    users = seeded["users"]
    case = service.create_case(db, users["sami"], "x", "2026-11")
    try:
        service.create_proposal(db, case, ProposalKind.REMINDER, "s", "b", revision=case.revision + 5)
        raise AssertionError("should be stale")
    except service.StaleRevision:
        pass
    assert db.get(Case, case.id) is not None
