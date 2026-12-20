"""Scoped multipart uploads, downloads and document analysis."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Response, UploadFile

from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.tenancy import STAFF_ROLES
from opsdesk.documents import files, public
from opsdesk.documents.schemas import AnalyzeInput, Document, DocumentAnalysis

router = APIRouter(prefix="/documents", tags=["documents"], responses=PROBLEM_RESPONSES)
read = Depends(require_roles(*STAFF_ROLES, "agency_user"))
compute = Depends(require_roles(*STAFF_ROLES, "agency_user", "system"))


@router.post(
    "",
    dependencies=[read],
    responses={415: {**PROBLEM_RESPONSES[422], "description": "Unsupported document type, content or size"}},
)
async def upload(file: Annotated[UploadFile, File()], ticket_id: str | None = None) -> Document:
    raw = await file.read(files.MAX_BYTES + 1)
    return await public.upload(raw, file.filename, file.content_type, ticket_id)


@router.get("/{document_id}", dependencies=[read])
async def get_document(document_id: str) -> Document:
    return await public.get(document_id)


@router.get(
    "/{document_id}/content",
    dependencies=[read],
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}},
)
async def content(document_id: str) -> Response:
    doc = await public.get(document_id)
    raw = await public.content(doc)
    return Response(
        raw,
        media_type=doc.mime,
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(doc.filename, safe=""),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{document_id}/analyze", dependencies=[compute])
async def analyze(document_id: str, body: AnalyzeInput) -> DocumentAnalysis:
    return await public.analyze(document_id, body.booking_ref, body.issue_hint)


@router.get("/{document_id}/analysis", dependencies=[read])
async def get_analysis(document_id: str) -> DocumentAnalysis:
    return await public.get_analysis(document_id)
