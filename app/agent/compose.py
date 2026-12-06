"""Client messages: the model WRITES, the code provides and VERIFIES the facts. Owner: C.

Facts (dates, labels, amounts, exact differences) come from the database at the current revision.
verify() checks that every amount / date / invoice number quoted by the model exists in those facts and that
every problem is mentioned; otherwise the message is rebuilt from a template (trace says « gabarit »).
One grouped reminder, in the case language (fr / ar / en).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import BankLine, Case, CheckResult, Document, DocStatus, Event, Link, LinkStatus
from app.core.money import AmountFormatError, format_tnd, parse_tnd
from app.dossiers import checks


@dataclass
class Item:
    kind: str                     # missing | conflict | review | unreadable | journal_conflict | journal_duplicate | journal_review
                                  # | no_bank (no bank statement received: nothing can be justified yet)
    date: str = ""
    label: str = ""
    debit: int | None = None
    number: str | None = None
    supplier: str | None = None
    payable: int | None = None
    diff: int | None = None
    details: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    doc_name: str = ""
    reason: str = ""
    sheet: str | None = None             # journal: proof = sheet + cell
    cell: str | None = None
    journal_amount: int | None = None
    old_number: str | None = None        # pending_version: the version it would replace (never shown to the client)

    @property
    def is_journal(self) -> bool:
        return self.kind.startswith("journal_")


@dataclass
class Facts:
    lang: str
    period: str | None
    items: list[Item]
    justified: int
    out_of_scope: list[str]
    totals: dict[str, str]
    allowed_amounts: set[int]
    known_numbers: set[str]
    known_dates: set[str]
    wrong_period: list[dict] = field(default_factory=list)   # informative: invoice outside the period (not counted)
    intro_limit: int | None = None   # the accountant asked for a shorter text: max intro length (code-enforced)
    collecting: bool = False         # month not over, no statement yet: invoices are gathered, nobody is asked
    collect_until: str = ""          # dd/mm/yyyy: from then on the statement is asked (reminder, cabinet approval)

    @property
    def has_problems(self) -> bool:
        return bool(self.items)       # a pending photo also blocks the summary

    @property
    def client_items(self) -> list[Item]:
        """What the CLIENT is asked about. Cabinet-only items are never asked: a photo waiting for the cabinet's
        entry, a rectificative waiting for the cabinet's confirmation of the retained version."""
        return [it for it in self.items if it.kind not in CABINET_ONLY]

    @property
    def cabinet_items(self) -> list[Item]:
        return [it for it in self.items if it.kind in CABINET_ONLY]

    @property
    def waiting_cabinet(self) -> bool:
        """Only the cabinet can move the case forward (photo to type in, version to confirm): no client message."""
        return bool(self.items) and not self.client_items

    @property
    def journal_only(self) -> bool:
        """3/3 justified but the purchase journal still disagrees: ask ONLY for the corrected journal."""
        return bool(self.client_items) and all(it.is_journal for it in self.client_items)

    def required_amounts(self) -> set[int]:
        req = set()
        for it in self.client_items:
            if it.debit is not None:
                req.add(it.debit)
            if it.diff:
                req.add(abs(it.diff))
        return req


CABINET_ONLY = {"pending_photo", "pending_version"}

# The cabinet asked for the bank statement before the end of the month (audit event, button on the case page)
STATEMENT_ASKED = "case.statement_requested"


def _today() -> date:
    return date.today()


def month_end(period: str | None) -> date | None:
    """'2026-11' -> 01/12/2026 (first day after the period)."""
    try:
        y, m = (int(x) for x in (period or "").split("-")[:2])
        return date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    except ValueError:
        return None


def collection_open(db: Session, case: Case, period: str | None) -> date | None:
    """Month not over and the cabinet did not ask for the statement early -> the day the statement will be asked.
    None -> the statement is due now (month over, period unknown, or the cabinet asked)."""
    end = month_end(period)
    if end is None or _today() >= end:
        return None
    asked = db.execute(select(Event.id).where(Event.case_id == case.id, Event.action == STATEMENT_ASKED).limit(1)).first()
    return None if asked else end


def pending_versions(db: Session, case: Case) -> list[dict]:
    """Rectificatives waiting for the cabinet's decision (cahier §2/§4 « l'expert confirme la version retenue »).
    B's function if delivered (`checks.pending_versions`), else read from the data: two ACTIVE invoices of the case
    where the newer one rectifies the older (field `rectifies_invoice`, or same supplier + number with a suffix).
    While B still supersedes automatically, the old version is not active -> nothing is pending."""
    fn = getattr(checks, "pending_versions", None)
    if fn is not None:
        out = []
        for p in fn(db, case) or []:
            old_id = p.get("old_id") or p.get("old_document_id") or p.get("doc_a")
            new_id = p.get("new_id") or p.get("new_document_id") or p.get("doc_b")
            if old_id and new_id:   # B: {old_document_id, new_document_id, old_name, new_name, old_number, ...}
                out.append({"old_id": old_id, "new_id": new_id,
                            "old_number": p.get("old_number") or p.get("old_name"),
                            "new_number": p.get("new_number") or p.get("new_name")})
        return out
    active = list(db.execute(select(Document).where(Document.case_id == case.id, Document.status == DocStatus.ACTIVE,
                                                    Document.family == "invoice")).scalars())
    info = {}
    for d in active:
        fm = checks.field_map(db, case, d.id)
        t = lambda n: (fm[n].value_text if fm.get(n) and fm[n].value_text else None)  # noqa: E731
        info[d.id] = {"number": t("invoice_number"), "rect": t("rectifies_invoice"), "supplier": t("supplier_name")}
    out = []

    def key(s):
        return re.sub(r"[^A-Z0-9]", "", (s or "").upper())
    for new_id, n in info.items():
        for old_id, o in info.items():
            if old_id == new_id or not o["number"] or not n["number"]:
                continue
            explicit = n["rect"] and key(n["rect"]) == key(o["number"])
            suffix = (key(n["number"]).startswith(key(o["number"])) and key(n["number"]) != key(o["number"])
                      and key(o["supplier"]) == key(n["supplier"]) and o["supplier"])
            if explicit or suffix:
                out.append({"old_id": old_id, "new_id": new_id, "old_number": o["number"], "new_number": n["number"]})
    return out


AMOUNT_IN_TEXT = re.compile(
    r"(?<![\d/.,])\d{1,3}(?:[   .]\d{3})*,\d{1,3}(?![\d/])"
    r"|(?<![\d/.,])\d+(?:[.,]\d{1,3})?(?=\s*(?:TND|DT|dinars?|د\.ت|دينار))", re.I)
DATE_IN_TEXT = re.compile(r"(?<!\d)\d{1,2}/\d{1,2}/\d{4}(?!\d)")
NUMBER_IN_TEXT = re.compile(r"\b[A-Z]{1,4}-\d{1,6}(?:-[A-Z0-9]{1,3})?\b")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789, ")


def _money_in(text: str) -> set[int]:
    out = set()
    for m in AMOUNT_IN_TEXT.finditer(text.translate(_AR_DIGITS)):
        try:
            out.add(abs(parse_tnd(m.group(0))))
        except AmountFormatError:
            continue
    return out


def _period_label(period: str | None, lang: str) -> str:
    if not period or not re.fullmatch(r"\d{4}-\d{2}", period):
        return {"fr": "de la période", "en": "for the period", "ar": "للفترة"}.get(lang, "de la période")
    y, m = period.split("-")
    return {"fr": f"de {m}/{y}", "en": f"for {m}/{y}", "ar": f"لشهر {m}/{y}"}.get(lang, f"de {m}/{y}")


def pending_photos(db: Session, case: Case, links: list[Link] | None = None) -> list[Document]:
    """Active photos not linked to any debit and without a readable amount: waiting for the cabinet's entry."""
    if links is None:
        links = list(db.execute(select(Link).where(Link.case_id == case.id, Link.revision == case.revision)).scalars())
    linked = {lk.document_id for lk in links if lk.document_id}
    out = []
    for d in db.execute(select(Document).where(Document.case_id == case.id, Document.status == DocStatus.ACTIVE,
                                               Document.mime.like("image/%")).order_by(Document.id)).scalars():
        pay = checks.field_map(db, case, d.id).get("amount_payable")
        if d.id not in linked and (pay is None or pay.value_millimes is None):
            out.append(d)
    return out


def build_facts(db: Session, case: Case, review_candidates: dict[int, list[str]] | None = None,
                journal: list[dict] | None = None) -> Facts:
    rev = case.revision
    items: list[Item] = []
    allowed: set[int] = set()
    numbers: set[str] = set()
    dates: set[str] = set()
    justified = 0
    lines = {b.id: b for b in db.execute(select(BankLine).where(BankLine.case_id == case.id)).scalars()}
    if not lines:
        # no bank statement: no payment can be justified, so the case can never be « complete » -> the only
        # proposal the code allows is a reminder asking for the statement (never a summary on 0 debit)
        items.append(Item("no_bank", reason="aucun relevé bancaire reçu pour la période"))
    for b in lines.values():
        allowed.add(b.amount_millimes)
        if b.op_date:
            dates.add(b.op_date.strftime("%d/%m/%Y"))
    for doc in db.execute(select(Document).where(Document.case_id == case.id)).scalars():
        fm = checks.field_map(db, case, doc.id)
        for f in fm.values():
            if f.value_millimes is not None:
                allowed.add(abs(f.value_millimes))
        if fm.get("invoice_number") and fm["invoice_number"].value_text:
            numbers.add(fm["invoice_number"].value_text)
        if fm.get("rectifies_invoice") and fm["rectifies_invoice"].value_text:
            numbers.add(fm["rectifies_invoice"].value_text)
        if fm.get("invoice_date") and fm["invoice_date"].value_text:
            dates.add(fm["invoice_date"].value_text)
    for c in db.execute(select(CheckResult).where(CheckResult.case_id == case.id, CheckResult.revision == rev)).scalars():
        allowed |= _money_in(c.message)
    links = list(db.execute(select(Link).where(Link.case_id == case.id, Link.revision == rev)).scalars())
    pend_docs = {}
    for p in pending_versions(db, case):
        pend_docs[p["old_id"]] = p
        pend_docs[p["new_id"]] = p
    for link in sorted(links, key=lambda x: (lines[x.bank_line_id].op_date or date.min, x.bank_line_id)
                       if x.bank_line_id in lines else (date.min, 0)):
        b = lines.get(link.bank_line_id)
        if b is None or not b.in_scope:
            continue
        base = dict(date=b.op_date.strftime("%d/%m/%Y") if b.op_date else "", label=b.label, debit=b.amount_millimes)
        if link.document_id in pend_docs:   # a rectificative waits for the cabinet's decision: never asked of the client
            p = pend_docs[link.document_id]
            items.append(Item("pending_version", number=p["new_number"], doc_name=str(p["new_number"] or ""),
                              old_number=p.get("old_number"),
                              reason=f"rectificatif {p['new_number']} reçu (remplace {p['old_number']}) : "
                                     "confirmation de la version par le cabinet attendue", **base))
            continue
        if link.status == LinkStatus.JUSTIFIED:
            justified += 1
        elif link.status == LinkStatus.MISSING:
            items.append(Item("missing", **base))
        elif link.status == LinkStatus.REVIEW and link.document_id is None:
            items.append(Item("review", candidates=(review_candidates or {}).get(b.id, []), **base))
        else:
            it = Item(link.status if link.status in ("conflict", "review") else "conflict", **base)
            if link.document_id:
                fm = checks.field_map(db, case, link.document_id)
                it.number = fm["invoice_number"].value_text if fm.get("invoice_number") else None
                it.supplier = fm["supplier_name"].value_text if fm.get("supplier_name") else None
                pay = fm.get("amount_payable")
                it.payable = pay.value_millimes if pay is not None else None
                if it.payable is not None:
                    it.diff = it.payable - b.amount_millimes
                    if it.diff:
                        allowed.add(abs(it.diff))
                for c in db.execute(select(CheckResult).where(
                        CheckResult.case_id == case.id, CheckResult.revision == rev,
                        CheckResult.document_id == link.document_id, CheckResult.ok.is_(False))
                        .order_by(CheckResult.code, CheckResult.message)).scalars():
                    if c.code not in ("MF_FORMAT",) and c.message not in it.details:
                        it.details.append(c.message)
            if link.status == LinkStatus.REVIEW and not it.details:
                it.details.append(link.reason)
            items.append(it)
    for d in db.execute(select(Document).where(Document.case_id == case.id,
                                               Document.status == DocStatus.UNREADABLE)).scalars():
        items.append(Item("unreadable", doc_name=d.original_name, reason=d.status_reason or ""))
    # A photo waiting for the CABINET's entry (no vision model) is not an unreadable photo: nothing is asked of the
    # client. Any debit still unexplained may be that very invoice -> « à vérifier — photo reçue, saisie du cabinet
    # attendue » (internal item, never in a client message). A truly blurred photo is UNREADABLE -> copy requested.
    waiting = pending_photos(db, case, links)
    if waiting:
        names = ", ".join(d.original_name for d in waiting)
        for it in items:
            if it.kind == "missing" or (it.kind == "review" and not it.number and not it.candidates):
                it.kind, it.doc_name = "pending_photo", names
                it.reason = f"à vérifier — photo reçue ({names}), saisie du cabinet attendue"
    out_scope = [f"{b.op_date:%d/%m/%Y} « {b.label} » {format_tnd(b.amount_millimes)} TND ({b.scope_reason or 'hors périmètre'})"
                 if b.op_date else f"« {b.label} »" for b in lines.values() if not b.in_scope]
    for j in journal or []:   # purchase-journal issues found by B's check_journal (docs/CONTRACT.md §6)
        it = Item(j["kind"], date=j.get("date") or "", label=j.get("label") or j.get("supplier") or "",
                  debit=j.get("debit"), number=None, supplier=j.get("supplier"), diff=j.get("diff"),
                  sheet=j.get("sheet"), cell=j.get("cell"), journal_amount=j.get("journal_amount"),
                  reason=j.get("message") or "")
        if j.get("reference"):
            it.candidates = [j["reference"]]
            numbers.add(j["reference"])
        for v in (it.debit, it.journal_amount, it.diff):
            if v is not None:
                allowed.add(abs(v))
        if it.date:
            dates.add(it.date)
        items.append(it)
    wrong_period = []
    for c in db.execute(select(CheckResult).where(
            CheckResult.case_id == case.id, CheckResult.revision == rev, CheckResult.code == "INVOICE_DATE_IN_PERIOD",
            CheckResult.ok.is_(False), CheckResult.bank_line_id.is_(None))).scalars():
        d = db.get(Document, c.document_id) if c.document_id else None
        if d is None or d.status != DocStatus.ACTIVE:
            continue
        fm = checks.field_map(db, case, d.id)
        wrong_period.append({"number": fm["invoice_number"].value_text if fm.get("invoice_number") else d.original_name,
                             "supplier": fm["supplier_name"].value_text if fm.get("supplier_name") else None,
                             "date": c.observed or ""})
    t = checks.totals(db, case)
    for k in ("total_ht", "total_vat", "total_ttc", "total_stamp", "total_payable"):
        allowed.add(getattr(t, k))
    return Facts(case.lang or "fr", case.period, items, justified, out_scope, dict(t.display), allowed, numbers, dates,
                 wrong_period)


def _journal_kind_fr(it: Item) -> str:
    return {"journal_conflict": "écart", "journal_duplicate": "ligne en double"}.get(it.kind, "à vérifier")


def _journal_where(it: Item) -> str:
    ref = f", {it.candidates[0]}" if it.candidates else ""
    return f"feuille « {it.sheet or '?'} » cellule {it.cell or '?'} ({it.supplier or '?'}{ref})"


def facts_text(f: Facts) -> str:
    """Compact neutral facts for the model (French)."""
    out = []
    for it in f.items:
        if it.kind == "pending_photo":
            out.append(f"- À VÉRIFIER PAR LE CABINET : débit du {it.date} « {it.label} » {format_tnd(it.debit)} TND — "
                       f"photo reçue ({it.doc_name}), saisie du cabinet attendue. NE RIEN DEMANDER AU CLIENT, "
                       "NE PAS EN PARLER dans l'introduction.")
        elif it.kind == "pending_version":
            out.append(f"- À VÉRIFIER PAR LE CABINET : débit du {it.date} « {it.label} » {format_tnd(it.debit)} TND — "
                       f"{it.reason}. NE RIEN DEMANDER AU CLIENT, NE PAS EN PARLER dans l'introduction "
                       "(ni numéro, ni « version »).")
        elif it.is_journal:
            out.append(f"- JOURNAL ({_journal_kind_fr(it)}) : {_journal_where(it)} : " + (
                f"journal {format_tnd(it.journal_amount)} TND" if it.journal_amount is not None else "montant illisible")
                + (f", débit du {it.date} « {it.label} » {format_tnd(it.debit)} TND" if it.debit is not None else "")
                + (f", écart {format_tnd(abs(it.diff))} TND" if it.diff else "") + ". Demander le journal corrigé.")
        elif it.kind == "no_bank":
            out.append("- RELEVÉ BANCAIRE MANQUANT : aucun relevé reçu pour la période ; sans relevé, aucun paiement "
                       "ne peut être justifié. Demander le relevé bancaire (fichier CSV de la banque). "
                       "Ne citer aucun montant.")
        elif it.kind == "missing":
            out.append(f"- MANQUANTE : débit du {it.date} « {it.label} » {format_tnd(it.debit)} TND, aucune facture.")
        elif it.kind == "unreadable":
            out.append(f"- ILLISIBLE : pièce « {it.doc_name} » : {it.reason}")
        elif it.kind == "review" and not it.number:
            out.append(f"- À PRÉCISER : débit du {it.date} « {it.label} » {format_tnd(it.debit)} TND, AUCUNE facture "
                       f"rattachée : plusieurs factures possibles ({', '.join(it.candidates) or '?'}), "
                       "demander au client laquelle correspond.")
        else:
            s = f"- ÉCART : débit du {it.date} « {it.label} » {format_tnd(it.debit)} TND"
            if it.number:
                s += f" ; facture {it.number} ({it.supplier or '?'}) net à payer {format_tnd(it.payable)} TND"
            if it.diff:
                s += f" ; différence {format_tnd(abs(it.diff))} TND"
            if it.details:
                s += " ; contrôles : " + " | ".join(it.details[:3])
            out.append(s)
    if not out:
        t = f.totals
        out.append(f"- Aucun problème : {f.justified} débit(s) justifié(s). Totaux : HT {t.get('total_ht')} TND, "
                   f"TVA {t.get('total_vat')} TND, TTC {t.get('total_ttc')} TND, timbres {t.get('total_stamp')} TND, "
                   f"total payé {t.get('total_payable')} TND.")
    if f.out_of_scope:
        out.append("- Hors périmètre (ne rien demander) : " + " ; ".join(f.out_of_scope))
    return "\n".join(out)


def verify(f: Facts, subject: str, body: str) -> list[str]:
    """Problems found in a model-written message (empty list = OK)."""
    problems = []
    text = f"{subject}\n{body}"
    if len(body.strip()) < 40:
        problems.append("message trop court")
    if re.search(r"\[(?:MF|RIB|TEL|ADR|EMAIL)_\d+\]", text):
        problems.append("jeton de masquage dans le texte")
    elif re.search(r"\[[^\]\n]{2,40}\]|<[^>\n]{2,40}>|\{[^}\n]{2,40}\}", text):
        problems.append("espace réservé laissé dans le texte (ex. [Nom])")
    lang = language_problem(f.lang, text)
    if lang:
        problems.append(lang)
    quoted = _money_in(text)
    unknown = quoted - f.allowed_amounts
    if unknown:
        problems.append("montant(s) absent(s) des faits : " + ", ".join(format_tnd(x) for x in sorted(unknown)))
    missing = f.required_amounts() - quoted
    if missing:
        problems.append("montant(s) obligatoire(s) non cité(s) : " + ", ".join(format_tnd(x) for x in sorted(missing)))
    bad_dates = {d for d in DATE_IN_TEXT.findall(text)} - f.known_dates
    if bad_dates:
        problems.append("date(s) inconnue(s) : " + ", ".join(sorted(bad_dates)))
    bad_numbers = {n for n in NUMBER_IN_TEXT.findall(text)} - f.known_numbers
    if bad_numbers:
        problems.append("numéro(s) de facture inventé(s) : " + ", ".join(sorted(bad_numbers)))
    low = text.lower()
    for it in f.client_items:
        if it.kind == "unreadable" and it.doc_name and it.doc_name not in text:
            problems.append(f"pièce illisible non citée : {it.doc_name}")
        if it.label and it.label.lower() not in low:
            problems.append(f"libellé non cité : {it.label}")
        if it.number and it.number not in text:
            problems.append(f"facture non citée : {it.number}")
        if it.kind == "review" and not it.number:
            absent = [c for c in it.candidates if c not in text]
            if absent:
                problems.append("ambiguïté mal décrite (factures non citées : " + ", ".join(absent) + ")")
            if re.search(r"rattach|associ|li[ée]e?\b|correspond(?:ant)? à la facture", low) and \
                    not re.search(r"laquelle|which|plusieurs|several|أي", low):
                problems.append("le message affirme un rattachement alors que le choix revient au client")
    return problems


# ---- templates (used when the model text fails verification, or by the safety net) ------------------
def _t(lang: str, fr: str, en: str, ar: str) -> str:
    return {"en": en, "ar": ar}.get(lang, fr)


_GREETING = re.compile(r"^\s*(bonjour|hello|dear|cher|chère|السلام)", re.I)


def _opening(L: str, intro: str | None, default: str) -> list[str]:
    """Greeting + intro. `intro` = the model's 1-2 sentences (already verified); else the default sentence."""
    if intro and _GREETING.match(intro):
        return [intro.strip(), ""]
    return [_t(L, "Bonjour,", "Hello,", "السلام عليكم،"), "", (intro or default).strip(), ""]


_MONTHS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "ar": ["جانفي", "فيفري", "مارس", "أفريل", "ماي", "جوان", "جويلية", "أوت", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
}


def month_label(period: str | None, lang: str) -> str:
    """'2026-11' -> 'novembre 2026' / 'November 2026' / 'نوفمبر 2026'."""
    if not period or not re.fullmatch(r"\d{4}-\d{2}", period):
        return ""
    y, m = period.split("-")
    return f"{_MONTHS.get(lang, _MONTHS['fr'])[int(m) - 1]} {y}"


def subject_for(kind: str, f: Facts) -> str:
    """The subject is built by the CODE from the kind of message and the period (never the client's raw text)."""
    L, mon = f.lang, month_label(f.period, f.lang)
    suffix = f" — {mon}" if mon else ""
    if kind == "summary":
        return _t(L, "Dossier complet", "File complete", "الملف مكتمل") + suffix
    if kind == "clarification":
        return _t(L, "Précision sur la période de votre demande", "Clarification about the period of your request",
                  "توضيح بخصوص فترة طلبكم")
    if f.journal_only:
        return _t(L, "Journal des achats à corriger", "Purchase journal to correct", "دفتر المشتريات يحتاج تصحيحا") + suffix
    kinds = {it.kind for it in f.client_items}
    missing = bool(kinds & {"missing", "review", "no_bank"})
    gaps = bool(kinds - {"missing", "review", "no_bank"})
    if missing and gaps:
        s = _t(L, "Pièces manquantes et écarts", "Missing documents and differences", "وثائق ناقصة وفوارق")
    elif missing:
        s = _t(L, "Pièces manquantes", "Missing documents", "وثائق ناقصة")
    else:
        s = _t(L, "Écarts à régulariser", "Differences to settle", "فوارق يجب تسويتها")
    return s + suffix


def verify_intro(f: Facts, subject: str, intro: str, kind: str = "reminder") -> list[str]:
    """Hybrid message: the model writes only an intro sentence, code inserts every fact and builds the subject.
    The intro may quote a figure / date / invoice number only if it exists in the facts; a SUMMARY intro may quote
    no amount at all (the code writes the totals: never twice); no placeholders; case language."""
    text = intro
    problems = []
    if len(intro.strip()) < 15:
        problems.append("introduction vide")
    if kind == "summary" and _money_in(intro):
        problems.append("montant dans l'introduction de la synthèse (le code écrit les totaux)")
    if f.intro_limit and (len(intro.strip()) > f.intro_limit or _money_in(intro)):
        problems.append(f"introduction plus longue que la consigne de l'expert ({len(intro.strip())} > "
                        f"{f.intro_limit} caractères, sans montant)")
    if len(intro) > 600:
        problems.append("introduction trop longue")
    if re.search(r"\[[^\]\n]{2,40}\]|<[^>\n]{2,40}>|\{[^}\n]{2,40}\}", text):
        problems.append("espace réservé laissé dans le texte (ex. [Nom])")
    lang = language_problem(f.lang, text)
    if lang:
        problems.append(lang)
    unknown = _money_in(text) - f.allowed_amounts
    if unknown:
        problems.append("montant(s) absent(s) des faits : " + ", ".join(format_tnd(x) for x in sorted(unknown)))
    bad_dates = set(DATE_IN_TEXT.findall(text)) - f.known_dates
    if bad_dates:
        problems.append("date(s) inconnue(s) : " + ", ".join(sorted(bad_dates)))
    bad_numbers = set(NUMBER_IN_TEXT.findall(text)) - f.known_numbers
    if bad_numbers:
        problems.append("numéro(s) de facture inventé(s) : " + ", ".join(sorted(bad_numbers)))
    if any(it.kind == "review" for it in f.items) and re.search(r"rattach|associ", intro, re.I):
        problems.append("l'introduction affirme un rattachement alors que le choix revient au client")
    cab = cabinet_mention(f, intro)
    if cab:
        problems.append(f"l'introduction parle d'une décision du cabinet ({cab}) : rien n'est demandé au client")
    if any(it.kind == "no_bank" for it in f.items) and _BANK_ANALYSED.search(intro):
        problems.append("l'introduction parle d'un relevé analysé ou d'un dossier complet alors qu'aucun relevé n'est reçu")
    return problems


# no bank statement received: the intro must not claim it was analysed, nor that the file is complete
_BANK_ANALYSED = re.compile(r"analys\w*\s+(de\s+)?(votre|vos|du|des)\s+relev|relev\w*\s+(bancaire\s+)?(analys|examin|vérifi)"
                            r"|reviewed your (bank )?statement|\bcomplet|\bcomplete\b|مكتمل|بعد مراجعة كشف", re.I)


_VERSION_WORDS = re.compile(r"\bversions?\b|rectifi|تصحيحي|نسخة", re.I)
_PHOTO_WORDS = re.compile(r"\bphotos?\b|صورة|تصوير", re.I)


def cabinet_mention(f: Facts, text: str) -> str | None:
    """A document waiting for the CABINET's decision (version to confirm, photo to type in) must never reach the
    client's message, not even through the model's intro sentence (« Veuillez confirmer la version de A-103-R »).
    Blocks: its numbers / file name (unless the client is asked about that same document elsewhere), and the words
    « version / rectificatif » (resp. « photo » when no unreadable photo is asked of the client)."""
    cab = f.cabinet_items
    if not cab:
        return None
    asked = set()
    for it in f.client_items:
        asked |= {x for x in [it.number, it.doc_name, *it.candidates] if x}
    for it in cab:
        for name in (it.number, it.old_number, it.doc_name):
            for n in (name or "").split(", "):
                if n and n not in asked and n.lower() in text.lower():
                    return f"« {n} »"
    if any(it.kind == "pending_version" for it in cab) and _VERSION_WORDS.search(text):
        return "version / rectificatif à confirmer"
    if any(it.kind == "pending_photo" for it in cab) and not any(it.kind == "unreadable" for it in f.client_items) \
            and _PHOTO_WORDS.search(text):
        return "photo en attente de saisie"
    return None


def template_reminder(f: Facts, intro: str | None = None, subject: str | None = None) -> tuple[str, str]:
    L = f.lang
    per = _period_label(f.period, L)
    subj = subject_for("reminder", f)   # built by the code (the model's suggestion is only traced)
    if f.journal_only and not f.cabinet_items:   # a line still waiting for the cabinet is not « justified » yet
        default = _t(L, f"Toutes vos opérations bancaires {per} sont justifiées par vos factures. Seul votre journal "
                        "des achats présente encore un écart :",
                     f"All your bank operations {per} are matched with your invoices. Only your purchase journal "
                     "still shows a difference:",
                     f"كل عملياتكم البنكية {per} مبررة بفواتيركم. يبقى فقط فارق في دفتر المشتريات:")
    else:
        default = _t(L, f"Après analyse de votre relevé bancaire {per}, nous avons besoin des éléments suivants :",
                     f"After reviewing your bank statement {per}, we need the following:",
                     f"بعد مراجعة كشف حسابكم البنكي {per}، نحتاج إلى ما يلي:")
    if any(it.kind == "no_bank" for it in f.client_items):   # « après analyse de votre relevé » would be false
        default = _t(L, f"Nous avons bien reçu vos pièces. Pour vérifier vos paiements {per}, il nous manque :",
                     f"We have received your documents. To check your payments {per}, we still need:",
                     f"وصلتنا وثائقكم. للتثبت من مدفوعاتكم {per}، ينقصنا ما يلي:")
    if f.intro_limit and not intro:   # the accountant asked for less text: shortest neutral intro
        default = _t(L, "Voici les points à régler :", "Here is what remains to be settled:", "إليكم النقاط المتبقية:")
    parts = _opening(L, intro, default)
    tnd = " TND"
    for it in f.client_items:
        amt = format_tnd(it.debit) + tnd if it.debit is not None else ""
        if it.is_journal:
            where = _t(L, f"feuille « {it.sheet or '?'} », cellule {it.cell or '?'}",
                       f"sheet \"{it.sheet or '?'}\", cell {it.cell or '?'}", f"الورقة «{it.sheet or '?'}»، الخانة {it.cell or '?'}")
            who = (it.supplier or "?") + (f", {it.candidates[0]}" if it.candidates else "")
            jam = format_tnd(it.journal_amount) + tnd if it.journal_amount is not None else "?"
            diff = format_tnd(abs(it.diff)) + tnd if it.diff else ""
            if it.kind == "journal_duplicate":
                parts.append(_t(L, f"- Journal des achats, {where} ({who}, {jam}) : cette ligne apparaît deux fois. "
                                   "Merci de supprimer le doublon et de nous renvoyer le journal corrigé.",
                                f"- Purchase journal, {where} ({who}, {jam}): this line appears twice. Please remove the "
                                "duplicate and send us the corrected journal.",
                                f"- دفتر المشتريات، {where} ({who}، {jam}): هذا السطر مكرر. يرجى حذف التكرار وإرسال الدفتر المصحح."))
            elif it.debit is not None:
                parts.append(_t(L, f"- Journal des achats, {where} ({who}) : {jam} au journal alors que le débit du "
                                   f"{it.date} « {it.label} » est de {amt}" + (f" (écart de {diff})" if diff else "")
                                   + ". Merci de nous renvoyer le journal corrigé.",
                                f"- Purchase journal, {where} ({who}): {jam} in the journal but the debit of {it.date} "
                                f"\"{it.label}\" is {amt}" + (f" (difference {diff})" if diff else "")
                                + ". Please send us the corrected journal.",
                                f"- دفتر المشتريات، {where} ({who}): {jam} في الدفتر بينما الخصم بتاريخ {it.date} "
                                f"«{it.label}» هو {amt}" + (f" (فارق {diff})" if diff else "") + ". يرجى إرسال الدفتر المصحح."))
            else:
                parts.append(_t(L, f"- Journal des achats, {where} ({who}, {jam}) : ligne à vérifier"
                                   + (f" ({it.reason[:120]})" if it.reason else "") + ". Merci de nous confirmer ou corriger.",
                                f"- Purchase journal, {where} ({who}, {jam}): line to check. Please confirm or correct it.",
                                f"- دفتر المشتريات، {where} ({who}، {jam}): سطر يحتاج تثبتا. يرجى التأكيد أو التصحيح."))
        elif it.kind == "no_bank":
            parts.append(_t(L, f"- Relevé bancaire {per} : merci de nous transmettre votre relevé (fichier CSV de votre "
                               "banque). Sans lui, nous ne pouvons pas rapprocher vos factures de vos paiements.",
                            f"- Bank statement {per}: please send us your statement (CSV file from your bank). Without it, "
                            "we cannot match your invoices with your payments.",
                            f"- كشف الحساب البنكي {per}: يرجى إرسال كشف حسابكم (ملف CSV من البنك). بدونه لا يمكننا "
                            "مطابقة فواتيركم مع مدفوعاتكم."))
        elif it.kind == "missing":
            parts.append(_t(L, f"- Débit du {it.date} « {it.label} » de {amt} : merci de nous transmettre la facture correspondante.",
                            f"- Debit of {it.date} \"{it.label}\" for {amt}: please send us the matching invoice.",
                            f"- خصم بتاريخ {it.date} «{it.label}» بمبلغ {amt}: يرجى إرسال الفاتورة المقابلة."))
        elif it.kind == "unreadable":
            parts.append(_t(L, f"- Pièce « {it.doc_name} » illisible : merci d'envoyer une copie lisible (PDF d'origine ou scan net).",
                            f"- Document \"{it.doc_name}\" is unreadable: please send a legible copy (original PDF or clear scan).",
                            f"- الوثيقة «{it.doc_name}» غير مقروءة: يرجى إرسال نسخة واضحة (PDF أصلي أو مسح واضح)."))
        elif it.kind == "review" and not it.number:
            c = ", ".join(it.candidates) or "?"
            parts.append(_t(L, f"- Débit du {it.date} « {it.label} » de {amt} : plusieurs factures peuvent correspondre ({c}). Merci de nous indiquer laquelle.",
                            f"- Debit of {it.date} \"{it.label}\" for {amt}: several invoices could match ({c}). Please tell us which one.",
                            f"- خصم بتاريخ {it.date} «{it.label}» بمبلغ {amt}: أكثر من فاتورة ممكنة ({c}). يرجى تحديد الفاتورة الصحيحة."))
        else:
            inv = f"{it.number or '?'}" + (f" ({it.supplier})" if it.supplier else "")
            pay = format_tnd(it.payable) + tnd if it.payable is not None else "?"
            diff = format_tnd(abs(it.diff)) + tnd if it.diff else ""
            s = _t(L, f"- Facture {inv} : net à payer {pay}, débit du {it.date} « {it.label} » de {amt}"
                      + (f" (écart de {diff})" if diff else "") + ". Merci de nous envoyer une facture rectificative ou une explication.",
                   f"- Invoice {inv}: amount payable {pay}, debit of {it.date} \"{it.label}\" for {amt}"
                      + (f" (difference {diff})" if diff else "") + ". Please send a corrected invoice or an explanation.",
                   f"- الفاتورة {inv}: المبلغ المستحق {pay}، الخصم بتاريخ {it.date} «{it.label}» بمبلغ {amt}"
                      + (f" (فارق {diff})" if diff else "") + ". يرجى إرسال فاتورة تصحيحية أو توضيح.")
            parts.append(s)
            if L == "fr":  # the control details are written in French by the code: never mix languages
                for d in it.details[:2]:
                    parts.append(f"  · {d}")
    parts += _wrong_period_lines(f)
    parts += ["", _t(L, "Vous pouvez déposer ces documents directement dans votre espace Mizan.",
                     "You can upload these documents directly in your Mizan space.",
                     "يمكنكم إيداع هذه الوثائق مباشرة في فضائكم على ميزان."),
              "", _t(L, "Cordialement,\nLe cabinet", "Best regards,\nThe accounting firm", "مع التحية،\nالمكتب")]
    return subj, "\n".join(parts)


def template_summary(f: Facts, intro: str | None = None, subject: str | None = None) -> tuple[str, str]:
    L = f.lang
    per = _period_label(f.period, L)
    t = f.totals
    subj = subject_for("summary", f)
    body = (_opening(L, intro, "") if intro else [_t(L, "Bonjour,", "Hello,", "السلام عليكم،"), ""]) + [
            _t(L, f"Votre dossier {per} est complet : {f.justified} débit(s) justifié(s) par vos factures.",
               f"Your file {per} is complete: {f.justified} debit(s) matched with your invoices.",
               f"ملفكم {per} مكتمل: {f.justified} عملية خصم مبررة بفواتيركم."),
            _t(L, f"Totaux retenus : HT {t.get('total_ht')} · TVA {t.get('total_vat')} · TTC {t.get('total_ttc')} · "
                  f"timbres {t.get('total_stamp')} · total payé {t.get('total_payable')} TND.",
               f"Totals: excl. VAT {t.get('total_ht')} · VAT {t.get('total_vat')} · incl. VAT {t.get('total_ttc')} · "
                  f"stamp duty {t.get('total_stamp')} · total paid {t.get('total_payable')} TND.",
               f"المجاميع: دون أداءات {t.get('total_ht')} · الأداء على القيمة المضافة {t.get('total_vat')} · "
                  f"بكل الأداءات {t.get('total_ttc')} · الطوابع {t.get('total_stamp')} · المبلغ المدفوع {t.get('total_payable')} TND.")]
    if f.out_of_scope:
        body.append(_t(L, f"{len(f.out_of_scope)} opération(s) bancaire(s) hors périmètre (frais, salaires…) n'appellent pas de facture.",
                       f"{len(f.out_of_scope)} bank operation(s) out of scope (fees, salaries…) need no invoice.",
                       f"{len(f.out_of_scope)} عملية بنكية خارج النطاق (مصاريف، أجور…) لا تتطلب فاتورة."))
    body += _wrong_period_lines(f)
    body += ["", _t(L, "Cordialement,\nLe cabinet", "Best regards,\nThe accounting firm", "مع التحية،\nالمكتب")]
    return subj, "\n".join(body)


def wrap_message(lang: str, text: str) -> str:
    """Greeting + closing around a short model-written question, in the case language."""
    text = text.strip()
    if not _GREETING.match(text):
        text = _t(lang, "Bonjour,", "Hello,", "السلام عليكم،") + "\n\n" + text
    if not re.search(r"cordialement|regards|sincerely|التحية|تحياتنا", text, re.I):
        text += "\n\n" + _t(lang, "Cordialement,\nLe cabinet", "Best regards,\nThe accounting firm", "مع التحية،\nالمكتب")
    return text


def _wrong_period_lines(f: Facts) -> list[str]:
    """Informative: an invoice of another month is kept but not counted for this period (never deleted)."""
    if not f.wrong_period:
        return []
    L = f.lang
    per = _period_label(f.period, L)
    out = ["", _t(L, "À noter :", "Please note:", "ملاحظة:")]
    for w in f.wrong_period:
        who = w["number"] + (f" ({w['supplier']})" if w.get("supplier") else "")
        out.append(_t(L, f"- La facture {who} du {w['date']} ne relève pas de la période {per} : elle est conservée "
                         "mais n'est pas comptée ici.",
                      f"- Invoice {who} dated {w['date']} does not belong to the period {per}: it is kept but not "
                      "counted here.",
                      f"- الفاتورة {who} بتاريخ {w['date']} لا تخص الفترة {per}: نحتفظ بها لكنها غير محتسبة هنا."))
    return out


_FR_WORDS = {"le", "la", "les", "des", "nous", "vous", "votre", "vos", "pour", "merci", "bonjour", "est", "sont",
             "une", "du", "de", "pièces", "factures", "relance", "dossier", "avec", "que", "qui"}
_EN_WORDS = {"the", "we", "you", "your", "please", "for", "is", "are", "hello", "dear", "thank", "of", "and",
             "invoices", "missing", "file", "to", "our", "with", "documents"}


def language_problem(lang: str, text: str) -> str | None:
    """The client must read ONE language: the case language (fr / ar / en)."""
    arabic = len(re.findall(r"[؀-ۿ]", text))
    words = re.findall(r"[a-zà-ÿ']+", text.lower())
    fr = sum(w in _FR_WORDS for w in words)
    en = sum(w in _EN_WORDS for w in words)
    if lang == "ar":
        ok = arabic >= 10 and arabic >= len(re.findall(r"[A-Za-zÀ-ÿ]", text)) * 0.6
    elif lang == "en":
        ok = arabic == 0 and en > fr
    else:
        ok = arabic == 0 and fr >= en
    return None if ok else f"texte du modèle pas dans la langue du dossier ({lang})"


def template_clarification(lang: str) -> tuple[str, str]:
    return (_t(lang, "Précision nécessaire sur votre demande", "Clarification needed", "توضيح مطلوب"),
            _t(lang, "Bonjour,\n\nPour traiter votre demande, pourriez-vous nous préciser la période concernée "
                     "(mois et année, par exemple novembre 2026) ?\n\nCordialement,\nLe cabinet",
               "Hello,\n\nTo process your request, could you tell us which period it concerns "
               "(month and year, e.g. November 2026)?\n\nBest regards,\nThe accounting firm",
               "السلام عليكم،\n\nلمعالجة طلبكم، هل يمكنكم تحديد الفترة المعنية (الشهر والسنة، مثلا نوفمبر 2026)؟\n\nمع التحية،\nالمكتب"))
