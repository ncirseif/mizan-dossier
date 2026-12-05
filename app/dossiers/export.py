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


def _unsafe(s: str) -> str:
    """Inverse of _safe for reading back: "'-12.000" -> "-12.000"."""
    return s[1:] if s[:1] == "'" and (s[1:2] in _DANGEROUS or s[1:].lstrip()[:1] in _DANGEROUS) else s


TOTAL_KEYS = {"total_ht": "total_ht", "tva": "total_vat", "total_ttc": "total_ttc", "timbre": "total_stamp",
              "net_a_payer": "total_payable"}


def verify_export(db: Session, case: Case, export_id: int) -> dict:
    """F11 « réimporter l'export »: re-read the CSV file really written on disk (not a recomputation), with its
    own schema, and compare it with the retained totals of the case (checks.totals). Also re-reads the XLSX twin.
    -> {export_id, lines, expected_lines, totals: {...millimes, display}, expected: {...}, ok, problems: [str],
        export_revision, case_revision}. ValueError if the export is not in this case."""
    from app.core.money import AmountFormatError, format_tnd, parse_tnd
    from app.dossiers.checks import totals as case_totals

    exp = db.get(Export, export_id)
    if exp is None or exp.case_id != case.id:
        raise ValueError("export not in this case")
    prop = db.get(Proposal, exp.proposal_id)
    problems: list[str] = []
    sums = {k: 0 for k in TOTAL_KEYS}
    lines = 0
    path = settings.export_dir / exp.stored_name
    try:
        raw = path.read_bytes()
    except OSError:
        raw = None
        problems.append("Fichier CSV introuvable sur le disque")
    if raw is not None:
        if not raw.startswith(b"\xef\xbb\xbf"):
            problems.append("CSV sans BOM UTF-8 (Excel lirait mal les accents)")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = None
            problems.append("CSV illisible en UTF-8")
        if text is not None:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))
            if not rows or rows[0] != COLUMNS:
                problems.append("En-tête différent du schéma attendu (" + ";".join(COLUMNS[:3]) + "…)")
            for n, row in enumerate(rows[1:], start=2):
                if not any(row):
                    continue
                lines += 1
                if len(row) != len(COLUMNS):
                    problems.append(f"Ligne {n} : {len(row)} colonnes au lieu de {len(COLUMNS)}")
                    continue
                rec = dict(zip(COLUMNS, row))
                for col, cell in rec.items():
                    if cell[:1] in _DANGEROUS or cell.lstrip()[:1] in _DANGEROUS:
                        problems.append(f"Ligne {n}, colonne {col} : formule non neutralisée")
                vals = {}
                for col in MONEY_COLUMNS:
                    cell = _unsafe(rec[col])
                    try:
                        vals[col] = parse_tnd(cell) if cell else None
                    except AmountFormatError:
                        vals[col] = None
                        problems.append(f"Ligne {n}, colonne {col} : montant illisible « {cell[:20]} »")
                for col in TOTAL_KEYS:
                    sums[col] += vals.get(col) or 0
                if vals.get("net_a_payer") is not None and vals.get("debit_banque") is not None \
                        and vals["net_a_payer"] != vals["debit_banque"]:
                    problems.append(f"Ligne {n} : net à payer {format_tnd(vals['net_a_payer'])} ≠ débit "
                                    f"{format_tnd(vals['debit_banque'])}")

    expected = case_totals(db, case)
    exp_lines = len(retained_links(db, case))
    if prop is not None and prop.revision != case.revision:
        problems.append(f"Le dossier a changé depuis l'export (révision {prop.revision} → {case.revision}) : "
                        "comparé aux totaux actuels")
    if raw is not None and lines != exp_lines:
        problems.append(f"{lines} ligne(s) relue(s) au lieu de {exp_lines} rapprochement(s) retenu(s)")
    for col, key in TOTAL_KEYS.items():
        if raw is not None and sums[col] != getattr(expected, key):
            problems.append(f"Total {col} relu {format_tnd(sums[col])} ≠ retenu {format_tnd(getattr(expected, key))}")

    # the XLSX twin must say the same (bonus file: only checked when present)
    xp = xlsx_path(exp)
    if xp.exists():
        try:
            from openpyxl import load_workbook
            ws = load_workbook(xp, read_only=True, data_only=True).active
            data = [r for r in ws.iter_rows(min_row=2, values_only=True) if any(v not in (None, "") for v in r)]
            body = [r for r in data if r[0] != "TOTAL"]
            col = COLUMNS.index("net_a_payer")
            # numeric cells come back as int/float from the XML text: via Decimal(str()) -> exact millimes
            xl_total = sum(int((Decimal(str(r[col])) * 1000).to_integral_value()) for r in body
                           if r[col] not in (None, ""))
            if len(body) != lines or xl_total != sums["net_a_payer"]:
                problems.append(f"Excel : {len(body)} ligne(s), net à payer {format_tnd(xl_total)} — différent du CSV")
        except Exception as e:  # noqa: BLE001
            problems.append(f"Excel illisible ({type(e).__name__})")

    got = {TOTAL_KEYS[c]: sums[c] for c in TOTAL_KEYS}
    got["display"] = {k: format_tnd(v) for k, v in got.items()}
    want = {k: getattr(expected, k) for k in TOTAL_KEYS.values()}
    want["display"] = {k: format_tnd(v) for k, v in want.items()}
    return {"export_id": exp.id, "lines": lines, "expected_lines": exp_lines, "totals": got, "expected": want,
            "ok": not problems, "problems": problems,
            "export_revision": prop.revision if prop is not None else None, "case_revision": case.revision}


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
