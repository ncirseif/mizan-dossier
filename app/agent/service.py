"""Agent entry point. Owner: C.

CONTRACT (do not change the signature):
    run_analysis(db, case_id, revision) -> AnalysisOutcome

Called in a background job by app.dossiers.service.run_analysis_job:
  1. reads the case documents (bank CSV -> BankLine; invoices -> ExtractedField with page + quote),
  2. runs the tool loop with the model (app/agent/loop.py), every decision of status/amount through
     app.dossiers.checks, one AgentStep per tool call,
  3. creates proposals ONLY through app.dossiers.service.create_proposal(..., revision=revision)
     (StaleRevision -> stop quietly),
  4. never sends anything, never writes Message/Export, never calls decide().
Model down (LLMUnavailable) -> ok=False with a readable message: manual review, what was read is kept.
"""
from __future__ import annotations

import time

from sqlalchemy.orm import Session

from app.agent import llm
from app.agent.llm import LLMUnavailable
from app.agent.loop import AgentRun
from app.core.audit import log_event
from app.core.contracts import AnalysisOutcome
from app.core.models import Case


WAITING_CABINET_PREFIX = "En attente de la décision du cabinet : "
COLLECTING_PREFIX = "Collecte du mois en cours : "   # B: -> waiting_documents, no proposal


def run_analysis(db: Session, case_id: int, revision: int) -> AnalysisOutcome:
    from app.dossiers.service import StaleRevision

    case = db.get(Case, case_id)
    if case is None:
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=False, error="Dossier introuvable")
    if case.revision != revision:
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=False,
                               error="Dossier modifié avant l'analyse : une nouvelle analyse est nécessaire")
    t0 = time.monotonic()
    run = AgentRun(db, case, revision)
    u0 = llm.usage_of(case_id)
    try:
        run.prepare()
        if run.llm_down:
            raise LLMUnavailable(run.llm_down)
        run.loop()
        if not run.proposal_ids:
            run.complete_by_rules(propose=True, why=run.stop_reason or "le modèle n'a pas fait de proposition")
        run.post_checks()
    except StaleRevision:
        log_event(db, actor="agent", action="agent.stale", case_id=case_id, inputs={"revision": revision})
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=False, steps=run.step_no,
                               error="Dossier modifié pendant l'analyse : une nouvelle analyse est nécessaire")
    except LLMUnavailable as e:
        msg = (str(e) or "Modèle indisponible").replace(" : revue manuelle", "")
        run.complete_by_rules(propose=False, why=f"modèle indisponible : {msg}")
        run.post_checks()
        _record_cost(run, case_id, u0)
        log_event(db, actor="agent", action="agent.llm_unavailable", case_id=case_id,
                  inputs={"revision": revision, "steps": run.step_no}, result=msg[:200])
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=False, steps=run.step_no,
                               intent=run.intent, period=run.period,
                               error=f"{msg} — revue manuelle (pièces lues et rapprochements conservés)",
                               llm_used=False)
    cost = _record_cost(run, case_id, u0)
    if run.waiting_cabinet:
        # Version to confirm / photo to type in, and nothing to ask the client. NOT a failure: the analysis is
        # complete, the next move is the cabinet's. ok=True, no proposal, and `error` carries the status line
        # (stable prefix WAITING_CABINET_PREFIX, for B's run_analysis_job and the queue). No fallback ran.
        status = f"{WAITING_CABINET_PREFIX}{run.waiting_cabinet} (aucune demande au client)"
        log_event(db, actor="agent", action="agent.waiting_cabinet", case_id=case_id,
                  inputs={"revision": revision, "steps": run.step_no}, result=status[:200])
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=True, steps=run.step_no, intent=run.intent,
                               period=run.period, llm_used=not run.rule_completed, error=status)
    if run.collecting:
        status = f"{COLLECTING_PREFIX}{run.collecting}"
        log_event(db, actor="agent", action="agent.collecting", case_id=case_id,
                  inputs={"revision": revision, "steps": run.step_no}, result=status[:200])
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=True, steps=run.step_no, intent=run.intent,
                               period=run.period, llm_used=not run.rule_completed, error=status)
    llm_used = run.llm_used and not run.rule_completed
    log_event(db, actor="agent", action="agent.analysis", case_id=case_id,
              inputs={"revision": revision, "steps": run.step_no, "model_calls": run.turns,
                      "proposals": run.proposal_ids, "llm_used": llm_used, "rule_completed": run.rule_completed,
                      "seconds": round(time.monotonic() - t0, 1), "tokens_in": cost["prompt_tokens"],
                      "tokens_out": cost["completion_tokens"]})
    return AnalysisOutcome(case_id=case_id, revision=revision, ok=True, steps=run.step_no,
                           proposal_ids=run.proposal_ids, intent=run.intent,
                           period=run.period, llm_used=llm_used)


def _record_cost(run: AgentRun, case_id: int, before: dict) -> dict:
    """Model calls and tokens of THIS analysis (for the cost slide). Local Ollama = 0 TND of API."""
    now = llm.usage_of(case_id)
    d = {k: (now[k] - before.get(k, 0)) for k in ("calls", "prompt_tokens", "completion_tokens", "seconds")}
    d = {k: (round(v, 1) if k == "seconds" else int(v)) for k, v in d.items()}
    run.trace("cout_modele", d, f"{d['calls']} appel(s) au modèle · {d['prompt_tokens']} tokens en entrée · "
              f"{d['completion_tokens']} tokens en sortie · {d['seconds']} s de calcul · coût API : 0 TND "
              "(modèle local, aucune donnée hors du cabinet)", "Mesure du coût par analyse")
    return d
