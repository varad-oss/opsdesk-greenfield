from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from opsdesk.core import ids, time
from opsdesk.core.config import Settings
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.pagination import decode_cursor, encode_cursor
from opsdesk.core.tenancy import system_principal
from opsdesk.core.testing import DEMO_PRINCIPALS, T0
from opsdesk.core.time import UtcDatetime
from opsdesk.core.tools import ToolContext, ToolResult, ToolSpec
from opsdesk.core.types import ActorRef


def test_money_is_exact_and_refuses_floats() -> None:
    assert Money.rupees(55_200) - Money.rupees(18_400) == Money(amount_minor=3_680_000)
    assert Money.zero() < Money.rupees(1)
    with pytest.raises(ValidationError):
        Money(amount_minor=10.0)  # type: ignore[arg-type]


def test_ids_use_registered_prefixes() -> None:
    assert ids.is_id(ids.new_id("tkt"), "tkt")
    assert ids.is_id("usr_priya_mns")
    with pytest.raises(ValueError, match="unknown id prefix"):
        ids.new_id("zzz")


def test_timestamps_are_utc_with_z_and_never_naive() -> None:
    class Model(BaseModel):
        at: UtcDatetime

    dubai = datetime(2026, 12, 18, 14, 0, tzinfo=timezone(timedelta(hours=4)))
    assert Model(at=dubai).model_dump(mode="json") == {"at": "2026-12-18T10:00:00Z"}
    with pytest.raises(ValidationError):
        Model(at=datetime(2026, 12, 18))  # noqa: DTZ001


def test_the_clock_can_be_frozen() -> None:
    with time.frozen(T0):
        assert time.now() == T0
    assert time.now().tzinfo is UTC


def test_cursors_round_trip_and_reject_garbage() -> None:
    assert decode_cursor(encode_cursor("2026-12-18T00:00:00Z", "tkt_1"), 2) == [
        "2026-12-18T00:00:00Z",
        "tkt_1",
    ]
    for bad in ("!!!", "bnVsbA", encode_cursor("one")):
        with pytest.raises(ProblemError) as caught:
            decode_cursor(bad, 2)
        assert caught.value.code == "validation_failed"


def test_actor_records_who_the_agent_acts_for() -> None:
    actor = ActorRef.from_principal(DEMO_PRINCIPALS["priya_mns"].as_ai_agent())
    assert (actor.type, actor.on_behalf_of) == ("ai_agent", "usr_priya_mns")
    assert ActorRef.from_principal(system_principal()).type == "system"


class Empty(BaseModel):
    pass


async def _handler(ctx: ToolContext, data: Empty) -> ToolResult[Empty]:
    return ToolResult(ok=True, as_of=ctx.now, summary="done")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"side_effect": "transact", "requires_consent": True}, "never offered to the model"),
        ({"side_effect": "transact", "model_visible": False}, "requires_consent"),
        ({"side_effect": "write", "idempotent": False}, "must be idempotent"),
        ({"name": "BadName"}, "tool name"),
    ],
)
def test_unsafe_tools_cannot_be_declared(overrides: dict[str, object], message: str) -> None:
    spec: dict[str, object] = {
        "name": "travel.get_booking",
        "description": "Read one booking.",
        "input_model": Empty,
        "output_model": Empty,
        "side_effect": "read",
        "allowed_roles": {"agency_user"},
        "idempotent": True,
        "source_kind": "booking_system",
        "owner": "M3",
        "handler": _handler,
    }
    ToolSpec.model_validate(spec)
    with pytest.raises(ValidationError, match=message):
        ToolSpec.model_validate(spec | overrides)


def test_deployed_environments_need_a_private_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="OPSDESK_JWT_SECRET"):
        Settings(env="demo", jwt_secret="dev-only-change-me")


@pytest.mark.parametrize("value", [0.5, 1766000000, "1766000000", "0.5", "2026-12-18", "2026-12-18T08:30:00"])
def test_timestamps_must_be_iso_8601_with_an_offset(value: object) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(UtcDatetime).validate_python(value)
