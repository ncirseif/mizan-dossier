"""Realistic review data for UI tests and screen work (owner: D).

The agent (module C) may still be a stub: this builds what a finished analysis leaves in the database
(bank lines, extracted fields with quotes, links decided by app.dossiers.checks, agent steps, a proposal),
from the real fixtures in demo/. Stage 1 = départ (A-103 en écart, A-102 manquante, reminder pending).
Stage 2 = after the client's reply (A-102 + A-103-R rectificative, reminder stale, summary pending).
Never used by the app itself.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.models import AgentStep, BankLine, Case, CaseStatus, ExtractedField, ProposalKind, User
from app.dossiers import checks, service

DEMO = Path(__file__).resolve().parents[2] / "demo"

INVOICES = {
    "A-101": {"file": "01-depart/Facture_A-101_Atlas.pdf", "supplier": "Atelier Atlas Démo", "date": "04/11/2026",
              "ht": (1000000, "Total HT 1 000,000 TND"), "vat": (190000, "TVA 19 % 190,000 TND"),
              "ttc": (1190000, "Total TTC 1 190,000 TND"), "stamp": (1000, "Timbre fiscal 1,000 TND"),
              "pay": (1191000, "Net à payer 1 191,000 TND")},
    "A-103": {"file": "01-depart/Facture_A-103_Cap.pdf", "supplier": "Services Cap Démo", "date": "19/11/2026",
              "ht": (500000, "Base HT 500,000 TND"), "vat": (95000, "TVA due 19% 95,000 TND"),
              "ttc": (695000, "TTC hors timbre 695,000 TND"), "stamp": (1000, "Timbre 1,000 TND"),
              "pay": (696000, "TOTAL A REGLER 696,000 TND")},
    "A-102": {"file": "02-reponse/Facture_A-102_Sahel.pdf", "supplier": "Papier Sahel Démo", "date": "10/11/2026",
              "ht": (200000, "Montant hors taxes 200,000 TND"), "vat": (38000, "T.V.A. (19%) 38,000 TND"),
              "ttc": (238000, "Montant TTC 238,000 TND"), "stamp": (1000, "Droit de timbre 1,000 TND"),
              "pay": (239000, "Montant à payer 239,000 TND")},
    "A-103-R": {"file": "02-reponse/Facture_A-103-R_Cap_rectificative.pdf", "supplier": "Services Cap Démo",
                "date": "26/11/2026", "ht": (500000, "Base HT 500,000 TND"), "vat": (95000, "TVA due 19% 95,000 TND"),
                "ttc": (595000, "TTC hors timbre 595,000 TND"), "stamp": (1000, "Timbre 1,000 TND"),
                "pay": (596000, "TOTAL A REGLER 596,000 TND"), "rectifies": "A-103"},
}
BANK = [(date(2026, 11, 6), "VIR ATLAS ATEL", 1191000, True, None),
        (date(2026, 11, 13), "PRLV SAHEL PAP", 239000, True, None),
        (date(2026, 11, 23), "VIR CAP SERVICES", 596000, True, None),
        (date(2026, 11, 30), "FRAIS TENUE DE COMPTE", 15000, False, "frais bancaires")]


def _upload(db: Session, user: User, case: Case, rel: str):
    p = DEMO / rel
    return service.add_document(db, user, case, p.name, p.read_bytes())


def _fields(db: Session, case: Case, doc_id: int, num: str) -> None:
    inv = INVOICES[num]
    rows = [("supplier_name", inv["supplier"], None, inv["supplier"]),
            ("invoice_number", num, None, f"N° {num}"),
            ("invoice_date", inv["date"], None, f"Date : {inv['date']}"),
            ("vat_rate", "19", None, inv["vat"][1])]
    for name, key in (("total_ht", "ht"), ("vat_amount", "vat"), ("total_ttc", "ttc"),
                      ("stamp_duty", "stamp"), ("amount_payable", "pay")):
        m, quote = inv[key]
        rows.append((name, None, m, quote))
    if inv.get("rectifies"):
        rows.append(("rectifies_invoice", inv["rectifies"], None, f"annule et remplace la facture {inv['rectifies']}"))
    for name, text, millimes, quote in rows:
        db.add(ExtractedField(case_id=case.id, document_id=doc_id, name=name, raw_value=quote.split(" ")[-2]
                              if millimes is not None else text, value_text=text, value_millimes=millimes, page=1,
                              quote=quote, quality="confirmed", source="llm", revision=case.revision))
    db.flush()


def _step(db: Session, case: Case, n: int, tool: str, inp: dict, out: str, why: str | None = None) -> None:
    db.add(AgentStep(case_id=case.id, revision=case.revision, step_no=n, tool=tool, input_json=json.dumps(inp),
                     output_summary=out, rationale=why))


def build_demo_case(db: Session, client_user: User, stage: int = 1) -> Case:
    case = service.create_case(db, client_user, "Voici mes paiements fournisseurs de novembre, "
                                                 "quelles pièces manquent ?", "2026-11")
    csv = _upload(db, client_user, case, "01-depart/releve_bancaire_novembre.csv")
    a101 = _upload(db, client_user, case, INVOICES["A-101"]["file"])
    a103 = _upload(db, client_user, case, INVOICES["A-103"]["file"])
    db.refresh(case)
    lines = []
    for i, (d, label, amount, scope, why) in enumerate(BANK, start=1):
        bl = BankLine(case_id=case.id, document_id=csv.id, row_index=i, op_date=d, label=label,
                      amount_millimes=amount, in_scope=scope, scope_reason=why)
        db.add(bl)
        lines.append(bl)
    db.flush()
    _fields(db, case, a101.id, "A-101")
    _fields(db, case, a103.id, "A-103")
    _analysis(db, case, lines, {0: a101.id, 1: None, 2: a103.id}, docs=[a101.id, a103.id])
    p = service.create_proposal(db, case, ProposalKind.REMINDER, "Pièces manquantes — novembre 2026",
                                "Bonjour,\n\nPour clôturer novembre, il nous manque :\n"
                                "- la facture du débit du 13/11/2026 « PRLV SAHEL PAP » de 239,000 TND ;\n"
                                "- une facture corrigée pour le débit du 23/11/2026 « VIR CAP SERVICES » : "
                                "la facture A-103 indique 696,000 TND, le débit est de 596,000 TND "
                                "(écart 100,000 TND).\n\nCordialement,\nVotre cabinet", revision=case.revision)
    case.status = CaseStatus.WAITING_VALIDATION
    db.commit()
    if stage == 1:
        return case

    a102 = _upload(db, client_user, case, INVOICES["A-102"]["file"])
    a103r = _upload(db, client_user, case, INVOICES["A-103-R"]["file"])
    db.refresh(case)
    _fields(db, case, a102.id, "A-102")
    _fields(db, case, a103r.id, "A-103-R")
    db.commit()
    # since v1.8 the cabinet decides which version is kept (B's real function: A-103 -> superseded, revision +1)
    expert = db.query(User).filter(User.role == "accountant").first()
    service.confirm_version(db, expert, case, a103r.id, "Rectificatif vérifié")
    db.refresh(case)
    _analysis(db, case, lines, {0: a101.id, 1: a102.id, 2: a103r.id}, docs=[a102.id, a103r.id])
    service.create_proposal(db, case, ProposalKind.SUMMARY, "Novembre 2026 : dossier complet",
                            "Bonjour,\n\nLes 3 paiements fournisseurs de novembre sont justifiés. "
                            "Total payé : 2 026,000 TND.\n\nCordialement,\nVotre cabinet", revision=case.revision)
    case.status = CaseStatus.WAITING_VALIDATION
    db.commit()
    return case


def _analysis(db: Session, case: Case, lines: list[BankLine], links: dict[int, int | None], docs: list[int]) -> None:
    n = 1
    _step(db, case, n, "understand_request", {"intent": "missing_documents", "period": "2026-11"},
          "Intention : pièces manquantes · période novembre 2026", "Le client demande quelles pièces manquent.")
    n += 1
    _step(db, case, n, "list_bank_lines", {}, "3 débits fournisseurs + 1 frais bancaire hors périmètre",
          "Je pars des débits bancaires.")
    for d in docs:
        n += 1
        _step(db, case, n, "extract_invoice", {"document_id": d}, "Champs lus avec citations ; contrôles calculés",
              "Lire la facture pour la rapprocher.")
    for i, doc_id in links.items():
        n += 1
        lk = checks.check_link(db, case, lines[i].id, doc_id)
        _step(db, case, n, "link", {"bank_line_id": lines[i].id, "document_id": doc_id},
              f"Statut décidé par le code : {lk.status}", "Meilleur candidat (fournisseur + montant).")
    n += 1
    _step(db, case, n, "get_alerts", {}, "Alertes ouvertes : " + str(sum(
        1 for a in checks.case_alerts(db, case))), "Vérifier ce qui reste ouvert avant de proposer.")
    n += 1
    _step(db, case, n, "propose_summary" if links.get(1) else "propose_reminder", {},
          "Proposition créée, en attente du comptable", "Une seule relance groupée.")
    db.flush()
