"""Writes sections["cases"] of a scenario (contract §16.5). Safe to run again: it replaces the same tickets.

The archive (archive_rows) arrives with the exports work, M2-14.
"""

from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, or_, text

from opsdesk.cases import bookings
from opsdesk.cases.models import EscalationRow, MessageRow, TicketRow, TimelineRow
from opsdesk.cases.rules import MESSAGE_LABELS, triage_queue
from opsdesk.cases.schemas import IntentCode, TicketStatus
from opsdesk.cases.service import set_due
from opsdesk.core import tenancy
from opsdesk.core.scenario import Scenario, SeedContext, UserSeed
from opsdesk.core.tenancy import Region
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import Priority


class MessageSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["public", "internal"]
    author_id: str
    body: str
    offset_min: int


class TicketSeed(BaseModel):
    """Offsets are minutes from T0, so the past is negative. region and lcd_offset_min are for tickets without a
    booking; otherwise they come from it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    ticket_number: str
    agency_id: str
    requester_id: str
    title: str
    description: str
    intent_code: IntentCode
    priority: Priority
    status: TicketStatus
    booking_ref: str | None = None
    assignee_id: str | None = None
    created_offset_min: int
    messages: list[MessageSeed] = Field(default_factory=list)
    escalate_to: str | None = None
    transferred_from: str | None = None
    theme_labels: list[str] = Field(default_factory=list)
    region: Region | None = None
    lcd_offset_min: int | None = None


class CasesSection(BaseModel):
    tickets: list[TicketSeed] = Field(default_factory=list)
    archive_rows: int = 0


def theme_id(label: str) -> str:
    return f"thm_{label.replace(' ', '_')}"


def _person(users: dict[str, UserSeed], user_id: str) -> dict[str, Any]:
    known = users.get(user_id)
    name = known.display_name if known else user_id.removeprefix("usr_").split("_")[0].capitalize()
    return ActorRef(type="user", id=user_id, display_name=name).model_dump()


def _rows(seed: TicketSeed, t0: datetime, users: dict[str, UserSeed], details: bookings.BookingDetails) -> list[Any]:
    def at(offset: int) -> datetime:
        return t0 + timedelta(minutes=offset)

    created_at, requester = at(seed.created_offset_min), _person(users, seed.requester_id)
    done = seed.status in ("resolved", "closed")
    region = seed.region or details.region
    last = max([created_at, *(at(m.offset_min) for m in seed.messages)])
    ticket = TicketRow(
        **seed.model_dump(
            include={
                "id",
                "ticket_number",
                "agency_id",
                "requester_id",
                "title",
                "description",
                "intent_code",
                "priority",
                "status",
                "booking_ref",
                "assignee_id",
            }
        ),
        **vars(details) | {"region": region},
        intent_source="manual",
        queue="escalations" if seed.status == "escalated" else triage_queue(region),
        created_via="portal",
        created_by=requester,
        theme_ids=[theme_id(label) for label in seed.theme_labels],
        tags=[],
        resolved_at=last + timedelta(hours=2) if done else None,
        created_at=created_at,
        updated_at=last + timedelta(hours=2) if done else last,
    )
    if seed.lcd_offset_min is not None:
        ticket.lcd_at = at(seed.lcd_offset_min)
    set_due(ticket)
    owner = {"ticket_id": seed.id, "agency_id": seed.agency_id}
    suffix = seed.id.removeprefix("tkt_")

    def event(name: str, type: str, summary: str, when: datetime, actor: dict[str, Any], **data: Any) -> TimelineRow:
        return TimelineRow(
            id=f"tle_{suffix}_{name}", type=type, summary=summary, at=when, actor=actor, data=data, **owner
        )

    rows: list[Any] = [
        event("created", "ticket.created", f"{seed.ticket_number} created", created_at, requester),
    ]
    for n, message in enumerate(seed.messages):
        author, when = _person(users, message.author_id), at(message.offset_min)
        message_id = f"msg_{suffix}_{n}"
        rows.append(
            MessageRow(
                id=message_id,
                kind=message.kind,
                author=author,
                body=message.body,
                attachment_document_ids=[],
                created_at=when,
                **owner,
            )
        )
        label = MESSAGE_LABELS[message.kind]
        rows.append(event(f"m{n}", f"message.{message.kind}", label, when, author, message_id=message_id))
    if seed.transferred_from:
        data = {"assignee_id": seed.assignee_id, "previous_assignee_id": seed.transferred_from, "queue": ticket.queue}
        actor = _person(users, seed.transferred_from)
        rows.append(event("moved", "ticket.assigned", f"Assigned to {seed.assignee_id}", last, actor, **data))
    if seed.escalate_to:
        ticket.escalation_id = f"esc_{suffix}"
        ticket.assignee_id = seed.escalate_to  # assignee_id in the seed is who escalated it
        sender = seed.assignee_id or seed.escalate_to
        reason = next((m.body for m in reversed(seed.messages) if m.kind == "internal"), "Needs an escalation manager")
        rows.append(
            EscalationRow(
                id=ticket.escalation_id,
                from_user_id=sender,
                to_user_id=seed.escalate_to,
                reason=reason,
                state="open",
                created_at=last,
                **owner,
            )
        )
        data = {"escalation_id": ticket.escalation_id, "reason": reason, "to_user_id": seed.escalate_to}
        rows.append(event("escalated", "ticket.escalated", "Escalated", last, _person(users, sender), **data))
    return [ticket, *rows]


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    section = CasesSection.model_validate(scenario.sections.get("cases", {}))
    if not section.tickets:
        return
    users = {user.id: user for user in scenario.users}
    ids, numbers = [t.id for t in section.tickets], [t.ticket_number for t in section.tickets]
    await ctx.session.execute(delete(TicketRow).where(or_(TicketRow.id.in_(ids), TicketRow.ticket_number.in_(numbers))))
    for ticket in section.tickets:
        with tenancy.use(tenancy.system_principal(ticket.agency_id)):
            details = await bookings.look_up(ticket.booking_ref, ticket.agency_id)
        row, *children = _rows(ticket, ctx.now, users, details)
        ctx.session.add(row)
        await ctx.session.flush()
        ctx.session.add_all(children)
        await ctx.session.flush()
    highest = max(int(number.removeprefix("OD-")) for number in numbers)
    # New tickets continue after the highest number in use.
    await ctx.session.execute(
        text("SELECT setval('cases.ticket_number_seq', greatest(:highest, nextval('cases.ticket_number_seq')))"),
        {"highest": highest},
    )
