"""Deterministic controls (plain code, never the LLM). Owner: B.

"The AI reads and writes, plain code checks, the human decides."
Baseline written by A: arithmetic, VAT rate, stamp, payable vs debit, simple matricule format, counters,
totals, priority. B completes/hardens it — see team/TASK-B-Backend.md.
All money is integer millimes.
"""
from __future__ import annotations

import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.contracts import CaseSummary, Counters, Totals
from app.core.models import (
    BankLine,
    Case,
    CheckResult,
    Document,
    DocStatus,
    ExtractedField,
    Link,
    LinkStatus,
)
from app.core.money import format_tnd

VAT_RATES = {19, 13, 7}            # Tunisian rates covered by this demo (confirm with the mentor)
STAMP_DUTY_MILLIMES = 1000         # timbre fiscal 1,000 TND on our fixtures (confirm with the mentor)
TOLERANCE = 1                      # 1 millime rounding tolerance
# Matricule fiscal, normalized (separators removed): 7 digits + control letter + category + VAT code + 3 digits
MF_RE = re.compile(r"^\d{7}[A-Z][A-Z][A-Z]\d{3}$")


def normalize_mf(raw: str | None) -> str | None:
    if not raw:
        return None
    return re.sub(r"[\s/.\-]", "", raw.upper())


def current_fields(db: Session, case: Case, document_id: int | None = None) -> list[ExtractedField]:
    """Latest value per (document, field name). Manual corrections win because they are newer."""
    q = select(ExtractedField).where(ExtractedField.case_id == case.id)
    if document_id is not None:
        q = q.where(ExtractedField.document_id == document_id)
    latest: dict[tuple[int, str], ExtractedField] = {}
    for f in db.execute(q.order_by(ExtractedField.id)).scalars():
        latest[(f.document_id, f.name)] = f
    return list(latest.values())


def field_map(db: Session, case: Case, document_id: int) -> dict[str, ExtractedField]:
    return {f.name: f for f in current_fields(db, case, document_id)}


def _m(fm: dict[str, ExtractedField], name: str) -> int | None:
    f = fm.get(name)
    return f.value_millimes if f is not None else None


def _add(db: Session, case: Case, code: str, ok: bool, message: str, *, document_id=None, bank_line_id=None,
         expected=None, observed=None) -> CheckResult:
    c = CheckResult(case_id=case.id, document_id=document_id, bank_line_id=bank_line_id, code=code, ok=ok,
                    expected=expected, observed=observed, message=message, revision=case.revision)
    db.add(c)
    return c


def check_invoice(db: Session, case: Case, document_id: int) -> list[CheckResult]:
    """Run all invoice controls for the current revision. Idempotent (replaces previous results)."""
    db.execute(delete(CheckResult).where(CheckResult.case_id == case.id, CheckResult.document_id == document_id,
                                         CheckResult.bank_line_id.is_(None), CheckResult.revision == case.revision))
    fm = field_map(db, case, document_id)
    out: list[CheckResult] = []
    ht, vat, ttc = _m(fm, "total_ht"), _m(fm, "vat_amount"), _m(fm, "total_ttc")
    stamp, payable = _m(fm, "stamp_duty"), _m(fm, "amount_payable")

    for name in ("supplier_name", "invoice_number", "invoice_date", "total_ht", "vat_amount", "total_ttc"):
        f = fm.get(name)
        if f is None or (f.value_text is None and f.value_millimes is None):
            out.append(_add(db, case, "FIELD_MISSING", False, f"Champ « {name} » absent ou illisible",
                            document_id=document_id, expected=name, observed="—"))

    if None not in (ht, vat, ttc):
        calc = ht + vat
        ok = abs(calc - ttc) <= TOLERANCE
        out.append(_add(db, case, "TTC_EQUALS_HT_PLUS_VAT", ok,
                        f"HT {format_tnd(ht)} + TVA {format_tnd(vat)} = {format_tnd(calc)}"
                        + ("" if ok else f" ≠ TTC imprimé {format_tnd(ttc)} (écart {format_tnd(ttc - calc)})"),
                        document_id=document_id, expected=format_tnd(calc), observed=format_tnd(ttc)))

    rate_f = fm.get("vat_rate")
    if rate_f is not None and rate_f.value_text and ht:
        try:
            rate = int(round(float(rate_f.value_text.replace("%", "").replace(",", "."))))
        except ValueError:
            rate = None
        if rate is None or rate not in VAT_RATES:
            out.append(_add(db, case, "VAT_RATE_COVERED", False,
                            f"Taux de TVA « {rate_f.value_text} » hors du périmètre couvert (19/13/7 %) : revue",
                            document_id=document_id, expected="19/13/7 %", observed=rate_f.value_text))
        elif vat is not None:
            calc_vat = (ht * rate + 50) // 100
            ok = abs(calc_vat - vat) <= TOLERANCE
            out.append(_add(db, case, "VAT_EQUALS_RATE_X_HT", ok,
                            f"TVA {rate} % de {format_tnd(ht)} = {format_tnd(calc_vat)}"
                            + ("" if ok else f" ≠ TVA imprimée {format_tnd(vat)}"),
                            document_id=document_id, expected=format_tnd(calc_vat), observed=format_tnd(vat)))

    if stamp is None:
        out.append(_add(db, case, "STAMP_PRESENT", False, "Timbre fiscal non trouvé sur la facture : à qualifier",
                        document_id=document_id, expected=format_tnd(STAMP_DUTY_MILLIMES), observed="—"))
    if None not in (ttc, payable):
        calc_pay = ttc + (stamp or 0)
        ok = abs(calc_pay - payable) <= TOLERANCE
        out.append(_add(db, case, "PAYABLE_EQUALS_TTC_PLUS_STAMP", ok,
                        f"TTC {format_tnd(ttc)} + timbre {format_tnd(stamp or 0)} = {format_tnd(calc_pay)}"
                        + ("" if ok else f" ≠ net à payer imprimé {format_tnd(payable)}"),
                        document_id=document_id, expected=format_tnd(calc_pay), observed=format_tnd(payable)))

    mf = fm.get("matricule_fiscal")
    if mf is not None and mf.value_text:
        norm = normalize_mf(mf.value_text)
        ok = bool(norm and MF_RE.match(norm))
        out.append(_add(db, case, "MF_FORMAT", ok,
                        "Matricule fiscal : structure reconnue (contrôle de format uniquement)" if ok
                        else f"Matricule fiscal « {mf.value_text} » : format à examiner",
                        document_id=document_id, expected="7 chiffres + 3 lettres + 3 chiffres", observed=norm))
    db.flush()
    return out


def check_link(db: Session, case: Case, bank_line_id: int, document_id: int | None, reason: str = "") -> Link:
    """Record the matching decision for one bank line at the current revision.
    The AGENT proposes the candidate document; this function decides the status with plain code:
      - no document            -> missing
      - payable == debit and invoice arithmetic OK -> justified
      - otherwise              -> conflict (with the exact amounts)
    """
    bl = db.get(BankLine, bank_line_id)
    if bl is None or bl.case_id != case.id:
        raise ValueError("bank line not in this case")
    db.execute(delete(Link).where(Link.case_id == case.id, Link.bank_line_id == bank_line_id,
                                  Link.revision == case.revision))
    db.execute(delete(CheckResult).where(CheckResult.case_id == case.id, CheckResult.bank_line_id == bank_line_id,
                                         CheckResult.revision == case.revision))
    if document_id is None:
        link = Link(case_id=case.id, bank_line_id=bank_line_id, document_id=None, status=LinkStatus.MISSING,
                    reason=reason or f"Aucune pièce pour le débit du {bl.op_date} « {bl.label} » "
                                     f"de {format_tnd(bl.amount_millimes)} TND", revision=case.revision)
        db.add(link)
        db.flush()
        return link
    doc = db.get(Document, document_id)
    if doc is None or doc.case_id != case.id:
        raise ValueError("document not in this case")
    inv_checks = check_invoice(db, case, document_id)
    fm = field_map(db, case, document_id)
    payable = _m(fm, "amount_payable")
    if payable is None:
        ttc, stamp = _m(fm, "total_ttc"), _m(fm, "stamp_duty")
        payable = ttc + (stamp or 0) if ttc is not None else None
    problems = [c.message for c in inv_checks if not c.ok and c.code != "MF_FORMAT"]
    if payable is None:
        status, why = LinkStatus.REVIEW, "Montant à payer illisible : revue humaine"
    else:
        ok_amount = abs(payable - bl.amount_millimes) <= TOLERANCE
        _add(db, case, "PAYABLE_EQUALS_DEBIT", ok_amount,
             f"Net à payer {format_tnd(payable)} vs débit bancaire {format_tnd(bl.amount_millimes)}"
             + ("" if ok_amount else f" (écart {format_tnd(payable - bl.amount_millimes)})"),
             document_id=document_id, bank_line_id=bank_line_id,
             expected=format_tnd(bl.amount_millimes), observed=format_tnd(payable))
        if ok_amount and not problems:
            status, why = LinkStatus.JUSTIFIED, "Pièce cohérente avec le débit"
        else:
            status = LinkStatus.CONFLICT
            why = "; ".join(([] if ok_amount else [
                f"net à payer {format_tnd(payable)} ≠ débit {format_tnd(bl.amount_millimes)}"]) + problems)
    link = Link(case_id=case.id, bank_line_id=bank_line_id, document_id=document_id, status=status,
                reason=(reason + " — " if reason else "") + why, revision=case.revision)
    db.add(link)
    db.flush()
    return link


def case_alerts(db: Session, case: Case) -> list[dict]:
    """Open problems at the current revision, for the agent's next decision and the UI."""
    alerts = []
    for link in db.execute(select(Link).where(Link.case_id == case.id, Link.revision == case.revision)).scalars():
        if link.status != LinkStatus.JUSTIFIED:
            bl = db.get(BankLine, link.bank_line_id)
            alerts.append({"type": link.status, "bank_line_id": link.bank_line_id, "document_id": link.document_id,
                           "date": str(bl.op_date) if bl else None, "label": bl.label if bl else None,
                           "amount": format_tnd(bl.amount_millimes) if bl else None, "reason": link.reason})
    for d in db.execute(select(Document).where(Document.case_id == case.id,
                                               Document.status.in_([DocStatus.UNREADABLE, DocStatus.REJECTED]))).scalars():
        alerts.append({"type": "unreadable", "document_id": d.id, "name": d.original_name, "reason": d.status_reason})
    return alerts


def counters(db: Session, case: Case) -> Counters:
    c = Counters()
    c.bank_lines_in_scope = len(list(db.execute(select(BankLine.id).where(
        BankLine.case_id == case.id, BankLine.in_scope.is_(True))).scalars()))
    for link in db.execute(select(Link).where(Link.case_id == case.id, Link.revision == case.revision)).scalars():
        setattr(c, link.status, getattr(c, link.status) + 1)
    docs = list(db.execute(select(Document).where(Document.case_id == case.id)).scalars())
    c.documents_received = len(docs)
    c.documents_active = sum(1 for d in docs if d.status == DocStatus.ACTIVE)
    return c


def totals(db: Session, case: Case) -> Totals:
    t = Totals()
    for link in db.execute(select(Link).where(Link.case_id == case.id, Link.revision == case.revision,
                                              Link.status == LinkStatus.JUSTIFIED)).scalars():
        if link.document_id is None:
            continue
        fm = field_map(db, case, link.document_id)
        t.total_ht += _m(fm, "total_ht") or 0
        t.total_vat += _m(fm, "vat_amount") or 0
        t.total_ttc += _m(fm, "total_ttc") or 0
        t.total_stamp += _m(fm, "stamp_duty") or 0
        t.total_payable += _m(fm, "amount_payable") or 0
    t.display = {k: format_tnd(getattr(t, k)) for k in ("total_ht", "total_vat", "total_ttc", "total_stamp",
                                                         "total_payable")}
    return t


def prioritize(summaries: list[CaseSummary]) -> list[CaseSummary]:
    """F10: waiting_validation first, then due date (earliest), then oldest. Stable and explained."""
    order = {"waiting_validation": 0, "manual_review": 1, "received": 2, "analyzing": 3,
             "waiting_documents": 4, "done": 5}
    far = "9999-12-31"
    ranked = sorted(summaries, key=lambda s: (order.get(s.status, 9), str(s.due_date or far),
                                              s.created_at.replace(tzinfo=None)))
    for i, s in enumerate(ranked, start=1):
        s.priority_rank = i
        parts = []
        if s.status == "waiting_validation":
            parts.append("attend votre validation")
        if s.due_date:
            parts.append(f"échéance {s.due_date:%d/%m/%Y}")
        parts.append(f"reçu le {s.created_at:%d/%m %H:%M}")
        s.priority_reason = " · ".join(parts)
    return ranked
