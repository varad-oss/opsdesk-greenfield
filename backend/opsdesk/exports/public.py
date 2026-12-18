"""Facade other modules may import: the exports DTOs (contract §8.4)."""

from typing import Any, Literal

from pydantic import BaseModel

from opsdesk.core.time import UtcDatetime


class ExportJob(BaseModel):
    id: str
    format: Literal["csv", "ndjson"]
    filters: dict[str, Any]
    state: Literal["running", "done", "failed"]
    row_count: int | None = None
    created_at: UtcDatetime
