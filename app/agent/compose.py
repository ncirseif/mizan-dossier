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

from app.core.models import BankLine, Case, CheckResult, Document, DocStatus, Link, LinkStatus
from app.core.money import AmountFormatError, format_tnd, parse_tnd
from app.dossiers import checks


@dataclass
class Item:
    kind: str                     # missing | conflict | review | unreadable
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

    @property
    def has_problems(self) -> bool:
        return bool(self.items)

    def required_amounts(self) -> set[int]:
        req = set()
        for it in self.items:
            if it.debit is not None:
                req.add(it.debit)
            if it.diff:
                req.add(abs(it.diff))
        return req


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


def build_facts(db: Session, case: Case, review_candidates: dict[int, list[str]] | None = None) -> Facts:
    rev = case.revision
    items: list[Item] = []
    allowed: set[int] = set()
    numbers: set[str] = set()
    dates: set[str] = set()
    justified = 0
    lines = {b.id: b for b in db.execute(select(BankLine).where(BankLine.case_id == case.id)).scalars()}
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
    for link in sorted(links, key=lambda x: (lines[x.bank_line_id].op_date or date.min, x.bank_line_id)
                       if x.bank_line_id in lines else (date.min, 0)):
        b = lines.get(link.bank_line_id)
        if b is None or not b.in_scope:
            continue
        base = dict(date=b.op_date.strftime("%d/%m/%Y") if b.op_date else "", label=b.label, debit=b.amount_millimes)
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
                        CheckResult.document_id == link.document_id, CheckResult.ok.is_(False))).scalars():
                    if c.code not in ("MF_FORMAT",) and c.message not in it.details:
                        it.details.append(c.message)
            if link.status == LinkStatus.REVIEW and not it.details:
                it.details.append(link.reason)
            items.append(it)
    for d in db.execute(select(Document).where(Document.case_id == case.id,
                                               Document.status == DocStatus.UNREADABLE)).scalars():
        items.append(Item("unreadable", doc_name=d.original_name, reason=d.status_reason or ""))
    # A photo nobody could read (no local vision model): if a debit is still unexplained, the client must know
    # that the photo they sent was not usable -> ask for a readable copy. If every debit is justified, ignore it.
    if any(it.kind in ("missing", "review") for it in items):
        linked = {lk.document_id for lk in links if lk.document_id}
        for d in db.execute(select(Document).where(Document.case_id == case.id, Document.status == DocStatus.ACTIVE,
                                                   Document.mime.like("image/%"))).scalars():
            pay = checks.field_map(db, case, d.id).get("amount_payable")
            if d.id not in linked and (pay is None or pay.value_millimes is None):
                items.append(Item("unreadable", doc_name=d.original_name,
                                  reason="Photo reçue mais non exploitable automatiquement : merci d'envoyer le PDF "
                                         "d'origine ou un scan net."))
    out_scope = [f"{b.op_date:%d/%m/%Y} « {b.label} » {format_tnd(b.amount_millimes)} TND ({b.scope_reason or 'hors périmètre'})"
                 if b.op_date else f"« {b.label} »" for b in lines.values() if not b.in_scope]
    t = checks.totals(db, case)
    for k in ("total_ht", "total_vat", "total_ttc", "total_stamp", "total_payable"):
        allowed.add(getattr(t, k))
    return Facts(case.lang or "fr", case.period, items, justified, out_scope, dict(t.display), allowed, numbers, dates)


def facts_text(f: Facts) -> str:
    """Compact neutral facts for the model (French)."""
    out = []
    for it in f.items:
        if it.kind == "missing":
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
    for it in f.items:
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


def verify_intro(f: Facts, subject: str, intro: str) -> list[str]:
    """Hybrid message: the model writes only subject + intro, code inserts every fact. The intro may quote a
    figure / date / invoice number only if it exists in the facts, and must not contain placeholders."""
    text = f"{subject}\n{intro}"
    problems = []
    if not subject.strip() or len(intro.strip()) < 15:
        problems.append("objet ou introduction vide")
    if len(intro) > 600:
        problems.append("introduction trop longue")
    if re.search(r"\[[^\]\n]{2,40}\]|<[^>\n]{2,40}>|\{[^}\n]{2,40}\}", text):
        problems.append("espace réservé laissé dans le texte (ex. [Nom])")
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
    return problems


def template_reminder(f: Facts, intro: str | None = None, subject: str | None = None) -> tuple[str, str]:
    L = f.lang
    per = _period_label(f.period, L)
    subj = subject or _t(L, f"Pièces à compléter {per}", f"Documents needed {per}", f"وثائق ناقصة {per}")
    parts = _opening(L, intro, _t(L, f"Après analyse de votre relevé bancaire {per}, nous avons besoin des éléments suivants :",
                                  f"After reviewing your bank statement {per}, we need the following:",
                                  f"بعد مراجعة كشف حسابكم البنكي {per}، نحتاج إلى ما يلي:"))
    tnd = " TND"
    for it in f.items:
        amt = format_tnd(it.debit) + tnd if it.debit is not None else ""
        if it.kind == "missing":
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
            for d in it.details[:2]:
                parts.append(f"  · {d}")
    parts += ["", _t(L, "Vous pouvez déposer ces documents directement dans votre espace Mizan.",
                     "You can upload these documents directly in your Mizan space.",
                     "يمكنكم إيداع هذه الوثائق مباشرة في فضائكم على ميزان."),
              "", _t(L, "Cordialement,\nLe cabinet", "Best regards,\nThe accounting firm", "مع التحية،\nالمكتب")]
    return subj, "\n".join(parts)


def template_summary(f: Facts, intro: str | None = None, subject: str | None = None) -> tuple[str, str]:
    L = f.lang
    per = _period_label(f.period, L)
    t = f.totals
    subj = subject or _t(L, f"Votre dossier {per} est complet", f"Your file {per} is complete", f"ملفكم {per} مكتمل")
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
    body += ["", _t(L, "Cordialement,\nLe cabinet", "Best regards,\nThe accounting firm", "مع التحية،\nالمكتب")]
    return subj, "\n".join(body)


def template_clarification(lang: str) -> tuple[str, str]:
    return (_t(lang, "Précision nécessaire sur votre demande", "Clarification needed", "توضيح مطلوب"),
            _t(lang, "Bonjour,\n\nPour traiter votre demande, pourriez-vous nous préciser la période concernée "
                     "(mois et année, par exemple novembre 2026) ?\n\nCordialement,\nLe cabinet",
               "Hello,\n\nTo process your request, could you tell us which period it concerns "
               "(month and year, e.g. November 2026)?\n\nBest regards,\nThe accounting firm",
               "السلام عليكم،\n\nلمعالجة طلبكم، هل يمكنكم تحديد الفترة المعنية (الشهر والسنة، مثلا نوفمبر 2026)؟\n\nمع التحية،\nالمكتب"))
