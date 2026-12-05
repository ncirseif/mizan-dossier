"""Deterministic reading of the case files (no model). Owner: C.

- Bank CSV  -> BankLine rows (row_index = physical line number in the file = proof), amounts via parse_tnd.
- PDF       -> text per page (pymupdf).
- Image     -> sharpness check (variance of the Laplacian, PIL only); blurry -> Document "unreadable".
Idempotent: bank lines of a document are written once (later revisions reuse them, old links keep pointing
to them); unreadable reasons are written in plain "cabinet" language.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import log_event
from app.core.models import BankLine, Case, DocFamily, Document, DocStatus
from app.core.money import AmountFormatError, parse_tnd
from app.core.storage import read_stored

SHARPNESS_MIN = 60.0     # calibrated on demo photos: readable phone photo ~210, blurred ~20, clean scan ~530
MIN_TEXT_CHARS = 25      # a PDF page set with less text than this has no usable text layer

UNREADABLE_PHOTO = ("Photo floue ou trop sombre : impossible de lire les montants. "
                    "Merci d'envoyer une copie lisible (PDF d'origine ou scan net).")
UNREADABLE_PDF = ("PDF sans texte lisible (document scanné ou vide) : "
                  "merci d'envoyer le PDF d'origine ou un scan plus net.")
BROKEN_FILE = "Fichier illisible ou endommagé : merci de le renvoyer."


@dataclass
class ReadDoc:
    doc: Document
    kind: str                       # "bank" | "pdf" | "image" | "journal" | "skip"
    pages: list[str] = field(default_factory=list)
    image: bytes | None = None
    note: str = ""
    rows: list[dict] = field(default_factory=list)      # journal lines read from an XLSX (with source cell)
    problems: list[str] = field(default_factory=list)


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s: str) -> str:
    """lower case, no accents, single spaces (used for label matching and quote checks)."""
    return re.sub(r"\s+", " ", strip_accents(s or "").lower()).strip()


# ---- Bank CSV ---------------------------------------------------------------------------------
_HEADERS = {
    "date": ("date", "date operation", "date_operation", "date op", "date valeur", "date_valeur"),
    "label": ("libelle", "libelle operation", "description", "label", "operation", "designation", "motif"),
    "debit": ("debit", "montant debit", "debit tnd", "sortie"),
    "credit": ("credit", "montant credit", "credit tnd", "entree"),
    "amount": ("montant", "amount", "somme"),
    "currency": ("devise", "currency", "monnaie"),
}


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_date(raw: str) -> date | None:
    s = (raw or "").strip()
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})", s)
    if m:
        d, mth, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
    else:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
        if not m:
            return None
        y, mth, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(y, mth, d)
    except ValueError:
        return None


def parse_bank_csv(data: bytes) -> tuple[list[dict], list[str]]:
    """Return (debit rows, problems). Each row: row_index, op_date, label, amount_millimes, currency."""
    text = _decode(data)
    lines = text.splitlines()
    if not lines:
        return [], ["Relevé vide"]
    head = lines[0]
    delim = ";" if head.count(";") >= head.count(",") else ","
    if "\t" in head and head.count("\t") > head.count(delim):
        delim = "\t"
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows, problems = [], []
    cols: dict[str, int] = {}
    for rec in reader:
        line_no = reader.line_num
        if not any(c.strip() for c in rec):
            continue
        if not cols:
            names = [norm(c).replace("_", " ") for c in rec]
            for key, aliases in _HEADERS.items():
                for i, n in enumerate(names):
                    if n in aliases or n.replace(" ", "_") in aliases:
                        cols.setdefault(key, i)
            if "date" in cols and ("debit" in cols or "amount" in cols):
                continue  # header row
            cols = {"date": 0, "label": 1, "debit": 2, "currency": 3}  # no header: positional
        def cell(key: str) -> str:
            i = cols.get(key)
            return rec[i].strip() if i is not None and i < len(rec) else ""
        raw_amount = cell("debit") or cell("amount")
        if not raw_amount:
            if cell("credit"):
                continue  # credit line: not a debit to justify
            problems.append(f"ligne {line_no} : montant absent, ignorée")
            continue
        try:
            amount = parse_tnd(raw_amount)
        except AmountFormatError:
            problems.append(f"ligne {line_no} : montant illisible « {raw_amount[:20]} », ignorée")
            continue
        if "debit" not in cols:          # single signed "montant" column: debits are negative
            if amount >= 0:
                continue
        amount = abs(amount)
        if amount == 0:
            continue
        op_date = parse_date(cell("date"))
        if op_date is None:
            problems.append(f"ligne {line_no} : date illisible « {cell('date')[:20]} »")
        rows.append({"row_index": line_no, "op_date": op_date, "label": (cell("label") or "(sans libellé)")[:255],
                     "amount_millimes": amount, "currency": (cell("currency") or "TND")[:3].upper()})
    return rows, problems


# ---- Purchase journal (XLSX) — docs/CONTRACT.md §6 --------------------------------------------------
_J_HEADERS = {
    "date": ("date", "date facture", "date de facture", "date operation", "date piece", "date ecriture"),
    "supplier": ("fournisseur", "supplier", "tiers", "raison sociale", "nom", "libelle", "intitule", "compte"),
    "reference": ("reference", "ref", "ref.", "n facture", "n° facture", "no facture", "numero", "numero facture",
                  "piece", "n piece", "n° piece", "invoice", "facture"),
    "amount": ("montant a payer", "net a payer", "montant", "montant ttc", "total ttc", "ttc", "amount", "debit",
               "total", "a payer", "montant paye"),
    "currency": ("devise", "currency", "monnaie"),
}


def cell_amount(value) -> tuple[str | None, int | None]:
    """(raw text, millimes) from an Excel cell. Numbers go through Decimal (never float arithmetic);
    more than 3 decimals or unparsable text -> None (ambiguous: a human decides)."""
    from decimal import Decimal, InvalidOperation
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None, None
    if isinstance(value, int):
        return str(value), value * 1000
    if isinstance(value, (float, Decimal)):
        try:
            d = Decimal(repr(value)) if isinstance(value, float) else value
        except InvalidOperation:
            return str(value), None
        if d != d.quantize(Decimal("0.001")):
            return str(value), None
        return str(value), int(d * 1000)
    raw = str(value).strip()
    try:
        return raw, parse_tnd(raw)
    except AmountFormatError:
        return raw, None


def _cell_date(value) -> date | None:
    from datetime import datetime
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return parse_date(str(value)) if value is not None else None


def parse_journal_xlsx(data: bytes) -> tuple[list[dict], list[str]]:
    """Read every sheet that has a recognizable header (date + amount at least).
    Row: {sheet, cell (amount cell, e.g. "D4"), row_index, op_date, supplier, reference, raw_amount,
    amount_millimes (None if ambiguous), currency}. Formulas are read as their cached values."""
    import openpyxl
    from openpyxl.utils import get_column_letter
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    rows: list[dict] = []
    problems: list[str] = []
    try:
        for ws in wb.worksheets:
            cols: dict[str, int] = {}
            header_row = None
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                cells = list(row)
                if header_row is None:
                    if r_idx > 15:
                        break
                    names = [norm(str(c)).replace("_", " ").rstrip(" :") if c is not None else "" for c in cells]
                    found: dict[str, int] = {}
                    for key, aliases in _J_HEADERS.items():
                        for i, n in enumerate(names):
                            if n and (n in aliases or any(n.startswith(a + " ") for a in aliases if len(a) > 3)):
                                found.setdefault(key, i)
                                break
                    if "date" in found and "amount" in found:
                        cols, header_row = found, r_idx
                    continue
                if not any(c is not None and str(c).strip() for c in cells):
                    continue
                def get(key):
                    i = cols.get(key)
                    return cells[i] if i is not None and i < len(cells) else None
                supplier = str(get("supplier") or "").strip()
                if norm(supplier).startswith("total") or any(norm(str(c)).startswith("total") for c in cells[:2] if c):
                    continue  # subtotal / total row: not an entry
                raw, amount = cell_amount(get("amount"))
                op_date = _cell_date(get("date"))
                cell = f"{get_column_letter(cols['amount'] + 1)}{r_idx}"
                if raw is None and not supplier:
                    continue
                if amount is None:
                    problems.append(f"{ws.title}!{cell} : montant illisible ou ambigu « {(raw or '')[:20]} »")
                if op_date is None:
                    problems.append(f"{ws.title}!{cell} : date illisible")
                ref = get("reference")
                rows.append({"sheet": ws.title[:100], "cell": cell, "row_index": r_idx, "op_date": op_date,
                             "supplier": supplier[:255], "reference": (str(ref).strip()[:100] if ref else None),
                             "raw_amount": (raw or "")[:50] or None, "amount_millimes": amount,
                             "currency": (str(get("currency") or "TND").strip()[:3].upper() or "TND")})
            if header_row is None:
                problems.append(f"feuille « {ws.title} » : en-tête non reconnu (date, fournisseur, montant)")
    finally:
        wb.close()
    return rows, problems


# ---- PDF / image ------------------------------------------------------------------------------
def pdf_pages(data: bytes) -> list[str]:
    import pymupdf
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return [p.get_text() for p in doc]


def render_pdf_page(data: bytes, page: int = 0, dpi: int = 130) -> bytes:
    import pymupdf
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return doc[page].get_pixmap(dpi=dpi).tobytes("png")


def image_sharpness(data: bytes) -> float:
    """Variance of the Laplacian on a grayscale image resized to 800 px wide (PIL only, no numpy)."""
    from PIL import Image, ImageFilter, ImageStat
    with Image.open(io.BytesIO(data)) as im:
        g = im.convert("L")
        w = 800
        g = g.resize((w, max(1, int(g.height * w / max(1, g.width)))))
        lap = g.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
        return float(ImageStat.Stat(lap).var[0])


def mark_unreadable(db: Session, case: Case, doc: Document, reason: str) -> None:
    if doc.status != DocStatus.UNREADABLE or doc.status_reason != reason:
        doc.status = DocStatus.UNREADABLE
        doc.status_reason = reason[:300]
        log_event(db, actor="agent", action="document.unreadable", case_id=case.id,
                  inputs={"document_id": doc.id}, result=reason[:120])


def ingest_case(db: Session, case: Case) -> tuple[list[ReadDoc], list[str]]:
    """Read every usable document of the case. Writes BankLine rows (once per CSV) and unreadable statuses.
    Returns (documents read, short trace notes)."""
    out: list[ReadDoc] = []
    notes: list[str] = []
    docs = db.execute(select(Document).where(Document.case_id == case.id).order_by(Document.id)).scalars()
    for doc in docs:
        if doc.status in (DocStatus.DUPLICATE, DocStatus.REJECTED):
            out.append(ReadDoc(doc, "skip", note=doc.status))
            continue
        try:
            data = read_stored(doc.stored_name)
        except (FileNotFoundError, OSError):
            mark_unreadable(db, case, doc, BROKEN_FILE)
            out.append(ReadDoc(doc, "skip", note="fichier absent"))
            continue
        if doc.mime == "text/csv":
            doc.family = DocFamily.BANK
            existing = db.execute(select(BankLine.id).where(BankLine.document_id == doc.id).limit(1)).first()
            if existing:
                n = len(db.execute(select(BankLine.id).where(BankLine.document_id == doc.id)).all())
                notes.append(f"Relevé « {doc.original_name} » : {n} débits (déjà lus)")
            else:
                rows, problems = parse_bank_csv(data)
                for r in rows:
                    db.add(BankLine(case_id=case.id, document_id=doc.id, **r))
                notes.append(f"Relevé « {doc.original_name} » : {len(rows)} débits lus"
                             + (f" ; {len(problems)} ligne(s) à vérifier : " + " ; ".join(problems[:3]) if problems else ""))
                if not rows:
                    mark_unreadable(db, case, doc, "Relevé bancaire sans débit lisible : vérifiez le format (date;libellé;débit).")
            out.append(ReadDoc(doc, "bank"))
        elif doc.mime == "application/pdf":
            doc.family = DocFamily.INVOICE if doc.family in (DocFamily.UNKNOWN, DocFamily.INVOICE) else doc.family
            try:
                pages = pdf_pages(data)
            except Exception:  # noqa: BLE001
                mark_unreadable(db, case, doc, BROKEN_FILE)
                out.append(ReadDoc(doc, "skip", note="pdf endommagé"))
                continue
            if sum(len(p.strip()) for p in pages) < MIN_TEXT_CHARS:
                # scanned PDF: treat page 1 as a photo (vision), if it is sharp enough
                try:
                    img = render_pdf_page(data)
                except Exception:  # noqa: BLE001
                    img = None
                if img is not None and pages and image_sharpness(img) >= SHARPNESS_MIN:
                    out.append(ReadDoc(doc, "image", image=img, note="PDF scanné"))
                else:
                    mark_unreadable(db, case, doc, UNREADABLE_PDF)
                    out.append(ReadDoc(doc, "skip", note="pdf sans texte"))
                continue
            out.append(ReadDoc(doc, "pdf", pages=pages))
        elif doc.mime.startswith("image/"):
            doc.family = DocFamily.INVOICE
            try:
                sharp = image_sharpness(data)
            except Exception:  # noqa: BLE001
                mark_unreadable(db, case, doc, BROKEN_FILE)
                out.append(ReadDoc(doc, "skip", note="image endommagée"))
                continue
            if sharp < SHARPNESS_MIN:
                mark_unreadable(db, case, doc, UNREADABLE_PHOTO)
                notes.append(f"Photo « {doc.original_name} » floue (netteté {sharp:.0f} < {SHARPNESS_MIN:.0f})")
                out.append(ReadDoc(doc, "skip", note="photo floue"))
                continue
            notes.append(f"Photo « {doc.original_name} » nette (netteté {sharp:.0f})")
            out.append(ReadDoc(doc, "image", image=data))
        elif doc.mime.endswith("spreadsheetml.sheet"):
            doc.family = DocFamily.JOURNAL
            try:
                rows, problems = parse_journal_xlsx(data)
            except Exception:  # noqa: BLE001
                mark_unreadable(db, case, doc, "Fichier Excel illisible : merci de renvoyer le journal (XLSX).")
                out.append(ReadDoc(doc, "skip", note="xlsx endommagé"))
                continue
            if not rows:
                mark_unreadable(db, case, doc, "Journal Excel sans ligne lisible : en-tête attendu Date / Fournisseur / "
                                               "Référence / Montant à payer.")
                out.append(ReadDoc(doc, "skip", note="journal vide"))
                continue
            out.append(ReadDoc(doc, "journal", rows=rows, problems=problems))
        else:
            notes.append(f"« {doc.original_name} » : type non traité par l'agent ({doc.family})")
            out.append(ReadDoc(doc, "skip", note="type non traité"))
    db.flush()
    return out, notes
