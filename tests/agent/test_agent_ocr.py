"""Local OCR of photos (A, v2.4, in C's module). Fake model, no network; the OCR itself is real (rapidocr)."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.agent import llm, ocr
from app.agent.service import run_analysis
from app.core.models import AgentStep, Document, ExtractedField
from tests.agent.fakes import install_fake_model
from tests.agent.test_agent_scenario import DEMO, START, links_by_label, make_case

PHOTO = DEMO / "02-reponse" / "Photo_facture_Sahel.jpg"
BLUR = DEMO / "tests" / "Photo_illisible.jpg"

pytestmark = pytest.mark.skipif(not ocr.available(), reason="rapidocr not installed")


@pytest.fixture()
def ocr_on(monkeypatch):
    monkeypatch.setenv("MIZAN_LOCAL_OCR", "1")


def _spy(monkeypatch):
    fake = install_fake_model(monkeypatch)
    sent = []

    def spy(system, messages, tools, max_tokens, **kw):
        sent.append(json.dumps(messages, ensure_ascii=False, default=str))
        return fake(system, messages, tools, max_tokens, **kw)
    monkeypatch.setattr(llm, "_chat_openai", spy)
    return sent


def _run(db, case):
    db.refresh(case)
    out = run_analysis(db, case.id, case.revision)
    db.commit()
    return out


def _fields(db, case, name_end):
    doc = next(d for d in db.execute(select(Document).where(Document.case_id == case.id)).scalars()
               if d.original_name.endswith(name_end))
    return doc, {f.name: f for f in db.execute(select(ExtractedField).where(ExtractedField.document_id == doc.id)).scalars()}


def test_photo_read_locally_justifies_the_sahel_debit_with_quotes(db, seeded, monkeypatch, ocr_on):
    sent = _spy(monkeypatch)
    case = make_case(db, seeded, START + [PHOTO])
    _run(db, case)
    doc, f = _fields(db, case, "Photo_facture_Sahel.jpg")
    assert f["amount_payable"].value_millimes == 239000 and f["total_ht"].value_millimes == 200000
    assert f["vat_amount"].value_millimes == 38000 and f["stamp_duty"].value_millimes == 1000
    assert "239,000" in f["amount_payable"].quote and f["amount_payable"].quality == "confirmed"
    assert links_by_label(db, case)["PRLV SAHEL PAP"].status == "justified"
    assert doc.status_reason.startswith("Photo lue par l'OCR local")
    trace = " ".join(s.output_summary for s in db.execute(select(AgentStep).where(AgentStep.case_id == case.id)).scalars())
    assert "OCR local" in trace and "la photo ne quitte pas le poste" in trace
    # the pixels never went to the model, and the supplier's identifiers were masked in the OCR text
    everything = " ".join(sent)
    assert "image_url" not in everything and "data_b64" not in everything
    assert "9990102" not in everything and "TN5999999" not in everything


def test_blurred_photo_still_asks_for_a_readable_copy(db, seeded, monkeypatch, ocr_on):
    install_fake_model(monkeypatch)
    case = make_case(db, seeded, START + [BLUR])
    _run(db, case)
    doc, _ = _fields(db, case, "Photo_illisible.jpg")
    assert doc.status == "unreadable"


def test_ocr_without_amount_payable_goes_back_to_the_cabinet_no_false_gap(db, seeded, monkeypatch, ocr_on):
    install_fake_model(monkeypatch)
    monkeypatch.setattr(ocr, "read_text", lambda image: ("Papier Sahel Demo\nN° A-102\nDate : 10/11/2026\n"
                                                         "T.V.A. (19%) 38,000 TND\nMontant TTC 238,000 TND", {"kept": 5, "dropped": 2}))
    case = make_case(db, seeded, START + [PHOTO])
    _run(db, case)
    doc, f = _fields(db, case, "Photo_facture_Sahel.jpg")
    assert doc.status_reason.startswith("À vérifier par le cabinet") and "OCR local insuffisant" in doc.status_reason
    assert not any(v.value_millimes for v in f.values())                    # nothing half-read is kept
    assert links_by_label(db, case)["PRLV SAHEL PAP"].status != "conflict"  # no 238 vs 239 false gap


def test_switch_off_keeps_the_manual_path(db, seeded, monkeypatch):
    monkeypatch.setenv("MIZAN_LOCAL_OCR", "0")
    assert ocr.read_text(PHOTO.read_bytes())[0] is None


def test_ocr_lines_and_glued_words():
    items = [([[0, 0], [100, 0], [100, 20], [0, 20]], "Montant a payer", 0.99),
             ([[120, 0], [220, 0], [220, 20], [120, 20]], "239,000 TND", 0.95)]
    assert ocr._lines(items) == ["Montant a payer 239,000 TND"]
    assert ocr._respace("Droitdetimbre 1,000TND") == "Droit de timbre 1,000 TND"


def test_glued_ocr_header_number_and_supplier():
    """Seen on a real-looking test photo: « Numero de facture:FA-412245 » and « Rue N°1 10001 » glued by the OCR."""
    from app.agent import extract
    text = ("Numero de facture:FA-412245\nDate:2025-04-27 13:08:00\nKedma.TN Client:Med Demo\n"
            "Adresse:Rue N°110001 Tunis\nSTE KEDMA Telephone:20000000\nTotal HT 100.00 DT")
    p = extract.parse_invoice([text], None)
    assert p["invoice_number"].value_text == "FA-412245"
    assert p["supplier_name"].value_text == "STE KEDMA" and p["supplier_name"].quality == "to_check"
