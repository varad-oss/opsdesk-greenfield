"""Agency-filtered hybrid policy retrieval (contract §8.8)."""

import re
from datetime import date, datetime

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.ai.public import get_embedder
from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.time import now, to_utc
from opsdesk.core.types import SourceRef
from opsdesk.knowledge.models import KbChunkRow, KbDocumentRow, PolicyRuleRow
from opsdesk.knowledge.research import WEB_SEARCH
from opsdesk.knowledge.schemas import KbDocument, KbHit, Kind, PolicyRule

__all__ = ["WEB_SEARCH", "KbDocument", "KbHit", "Kind", "PolicyRule", "get_rule", "same_rate_enabled", "search"]


def words(value: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", value.casefold()))


def business_date(value: date | datetime | None) -> date:
    if isinstance(value, datetime):
        return to_utc(value).date()
    return value or now().date()


def rank(query: str, title: str, section: str, body: str, similarity: float) -> float:
    terms = words(query)
    if not terms:
        return 0.0
    heading = words(section) | words(title)
    overlap = len(terms & (heading | words(body))) / len(terms)
    if not overlap and similarity < 0.4:
        return 0.0
    if query.strip().casefold() == section.casefold():
        return 1.0
    return round(0.5 * overlap + 0.2 * len(terms & heading) / len(terms) + 0.3 * max(0, min(1, similarity)), 6)


async def search(
    query: str, kind: Kind | None = None, effective_at: date | datetime | None = None, k: int = 6
) -> list[KbHit]:
    ctx = tenancy.current()
    if not 1 <= k <= 50 or len(query) > 500 or not words(query):
        raise ProblemError("validation_failed", detail="Provide a search phrase and a limit between 1 and 50.")
    day = business_date(effective_at)
    (vector,) = await get_embedder().embed([query.strip()])
    d, c = KbDocumentRow, KbChunkRow
    distance = c.embedding.cosine_distance(vector)
    stmt = (
        select(d, c.id, c.section, c.text, distance)
        .join(c, c.document_id == d.id)
        .where(
            c.agency_scope.is_not_distinct_from(d.agency_scope),
            d.effective_from <= day,
            or_(d.effective_to.is_(None), d.effective_to > day),
        )
    )
    if not ctx.is_staff:
        stmt = stmt.where(or_(d.agency_scope.is_(None), d.agency_scope == ctx.agency_id))
    if kind:
        stmt = stmt.where(d.kind == kind)
    # Exact vector distances over this small catalog preserve rare keyword matches.
    async with db.session() as session:
        rows = (await session.execute(stmt)).all()
    hits = []
    for doc, chunk_id, section, body, dist in rows:
        score = rank(query, doc.title, section, body, 1.0 - dist)
        if score > 0:
            source = SourceRef(
                kind="policy_kb",
                ref=section,
                label=f"{doc.source_label} · {doc.version} · effective {doc.effective_from}",
                as_of=now(),
            )
            hits.append(
                KbHit(
                    chunk_id=chunk_id,
                    document_id=doc.id,
                    title=doc.title,
                    section=section,
                    text=body,
                    score=score,
                    version=doc.version,
                    effective_from=doc.effective_from,
                    source=source,
                )
            )
    return sorted(hits, key=lambda h: (-h.score, h.chunk_id))[:k]


def current_rule(code: str) -> Select[PolicyRuleRow]:
    return select(PolicyRuleRow).where(PolicyRuleRow.code == code, PolicyRuleRow.effective_from <= now().date())


async def get_rule(code: str) -> PolicyRule:
    tenancy.current()
    async with db.session() as session:
        row = await session.scalar(current_rule(code))
        if row is None:
            raise not_found("policy rule")
        return PolicyRule.model_validate(row)


async def same_rate_enabled(session: AsyncSession) -> bool:
    """Use the same transaction as pricing. Missing or malformed policy never authorizes a change."""
    row = await session.scalar(current_rule("retention.date_change.same_rate"))
    return row is not None and isinstance(row.rule, dict) and row.rule.get("enabled") is True
