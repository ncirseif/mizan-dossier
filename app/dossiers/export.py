"""Accounting export (F11). Owner: B.

CSV UTF-8 (with BOM for Excel), ';' separator, one line per retained justified invoice (same selection as
checks.totals: current revision, in-scope bank line, active version, each invoice once), formula-injection safe,
re-importable (amounts written 1191.000, readable by app.core.money.parse_tnd). An XLSX twin is written next to
it (same rows + a TOTAL line, amounts as exact decimals, every text cell forced to text: no formula ever).
Only called from service.decide() after an accountant approved an EXPORT proposal.
"""
from __future__ import annotations

import csv
import io
import secrets
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.models import Case, Export, Proposal
from app.dossiers.checks import field_map, payable_of, retained_links

COLUMNS = ["date_operation", "libelle_banque", "fournisseur", "matricule_fiscal", "numero_facture",
           "date_facture", "devise", "total_ht", "tva", "total_ttc", "timbre", "net_a_payer", "debit_banque",
           "ligne_releve", "piece"]
MONEY_COLUMNS = {"total_ht", "tva", "total_ttc", "timbre", "net_a_payer", "debit_banque"}
_DANGEROUS = ("=", "+", "-", "@", "\t", "\r", "\n")


def _safe(v) -> str:
    """Neutralize spreadsheet formulas (OWASP CSV injection), also after leading blanks."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in _DANGEROUS or s.lstrip()[:1] in _DANGEROUS else s


def _dec(m: int | None) -> str:
    """1191000 -> '1191.000' (machine format; no float involved)."""
    if m is None:
        return ""
    sign = "-" if m < 0 else ""
    m = abs(m)
    return f"{sign}{m // 1000}.{m % 1000:03d}"


def build_records(db: Session, case: Case) -> list[dict]:
    """One dict per exported line, raw values (amounts in millimes)."""
    out = []
    for _link, bl, doc in retained_links(db, case):
        fm = field_map(db, case, doc.id)

        def t(n):
            f = fm.get(n)
            return f.value_text if f is not None else None

        def m(n):
            f = fm.get(n)
            return f.value_millimes if f is not None else None

        out.append({
            "date_operation": bl.op_date.isoformat() if bl.op_date else "", "libelle_banque": bl.label,
            "fournisseur": t("supplier_name"), "matricule_fiscal": t("matricule_fiscal"),
            "numero_facture": t("invoice_number"), "date_facture": t("invoice_date"),
            "devise": (t("currency") or bl.currency or "TND").upper(),
            "total_ht": m("total_ht"), "tva": m("vat_amount"), "total_ttc": m("total_ttc"),
            "timbre": m("stamp_duty"), "net_a_payer": payable_of(fm), "debit_banque": bl.amount_millimes,
            "ligne_releve": bl.row_index, "piece": doc.original_name,
        })
    return out


def build_rows(db: Session, case: Case) -> list[list[str]]:
    return [[_safe(_dec(r[c]) if c in MONEY_COLUMNS else r[c]) for c in COLUMNS] for r in build_records(db, case)]


def csv_text(db: Session, case: Case) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(COLUMNS)
    w.writerows(build_rows(db, case))
    return buf.getvalue()


def xlsx_bytes(db: Session, case: Case) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    records = build_records(db, case)
    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    ws.append(COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    def put(row: int, col: int, value) -> None:
        cell = ws.cell(row=row, column=col)
        if isinstance(value, int) and COLUMNS[col - 1] in MONEY_COLUMNS:
            cell.value = Decimal(value).scaleb(-3)       # exact: 1191000 -> 1191.000
            cell.number_format = "#,##0.000"
        elif isinstance(value, int):
            cell.value = value
        else:
            cell.value = "" if value is None else str(value)
            cell.data_type = "s"                         # never a formula, whatever the text says

    r = 2
    for rec in records:
        for c, name in enumerate(COLUMNS, start=1):
            put(r, c, rec[name])
        r += 1
    put(r, 1, "TOTAL")
    for c, name in enumerate(COLUMNS, start=1):
        if name in MONEY_COLUMNS:
            put(r, c, sum(rec[name] or 0 for rec in records))
            ws.cell(row=r, column=c).font = Font(bold=True)
    for c, name in enumerate(COLUMNS, start=1):
        ws.column_dimensions[ws.cell(row=1, column=c).column_letter].width = max(12, len(name) + 2)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def xlsx_path(exp: Export) -> Path:
    return settings.export_dir / f"{exp.stored_name}.xlsx"


def build_export(db: Session, case: Case, proposal: Proposal) -> Export:
    stored = secrets.token_hex(16)
    (settings.export_dir / stored).write_text("﻿" + csv_text(db, case), encoding="utf-8", newline="")
    exp = Export(case_id=case.id, proposal_id=proposal.id, stored_name=stored,
                 filename=f"mizan_dossier{case.id}_{case.period or 'periode'}_v{case.revision}.csv")
    try:
        (settings.export_dir / f"{stored}.xlsx").write_bytes(xlsx_bytes(db, case))
    except Exception:  # noqa: BLE001 — the CSV is the contract; the XLSX is a bonus
        pass
    db.add(exp)
    db.flush()  # unique(proposal_id) -> only one export per approval
    return exp
