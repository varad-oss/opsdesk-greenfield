"""An agency rates how a resolved ticket was handled (M2-21)."""

from typing import Any
from uuid import uuid4

import httpx
import pytest

from opsdesk.core.testing import as_user

pytestmark = pytest.mark.usefixtures("demo_world")


@pytest.fixture
async def path(api: httpx.AsyncClient) -> str:
    new = {"agency_id": "agy_bnr", "requester_id": "usr_arjun_bnr", "title": "Late check-in",
           "description": "The guest lands at night.", "created_via": "portal"}  # fmt: skip
    answer = await api.post("/tickets", json=new, headers=as_user("arjun_bnr") | {"Idempotency-Key": uuid4().hex})
    return f"/tickets/{answer.json()['id']}"


async def rate(api: httpx.AsyncClient, path: str, body: dict[str, Any], user: str = "arjun_bnr") -> httpx.Response:
    return await api.put(f"{path}/rating", json=body, headers=as_user(user))


async def resolve(api: httpx.AsyncClient, path: str) -> None:
    assert (await api.post(f"{path}/status", json={"to": "resolved"}, headers=as_user("anita"))).status_code == 200


async def test_the_rating_of_a_resolved_ticket_is_kept_and_shown_to_staff(api: httpx.AsyncClient, path: str) -> None:
    await resolve(api, path)
    assert (await api.get(f"{path}/rating", headers=as_user("anita"))).json() is None
    given = await rate(api, path, {"score": 4, "comment": "Quick answer"})
    assert given.status_code == 200, given.text
    for user in ("anita", "arjun_bnr"):
        seen = (await api.get(f"{path}/rating", headers=as_user(user))).json()
        assert (seen["score"], seen["comment"]) == (4, "Quick answer")
    history = (await api.get(f"{path}/timeline", headers=as_user("anita"))).json()["items"]
    assert [event["summary"] for event in history if event["type"] == "ticket.rated"] == ["Rated 4 out of 5"]


async def test_a_second_rating_replaces_the_first(api: httpx.AsyncClient, path: str) -> None:
    await resolve(api, path)
    await rate(api, path, {"score": 2, "comment": "Slow"})
    assert (await rate(api, path, {"score": 5})).status_code == 200
    seen = (await api.get(f"{path}/rating", headers=as_user("anita"))).json()
    assert (seen["score"], seen["comment"]) == (5, None)


async def test_an_unfinished_ticket_cannot_be_rated(api: httpx.AsyncClient, path: str) -> None:
    assert (await rate(api, path, {"score": 4})).status_code == 409


@pytest.mark.parametrize(("user", "status"), [("priya_mns", 404), ("anita", 403), ("sup_azure", 403)])
async def test_only_the_agency_itself_rates(api: httpx.AsyncClient, path: str, user: str, status: int) -> None:
    await resolve(api, path)
    assert (await rate(api, path, {"score": 1}, user)).status_code == status
    assert (await api.get(f"{path}/rating", headers=as_user("anita"))).json() is None


@pytest.mark.parametrize("score", [0, 6, 3.5])
async def test_the_score_is_a_whole_number_from_1_to_5(api: httpx.AsyncClient, path: str, score: float) -> None:
    await resolve(api, path)
    assert (await rate(api, path, {"score": score})).status_code == 422
