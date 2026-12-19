"""Probable duplicates: tickets of one agency that say the same thing within 30 days.

A job compares a ticket after it is created or its text changes, so creating a ticket never waits for the embedding
model. People see the result as a hint; nothing is merged or closed because of it.
"""

from typing import Any

from sqlalchemy import delete, func, insert, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.ai.public import get_embedder
from opsdesk.cases import events
from opsdesk.cases.models import DuplicateRow, EmbeddingRow, TicketRow
from opsdesk.cases.rules import LINK_WINDOW
from opsdesk.core import db, tenancy
from opsdesk.core.events import publish
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef

# Cosine similarity per embedder. Tuned by hand on the demo tickets and eleven invented pairs: with fastembed,
# rewordings of one problem scored 0.90 to 0.96 and different problems up to 0.92. The hash embedder only compares
# words, so there only nearly equal texts count.
THRESHOLD = {"fastembed": 0.93, "hash": 0.9}
# Tickets compared at most, newest first, so that a busy agency cannot make one job endless.
MAX_COMPARED = 200


async def run(payload: dict[str, Any]) -> None:
    await find(payload["ticket_id"])


async def find(ticket_id: str) -> None:
    """Replace the duplicates recorded for this ticket. Safe to run again."""
    model = get_embedder().name
    async with db.session() as session:
        ticket = await session.get(TicketRow, ticket_id)
        if ticket is None:
            return
        texts = {t.id: _text(t) for t in [ticket, *await _unread(session, ticket, model)]}
    vectors = dict(zip(texts, await get_embedder().embed(list(texts.values())), strict=True))

    async with db.session() as session:
        # One search per agency at a time: otherwise two new tickets could each miss the other.
        lock = func.hashtextextended(f"cases.duplicates:{ticket.agency_id}", 0)
        await session.execute(select(func.pg_advisory_xact_lock(lock)))
        await _remember(session, ticket.agency_id, model, vectors)
        before = set(await session.scalars(select(DuplicateRow.other_id).where(DuplicateRow.ticket_id == ticket_id)))
        found = await _similar(session, ticket, model, vectors[ticket_id])
        mine = or_(DuplicateRow.ticket_id == ticket_id, DuplicateRow.other_id == ticket_id)
        await session.execute(delete(DuplicateRow).where(mine))
        rows = [
            {"ticket_id": a, "other_id": b, "score": score, "agency_id": ticket.agency_id}
            for other, score in found.items()
            for a, b in ((ticket_id, other), (other, ticket_id))
        ]
        if rows:
            await session.execute(insert(DuplicateRow), rows)
        if changed := before ^ set(found):
            actor = ActorRef.from_principal(tenancy.current().principal)
            for subject in (ticket_id, *sorted(changed)):
                payload = events.TicketUpdated(ticket_id=subject, changed=["linked_count"])
                await publish(session, payload.event_type, subject, ticket.agency_id, actor, payload)


def _text(ticket: TicketRow) -> str:
    return f"{ticket.title}\n{ticket.description}"


def _candidates(ticket: TicketRow) -> list[Any]:
    """Not the issues of one message, which are different by design, nor requests about another booking."""
    other = TicketRow
    conditions: list[Any] = [
        other.id != ticket.id,
        other.agency_id == ticket.agency_id,
        other.created_at.between(ticket.created_at - LINK_WINDOW, ticket.created_at + LINK_WINDOW),
    ]
    if ticket.case_group_id:
        conditions.append(other.case_group_id.is_distinct_from(ticket.case_group_id))
    if ticket.booking_ref:
        conditions.append(or_(other.booking_ref.is_(None), other.booking_ref == ticket.booking_ref))
    return conditions


async def _unread(session: AsyncSession, ticket: TicketRow, model: str) -> list[TicketRow]:
    """Candidates without a vector from this model, such as tickets that were seeded."""
    has_vector = select(EmbeddingRow).where(EmbeddingRow.ticket_id == TicketRow.id, EmbeddingRow.model == model)
    newest = select(TicketRow).where(*_candidates(ticket)).order_by(TicketRow.created_at.desc()).limit(MAX_COMPARED)
    candidates = newest.subquery()
    query = select(TicketRow).where(TicketRow.id.in_(select(candidates.c.id)), ~has_vector.exists())
    return list((await session.execute(query)).scalars())


async def _remember(session: AsyncSession, agency_id: str, model: str, vectors: dict[str, list[float]]) -> None:
    still_there = set(await session.scalars(select(TicketRow.id).where(TicketRow.id.in_(vectors))))
    rows = [
        {"ticket_id": id_, "agency_id": agency_id, "model": model, "vector": vector, "created_at": now()}
        for id_, vector in vectors.items()
        if id_ in still_there
    ]
    if rows:
        new = pg_insert(EmbeddingRow).values(rows)
        values = {name: new.excluded[name] for name in ("model", "vector", "created_at")}
        await session.execute(new.on_conflict_do_update(index_elements=["ticket_id"], set_=values))


async def _similar(session: AsyncSession, ticket: TicketRow, model: str, vector: list[float]) -> dict[str, float]:
    similarity = literal(1.0) - EmbeddingRow.vector.cosine_distance(vector)
    query = (
        select(TicketRow.id, similarity)
        .join(EmbeddingRow, EmbeddingRow.ticket_id == TicketRow.id)
        .where(*_candidates(ticket), EmbeddingRow.model == model, similarity >= THRESHOLD[model])
        .order_by(TicketRow.created_at.desc())
        .limit(MAX_COMPARED)
    )
    return {id_: min(float(score), 1.0) for id_, score in (await session.execute(query)).all()}
