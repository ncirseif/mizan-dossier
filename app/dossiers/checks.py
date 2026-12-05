"""Deterministic controls (plain code, never the LLM). Owner: B.

"The AI reads and writes, plain code checks, the human decides."

Public API (docs/CONTRACT.md):
    check_invoice(db, case, document_id)          -> list[CheckResult]   invoice arithmetic / format / period
    check_link(db, case, bank_line_id, document_id|None, reason="") -> Link   justified|conflict|missing|review
    resolve_versions(db, case, actor="agent")    -> list[dict]   rectificative -> SUPERSEDED, same invoice -> DUPLICATE
    classify_scope(db, case, actor="agent")      -> list[dict]   bank fees / salaries / internal transfers -> out of scope
    find_candidates(db, case, bank_line_id)      -> list[dict]   invoices whose amount matches a debit (for the agent)
    case_alerts(db, case) · counters(db, case) · totals(db, case) · prioritize(summaries, today=None)

All money is integer millimes. No float anywhere in this file.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.audit import log_event
from app.core.contracts import CaseSummary, Counters, Totals
from app.core.models import (
    BankLine,
    Case,
    CheckResult,
    DocFamily,
    Document,
    DocStatus,
    ExtractedField,
    FieldQuality,
    Link,
    LinkStatus,
)
from app.core.money import format_tnd

VAT_RATES = {19, 13, 7}            # Tunisian rates covered by this demo (confirm with the mentor)
STAMP_DUTY_MILLIMES = 1000         # timbre fiscal 1,000 TND on our fixtures (confirm with the mentor)
TOLERANCE = 1                      # 1 millime rounding tolerance
# Matricule fiscal, normalized (separators removed): 7 digits + control letter + category + VAT code + 3 digits
MF_RE = re.compile(r"^\d{7}[A-Z][A-Z][A-Z]\d{3}$")

FIELD_LABELS = {
    "supplier_name": "fournisseur", "matricule_fiscal": "matricule fiscal", "invoice_number": "numéro de facture",
    "invoice_date": "date de facture", "currency": "devise", "total_ht": "total HT", "vat_rate": "taux de TVA",
    "vat_amount": "montant TVA", "total_ttc": "total TTC", "stamp_duty": "timbre fiscal",
    "amount_payable": "net à payer", "rectifies_invoice": "facture rectifiée",
}
REQUIRED_FIELDS = ("supplier_name", "invoice_number", "invoice_date", "total_ht", "vat_amount", "total_ttc")

# ---- Check codes, grouped by what they do to a link ---------------------------------------------
# Arithmetic is wrong on the document itself -> the link is a CONFLICT (exact gap shown).
ARITHMETIC_CODES = {"TTC_EQUALS_HT_PLUS_VAT", "VAT_EQUALS_RATE_X_HT", "PAYABLE_EQUALS_TTC_PLUS_STAMP"}
# We cannot decide safely -> REVIEW by a human.
REVIEW_CODES = {"FIELD_MISSING", "VAT_RATE_COVERED", "STAMP_PRESENT", "CURRENCY_TND", "DUPLICATE_NUMBER",
                "POSSIBLE_DUPLICATE", "AMBIGUOUS_MATCH", "DOCUMENT_ALREADY_USED", "CURRENCY_MATCH",
                "DOCUMENT_NOT_RETAINED"}
# Shown to the accountant but do not block a justification (never delete anything).
WARNING_CODES = {"MF_FORMAT", "STAMP_AMOUNT", "INVOICE_DATE_IN_PERIOD", "PAYMENT_BEFORE_INVOICE",
                 "RECTIFIES_UNKNOWN"}
INVOICE_CODES = {"FIELD_MISSING", "TTC_EQUALS_HT_PLUS_VAT", "VAT_RATE_COVERED", "VAT_EQUALS_RATE_X_HT",
                 "STAMP_PRESENT", "STAMP_AMOUNT", "PAYABLE_EQUALS_TTC_PLUS_STAMP", "MF_FORMAT", "CURRENCY_TND",
                 "INVOICE_DATE_IN_PERIOD"}
VERSION_CODES = {"DUPLICATE_NUMBER", "POSSIBLE_DUPLICATE", "RECTIFIES_UNKNOWN"}

# ---- Out-of-scope bank lines (classify_scope) ----------------------------------------------------
# (regex on the normalized label, reason shown to the accountant). Word boundaries avoid "COMPTOIR" etc.
SCOPE_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(VIR(EMENT)?\s+INTERNE|VIR(EMENT)?\s+(DE\s+)?COMPTE\s+A\s+COMPTE|VIR(EMENT)?\s+PROPRE"
                r"|TRANSFERT\s+INTERNE)\b"), "Virement interne (entre comptes de la société)"),
    (re.compile(r"\b(SALAIRES?|PAIE|PAYE\s+PERSONNEL|AVANCE\s+SUR\s+SALAIRE)\b"), "Salaire / paie du personnel"),
    (re.compile(r"\b(FRAIS|COMMISSIONS?|COM\s+BANC\w*|AGIOS?|INTERETS?\s+DEBITEURS?|TENUE\s+DE\s+COMPTE"
                r"|COTISATION\s+CARTE|ABONNEMENT\s+(E-?BANKING|BANQUE)|TAXE\s+SUR\s+OPERATION)\b"),
     "Frais / commissions bancaires"),
    (re.compile(r"\b(CNSS|CNRPS|RECETTE\s+DES\s+FINANCES|IMPOTS?|RETENUE\s+A\s+LA\s+SOURCE)\b"),
     "Charge sociale / fiscale (pas une facture fournisseur)"),
    (re.compile(r"\b(RETRAIT|RET\s+DAB|DAB|GAB)\b"), "Retrait d'espèces"),
]
_LABEL_NOISE = {"VIR", "VIREMENT", "PRLV", "PRELEVEMENT", "CHQ", "CHEQUE", "PAIEMENT", "REGLEMENT", "FACT",
                "FACTURE", "SARL", "SUARL", "STE", "DEMO", "TND", "REF", "CB", "TPE"}


# ---- Small helpers ------------------------------------------------------------------------------
def normalize_text(s: str | None) -> str:
    """Upper case, accents removed, separators collapsed: 'Atelier Atlas Démo' -> 'ATELIER ATLAS DEMO'."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


def normalize_mf(raw: str | None) -> str | None:
    if not raw:
        return None
    return re.sub(r"[\s/.\-]", "", raw.upper())


def normalize_invoice_number(raw: str | None) -> str | None:
    """'A-103' / 'a 103' / 'A/103' -> 'A103'. None if empty."""
    n = re.sub(r"[^A-Z0-9]", "", normalize_text(raw))
    return n or None


def parse_rate(text: str | None) -> int | None:
    """'19' / '19 %' / '19,0' / '19.00' -> 19. Anything else (19,5 ...) -> None (= review). Never float."""
    if not text:
        return None
    s = str(text).replace("%", "").replace(" ", "").replace(",", ".")
    m = re.fullmatch(r"(\d{1,2})(?:\.0*)?", s)
    return int(m.group(1)) if m else None


def parse_date(text: str | None) -> date | None:
    """'04/11/2026', '4-11-2026', '2026-11-04' -> date. Invalid -> None."""
    if not text:
        return None
    s = str(text).strip()
    try:
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    return None


def parse_period(period: str | None) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d{4})-(\d{2})", period or "")
    if not m or not 1 <= int(m.group(2)) <= 12:
        return None
    return int(m.group(1)), int(m.group(2))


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


def _usable(f: ExtractedField | None) -> bool:
    return f is not None and f.quality != FieldQuality.UNREADABLE and (
        f.value_millimes is not None or bool((f.value_text or "").strip()))


def _m(fm: dict[str, ExtractedField], name: str) -> int | None:
    f = fm.get(name)
    if f is None or f.quality == FieldQuality.UNREADABLE:
        return None
    return f.value_millimes


def _t(fm: dict[str, ExtractedField], name: str) -> str | None:
    f = fm.get(name)
    if f is None or f.quality == FieldQuality.UNREADABLE:
        return None
    v = (f.value_text or f.raw_value or "").strip()
    return v or None


def payable_of(fm: dict[str, ExtractedField]) -> int | None:
    """Net à payer printed on the invoice; if absent, TTC + timbre (the amount that should leave the bank)."""
    payable = _m(fm, "amount_payable")
    if payable is None:
        ttc = _m(fm, "total_ttc")
        payable = ttc + (_m(fm, "stamp_duty") or 0) if ttc is not None else None
    return payable


def _add(db: Session, case: Case, code: str, ok: bool, message: str, *, document_id=None, bank_line_id=None,
         expected=None, observed=None) -> CheckResult:
    c = CheckResult(case_id=case.id, document_id=document_id, bank_line_id=bank_line_id, code=code, ok=ok,
                    expected=None if expected is None else str(expected)[:120],
                    observed=None if observed is None else str(observed)[:120],
                    message=message[:500], revision=case.revision)
    db.add(c)
    return c


def _doc_checks(db: Session, case: Case, document_id: int) -> list[CheckResult]:
    """Document-level checks (invoice + version) at the current revision."""
    return list(db.execute(select(CheckResult).where(
        CheckResult.case_id == case.id, CheckResult.document_id == document_id,
        CheckResult.bank_line_id.is_(None), CheckResult.revision == case.revision)).scalars())


# ---- 1. Invoice controls ------------------------------------------------------------------------
def check_invoice(db: Session, case: Case, document_id: int) -> list[CheckResult]:
    """Run all invoice controls for the current revision. Idempotent (replaces its own previous results;
    version checks written by resolve_versions are kept)."""
    db.execute(delete(CheckResult).where(
        CheckResult.case_id == case.id, CheckResult.document_id == document_id,
        CheckResult.bank_line_id.is_(None), CheckResult.revision == case.revision,
        CheckResult.code.in_(INVOICE_CODES)))
    fm = field_map(db, case, document_id)
    out: list[CheckResult] = []

    def add(code, ok, msg, expected=None, observed=None):
        out.append(_add(db, case, code, ok, msg, document_id=document_id, expected=expected, observed=observed))

    ht, vat, ttc = _m(fm, "total_ht"), _m(fm, "vat_amount"), _m(fm, "total_ttc")
    stamp, payable = _m(fm, "stamp_duty"), _m(fm, "amount_payable")

    # Mandatory fields
    for name in REQUIRED_FIELDS:
        if not _usable(fm.get(name)):
            add("FIELD_MISSING", False, f"Champ obligatoire « {FIELD_LABELS[name]} » absent ou illisible : revue",
                expected=name, observed="—")

    # HT + TVA = TTC
    if None not in (ht, vat, ttc):
        calc = ht + vat
        ok = abs(calc - ttc) <= TOLERANCE
        add("TTC_EQUALS_HT_PLUS_VAT", ok,
            f"HT {format_tnd(ht)} + TVA {format_tnd(vat)} = {format_tnd(calc)}"
            + ("" if ok else f" ≠ TTC imprimé {format_tnd(ttc)} (écart {format_tnd(ttc - calc)})"),
            expected=format_tnd(calc), observed=format_tnd(ttc))

    # TVA = taux x HT, rates 19/13/7 only (other rate -> review)
    rate_text = _t(fm, "vat_rate")
    if ht is not None:
        if rate_text is not None:
            rate = parse_rate(rate_text)
            if rate is None or rate not in VAT_RATES:
                add("VAT_RATE_COVERED", False,
                    f"Taux de TVA « {rate_text} » hors du périmètre couvert (19/13/7 %) : revue",
                    expected="19/13/7 %", observed=rate_text)
            elif vat is not None:
                calc_vat = (ht * rate + 50) // 100
                ok = abs(calc_vat - vat) <= TOLERANCE
                add("VAT_EQUALS_RATE_X_HT", ok,
                    f"TVA {rate} % de {format_tnd(ht)} = {format_tnd(calc_vat)}"
                    + ("" if ok else f" ≠ TVA imprimée {format_tnd(vat)} (écart {format_tnd(vat - calc_vat)})"),
                    expected=format_tnd(calc_vat), observed=format_tnd(vat))
        elif vat is not None:
            # rate not printed/read: accept only if the amount matches exactly one covered rate
            matching = [r for r in sorted(VAT_RATES, reverse=True) if abs((ht * r + 50) // 100 - vat) <= TOLERANCE]
            if matching:
                add("VAT_EQUALS_RATE_X_HT", True,
                    f"Taux non lu ; TVA {format_tnd(vat)} = {matching[0]} % de {format_tnd(ht)} (taux déduit)",
                    expected=format_tnd((ht * matching[0] + 50) // 100), observed=format_tnd(vat))
            else:
                add("VAT_RATE_COVERED", False,
                    f"Taux non lu et TVA {format_tnd(vat)} ne correspond à aucun taux couvert (19/13/7 %) : revue",
                    expected="19/13/7 %", observed="—")

    # Timbre fiscal present (and its usual amount)
    if stamp is None:
        add("STAMP_PRESENT", False, "Timbre fiscal non trouvé sur la facture : à qualifier",
            expected=format_tnd(STAMP_DUTY_MILLIMES), observed="—")
    else:
        add("STAMP_PRESENT", True, f"Timbre fiscal {format_tnd(stamp)} présent",
            expected=format_tnd(STAMP_DUTY_MILLIMES), observed=format_tnd(stamp))
        if stamp != STAMP_DUTY_MILLIMES:
            add("STAMP_AMOUNT", False,
                f"Timbre fiscal {format_tnd(stamp)} différent du montant habituel {format_tnd(STAMP_DUTY_MILLIMES)}",
                expected=format_tnd(STAMP_DUTY_MILLIMES), observed=format_tnd(stamp))

    # Net à payer = TTC + timbre
    if None not in (ttc, payable):
        calc_pay = ttc + (stamp or 0)
        ok = abs(calc_pay - payable) <= TOLERANCE
        add("PAYABLE_EQUALS_TTC_PLUS_STAMP", ok,
            f"TTC {format_tnd(ttc)} + timbre {format_tnd(stamp or 0)} = {format_tnd(calc_pay)}"
            + ("" if ok else f" ≠ net à payer imprimé {format_tnd(payable)} (écart {format_tnd(payable - calc_pay)})"),
            expected=format_tnd(calc_pay), observed=format_tnd(payable))

    # Matricule fiscal (format only — we never claim it is a real, registered company)
    mf_text = _t(fm, "matricule_fiscal")
    if mf_text is None:
        add("MF_FORMAT", False, "Matricule fiscal absent ou illisible : à compléter",
            expected="7 chiffres + 3 lettres + 3 chiffres", observed="—")
    else:
        norm = normalize_mf(mf_text)
        ok = bool(norm and MF_RE.match(norm))
        add("MF_FORMAT", ok, "Matricule fiscal : structure reconnue (contrôle de format uniquement)" if ok
            else f"Matricule fiscal « {mf_text} » : format à examiner",
            expected="7 chiffres + 3 lettres + 3 chiffres", observed=norm)

    # Currency
    cur = _t(fm, "currency")
    if cur is not None and normalize_text(cur) not in {"TND", "DT", "DINAR", "DINARS"}:
        add("CURRENCY_TND", False, f"Devise « {cur} » : seules les factures en TND sont couvertes : revue",
            expected="TND", observed=cur)

    # Invoice date inside the case period ("mauvais mois" -> alert, the document is kept)
    date_text = _t(fm, "invoice_date")
    if date_text is not None:
        d = parse_date(date_text)
        per = parse_period(case.period)
        if d is None:
            add("FIELD_MISSING", False, f"Date de facture « {date_text} » non reconnue : revue",
                expected="JJ/MM/AAAA", observed=date_text)
        elif per is not None and (d.year, d.month) != per:
            later = (d.year, d.month) > per
            add("INVOICE_DATE_IN_PERIOD", False,
                f"Facture datée du {d:%d/%m/%Y}, hors période {per[1]:02d}/{per[0]} : "
                + ("mauvais mois ? (facture postérieure à la période)" if later
                   else "facture d'une période antérieure")
                + " — pièce conservée, à vérifier",
                expected=f"{per[1]:02d}/{per[0]}", observed=f"{d:%d/%m/%Y}")
        elif per is not None:
            add("INVOICE_DATE_IN_PERIOD", True, f"Facture datée du {d:%d/%m/%Y}, dans la période",
                expected=f"{per[1]:02d}/{per[0]}", observed=f"{d:%d/%m/%Y}")
    db.flush()
    return out


# ---- 3. Versions: rectificatives and business duplicates -----------------------------------------
_RECTIF_SUFFIX = re.compile(r"^(R|RECT|RECTIF|RECTIFICATIVE|BIS|AV|V)\d{0,2}$")


def _supplier_ids(fm: dict[str, ExtractedField]) -> tuple[str | None, str | None]:
    """(matricule fiscal if well-formed, normalized name without legal-form words)."""
    mf = normalize_mf(_t(fm, "matricule_fiscal"))
    name = " ".join(w for w in normalize_text(_t(fm, "supplier_name")).split()
                    if w not in {"SARL", "SUARL", "SA", "STE", "DEMO"})
    return (mf if mf and MF_RE.match(mf) else None), (name or None)


def _same_supplier(a: dict, b: dict) -> bool | None:
    """True / False when we can tell, None when one side is unknown."""
    if a["mf"] and b["mf"]:
        return a["mf"] == b["mf"]
    if a["name"] and b["name"]:
        return a["name"] == b["name"]
    return None


def retained_document(db: Session, doc: Document) -> Document:
    """Follow duplicate_of / replaced-by links to the version that counts (max 10 hops)."""
    seen = set()
    while doc.id not in seen and len(seen) < 10:
        seen.add(doc.id)
        if doc.status == DocStatus.DUPLICATE and doc.duplicate_of_id:
            doc = db.get(Document, doc.duplicate_of_id) or doc
        elif doc.status == DocStatus.SUPERSEDED:
            newer = db.execute(select(Document).where(Document.case_id == doc.case_id,
                                                      Document.replaces_id == doc.id)
                               .order_by(Document.id.desc()).limit(1)).scalar_one_or_none()
            if newer is None:
                break
            doc = newer
        else:
            break
    return doc


def resolve_versions(db: Session, case: Case, actor: str = "agent") -> list[dict]:
    """Decide which invoice versions count. Call after extraction (fields written). Idempotent.

    - Rectificative: field `rectifies_invoice` = old number, or same supplier + number = old number + suffix
      (A-103 -> A-103-R / A103R / A-103-BIS). Old document -> SUPERSEDED, new.replaces_id = old.id.
    - Business duplicate: same supplier + same number + same amounts (photo then PDF of the same invoice)
      -> DUPLICATE, duplicate_of_id = the best copy (PDF > image, more confirmed fields, oldest).
    - Same number but different amounts, or supplier unknown -> NOT changed, flagged for review.
    Exact byte duplicates (set at upload by add_document) are never touched.
    Returns the list of changes/flags (short facts, for the agent trace).
    """
    docs = list(db.execute(select(Document).where(Document.case_id == case.id,
                                                  Document.family == DocFamily.INVOICE)
                           .order_by(Document.id)).scalars())
    by_id = {d.id: d for d in docs}
    before = {d.id: (d.status, d.replaces_id, d.duplicate_of_id) for d in docs}

    # 1) undo our own previous decisions (so a field correction can change the outcome)
    for d in docs:
        d.replaces_id = None
        if d.status == DocStatus.SUPERSEDED:
            d.status, d.status_reason = DocStatus.ACTIVE, None
        elif d.status == DocStatus.DUPLICATE and d.duplicate_of_id:
            orig = by_id.get(d.duplicate_of_id) or db.get(Document, d.duplicate_of_id)
            if orig is not None and orig.sha256 != d.sha256:   # business duplicate, not byte copy
                d.status, d.status_reason, d.duplicate_of_id = DocStatus.ACTIVE, None, None
    db.execute(delete(CheckResult).where(CheckResult.case_id == case.id, CheckResult.revision == case.revision,
                                         CheckResult.bank_line_id.is_(None), CheckResult.code.in_(VERSION_CODES)))

    info: dict[int, dict] = {}
    for d in docs:
        if d.status != DocStatus.ACTIVE:
            continue
        fm = field_map(db, case, d.id)
        mf, name = _supplier_ids(fm)
        info[d.id] = {
            "doc": d,
            "number": normalize_invoice_number(_t(fm, "invoice_number")),
            "number_raw": _t(fm, "invoice_number"),
            "rectifies": normalize_invoice_number(_t(fm, "rectifies_invoice")),
            "rectifies_raw": _t(fm, "rectifies_invoice"),
            "mf": mf,
            "name": name,
            "amounts": (_m(fm, "total_ht"), _m(fm, "vat_amount"), _m(fm, "total_ttc"), payable_of(fm)),
            "date": parse_date(_t(fm, "invoice_date")),
            "confirmed": sum(1 for f in fm.values() if f.quality == FieldQuality.CONFIRMED),
        }
    flags: list[dict] = []

    def flag(doc_id: int, code: str, msg: str, expected=None, observed=None):
        _add(db, case, code, False, msg, document_id=doc_id, expected=expected, observed=observed)
        flags.append({"document_id": doc_id, "flag": code, "message": msg})

    # 2) rectificatives (old -> SUPERSEDED, new.replaces_id = old.id; chains A-103 -> A-103-R -> A-103-R2)
    replaced_by: dict[int, int] = {}

    def head(o: dict) -> dict:
        while o["doc"].id in replaced_by:
            o = info[replaced_by[o["doc"].id]]
        return o

    def find_target(new: dict) -> dict | None:
        if not new["number"] and not new["rectifies"]:
            return None
        cands = []
        for o in info.values():
            if o is new or not o["number"]:
                continue
            same = _same_supplier(new, o)
            if same is False:
                continue
            if new["rectifies"]:
                hit = o["number"] == new["rectifies"]
            else:
                rest = new["number"][len(o["number"]):] if new["number"].startswith(o["number"]) else ""
                hit = bool(rest) and bool(_RECTIF_SUFFIX.match(rest)) and same is True
            if hit:
                h = head(o)
                if h is not new and h["doc"].status == DocStatus.ACTIVE:
                    cands.append(h)
        return max(cands, key=lambda o: o["doc"].id) if cands else None

    for new in sorted(info.values(), key=lambda x: (x["date"] or date.min, x["doc"].id)):
        if new["doc"].status != DocStatus.ACTIVE:
            continue
        old = find_target(new)
        if old is None:
            if new["rectifies"] and new["rectifies"] != new["number"]:
                flag(new["doc"].id, "RECTIFIES_UNKNOWN",
                     f"Facture rectificative de « {new['rectifies_raw']} » : facture d'origine non reçue",
                     expected=new["rectifies_raw"], observed="—")
            continue
        old["doc"].status = DocStatus.SUPERSEDED
        old["doc"].status_reason = (f"Remplacée par la facture rectificative « {new['number_raw']} » "
                                    f"(document {new['doc'].id}) : ne compte plus dans les totaux")[:300]
        new["doc"].replaces_id = old["doc"].id
        replaced_by[old["doc"].id] = new["doc"].id

    # 3) business duplicates among what is still active
    active = [x for x in info.values() if x["doc"].status == DocStatus.ACTIVE and x["number"]]
    groups: dict[str, list[dict]] = {}
    for x in active:
        groups.setdefault(x["number"], []).append(x)
    for number, grp in groups.items():
        if len(grp) < 2:
            continue
        # best copy first: PDF > image, more confirmed fields, oldest
        grp.sort(key=lambda x: (0 if x["doc"].mime == "application/pdf" else 1, -x["confirmed"], x["doc"].id))
        keeper = grp[0]
        for other in grp[1:]:
            same_sup = _same_supplier(keeper, other)
            if same_sup is False:
                continue  # two suppliers may legitimately use the same numbering
            complete = None not in keeper["amounts"][2:] and None not in other["amounts"][2:]
            same_amounts = complete and all(
                a is None or b is None or abs(a - b) <= TOLERANCE
                for a, b in zip(keeper["amounts"], other["amounts"]))
            if same_sup is True and same_amounts:
                other["doc"].status = DocStatus.DUPLICATE
                other["doc"].duplicate_of_id = keeper["doc"].id
                other["doc"].status_reason = (
                    f"Même facture que le document {keeper['doc'].id} « {keeper['doc'].original_name} » "
                    f"(même fournisseur, numéro et montants) : comptée une seule fois")[:300]
            elif same_sup is True and complete:
                flag(other["doc"].id, "DUPLICATE_NUMBER",
                     f"Même fournisseur et même numéro « {other['number_raw']} » que le document "
                     f"{keeper['doc'].id} mais montants différents ({format_tnd(other['amounts'][3])} vs "
                     f"{format_tnd(keeper['amounts'][3])}) : revue", expected=format_tnd(keeper["amounts"][3]),
                     observed=format_tnd(other["amounts"][3]))
            else:
                flag(other["doc"].id, "POSSIBLE_DUPLICATE",
                     f"Peut-être la même facture que le document {keeper['doc'].id} (numéro « {other['number_raw']} »)"
                     " mais fournisseur ou montants illisibles : revue",
                     expected="1 exemplaire", observed=f"aussi document {keeper['doc'].id}")

    db.flush()
    changes: list[dict] = []
    for d in docs:
        now = (d.status, d.replaces_id, d.duplicate_of_id)
        if now != before[d.id]:
            changes.append({"document_id": d.id, "status": d.status, "replaces_id": d.replaces_id,
                            "duplicate_of_id": d.duplicate_of_id})
    if changes or flags:
        log_event(db, actor=actor, action="versions.resolved", case_id=case.id,
                  inputs={"revision": case.revision,
                          "changes": [{k: v for k, v in c.items() if v is not None} for c in changes],
                          "flags": [{"document_id": f["document_id"], "flag": f["flag"]} for f in flags]})
    return changes + flags


# ---- 4. Scope of bank lines -----------------------------------------------------------------------
def scope_reason_for(label: str | None, amount_millimes: int | None = None) -> str | None:
    """Plain keyword rule. None = in scope (a supplier payment that needs an invoice)."""
    if amount_millimes is not None and amount_millimes <= 0:
        return "Crédit / montant nul (pas un débit fournisseur)"
    norm = normalize_text(label)
    for rx, why in SCOPE_RULES:
        if rx.search(norm):
            return why
    return None


def classify_scope(db: Session, case: Case, actor: str = "agent") -> list[dict]:
    """Mark bank fees, salaries, internal transfers, taxes, cash withdrawals as out of scope (with reason).
    Only lines matching a rule are changed; nothing is deleted. Returns the lines put out of scope."""
    changed: list[dict] = []
    for bl in db.execute(select(BankLine).where(BankLine.case_id == case.id).order_by(BankLine.row_index)).scalars():
        why = scope_reason_for(bl.label, bl.amount_millimes)
        if why is None:
            continue
        if bl.in_scope or bl.scope_reason != why:
            bl.in_scope, bl.scope_reason = False, why
            changed.append({"bank_line_id": bl.id, "row_index": bl.row_index, "reason": why,
                            "amount": format_tnd(bl.amount_millimes)})
    db.flush()
    if changed:
        log_event(db, actor=actor, action="scope.classified", case_id=case.id,
                  inputs={"revision": case.revision, "out_of_scope": [c["bank_line_id"] for c in changed]})
    return changed


# ---- 2. Matching a bank line with an invoice -------------------------------------------------------
def _label_score(label: str, supplier: str | None) -> int:
    """How many meaningful words of the bank label start a word of the supplier name.
    'VIR ATLAS ATEL' vs 'Atelier Atlas Démo' -> 2. Bank labels are truncated, hence prefix matching."""
    words = [w for w in normalize_text(label).split() if len(w) >= 3 and w not in _LABEL_NOISE]
    sup = [w for w in normalize_text(supplier).split() if w not in _LABEL_NOISE]
    return sum(1 for w in words if any(s.startswith(w) or w.startswith(s) and len(s) >= 3 for s in sup))


def find_candidates(db: Session, case: Case, bank_line_id: int) -> list[dict]:
    """Retained invoices whose amount to pay equals the debit (± 1 millime), best label match first.
    Plain code: the agent may use it, the decision is still recorded by check_link."""
    bl = db.get(BankLine, bank_line_id)
    if bl is None or bl.case_id != case.id:
        raise ValueError("bank line not in this case")
    out = []
    for d in db.execute(select(Document).where(Document.case_id == case.id, Document.family == DocFamily.INVOICE,
                                               Document.status == DocStatus.ACTIVE)).scalars():
        fm = field_map(db, case, d.id)
        p = payable_of(fm)
        if p is not None and abs(p - bl.amount_millimes) <= TOLERANCE:
            out.append({"document_id": d.id, "name": d.original_name, "supplier": _t(fm, "supplier_name"),
                        "invoice_number": _t(fm, "invoice_number"), "payable": format_tnd(p),
                        "label_score": _label_score(bl.label, _t(fm, "supplier_name"))})
    out.sort(key=lambda c: (-c["label_score"], c["document_id"]))
    return out


def check_link(db: Session, case: Case, bank_line_id: int, document_id: int | None, reason: str = "",
               ambiguous_candidates: list[int] | None = None) -> Link:
    """Record the matching decision for one bank line at the current revision.
    The AGENT proposes the candidate document; this function decides the status with plain code:
      - no document                                             -> missing
      - amount to pay unreadable / ambiguous / doubtful document -> review
      - net à payer ≠ débit, or invoice arithmetic wrong         -> conflict (exact gap; the document IS linked)
      - otherwise                                               -> justified (warnings kept in the reason)
    `ambiguous_candidates` (optional): the agent says it cannot choose between these invoices. Plain code keeps
    only those whose amount really equals the debit: 2 or more -> review naming them all (nothing is picked);
    exactly 1 and no document chosen -> that one is checked normally; otherwise the list is ignored.
    """
    bl = db.get(BankLine, bank_line_id)
    if bl is None or bl.case_id != case.id:
        raise ValueError("bank line not in this case")
    db.execute(delete(Link).where(Link.case_id == case.id, Link.bank_line_id == bank_line_id,
                                  Link.revision == case.revision))
    db.execute(delete(CheckResult).where(CheckResult.case_id == case.id, CheckResult.bank_line_id == bank_line_id,
                                         CheckResult.revision == case.revision))
    prefix = (reason.strip()[:200] + " — ") if reason and reason.strip() else ""
    if ambiguous_candidates:
        matching = {c["document_id"]: c for c in find_candidates(db, case, bank_line_id)}
        ids = sorted({i for i in list(ambiguous_candidates) + ([document_id] if document_id else [])
                      if i in matching})
        if len(ids) >= 2:
            names = ", ".join(f"{matching[i]['name']} (document {i})" for i in ids)
            msg = (f"Ambigu : {len(ids)} pièces au même montant {format_tnd(bl.amount_millimes)} : {names}"
                   " : choix humain requis")
            _add(db, case, "AMBIGUOUS_MATCH", False, msg, bank_line_id=bank_line_id, expected="1",
                 observed=str(len(ids)))
            link = Link(case_id=case.id, bank_line_id=bank_line_id, document_id=None, status=LinkStatus.REVIEW,
                        reason=(prefix + msg)[:500], revision=case.revision)
            db.add(link)
            db.flush()
            return link
        if len(ids) == 1 and document_id is None:
            document_id = ids[0]
    if document_id is None:
        link = Link(case_id=case.id, bank_line_id=bank_line_id, document_id=None, status=LinkStatus.MISSING,
                    reason=(prefix + f"Aucune pièce pour le débit du {_fmt_date(bl.op_date)} « {bl.label} » "
                                     f"de {format_tnd(bl.amount_millimes)} TND")[:500], revision=case.revision)
        db.add(link)
        db.flush()
        return link

    doc = db.get(Document, document_id)
    if doc is None or doc.case_id != case.id:
        raise ValueError("document not in this case")
    if doc.family == DocFamily.BANK:
        raise ValueError("a bank statement cannot justify a bank line")

    notes: list[str] = []
    review: list[str] = []
    conflict: list[str] = []
    # A superseded / duplicate copy is replaced by the version that counts
    kept = retained_document(db, doc)
    if kept.id != doc.id:
        notes.append(f"document {doc.id} remplacé par la version retenue {kept.id}")
        doc = kept
    if doc.status in (DocStatus.UNREADABLE, DocStatus.REJECTED):
        review.append(f"pièce « {doc.original_name} » {doc.status}")
        _add(db, case, "DOCUMENT_NOT_RETAINED", False, f"Pièce « {doc.original_name} » non exploitable : revue",
             document_id=doc.id, bank_line_id=bank_line_id, expected=DocStatus.ACTIVE, observed=doc.status)

    inv_checks = check_invoice(db, case, doc.id)
    all_doc_checks = inv_checks + [c for c in _doc_checks(db, case, doc.id) if c.code in VERSION_CODES]
    fm = field_map(db, case, doc.id)
    payable = payable_of(fm)

    for c in all_doc_checks:
        if c.ok:
            continue
        if c.code in ARITHMETIC_CODES:
            conflict.append(c.message)
        elif c.code in REVIEW_CODES:
            review.append(c.message)
        elif c.code in WARNING_CODES:
            notes.append(c.message)

    if payable is None:
        review.insert(0, "Montant à payer illisible")
    else:
        ok_amount = abs(payable - bl.amount_millimes) <= TOLERANCE
        gap = payable - bl.amount_millimes
        _add(db, case, "PAYABLE_EQUALS_DEBIT", ok_amount,
             f"Net à payer {format_tnd(payable)} vs débit bancaire {format_tnd(bl.amount_millimes)}"
             + ("" if ok_amount else f" (écart {'+' if gap > 0 else ''}{format_tnd(gap)})"),
             document_id=doc.id, bank_line_id=bank_line_id,
             expected=format_tnd(bl.amount_millimes), observed=format_tnd(payable))
        if not ok_amount:
            conflict.insert(0, f"net à payer {format_tnd(payable)} ≠ débit {format_tnd(bl.amount_millimes)} "
                               f"(écart {'+' if gap > 0 else ''}{format_tnd(gap)} TND)")
        else:
            # Ambiguity: another retained invoice has the same amount and fits the label at least as well
            others = [c for c in find_candidates(db, case, bank_line_id) if c["document_id"] != doc.id
                      and not _used_elsewhere(db, case, c["document_id"], bank_line_id)]
            mine = _label_score(bl.label, _t(fm, "supplier_name"))
            rivals = [c for c in others if c["label_score"] >= mine]
            if rivals:
                msg = (f"Ambigu : {len(rivals) + 1} pièces au même montant {format_tnd(payable)} "
                       f"(documents {', '.join(str(x) for x in sorted([doc.id] + [c['document_id'] for c in rivals]))})"
                       " : choix humain requis")
                review.append(msg)
                _add(db, case, "AMBIGUOUS_MATCH", False, msg, document_id=doc.id, bank_line_id=bank_line_id,
                     expected="1", observed=str(len(rivals) + 1))
    used = _used_elsewhere(db, case, doc.id, bank_line_id)
    if used is not None:
        msg = f"Pièce déjà rapprochée avec la ligne bancaire n° {used} : ne peut justifier deux débits"
        review.append(msg)
        _add(db, case, "DOCUMENT_ALREADY_USED", False, msg, document_id=doc.id, bank_line_id=bank_line_id,
             expected="1 débit", observed=f"déjà ligne n° {used}")

    cur = _t(fm, "currency")
    if cur is not None and normalize_text(cur) in {"TND", "DT"} and (bl.currency or "TND").upper() != "TND":
        msg = f"Devise du relevé {bl.currency} ≠ devise de la facture {cur}"
        review.append(msg)
        _add(db, case, "CURRENCY_MATCH", False, msg, document_id=doc.id, bank_line_id=bank_line_id,
             expected=cur, observed=bl.currency)

    inv_date = parse_date(_t(fm, "invoice_date"))
    if inv_date and bl.op_date and bl.op_date < inv_date:
        msg = f"Paiement du {_fmt_date(bl.op_date)} antérieur à la facture du {inv_date:%d/%m/%Y}"
        notes.append(msg)
        _add(db, case, "PAYMENT_BEFORE_INVOICE", False, msg, document_id=doc.id, bank_line_id=bank_line_id,
             expected=f"≥ {inv_date:%d/%m/%Y}", observed=_fmt_date(bl.op_date))

    if conflict:
        status, why = LinkStatus.CONFLICT, "; ".join(conflict + review)
    elif review:
        status, why = LinkStatus.REVIEW, "; ".join(review)
    else:
        status, why = LinkStatus.JUSTIFIED, "Pièce cohérente avec le débit"
    if notes:
        why += " — à noter : " + "; ".join(notes)
    link = Link(case_id=case.id, bank_line_id=bank_line_id, document_id=doc.id, status=status,
                reason=(prefix + why)[:500], revision=case.revision)
    db.add(link)
    db.flush()
    return link


def _used_elsewhere(db: Session, case: Case, document_id: int, bank_line_id: int) -> int | None:
    """Row index of another in-scope bank line already JUSTIFIED by this document at this revision."""
    row = db.execute(select(BankLine.row_index).join(Link, Link.bank_line_id == BankLine.id).where(
        Link.case_id == case.id, Link.revision == case.revision, Link.document_id == document_id,
        Link.status == LinkStatus.JUSTIFIED, Link.bank_line_id != bank_line_id,
        BankLine.in_scope.is_(True))).first()
    return row[0] if row else None


def _fmt_date(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else "—"


# ---- Alerts, counters, totals -------------------------------------------------------------------
def retained_links(db: Session, case: Case) -> list[tuple[Link, BankLine, Document]]:
    """Justified links that count: current revision, in-scope bank line, retained (active) document,
    each document counted once. Ordered by bank statement row. Used by totals() and the export."""
    out, seen = [], set()
    rows = db.execute(
        select(Link, BankLine, Document)
        .join(BankLine, BankLine.id == Link.bank_line_id)
        .join(Document, Document.id == Link.document_id)
        .where(Link.case_id == case.id, Link.revision == case.revision, Link.status == LinkStatus.JUSTIFIED,
               BankLine.in_scope.is_(True), Document.status == DocStatus.ACTIVE)
        .order_by(BankLine.row_index, Link.id)).all()
    for link, bl, doc in rows:
        if doc.id in seen:
            continue
        seen.add(doc.id)
        out.append((link, bl, doc))
    return out


def case_alerts(db: Session, case: Case) -> list[dict]:
    """Open problems at the current revision, for the agent's next decision and the UI."""
    alerts = []
    links = list(db.execute(select(Link, BankLine).join(BankLine, BankLine.id == Link.bank_line_id)
                            .where(Link.case_id == case.id, Link.revision == case.revision)
                            .order_by(BankLine.row_index)).all())
    linked_lines = {bl.id for _, bl in links}
    for link, bl in links:
        if link.status != LinkStatus.JUSTIFIED and bl.in_scope:
            alerts.append({"type": link.status, "bank_line_id": bl.id, "document_id": link.document_id,
                           "date": str(bl.op_date) if bl.op_date else None, "label": bl.label,
                           "amount": format_tnd(bl.amount_millimes), "reason": link.reason})
    if links:  # analysis produced links: an in-scope line left without a decision must not disappear
        for bl in db.execute(select(BankLine).where(BankLine.case_id == case.id, BankLine.in_scope.is_(True))
                             .order_by(BankLine.row_index)).scalars():
            if bl.id not in linked_lines:
                alerts.append({"type": LinkStatus.MISSING, "bank_line_id": bl.id, "document_id": None,
                               "date": str(bl.op_date) if bl.op_date else None, "label": bl.label,
                               "amount": format_tnd(bl.amount_millimes),
                               "reason": "Ligne non rapprochée (aucune décision enregistrée)"})
    for c in db.execute(select(CheckResult).where(
            CheckResult.case_id == case.id, CheckResult.revision == case.revision, CheckResult.ok.is_(False),
            CheckResult.bank_line_id.is_(None),
            CheckResult.code.in_({"INVOICE_DATE_IN_PERIOD", "DUPLICATE_NUMBER", "POSSIBLE_DUPLICATE",
                                  "RECTIFIES_UNKNOWN"}))).scalars():
        alerts.append({"type": "wrong_period" if c.code == "INVOICE_DATE_IN_PERIOD" else LinkStatus.REVIEW,
                       "code": c.code, "document_id": c.document_id, "reason": c.message})
    for d in db.execute(select(Document).where(Document.case_id == case.id,
                                               Document.status.in_([DocStatus.UNREADABLE, DocStatus.REJECTED]))).scalars():
        alerts.append({"type": "unreadable", "document_id": d.id, "name": d.original_name, "reason": d.status_reason})
    from app.dossiers.journal import journal_alerts  # local: journal imports checks
    alerts.extend(journal_alerts(db, case))
    return alerts


def counters(db: Session, case: Case) -> Counters:
    """Separate counters (a file count never hides an anomaly). Only in-scope lines, current revision."""
    c = Counters()
    c.bank_lines_in_scope = len(list(db.execute(select(BankLine.id).where(
        BankLine.case_id == case.id, BankLine.in_scope.is_(True))).scalars()))
    for status in db.execute(select(Link.status).join(BankLine, BankLine.id == Link.bank_line_id).where(
            Link.case_id == case.id, Link.revision == case.revision, BankLine.in_scope.is_(True))).scalars():
        if status in (LinkStatus.JUSTIFIED, LinkStatus.MISSING, LinkStatus.CONFLICT, LinkStatus.REVIEW):
            setattr(c, status, getattr(c, status) + 1)
    docs = list(db.execute(select(Document.status).where(Document.case_id == case.id)).scalars())
    c.documents_received = len(docs)
    c.documents_active = sum(1 for s in docs if s == DocStatus.ACTIVE)
    # journal kept SEPARATE: it never changes the "paiement justifié" counters above
    from app.dossiers.journal import journal_counts  # local: journal imports checks
    c.journal_lines, c.journal_open = journal_counts(db, case)
    return c


def totals(db: Session, case: Case) -> Totals:
    """Sums over retained invoices justified at the current revision (one version, counted once)."""
    t = Totals()
    for _link, _bl, doc in retained_links(db, case):
        fm = field_map(db, case, doc.id)
        t.total_ht += _m(fm, "total_ht") or 0
        t.total_vat += _m(fm, "vat_amount") or 0
        t.total_ttc += _m(fm, "total_ttc") or 0
        t.total_stamp += _m(fm, "stamp_duty") or 0
        t.total_payable += payable_of(fm) or 0
    t.display = {k: format_tnd(getattr(t, k)) for k in ("total_ht", "total_vat", "total_ttc", "total_stamp",
                                                         "total_payable")}
    return t


# ---- 8. Priority (F10) ----------------------------------------------------------------------------
DEFAULT_DUE_DAY = 28   # monthly tax return: the 28th of the month after the period (used only when no due date)
STATUS_TEXT = {"waiting_validation": "attend votre validation", "manual_review": "revue manuelle demandée",
               "analyzing": "analyse en cours", "waiting_documents": "en attente du client", "done": "terminé"}


def default_due(period: str | None) -> date | None:
    """Deadline used for sorting when the case has none: the 28th of the month after the period."""
    per = parse_period(period)
    if per is None:
        return None
    y, m = per
    return date(y + (m == 12), 1 if m == 12 else m + 1, DEFAULT_DUE_DAY)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def prioritize(summaries: list[CaseSummary], today: date | None = None,
               client_replied: set[int] | None = None) -> list[CaseSummary]:
    """F10: open cases by due date (earliest first, overdue first), then oldest; closed cases last. Stable.
    Every case gets a readable reason: « échéance le 10/12 (dans 5 j) · 1 écart à traiter · réponse client
    reçue · attend votre validation · reçu le 05/12 18:31 ». `client_replied` = ids of cases where the client
    sent documents after the last message (computed by service.list_cases)."""
    today = today or date.today()
    replied = client_replied or set()
    far = date.max

    def created(s: CaseSummary) -> datetime:
        return s.created_at.replace(tzinfo=None)

    def due(s: CaseSummary) -> date | None:
        return s.due_date or default_due(s.period)

    ranked = sorted(summaries, key=lambda s: (s.status == "done", due(s) or far, created(s), s.id))
    for i, s in enumerate(ranked, start=1):
        s.priority_rank = i
        parts = []
        d = due(s)
        if d is not None and s.status != "done":
            days = (d - today).days
            when = (f"en retard de {-days} j" if days < 0 else "aujourd'hui" if days == 0
                    else "demain" if days == 1 else f"dans {days} j")
            parts.append(f"échéance le {d:%d/%m} ({when})" + ("" if s.due_date else " — par défaut : déclaration du 28"))
        elif s.status != "done":
            parts.append("sans échéance")
        c = s.counters
        gaps = c.conflict + c.journal_open
        if gaps:
            parts.append(_plural(gaps, "écart à traiter", "écarts à traiter"))
        if c.missing:
            parts.append(_plural(c.missing, "pièce manquante", "pièces manquantes"))
        if c.review:
            parts.append(f"{c.review} à vérifier")
        if s.id in replied and s.status != "done":
            parts.append("réponse client reçue")
        if s.status in STATUS_TEXT:
            parts.append(STATUS_TEXT[s.status])
        age = (today - created(s).date()).days
        parts.append(f"reçu le {s.created_at:%d/%m %H:%M}" + (f" (il y a {age} j)" if age > 0 else ""))
        s.priority_reason = " · ".join(parts)
    return ranked
