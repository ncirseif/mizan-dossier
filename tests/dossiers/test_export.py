"""Accounting export (owner: B): re-importable CSV, formula-safe, UTF-8, XLSX twin, accountant only."""
from __future__ import annotations

import csv
import io
import zipfile

import pytest

from app.core.config import settings
from app.core.contracts import DecisionIn
from app.core.models import ProposalKind
from app.core.money import parse_tnd
from app.dossiers import checks, export, service
from tests.conftest import login
from tests.dossiers.factory import (A101, A102, A103_R, A103_V1, BANK, add_bank, add_invoice, approve_summary,
                                    keep_version, new_case)


def _approved_export(db, seeded, a101_overrides=None):
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = new_case(db, sami)
    lines = add_bank(db, case, sami, BANK)
    a101 = add_invoice(db, case, sami, **dict(A101, **(a101_overrides or {})))
    add_invoice(db, case, sami, **A103_V1)
    a102 = add_invoice(db, case, sami, **A102)
    add_invoice(db, case, sami, name="Photo.jpg", mime="image/jpeg", **A102)
    a103r = add_invoice(db, case, sami, **A103_R)
    keep_version(db, case, a103r)                      # the expert confirmed the retained version
    checks.classify_scope(db, case)
    checks.resolve_versions(db, case)
    for line, doc in zip(lines[:3], (a101, a102, a103r)):
        checks.check_link(db, case, line.id, doc.id)
    approve_summary(db, case)                          # strict rule (v1.9): the summary first, then the export
    p = service.create_proposal(db, case, ProposalKind.EXPORT, "Export", "Export comptable", case.revision)
    db.commit()
    out = service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))
    assert out.export_id is not None
    from app.core.models import Export
    return case, db.get(Export, out.export_id)


def test_csv_is_reimportable_utf8_with_3_lines_and_totals(db, seeded):
    case, exp = _approved_export(db, seeded)
    raw = (settings.export_dir / exp.stored_name).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")                      # UTF-8 BOM for Excel
    assert b"\r\r\n" not in raw
    text = raw.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text, newline=""), delimiter=";"))
    assert len(rows) == 3                                         # A-101, A-102, A-103-R (no photo, no old A-103, no fee)
    assert [r["numero_facture"] for r in rows] == ["A-101", "A-102", "A-103-R"]
    assert {r["devise"] for r in rows} == {"TND"}
    assert "Démo" in rows[0]["fournisseur"]                       # accents survive
    t = checks.totals(db, case)
    assert sum(parse_tnd(r["total_ht"]) for r in rows) == t.total_ht == 1_700_000
    assert sum(parse_tnd(r["tva"]) for r in rows) == t.total_vat == 323_000
    assert sum(parse_tnd(r["total_ttc"]) for r in rows) == 2_023_000
    assert sum(parse_tnd(r["timbre"]) for r in rows) == 3_000
    assert sum(parse_tnd(r["net_a_payer"]) for r in rows) == sum(parse_tnd(r["debit_banque"]) for r in rows) \
        == 2_026_000


def test_formula_injection_is_neutralized_in_csv_and_xlsx(db, seeded):
    evil = '=HYPERLINK("http://exemple.invalid","clic")'
    _, exp = _approved_export(db, seeded, {"supplier_name": evil, "invoice_number": "@SUM(A1)"})
    text = (settings.export_dir / exp.stored_name).read_text(encoding="utf-8-sig")
    row = list(csv.DictReader(io.StringIO(text, newline=""), delimiter=";"))[0]
    assert row["fournisseur"] == "'" + evil and row["numero_facture"] == "'@SUM(A1)"
    with zipfile.ZipFile(export.xlsx_path(exp)) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "<f>" not in sheet and "<f " not in sheet               # no formula cell at all


def test_safe_helper():
    for s in ("=1+1", "+1", "-1", "@x", "\t=1", "  =1"):
        assert export._safe(s).startswith("'")
    assert export._safe("Atelier") == "Atelier" and export._safe(None) == ""


def test_xlsx_has_rows_and_exact_total(db, seeded):
    from openpyxl import load_workbook
    _, exp = _approved_export(db, seeded)
    ws = load_workbook(export.xlsx_path(exp)).active
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    assert rows[-1][0] == "TOTAL" and len(rows) == 1 + 3 + 1
    total = rows[-1][header.index("net_a_payer")]
    assert str(total) in {"2026", "2026.000", "2026.0"}


def test_download_csv_and_xlsx_accountant_and_own_client(db, seeded, make_client):
    case, exp = _approved_export(db, seeded)
    expert, sami = make_client(), make_client()
    login(expert, "expert")
    login(sami, "sami")
    url = f"/api/cases/{case.id}/exports/{exp.id}"
    r = expert.get(url)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    # F11: the file the accountant downloads re-imports as is: 3 lines, total 2 026,000 TND (parse_tnd, no float)
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"), newline=""), delimiter=";"))
    assert len(rows) == 3 and sum(parse_tnd(x["net_a_payer"]) for x in rows) == 2_026_000
    r = expert.get(url + "?format=xlsx")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert expert.get(url + "?format=exe").status_code == 400
    r = sami.get(url)                                                   # v1.9: the client, approved export, own case
    assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbf")


def test_no_export_before_approval_nor_after_rejection(db, seeded, make_client):
    """Recette 6: an export file exists ONLY after the accountant approves the export proposal."""
    from app.core.models import Export
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case = new_case(db, sami)
    lines = add_bank(db, case, sami, BANK)
    docs = [add_invoice(db, case, sami, **A101), add_invoice(db, case, sami, **A102),
            add_invoice(db, case, sami, **A103_R)]
    checks.classify_scope(db, case)
    for line, doc in zip(lines[:3], docs):
        checks.check_link(db, case, line.id, doc.id)
    approve_summary(db, case)
    p = service.create_proposal(db, case, ProposalKind.EXPORT, "Export", "Export comptable", case.revision)
    db.commit()
    assert db.query(Export).count() == 0                               # proposed: nothing written
    service.decide(db, expert, case, p.id, DecisionIn(action="reject", seen_content_hash=p.content_hash,
                                                      reason="Pas encore"))
    assert db.query(Export).count() == 0                               # rejected: still nothing
    p2 = service.create_proposal(db, case, ProposalKind.EXPORT, "Export", "Export comptable", case.revision)
    db.commit()
    out = service.decide(db, expert, case, p2.id, DecisionIn(action="approve", seen_content_hash=p2.content_hash))
    assert db.query(Export).count() == 1 and out.export_id is not None


def test_xlsx_neutralizes_every_formula_prefix(db, seeded):
    """Recette 6: cells starting with = + - @ are written as text, never as formulas."""
    from openpyxl import load_workbook
    for evil in ("=1+1", "+CMD|' /C calc'!A0", "-2+3", "@SUM(A1)"):
        _, exp = _approved_export(db, seeded, {"supplier_name": evil})
        with zipfile.ZipFile(export.xlsx_path(exp)) as z:
            sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "<f>" not in sheet and "<f " not in sheet
        ws = load_workbook(export.xlsx_path(exp)).active
        supplier_col = [c.value for c in ws[1]].index("fournisseur") + 1
        cell = ws.cell(row=2, column=supplier_col)
        assert cell.data_type == "s" and cell.value == evil              # plain text cell, shown as typed


# ---- F11 « vérifier l'export » : the file really written is re-read and compared ------------------------------
BOM = "\N{ZERO WIDTH NO-BREAK SPACE}"


def test_verify_export_rereads_the_generated_csv_3_lines_2026(db, seeded):
    case, exp = _approved_export(db, seeded)
    out = export.verify_export(db, case, exp.id)
    assert out["ok"] is True and out["problems"] == []
    assert out["lines"] == out["expected_lines"] == 3
    assert out["totals"]["total_payable"] == out["expected"]["total_payable"] == 2_026_000
    assert (out["totals"]["total_ht"], out["totals"]["total_vat"], out["totals"]["total_stamp"]) == \
        (1_700_000, 323_000, 3_000)


def test_verify_export_detects_a_tampered_file(db, seeded):
    case, exp = _approved_export(db, seeded)
    path = settings.export_dir / exp.stored_name
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(BOM + text.replace("1191.000", "1291.000", 1), encoding="utf-8", newline="")
    out = export.verify_export(db, case, exp.id)
    assert out["ok"] is False and out["totals"]["total_payable"] == 2_126_000
    assert any("net_a_payer" in p for p in out["problems"])
    assert any("Excel" in p for p in out["problems"])                 # the XLSX twin no longer agrees
    lines = text.splitlines()
    path.write_text(BOM + "\r\n".join(lines[:-1]) + "\r\n", encoding="utf-8", newline="")   # a line lost
    out = export.verify_export(db, case, exp.id)
    assert out["ok"] is False and out["lines"] == 2 and any("2 ligne(s) relue(s)" in p for p in out["problems"])


def test_verify_export_route_accountant_only(db, seeded, make_client):
    from app.core.models import Event
    case, exp = _approved_export(db, seeded)
    expert, sami = make_client(), make_client()
    login(expert, "expert")
    login(sami, "sami")
    url = f"/api/cases/{case.id}/exports/{exp.id}/verify"
    r = expert.get(url)
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["lines"] == 3
    assert sami.get(url).status_code in (403, 404)
    assert expert.get(f"/api/cases/{case.id}/exports/999999/verify").status_code == 404
    assert db.query(Event).filter(Event.action == "export.verified").count() == 1


# ---- v1.9 (Saif): client download of an approved export · strict export_allowed --------------------------------
def _case_ready_for_export(db, seeded):
    sami = seeded["users"]["sami"]
    case = new_case(db, sami)
    lines = add_bank(db, case, sami, BANK)
    docs = [add_invoice(db, case, sami, **A101), add_invoice(db, case, sami, **A102),
            add_invoice(db, case, sami, **A103_R)]
    checks.classify_scope(db, case)
    for line, doc in zip(lines[:3], docs):
        checks.check_link(db, case, line.id, doc.id)
    db.commit()
    return case


def _propose_export(db, case):
    p = service.create_proposal(db, case, ProposalKind.EXPORT, "Export", "Export comptable", case.revision)
    db.commit()
    return p


def test_export_before_the_summary_is_approved_is_blocked_409(db, seeded):
    from fastapi import HTTPException

    from app.core.models import Export
    expert = seeded["users"]["expert"]
    case = _case_ready_for_export(db, seeded)
    allowed, why = service.export_allowed(db, case)
    assert allowed is False and "synthèse non approuvée" in why
    p = _propose_export(db, case)
    with pytest.raises(HTTPException) as e:
        service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))
    assert e.value.status_code == 409 and e.value.detail.startswith("Export bloqué : synthèse non approuvée")
    assert db.query(Export).count() == 0
    approve_summary(db, case)
    assert service.export_allowed(db, case) == (True, None)
    out = service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))
    assert out.export_id is not None                                   # the same proposal now goes through


def test_export_after_a_new_piece_is_blocked_409(db, seeded, make_client):
    from tests.core.test_security import PDF
    case, exp = _approved_export(db, seeded)
    sami = make_client()
    login(sami, "sami")
    url = f"/api/cases/{case.id}/exports/{exp.id}"
    assert sami.get(url).status_code == 200
    service.add_document(db, seeded["users"]["sami"], case, "tardive.pdf", PDF)       # reopens the case
    allowed, why = service.export_allowed(db, case)
    assert allowed is False and "Export bloqué" in why
    acc = make_client()
    tok = login(acc, "expert")
    p = _propose_export(db, case)
    r = acc.post(f"/api/cases/{case.id}/proposals/{p.id}/decision",
                 json={"action": "approve", "seen_content_hash": p.content_hash}, headers={"X-CSRF-Token": tok})
    assert r.status_code == 409 and r.json()["detail"].startswith("Export bloqué")
    assert sami.get(url).status_code == 404                           # the old export no longer matches the case
    assert acc.get(url).status_code == 200                            # the cabinet keeps its history


def test_client_downloads_only_an_approved_export_of_their_own_case(db, seeded, make_client):
    from sqlalchemy import select

    from app.core.models import Event, Export
    case, exp = _approved_export(db, seeded)
    sami, leila = make_client(), make_client()
    login(sami, "sami")
    login(leila, "leila")
    url = f"/api/cases/{case.id}/exports/{exp.id}"
    r = sami.get(url)                                                   # approved, own case -> 200
    assert r.status_code == 200
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"), newline=""), delimiter=";"))
    assert len(rows) == 3 and sum(parse_tnd(x["net_a_payer"]) for x in rows) == 2_026_000
    assert sami.get(url + "?format=xlsx").status_code == 200
    assert leila.get(url).status_code == 404                            # another client's case
    assert leila.get(url + "?format=xlsx").status_code == 404
    assert sami.get(f"/api/cases/{case.id}/exports/{exp.id + 999}").status_code == 404
    assert sami.get(url + "/verify").status_code == 403                # verify stays the cabinet's

    # an export whose proposal is not approved never reaches the client (defence in depth: such a row is not
    # created by decide(); even if it existed it would be refused)
    p = _propose_export(db, case)
    fake = Export(case_id=case.id, proposal_id=p.id, filename="x.csv", stored_name=exp.stored_name)
    db.add(fake)
    db.commit()
    assert sami.get(f"/api/cases/{case.id}/exports/{fake.id}").status_code == 404

    ev = db.execute(select(Event).where(Event.case_id == case.id, Event.action == "export.downloaded")
                    .order_by(Event.seq)).scalars().all()
    client_ev = [e for e in ev if e.actor == f"user:{seeded['users']['sami'].id}"]
    assert len(client_ev) == 2                                          # csv + xlsx, audited with the actor
    for e in client_ev:
        assert "net_a_payer" not in e.inputs_json and "2026" not in (e.result or "")   # never the content
