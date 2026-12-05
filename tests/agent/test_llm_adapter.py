"""The LLM adapter speaks the neutral format and handles a dead model (owner: C — baseline by A). No network."""
from __future__ import annotations

import json

import httpx
import pytest

from app.agent import llm


def test_openai_compat_tool_call_is_parsed():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {
            "content": "<think>raisonnement</think>", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "list_bank_lines", "arguments": "{}"}}]}}]})

    res = llm.chat(system="s", messages=[
        {"role": "user", "content": "bonjour"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c0", "name": "x", "arguments": {"a": 1}}]},
        {"role": "tool", "tool_call_id": "c0", "content": "ok"},
    ], tools=[{"name": "list_bank_lines", "description": "d", "parameters": {"type": "object", "properties": {}}}],
        transport=httpx.MockTransport(handler))
    assert res.tool_calls[0].name == "list_bank_lines" and res.tool_calls[0].arguments == {}
    assert res.text == ""  # <think> stripped
    assert seen["body"]["messages"][0]["role"] == "system"
    assert seen["body"]["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"a": 1}'
    assert llm.OUTGOING[-1]["payload"]["tools"] == ["list_bank_lines"]


def test_dead_model_raises_llm_unavailable():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(llm.LLMUnavailable):
        llm.chat(system="s", messages=[{"role": "user", "content": "x"}], transport=httpx.MockTransport(handler))
