"""SQLAlchemy models for the sla schema."""

from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base


class ClockRow(AgencyScoped, Base):
    """The last state announced for a ticket, so that each one is announced once per due time."""

    __tablename__ = "sla_clock"
    __table_args__ = ({"schema": "sla"},)

    ticket_id: Mapped[str] = mapped_column(primary_key=True)
    due_at: Mapped[datetime]
    state: Mapped[str]
    announced_at: Mapped[datetime]
