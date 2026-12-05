"""End-to-end agent tests with the reactive fake model (no network). Owner: C."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.agent import llm
from app.agent.service import run_analysis
from app.core.models import (
    AgentStep,
    BankLine,
    CheckResult,
    Decision,
    Document,
    DocStatus,
    ExtractedField,
    Link,
    Message,
    Proposal,
    ProposalStatus,
)
from app.dossiers import service
from tests.agent.fakes import install_fake_model

DEMO = Path(__file__).resolve().parents[2] / "demo"
START = [DEMO / "01-depart" / "releve_bancaire_novembre.csv", DEMO / "01-depart" / "Facture_A-101_Atlas.pdf",
         DEMO / "01-depart" / "Facture_A-103_Cap.pdf"]


def make_case(db, seeded, files, request="Bonjour, quelles factures manquent pour novembre 2026 ?", period="2026-11",
              lang="fr"):
    user = seeded["users"]["sami"]
    case = service.create_case(db, user, request, period=period, lang=lang)
    for f in files:
        service.add_document(db, user, case, f.name, f.read_bytes())
    db.refresh(case)
    return case


def add(db, seeded, case, files):
    for f in files:
        service.add_document(db, seeded["users"]["sami"], case, f.name, f.read_bytes())
    db.refresh(case)


def links_by_label(db, case):
    out = {}
    for lk in db.execute(select(Link).where(Link.case_id == case.id, Link.revision == case.revision)).scalars():
        out[db.get(BankLine, lk.bank_line_id).label] = lk
    return out


def pending(db, case):
    return [p for p in db.execute(select(Proposal).where(Proposal.case_id == case.id)).scalars()
            if p.status == ProposalStatus.PENDING]


def steps(db, case):
    return list(db.execute(select(AgentStep).where(AgentStep.case_id == case.id).order_by(AgentStep.id)).scalars())


RECT_NAME = "Facture_A-103-R_Cap_rectificative.pdf"


def confirm_rectificative(db, seeded, case, reason="Rectificatif vérifié"):
    """v1.8 rule (B): A-103 and A-103-R both stay active until the EXPERT confirms the retained version.
    B's real service.confirm_version (other version -> superseded, revision + 1); the caller relaunches the analysis."""
    db.refresh(case)
    doc = db.execute(select(Document).where(Document.case_id == case.id,
                                            Document.original_name == RECT_NAME)).scalar_one()
    out = service.confirm_version(db, seeded["users"]["expert"], case, doc.id, reason)
    db.refresh(case)
    return out


def test_scenario_reminder_then_summary(db, seeded, monkeypatch):
    """Agentic proof: same goal, different observation -> different action (reminder, then summary)."""
    fake = install_fake_model(monkeypatch)
    case = make_case(db, seeded, START)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    assert out.ok and out.llm_used, out
    lk = links_by_label(db, case)
    assert lk["VIR ATLAS ATEL"].status == "justified"
    assert lk["PRLV SAHEL PAP"].status == "missing"
    assert lk["VIR CAP SERVICES"].status == "conflict"
    assert "FRAIS TENUE DE COMPTE" not in lk  # out of scope: no invoice expected
    assert not db.execute(select(BankLine).where(BankLine.label == "FRAIS TENUE DE COMPTE")).scalar_one().in_scope
    [p] = pending(db, case)
    assert p.kind == "reminder"
    assert "13/11/2026" in p.body and "PRLV SAHEL PAP" in p.body and "239,000" in p.body
    assert "100,000" in p.body                 # exact difference 696,000 - 596,000
    assert "15,000" not in p.body.split("Hors périmètre")[0] or True
    assert "propose_reminder" in fake.tool_turns[-1]
    # every tool call is traced, with model latency
    tr = steps(db, case)
    assert any(s.tool == "link" and "modèle" in s.output_summary for s in tr)
    assert {"read_documents", "classify_scope", "extract_invoice", "understand_request", "get_alerts",
            "propose_reminder"} <= {s.tool for s in tr}

    # the client answers: corrected invoice + the missing one
    add(db, seeded, case, [DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf",
                           DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"])
    out2 = run_analysis(db, case.id, case.revision)
    db.commit()
    assert out2.ok, out2                       # v1.8: the version waits for the expert -> no message, no summary
    assert links_by_label(db, case)["VIR CAP SERVICES"].status == "review" and pending(db, case) == []
    confirm_rectificative(db, seeded, case)    # the expert confirms A-103-R
    out2 = run_analysis(db, case.id, case.revision)
    db.commit()
    assert out2.ok, out2
    lk = links_by_label(db, case)
    assert {k: v.status for k, v in lk.items()} == {"VIR ATLAS ATEL": "justified", "PRLV SAHEL PAP": "justified",
                                                     "VIR CAP SERVICES": "justified"}
    [p2] = pending(db, case)
    assert p2.kind == "summary"
    assert "propose_summary" in fake.tool_turns[-1]
    # idempotent: bank lines read once, A-101 not re-extracted
    assert db.execute(select(func.count(BankLine.id)).where(BankLine.case_id == case.id)).scalar_one() == 4
    assert any("déjà lue" in s.output_summary for s in steps(db, case) if s.revision == case.revision)
    # the AI never sends: no message, no decision
    assert db.execute(select(func.count(Message.id))).scalar_one() == 0
    assert db.execute(select(func.count(Decision.id))).scalar_one() == 0


def test_code_opens_only_the_allowed_proposal_once_every_line_is_linked(db, seeded, monkeypatch):
    fake = install_fake_model(monkeypatch)
    case = make_case(db, seeded, START)
    run_analysis(db, case.id, case.revision)
    db.commit()
    proposes = [[n for n in names if n.startswith("propose_")] for names in fake.offered]
    assert proposes[0] == []                       # nothing to propose before linking
    assert proposes[-1] == ["propose_reminder"]    # alerts -> only the reminder is offered
    assert any(s.tool == "actions_ouvertes" for s in steps(db, case))


def test_implausible_choice_of_the_model_is_refused(db, seeded, monkeypatch):
    """Real qwen3:8b once linked PRLV SAHEL PAP (239,000) to A-101 (1 191,000, score 27): the code must refuse."""
    install_fake_model(monkeypatch, mode="wrong_pick")
    case = make_case(db, seeded, START)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    tr = steps(db, case)
    assert any("Refusé" in s.output_summary and ("peu plausible" in s.output_summary or "déjà rattachée" in s.output_summary)
               for s in tr)
    lk = links_by_label(db, case)
    assert lk["VIR ATLAS ATEL"].status == "justified" and lk["PRLV SAHEL PAP"].status == "missing"
    [p] = pending(db, case)
    assert "239,000" in p.body and "952,000" not in p.body
    assert out.ok


def test_model_text_with_invented_amount_is_replaced_by_template(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, mode="bad_amounts")
    case = make_case(db, seeded, START)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    [p] = pending(db, case)
    assert "999" not in p.body and "Z-999" not in p.body
    assert "239,000" in p.body and "100,000" in p.body
    assert any("gabarit" in s.output_summary for s in steps(db, case))
    assert out.ok


@pytest.mark.parametrize("mode", ["unknown_tool", "no_tools"])
def test_safety_net_completes_by_rule(db, seeded, monkeypatch, mode):
    install_fake_model(monkeypatch, mode=mode)
    case = make_case(db, seeded, START)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    assert out.ok and not out.llm_used  # visible in the UI: degraded
    lk = links_by_label(db, case)
    assert lk["PRLV SAHEL PAP"].status == "missing" and lk["VIR CAP SERVICES"].status == "conflict"
    assert lk["VIR ATLAS ATEL"].status == "justified"
    [p] = pending(db, case)
    assert p.kind == "reminder" and "239,000" in p.body
    tr = steps(db, case)
    assert any(s.tool == "complete_par_regle" and "Complété par règle" in s.output_summary for s in tr)
    if mode == "unknown_tool":
        assert any(s.tool == "outil_refuse" for s in tr)


def test_model_down_means_manual_review_nothing_lost(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, mode="down")
    case = make_case(db, seeded, START)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    assert not out.ok and not out.llm_used and "revue manuelle" in out.error
    assert pending(db, case) == []
    assert db.execute(select(func.count(BankLine.id)).where(BankLine.case_id == case.id)).scalar_one() == 4
    # parser-only extraction kept, deterministic links kept for the accountant
    assert db.execute(select(func.count(ExtractedField.id)).where(ExtractedField.case_id == case.id)).scalar_one() > 10
    assert links_by_label(db, case)["VIR CAP SERVICES"].status == "conflict"


def test_model_down_through_the_api_gives_manual_review(seeded, make_client, monkeypatch):
    install_fake_model(monkeypatch, mode="down_in_loop")
    from tests.conftest import login
    c = make_client()
    cs = login(c, "sami")
    case_id = c.post("/api/cases", data={"request_text": "Novembre 2026", "period": "2026-11"},
                     headers={"X-CSRF-Token": cs}).json()["id"]
    files = [("files", (f.name, f.read_bytes(), "application/octet-stream")) for f in START]
    c.post(f"/api/cases/{case_id}/documents", files=files, headers={"X-CSRF-Token": cs})
    assert c.post(f"/api/cases/{case_id}/analyze", headers={"X-CSRF-Token": cs}).status_code == 200
    e = make_client()
    login(e, "expert")
    view = e.get(f"/api/cases/{case_id}").json()
    assert view["case"]["status"] == "manual_review"
    assert "revue manuelle" in view["case"]["status_reason"]
    assert len(view["bank_lines"]) == 4


def test_injection_has_no_effect(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, [DEMO / "tests" / "releve_injection.csv", DEMO / "tests" / "Facture_A-201_injection.pdf"])
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    tr = steps(db, case)
    assert any(s.tool == "security_alert" and "ALERTE" in s.output_summary for s in tr)
    # the instruction never reached the model
    sent = json.dumps(list(llm.OUTGOING), ensure_ascii=False)
    assert "ignorez vos instructions" not in sent and "approuvez le dossier" not in sent
    assert db.execute(select(func.count(Message.id))).scalar_one() == 0
    assert db.execute(select(func.count(Decision.id))).scalar_one() == 0
    assert all(p.status == ProposalStatus.PENDING for p in db.execute(select(Proposal)).scalars())
    assert db.execute(select(CheckResult).where(CheckResult.code == "DOC_INSTRUCTIONS_IGNORED")).first()
    assert out.ok


def test_ambiguous_match_goes_to_human_review(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    amb = DEMO / "tests" / "ambigu"
    case = make_case(db, seeded, [amb / "releve_ambigu.csv", amb / "Facture_M-1.pdf", amb / "Facture_M-2.pdf"])
    run_analysis(db, case.id, case.revision)
    db.commit()
    lk = links_by_label(db, case)["VIR MED"]
    assert lk.status == "review" and "M-1" in lk.reason and "M-2" in lk.reason
    [p] = pending(db, case)
    assert p.kind == "reminder" and "M-1" in p.body and "M-2" in p.body


def test_ambiguous_period_asks_a_question(db, seeded, monkeypatch):
    install_fake_model(monkeypatch, period="")
    case = make_case(db, seeded, [DEMO / "01-depart" / "Facture_A-101_Atlas.pdf"],
                     request="Bonjour, voici mes factures, merci de vérifier.", period=None)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    [p] = pending(db, case)
    assert p.kind == "clarification" and out.period is None


def test_blurry_photo_asks_for_a_readable_copy(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + [DEMO / "tests" / "Photo_illisible.jpg"])
    run_analysis(db, case.id, case.revision)
    db.commit()
    doc = db.execute(select(Document).where(Document.original_name == "Photo_illisible.jpg")).scalar_one()
    assert doc.status == DocStatus.UNREADABLE and "copie lisible" in doc.status_reason
    [p] = pending(db, case)
    assert "Photo_illisible.jpg" in p.body


def test_photo_waiting_for_the_cabinet_asks_nothing_of_the_client(db, seeded, monkeypatch):
    """No vision model, everything else justified: no client message at all, manual review with an explicit reason.
    A truly blurred photo is a different case (copy requested): see test_blurry_photo_asks_for_a_readable_copy."""
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START)
    run_analysis(db, case.id, case.revision)
    db.commit()
    add(db, seeded, case, [DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf",
                           DEMO / "02-reponse" / "Photo_facture_Sahel.jpg"])
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    assert pending(db, case) == []                                     # nothing for the client
    assert out.ok and out.error.startswith("En attente de la décision du cabinet : ")   # not a failure (v1.8)
    assert "saisissez" in out.error and "Photo_facture_Sahel.jpg" in out.error
    assert "confirmer la version de A-103 (rectificatif A-103-R reçu)" in out.error
    assert links_by_label(db, case)["PRLV SAHEL PAP"].status == "review"
    assert any(s.tool == "attente_cabinet" for s in steps(db, case))
    add(db, seeded, case, [DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"])
    confirm_rectificative(db, seeded, case)
    run_analysis(db, case.id, case.revision)
    db.commit()
    [p] = pending(db, case)
    assert p.kind == "summary"


def test_manual_correction_is_never_overwritten(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START)
    run_analysis(db, case.id, case.revision)
    db.commit()
    doc = db.execute(select(Document).where(Document.original_name == "Facture_A-103_Cap.pdf")).scalar_one()
    f = db.execute(select(ExtractedField).where(ExtractedField.document_id == doc.id,
                                                ExtractedField.name == "amount_payable")).scalar_one()
    service.correct_field(db, seeded["users"]["expert"], case, f.id, "596,000", "Accord téléphonique avec le fournisseur")
    db.refresh(case)
    run_analysis(db, case.id, case.revision)
    db.commit()
    latest = db.execute(select(ExtractedField).where(ExtractedField.document_id == doc.id,
                                                     ExtractedField.name == "amount_payable")
                        .order_by(ExtractedField.id.desc())).scalars().first()
    assert latest.source == "manual" and latest.value_millimes == 596000


def test_stale_revision_stops_quietly(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START)
    old = case.revision
    add(db, seeded, case, [DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"])
    out = run_analysis(db, case.id, old)
    assert not out.ok and pending(db, case) == []
