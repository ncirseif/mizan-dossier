"""« L'expert confirme la version retenue » (cahier §2/§4) — owner: B. Real demo files, real agent + fake model
(no network), real routes. A rectificative never replaces the old version by itself: the bank line is « à vérifier »
until an accountant confirms one version, with a reason; then the analysis restarts by itself."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.models import Case, Document, DocStatus, Event
from app.dossiers import checks, service
from tests.conftest import login

DEMO = Path(__file__).resolve().parents[2] / "demo"
START = [DEMO / "01-depart" / "releve_bancaire_novembre.csv", DEMO / "01-depart" / "Facture_A-101_Atlas.pdf",
         DEMO / "01-depart" / "Facture_A-103_Cap.pdf", DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf",
         DEMO / "01-depart" / "journal_achats_novembre.xlsx"]
RECTIF = DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf"


@pytest.fixture(autouse=True)
def _fake_model(monkeypatch):
    from tests.agent.fakes import install_fake_model
    install_fake_model(monkeypatch)


def _case(db, user, files) -> Case:
    case = service.create_case(db, user, "Novembre", period="2026-11")
    for f in files:
        service.add_document(db, user, case, f.name, f.read_bytes())
    db.commit()
    return case


def _doc(db, case, name) -> Document:
    return db.execute(select(Document).where(Document.case_id == case.id,
                                             Document.original_name == name)).scalar_one()


def test_rectificative_is_to_verify_then_confirmed_3_of_3_journal_still_open(db, seeded, make_client):
    sami = seeded["users"]["sami"]
    case = _case(db, sami, START + [RECTIF])
    acc = make_client()
    tok = login(acc, "expert")
    assert acc.post(f"/api/cases/{case.id}/analyze", headers={"X-CSRF-Token": tok}).status_code == 200

    v = acc.get(f"/api/cases/{case.id}").json()
    c = v["case"]["counters"]
    assert (c["justified"], c["review"], c["bank_lines_in_scope"]) == (2, 1, 3)     # 2/3 + 1 « à vérifier »
    line = next(ln for ln in v["links"] if ln["status"] == "review")
    assert "rectificatif à confirmer" in line["reason"]
    docs = {d["name"] if "name" in d else d["original_name"]: d for d in v["documents"]}
    assert docs[RECTIF.name]["status"] == docs["Facture_A-103_Cap.pdf"]["status"] == "active"   # both visible
    assert not [p for p in v["proposals"] if p["status"] == "pending" and p["kind"] == "summary"]

    pairs = acc.get(f"/api/cases/{case.id}/versions").json()
    [pair] = pairs
    old, new = _doc(db, case, "Facture_A-103_Cap.pdf"), _doc(db, case, RECTIF.name)
    assert (pair["old_document_id"], pair["new_document_id"], pair["kind"]) == (old.id, new.id, "rectificative")
    ttc = next(f for f in pair["fields"] if f["field"] == "total_ttc")
    assert ttc["changed"] is True and ttc["a"] != ttc["b"]
    rev = v["case"]["revision"]

    url = f"/api/cases/{case.id}/documents/{new.id}/confirm-version"
    assert acc.post(url, data={"reason": "  "}, headers={"X-CSRF-Token": tok}).status_code in (400, 422)
    r = acc.post(url, data={"reason": "TTC corrigé 595,000 : rectificatif vérifié"}, headers={"X-CSRF-Token": tok})
    assert r.status_code == 200, r.text
    assert r.json()["superseded"] == [old.id] and r.json()["revision"] == rev + 1
    assert r.json()["status"] == "analyzing"

    v = acc.get(f"/api/cases/{case.id}").json()                    # TestClient ran the relaunched analysis
    c = v["case"]["counters"]
    assert (c["justified"], c["review"], c["bank_lines_in_scope"]) == (3, 0, 3)
    assert c["journal_open"] == 1                                     # the journal gap D4 is still open
    db.expire_all()
    assert db.get(Document, old.id).status == DocStatus.SUPERSEDED     # never deleted, still listed
    assert "décision du cabinet" in db.get(Document, old.id).status_reason
    assert acc.get(f"/api/cases/{case.id}/versions").json() == []
    assert v["totals"]["total_payable"] == 2_026_000
    ev = db.execute(select(Event).where(Event.case_id == case.id, Event.action == "version.confirmed")).scalar_one()
    ins = json.loads(ev.inputs_json)
    assert ev.actor.startswith("user:") and ins["keep_document_id"] == new.id
    assert ins["superseded_document_ids"] == [old.id] and ev.result.startswith("TTC corrigé")

    # double confirmation -> 409 (nothing left to decide)
    r = acc.post(url, data={"reason": "encore"}, headers={"X-CSRF-Token": tok})
    assert r.status_code == 409


def test_confirm_version_guards(db, seeded, make_client):
    sami, leila = seeded["users"]["sami"], seeded["users"]["leila"]
    case = _case(db, sami, START + [RECTIF])
    other = _case(db, leila, [DEMO / "01-depart" / "Facture_A-101_Atlas.pdf"])
    new = _doc(db, case, RECTIF.name)
    foreign = db.execute(select(Document).where(Document.case_id == other.id)).scalars().first()

    client = make_client()
    tok = login(client, "sami")
    r = client.post(f"/api/cases/{case.id}/documents/{new.id}/confirm-version", data={"reason": "moi"},
                    headers={"X-CSRF-Token": tok})
    assert r.status_code == 403                                       # a client never decides
    assert client.get(f"/api/cases/{case.id}/versions").status_code == 403

    acc = make_client()
    tok = login(acc, "expert")
    r = acc.post(f"/api/cases/{case.id}/documents/{foreign.id}/confirm-version", data={"reason": "x"},
                 headers={"X-CSRF-Token": tok})
    assert r.status_code == 404                                       # a version of another case
    assert acc.post(f"/api/cases/{case.id}/documents/{new.id}/confirm-version",
                    data={"reason": "x"}).status_code == 403          # no CSRF token
    a101 = _doc(db, case, "Facture_A-101_Atlas.pdf")                  # not part of any version pair
    r = acc.post(f"/api/cases/{case.id}/documents/{a101.id}/confirm-version", data={"reason": "x"},
                 headers={"X-CSRF-Token": tok})
    assert r.status_code == 409

    with pytest.raises(Exception) as e:                               # service level: client -> 403
        service.confirm_version(db, sami, case, new.id, "x")
    assert getattr(e.value, "status_code", None) == 403


def test_strict_duplicate_stays_automatic(db, seeded, make_client):
    """Photo/PDF or the same PDF twice: no decision asked, counted once (as before)."""
    sami = seeded["users"]["sami"]
    a102 = DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"
    case = _case(db, sami, [DEMO / "01-depart" / "releve_bancaire_novembre.csv", a102])
    service.add_document(db, sami, case, "copie.pdf", a102.read_bytes())      # same bytes
    acc = make_client()
    tok = login(acc, "expert")
    acc.post(f"/api/cases/{case.id}/analyze", headers={"X-CSRF-Token": tok})
    db.expire_all()
    assert checks.pending_versions(db, db.get(Case, case.id)) == []
    assert _doc(db, case, "copie.pdf").status == DocStatus.DUPLICATE
    assert acc.get(f"/api/cases/{case.id}/versions").json() == []


def test_only_a_version_to_confirm_waits_for_the_cabinet_not_manual_review(db, seeded, make_client):
    """A rectificative waits for confirm_version and there is nothing to ask the client (journal v2 OK):
    readable status « Version à confirmer : A-103 ou A-103-R », never manual_review; the case goes up the queue
    with « 1 version à confirmer »; no proposal, no message."""
    from app.core.models import Message, Proposal
    sami = seeded["users"]["sami"]
    older = _case(db, sami, [DEMO / "01-depart" / "releve_bancaire_novembre.csv"])     # older, same deadline
    case = _case(db, sami, [DEMO / "01-depart" / "releve_bancaire_novembre.csv",
                            DEMO / "01-depart" / "Facture_A-101_Atlas.pdf", DEMO / "01-depart" / "Facture_A-103_Cap.pdf",
                            DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf", RECTIF,
                            DEMO / "02-reponse" / "journal_achats_novembre_v2.xlsx"])
    acc = make_client()
    tok = login(acc, "expert")
    assert acc.post(f"/api/cases/{case.id}/analyze", headers={"X-CSRF-Token": tok}).status_code == 200

    v = acc.get(f"/api/cases/{case.id}").json()
    assert v["case"]["status"] == "waiting_validation"                # waiting for the cabinet, not manual review
    assert v["case"]["status_reason"] == "Version à confirmer : A-103 ou A-103-R"
    c = v["case"]["counters"]
    assert (c["justified"], c["review"], c["journal_open"]) == (2, 1, 0)
    assert db.query(Proposal).filter(Proposal.case_id == case.id).count() == 0
    assert db.query(Message).filter(Message.case_id == case.id).count() == 0

    queue = acc.get("/api/cases").json()
    assert [s["id"] for s in queue][:2] == [case.id, older.id]        # cabinet action expected: goes up
    top = queue[0]
    assert top["priority_reason"].startswith("1 version à confirmer · échéance le 28/12")
    assert "à vérifier" not in top["priority_reason"]                  # the same line is not said twice
    client = make_client()
    login(client, "sami")
    mine = {s["id"]: s for s in client.get("/api/cases").json()}
    assert "version" not in mine[case.id]["priority_reason"]           # internal to the cabinet

    # once confirmed: analysis relaunched, the summary can be proposed, the case leaves the « cabinet » slot
    new = _doc(db, case, RECTIF.name)
    r = acc.post(f"/api/cases/{case.id}/documents/{new.id}/confirm-version", data={"reason": "Rectificatif vérifié"},
                 headers={"X-CSRF-Token": tok})
    assert r.status_code == 200
    v = acc.get(f"/api/cases/{case.id}").json()
    assert v["case"]["counters"]["justified"] == 3 and v["case"]["status"] == "waiting_validation"
    assert [p["kind"] for p in v["proposals"] if p["status"] == "pending"] == ["summary"]
    top = next(s for s in acc.get("/api/cases").json() if s["id"] == case.id)
    assert "version à confirmer" not in top["priority_reason"]


def test_model_down_with_a_version_pending_stays_manual_review(db, seeded):
    """Only a real « nothing to ask the client » is a cabinet wait: a model failure stays manual_review."""
    from app.core.contracts import AnalysisOutcome
    from tests.dossiers.factory import A103_R, A103_V1, add_invoice, new_case
    sami = seeded["users"]["sami"]
    case = new_case(db, sami)
    add_invoice(db, case, sami, **A103_V1)
    add_invoice(db, case, sami, **A103_R)
    down = AnalysisOutcome(case_id=case.id, revision=case.revision, ok=False, error="LLM indisponible")
    assert service.cabinet_waiting_reason(db, case, down) is None
    waiting = AnalysisOutcome(case_id=case.id, revision=case.revision, ok=False,
                              error="À vérifier par le cabinet : rectificatif (aucune demande au client)")
    assert service.cabinet_waiting_reason(db, case, waiting) == "Version à confirmer : A-103 ou A-103-R"
    done_ok = AnalysisOutcome(case_id=case.id, revision=case.revision, ok=True)
    assert service.cabinet_waiting_reason(db, case, done_ok) == "Version à confirmer : A-103 ou A-103-R"
