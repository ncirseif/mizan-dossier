# Requests from C (agent) — for Saif / B

## 1. URGENT (blocks a green suite after merge) — `tests/dossiers/test_flow.py` (owner B)
**Why:** the real agent replaced the stub. In tests the model is unreachable on purpose (`conftest.py` -> port 9),
so the agent correctly goes to *revue manuelle* with no proposal -> the 4 tests that expect a pending proposal fail.
**Exact change:** add at the top of `tests/dossiers/test_flow.py` (after the imports):
```python
import pytest
from tests.agent.fakes import install_fake_model


@pytest.fixture(autouse=True)
def _fake_model(monkeypatch):
    install_fake_model(monkeypatch)   # reactive fake model, no network (tests/agent/fakes.py)
```
Verified: with this fixture the 6 tests of `test_flow.py` pass against the real agent.
(Do NOT put it in `conftest.py` as autouse for every test: `tests/agent/test_llm_adapter.py` tests the real adapter.)

## 2. For B — `app/dossiers/checks.py` (nice to have, the agent already copes without it)
- The agent calls `checks.classify_scope(db, case)` and `checks.resolve_versions(db, case)` **if they exist**
  (`getattr`). Until then it uses a local keyword fallback for out-of-scope lines and skips versions (its candidate
  ranking already prefers the invoice whose amount matches and counts a photo + PDF of the same invoice once).
- Ambiguous match (two invoices with the exact amount and an equally plausible supplier, e.g. "VIR MED" vs M-1/M-2):
  the agent writes the `Link` itself with status `review` (contract allows the agent to write Link), document_id NULL,
  reason listing the candidates. If you prefer this in checks, add an optional param
  `check_link(..., ambiguous_candidates: list[int] | None = None)` and tell me.

## 3. For Saif — `.env` on the demo laptop
```
MIZAN_LLM_PROVIDER=ollama
MIZAN_LLM_BASE_URL=http://<IP of C's laptop on the hotspot>:11434/v1
MIZAN_MODEL=qwen3:8b
MIZAN_VISION_MODEL=            # empty = photos are not sent to a model (see below)
MIZAN_AGENT_TIMEOUT_S=180
```
Privacy rule in the agent: a photo cannot be masked (pixels), so it is sent only to a LOCAL Ollama vision model
(`MIZAN_VISION_MODEL=qwen2.5vl:7b`), never to a remote API unless `MIZAN_ALLOW_REMOTE_PHOTOS=1`.

## 4. Interface notes (no change needed)
- `app.agent.llm.chat()` gained two OPTIONAL params: `model=` (vision model) and `json_mode=` (OpenAI-compatible
  `response_format`). Existing calls are unchanged.
- New agent-only tool names that appear in `AgentStep.tool` (for D's trace page): `read_documents`,
  `security_alert`, `classify_scope`, `extract_invoice`, `resolve_versions`, `understand_request`,
  `list_bank_lines`, `list_documents`, `find_candidates`, `link`, `get_alerts`, `propose_reminder`,
  `propose_summary`, `propose_clarification`, `outil_refuse`, `reponse_sans_outil`, `complete_par_regle`.
  `output_summary` is a French sentence (with « modèle x s » latency); `rationale` = the model's sentence or the rule.
- New `CheckResult.code` written by the agent: `DOC_INSTRUCTIONS_IGNORED` (prompt injection found in a document).
