"""Stand-in for B's app.dossiers.journal, written from docs/CONTRACT.md §6, used ONLY while B's module is absent.
The `journal_module` fixture prefers B's real module: after the merge the same agent tests run against it."""
from __future__ import annotations

import types

from sqlalchemy import select

from app.core.models import BankLine, Case, Document, JournalLine


def import_journal(db, case: Case, document: Document, rows: list[dict], actor: str = "agent") -> list[JournalLine]:
    older = list(db.execute(select(JournalLine).where(JournalLine.case_id == case.id, JournalLine.active.is_(True),
                                                      JournalLine.document_id != document.id)).scalars())
    out = []
    for r in rows:
        jl = JournalLine(case_id=case.id, document_id=document.id, revision=case.revision, **r)
        prev = next((o for o in older if o.supplier == jl.supplier and o.op_date == jl.op_date), None)
        if prev is not None:
            jl.replaces_id = prev.id
        db.add(jl)
        out.append(jl)
    for o in older:          # a newer journal file replaces the older one; originals stay readable
        o.active = False
    db.flush()
    return out


def check_journal(db, case: Case) -> list[dict]:
    lines = list(db.execute(select(JournalLine).where(JournalLine.case_id == case.id, JournalLine.active.is_(True))
                            .order_by(JournalLine.row_index)).scalars())
    bank = list(db.execute(select(BankLine).where(BankLine.case_id == case.id, BankLine.in_scope.is_(True))).scalars())
    seen: set[tuple] = set()
    out = []
    for jl in lines:
        key = (jl.op_date, jl.supplier, jl.amount_millimes)
        if key in seen:
            out.append({"journal_line_id": jl.id, "status": "duplicate", "bank_line_id": None,
                        "message": "ligne en double"})
            continue
        seen.add(key)
        bl = next((b for b in bank if b.op_date == jl.op_date), None)
        if bl is None:
            out.append({"journal_line_id": jl.id, "status": "no_debit", "bank_line_id": None, "message": "sans débit"})
        elif jl.amount_millimes is None:
            out.append({"journal_line_id": jl.id, "status": "review", "bank_line_id": bl.id, "message": "illisible"})
        elif jl.amount_millimes != bl.amount_millimes:
            out.append({"journal_line_id": jl.id, "status": "conflict", "bank_line_id": bl.id,
                        "message": f"journal ≠ débit"})
        else:
            out.append({"journal_line_id": jl.id, "status": "ok", "bank_line_id": bl.id, "message": ""})
    return out


def as_module() -> types.ModuleType:
    m = types.ModuleType("app.dossiers.journal")
    m.import_journal, m.check_journal = import_journal, check_journal
    return m
