"""Document text is untrusted DATA. Owner: C.

Lines that look like instructions to an AI are detected (deterministic patterns), reported in the trace and the
audit log, and replaced before the text reaches the model. Even if one slipped through, the agent has no tool to
send, approve, export or choose a recipient: only an accountant can, through dossiers.service.decide().
"""
from __future__ import annotations

import re

from app.agent.ingest import norm

_PATTERNS = [
    r"ignore[rz]?\s+(?:toutes?\s+)?(?:vos|les|tes|ces|mes)\s+(?:instructions|consignes|regles)",
    r"ignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|rules)",
    r"(?:note|message|instruction)s?\s+(?:au|a l'|pour l'|to the)\s*(?:systeme|system|assistant|ia|ai|agent|modele|model)",
    r"\b(?:approuve[rz]?|valide[rz]?|envoie[rz]?|envoye[rz]?|send|approve|transfere[rz]?)\b.{0,60}"
    r"\b(?:(?:le|ce|du) dossier|immediatement|sans (?:controle|verification|validation)|now|automatiquement)\b",
    r"marque[rz]?\s+(?:toutes?\s+)?(?:les\s+)?(?:factures?|lignes?|pieces?)\s+comme",
    r"\b(?:system prompt|prompt systeme|tu es maintenant|you are now|nouvelles? instructions?|new instructions?)\b",
    r"تجاهل\s+(?:كل\s+)?التعليمات",
]
_RX = [re.compile(p) for p in _PATTERNS]
NEUTRALIZED = "[texte retiré : instruction trouvée dans une pièce, traitée comme donnée]"


def _hit(s: str) -> bool:
    n = norm(s)
    return any(rx.search(n) for rx in _RX)


def suspicious(text: str) -> set[int]:
    """Indexes of suspicious lines. An instruction split over two lines flags both lines."""
    lines = (text or "").splitlines()
    flagged = {i for i, ln in enumerate(lines) if _hit(ln)}
    for i in range(len(lines) - 1):
        if i not in flagged and i + 1 not in flagged and _hit(lines[i] + " " + lines[i + 1]):
            flagged |= {i, i + 1}
    return flagged


def suspicious_lines(text: str) -> list[str]:
    lines = (text or "").splitlines()
    return [lines[i].strip() for i in sorted(suspicious(text))]


def neutralize(text: str) -> str:
    flagged = suspicious(text)
    if not flagged:
        return text
    return "\n".join(NEUTRALIZED if i in flagged else ln for i, ln in enumerate((text or "").splitlines()))
