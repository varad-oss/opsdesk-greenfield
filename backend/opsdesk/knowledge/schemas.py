"""Contract §8.8. Effective dates follow the UTC business calendar."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from opsdesk.core.types import SourceRef

type Kind = Literal["policy", "sop", "supplier_terms", "faq", "regulation"]


class KbDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)

    id: str = Field(pattern=r"^kbd_[0-9A-Za-z_]{3,36}$")
    title: str
    kind: Kind
    version: str
    effective_from: date
    effective_to: date | None = None
    agency_scope: str | None = None
    source_label: str

    @model_validator(mode="after")
    def check_window(self) -> "KbDocument":
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("The end date must follow the start date.")
        return self


class KbHit(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    section: str
    text: str
    score: float
    version: str
    effective_from: date
    source: SourceRef


class PolicyRule(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    version: str
    effective_from: date
    description: str
    rule: dict[str, Any]
