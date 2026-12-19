"""SQLAlchemy models for the routing schema."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Identity, Index
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base


class DecisionRow(AgencyScoped, Base):
    __tablename__ = "routing_decision"
    __table_args__ = (Index("ix_routing_decision_ticket_id_seq", "ticket_id", "seq"), {"schema": "routing"})

    id: Mapped[str] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    ticket_id: Mapped[str]
    assignee_id: Mapped[str | None]
    queue: Mapped[str]
    factors: Mapped[dict[str, Any]]
    reason_text: Mapped[str]
    decided_by: Mapped[dict[str, Any]]
    decided_at: Mapped[datetime]
