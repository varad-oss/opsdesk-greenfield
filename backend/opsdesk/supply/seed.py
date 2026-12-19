"""Replay only the named synthetic conversations, without changing other tickets."""

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert

from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.core.types import ActorRef
from opsdesk.supply import models as m


async def reset_bookings(ctx: SeedContext, refs: list[str], tickets: list[str]) -> None:
    threads = select(m.SideConversationRow.id).where(
        or_(m.SideConversationRow.booking_ref.in_(refs), m.SideConversationRow.ticket_id.in_(tickets))
    )
    receipts = m.CommandReceipt.result
    await ctx.session.execute(
        delete(m.CommandReceipt).where(
            or_(
                receipts["booking_ref"].astext.in_(refs),
                receipts["side_conversation_id"].astext.in_(threads),
                receipts["id"].astext.in_(threads),
                receipts["ticket_id"].astext.in_(tickets),
            )
        )
    )
    await ctx.session.execute(
        delete(m.WaiverRequestRow).where(
            or_(m.WaiverRequestRow.booking_ref.in_(refs), m.WaiverRequestRow.side_conversation_id.in_(threads))
        )
    )
    for model in (m.SideMessageRow, m.SideParticipantRow):
        await ctx.session.execute(delete(model).where(model.side_conversation_id.in_(threads)))
    await ctx.session.execute(delete(m.SideConversationRow).where(m.SideConversationRow.id.in_(threads)))


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    section = scenario.sections.get("supply", {})

    async def save(model: type[Any], **values: Any) -> None:
        stmt = insert(model).values(**values, updated_at=ctx.now)
        await ctx.session.execute(
            stmt.on_conflict_do_update(
                index_elements=["id"], set_={k: stmt.excluded[k] for k in values if k != "id"} | {"updated_at": ctx.now}
            )
        )

    suppliers = {supplier["id"]: supplier for supplier in section.get("suppliers", [])}
    for supplier in suppliers.values():
        await save(m.SupplierRow, **supplier)
    tickets = {t["id"]: t for t in scenario.sections.get("cases", {}).get("tickets", [])}
    for thread in section.get("threads", []):
        ticket = tickets[thread["ticket_id"]]
        tid = thread["id"]
        agency = ticket["agency_id"]
        opened = ctx.now - timedelta(minutes=thread["opened_minutes_ago"])
        first = ActorRef(type="user", id=thread["sender"], display_name=thread["sender_name"])
        await save(
            m.SideConversationRow,
            id=tid,
            ticket_id=ticket["id"],
            agency_id=agency,
            booking_ref=ticket.get("booking_ref"),
            subject=thread["subject"],
            status="answered" if thread.get("reply") else "awaiting_reply",
            created_by=first.model_dump(mode="json"),
            created_at=opened,
            last_message_at=ctx.now - timedelta(days=6) if thread.get("reply") else opened,
        )
        for i, ref in enumerate(thread["participants"]):
            supplier = suppliers.get(ref)
            await save(
                m.SideParticipantRow,
                id=f"{tid}_party_{i}",
                side_conversation_id=tid,
                agency_id=agency,
                kind="supplier" if supplier else "tbo_team",
                ref=ref,
                display_name=supplier["name"] if supplier else "Hotel contracting",
                added_at=opened,
            )
        await save(
            m.SideMessageRow,
            id="sdm_" + tid[4:],
            side_conversation_id=tid,
            agency_id=agency,
            body=thread["body"],
            author=first.model_dump(mode="json"),
            created_at=opened,
            structured=thread.get("structured"),
        )
        if thread.get("reply"):
            author = ActorRef(type="supplier", id="usr_sup_lotus", display_name="Lotus Bay reservations")
            await save(
                m.SideMessageRow,
                id="sdm_" + tid[4:] + "_reply",
                side_conversation_id=tid,
                agency_id=agency,
                body=thread["reply"],
                author=author.model_dump(mode="json"),
                created_at=ctx.now - timedelta(days=6),
            )
