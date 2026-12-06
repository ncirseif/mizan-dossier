"""Local OCR for photos and scanned PDFs (A, integration in C's module, v2.4).

Runs on the cabinet's laptop (rapidocr + onnxruntime, models shipped with the package): the pixels never
leave the machine. The text it returns then follows exactly the PDF path: deterministic parser, masking of
identifiers (matricule, RIB, phone), quotes checked against this text, then the text model if a field is missing.

Rules:
- a piece of text read with low confidence is dropped, never "corrected": the field it carried stays unknown;
- too little text -> None, the photo goes back to the cabinet (manual entry) exactly as before;
- library missing -> None (same fallback), so the app still starts on a laptop without it;
- MIZAN_LOCAL_OCR=0 turns it off (demo-day switch): photos then go to the cabinet for manual entry.
"""
from __future__ import annotations

import io
import logging
import os
import re
import threading

log = logging.getLogger(__name__)

_GLUED_LABELS = [re.compile(p, re.I) for p in (
    r"\b(montant|total|net)\s*(hors)\s*(taxes?)",
    r"\b(droit)\s*(de)\s*(timbre)",
    r"\b(timbre)\s*(fiscal)",
    r"\b(montant|net|total|reste)\s*(à|a)\s*(payer|régler|regler)",
    r"\b(total|montant)\s*(HT|TTC|H\.T\.?|T\.T\.C\.?)\b",
)]

MIN_CONFIDENCE = 0.80     # below: the text is dropped (an uncertain digit must not become a value)
MIN_CHARS = 40            # less than this after filtering = nothing usable on the photo

_engine = None
_lock = threading.Lock()


def available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def _lines(items: list[tuple[list, str, float]]) -> list[str]:
    """OCR boxes -> reading-order lines: boxes whose vertical centres are close are on the same line,
    sorted left to right (a label and its amount end up on one line, as in the PDF text)."""
    boxes = []
    for box, text, conf in items:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        boxes.append(((min(ys) + max(ys)) / 2, max(ys) - min(ys), min(xs), text))
    boxes.sort(key=lambda b: (b[0], b[2]))
    lines: list[list] = []
    for b in boxes:
        if lines and abs(b[0] - lines[-1][0][0]) <= max(8.0, 0.6 * min(b[1], lines[-1][0][1])):
            lines[-1].append(b)
        else:
            lines.append([b])
    return [_respace(" ".join(b[3] for b in sorted(line, key=lambda b: b[2]))) for line in lines]


def _respace(line: str) -> str:
    """OCR often glues words: « PapierSahelDemo », « 239,000TND ». Only spaces are added (no character
    is changed), and the quotes are checked against this same text."""
    line = re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])", " ", line)
    for pat in _GLUED_LABELS:                     # usual invoice labels, words glued by the OCR
        line = pat.sub(lambda m: " ".join(g for g in m.groups() if g), line)
    return re.sub(r"(?<=\d)(?=(TND|DT)\b)", " ", line)


def read_text(image: bytes) -> tuple[str | None, dict]:
    """Photo bytes -> (text or None, stats for the trace). Never raises."""
    stats = {"kept": 0, "dropped": 0}
    if os.environ.get("MIZAN_LOCAL_OCR", "1") == "0":
        stats["error"] = "disabled"
        return None, stats
    try:
        from PIL import Image
        import numpy as np
        with Image.open(io.BytesIO(image)) as im:
            arr = np.array(im.convert("RGB"))
        with _lock:                                   # one OCR at a time (CPU-bound, engine not thread-safe)
            result, _ = _get_engine()(arr)
    except Exception as e:                            # library missing, bad image...
        log.warning("OCR local indisponible : %s", type(e).__name__)
        stats["error"] = type(e).__name__
        return None, stats
    kept = []
    for box, text, conf in result or []:
        if float(conf) >= MIN_CONFIDENCE and text.strip():
            kept.append((box, text.strip(), float(conf)))
        else:
            stats["dropped"] += 1
    stats["kept"] = len(kept)
    text = "\n".join(_lines(kept))
    if len(text.replace(" ", "")) < MIN_CHARS:
        return None, stats
    return text, stats
