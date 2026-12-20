"""Document facade. Infer agency from authentication or a visible ticket, never from file metadata."""

import asyncio
import hashlib

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.cases import public as cases
from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.events import publish
from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.documents import files
from opsdesk.documents.events import DocumentAnalyzed
from opsdesk.documents.models import DocumentAnalysisRow, DocumentRow
from opsdesk.documents.schemas import Document as Document
from opsdesk.documents.schemas import DocumentAnalysis as DocumentAnalysis
from opsdesk.documents.validate import assess
from opsdesk.travel import public as travel


async def check_evidence(session: AsyncSession, agency_id: str, ids: list[str]) -> None:
    if not ids:
        return
    found = await session.scalars(
        select(DocumentRow.id).where(DocumentRow.agency_id == agency_id, DocumentRow.id.in_(ids))
    )
    if set(found) != set(ids):
        raise not_found("document")


async def upload(raw: bytes, filename: str | None, declared: str | None, ticket_id: str | None = None) -> Document:
    principal = tenancy.current().principal
    if not principal.user_id or not (principal.is_staff or principal.role == "agency_user"):
        raise ProblemError("forbidden")
    agency = principal.agency_id
    if ticket_id:
        agency = (await cases.get_ticket(ticket_id)).agency_id
    if not agency:
        raise ProblemError("validation_failed", detail="Staff uploads require a ticket.")
    mime = await asyncio.to_thread(files.inspect_file, raw, declared)
    digest = hashlib.sha256(raw).hexdigest()
    async with cases.transaction() as session:
        stmt = (
            insert(DocumentRow)
            .values(
                id=new_id("doc"),
                agency_id=agency,
                uploaded_by=principal.user_id,
                filename=files.display_name(filename),
                mime=mime,
                size_bytes=len(raw),
                sha256=digest,
                status="uploaded",
                created_at=now(),
            )
            .on_conflict_do_nothing(index_elements=["agency_id", "sha256"])
        )
        await session.execute(stmt)
        row = await session.scalar(select(DocumentRow).filter_by(agency_id=agency, sha256=digest))
        if not row:
            raise not_found("document")
        await asyncio.to_thread(files.store, agency, digest, raw)
        if ticket_id:
            await cases.add_message(
                ticket_id,
                "internal" if principal.is_staff else "public",
                "Document attached.",
                attachment_document_ids=[row.id],
            )
        return Document.model_validate(row)


async def get(document_id: str) -> Document:
    async with db.session() as session:
        row = await session.get(DocumentRow, document_id)
        if not row:
            raise not_found("document")
        return Document.model_validate(row)


async def content(doc: Document) -> bytes:
    return await asyncio.to_thread(files.read, doc.agency_id, doc.sha256)


async def _latest(session: AsyncSession, document_id: str) -> DocumentAnalysisRow | None:
    return await session.scalar(
        select(DocumentAnalysisRow)
        .filter_by(document_id=document_id)
        .order_by(DocumentAnalysisRow.created_at.desc(), DocumentAnalysisRow.id.desc())
        .limit(1)
    )


async def get_analysis(document_id: str) -> DocumentAnalysis:
    async with db.session() as session:
        row = await _latest(session, document_id)
        if row is None:
            raise not_found("analysis")
        return DocumentAnalysis.model_validate(row.details["analysis"])


async def analyze(document_id: str, booking_ref: str | None = None, issue_hint: str | None = None) -> DocumentAnalysis:
    doc = await get(document_id)
    booking = await travel.get_booking(booking_ref) if booking_ref else None
    if booking and booking.agency_id != doc.agency_id:
        raise not_found("booking")
    basis = (
        booking.model_dump_json(include={"booking_ref", "items", "agency_notes", "paid", "travellers"})
        if booking
        else ""
    )
    fingerprint = hashlib.sha256((basis + "\n" + (issue_hint or "")).encode()).hexdigest()
    async with db.session() as session:
        row = await session.get(DocumentRow, document_id, with_for_update=True)
        if not row:
            raise not_found("document")
        if row.sha256 != doc.sha256:
            raise ProblemError(
                "conflict", detail="The evidence changed during analysis. Retry with the current document."
            )
        prior = await _latest(session, document_id)
        if prior and prior.details.get("basis") == fingerprint:
            return DocumentAnalysis.model_validate(prior.details["analysis"])
        try:
            pages = await asyncio.to_thread(files.pages, await content(doc), doc.mime)
            analysis = await assess(document_id, pages, booking, issue_hint)
        except ProblemError as exc:
            failure = exc
            if not prior:
                row.status = "failed"
        else:
            row.status = "analyzed"
            session.add(
                DocumentAnalysisRow(
                    id=analysis.id,
                    agency_id=doc.agency_id,
                    document_id=document_id,
                    details={"basis": fingerprint, "analysis": analysis.model_dump(mode="json")},
                )
            )
            event = DocumentAnalyzed(
                document_id=document_id,
                analysis_id=analysis.id,
                doc_type=analysis.doc_type,
                discrepancy_count=len(analysis.discrepancies),
            )
            await publish(
                session,
                event.event_type,
                document_id,
                doc.agency_id,
                ActorRef.from_principal(tenancy.current().principal),
                event,
            )
            return analysis
    raise failure
