"""Extra tables owned by B. Shared tables live in app/core/models.py (ask Saif to change those).

Registered by app.core.db.init_db (it imports app.dossiers.models), created by create_all: an existing SQLite file
just gets the new table, nothing else changes.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import utcnow


class VersionDecision(Base):
    """« L'expert confirme la version retenue » (cahier §2/§4): two versions of the same invoice (rectificative,
    or same number with different content) stay visible until an accountant keeps one. The other one becomes
    SUPERSEDED (never deleted). resolve_versions() re-applies these rows at every analysis, so the human decision
    survives re-analysis and restarts."""
    __tablename__ = "b_version_decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    keep_document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    dropped_document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    reason: Mapped[str] = mapped_column(String(500))
    decided_by: Mapped[str] = mapped_column(String(64))        # "user:<id>"
    revision: Mapped[int] = mapped_column(Integer)             # case revision created by the decision
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
