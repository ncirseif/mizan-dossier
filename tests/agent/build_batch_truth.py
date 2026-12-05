"""Build tests/agent/batch_truth.json for demo/batch/ (25 bank lines + 24 PDF). Owner: C.

    python tests/agent/build_batch_truth.py

The truth is built from the FILES, independently of the agent's matching: for each bank line, the invoice whose
printed « net à payer » equals the debit (read by the deterministic parser), then checked by eye. The 3 scenario
lines are set by hand from the cahier: ATLAS justified (A-101), SAHEL missing (no A-102 in the batch), CAP conflict
(A-103 says 696,000, debit 596,000). The bank fee line, if any, is out of scope.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.agent.extract import parse_invoice  # noqa: E402
from app.agent.ingest import parse_bank_csv, pdf_pages  # noqa: E402

BATCH = ROOT / "demo" / "batch"
HAND = {"PRLV SAHEL PAP": ("missing", None), "VIR CAP SERVICES": ("conflict", "Facture_A-103_Cap.pdf")}


def main() -> None:
    rows, _ = parse_bank_csv((BATCH / "releve_bancaire_novembre_25_lignes.csv").read_bytes())
    inv = {}
    for f in sorted(BATCH.glob("*.pdf")):
        p = parse_invoice(pdf_pages(f.read_bytes()))
        inv[f.name] = {"number": p["invoice_number"].value_text, "supplier": p["supplier_name"].value_text,
                       "payable": p["amount_payable"].value_millimes}
    truth, used = [], set()
    for r in rows:
        if r["label"] in HAND:
            status, name = HAND[r["label"]]
        else:
            same = [n for n, i in inv.items() if i["payable"] == r["amount_millimes"] and n not in used]
            if len(same) != 1:
                raise SystemExit(f"line {r['row_index']} {r['label']}: {len(same)} invoices with this amount")
            status, name = "justified", same[0]
        if name:
            used.add(name)
        truth.append({"row": r["row_index"], "label": r["label"], "amount": r["amount_millimes"],
                      "invoice": name, "number": inv[name]["number"] if name else None,
                      "supplier": inv[name]["supplier"] if name else None, "status": status})
    unused = sorted(set(inv) - used)
    out = {"lines": truth, "unused_invoices": unused,
           "expected": {s: sum(1 for t in truth if t["status"] == s) for s in ("justified", "missing", "conflict")}}
    (Path(__file__).parent / "batch_truth.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out["expected"]), "unused:", unused)
    for t in truth:
        print(f"{t['row']:>3} {t['label']:<28} {t['amount']:>9} -> {t['number'] or '—':<8} {t['supplier'] or '':<26} {t['status']}")


if __name__ == "__main__":
    main()
