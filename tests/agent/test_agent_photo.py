"""Photo A-102 WITHOUT a vision model: « à vérifier » -> the accountant types the values -> 2/3 -> the PDF of the
same invoice arrives -> duplicate, still 2/3 (never counted twice). Owner: C. Fake model, no network."""
from __future__ import annotations

from sqlalchemy import select

from app.agent.service import run_analysis
from app.core.models import AgentStep, Document, DocStatus, ExtractedField
from app.dossiers import checks, service
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import DEMO, START, add, links_by_label, make_case, pending

# What the accountant reads on the photo and types in (same values as the A-102 PDF)
A102 = {"supplier_name": "Papier Sahel Démo", "invoice_number": "A-102", "invoice_date": "10/11/2026",
        "total_ht": "200,000", "vat_rate": "19", "vat_amount": "38,000", "total_ttc": "238,000",
        "stamp_duty": "1,000", "amount_payable": "239,000"}


def _analyze(db, case):
    db.refresh(case)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    db.refresh(case)
    return out


def _trace(db, case):
    return [s.output_summary for s in db.execute(select(AgentStep).where(
        AgentStep.case_id == case.id, AgentStep.revision == case.revision).order_by(AgentStep.id)).scalars()]


def test_photo_without_vision_is_to_check_then_typed_by_accountant_then_pdf_is_a_duplicate(db, seeded, monkeypatch):
    install_fake_model(monkeypatch)
    expert = seeded["users"]["expert"]
    case = make_case(db, seeded, START)
    _analyze(db, case)
    assert checks.counters(db, case).justified == 1

    # 1) the client answers with a PHOTO only: no vision model -> « à vérifier », clear trace, nothing guessed
    add(db, seeded, case, [DEMO / "02-reponse" / "Photo_facture_Sahel.jpg"])
    out = _analyze(db, case)
    assert out.ok
    photo = db.execute(select(Document).where(Document.original_name == "Photo_facture_Sahel.jpg")).scalar_one()
    assert photo.status == DocStatus.ACTIVE and photo.status_reason.startswith("À vérifier par le cabinet")
    assert any("À VÉRIFIER" in s and "jamais envoyée à un service distant" in s for s in _trace(db, case))
    fields = {f.name: f for f in db.execute(select(ExtractedField).where(ExtractedField.document_id == photo.id)).scalars()}
    assert fields["amount_payable"].value_millimes is None and fields["amount_payable"].quality == "unreadable"
    # a photo WAITING FOR THE CABINET is not an unreadable photo: nothing is asked of the client about it
    [p] = pending(db, case)
    assert "Photo_facture_Sahel.jpg" not in p.body and "illisible" not in p.body and "copie lisible" not in p.body
    assert "239,000" not in p.body and "PRLV SAHEL PAP" not in p.body    # the client already sent that invoice
    assert "100,000" in p.body                                            # the CAP gap is still asked
    sahel = links_by_label(db, case)["PRLV SAHEL PAP"]
    assert sahel.status == "review" and "saisie du cabinet attendue" in sahel.reason
    assert checks.counters(db, case).justified == 1

    # 2) the accountant reads the photo and types the values (correct_field = the « revue » of the cahier)
    for name, value in A102.items():
        service.correct_field(db, expert, case, fields[name].id, value, "Lu sur la photo par le comptable")
    out = _analyze(db, case)
    assert out.ok
    assert any("saisi(s) par le cabinet utilisés" in s and "239,000" in s for s in _trace(db, case))
    lk = links_by_label(db, case)
    assert lk["PRLV SAHEL PAP"].status == "justified" and lk["PRLV SAHEL PAP"].document_id == photo.id
    assert lk["VIR CAP SERVICES"].status == "conflict"
    assert checks.counters(db, case).justified == 2          # 2/3
    [p] = pending(db, case)
    assert p.kind == "reminder" and "Photo_facture_Sahel.jpg" not in p.body and "100,000" in p.body

    # 3) the PDF of the same invoice arrives: one of the two copies becomes a duplicate -> still 2/3
    add(db, seeded, case, [DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf"])
    out = _analyze(db, case)
    assert out.ok
    docs = {d.original_name: d for d in db.execute(select(Document).where(Document.case_id == case.id)).scalars()}
    pair = [docs["Photo_facture_Sahel.jpg"], docs["Facture_A-102_Sahel.pdf"]]
    assert sorted(d.status for d in pair) == [DocStatus.ACTIVE, DocStatus.DUPLICATE]
    assert checks.counters(db, case).justified == 2          # still 2/3, nothing counted twice
    assert links_by_label(db, case)["PRLV SAHEL PAP"].status == "justified"
    assert checks.totals(db, case).total_payable == 1_191_000 + 239_000
