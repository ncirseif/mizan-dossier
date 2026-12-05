"""Client purchase journal (Excel) vs bank debits. Owner: B. Contract: docs/CONTRACT.md §6.

C reads the XLSX and calls import_journal(); everything below is plain code (no model opinion):
  * a newer journal file replaces the older lines (active=False + replaces_id) — originals stay readable;
  * each active line is compared with the bank debits -> ok / conflict / duplicate / no_debit / review;
  * the accountant can correct a line: NEW row (replaces_id, corrected_by), new revision, audited.
The journal never changes the "paiement justifié" counter (that one is bank -> invoice only): a case can be
3/3 justified with one journal gap still open (brief §2).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.audit import log_event
from app.core.models import BankLine, Case, CaseStatus, CheckResult, Document, JournalLine, Role, User
from app.core.money import AmountFormatError, format_tnd, parse_tnd
from app.dossiers.checks import TOLERANCE, _add, _label_score, normalize_text

CODE = "JOURNAL_MATCHES_DEBIT"
DATE_WINDOW_DAYS = 7          # a journal entry and its debit are a few days apart at most
OPEN_STATUSES = {"conflict", "duplicate", "review"}   # no_debit = unpaid invoice: allowed, informative only


class JournalStatus:
    OK = "ok"
    CONFLICT = "conflict"
    DUPLICATE = "duplicate"
    NO_DEBIT = "no_debit"
    REVIEW = "review"


@dataclass
class LineResult:
    line: JournalLine
    status: str
    bank_line: BankLine | None
    message: str
    expected: str           # what the bank says (or the rule)
    observed: str           # what the journal says

    def as_dict(self) -> dict:
        ln = self.line
        return {"journal_line_id": ln.id, "status": self.status,
                "bank_line_id": self.bank_line.id if self.bank_line else None,
                "sheet": ln.sheet, "cell": ln.cell, "row_index": ln.row_index, "supplier": ln.supplier,
                "reference": ln.reference, "date": str(ln.op_date) if ln.op_date else None,
                "amount": format_tnd(ln.amount_millimes) if ln.amount_millimes is not None else None,
                "debit": format_tnd(self.bank_line.amount_millimes) if self.bank_line else None,
                "gap": (format_tnd(ln.amount_millimes - self.bank_line.amount_millimes)
                        if self.bank_line and ln.amount_millimes is not None else None),
                "expected": self.expected, "observed": self.observed, "message": self.message}


# ---- helpers ---------------------------------------------------------------------------------------
def _where(ln: JournalLine) -> str:
    """Proof location, e.g. « Achats novembre!D4 »."""
    if ln.sheet and ln.cell:
        return f"{ln.sheet}!{ln.cell}"
    return ln.cell or (f"ligne {ln.row_index}" if ln.row_index else "saisie manuelle")


def _fmt_date(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else "—"


def _close(a: date | None, b: date | None) -> bool:
    return a is None or b is None or abs((a - b).days) <= DATE_WINDOW_DAYS


def _gap(x: int) -> str:
    return ("+" if x > 0 else "") + format_tnd(x)


def _to_date(v) -> date | None:
    if v is None or isinstance(v, date):
        return v
    from app.dossiers.checks import parse_date
    return parse_date(str(v))


def active_lines(db: Session, case: Case) -> list[JournalLine]:
    return list(db.execute(select(JournalLine).where(JournalLine.case_id == case.id, JournalLine.active.is_(True))
                           .order_by(JournalLine.op_date, JournalLine.row_index, JournalLine.id)).scalars())


# ---- 1. import ---------------------------------------------------------------------------------------
def import_journal(db: Session, case: Case, document: Document, rows: list[dict],
                   actor: str = "agent") -> list[JournalLine]:
    """Write the lines read from one journal file (rows as in CONTRACT §6). Idempotent per document.
    A newer journal file deactivates every older active line (older file or its manual corrections) and links
    the new line to the old one it replaces (same supplier + date, else same row). An older file imported
    after a newer one is stored as inactive (readable, never counted)."""
    if document.case_id != case.id:
        raise ValueError("document not in this case")
    existing = list(db.execute(select(JournalLine).where(JournalLine.document_id == document.id)
                               .order_by(JournalLine.id)).scalars())
    if existing:
        return existing

    olds = active_lines(db, case)
    newest_doc = max((ln.document_id or 0 for ln in olds), default=0)
    for ln in olds:  # a correction counts as its original file
        if ln.document_id is None:
            root = ln
            while root.document_id is None and root.replaces_id:
                root = db.get(JournalLine, root.replaces_id)
            newest_doc = max(newest_doc, root.document_id or 0)
    is_newer = document.id > newest_doc

    def key(supplier, d):
        return normalize_text(supplier or ""), d

    by_key = {key(o.supplier, o.op_date): o for o in olds}
    by_row = {o.row_index: o for o in olds}
    out: list[JournalLine] = []
    for r in rows:
        amount = r.get("amount_millimes")
        if amount is None and r.get("raw_amount"):
            try:
                amount = parse_tnd(str(r["raw_amount"]))
            except AmountFormatError:
                amount = None
        ln = JournalLine(case_id=case.id, document_id=document.id, revision=case.revision,
                         sheet=(r.get("sheet") or None), cell=(r.get("cell") or None),
                         row_index=int(r.get("row_index") or 0), op_date=_to_date(r.get("op_date")),
                         supplier=str(r.get("supplier") or "")[:255],
                         reference=(str(r["reference"])[:100] if r.get("reference") else None),
                         raw_amount=(str(r["raw_amount"])[:50] if r.get("raw_amount") is not None else None),
                         amount_millimes=amount, currency=str(r.get("currency") or "TND")[:3].upper(),
                         active=is_newer)
        if is_newer:
            prev = by_key.get(key(ln.supplier, ln.op_date)) or by_row.get(ln.row_index)
            if prev is not None:
                ln.replaces_id = prev.id
        db.add(ln)
        out.append(ln)
    if is_newer:
        for o in olds:
            o.active = False
    db.flush()
    log_event(db, actor=actor, action="journal.imported", case_id=case.id,
              inputs={"document_id": document.id, "lines": len(out), "replaced": len(olds) if is_newer else 0,
                      "active": is_newer})
    return out


# ---- 2. check ----------------------------------------------------------------------------------------
def evaluate_journal(db: Session, case: Case) -> list[LineResult]:
    """Compare each active line with the in-scope bank debits. Pure (writes nothing): used by the counters,
    the alerts and the review screen. Each debit is matched at most once."""
    lines = active_lines(db, case)
    banks = list(db.execute(select(BankLine).where(BankLine.case_id == case.id, BankLine.in_scope.is_(True))
                            .order_by(BankLine.row_index)).scalars())
    results: dict[int, LineResult] = {}
    todo: list[JournalLine] = []

    # a) duplicates (same date + supplier + amount typed twice): the first one counts, the others never
    seen: dict[tuple, JournalLine] = {}
    for ln in lines:
        if ln.amount_millimes is None:
            results[ln.id] = LineResult(ln, JournalStatus.REVIEW, None,
                                        f"Montant illisible dans le journal ({_where(ln)} : « {ln.raw_amount or '—'} »)"
                                        " : revue", "montant lisible", ln.raw_amount or "—")
            continue
        if (ln.currency or "TND") != "TND":
            results[ln.id] = LineResult(ln, JournalStatus.REVIEW, None,
                                        f"Devise {ln.currency} dans le journal ({_where(ln)}) : seules les écritures"
                                        " en TND sont couvertes : revue", "TND", ln.currency)
            continue
        k = (ln.op_date, normalize_text(ln.supplier), ln.amount_millimes)
        first = seen.get(k)
        if first is not None:
            results[ln.id] = LineResult(
                ln, JournalStatus.DUPLICATE, None,
                f"Ligne saisie deux fois : même date, fournisseur et montant que {_where(first)} "
                f"({ln.supplier}, {format_tnd(ln.amount_millimes)}) : comptée une seule fois",
                "1 écriture", f"aussi {_where(first)}")
            continue
        seen[k] = ln
        todo.append(ln)

    free = {b.id: b for b in banks}

    def pick(cands: list[BankLine], ln: JournalLine) -> tuple[BankLine | None, bool]:
        """Best candidate (label score, then date distance). Returns (best, tie)."""
        if not cands:
            return None, False
        def rank(b):
            dist = abs((b.op_date - ln.op_date).days) if b.op_date and ln.op_date else 99
            return (-_label_score(b.label, ln.supplier), dist)
        cands = sorted(cands, key=rank)
        tie = len(cands) > 1 and rank(cands[0]) == rank(cands[1])
        return cands[0], tie

    # b) same amount, close date -> ok (prefer the debit whose label names the supplier)
    rest: list[JournalLine] = []
    for ln in todo:
        cands = [b for b in free.values() if abs(b.amount_millimes - ln.amount_millimes) <= TOLERANCE
                 and _close(b.op_date, ln.op_date)]
        best, tie = pick(cands, ln)
        if best is None:
            rest.append(ln)
            continue
        if tie and _label_score(best.label, ln.supplier) == 0:
            results[ln.id] = LineResult(
                ln, JournalStatus.REVIEW, None,
                f"Journal {_where(ln)} : {len(cands)} débits de {format_tnd(ln.amount_millimes)} possibles, "
                "aucun libellé ne cite le fournisseur : choix humain requis", "1 débit", str(len(cands)))
            continue
        del free[best.id]
        results[ln.id] = LineResult(
            ln, JournalStatus.OK, best,
            f"Journal {format_tnd(ln.amount_millimes)} ({_where(ln)}) = débit du {_fmt_date(best.op_date)} "
            f"« {best.label} » {format_tnd(best.amount_millimes)}",
            format_tnd(best.amount_millimes), format_tnd(ln.amount_millimes))

    # c) same supplier, close date, different amount -> conflict with the exact gap
    for ln in rest:
        cands = [b for b in free.values() if _label_score(b.label, ln.supplier) > 0 and _close(b.op_date, ln.op_date)]
        best, tie = pick(cands, ln)
        if best is None:
            results[ln.id] = LineResult(
                ln, JournalStatus.NO_DEBIT, None,
                f"Écriture {ln.supplier} {format_tnd(ln.amount_millimes)} du {_fmt_date(ln.op_date)} ({_where(ln)}) "
                "sans débit bancaire correspondant : facture non payée ? (information)",
                "—", format_tnd(ln.amount_millimes))
            continue
        if tie:
            results[ln.id] = LineResult(
                ln, JournalStatus.REVIEW, None,
                f"Journal {_where(ln)} {ln.supplier} {format_tnd(ln.amount_millimes)} : plusieurs débits du même "
                "fournisseur possibles : choix humain requis", "1 débit", str(len(cands)))
            continue
        del free[best.id]
        gap = ln.amount_millimes - best.amount_millimes
        results[ln.id] = LineResult(
            ln, JournalStatus.CONFLICT, best,
            f"Journal {format_tnd(ln.amount_millimes)} ({_where(ln)}) ≠ débit du {_fmt_date(best.op_date)} "
            f"« {best.label} » {format_tnd(best.amount_millimes)} (écart {_gap(gap)})",
            format_tnd(best.amount_millimes), format_tnd(ln.amount_millimes))

    return [results[ln.id] for ln in lines]


def check_journal(db: Session, case: Case) -> list[dict]:
    """Run the journal comparison and record one CheckResult JOURNAL_MATCHES_DEBIT per active line
    (current revision, idempotent). Returns the per-line results (dicts, see LineResult.as_dict)."""
    db.execute(delete(CheckResult).where(CheckResult.case_id == case.id, CheckResult.revision == case.revision,
                                         CheckResult.code == CODE))
    res = evaluate_journal(db, case)
    for r in res:
        _add(db, case, CODE, r.status == JournalStatus.OK, r.message, document_id=r.line.document_id,
             bank_line_id=r.bank_line.id if r.bank_line else None, expected=r.expected, observed=r.observed)
    db.flush()
    return [r.as_dict() for r in res]


def journal_alerts(db: Session, case: Case) -> list[dict]:
    """Open journal problems for case_alerts (type journal_conflict; status says which kind)."""
    return [dict(r.as_dict(), type="journal_conflict", reason=r.message)
            for r in evaluate_journal(db, case) if r.status in OPEN_STATUSES]


def journal_counts(db: Session, case: Case) -> tuple[int, int]:
    """(active journal lines, open journal issues)."""
    res = evaluate_journal(db, case)
    return len(res), sum(1 for r in res if r.status in OPEN_STATUSES)


# ---- 3. accountant correction ----------------------------------------------------------------------------
def correct_journal_line(db: Session, user: User, case: Case, line_id: int, amount_text: str,
                         reason: str) -> JournalLine:
    """Accountant only, reason required. Never overwrites: NEW active row (replaces_id, corrected_by), the
    original becomes inactive but stays visible. New revision -> pending proposals become stale. Audited."""
    from app.core.security import actor_of
    from app.dossiers.service import bump_revision, set_status

    if user.role != Role.ACCOUNTANT:
        raise HTTPException(status_code=403, detail="Réservé au cabinet")
    old = db.get(JournalLine, line_id)
    if old is None or old.case_id != case.id:
        raise HTTPException(status_code=404, detail="Ligne de journal introuvable")
    if not old.active:
        raise HTTPException(status_code=409, detail="Cette ligne a déjà été remplacée : corrigez la ligne active")
    if not (reason or "").strip():
        raise HTTPException(status_code=400, detail="Motif obligatoire")
    try:
        amount = parse_tnd(amount_text)
    except AmountFormatError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if case.status == CaseStatus.ANALYZING:
        raise HTTPException(status_code=409, detail="Analyse en cours : attendez la fin de l'analyse")

    bump_revision(db, case, actor_of(user), f"journal {line_id} corrigé")
    new = JournalLine(case_id=case.id, document_id=None, revision=case.revision, sheet=old.sheet, cell=old.cell,
                      row_index=old.row_index, op_date=old.op_date, supplier=old.supplier, reference=old.reference,
                      raw_amount=amount_text.strip()[:50], amount_millimes=amount, currency=old.currency,
                      active=True, replaces_id=old.id, corrected_by=actor_of(user),
                      correction_reason=reason.strip()[:300])
    old.active = False
    db.add(new)
    db.flush()
    # new content: a closed case is reopened too (its approved summary stays; the export waits for a new one)
    set_status(db, case, CaseStatus.RECEIVED, actor_of(user),
               "Journal corrigé après clôture : dossier rouvert" if case.status == CaseStatus.DONE else None)
    log_event(db, actor=actor_of(user), action="journal.corrected", case_id=case.id,
              inputs={"journal_line_id": line_id, "new_line_id": new.id, "old_millimes": old.amount_millimes,
                      "new_millimes": amount, "revision": case.revision}, result=reason.strip()[:200])
    db.commit()
    return new


__all__ = ["import_journal", "check_journal", "evaluate_journal", "correct_journal_line", "journal_alerts",
           "journal_counts", "active_lines", "JournalStatus", "OPEN_STATUSES", "CODE"]
