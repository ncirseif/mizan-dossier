"""Local candidate ranking for a bank debit (no model). Owner: C.

The model CHOOSES among ranked candidates; plain code (app.dossiers.checks.check_link) DECIDES the status.
Score /100 = amount (50) + label vs supplier (35) + date plausibility (15). Ties between documents that both
fit exactly are NOT decided by anyone but a human: link status "review".
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.ingest import norm
from app.core.models import BankLine, Case, DocFamily, Document, DocStatus
from app.core.money import format_tnd
from app.dossiers import checks

TIE_GAP = 10          # two exact-amount candidates closer than this -> ambiguous -> human review
STRONG = 75           # safety net links automatically only above this score
PLAUSIBLE_LABEL = 60  # a model's choice is accepted only if amount matches or label ≈ supplier at least this much
_PREFIX = re.compile(r"\b(?:vir(?:ement)?|prlv|prelevement|prel|cb|carte|chq|cheque|paiement|pmt|achat|ref\S*|"
                     r"sepa|recu|emis|faveur|en|de|du|la|le|les|ste|societe|sarl|suarl|sa|ets)\b")


@dataclass
class Invoice:
    document_id: int
    name: str
    mime: str
    supplier: str | None
    number: str | None
    inv_date: date | None
    payable: int | None
    status: str


@dataclass
class Candidate:
    inv: Invoice
    score: int
    amount_ok: bool
    label_score: int
    why: str

    def public(self) -> dict:
        i = self.inv
        return {"document_id": i.document_id, "fournisseur": i.supplier, "numero": i.number,
                "date": i.inv_date.strftime("%d/%m/%Y") if i.inv_date else None,
                "net_a_payer": format_tnd(i.payable) if i.payable is not None else None,
                "score": self.score, "pourquoi": self.why}


def _d(s: str | None) -> date | None:
    try:
        return datetime.strptime(s, "%d/%m/%Y").date() if s else None
    except ValueError:
        return None


def invoices(db: Session, case: Case) -> list[Invoice]:
    """Active invoice documents with their CURRENT field values (manual corrections included)."""
    out = []
    for doc in db.execute(select(Document).where(Document.case_id == case.id, Document.family == DocFamily.INVOICE,
                                                 Document.status == DocStatus.ACTIVE).order_by(Document.id)).scalars():
        fm = checks.field_map(db, case, doc.id)
        def t(n):
            f = fm.get(n)
            return f.value_text if f is not None else None
        payable = fm["amount_payable"].value_millimes if "amount_payable" in fm else None
        if payable is None and fm.get("total_ttc") is not None and fm["total_ttc"].value_millimes is not None:
            stamp = fm.get("stamp_duty")
            payable = fm["total_ttc"].value_millimes + ((stamp.value_millimes or 0) if stamp else 0)
        out.append(Invoice(doc.id, doc.original_name, doc.mime, t("supplier_name"), t("invoice_number"),
                           _d(t("invoice_date")), payable, doc.status))
    return out


def label_similarity(label: str, supplier: str | None) -> int:
    if not supplier:
        return 0
    lab = [w for w in _PREFIX.sub(" ", re.sub(r"[^a-z ]", " ", norm(label))).split() if len(w) >= 2]
    sup = [w for w in re.sub(r"[^a-z ]", " ", norm(supplier)).split() if len(w) >= 2]
    if not lab or not sup:
        return 0
    scores = []
    for t in lab:
        best = 0
        for s in sup:
            if len(t) >= 3 and (s.startswith(t) or t.startswith(s)):
                best = 100
                break
            best = max(best, int(fuzz.ratio(t, s)))
        scores.append(best)
    tok = sum(scores) / len(scores)
    return int(round(0.7 * tok + 0.3 * fuzz.token_set_ratio(" ".join(lab), " ".join(sup))))


def score(bl: BankLine, inv: Invoice) -> Candidate:
    why = []
    amount_ok = inv.payable is not None and abs(inv.payable - bl.amount_millimes) <= checks.TOLERANCE
    if amount_ok:
        a = 50
        why.append("montant identique")
    elif inv.payable is not None and bl.amount_millimes and abs(inv.payable - bl.amount_millimes) * 100 <= bl.amount_millimes * 20:
        a = 15
        why.append(f"montant proche (écart {format_tnd(inv.payable - bl.amount_millimes)})")
    else:
        a = 0
    ls = label_similarity(bl.label, inv.supplier)
    lscore = ls * 35 // 100
    if ls >= 70:
        why.append("libellé ≈ fournisseur")
    dscore = 0
    if inv.inv_date and bl.op_date:
        delta = (bl.op_date - inv.inv_date).days
        if 0 <= delta <= 45:
            dscore = 15
            why.append("date cohérente")
        elif -10 <= delta < 0:
            dscore = 8
            why.append("facture datée après le débit")
        elif 0 <= delta <= 90:
            dscore = 7
    return Candidate(inv, a + lscore + dscore, amount_ok, ls, ", ".join(why) or "faible correspondance")


def rank(db: Session, case: Case, bl: BankLine, used: dict[int, int] | None = None) -> tuple[list[Candidate], bool]:
    """Ranked candidates (best first) + ambiguous flag. `used`: document_id -> bank_line_id already linked."""
    cands = [score(bl, inv) for inv in invoices(db, case)
             if not (used and inv.document_id in used and used[inv.document_id] != bl.id)]
    # the same invoice received twice (photo + PDF) is one candidate, not a tie: keep the PDF / oldest
    seen: dict[tuple, Candidate] = {}
    for c in sorted(cands, key=lambda c: (c.inv.mime.startswith("image/"), c.inv.document_id)):
        key = (norm(c.inv.number or f"#{c.inv.document_id}"), c.inv.payable)
        if key not in seen:
            seen[key] = c
    cands = sorted(seen.values(), key=lambda c: (-c.score, c.inv.document_id))
    exact = [c for c in cands if c.amount_ok]
    ambiguous = len(exact) >= 2 and exact[0].score - exact[1].score < TIE_GAP
    return cands, ambiguous


# ---- out-of-scope lines (fallback only if B's checks.classify_scope is not there yet) ---------------
_SCOPE = [
    (re.compile(r"\b(?:frais|commission|agios?|tenue de compte|cotisation|interets? debiteurs?|com\.? ?carte)\b"),
     "Frais bancaires : pas de facture fournisseur attendue"),
    (re.compile(r"\b(?:salaire|paie|cnss|virement interne|vir interne|retrait|impot|taxe|recette des finances)\b"),
     "Salaire, impôt ou mouvement interne : hors périmètre fournisseurs"),
]


def fallback_scope(db: Session, case: Case) -> int:
    n = 0
    for bl in db.execute(select(BankLine).where(BankLine.case_id == case.id)).scalars():
        lab = norm(bl.label)
        for pat, reason in _SCOPE:
            if pat.search(lab):
                if bl.in_scope:
                    bl.in_scope, bl.scope_reason = False, reason
                    n += 1
                break
    db.flush()
    return n
