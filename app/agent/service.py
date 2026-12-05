"""Agent entry point. Owner: C.

CONTRACT (do not change the signature):
    run_analysis(db, case_id, revision) -> AnalysisOutcome

Called in a background job by app.dossiers.service.run_analysis_job. It must:
  1. read the case documents of this revision (bank CSV -> BankLine rows; invoices -> ExtractedField rows
     with page + quote),
  2. run the tool loop with the LLM (see team/TASK-C-Agent.md), using app.dossiers.checks for every
     arithmetic / matching decision, and write an AgentStep row for every tool call,
  3. create proposals ONLY through app.dossiers.service.create_proposal(..., revision=revision)
     (it raises StaleRevision if the case changed: stop quietly),
  4. never send anything, never write Message/Export rows, never call decide().

THIS FILE IS A STUB written by A so the rest of the app works from the first zip.
It does NOT read documents. C replaces it entirely.
"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.core.audit import log_event
from app.core.contracts import AnalysisOutcome
from app.core.models import AgentStep, Case, ProposalKind


def run_analysis(db: Session, case_id: int, revision: int) -> AnalysisOutcome:
    from app.dossiers.service import StaleRevision, create_proposal

    case = db.get(Case, case_id)
    if case is None:
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=False, error="Dossier introuvable")
    db.add(AgentStep(case_id=case_id, revision=revision, step_no=1, tool="stub",
                     input_json=json.dumps({"case_id": case_id}),
                     output_summary="[STUB] Agent non implémenté : aucune lecture de document.",
                     rationale="Bouchon d'intégration (module C à venir)"))
    try:
        p = create_proposal(
            db, case, ProposalKind.CLARIFICATION,
            subject="[STUB] Votre dossier",
            body="[STUB — texte de test, pas une vraie analyse]\nBonjour, nous avons bien reçu vos pièces.",
            revision=revision,
        )
    except StaleRevision:
        return AnalysisOutcome(case_id=case_id, revision=revision, ok=False, error="Dossier modifié pendant l'analyse")
    log_event(db, actor="agent", action="agent.stub_run", case_id=case_id, inputs={"revision": revision})
    return AnalysisOutcome(case_id=case_id, revision=revision, ok=True, steps=1, proposal_ids=[p.id],
                           llm_used=False)
