"""Extra tables owned by B (optional). Shared tables live in app/core/models.py (ask Saif to change those).

Example:
    from sqlalchemy.orm import Mapped, mapped_column
    from app.core.db import Base
    class Reminder(Base):
        __tablename__ = "b_reminders"
        id: Mapped[int] = mapped_column(primary_key=True)
"""
