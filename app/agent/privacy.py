"""Masking BEFORE anything reaches the model. Owner: C.

Every string sent to the model (system prompt, client request, bank labels, document text, tool results) goes
through ONE choke point: `safe_chat()`. Identifiers are replaced by tokens ([MF_1], [RIB_1], [TEL_1], [ADR_1],
[EMAIL_1]); the token -> value table stays in memory, on this machine, for the duration of one analysis.
Readable fictitious trade names are kept (the model needs them to match "PRLV SAHEL PAP" with "Papier Sahel").

The matricule fiscal is still CONTROLLED: it is read by the local deterministic parser (extract.py), never by
the model. Photos cannot be masked (pixels): see extract.photo_allowed().
"""
from __future__ import annotations

import re
import threading

from app.agent import llm

_SEP = r"\s*[/.\-]?\s*"
# Order matters: long bank identifiers first, so their digits are not eaten by the phone pattern.
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    # IBAN (TN59 1234 ...) and other countries
    ("RIB", re.compile(r"\b[A-Z]{2}\d{2}(?:[  ]?[A-Z0-9]{2,4}){4,8}\b")),
    # Tunisian RIB: 20 digits, possibly grouped
    ("RIB", re.compile(r"(?<![\d,.])\d{2}[  ]?\d{3}[  ]?(?:\d[  ]?){13}\d{2}(?![\d,])")),
    # Matricule fiscal: 7 digits + control letter + VAT code + category + 3 digits (separators optional)
    ("MF", re.compile(r"\b\d{7}" + _SEP + r"[A-Za-z]" + _SEP + r"[A-Za-z]" + _SEP + r"[A-Za-z]" + _SEP + r"\d{3}\b")),
    ("MF", re.compile(r"\b\d{7}" + _SEP + r"[A-Za-z]" + _SEP + r"[A-Za-z]" + _SEP + r"\d{3}\b")),
    ("MF", re.compile(r"\b\d{7}[A-Z]\b")),
    # Phones: +216 / 00216 prefix, or a label (Tél, GSM, Fax...) followed by digits, or 8-digit grouped numbers
    ("TEL", re.compile(r"(?:\+|\b00)\s?216[\s.\-]?\d{2}[\s.\-]?\d{3}[\s.\-]?\d{3}\b")),
    ("TEL", re.compile(r"(?i)(?<=\b(?:t[ée]l|gsm|fax)[.:\s])\s*:?\s*\+?\d[\d\s.\-]{6,14}\d")),
    ("TEL", re.compile(r"(?<![\d,.])[2-9]\d[ .]\d{3}[ .]\d{3}(?![\d,])")),
    # Addresses: "Adresse : ..." up to a separator, or street words
    ("ADR", re.compile(r"(?i)(?<=\badresse)\s*:?\s*[^\n·—|;,]{3,80}")),
    ("ADR", re.compile(r"(?i)\b(?:rue|avenue|av\.|boulevard|bd|route|impasse|cit[ée]|r[ée]sidence|lotissement)"
                       r"\s+[^\n·—|;,]{2,60}")),
]


class Masker:
    """Replace identifiers by stable tokens; keep the mapping in memory only. Thread-safe."""

    def __init__(self) -> None:
        self.forward: dict[str, str] = {}
        self.reverse: dict[str, str] = {}
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()

    def _token(self, kind: str, value: str) -> str:
        with self._lock:
            key = value.strip()
            if key in self.forward:
                return self.forward[key]
            self._counts[kind] = self._counts.get(kind, 0) + 1
            tok = f"[{kind}_{self._counts[kind]}]"
            self.forward[key] = tok
            self.reverse[tok] = key
            return tok

    def mask(self, text: str | None) -> str:
        if not text:
            return text or ""
        out = text
        for kind, pat in PATTERNS:
            def repl(m: re.Match, kind=kind) -> str:
                raw = m.group(0)
                lead = raw[: len(raw) - len(raw.lstrip())]
                return lead + self._token(kind, raw)
            out = pat.sub(repl, out)
        return out

    def unmask(self, text):
        if not isinstance(text, str) or "[" not in text:
            return text
        for tok, val in self.reverse.items():
            text = text.replace(tok, val)
        return text

    def unmask_obj(self, obj):
        if isinstance(obj, str):
            return self.unmask(obj)
        if isinstance(obj, dict):
            return {k: self.unmask_obj(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.unmask_obj(v) for v in obj]
        return obj

    def mask_messages(self, messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            m2 = dict(m)
            c = m.get("content")
            if isinstance(c, str):
                m2["content"] = self.mask(c)
            elif isinstance(c, list):
                m2["content"] = [dict(p, text=self.mask(p["text"])) if p.get("type") == "text" else p for p in c]
            if m.get("tool_calls"):
                m2["tool_calls"] = [dict(tc, arguments=_mask_obj(self, tc.get("arguments") or {}))
                                    for tc in m["tool_calls"]]
            out.append(m2)
        return out


def _mask_obj(masker: Masker, obj):
    if isinstance(obj, str):
        return masker.mask(obj)
    if isinstance(obj, dict):
        return {k: _mask_obj(masker, v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask_obj(masker, v) for v in obj]
    return obj


def safe_chat(masker: Masker, *, system: str, messages: list[dict], tools: list[dict] | None = None,
              case_id: int | None = None, **kw) -> llm.LLMResponse:
    """THE only way the agent calls the model: mask everything going out, unmask what comes back."""
    res = llm.chat(system=masker.mask(system), messages=masker.mask_messages(messages), tools=tools,
                   case_id=case_id, **kw)
    res.text = masker.unmask(res.text)
    for tc in res.tool_calls:
        tc.arguments = masker.unmask_obj(tc.arguments)
    return res
