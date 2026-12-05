"""Check that the configured model answers (run on Saif's laptop before every merge and before the pitch).

    python scripts/check_llm.py

Reads .env (provider, base URL, model). Tests: plain answer, darija understanding, one tool call. Prints latency.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent.llm import LLMUnavailable, chat  # noqa: E402
from app.core.config import settings  # noqa: E402

TOOL = [{"name": "understand_request", "description": "Record the client's intent and the period (YYYY-MM).",
         "parameters": {"type": "object", "additionalProperties": False, "required": ["intent", "period"],
                        "properties": {"intent": {"type": "string", "enum": ["missing_documents", "vat", "other"]},
                                       "period": {"type": "string"}}}}]


def main() -> int:
    print(f"Provider: {settings.llm_provider} · endpoint: {settings.llm_base_url} · model: {settings.llm_model}")
    try:
        r = chat(system="Réponds en une phrase courte, en français.", messages=[{"role": "user", "content": "Dis bonjour."}])
        print(f"[1] réponse simple   {r.latency_s:5.1f}s  -> {r.text[:80]!r}")
        r = chat(system="Tu es l'assistant d'un cabinet comptable tunisien. Utilise l'outil understand_request.",
                 messages=[{"role": "user", "content": "3andi des virements fi novembre 2026, chnouma les factures elli ne9sin ?"}],
                 tools=TOOL)
        ok = bool(r.tool_calls) and r.tool_calls[0].name == "understand_request"
        print(f"[2] darija + outil   {r.latency_s:5.1f}s  -> {'OK ' + str(r.tool_calls[0].arguments) if ok else 'PAS D APPEL D OUTIL: ' + r.text[:80]}")
        return 0 if ok else 2
    except LLMUnavailable as e:
        print(f"ECHEC: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
