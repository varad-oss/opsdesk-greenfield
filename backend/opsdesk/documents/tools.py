"""Stable JSON boundary for M1's document analyst and its independent validation model."""

from typing import Any

from pydantic import BaseModel, ConfigDict

from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.tools import ToolContext, ToolOutput, ToolResult, ToolSpec, guarded
from opsdesk.core.types import SourceRef
from opsdesk.documents import public
from opsdesk.documents.schemas import AnalyzeInput, DocumentAnalysis

READERS: frozenset[Role] = STAFF_ROLES | {"agency_user", "system"}


class ById(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str


class Analyze(ById, AnalyzeInput):
    pass


async def _read(ctx: ToolContext, data: ById) -> ToolOutput[DocumentAnalysis]:
    result = (
        await public.analyze(data.document_id, data.booking_ref, data.issue_hint)
        if isinstance(data, Analyze)
        else await public.get_analysis(data.document_id)
    )
    source = SourceRef(
        kind="uploaded_document", ref=result.document_id, label="Uploaded evidence", as_of=result.created_at
    )
    return ToolOutput(result, f"{result.doc_type}: {len(result.discrepancies)} discrepancies", [source])


async def handle(ctx: ToolContext, data: ById) -> ToolResult[Any]:
    result = await guarded(READERS, _read)(ctx, data)
    if result.ok and result.data is not None:
        return result.model_copy(update={"data": result.data.model_dump(mode="json")})
    return result


TOOLS = [
    ToolSpec(
        name="documents.analyze_document",
        description="Extract and compare uploaded evidence with a booking.",
        input_model=Analyze,
        output_model=DocumentAnalysis,
        owner="M3",
        side_effect="compute",
        idempotent=True,
        source_kind="uploaded_document",
        allowed_roles=READERS,
        handler=handle,
    ),
    ToolSpec(
        name="documents.get_analysis",
        description="Read the latest analysis of an uploaded document.",
        input_model=ById,
        output_model=DocumentAnalysis,
        owner="M3",
        side_effect="read",
        idempotent=True,
        source_kind="uploaded_document",
        allowed_roles=READERS,
        handler=handle,
    ),
]
