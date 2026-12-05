"""Purchase journal (Excel) vs bank debits — owner: B. CONTRACT §6. Each test = one claim made to the jury."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.models import CheckResult, Event, JournalLine, Proposal, ProposalKind, ProposalStatus
from app.core.money import parse_tnd
from app.dossiers import checks, journal, service
from tests.conftest import login
from tests.dossiers.factory import A101, A102, A103_R, A103_V1, BANK, add_bank, add_doc, add_invoice, new_case

DEMO = Path(__file__).resolve().parents[2] / "demo"


def xlsx_rows(path: Path) -> list[dict]:
    """What C's ingest gives B (CONTRACT §6) — a minimal reader for the tests: date | fournisseur | référence |
    montant à payer | devise, amount cell = column D."""
    from openpyxl import load_workbook
    ws = load_workbook(path, read_only=True, data_only=True).active
    out = []
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not any(row):
            continue
        d, supplier, ref, amount, cur = (list(row) + [None] * 5)[:5]
        out.append({"sheet": ws.title, "cell": f"D{i}", "row_index": i, "op_date": d, "supplier": supplier,
                    "reference": ref, "raw_amount": None if amount is None else str(amount),
                    "amount_millimes": parse_tnd(str(amount)) if amount is not None else None,
                    "currency": cur or "TND"})
    return out


def _justified_case(db, seeded):
    """The real scenario after the client's answer: 3/3 debits justified (A-101, A-102, A-103-R)."""
    sami = seeded["users"]["sami"]
    case = new_case(db, sami)
    lines = add_bank(db, case, sami, BANK)
    a101 = add_invoice(db, case, sami, **A101)
    add_invoice(db, case, sami, **A103_V1)
    a102 = add_invoice(db, case, sami, **A102)
    a103r = add_invoice(db, case, sami, **A103_R)
    checks.classify_scope(db, case)
    checks.resolve_versions(db, case)
    for line, doc in zip(lines[:3], (a101, a102, a103r)):
        checks.check_link(db, case, line.id, doc.id)
    return case, lines


def _import(db, seeded, case, path: Path):
    doc = add_doc(db, case, seeded["users"]["sami"], name=path.name, family="journal",
                  mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return journal.import_journal(db, case, doc, xlsx_rows(path)), doc


def _status(res, supplier_word):
    return next(r for r in res if supplier_word in r["supplier"])


# ---- import + check -----------------------------------------------------------------------------------
def test_journal_v1_gap_stays_open_even_at_3_of_3(db, seeded):
    case, lines = _justified_case(db, seeded)
    _import(db, seeded, case, DEMO / "01-depart" / "journal_achats_novembre.xlsx")
    res = journal.check_journal(db, case)

    c = checks.counters(db, case)
    assert c.justified == 3 and c.bank_lines_in_scope == 3      # the journal never moves "paiement justifié"
    assert c.journal_lines == 3 and c.journal_open == 1
    cap = _status(res, "Cap")
    assert cap["status"] == "conflict" and cap["gap"] == "100,000"
    assert cap["bank_line_id"] == lines[2].id and cap["cell"] == "D4"
    assert "696,000" in cap["message"] and "596,000" in cap["message"] and "100,000" in cap["message"]
    assert {r["status"] for r in res if r is not cap} == {"ok"}
    chk = db.execute(select(CheckResult).where(CheckResult.case_id == case.id,
                                               CheckResult.code == "JOURNAL_MATCHES_DEBIT")).scalars().all()
    assert len(chk) == 3 and all(x.expected and x.observed for x in chk)
    bad = next(x for x in chk if not x.ok)
    assert (bad.expected, bad.observed, bad.bank_line_id) == ("596,000", "696,000", lines[2].id)
    alerts = [a for a in checks.case_alerts(db, case) if a["type"] == "journal_conflict"]
    assert len(alerts) == 1 and alerts[0]["debit"] == "596,000" and alerts[0]["amount"] == "696,000"


def test_journal_v2_replaces_v1_and_closes_the_gap(db, seeded):
    case, _ = _justified_case(db, seeded)
    v1, _ = _import(db, seeded, case, DEMO / "01-depart" / "journal_achats_novembre.xlsx")
    v2, _ = _import(db, seeded, case, DEMO / "02-reponse" / "journal_achats_novembre_v2.xlsx")
    res = journal.check_journal(db, case)
    assert {r["status"] for r in res} == {"ok"} and len(res) == 3
    assert checks.counters(db, case).journal_open == 0
    assert not any(a["type"] == "journal_conflict" for a in checks.case_alerts(db, case))
    # originals stay readable, each new line points to the one it replaces
    for old in v1:
        db.refresh(old)
        assert old.active is False
    assert sorted(n.replaces_id for n in v2) == sorted(o.id for o in v1)
    assert db.execute(select(JournalLine).where(JournalLine.case_id == case.id)).scalars().all().__len__() == 6


def test_duplicated_line_is_counted_once_and_flagged(db, seeded):
    case, lines = _justified_case(db, seeded)
    _import(db, seeded, case, DEMO / "tests" / "journal_ligne_dupliquee.xlsx")
    res = journal.check_journal(db, case)
    dups = [r for r in res if r["status"] == "duplicate"]
    assert len(dups) == 1 and "Atlas" in dups[0]["supplier"] and "D2" in dups[0]["message"]
    atlas_ok = [r for r in res if "Atlas" in r["supplier"] and r["status"] == "ok"]
    assert len(atlas_ok) == 1 and atlas_ok[0]["bank_line_id"] == lines[0].id   # one debit, matched once
    c = checks.counters(db, case)
    assert c.journal_lines == 4 and c.journal_open == 2                         # duplicate + Cap gap
    assert any(a["status"] == "duplicate" for a in checks.case_alerts(db, case) if a["type"] == "journal_conflict")


def test_entry_without_debit_is_informative_not_open(db, seeded):
    case, _ = _justified_case(db, seeded)
    doc = add_doc(db, case, seeded["users"]["sami"], name="j.xlsx", family="journal")
    journal.import_journal(db, case, doc, [
        {"sheet": "S", "cell": "D2", "row_index": 2, "op_date": "28/11/2026", "supplier": "Fournisseur Non Payé Démo",
         "reference": "Z-9", "raw_amount": "50,000", "amount_millimes": 50_000, "currency": "TND"},
        {"sheet": "S", "cell": "D3", "row_index": 3, "op_date": "06/11/2026", "supplier": "Atelier Atlas Démo",
         "raw_amount": "??", "amount_millimes": None, "currency": "TND"}])
    res = journal.check_journal(db, case)
    assert [r["status"] for r in res] == ["review", "no_debit"]                # unreadable amount -> review
    assert checks.counters(db, case).journal_open == 1


def test_import_is_idempotent_and_an_older_file_never_wins(db, seeded):
    case, _ = _justified_case(db, seeded)
    sami = seeded["users"]["sami"]
    old_doc = add_doc(db, case, sami, name="v1.xlsx", family="journal")
    new_doc = add_doc(db, case, sami, name="v2.xlsx", family="journal")
    v2 = journal.import_journal(db, case, new_doc, xlsx_rows(DEMO / "02-reponse" / "journal_achats_novembre_v2.xlsx"))
    assert journal.import_journal(db, case, new_doc, xlsx_rows(DEMO / "02-reponse" /
                                                                "journal_achats_novembre_v2.xlsx")) == v2
    v1 = journal.import_journal(db, case, old_doc, xlsx_rows(DEMO / "01-depart" / "journal_achats_novembre.xlsx"))
    assert all(not x.active for x in v1) and all(x.active for x in v2)
    assert checks.counters(db, case).journal_open == 0


# ---- accountant correction ------------------------------------------------------------------------------
def test_manual_correction_keeps_original_and_stales_proposals(db, seeded):
    expert = seeded["users"]["expert"]
    case, _ = _justified_case(db, seeded)
    v1, _ = _import(db, seeded, case, DEMO / "01-depart" / "journal_achats_novembre.xlsx")
    journal.check_journal(db, case)
    p = service.create_proposal(db, case, ProposalKind.REMINDER, "Journal", "Merci d'envoyer le journal corrigé",
                                case.revision)
    db.commit()
    rev = case.revision
    cap = next(x for x in v1 if "Cap" in x.supplier)

    new = journal.correct_journal_line(db, expert, case, cap.id, "596,000", "Montant vérifié sur la facture A-103-R")
    db.refresh(cap)
    db.refresh(p)
    assert new.active and new.replaces_id == cap.id and new.amount_millimes == 596_000
    assert new.corrected_by and new.correction_reason and new.document_id is None
    assert cap.active is False and cap.amount_millimes == 696_000               # the original is never overwritten
    assert case.revision == rev + 1 and p.status == ProposalStatus.STALE
    assert checks.counters(db, case).journal_open == 0
    assert db.execute(select(Event).where(Event.action == "journal.corrected")).scalar_one()
    view = service.build_case_view(db, expert, case)
    by_id = {j.id: j for j in view.journal_lines}
    assert by_id[cap.id].active is False and "correction" in by_id[cap.id].message
    assert by_id[new.id].status == "ok" and by_id[new.id].amount_display == "596,000"
    # an already replaced line cannot be corrected again
    with pytest.raises(HTTPException) as e:
        journal.correct_journal_line(db, expert, case, cap.id, "1,000", "x")
    assert e.value.status_code == 409


def test_correction_needs_accountant_reason_and_valid_amount(db, seeded):
    case, _ = _justified_case(db, seeded)
    v1, _ = _import(db, seeded, case, DEMO / "01-depart" / "journal_achats_novembre.xlsx")
    db.commit()
    for user, amount, reason, code in [(seeded["users"]["sami"], "596,000", "ok", 403),
                                       (seeded["users"]["expert"], "596,000", "  ", 400),
                                       (seeded["users"]["expert"], "596.0.0", "ok", 400)]:
        with pytest.raises(HTTPException) as e:
            journal.correct_journal_line(db, user, case, v1[2].id, amount, reason)
        assert e.value.status_code == code


def test_client_never_sees_the_journal_nor_corrects_it(db, seeded, make_client, monkeypatch):
    from tests.agent.fakes import install_fake_model
    install_fake_model(monkeypatch)                   # the correction relaunches the analysis
    sami, expert = seeded["users"]["sami"], seeded["users"]["expert"]
    case, _ = _justified_case(db, seeded)
    v1, _ = _import(db, seeded, case, DEMO / "01-depart" / "journal_achats_novembre.xlsx")
    db.commit()
    assert service.build_case_view(db, sami, case).journal_lines == []
    assert len(service.build_case_view(db, expert, case).journal_lines) == 3

    url = f"/api/cases/{case.id}/journal/{v1[2].id}/correction"
    client = make_client()
    tok = login(client, "sami")
    assert client.post(url, data={"amount": "596,000", "reason": "x", "csrf_token": tok},
                       headers={"X-CSRF-Token": tok}).status_code in (403, 404)
    assert client.get(f"/api/cases/{case.id}").json().get("journal_lines") in (None, [])

    acc = make_client()
    tok = login(acc, "expert")
    assert acc.post(url, data={"amount": "596,000", "reason": "x"}).status_code == 403    # no CSRF token
    r = acc.post(url, data={"amount": "596,000", "reason": "vérifié", "csrf_token": tok},
                 headers={"X-CSRF-Token": tok})
    assert r.status_code == 200, r.text
    assert r.json()["replaces_id"] == v1[2].id


# ---- correction through the API relaunches the analysis (defect seen at 21:30) ----------------------------
def test_api_correction_relaunches_analysis_3_of_3_and_closes_the_gap(db, seeded, make_client, monkeypatch):
    """Real demo files, real agent + fake model (no network). Before: 3/3 + journal gap 100,000. The accountant
    corrects D4 696,000 -> 596,000 with a reason: the analysis runs again by itself -> still 3/3, journal_open 0,
    the original line stays visible (inactive), audit journal.corrected."""
    from tests.agent.fakes import install_fake_model
    install_fake_model(monkeypatch)
    sami = seeded["users"]["sami"]
    case = service.create_case(db, sami, "Novembre", period="2026-11")
    for f in [DEMO / "01-depart" / "releve_bancaire_novembre.csv", DEMO / "01-depart" / "Facture_A-101_Atlas.pdf",
              DEMO / "02-reponse" / "Facture_A-102_Sahel.pdf",
              DEMO / "02-reponse" / "Facture_A-103-R_Cap_rectificative.pdf",
              DEMO / "01-depart" / "journal_achats_novembre.xlsx"]:
        service.add_document(db, sami, case, f.name, f.read_bytes())
    db.commit()
    acc = make_client()
    tok = login(acc, "expert")
    assert acc.post(f"/api/cases/{case.id}/analyze", headers={"X-CSRF-Token": tok}).status_code == 200
    v = acc.get(f"/api/cases/{case.id}").json()
    c = v["case"]["counters"]
    assert (c["justified"], c["bank_lines_in_scope"], c["journal_open"]) == (3, 3, 1)
    cap = next(j for j in v["journal_lines"] if j["active"] and j["status"] == "conflict")
    assert cap["amount_millimes"] == 696_000 and cap["cell"] == "D4"
    rev = v["case"]["revision"]

    r = acc.post(f"/api/cases/{case.id}/journal/{cap['id']}/correction",
                 data={"amount": "596,000", "reason": "Montant vérifié sur la facture A-103-R"},
                 headers={"X-CSRF-Token": tok})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "analyzing" and r.json()["revision"] == rev + 1

    v = acc.get(f"/api/cases/{case.id}").json()                     # TestClient ran the background analysis
    c = v["case"]["counters"]
    assert v["case"]["revision"] == rev + 1 and v["case"]["status"] == "waiting_validation"
    assert (c["justified"], c["bank_lines_in_scope"], c["journal_open"]) == (3, 3, 0)
    by_id = {j["id"]: j for j in v["journal_lines"]}
    assert by_id[cap["id"]]["active"] is False and by_id[cap["id"]]["amount_millimes"] == 696_000
    assert by_id[cap["id"]]["message"] == "Remplacée par une correction du cabinet"
    new = next(j for j in v["journal_lines"] if j["replaces_id"] == cap["id"])
    assert new["active"] and new["status"] == "ok" and new["corrected_by"] and new["correction_reason"]
    assert [p["kind"] for p in v["proposals"] if p["status"] == "pending"] == ["summary"]
    ev = db.execute(select(Event).where(Event.action == "journal.corrected", Event.case_id == case.id)).scalar_one()
    assert ev.actor.startswith("user:") and ev.ts
