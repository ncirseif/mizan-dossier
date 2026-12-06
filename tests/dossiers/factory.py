"""Test helpers (owner: B): build a case with bank lines and extracted invoice fields directly in the DB,
exactly as the agent (C) would write them after extraction. Values are the fictitious demo scenario."""
from __future__ import annotations

import hashlib
import itertools
from datetime import date

from app.core.models import BankLine, Case, DocFamily, Document, ExtractedField, FieldQuality
from app.core.money import parse_tnd
from app.dossiers import service

MONEY = {"total_ht", "vat_amount", "total_ttc", "stamp_duty", "amount_payable"}
_seq = itertools.count(1)


def new_case(db, user, period="2026-11", **kw) -> Case:
    return service.create_case(db, user, "Rapprochement de novembre", period, **kw)


def add_doc(db, case, user, name="f.pdf", family=DocFamily.INVOICE, mime="application/pdf", sha=None) -> Document:
    n = next(_seq)
    d = Document(case_id=case.id, family=family, original_name=name, stored_name=f"t{n:030d}", mime=mime,
                 sha256=sha or hashlib.sha256(f"{name}-{n}".encode()).hexdigest(), size_bytes=100,
                 revision_added=case.revision, uploaded_by=user.id)
    db.add(d)
    db.flush()
    return d


def add_invoice(db, case, user, name="f.pdf", mime="application/pdf", quality=FieldQuality.CONFIRMED,
                **fields) -> Document:
    """add_invoice(..., supplier_name="X", invoice_number="A-1", total_ht="1 000,000", ...)"""
    d = add_doc(db, case, user, name=name, mime=mime)
    for k, v in fields.items():
        f = ExtractedField(case_id=case.id, document_id=d.id, name=k, raw_value=None if v is None else str(v),
                           value_text=None if v is None else str(v), quality=quality if v is not None
                           else FieldQuality.UNREADABLE, source="llm", revision=case.revision, page=1,
                           quote=None if v is None else str(v))
        if k in MONEY and v is not None:
            f.value_millimes = parse_tnd(v)
        db.add(f)
    db.flush()
    return d


def keep_version(db, case, doc, reason="Rectificatif vérifié par le cabinet") -> dict:
    """What the accountant does in the UI: « confirmer cette version comme version retenue »."""
    from sqlalchemy import select

    from app.core.models import Role, User
    expert = db.execute(select(User).where(User.role == Role.ACCOUNTANT).limit(1)).scalar_one()
    return service.confirm_version(db, expert, case, doc.id, reason)


def approve_summary(db, case, body="Synthèse du dossier : 3 paiements justifiés."):
    """The accountant approves a summary at the current revision (what unlocks the export, strict rule v1.9)."""
    from sqlalchemy import select

    from app.core.contracts import DecisionIn
    from app.core.models import CaseStatus, ProposalKind, Role, User
    expert = db.execute(select(User).where(User.role == Role.ACCOUNTANT).limit(1)).scalar_one()
    if case.status in (CaseStatus.RECEIVED, CaseStatus.MANUAL_REVIEW):
        service.set_status(db, case, CaseStatus.ANALYZING, "test")
    if case.status == CaseStatus.ANALYZING:
        service.set_status(db, case, CaseStatus.WAITING_VALIDATION, "agent")
    p = service.create_proposal(db, case, ProposalKind.SUMMARY, "Synthèse", body, case.revision)
    db.commit()
    return service.decide(db, expert, case, p.id, DecisionIn(action="approve", seen_content_hash=p.content_hash))


def invoice_fields(number, supplier, mf, day, ht, vat, ttc, stamp="1,000", payable=None, rate="19", **extra):
    out = dict(supplier_name=supplier, matricule_fiscal=mf, invoice_number=number, invoice_date=day,
               currency="TND", total_ht=ht, vat_rate=rate, vat_amount=vat, total_ttc=ttc, stamp_duty=stamp,
               amount_payable=payable)
    if payable is None:  # printed "net à payer" = TTC + timbre unless the test overrides it
        out["amount_payable"] = _fmt(parse_tnd(ttc) + (parse_tnd(stamp) if stamp else 0))
    out.update(extra)
    return out


def _fmt(m: int) -> str:
    return f"{m // 1000},{m % 1000:03d}"


def add_bank(db, case, user, rows) -> list[BankLine]:
    """rows = [("06/11/2026", "VIR ATLAS ATEL", "1191,000"), ...]"""
    d = add_doc(db, case, user, name="releve.csv", family=DocFamily.BANK, mime="text/csv")
    out = []
    for i, (day, label, amount) in enumerate(rows, start=1):
        dd, mm, yy = (int(x) for x in day.split("/"))
        bl = BankLine(case_id=case.id, document_id=d.id, row_index=i, op_date=date(yy, mm, dd), label=label,
                      amount_millimes=parse_tnd(amount), currency="TND")
        db.add(bl)
        out.append(bl)
    db.flush()
    return out


# The demo scenario (same values as scripts/make_demo_files.py — fictitious companies)
A101 = invoice_fields("A-101", "Atelier Atlas Démo", "9990101/A/A/M/000", "04/11/2026",
                      "1 000,000", "190,000", "1 190,000")
A102 = invoice_fields("A-102", "Papier Sahel Démo", "9990102/B/A/M/000", "10/11/2026",
                      "200,000", "38,000", "238,000")
A103_V1 = invoice_fields("A-103", "Services Cap Démo", "9990103/C/A/M/000", "19/11/2026",
                         "500,000", "95,000", "695,000")  # printed TTC wrong (should be 595)
A103_R = invoice_fields("A-103-R", "Services Cap Démo", "9990103/C/A/M/000", "26/11/2026",
                        "500,000", "95,000", "595,000")
BANK = [("06/11/2026", "VIR ATLAS ATEL", "1191,000"), ("13/11/2026", "PRLV SAHEL PAP", "239,000"),
        ("23/11/2026", "VIR CAP SERVICES", "596,000"), ("30/11/2026", "FRAIS TENUE DE COMPTE", "15,000")]
