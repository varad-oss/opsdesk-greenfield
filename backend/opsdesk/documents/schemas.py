"""Document contracts (§8.9). Only typed, masked facts leave the extraction boundary."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import SourceRef

DocType = Literal[
    "airline_cancellation_notice",
    "e_ticket",
    "hotel_voucher",
    "invoice",
    "medical_certificate",
    "passport_bio_page",
    "visa_letter",
    "other",
]
Mime = Literal["application/pdf", "image/png", "image/jpeg"]


class Document(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    agency_id: str
    uploaded_by: str
    filename: str
    mime: Mime
    size_bytes: int
    sha256: str
    status: Literal["uploaded", "analyzing", "analyzed", "failed"]
    created_at: UtcDatetime


class AnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    booking_ref: str | None = Field(None, pattern=r"^TBOH-\d{6}$")
    issue_hint: str | None = Field(None, max_length=500)


class Relevance(BaseModel):
    issue_hint: str | None = None
    relevant: bool
    reason: str


class ExtractedField(BaseModel):
    value: str | int | float | None
    confidence: float = Field(ge=0, le=1)
    page: int | None = None
    masked: bool = False


class ValidationCheck(BaseModel):
    check: str
    status: Literal["pass", "fail", "warn", "unknown"]
    expected: str | None = None
    found: str | None = None
    source: SourceRef


class Signal(BaseModel):
    signal: str
    severity: Literal["info", "warn"]
    detail: str


class DocumentAnalysis(BaseModel):
    id: str
    document_id: str
    doc_type: DocType
    doc_type_confidence: float = Field(ge=0, le=1)
    relevance: Relevance
    fields: dict[str, ExtractedField]
    checks: list[ValidationCheck]
    discrepancies: list[str]
    authenticity_signals: list[Signal]
    suspected_instructions: bool
    extraction_method: Literal["text_layer", "vision", "ocr"]
    model: str | None = None
    created_at: UtcDatetime
