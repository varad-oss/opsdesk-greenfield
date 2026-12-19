"""Document references used by other modules. File contents stay in Documents."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core.errors import not_found
from opsdesk.documents.models import DocumentRow


async def check_evidence(session: AsyncSession, agency_id: str, ids: list[str]) -> None:
    if not ids:
        return
    found = await session.scalars(
        select(DocumentRow.id).where(DocumentRow.agency_id == agency_id, DocumentRow.id.in_(ids))
    )
    if set(found) != set(ids):
        raise not_found("document")
