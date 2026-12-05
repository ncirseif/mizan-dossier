"""LLM adapter: the ONLY file that talks to a language model. Owner: C.

Providers (MIZAN_LLM_PROVIDER in .env):
  - "ollama"    (default) local model served by Ollama — on this laptop or on C's laptop over the team hotspot.
                Uses Ollama's OpenAI-compatible endpoint: MIZAN_LLM_BASE_URL=http://<ip>:11434/v1
  - "openai_compat"  any OpenAI-compatible API (Gemini free tier, Groq...): base URL + MIZAN_LLM_API_KEY
  - "anthropic" Claude API (ANTHROPIC_API_KEY), if the team gets credits

The agent code (loop.py) uses ONE neutral format, whatever the provider:
  tools:    [{"name": str, "description": str, "parameters": <JSON schema object>}]
  messages: {"role": "user", "content": str | [{"type":"text","text":...},
                                               {"type":"image","media_type":"image/jpeg","data_b64":...}]}
            {"role": "assistant", "content": str | None, "tool_calls": [{"id","name","arguments": dict}]}
            {"role": "tool", "tool_call_id": str, "content": str}
  result:   LLMResponse(text, tool_calls=[ToolCall(id, name, arguments: dict)], stop_reason, latency_s)

Every outgoing payload is recorded in OUTGOING (shown on /cabinet/sent-data) — the privacy proof.
If the model is unreachable -> LLMUnavailable: the case goes to "revue manuelle", nothing is lost.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings

log = logging.getLogger("mizan.llm")

OUTGOING: deque[dict[str, Any]] = deque(maxlen=20)
_THINK = re.compile(r"<think>.*?</think>", re.S)


class LLMUnavailable(Exception):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = ""
    latency_s: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0


# Cost measurement: model calls and tokens per case (Ollama/OpenAI `usage`, Anthropic `usage`). In memory only.
USAGE: dict[int | None, dict[str, float]] = {}
_USAGE_LOCK = threading.Lock()


def usage_of(case_id: int | None) -> dict[str, float]:
    with _USAGE_LOCK:
        return dict(USAGE.get(case_id, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0}))


def _count(case_id: int | None, res: "LLMResponse") -> None:
    with _USAGE_LOCK:
        u = USAGE.setdefault(case_id, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0})
        u["calls"] += 1
        u["prompt_tokens"] += res.prompt_tokens
        u["completion_tokens"] += res.completion_tokens
        u["seconds"] += res.latency_s


def record_payload(case_id: int | None, payload: dict[str, Any]) -> None:
    def strip_images(o):
        if isinstance(o, dict):
            return {k: ("<image base64 omise>" if k in ("data_b64", "url") and isinstance(v, str) and len(v) > 200
                        else strip_images(v)) for k, v in o.items()}
        if isinstance(o, list):
            return [strip_images(x) for x in o]
        return o
    OUTGOING.append({"ts": time.strftime("%H:%M:%S"), "case_id": case_id, "provider": settings.llm_provider,
                     "endpoint": endpoint_label(), "payload": strip_images(json.loads(json.dumps(payload, default=str)))})


def endpoint_label() -> str:
    if settings.llm_provider == "anthropic":
        return "api.anthropic.com"
    return settings.llm_base_url


# ---- OpenAI-compatible (Ollama, Gemini, Groq...) --------------------------------------------
def _to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        role = m["role"]
        if role == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        elif role == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"id": tc["id"], "type": "function",
                                      "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"], ensure_ascii=False)}}
                                     for tc in m["tool_calls"]]
            out.append(msg)
        else:
            c = m["content"]
            if isinstance(c, list):
                parts = []
                for p in c:
                    if p["type"] == "text":
                        parts.append({"type": "text", "text": p["text"]})
                    elif p["type"] == "image":
                        parts.append({"type": "image_url",
                                      "image_url": {"url": f"data:{p['media_type']};base64,{p['data_b64']}"}})
                c = parts
            out.append({"role": "user", "content": c})
    return out


def _parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        return {"_invalid_json": str(raw)[:500]}


def _chat_openai(system, messages, tools, max_tokens, transport=None, model=None, json_mode=False,
                 json_schema=None) -> LLMResponse:
    body: dict[str, Any] = {"model": model or settings.llm_model, "messages": _to_openai_messages(system, messages),
                            "temperature": 0, "max_tokens": max_tokens}
    if json_mode and not tools:
        if json_schema and settings.llm_provider == "ollama":
            # structured output: the grammar forces exactly the requested keys (short and always valid)
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "extraction", "schema": json_schema}}
        else:
            body["response_format"] = {"type": "json_object"}
    if settings.llm_provider == "ollama":
        # qwen3 "thinks" in hidden tokens by default and Ollama ignores "/no_think" on /v1: this really disables
        # it (measured on an RTX 4050: 8.4 s -> 3.8 s for a short answer). The agent does not need it.
        body["reasoning_effort"] = "none"
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["parameters"]}} for t in tools]
        body["tool_choice"] = "auto"
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    try:
        # short connect timeout: a sleeping/absent model laptop on the hotspot -> manual review in seconds, not minutes
        with httpx.Client(timeout=httpx.Timeout(settings.agent_timeout_s, connect=5.0), transport=transport) as client:
            r = client.post(url, json=body, headers=headers)
    except (httpx.ConnectError, httpx.ConnectTimeout) as e:
        raise LLMUnavailable(f"Modèle injoignable ({endpoint_label()}) : vérifiez le réseau / Ollama") from e
    except httpx.TimeoutException as e:
        raise LLMUnavailable("Le modèle met trop de temps à répondre : revue manuelle") from e
    if r.status_code == 404:
        raise LLMUnavailable(f"Modèle « {model or settings.llm_model} » introuvable sur {endpoint_label()} (ollama pull ?)")
    if r.status_code in (401, 403):
        raise LLMUnavailable("Clé API refusée : revue manuelle")
    if r.status_code == 429:
        raise LLMUnavailable("Limite de requêtes atteinte : réessayez dans un instant")
    if r.status_code >= 400:
        raise LLMUnavailable(f"Service IA en erreur ({r.status_code}) : revue manuelle")
    data = r.json()
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    calls = [ToolCall(id=tc.get("id") or f"call_{i}", name=(tc.get("function") or {}).get("name", ""),
                      arguments=_parse_args((tc.get("function") or {}).get("arguments")))
             for i, tc in enumerate(msg.get("tool_calls") or [])]
    text = _THINK.sub("", msg.get("content") or "").strip()
    usage = data.get("usage") or {}
    if usage.get("prompt_tokens"):
        log.info("llm tokens prompt=%s completion=%s", usage.get("prompt_tokens"), usage.get("completion_tokens"))
    return LLMResponse(text=text, tool_calls=calls, stop_reason=choice.get("finish_reason") or "",
                       prompt_tokens=int(usage.get("prompt_tokens") or 0),
                       completion_tokens=int(usage.get("completion_tokens") or 0))


# ---- Anthropic (optional) -----------------------------------------------------------------
def _chat_anthropic(system, messages, tools, max_tokens, model=None) -> LLMResponse:
    import anthropic

    if not settings.anthropic_api_key:
        raise LLMUnavailable("Aucune clé ANTHROPIC_API_KEY : revue manuelle")
    conv: list[dict] = []
    for m in messages:
        if m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if conv and conv[-1]["role"] == "user" and isinstance(conv[-1]["content"], list) \
                    and conv[-1]["content"] and conv[-1]["content"][0].get("type") == "tool_result":
                conv[-1]["content"].append(block)  # all results of one turn in ONE user message
            else:
                conv.append({"role": "user", "content": [block]})
        elif m["role"] == "assistant":
            blocks = [{"type": "text", "text": m["content"]}] if m.get("content") else []
            blocks += [{"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["arguments"]}
                       for tc in m.get("tool_calls") or []]
            conv.append({"role": "assistant", "content": blocks})
        else:
            c = m["content"]
            if isinstance(c, list):
                c = [{"type": "text", "text": p["text"]} if p["type"] == "text" else
                     {"type": "image", "source": {"type": "base64", "media_type": p["media_type"], "data": p["data_b64"]}}
                     for p in c]
            conv.append({"role": "user", "content": c})
    a_tools = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools or []]
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=60.0, max_retries=2)
    try:
        resp = client.beta.messages.create(
            model=model or settings.llm_model, max_tokens=max_tokens, system=system, messages=conv, tools=a_tools,
            output_config={"effort": settings.llm_effort},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.AuthenticationError as e:
        raise LLMUnavailable("Clé API refusée : revue manuelle") from e
    except anthropic.RateLimitError as e:
        raise LLMUnavailable("Limite de requêtes atteinte : réessayez dans un instant") from e
    except anthropic.APIStatusError as e:
        raise LLMUnavailable(f"Service IA en erreur ({e.status_code}) : revue manuelle") from e
    except anthropic.APIConnectionError as e:
        raise LLMUnavailable("Service IA injoignable (réseau) : revue manuelle") from e
    if resp.stop_reason == "refusal":
        raise LLMUnavailable("Le modèle a refusé la requête : revue manuelle")
    text = "".join(b.text for b in resp.content if b.type == "text")
    calls = [ToolCall(id=b.id, name=b.name, arguments=dict(b.input)) for b in resp.content if b.type == "tool_use"]
    u = getattr(resp, "usage", None)
    return LLMResponse(text=text, tool_calls=calls, stop_reason=resp.stop_reason or "",
                       prompt_tokens=int(getattr(u, "input_tokens", 0) or 0),
                       completion_tokens=int(getattr(u, "output_tokens", 0) or 0))


# ---- Public entry point -------------------------------------------------------------------
def chat(*, system: str, messages: list[dict], tools: list[dict] | None = None,
         case_id: int | None = None, max_tokens: int = 4000, transport=None,
         model: str | None = None, json_mode: bool = False, json_schema: dict | None = None) -> LLMResponse:
    """One model call in the neutral format (see module docstring). Raises LLMUnavailable.

    model: override (e.g. the vision model); json_mode: ask for a bare JSON object (OpenAI-compatible only)."""
    record_payload(case_id, {"model": model or settings.llm_model, "system": system, "messages": messages,
                             "tools": [t["name"] for t in tools or []]})
    t0 = time.monotonic()
    if settings.llm_provider == "anthropic":
        res = _chat_anthropic(system, messages, tools, max_tokens, model=model)
    else:
        res = _chat_openai(system, messages, tools, max_tokens, transport=transport, model=model,
                           json_mode=json_mode, json_schema=json_schema)
    res.latency_s = round(time.monotonic() - t0, 2)
    _count(case_id, res)
    log.info("llm %s %s %.1fs tools=%s", settings.llm_provider, model or settings.llm_model, res.latency_s,
             [c.name for c in res.tool_calls])
    return res
