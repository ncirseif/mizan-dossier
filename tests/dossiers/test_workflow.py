"""Case lifecycle, restart, concurrency, priority (owner: B). The real agent (C) is replaced by a fake that
creates the proposal we want, through the public create_proposal() only."""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.core.contracts import AnalysisOutcome, CaseSummary, DecisionIn
from app.core.db import SessionLocal, make_engine
from app.core.models import Case, CaseStatus, Event, Message, Proposal, ProposalKind, ProposalStatus, User
from app.dossiers import checks, service
from tests.core.test_security import PDF

S = CaseStatus


@pytest.fixture()
def fake_agent(monkeypatch):
    """fake_agent.kind = what the next analysis proposes (None = fails like an LLM outage)."""
    import app.agent.service as agent

    class Fake:
        kind: str | None = ProposalKind.REMINDER
        llm_used: bool = True

        def __call__(self, db, case_id, revision):
            if self.kind is None:
                return AnalysisOutcome(case_id=case_id, revision=revision, ok=False, error="LLM indisponible")
            case = db.get(Case, case_id)
            p = service.create_proposal(db, case, self.kind, f"Sujet {self.kind}", "Corps", revision=revision)
            return AnalysisOutcome(case_id=case_id, revision=revision, ok=True, proposal_ids=[p.id],
                                   llm_used=self.llm_used)

    fake = Fake()
    monkeypatch.setattr(agent, "run_analysis", fake)
    return fake


def _analyze(db, user, case):
    rev = service.mark_analyzing(db, user, case)
    assert case.status == S.ANALYZING
    service.run_analysis_job(case.id, rev)
    db.expire_all()
    return db.get(Case, case.id)


def _pending(db, case):
    return db.execute(select(Proposal).where(Proposal.case_id == case.id,
                                             Proposal.status == ProposalStatus.PENDING)).scalar_one()


def _approve(db, user, case, p):
    return service.decide(db, user, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))


# ---- 6. State machine -------------------------------------------------------------------------------
def test_full_lifecycle_and_restart(db, seeded, fake_agent):
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = service.create_case(db, sami, "Novembre", "2026-11")
    service.add_document(db, sami, case, "f.pdf", PDF)
    assert case.status == S.RECEIVED

    case = _analyze(db, expert, case)
    assert case.status == S.WAITING_VALIDATION                       # reminder waits for the accountant
    _approve(db, expert, case, _pending(db, case))
    assert case.status == S.WAITING_DOCUMENTS                        # reminder sent, waiting for the client

    service.add_document(db, sami, case, "g.pdf", PDF + b" ")         # client answers
    assert case.status == S.RECEIVED
    fake_agent.kind = ProposalKind.SUMMARY
    case = _analyze(db, expert, case)
    assert case.status == S.WAITING_VALIDATION
    _approve(db, expert, case, _pending(db, case))
    assert case.status == S.DONE

    # every change is audited
    moves = [e.inputs_json for e in db.execute(select(Event).where(Event.case_id == case.id,
                                                                   Event.action == "case.status")).scalars()]
    assert len(moves) == 7

    # "restart": a brand-new engine + session reads the same state from disk
    case_id = case.id
    db.close()
    eng = make_engine()
    try:
        s2 = sessionmaker(bind=eng)()
        again = s2.get(Case, case_id)
        assert again.status == S.DONE and again.revision == 3
        assert s2.execute(select(func.count(Message.id))).scalar_one() == 2
        s2.close()
    finally:
        eng.dispose()


def test_reject_goes_to_manual_review(db, seeded, fake_agent):
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = service.create_case(db, sami, "x", "2026-11")
    case = _analyze(db, expert, case)
    p = _pending(db, case)
    service.decide(db, expert, case, p.id, DecisionIn(action="reject", seen_content_hash=p.content_hash,
                                                      reason="Montant à revoir"))
    assert case.status == S.MANUAL_REVIEW and "Montant à revoir" in case.status_reason
    # from manual review the accountant can relaunch the analysis
    case = _analyze(db, expert, case)
    assert case.status == S.WAITING_VALIDATION


def test_llm_down_goes_to_manual_review(db, seeded, fake_agent):
    fake_agent.kind = None
    case = service.create_case(db, seeded["users"]["sami"], "x", "2026-11")
    case = _analyze(db, seeded["users"]["expert"], case)
    assert case.status == S.MANUAL_REVIEW and case.status_reason == "LLM indisponible"


def test_illegal_transitions_are_refused(db, seeded):
    case = service.create_case(db, seeded["users"]["sami"], "x", "2026-11")
    with pytest.raises(service.IllegalTransition):
        service.set_status(db, case, S.DONE, "test")                 # received -> done: never
    case.status = S.DONE
    with pytest.raises(service.Conflict):
        service.mark_analyzing(db, seeded["users"]["expert"], case)  # done is closed
    for new in (S.ANALYZING, S.WAITING_VALIDATION, S.WAITING_DOCUMENTS, S.MANUAL_REVIEW):
        with pytest.raises(service.IllegalTransition):
            service.set_status(db, case, new, "test")
    service.set_status(db, case, S.RECEIVED, "test")                 # only a new piece reopens a closed case


def test_no_decision_while_analyzing(db, seeded, fake_agent):
    expert = seeded["users"]["expert"]
    case = service.create_case(db, seeded["users"]["sami"], "x", "2026-11")
    case = _analyze(db, expert, case)
    p = _pending(db, case)
    service.mark_analyzing(db, expert, case)
    with pytest.raises(service.Conflict):
        _approve(db, expert, case, p)
    db.rollback()
    assert db.execute(select(func.count(Message.id))).scalar_one() == 0


def test_analysis_interrupted_by_restart_is_recovered(db, seeded):
    expert = seeded["users"]["expert"]
    case = service.create_case(db, seeded["users"]["sami"], "x", "2026-11")
    service.mark_analyzing(db, expert, case)                         # ... and the server stops here
    with pytest.raises(service.Conflict):
        service.mark_analyzing(db, expert, case)                     # still running: refused
    assert service.recover_interrupted_analyses(db) == 1
    db.refresh(case)
    assert case.status == S.MANUAL_REVIEW and "interrompue" in case.status_reason
    assert service.mark_analyzing(db, expert, case) == case.revision  # can be relaunched


def test_stuck_analysis_can_be_relaunched_after_timeout(db, seeded):
    expert = seeded["users"]["expert"]
    case = service.create_case(db, seeded["users"]["sami"], "x", "2026-11")
    service.mark_analyzing(db, expert, case)
    case.updated_at = datetime.now(timezone.utc) - timedelta(minutes=30)
    db.commit()
    service.mark_analyzing(db, expert, case)
    assert case.status == S.ANALYZING


# ---- 9. Concurrency -----------------------------------------------------------------------------------
def test_two_parallel_approvals_give_exactly_one_message(db, seeded, fake_agent):
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = service.create_case(db, sami, "x", "2026-11")
    case = _analyze(db, expert, case)
    p = _pending(db, case)
    case_id, p_id, h, expert_id = case.id, p.id, p.content_hash, expert.id

    barrier = threading.Barrier(2)
    results: list[str] = []

    def click():
        s = SessionLocal()
        try:
            u, c = s.get(User, expert_id), s.get(Case, case_id)
            barrier.wait()
            service.decide(s, u, c, p_id, DecisionIn(action="approve", seen_content_hash=h))
            results.append("ok")
        except service.Conflict:
            s.rollback()
            results.append("409")
        except Exception as e:  # noqa: BLE001
            s.rollback()
            results.append(f"error {type(e).__name__}: {e}")
        finally:
            s.close()

    threads = [threading.Thread(target=click) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert sorted(results) == ["409", "ok"], results
    db.expire_all()
    assert db.execute(select(func.count(Message.id)).where(Message.proposal_id == p_id)).scalar_one() == 1


# ---- 8. Priority ----------------------------------------------------------------------------------------
def _summary(id_, status, due=None, created=datetime(2026, 12, 1, 9, 0)):
    return CaseSummary(id=id_, client_id=1, client_name="X", lang="fr", status=status, client_status="received",
                       revision=1, due_date=due, created_at=created, updated_at=created)


def test_priority_due_date_then_age_closed_last():
    today = date(2026, 12, 5)
    a = _summary(1, "received", due=date(2026, 12, 6))
    b = _summary(2, "waiting_validation", due=date(2026, 12, 20))
    c = _summary(3, "received", due=date(2026, 12, 3))               # overdue
    d = _summary(4, "received", created=datetime(2026, 11, 20, 8, 0))  # no due date, no period, oldest
    e = _summary(5, "received", created=datetime(2026, 11, 25, 8, 0))
    f = _summary(6, "done", due=date(2026, 12, 1))                   # closed: always last
    ranked = checks.prioritize([a, b, c, d, e, f], today=today)
    assert [s.id for s in ranked] == [3, 1, 2, 4, 5, 6]
    assert [s.priority_rank for s in ranked] == [1, 2, 3, 4, 5, 6]
    assert ranked[0].priority_reason.startswith("échéance le 03/12 (en retard de 2 j)")
    assert "demain" in ranked[1].priority_reason
    assert "attend votre validation" in ranked[2].priority_reason
    assert ranked[3].priority_reason.startswith("sans échéance")
    assert ranked[5].priority_reason.startswith("terminé")


def test_priority_reason_reads_in_5_seconds():
    today = date(2026, 12, 5)
    s = _summary(1, "waiting_validation", due=date(2026, 12, 10))
    s.counters.conflict, s.counters.journal_open, s.counters.missing = 1, 1, 1
    t = _summary(2, "received")
    t.period = "2026-11"                                              # no due date -> 28/12 by default
    r = {x.id: x.priority_reason for x in checks.prioritize([s, t], today=today, client_replied={1})}
    assert r[1].startswith("échéance le 10/12 (dans 5 j) · 2 écarts à traiter · 1 pièce manquante · "
                           "réponse client reçue · attend votre validation")
    assert r[2].startswith("échéance le 28/12 (dans 23 j) — par défaut : déclaration du 28")
    assert checks.default_due("2026-12") == date(2027, 1, 28) and checks.default_due("le mois dernier") is None


def test_list_cases_is_prioritized(db, seeded, fake_agent):
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    first = service.create_case(db, sami, "ancien", "2026-11", due_date=date(2026, 12, 31))
    second = service.create_case(db, sami, "récent", "2026-11", due_date=date(2026, 12, 10))
    third = service.create_case(db, sami, "sans période", None)
    ranked = service.list_cases(db, expert)
    assert [s.id for s in ranked] == [second.id, first.id, third.id]
    assert ranked[0].priority_reason.startswith("échéance le 10/12")


def test_client_reply_after_reminder_is_shown_in_the_queue(db, seeded, fake_agent):
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = service.create_case(db, sami, "x", "2026-11")
    case = _analyze(db, expert, case)
    _approve(db, expert, case, _pending(db, case))                    # reminder sent to the client
    assert "réponse client reçue" not in service.list_cases(db, expert)[0].priority_reason
    service.add_document(db, sami, case, "reponse.pdf", PDF)
    db.commit()
    assert "réponse client reçue" in service.list_cases(db, expert)[0].priority_reason


# ---- F10: two independent cases (Sami / Leila) ------------------------------------------------------------
def _snapshot(db, case_id):
    db.expire_all()
    c = db.get(Case, case_id)
    props = sorted((p.id, p.status) for p in db.execute(select(Proposal).where(Proposal.case_id == case_id)).scalars())
    msgs = db.execute(select(func.count(Message.id)).where(Message.case_id == case_id)).scalar_one()
    return c.revision, c.status, props, msgs, checks.counters(db, c).model_dump()


def test_two_clients_cases_are_independent(db, seeded, fake_agent, make_client):
    from tests.conftest import login
    sami, leila, expert = seeded["users"]["sami"], seeded["users"]["leila"], seeded["users"]["expert"]
    cs = _analyze(db, expert, service.create_case(db, sami, "Sami novembre", "2026-11"))
    cl = _analyze(db, expert, service.create_case(db, leila, "Leila novembre", "2026-11"))
    before = _snapshot(db, cl.id)

    _approve(db, expert, cs, _pending(db, cs))                         # approve in Sami's case
    assert _snapshot(db, cl.id) == before
    service.add_document(db, sami, db.get(Case, cs.id), "f.pdf", PDF)  # Sami uploads
    db.commit()
    assert _snapshot(db, cl.id) == before
    cs = _analyze(db, expert, db.get(Case, cs.id))
    p = _pending(db, cs)
    service.decide(db, expert, cs, p.id, DecisionIn(action="reject", seen_content_hash=p.content_hash,
                                                    reason="Ton à revoir"))
    assert _snapshot(db, cl.id) == before                              # reject in Sami's case: Leila untouched

    # and the other way round: deciding in Leila's case never touches Sami's
    sami_before = _snapshot(db, cs.id)
    _approve(db, expert, db.get(Case, cl.id), _pending(db, cl))
    assert _snapshot(db, cs.id) == sami_before

    # Leila never sees anything of Sami's case
    c = make_client()
    login(c, "leila")
    assert c.get(f"/api/cases/{cs.id}").status_code == 404
    assert c.get(f"/api/cases/{cs.id}/messages").status_code == 404
    assert [x["id"] for x in c.get("/api/cases").json()] == [cl.id]
    assert all(m.get("case_id", cl.id) == cl.id for m in c.get("/api/inbox").json())


def test_summary_tells_whether_last_analysis_used_the_model(db, seeded, fake_agent):
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = service.create_case(db, sami, "x", "2026-11")
    assert service.build_case_view(db, expert, case).case.llm_used is None     # never analysed
    case = _analyze(db, expert, case)
    assert service.build_case_view(db, expert, case).case.llm_used is True
    _approve(db, expert, case, _pending(db, case))
    db.expire_all()
    case = db.get(Case, case.id)
    fake_agent.llm_used = False                                                 # stub / fallback ran
    case = _analyze(db, expert, case)
    assert service.build_case_view(db, expert, case).case.llm_used is False   # the LAST analysis counts
    assert [s.llm_used for s in service.list_cases(db, expert)] == [False]
    # internal detail: the client never sees it
    assert service.build_case_view(db, sami, case).case.llm_used is None
    assert [s.llm_used for s in service.list_cases(db, sami)] == [None]
