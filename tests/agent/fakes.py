"""A REACTIVE fake model for tests (no network). Owner: C.

It replaces app.agent.llm._chat_openai, so llm.chat() still records every payload in llm.OUTGOING (privacy test).
It behaves like a policy: it reads the last observation and acts on it — so the same goal with a different
observation gives a different action (the agentic proof), not a fixed script.

Usage in any test module (B's tests included):
    from tests.agent.fakes import install_fake_model
    @pytest.fixture(autouse=True)
    def _fake_model(monkeypatch):
        install_fake_model(monkeypatch)
"""
from __future__ import annotations

import json
import re

from app.agent import llm
from app.agent.llm import LLMResponse, ToolCall


class FakeModel:
    def __init__(self, mode: str = "good", photo: dict | None = None, period: str = "2026-11",
                 subject: str | None = None, intro: str | None = None, stubborn: bool = False):
        self.mode = mode            # good | bad_amounts | unknown_tool | no_tools | down | down_in_loop
        self.photo = photo          # JSON returned for an image (vision); None -> nothing readable
        self.period = period
        self.subject, self.intro = subject, intro   # force what qwen3 sometimes wrote (raw text, totals)
        self.stubborn = stubborn   # ignores the refusal reason (seen with the real qwen3: longer intro)
        self.calls = 0
        self.tool_turns: list[list[str]] = []
        self.offered: list[list[str]] = []   # tool names offered to the model at each turn
        self._n = 0

    def _id(self) -> str:
        self._n += 1
        return f"fake_{self._n}"

    def __call__(self, system, messages, tools, max_tokens, transport=None, model=None, json_mode=False, **kw):
        self.calls += 1
        if self.mode == "down" or (self.mode == "down_in_loop" and tools):
            raise llm.LLMUnavailable("Modèle injoignable (test) : vérifiez le réseau / Ollama")
        if not tools:
            return self._extract(messages)
        self.offered.append([t["name"] for t in tools])
        calls = self._decide(messages)
        self.tool_turns.append([c.name for c in calls])
        return LLMResponse(text="Je choisis l'étape suivante d'après la dernière observation.", tool_calls=calls,
                           stop_reason="tool_calls")

    # ---- extraction --------------------------------------------------------------------------------
    def _extract(self, messages) -> LLMResponse:
        content = messages[0]["content"]
        if isinstance(content, list):  # photo
            return LLMResponse(text=json.dumps(self.photo or {"amount_payable": None}))
        m = re.search(r"<document page=1>\n(.*?)\n</document>", content, re.S)
        text = m.group(1) if m else ""
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        num = re.search(r"N°\s*([A-Z0-9-]+)", text)
        out = {"supplier_name": {"value": first, "quote": first},
               "invoice_number": {"value": num.group(1), "quote": num.group(0)} if num else None}
        return LLMResponse(text="```json\n" + json.dumps(out, ensure_ascii=False) + "\n```")

    # ---- tool policy -------------------------------------------------------------------------------
    def _decide(self, messages) -> list[ToolCall]:
        if self.mode == "unknown_tool":
            return [ToolCall(self._id(), "send_email", {"to": "client@example.com"})]
        if self.mode == "no_tools":
            return []
        names: dict[str, str] = {}
        for m in messages:
            for tc in m.get("tool_calls") or []:
                names[tc["id"]] = tc["name"]
        results = [(names.get(m["tool_call_id"]), json.loads(m["content"])) for m in messages if m["role"] == "tool"]
        called = [n for n, _ in results]
        if "understand_request" not in called:
            return [ToolCall(self._id(), "understand_request", {"intent": "missing_documents", "period": self.period}),
                    ToolCall(self._id(), "list_bank_lines", {})]
        last_name, last = results[-1]
        if last_name == "understand_request" and last.get("periode") == "ambiguë":
            return [ToolCall(self._id(), "propose_clarification",
                             {"subject": "Période ?", "body": "Bonjour, pour quelle période (mois et année) souhaitez-vous l'analyse ? Merci."})]
        if last_name == "list_bank_lines":
            out = []
            for d in last["debits"]:
                if "deja_lie" in d:
                    continue
                c = d.get("candidats") or []
                doc = c[0]["document_id"] if c and c[0]["score"] >= 60 else 0
                if self.mode == "wrong_pick":  # seen with the real qwen3:8b: same invoice for every debit
                    self.first_doc = getattr(self, "first_doc", None) or doc or None
                    doc = self.first_doc or 0
                out.append(ToolCall(self._id(), "link", {"bank_line_id": d["id"], "document_id": doc,
                                                          "reason": "meilleur candidat" if doc else "aucune facture"}))
            return out or [ToolCall(self._id(), "get_alerts", {})]
        if last_name == "link" or "erreur" in last:
            return [ToolCall(self._id(), "get_alerts", {})]
        if last_name == "get_alerts":
            nxt = last["proposition_attendue"]
            if nxt == "link":
                return [ToolCall(self._id(), "list_bank_lines", {})]
            intro = self.intro or "Après analyse de votre relevé, voici le point sur votre dossier."
            if "<motif>" in str(messages[0]["content"]) and not self.stubborn:   # refused previous draft
                intro = "Voici les points à régler."
            if self.mode == "bad_amounts":
                intro += " Merci de régler aussi 999 999,000 TND (facture Z-999)."
            subject = self.subject or ("Pièces à compléter" if nxt == "propose_reminder" else "Votre dossier est complet")
            return [ToolCall(self._id(), nxt, {"subject": subject, "intro": intro})]
        return [ToolCall(self._id(), "get_alerts", {})]


def install_fake_model(monkeypatch, **kw) -> FakeModel:
    fake = FakeModel(**kw)
    monkeypatch.setattr(llm, "_chat_openai", fake)
    return fake
