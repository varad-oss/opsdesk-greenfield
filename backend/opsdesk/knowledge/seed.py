"""Persist the named scenario documents, replacing their sections in one transaction."""

from typing import Any

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from opsdesk.ai.public import DIMS, get_embedder
from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.knowledge.catalog import KnowledgeSection, parse
from opsdesk.knowledge.models import KbChunkRow, KbDocumentRow, PolicyRuleRow


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    if "knowledge" not in scenario.sections:
        return
    section = KnowledgeSection.model_validate(scenario.sections["knowledge"])
    chunks, rules = parse(section, ctx.now.date())
    if not chunks:
        return
    documents = {c.document.id: c.document for c in chunks}
    agencies = {agency.id for agency in scenario.agencies}
    if any(d.agency_scope is not None and d.agency_scope not in agencies for d in documents.values()):
        raise ValueError("Unknown agency in knowledge metadata")
    vectors = await get_embedder().embed([c.for_embedding() for c in chunks])
    if len(vectors) != len(chunks) or any(len(v) != DIMS for v in vectors):
        raise ValueError("Invalid knowledge embeddings")

    async def upsert(table: type[Any], rows: list[dict[str, Any]]) -> None:
        stmt = insert(table).values(rows)
        updates = {key: stmt.excluded[key] for key in rows[0] if key != "id"}
        await ctx.session.execute(
            stmt.on_conflict_do_update(index_elements=["id"], set_=updates | {"updated_at": ctx.now})
        )

    await upsert(KbDocumentRow, [doc.model_dump() for doc in documents.values()])
    await ctx.session.execute(delete(KbChunkRow).where(KbChunkRow.document_id.in_(list(documents))))
    await ctx.session.execute(
        insert(KbChunkRow),
        [
            dict(
                id=c.id,
                agency_scope=c.document.agency_scope,
                document_id=c.document.id,
                section=c.section,
                text=c.text,
                embedding=vector,
            )
            for c, vector in zip(chunks, vectors, strict=True)
        ],
    )
    if rules:
        await upsert(PolicyRuleRow, [rule.model_dump() for rule in rules])
