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


def paginate[T](items: list[T], page: PageParams) -> Page[T]:
    """Pages a list that is already in memory. Database queries page with a key cursor instead."""
    start = 0
    if page.cursor:
        start = decode_cursor(page.cursor, 1)[0]
        if not isinstance(start, int) or start < 0:
            raise ProblemError("validation_failed", errors=[FieldError(field="query.cursor", message="Invalid cursor")])
    end = start + page.limit
    return Page(items=items[start:end], next_cursor=encode_cursor(end) if end < len(items) else None)
