"""FakeCases: an in-memory cases module that behaves like the contract, for tests and for the I0 stubs.

Until M2-04 the API, the tools and cases.public all run on store(), so a ticket created through one is visible
through the others. Nothing is saved: a restart brings back the demo tickets. Tests start clean with
store.cache_clear(). Reads and writes follow the current principal (core.tenancy), as the database will.
"""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any, cast
from zoneinfo import ZoneInfo

from opsdesk.cases import transitions
from opsdesk.cases.schemas import (
    CreateTicket,
    Escalation,
    EscalationItem,
    EscalationState,
    EscalationSummary,
    IntentCode,
    LinkedTicket,
    LinkReason,
    MessageKind,
    Ticket,
    TicketFilters,
    TicketLink,
    TicketMessage,
    TicketPatch,
    TicketStatus,
    TimelineEvent,
)
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.ids import new_id
from opsdesk.core.tenancy import Principal, Region
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import Priority, evaluate

REOPEN_WINDOW = timedelta(days=7)
LINK_WINDOW = timedelta(days=30)
# What an agency sees of a timeline, always without the data, which can hold internal reasons.
AGENCY_TIMELINE = frozenset({"ticket.created", "ticket.status_changed", "message.public", "operation.state_changed"})
# Bookings the stub can place on a map, until M2-04 asks travel.public: region, time zone, check-in in days.
_BOOKINGS: dict[str, tuple[Region, str, int]] = {
    "TBOH-418230": ("middle_east", "Asia/Dubai", 2),
    "TBOH-415907": ("southeast_asia", "Asia/Bangkok", -5),
    "TBOH-421664": ("southeast_asia", "Asia/Singapore", 30),
    "TBOH-430115": ("middle_east", "Asia/Dubai", 0),
}


def triage_queue(region: Region | None) -> str:
    return f"desk:{region}" if region else "triage"


def can_operate(principal: Principal) -> bool:
    """Staff and jobs, or the assistant working on one of its own agency's tickets (hand-off, status)."""
    if principal.role == "system" or principal.is_staff:
        return True
    return principal.role == "agency_user" and principal.acting_as == "ai_agent"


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
    _done: dict[tuple[str | None, str, str], Any] = field(default_factory=dict)
    _last_number: int = 11011

    def __post_init__(self) -> None:
        _add_demo_tickets(self)

    async def once[T](self, action: str, key: str, run: Callable[[], Awaitable[T]]) -> T:
        """Run an action one time per user and key, and repeat the first answer after that."""
        slot = (tenancy.current().principal.user_id, action, key)
        if slot not in self._done:
            self._done[slot] = await run()
        return cast(T, self._done[slot])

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

    async def linked(self, ticket_id: str) -> list[LinkedTicket]:
        ticket = self._row(ticket_id).ticket
        return [
            LinkedTicket(
                ticket=self._read(row),
                link=TicketLink(
                    ticket_id=ticket.id,
                    linked_ticket_id=row.ticket.id,
                    reason=reason,
                    score=score,
                    created_at=max(ticket.created_at, row.ticket.created_at),
                ),
            )
            for row, reason, score in self._links(ticket)
        ]

    async def list_messages(self, ticket_id: str) -> list[TicketMessage]:
        self._row(ticket_id)
        staff = tenancy.current().is_staff
        return [m for m in self.messages if m.ticket_id == ticket_id and (staff or m.kind == "public")]

    async def list_timeline(self, ticket_id: str) -> list[TimelineEvent]:
        self._row(ticket_id)
        events = [e for e in self.timeline if e.ticket_id == ticket_id]
        if tenancy.current().is_staff:
            return events
        return [e.model_copy(update={"data": {}}) for e in events if e.type in AGENCY_TIMELINE]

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
            priority=new.priority or "p3",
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
        place = _BOOKINGS.get(booking_ref or "")
        if place:
            region, timezone, days = place
            fields["region"], fields["hotel_timezone"] = region, timezone
            day = self.started_at.astimezone(ZoneInfo(timezone)) + timedelta(days=days)
            fields["check_in_at"] = day.replace(hour=14, minute=0, second=0, microsecond=0)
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

    async def update_ticket(self, ticket_id: str, patch: TicketPatch) -> Ticket:
        ticket = self._row(ticket_id).ticket
        changes = patch.model_dump(exclude_none=True)
        if set(changes) - {"title", "description"}:
            self._operator(ticket_id)
        changes = {name: value for name, value in changes.items() if getattr(ticket, name) != value}
        if "intent_code" in changes:
            by_agent = tenancy.current().principal.acting_as == "ai_agent"
            changes |= {"intent_source": "agent" if by_agent else "manual", "intent_confidence": None}
        if changes:
            self._change(ticket_id, **changes)
            names = sorted(set(changes) - {"intent_source", "intent_confidence"})
            await self.append_timeline(ticket_id, "ticket.updated", f"Changed {', '.join(names)}", {"changed": names})
        return await self.get_ticket(ticket_id)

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
        label = {"public": "Public reply", "internal": "Internal note", "system": "System message"}[kind]
        await self.append_timeline(ticket_id, f"message.{kind}", label, {"message_id": message.id}, message.author)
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
        self._change(ticket_id, queue="escalations")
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

    async def list_escalations(self, state: EscalationState | None = None) -> list[EscalationItem]:
        found = [e for e in self.escalations.values() if state in (None, e.state)]
        found = [e for e in found if _visible(self.rows[e.ticket_id].ticket.agency_id)]
        return [
            EscalationItem(**e.model_dump(), ticket=self._read(self.rows[e.ticket_id]))
            for e in sorted(found, key=lambda e: (e.created_at, e.id), reverse=True)
        ]

    async def move_escalation(self, escalation_id: str, to: EscalationState, note: str | None = None) -> Escalation:
        escalation = self.escalations.get(escalation_id)
        if escalation is None or not _visible(self.rows[escalation.ticket_id].ticket.agency_id):
            raise not_found("escalation")
        transitions.check_escalation(escalation.state, to)
        principal = tenancy.current().principal
        changes: dict[str, Any] = {"state": to}
        if to == "accepted":
            changes["to_user_id"] = principal.user_id
        updated = escalation.model_copy(update=changes)
        self._save_escalation(updated)
        if to == "accepted":
            self._change(escalation.ticket_id, assignee_id=principal.user_id)
        elif to == "resolved":
            await self._move(escalation.ticket_id, "resolved", note, None)
        elif to == "returned":
            ticket = self.rows[escalation.ticket_id].ticket
            self._change(escalation.ticket_id, assignee_id=None, queue=triage_queue(ticket.region))
            await self._move(escalation.ticket_id, "open", note, None)
        data = {"escalation_id": escalation_id} | ({"note": note} if note else {})
        await self.append_timeline(escalation.ticket_id, f"escalation.{to}", f"Escalation {to}", data)
        return updated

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
    """The tickets that contract §16.2 and §16.3 name. M3's scenario brings the full set."""

    def add(
        number: int,
        agency: str,
        requester: str,
        title: str,
        priority: Priority,
        status: TicketStatus,
        intent: IntentCode,
        age: timedelta,
        booking: str | None = None,
        **more: Any,
    ) -> None:
        requester_id = f"usr_{requester}_{agency}"
        cases._insert(
            id=f"tkt_{number}",
            ticket_number=f"OD-{number}",
            agency_id=f"agy_{agency}",
            requester_id=requester_id,
            title=title,
            description=title + ".",
            priority=priority,
            status=status,
            intent_code=intent,
            intent_source="manual",
            booking_ref=booking,
            created_via="portal",
            created_by=ActorRef(type="user", id=requester_id, display_name=requester.capitalize()),
            created_at=cases.started_at - age,
            **more,
        )

    def hours(value: float) -> timedelta:
        return timedelta(hours=value)

    add(10941, "mns", "priya", "Cancel Lotus Bay for the Kapoor family", "p3", "resolved", "cancellation",
        hours(192), "TBOH-415907", assignee_id="usr_mei")  # fmt: skip
    cases.rows["tkt_10941"].resolved_at = cases.started_at - hours(190)
    add(10972, "mrl", "wei", "Guest charged twice for one room", "p2", "escalated", "payment_issue",
        hours(30), region="southeast_asia", queue="escalations")  # fmt: skip
    add(10979, "bnr", "arjun", "Hotel refuses a confirmed early check-in", "p2", "escalated", "supplier_complaint",
        hours(26), region="middle_east", queue="escalations")  # fmt: skip
    add(10988, "mns", "priya", "Kapoor refund has not arrived", "p3", "pending", "refund_status",
        hours(96), "TBOH-415907", assignee_id="usr_mei", theme_ids=["thm_refund_delay"])  # fmt: skip
    add(10996, "flc", "layla", "Dubai hotel is overbooked for tonight", "p2", "open", "overbooking_relocation",
        hours(3), region="middle_east", assignee_id="usr_anita", theme_ids=["thm_overbooking"])  # fmt: skip
    add(11002, "bnr", "arjun", "Cancel before the free deadline passes", "p2", "open", "cancellation",
        hours(1), lcd_at=cases.started_at + hours(3), region="india", assignee_id="usr_rahul")  # fmt: skip
    add(11007, "flc", "layla", "Airspace closure: guests cannot reach Dubai", "p1", "open", "disruption_advisory",
        timedelta(minutes=95), region="middle_east", theme_ids=["thm_airspace"])  # fmt: skip
    add(11011, "mrl", "wei", "Correct a passenger surname", "p3", "open", "amendment_name",
        hours(21), region="southeast_asia", assignee_id="usr_mei", theme_ids=["thm_name_correction"])  # fmt: skip
    for ticket_id, reason in (
        ("tkt_10972", "The gateway refuses to reverse the second charge"),
        ("tkt_10979", "The supplier has not answered for a day"),
    ):
        cases._save_escalation(
            Escalation(
                id=f"esc_{ticket_id[4:]}",
                ticket_id=ticket_id,
                from_user_id="usr_anita",
                to_user_id="usr_esha",
                reason=reason,
                state="open",
                created_at=cases.started_at - hours(2),
            )
        )


@lru_cache
def store() -> FakeCases:
    """The one FakeCases the stub API, tools and facade share."""
    return FakeCases()
