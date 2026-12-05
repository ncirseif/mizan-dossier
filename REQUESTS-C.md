# C (agent) — results and requests · v1.6 + C (5 Dec 2026, 23:00 delivery)

## 1. The 3 defects of the 21:30 full test — fixed (one pytest each: `tests/agent/test_agent_defects_2130.py`)
1. **Photo « à vérifier » ≠ photo illisible.** A photo waiting for the cabinet's entry (no vision model) is never
   asked again of the client: unexplained debits become link `review` « À vérifier — photo reçue (…), saisie du
   cabinet attendue (aucune demande au client) ». Other problems (CAP gap) are still sent. If nothing else needs the
   client: **no proposal**, case → manual review with reason « À vérifier par le cabinet : photo reçue (…),
   saisissez ses champs puis relancez l'analyse » (trace step `attente_cabinet`). « Copie lisible » only for a truly
   blurred photo (`Photo_illisible.jpg` → `unreadable`).
2. **Subject built by the code** from kind + period, in the case language (the model's suggestion is only traced):
   « Pièces manquantes et écarts — novembre 2026 », « Écarts à régulariser — … », « Journal des achats à corriger —
   … », « Dossier complet — … » (en: « Missing documents and differences — November 2026 »; ar: « وثائق ناقصة وفوارق —
   نوفمبر 2026 »). Never the client's raw text.
3. **Summary**: an intro containing any amount is rejected (`verify_intro`, kind=summary) → the totals appear once,
   written by the code.

## 2. Robustness with the real model (qwen3:8b on C's laptop, 127.0.0.1:11434) — measured 22:20
| Trial | Result |
|---|---|
| Ollama killed **during** an analysis (7 s in) | manual review **2 s** after the cut, message « Modèle injoignable … — revue manuelle (pièces lues et rapprochements conservés) »; links kept (ATLAS justified, SAHEL missing, CAP conflict). Ollama restarted, model reloaded in 13 s, analysis re-run → **same result** (True) |
| Document uploaded **during** the analysis | old analysis stops: « Dossier modifié pendant l'analyse »; **0 pending proposal** on the replaced revision |
| Leila (`leila`, lang `ar`), Arabic request | subject « وثائق ناقصة وفوارق — نوفمبر 2026 », message in Arabic (only Latin words: bank labels, supplier name, TND) |

## 3. Full path of team/ETAT-2130.md with the real model (via the real workflow: mark_analyzing + job)
| # | Step | Analysis | Result |
|---|---|---:|---|
| 1 | statement + A-101 + A-103 + journal v1 | 22 s | 1/3, journal open 1 → « Pièces manquantes et écarts — novembre 2026 » (239,000 + 100,000) |
| 2 | photo A-102 | 19 s | photo à vérifier, **not asked**; reminder only for the CAP gap « Écarts à régulariser » |
| 3 | expert types the 9 fields | 19 s | **2/3** |
| 4 | PDF A-102 | 21 s | duplicate, **still 2/3** |
| 5 | A-103-R | 19 s | **3/3**, journal open → « Journal des achats à corriger — novembre 2026 » (D4 696,000 vs 596,000, gap 100,000) |
| 6 | journal v2 | 22 s | « Dossier complet — novembre 2026 », totals once: HT 1 700,000 · TVA 323,000 · TTC 2 023,000 · timbres 3,000 · payé 2 026,000 |

## 4. Cost (for Ilyes) — measured from the `usage` field of every Ollama response
Each analysis now ends with a trace step `cout_modele` (calls, tokens in/out, model seconds) and the same numbers in
the audit event `agent.analysis` (`tokens_in`, `tokens_out`).
- **Full path (6 analyses): 46 model calls · 62 903 input tokens · 1 519 output tokens · 122 s.**
  Per analysis ≈ 8 calls · 10 500 tokens in · 250 out · 20 s.
- **Ollama on C's laptop: 0 TND of API** (electricity only; no document leaves the firm).
- Equivalent if the same tokens went to a paid API (public Anthropic prices per million tokens, input / output —
  source: https://platform.claude.com/docs/en/about-claude/pricing, table of 2026-10-06):
  | Model | Price in / out | Full path (6 analyses) | Per analysis |
  |---|---|---:|---:|
  | Claude Haiku 5.5 | $0.10 / $0.50 | **$0.007** | ≈ $0.001 |
  | Claude Sonnet 5.5 | $2 / $10 | **$0.14** | ≈ $0.02 |
  | Claude Opus 5.5 | $4 / $20 | **$0.28** | ≈ $0.05 |
  Caveat: tokens counted with qwen3's tokenizer; another provider's count differs somewhat (order of magnitude
  only). Convert to TND with the day's rate.

## 4b. Screenshots (for Ilyes) — `captures-C.zip`, real model, real routes, fresh `data-captures` base
10 PNG (01 revue 1/3 … 10 sécurité), taken with Claude in Chrome on 127.0.0.1:8000. Analyses during the capture run:
45 s (cold model after an Ollama restart) then 20 / 20 / 22 / 20 / 25 s. Windows display scale 125 % (DPR 1.25),
viewport 1536×695; 04 is a 390×844 phone frame; 08 is a composite of three regions of the same page.

## 5b. For Soussia (D) — two wordings seen during the captures (UI only, no agent change needed)
- Red banner « IA indisponible » appears when `llm_used=False` — but that is also the case when the model WAS
  reachable and the cabinet's rules finished the analysis (trace step `complete_par_regle`). Suggested: show
  « Complété par les règles du cabinet » when the trace has `complete_par_regle` and the status reason is empty;
  keep « IA indisponible » when `status_reason` contains « injoignable ».
- Proof panel of a line in `review` with document NULL says « Aucune pièce reçue : elle sera demandée dans la
  relance » — wrong when the link reason starts with « À vérifier — photo reçue » (nothing is asked of the
  client). Suggested: display the link `reason` for `review` lines.

## 5c. Agent fix after the captures (22:25)
When qwen3 answers with text instead of a tool call (seen on a debit with no candidate invoice), the nudge now
names the exact next call (`link(bank_line_id=…, document_id=0)`, `understand_request`, `get_alerts` then the
allowed `propose_*`) — test `test_text_only_answer_gets_the_exact_next_call`.

## 5. For Soussia (D) / 7nech (B)
- New trace steps: `attente_cabinet`, `cout_modele` (plus earlier: `read_journal`, `check_journal`,
  `controle_periode`, `actions_ouvertes`, …).
- A line waiting for a photo entry is a `review` link with document NULL and reason « À vérifier — photo reçue … ».
- `AnalysisOutcome.ok=False` + `error` « À vérifier par le cabinet : photo reçue … » when only the cabinet can act
  (no client message): the case shows manual review with that reason.

## 6. Unchanged / closed
- Journal (§6 CONTRACT): my tests now run against B's real `app/dossiers/journal.py` — green.
- `.env` demo: `MIZAN_LLM_BASE_URL=http://<C's IP>:11434/v1`, `MIZAN_MODEL=qwen3:8b`, `MIZAN_VISION_MODEL=` (empty).
