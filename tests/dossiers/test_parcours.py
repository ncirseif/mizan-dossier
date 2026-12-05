"""Recette — the cahier §10 journey end to end, in ONE test (owner: B). Real demo files, real routes, real agent +
fake model (no network), two sessions (the client Sami and the accountant). Each step asserts what the jury sees."""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.core.db import make_engine
from app.core.models import Case, Document, DocStatus, Message, ProposalKind, User
from app.dossiers import service
from tests.conftest import login

DEMO = Path(__file__).resolve().parents[2] / "demo"
D1, D2 = DEMO / "01-depart", DEMO / "02-reponse"
PHOTO_VALUES = {"supplier_name": "Papier Sahel Démo", "invoice_number": "A-102", "invoice_date": "10/11/2026",
                "total_ht": "200,000", "vat_rate": "19", "vat_amount": "38,000", "total_ttc": "238,000",
                "stamp_duty": "1,000", "amount_payable": "239,000"}


@pytest.fixture(autouse=True)
def _fake_model(monkeypatch):
    from tests.agent.fakes import install_fake_model
    install_fake_model(monkeypatch)


def test_parcours_10_end_to_end(db, seeded, make_client):
    sami, ts = make_client(), None
    ts = login(sami, "sami")
    acc = make_client()
    ta = login(acc, "expert")
    H = {"X-CSRF-Token": ta}

    def upload(*paths):
        r = sami.post(f"/api/cases/{cid}/documents", files=[("files", (p.name, p.read_bytes())) for p in paths],
                      headers={"X-CSRF-Token": ts})
        assert r.status_code == 200 and not r.json()["rejected"], r.text

    def analyze():
        assert acc.post(f"/api/cases/{cid}/analyze", headers=H).status_code == 200
        return view()

    def view():
        return acc.get(f"/api/cases/{cid}").json()

    def counts(v):
        c = v["case"]["counters"]
        return c["justified"], c["bank_lines_in_scope"]

    def pending(v):
        [p] = [p for p in v["proposals"] if p["status"] == "pending"]
        return p

    def decide(p, action, reason=None):
        body = {"action": action, "seen_content_hash": p["content_hash"]}
        if reason:
            body["reason"] = reason
        return acc.post(f"/api/cases/{cid}/proposals/{p['id']}/decision", json=body, headers=H)

    def messages():
        return db.execute(select(func.count(Message.id)).where(Message.case_id == cid)).scalar_one()

    # 0. the client sends the start of November: 1/3, one reminder proposed, nothing sent
    cid = sami.post("/api/cases", data={"request_text": "Choufli novembre, chnouma les factures elli ne9sin ?",
                                        "period": "2026-11"}, headers={"X-CSRF-Token": ts}).json()["id"]
    upload(D1 / "releve_bancaire_novembre.csv", D1 / "Facture_A-101_Atlas.pdf", D1 / "Facture_A-103_Cap.pdf",
           D1 / "journal_achats_novembre.xlsx")
    v = analyze()
    assert counts(v) == (1, 3) and pending(v)["kind"] == ProposalKind.REMINDER

    # 1. refuse -> client inbox empty, analysis relaunched, a NEW proposal
    first = pending(v)
    r = decide(first, "reject", "Trop long, une phrase d'intro suffit")
    assert r.status_code == 200 and r.json()["case_status"] == "analyzing"
    assert sami.get("/api/inbox").json() == [] and messages() == 0
    v = view()
    second = pending(v)
    assert second["id"] != first["id"] and second["revision"] == v["case"]["revision"]

    # 2. approve twice -> exactly one message
    assert decide(second, "approve").status_code == 200
    assert decide(second, "approve").status_code == 409
    assert messages() == 1 and len(sami.get("/api/inbox").json()) == 1
    assert view()["case"]["status"] == "waiting_documents"

    # 3. the client sends a PHOTO of A-102; the cabinet types its values -> 2/3
    upload(D2 / "Photo_facture_Sahel.jpg")
    v = analyze()
    assert counts(v)[0] == 1                                          # a photo never justifies by itself
    photo = next(d for d in v["documents"] if d["original_name"] == "Photo_facture_Sahel.jpg")
    fields = {f["name"]: f for f in v["fields"] if f["document_id"] == photo["id"]}
    for name, value in PHOTO_VALUES.items():
        f = fields.get(name)
        assert f is not None, name
        r = acc.post(f"/api/cases/{cid}/fields/{f['id']}", data={"value": value, "reason": "Saisie depuis la photo"},
                     headers=H)
        assert r.status_code == 200, r.text
    v = analyze()
    assert counts(v) == (2, 3)

    # 4. the PDF of the same invoice -> still 2/3, the photo is a duplicate counted once
    upload(D2 / "Facture_A-102_Sahel.pdf")
    v = analyze()
    assert counts(v) == (2, 3)
    assert next(d for d in v["documents"] if d["id"] == photo["id"])["status"] == DocStatus.DUPLICATE

    # 5. the rectificative A-103-R -> « à vérifier », the expert confirms the retained version -> 3/3 + journal open
    upload(D2 / "Facture_A-103-R_Cap_rectificative.pdf")
    v = analyze()
    assert counts(v) == (2, 3) and v["case"]["counters"]["review"] == 1
    [pair] = acc.get(f"/api/cases/{cid}/versions").json()
    r = acc.post(f"/api/cases/{cid}/documents/{pair['new_document_id']}/confirm-version",
                 data={"reason": "TTC corrigé 595,000 : rectificatif vérifié"}, headers=H)
    assert r.status_code == 200 and r.json()["status"] == "analyzing"
    v = view()
    assert counts(v) == (3, 3) and v["case"]["counters"]["journal_open"] == 1
    journal_reminder = pending(v)
    assert journal_reminder["kind"] == ProposalKind.REMINDER
    assert decide(journal_reminder, "approve").status_code == 200 and messages() == 2

    # 6. the corrected journal v2 -> 3/3, no gap, the summary 2 026,000 is approved -> done
    upload(D2 / "journal_achats_novembre_v2.xlsx")
    v = analyze()
    assert counts(v) == (3, 3) and v["case"]["counters"]["journal_open"] == 0
    assert v["totals"]["total_payable"] == 2_026_000
    summary = pending(v)
    assert summary["kind"] == ProposalKind.SUMMARY
    assert decide(summary, "approve").status_code == 200 and messages() == 3
    assert view()["case"]["status"] == "done"

    # 7. export (its own approval), then « vérifier l'export »: the real CSV re-read, 3 lines, 2 026,000
    case = db.get(Case, cid)
    db.refresh(case)
    p = service.create_proposal(db, case, ProposalKind.EXPORT, "Export comptable", "CSV", case.revision,
                                created_by=f"user:{seeded['users']['expert'].id}")
    db.commit()
    r = acc.post(f"/api/cases/{cid}/proposals/{p.id}/decision",
                 json={"action": "approve", "seen_content_hash": p.content_hash}, headers=H)
    assert r.status_code == 200 and r.json()["export_id"]
    ver = acc.get(f"/api/cases/{cid}/exports/{r.json()['export_id']}/verify").json()
    assert ver["ok"] is True and ver["lines"] == 3 and ver["totals"]["total_payable"] == 2_026_000
    assert messages() == 3                                            # an export never writes to the client

    # 8. « restart »: a brand-new engine/session on the same SQLite file sees exactly the same case
    before = view()
    expert_id = seeded["users"]["expert"].id
    db.close()
    eng = make_engine()
    try:
        s2 = sessionmaker(bind=eng)()
        after = service.build_case_view(s2, s2.get(User, expert_id), s2.get(Case, cid)).model_dump(mode="json")
        n_msg = s2.execute(select(func.count(Message.id)).where(Message.case_id == cid)).scalar_one()
        old = s2.execute(select(Document).where(Document.case_id == cid,
                                                Document.original_name == "Facture_A-103_Cap.pdf")).scalar_one()
        s2.close()
    finally:
        eng.dispose()
    assert after["case"]["status"] == "done" and after["totals"]["total_payable"] == 2_026_000
    assert after["case"]["counters"] == before["case"]["counters"]
    assert [(p["id"], p["status"]) for p in after["proposals"]] == [(p["id"], p["status"]) for p in before["proposals"]]
    assert after["links"] == before["links"] and after["documents"] == before["documents"]
    assert n_msg == 3 and old.status == DocStatus.SUPERSEDED            # old version kept, never deleted
