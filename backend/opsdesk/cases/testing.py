"""Test helpers: FakeCases, an in-memory stand-in for cases.public, and the demo tickets for database tests.

FakeCases has the functions of cases.public and follows the current principal (core.tenancy). It needs no database.
tests/cases/test_fake.py checks that it behaves like the real module. It does not look for probable duplicates or
suggest a type.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.cases import transitions
from opsdesk.cases.bookings import stand_in
from opsdesk.cases.demo_tickets import TICKETS
from opsdesk.cases.demo_tickets import load as load_demo_tickets
from opsdesk.cases.rules import (
    LINK_WINDOW,
    MESSAGE_LABELS,
    REOPEN_WINDOW,
    can_operate,
    default_priority,
    theme_id,
    triage_queue,
)
from opsdesk.cases.schemas import (
    CreateTicket,
    Escalation,
    EscalationSummary,
    LinkReason,
    MessageKind,
    Ticket,
    TicketFilters,
    TicketMessage,
    TicketStatus,
    TimelineEvent,
)
from opsdesk.core import tenancy
from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import evaluate


def _visible(agency_id: str) -> bool:
    context = tenancy.current()
    return context.is_staff or (context.agency_id is not None and context.agency_id == agency_id)


@dataclass
class _Row:
    ticket: Ticket
    resolved_at: datetime | None = None


@dataclass
class FakeCases:
    started_at: datetime = field(default_factory=now)
    rows: dict[str, _Row] = field(default_factory=dict)
    messages: list[TicketMessage] = field(default_factory=list)
    timeline: list[TimelineEvent] = field(default_factory=list)
    escalations: dict[str, Escalation] = field(default_factory=dict)
    _last_number: int = 11011

    def __post_init__(self) -> None:
        _add_demo_tickets(self)

    # Reading

    def _row(self, ticket_id: str) -> _Row:
        row = self.rows.get(ticket_id)
        if row is None or not _visible(row.ticket.agency_id):
            raise not_found("ticket")
        return row

    def _read(self, row: _Row) -> Ticket:
        t = row.ticket
        sla = evaluate(
            created_at=t.created_at,
            priority=t.priority,
            status=t.status,
            intent_code=t.intent_code,
            lcd_at=t.lcd_at,
            check_in_at=t.check_in_at,
            resolved_at=row.resolved_at,
        )
        return t.model_copy(update={"sla": sla, "linked_count": len(self._links(t))}, deep=True)

    def _links(self, ticket: Ticket) -> list[tuple[_Row, LinkReason, float]]:
        found: list[tuple[_Row, LinkReason, float]] = []
        for row in self.rows.values():
            other = row.ticket
            if other.id == ticket.id or other.agency_id != ticket.agency_id:
                continue
            near = abs(other.created_at - ticket.created_at) <= LINK_WINDOW
            if ticket.booking_ref and other.booking_ref == ticket.booking_ref:
                found.append((row, "same_booking", 1.0))
            elif ticket.case_group_id and other.case_group_id == ticket.case_group_id:
                found.append((row, "case_group", 1.0))
            elif ticket.intent_code and other.intent_code == ticket.intent_code and near:
                found.append((row, "same_agency_intent", 0.5))
        return found

    async def get_ticket(self, ticket_id: str) -> Ticket:
        return self._read(self._row(ticket_id))

    async def find_tickets(self, filters: TicketFilters | None = None) -> list[Ticket]:
        """Newest first."""
        wanted = (filters or TicketFilters()).model_dump(exclude_none=True)
        q, since, sla_state = wanted.pop("q", None), wanted.pop("updated_since", None), wanted.pop("sla_state", None)
        found = []
        for row in self.rows.values():
            t = row.ticket
            text = f"{t.ticket_number} {t.title} {t.description} {t.booking_ref or ''}".lower()
            if (
                _visible(t.agency_id)
                and all(getattr(t, name) == value for name, value in wanted.items())
                and (q is None or q.lower() in text)
                and (since is None or t.updated_at >= since)
            ):
                found.append(self._read(row))
        if sla_state:
            found = [t for t in found if t.sla.state == sla_state]
        return sorted(found, key=lambda t: (t.created_at, t.id), reverse=True)

    # Writing

    async def create_ticket(self, new: CreateTicket) -> Ticket:
        if not _visible(new.agency_id):
            raise not_found("agency")
        self._last_number += 1
        at = now()
        fields = new.model_dump(exclude={"attachment_document_ids", "priority"})
        if new.intent_code and not new.intent_source:
            fields["intent_source"] = "manual"
        ticket = self._insert(
            id=new_id("tkt"),
            ticket_number=f"OD-{self._last_number}",
            priority=new.priority or default_priority(stand_in(new.booking_ref or "").check_in_at, new.intent_code),
            status="new",
            created_by=ActorRef.from_principal(tenancy.current().principal),
            created_at=at,
            **fields,
        )
        await self.append_timeline(ticket.id, "ticket.created", f"{ticket.ticket_number} created")
        if new.attachment_document_ids:
            await self.add_message(
                ticket.id, "public", new.description, attachment_document_ids=new.attachment_document_ids
            )
        return await self.get_ticket(ticket.id)

    def _insert(self, *, created_at: datetime, booking_ref: str | None, **fields: Any) -> Ticket:
        fields = vars(stand_in(booking_ref or "")) | fields
        fields.setdefault("queue", triage_queue(fields.get("region")))
        sla = evaluate(created_at=created_at, priority=fields["priority"], status=fields["status"])
        ticket = Ticket(
            **{"theme_ids": [], "tags": [], "linked_count": 0, "updated_at": created_at} | fields,
            created_at=created_at,
            booking_ref=booking_ref,
            sla=sla,
        )
        self.rows[ticket.id] = _Row(ticket)
        return ticket

    def _change(self, ticket_id: str, **changes: Any) -> None:
        row = self._row(ticket_id)
        row.ticket = row.ticket.model_copy(update=changes | {"updated_at": now()})

    def _operator(self, ticket_id: str) -> Ticket:
        """The ticket, for callers who may work on it. A foreign ticket is not found rather than forbidden."""
        ticket = self._row(ticket_id).ticket
        if not can_operate(tenancy.current().principal):
            raise ProblemError("forbidden")
        return ticket

    async def _move(self, ticket_id: str, to: TicketStatus, reason: str | None, actor: ActorRef | None) -> None:
        before = self._row(ticket_id).ticket.status
        transitions.check_ticket(before, to)
        self._change(ticket_id, status=to)
        row = self._row(ticket_id)
        if to == "resolved":
            row.resolved_at = now()
        elif to == "open":
            row.resolved_at = None
        data = {"from": before, "to": to} | ({"reason": reason} if reason else {})
        await self.append_timeline(ticket_id, "ticket.status_changed", f"Status: {before} to {to}", data, actor)

    async def set_status(
        self, ticket_id: str, to: TicketStatus, reason: str | None = None, actor: ActorRef | None = None
    ) -> Ticket:
        transitions.check_manual_status(self._operator(ticket_id).status, to)
        await self._move(ticket_id, to, reason, actor)
        return await self.get_ticket(ticket_id)

    async def add_message(
        self,
        ticket_id: str,
        kind: MessageKind,
        body: str,
        author: ActorRef | None = None,
        attachment_document_ids: Iterable[str] = (),
    ) -> TicketMessage:
        ticket = self._row(ticket_id).ticket
        principal = tenancy.current().principal
        if kind != "public":
            self._operator(ticket_id)
        message = TicketMessage(
            id=new_id("msg"),
            ticket_id=ticket_id,
            kind=kind,
            author=author or ActorRef.from_principal(principal),
            body=body,
            attachment_document_ids=list(attachment_document_ids),
            created_at=now(),
        )
        self.messages.append(message)
        await self.append_timeline(
            ticket_id, f"message.{kind}", MESSAGE_LABELS[kind], {"message_id": message.id}, message.author
        )
        resolved_at = self._row(ticket_id).resolved_at
        if principal.is_staff and ticket.status == "new":
            await self._move(ticket_id, "open", None, None)
        elif (
            kind == "public"
            and principal.role == "agency_user"
            and principal.acting_as == "human"
            and ticket.status == "resolved"
            and resolved_at is not None
            and now() - resolved_at <= REOPEN_WINDOW
        ):
            await self._move(ticket_id, "open", None, None)
        return message

    async def assign(
        self,
        ticket_id: str,
        assignee_id: str | None,
        queue: str | None = None,
        actor: ActorRef | None = None,
        routing_decision_id: str | None = None,
    ) -> Ticket:
        ticket = self._operator(ticket_id)
        if ticket.status in ("resolved", "closed"):
            raise ProblemError("conflict", detail=f"A {ticket.status} ticket cannot be assigned.")
        queue = queue or triage_queue(ticket.region)
        self._change(ticket_id, assignee_id=assignee_id, queue=queue)
        data = {"assignee_id": assignee_id, "queue": queue, "routing_decision_id": routing_decision_id}
        summary = f"Assigned to {assignee_id}" if assignee_id else f"Moved to {queue}"
        await self.append_timeline(ticket_id, "ticket.assigned", summary, data, actor)
        if ticket.status == "new":
            await self._move(ticket_id, "open", None, actor)
        return await self.get_ticket(ticket_id)

    async def escalate(
        self,
        ticket_id: str,
        reason: str,
        actor: ActorRef | None = None,
        brief_id: str | None = None,
        to_user_id: str | None = None,
    ) -> Escalation:
        self._operator(ticket_id)
        principal = tenancy.current().principal
        await self._move(ticket_id, "escalated", None, actor)
        escalation = Escalation(
            id=new_id("esc"),
            ticket_id=ticket_id,
            from_user_id=principal.user_id or "system",
            to_user_id=to_user_id,
            reason=reason,
            state="open",
            brief_id=brief_id,
            created_at=now(),
        )
        self._save_escalation(escalation)
        self._change(ticket_id, queue="escalations", assignee_id=to_user_id)
        data = {"escalation_id": escalation.id, "reason": reason, "to_user_id": to_user_id}
        await self.append_timeline(ticket_id, "ticket.escalated", "Escalated", data, actor)
        return escalation

    def _save_escalation(self, escalation: Escalation) -> None:
        self.escalations[escalation.id] = escalation
        row = self.rows[escalation.ticket_id]
        summary = EscalationSummary(
            escalation_id=escalation.id,
            state=escalation.state,
            to_user_id=escalation.to_user_id,
            escalated_at=escalation.created_at,
        )
        row.ticket = row.ticket.model_copy(update={"escalation": summary})

    async def append_timeline(
        self,
        ticket_id: str,
        type: str,
        summary: str,
        data: dict[str, Any] | None = None,
        actor: ActorRef | None = None,
    ) -> TimelineEvent:
        self._row(ticket_id)
        event = TimelineEvent(
            id=new_id("tle"),
            ticket_id=ticket_id,
            type=type,
            actor=actor or ActorRef.from_principal(tenancy.current().principal),
            summary=summary,
            data=data or {},
            at=now(),
        )
        self.timeline.append(event)
        return event


def _add_demo_tickets(cases: FakeCases) -> None:
    for seed in TICKETS:
        created_at = cases.started_at + timedelta(minutes=seed.created_offset_min)
        requester = ActorRef(type="user", id=seed.requester_id, display_name=seed.requester_id)
        names = {"id", "ticket_number", "agency_id", "requester_id", "title", "description", "intent_code",
                 "priority", "status", "assignee_id"}  # fmt: skip
        more: dict[str, Any] = {"region": seed.region} if seed.region else {}
        if seed.lcd_offset_min is not None:
            more["lcd_at"] = cases.started_at + timedelta(minutes=seed.lcd_offset_min)
        cases._insert(
            **seed.model_dump(include=names),
            booking_ref=seed.booking_ref,
            created_at=created_at,
            created_via="portal",
            created_by=requester,
            intent_source="manual",
            theme_ids=[theme_id(label) for label in seed.theme_labels],
            **more,
        )
        if seed.status == "resolved":
            cases.rows[seed.id].resolved_at = created_at + timedelta(hours=2)


async def reset_demo_tickets() -> None:
    """Empty the cases tables of the test database and load the demo tickets."""
    if get_settings().env != "test":
        raise RuntimeError("reset_demo_tickets is for the test database only")
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE cases.ticket, cases.done_once CASCADE"))
    await engine.dispose()
    await load_demo_tickets()
