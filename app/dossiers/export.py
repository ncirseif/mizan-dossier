"""Accounting export (F11). Owner: B.

Baseline: CSV UTF-8 (with BOM for Excel), ';' separator, one line per justified invoice, formula-injection safe.
Only called from service.decide() after an accountant approved an EXPORT proposal.
"""
from __future__ import annotations

import csv
import io
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.models import BankLine, Case, Export, Link, LinkStatus, Proposal
from app.dossiers.checks import field_map

COLUMNS = ["date_operation", "libelle_banque", "fournisseur", "matricule_fiscal", "numero_facture",
           "date_facture", "devise", "total_ht", "tva", "total_ttc", "timbre", "net_a_payer", "debit_banque"]


def _safe(v) -> str:
    """Neutralize spreadsheet formulas (OWASP CSV injection)."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _dec(m: int | None) -> str:
    return "" if m is None else f"{m // 1000}.{m % 1000:03d}"


def build_rows(db: Session, case: Case) -> list[list[str]]:
    rows = []
    for link in db.execute(select(Link).where(Link.case_id == case.id, Link.revision == case.revision,
                                              Link.status == LinkStatus.JUSTIFIED)).scalars():
        bl = db.get(BankLine, link.bank_line_id)
        fm = field_map(db, case, link.document_id)

        def t(n):
            f = fm.get(n)
            return f.value_text if f else None

        def m(n):
            f = fm.get(n)
            return f.value_millimes if f else None

        rows.append([_safe(x) for x in [bl.op_date, bl.label, t("supplier_name"), t("matricule_fiscal"),
                                        t("invoice_number"), t("invoice_date"), t("currency") or "TND",
                                        _dec(m("total_ht")), _dec(m("vat_amount")), _dec(m("total_ttc")),
                                        _dec(m("stamp_duty")), _dec(m("amount_payable")),
                                        _dec(bl.amount_millimes)]])
    return rows


def build_export(db: Session, case: Case, proposal: Proposal) -> Export:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(COLUMNS)
    w.writerows(build_rows(db, case))
    stored = secrets.token_hex(16)
    (settings.export_dir / stored).write_text("﻿" + buf.getvalue(), encoding="utf-8")
    exp = Export(case_id=case.id, proposal_id=proposal.id, stored_name=stored,
                 filename=f"mizan_dossier{case.id}_{case.period or 'periode'}_v{case.revision}.csv")
    db.add(exp)
    db.flush()  # unique(proposal_id) -> only one export per approval
    return exp
