"""The only clock (contract §4.3). Never call datetime.now() anywhere else."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, PlainSerializer

_frozen_at: datetime | None = None


def to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("naive datetimes are not allowed")
    return value.astimezone(UTC)


def now() -> datetime:
    return _frozen_at if _frozen_at is not None else datetime.now(UTC)


@contextmanager
def frozen(at: datetime) -> Iterator[None]:
    """Freeze the clock for the whole process (tests and seeding)."""
    global _frozen_at
    previous, _frozen_at = _frozen_at, to_utc(at)
    try:
        yield
    finally:
        _frozen_at = previous


def iso_z(value: datetime) -> str:
    return to_utc(value).isoformat().replace("+00:00", "Z")


# Use for every API/event timestamp: rejects naive values, stores UTC, serialises with a trailing Z.
UtcDatetime = Annotated[datetime, AfterValidator(to_utc), PlainSerializer(iso_z, return_type=str, when_used="json")]
