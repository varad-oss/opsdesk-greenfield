"""Cursor pagination (contract §4.4)."""

import base64
import binascii
import json
from typing import Annotated, Any

from fastapi import Query
from pydantic import BaseModel

from opsdesk.core.errors import FieldError, ProblemError


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


class PageParams(BaseModel):
    """Usage: page: Annotated[PageParams, Query()]"""

    limit: Annotated[int, Query(ge=1, le=200)] = 50
    cursor: str | None = None


def encode_cursor(*key: str | int) -> str:
    return base64.urlsafe_b64encode(json.dumps(key).encode()).decode().rstrip("=")


def decode_cursor(cursor: str, parts: int) -> list[Any]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        key = json.loads(raw)
        if not isinstance(key, list) or len(key) != parts:
            raise ValueError("unexpected cursor shape")
        if not all(isinstance(p, str | int) and not isinstance(p, bool) for p in key):
            raise ValueError("unexpected cursor value")
    except (binascii.Error, ValueError, UnicodeError) as exc:
        raise ProblemError(
            "validation_failed", errors=[FieldError(field="query.cursor", message="Invalid cursor")]
        ) from exc
    return key
