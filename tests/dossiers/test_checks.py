"""Deterministic controls (owner: B). Each test = one claim made to the jury: plain code decides."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.models import BankLine, CheckResult, Document, DocStatus, LinkStatus
from app.dossiers import checks
from tests.dossiers.factory import (A101, A102, A103_R, A103_V1, BANK, add_bank, add_invoice, invoice_fields,
                                    keep_version, new_case)


def _codes(results):
    return {c.code: c for c in results}


def _setup(db, seeded):
    u = seeded["users"]["sami"]
    return u, new_case(db, u)


# ---- 1. Invoice controls ----------------------------------------------------------------------------
def test_clean_invoice_passes_every_control(db, seeded):
    u, case = _setup(db, seeded)
    d = add_invoice(db, case, u, **A101)
    res = _codes(checks.check_invoice(db, case, d.id))
    assert all(c.ok for c in res.values()), [c.message for c in res.values() if not c.ok]
    for code in ("TTC_EQUALS_HT_PLUS_VAT", "VAT_EQUALS_RATE_X_HT", "STAMP_PRESENT",
                 "PAYABLE_EQUALS_TTC_PLUS_STAMP", "MF_FORMAT", "INVOICE_DATE_IN_PERIOD"):
        assert code in res


def test_wrong_ttc_shows_exact_gap(db, seeded):
    u, case = _setup(db, seeded)
    d = add_invoice(db, case, u, **A103_V1)  # 500 + 95 = 595 but 695 printed
    res = _codes(checks.check_invoice(db, case, d.id))
    c = res["TTC_EQUALS_HT_PLUS_VAT"]
    assert not c.ok and c.expected == "595,000" and c.observed == "695,000"
    assert "écart 100,000" in c.message


def test_vat_rates_19_13_7_and_other_rate_goes_to_review(db, seeded):
    u, case = _setup(db, seeded)
    ok13 = add_invoice(db, case, u, **invoice_fields("A-401", "Pharma Démo", "9990401/G/A/M/000", "08/11/2026",
                                                     "100,000", "13,000", "113,000", rate="13"))
    ok7 = add_invoice(db, case, u, **invoice_fields("A-7", "Pharma Démo", "9990401/G/A/M/000", "08/11/2026",
                                                    "100,000", "7,000", "107,000", rate="7 %"))
    bad = add_invoice(db, case, u, **invoice_fields("A-402", "Bizarre Démo", "9990402/H/A/M/000", "08/11/2026",
                                                    "100,000", "21,000", "121,000", rate="21"))
    wrong_vat = add_invoice(db, case, u, **invoice_fields("A-9", "X Démo", "9990409/H/A/M/000", "08/11/2026",
                                                          "100,000", "18,000", "118,000", rate="19"))
    assert _codes(checks.check_invoice(db, case, ok13.id))["VAT_EQUALS_RATE_X_HT"].ok
    assert _codes(checks.check_invoice(db, case, ok7.id))["VAT_EQUALS_RATE_X_HT"].ok
    r = _codes(checks.check_invoice(db, case, bad.id))
    assert not r["VAT_RATE_COVERED"].ok and "revue" in r["VAT_RATE_COVERED"].message
    w = _codes(checks.check_invoice(db, case, wrong_vat.id))["VAT_EQUALS_RATE_X_HT"]
    assert not w.ok and w.expected == "19,000"


def test_rate_parsing_never_uses_float():
    assert checks.parse_rate("19") == 19 and checks.parse_rate("19,0 %") == 19 and checks.parse_rate("7.00") == 7
    assert checks.parse_rate("19,5") is None and checks.parse_rate("abc") is None


def test_missing_stamp_and_payable_mismatch(db, seeded):
    u, case = _setup(db, seeded)
    d = add_invoice(db, case, u, **invoice_fields("A-5", "Atelier Atlas Démo", "9990101/A/A/M/000", "04/11/2026",
                                                  "100,000", "19,000", "119,000", stamp=None, payable="125,000"))
    res = _codes(checks.check_invoice(db, case, d.id))
    assert not res["STAMP_PRESENT"].ok
    pay = res["PAYABLE_EQUALS_TTC_PLUS_STAMP"]
    assert not pay.ok and pay.expected == "119,000" and pay.observed == "125,000"


def test_matricule_format_and_mandatory_fields(db, seeded):
    u, case = _setup(db, seeded)
    f = dict(A101, matricule_fiscal="12AB", invoice_number=None)
    d = add_invoice(db, case, u, **f)
    res = checks.check_invoice(db, case, d.id)
    mf = next(c for c in res if c.code == "MF_FORMAT")
    assert not mf.ok
    missing = [c for c in res if c.code == "FIELD_MISSING"]
    assert len(missing) == 1 and missing[0].expected == "invoice_number"


def test_wrong_month_is_an_alert_not_a_deletion(db, seeded):
    u, case = _setup(db, seeded)
    d = add_invoice(db, case, u, **invoice_fields("A-301", "Atelier Atlas Démo", "9990101/A/A/M/000",
                                                  "03/12/2026", "300,000", "57,000", "357,000"))
    res = _codes(checks.check_invoice(db, case, d.id))
    c = res["INVOICE_DATE_IN_PERIOD"]
    assert not c.ok and "mauvais mois" in c.message
    db.commit()
    assert db.get(Document, d.id).status == DocStatus.ACTIVE
    assert any(a["type"] == "wrong_period" for a in checks.case_alerts(db, case))


def test_check_invoice_is_idempotent(db, seeded):
    u, case = _setup(db, seeded)
    d = add_invoice(db, case, u, **A101)
    n1 = len(checks.check_invoice(db, case, d.id))
    checks.check_invoice(db, case, d.id)
    stored = db.execute(select(CheckResult).where(CheckResult.document_id == d.id)).scalars().all()
    assert len(stored) == n1


# ---- 2. check_link ----------------------------------------------------------------------------------
def test_link_statuses_justified_conflict_missing_review(db, seeded):
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, BANK)
    a101 = add_invoice(db, case, u, **A101)
    a103 = add_invoice(db, case, u, **A103_V1)
    unreadable = add_invoice(db, case, u, **dict(A102, amount_payable=None, total_ttc=None))

    l1 = checks.check_link(db, case, lines[0].id, a101.id, "fournisseur et montant")
    assert l1.status == LinkStatus.JUSTIFIED

    l3 = checks.check_link(db, case, lines[2].id, a103.id)
    assert l3.status == LinkStatus.CONFLICT
    assert l3.document_id == a103.id  # a wrong amount does NOT prevent linking the document
    assert "696,000" in l3.reason and "596,000" in l3.reason and "100,000" in l3.reason

    l2 = checks.check_link(db, case, lines[1].id, unreadable.id)
    assert l2.status == LinkStatus.REVIEW

    l2b = checks.check_link(db, case, lines[1].id, None)
    assert l2b.status == LinkStatus.MISSING and "239,000" in l2b.reason


def test_one_millime_tolerance(db, seeded):
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, [("06/11/2026", "VIR ATLAS ATEL", "1191,001"),
                                   ("07/11/2026", "VIR ATLAS ATEL", "1191,002")])
    d = add_invoice(db, case, u, **A101)
    assert checks.check_link(db, case, lines[0].id, d.id).status == LinkStatus.JUSTIFIED
    d2 = add_invoice(db, case, u, **dict(A101, invoice_number="A-111"))
    assert checks.check_link(db, case, lines[1].id, d2.id).status == LinkStatus.CONFLICT


def test_ambiguous_same_amount_goes_to_review(db, seeded):
    u, case = _setup(db, seeded)
    (line,) = add_bank(db, case, u, [("16/11/2026", "VIR MED", "449,000")])
    m1 = add_invoice(db, case, u, **invoice_fields("M-1", "Med Transport Démo", "9990301/E/A/M/000",
                                                   "15/11/2026", "376,471", "71,529", "448,000"))
    add_invoice(db, case, u, **invoice_fields("M-2", "Medina Bureau Démo", "9990302/F/A/M/000",
                                              "15/11/2026", "376,471", "71,529", "448,000"))
    assert len(checks.find_candidates(db, case, line.id)) == 2
    link = checks.check_link(db, case, line.id, m1.id)
    assert link.status == LinkStatus.REVIEW and "Ambigu" in link.reason


def test_same_document_cannot_justify_two_debits(db, seeded):
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, [("06/11/2026", "VIR ATLAS ATEL", "1191,000"),
                                   ("07/11/2026", "VIR ATLAS ATEL", "1191,000")])
    d = add_invoice(db, case, u, **A101)
    assert checks.check_link(db, case, lines[0].id, d.id).status == LinkStatus.JUSTIFIED
    assert checks.check_link(db, case, lines[1].id, d.id).status == LinkStatus.REVIEW


# ---- 3. Versions -------------------------------------------------------------------------------------
def test_rectificative_waits_for_the_accountant_then_supersedes(db, seeded):
    """Cahier §2/§4: a rectificative is « soumis à décision »: both versions stay visible and active until the
    expert confirms the retained one; then the other is SUPERSEDED (never deleted) and it stays so."""
    u, case = _setup(db, seeded)
    old = add_invoice(db, case, u, **A103_V1)
    new = add_invoice(db, case, u, **A103_R)
    changes = checks.resolve_versions(db, case)
    db.commit()
    assert old.status == new.status == DocStatus.ACTIVE and new.replaces_id is None
    assert any(c.get("flag") == "VERSION_TO_CONFIRM" and c["old_document_id"] == old.id for c in changes)
    [p] = checks.pending_versions(db, case)
    assert (p["old_document_id"], p["new_document_id"], p["kind"]) == (old.id, new.id, "rectificative")
    assert old.status_reason.startswith(checks.VERSION_PENDING_PREFIX)
    chk = db.execute(select(CheckResult).where(CheckResult.code == "VERSION_TO_CONFIRM")).scalar_one()
    assert chk.expected and chk.observed and chk.document_id == new.id
    checks.resolve_versions(db, case)                                     # idempotent: still waiting
    assert old.status == DocStatus.ACTIVE and len(checks.pending_versions(db, case)) == 1

    out = keep_version(db, case, new, "TTC corrigé vérifié")
    assert out["superseded"] == [old.id]
    db.refresh(old)
    assert old.status == DocStatus.SUPERSEDED and "décision du cabinet" in old.status_reason
    checks.resolve_versions(db, case)                                     # the decision survives re-analysis
    checks.resolve_versions(db, case)
    assert old.status == DocStatus.SUPERSEDED and new.replaces_id == old.id and new.status == DocStatus.ACTIVE
    assert checks.pending_versions(db, case) == []


def test_rectificative_by_explicit_field(db, seeded):
    u, case = _setup(db, seeded)
    old = add_invoice(db, case, u, **A103_V1)
    new = add_invoice(db, case, u, **dict(A103_R, invoice_number="C-900", rectifies_invoice="A 103"))
    checks.resolve_versions(db, case)
    [p] = checks.pending_versions(db, case)
    assert (p["old_document_id"], p["new_document_id"]) == (old.id, new.id)
    keep_version(db, case, new)
    checks.resolve_versions(db, case)
    assert old.status == DocStatus.SUPERSEDED and new.replaces_id == old.id


def test_line_is_to_verify_until_the_version_is_confirmed(db, seeded):
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, BANK)
    old = add_invoice(db, case, u, **A103_V1)
    new = add_invoice(db, case, u, **A103_R)
    checks.resolve_versions(db, case)
    for doc in (new, old):                                     # whichever version the agent proposes
        link = checks.check_link(db, case, lines[2].id, doc.id)
        assert link.status == LinkStatus.REVIEW and link.reason.startswith("À vérifier — rectificatif à confirmer")
    # the agent declaring both as "ambiguous" is the same thing: a version decision, not a supplier choice
    link = checks.check_link(db, case, lines[2].id, None, ambiguous_candidates=[old.id, new.id])
    assert link.status == LinkStatus.REVIEW and "rectificatif à confirmer" in link.reason
    alerts = checks.case_alerts(db, case)
    assert {a["type"] for a in alerts if a.get("cabinet_decision")} == {"review", "version_to_confirm"}

    keep_version(db, case, new)                                # new revision: the agent links again
    checks.resolve_versions(db, case)
    link = checks.check_link(db, case, lines[2].id, old.id)    # old copy -> redirected to the retained one
    assert link.document_id == new.id and link.status == LinkStatus.JUSTIFIED


def test_compare_versions_field_by_field(db, seeded):
    u, case = _setup(db, seeded)
    old = add_invoice(db, case, u, **A103_V1)
    new = add_invoice(db, case, u, **A103_R)
    rows = {r["field"]: r for r in checks.compare_versions(db, case, old.id, new.id)}
    assert [r for r in rows] == ["invoice_number", "invoice_date", "supplier_name", "total_ht", "vat_amount",
                                 "total_ttc", "stamp_duty", "amount_payable"]
    assert (rows["total_ttc"]["a"], rows["total_ttc"]["b"], rows["total_ttc"]["changed"]) ==         ("695,000", "595,000", True)
    assert rows["total_ht"]["changed"] is False and rows["vat_amount"]["changed"] is False
    assert rows["supplier_name"]["changed"] is False and rows["invoice_number"]["changed"] is True
    assert rows["amount_payable"]["b"] == "596,000"
    other = new_case(db, u)
    with pytest.raises(ValueError):
        checks.compare_versions(db, other, old.id, new.id)


def test_same_number_divergent_versions_can_be_confirmed(db, seeded):
    u, case = _setup(db, seeded)
    a = add_invoice(db, case, u, **A102)
    b = add_invoice(db, case, u, **dict(A102, total_ht="300,000", vat_amount="57,000", total_ttc="357,000",
                                        amount_payable="358,000"))
    checks.resolve_versions(db, case)
    [p] = checks.pending_versions(db, case)
    assert p["kind"] == "same_number" and {p["old_document_id"], p["new_document_id"]} == {a.id, b.id}
    keep_version(db, case, a, "Le second exemplaire est un brouillon")
    checks.resolve_versions(db, case)
    assert b.status == DocStatus.SUPERSEDED and a.status == DocStatus.ACTIVE
    assert checks.pending_versions(db, case) == []


def test_photo_then_pdf_is_a_duplicate_counted_once(db, seeded):
    u, case = _setup(db, seeded)
    photo = add_invoice(db, case, u, name="Photo_facture.jpg", mime="image/jpeg", **A102)
    pdf = add_invoice(db, case, u, name="Facture.pdf", **A102)
    checks.resolve_versions(db, case)
    assert photo.status == DocStatus.DUPLICATE and photo.duplicate_of_id == pdf.id  # the PDF is the better copy
    assert pdf.status == DocStatus.ACTIVE


def test_same_number_different_amounts_is_flagged_not_merged(db, seeded):
    u, case = _setup(db, seeded)
    a = add_invoice(db, case, u, **A102)
    b = add_invoice(db, case, u, **dict(A102, total_ht="300,000", vat_amount="57,000", total_ttc="357,000",
                                        amount_payable="358,000"))
    flags = checks.resolve_versions(db, case)
    assert a.status == DocStatus.ACTIVE and b.status == DocStatus.ACTIVE
    assert any(f.get("flag") == "DUPLICATE_NUMBER" for f in flags)


def test_two_suppliers_same_number_are_not_duplicates(db, seeded):
    u, case = _setup(db, seeded)
    a = add_invoice(db, case, u, **A102)
    b = add_invoice(db, case, u, **dict(A102, supplier_name="Autre Démo", matricule_fiscal="9990999/B/A/M/000"))
    checks.resolve_versions(db, case)
    assert a.status == b.status == DocStatus.ACTIVE


def test_byte_duplicate_from_upload_is_kept(db, seeded):
    u, case = _setup(db, seeded)
    a = add_invoice(db, case, u, **A102)
    b = add_invoice(db, case, u, **A102)
    b.sha256 = a.sha256
    b.status, b.duplicate_of_id = DocStatus.DUPLICATE, a.id
    db.flush()
    checks.resolve_versions(db, case)
    assert b.status == DocStatus.DUPLICATE and b.duplicate_of_id == a.id


# ---- 4. Scope --------------------------------------------------------------------------------------
def test_bank_fees_salaries_internal_transfers_out_of_scope(db, seeded):
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, BANK + [("30/11/2026", "COMMISSION SUR VIREMENT", "2,500"),
                                          ("28/11/2026", "VIR SALAIRE NOVEMBRE", "3000,000"),
                                          ("29/11/2026", "VIR INTERNE VERS EPARGNE", "500,000"),
                                          ("29/11/2026", "VIR COMPTOIR SFAX", "80,000")])
    changed = checks.classify_scope(db, case)
    db.commit()
    out = {bl.label: bl for bl in db.execute(select(BankLine).where(BankLine.case_id == case.id)).scalars()}
    for label in ("FRAIS TENUE DE COMPTE", "COMMISSION SUR VIREMENT", "VIR SALAIRE NOVEMBRE",
                  "VIR INTERNE VERS EPARGNE"):
        assert out[label].in_scope is False and out[label].scope_reason
    for label in ("VIR ATLAS ATEL", "PRLV SAHEL PAP", "VIR CAP SERVICES", "VIR COMPTOIR SFAX"):
        assert out[label].in_scope is True
    assert len(changed) == 4
    assert checks.classify_scope(db, case) == []  # idempotent
    assert checks.counters(db, case).bank_lines_in_scope == len(lines) - 4


# ---- 5. Totals: acceptance test of the scenario ----------------------------------------------------
def _final_scenario(db, seeded, with_duplicate_photo=True):
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, BANK)
    a101 = add_invoice(db, case, u, **A101)
    a103 = add_invoice(db, case, u, **A103_V1)
    a102 = add_invoice(db, case, u, name="Facture_A-102.pdf", **A102)
    if with_duplicate_photo:
        add_invoice(db, case, u, name="Photo_facture.jpg", mime="image/jpeg", **A102)
    a103r = add_invoice(db, case, u, **A103_R)
    keep_version(db, case, a103r)                     # « l'expert confirme la version retenue »
    checks.classify_scope(db, case)
    checks.resolve_versions(db, case)
    # the agent proposes a candidate for each in-scope line; plain code decides
    checks.check_link(db, case, lines[0].id, a101.id)
    checks.check_link(db, case, lines[1].id, a102.id)
    checks.check_link(db, case, lines[2].id, a103r.id)
    db.commit()
    return case, lines, (a101, a102, a103, a103r)


def test_acceptance_totals_2026_tnd(db, seeded):
    case, _, _ = _final_scenario(db, seeded)
    t = checks.totals(db, case)
    assert (t.total_ht, t.total_vat, t.total_ttc, t.total_stamp, t.total_payable) == \
        (1_700_000, 323_000, 2_023_000, 3_000, 2_026_000)
    assert t.display["total_payable"].replace(" ", " ") == "2 026,000"
    c = checks.counters(db, case)
    assert (c.bank_lines_in_scope, c.justified, c.conflict, c.missing, c.review) == (3, 3, 0, 0, 0)
    assert c.documents_active == 4  # bank CSV + 3 retained invoices (photo duplicate + old A-103 excluded)
    assert checks.case_alerts(db, case) == []


def test_totals_ignore_superseded_even_if_linked(db, seeded):
    case, lines, (_, _, a103, _) = _final_scenario(db, seeded)
    # even if someone forces a justified link to the old version, it never counts
    from app.core.models import Link
    db.add(Link(case_id=case.id, bank_line_id=lines[3].id, document_id=a103.id, status=LinkStatus.JUSTIFIED,
                reason="forcé", revision=case.revision))
    db.commit()
    assert checks.totals(db, case).total_payable == 2_026_000


def test_start_of_scenario_counters(db, seeded):
    """Before the client answers: 1 justified, 1 missing, 1 conflict; bank fee out of scope."""
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, BANK)
    a101 = add_invoice(db, case, u, **A101)
    a103 = add_invoice(db, case, u, **A103_V1)
    checks.classify_scope(db, case)
    checks.resolve_versions(db, case)
    checks.check_link(db, case, lines[0].id, a101.id)
    checks.check_link(db, case, lines[1].id, None)
    checks.check_link(db, case, lines[2].id, a103.id)
    db.commit()
    c = checks.counters(db, case)
    assert (c.bank_lines_in_scope, c.justified, c.missing, c.conflict) == (3, 1, 1, 1)
    types = sorted(a["type"] for a in checks.case_alerts(db, case))
    assert types == ["conflict", "missing"]
    assert checks.totals(db, case).total_payable == 1_191_000


# ---- UI contract: every control carries expected / observed (the review screen draws the red equation) ----
def test_every_control_has_expected_and_observed(db, seeded):
    u, case = _setup(db, seeded)
    lines = add_bank(db, case, u, BANK + [("06/11/2026", "VIR ATLAS ATEL", "1191,000"),
                                          ("16/11/2026", "VIR MED", "449,000")])
    a101 = add_invoice(db, case, u, **A101)
    a103r = add_invoice(db, case, u, **A103_R)                        # dated after the 23/11 payment
    add_invoice(db, case, u, **A102)
    add_invoice(db, case, u, name="Photo.jpg", mime="image/jpeg",      # same number, supplier unreadable
                **dict(A102, supplier_name=None, matricule_fiscal=None))
    add_invoice(db, case, u, **dict(A102, invoice_number="A-150", rectifies_invoice="Z-999"))
    m1 = add_invoice(db, case, u, **invoice_fields("M-1", "Med Transport Démo", "9990301/E/A/M/000",
                                                   "15/11/2026", "376,471", "71,529", "448,000"))
    add_invoice(db, case, u, **invoice_fields("M-2", "Medina Bureau Démo", "9990302/F/A/M/000",
                                              "15/11/2026", "376,471", "71,529", "448,000"))
    bad = add_invoice(db, case, u, name="illisible.pdf", **A101)
    bad.status = DocStatus.UNREADABLE
    lines[1].currency = "EUR"
    db.flush()

    checks.resolve_versions(db, case)
    checks.check_link(db, case, lines[0].id, a101.id)
    checks.check_link(db, case, lines[4].id, a101.id)                  # same invoice, second debit
    checks.check_link(db, case, lines[2].id, a103r.id)
    checks.check_link(db, case, lines[5].id, m1.id)
    checks.check_link(db, case, lines[1].id, bad.id)
    for d in db.execute(select(Document).where(Document.case_id == case.id)).scalars():
        if d.family == "invoice":
            checks.check_invoice(db, case, d.id)

    rows = list(db.execute(select(CheckResult).where(CheckResult.case_id == case.id)).scalars())
    codes = {r.code for r in rows}
    assert {"POSSIBLE_DUPLICATE", "RECTIFIES_UNKNOWN", "DOCUMENT_ALREADY_USED", "PAYMENT_BEFORE_INVOICE",
            "AMBIGUOUS_MATCH", "DOCUMENT_NOT_RETAINED", "CURRENCY_MATCH", "PAYABLE_EQUALS_DEBIT"} <= codes
    empty = [(r.code, r.expected, r.observed) for r in rows if not r.expected or not r.observed]
    assert empty == []


def test_agent_can_declare_ambiguity_and_code_verifies_it(db, seeded):
    u, case = _setup(db, seeded)
    (line,) = add_bank(db, case, u, [("16/11/2026", "VIR MED", "449,000")])
    m1 = add_invoice(db, case, u, **invoice_fields("M-1", "Med Transport Démo", "9990301/E/A/M/000",
                                                   "15/11/2026", "376,471", "71,529", "448,000"))
    m2 = add_invoice(db, case, u, **invoice_fields("M-2", "Medina Bureau Démo", "9990302/F/A/M/000",
                                                   "15/11/2026", "376,471", "71,529", "448,000"))
    other = add_invoice(db, case, u, **A101)                         # wrong amount: never a real candidate
    link = checks.check_link(db, case, line.id, None, "deux factures possibles",
                             ambiguous_candidates=[m1.id, m2.id, other.id])
    assert link.status == LinkStatus.REVIEW and link.document_id is None
    assert f"document {m1.id}" in link.reason and f"document {m2.id}" in link.reason
    assert f"document {other.id}" not in link.reason
    amb = db.execute(select(CheckResult).where(CheckResult.code == "AMBIGUOUS_MATCH",
                                               CheckResult.bank_line_id == line.id)).scalar_one()
    assert (amb.expected, amb.observed) == ("1", "2")
    assert checks.counters(db, case).review == 1
    # a "candidate" list with a single real match is not an ambiguity: that invoice is checked normally
    link = checks.check_link(db, case, line.id, None, ambiguous_candidates=[m1.id, other.id])
    assert link.document_id == m1.id
