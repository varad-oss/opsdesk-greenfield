"""Sign-in, roles, presence and agency isolation (M2-02)."""

from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from typing import get_args

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from opsdesk.core import db, tenancy, time
from opsdesk.core.errors import ProblemError
from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.testing import DEMO_PRINCIPALS, T0, auth_headers
from opsdesk.iam import demo_users, public, service
from opsdesk.iam.seed import DEMO_PASSWORD

ALL_USERS = {user.id: user for user in demo_users.USERS}


@pytest.fixture(autouse=True)
async def seeded(migrated_db: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    monkeypatch.setattr(service, "limiter", service.FailureLimiter())
    await demo_users.load()
    yield
    await db.dispose_engine()


@pytest.fixture
def clock() -> Iterator[None]:
    with time.frozen(T0):
        yield


async def sign_in(api: httpx.AsyncClient, email: str, password: str = DEMO_PASSWORD) -> httpx.Response:
    return await api.post("/auth/login", json={"email": email, "password": password})


def test_the_seed_covers_exactly_the_contract_users() -> None:
    assert set(ALL_USERS) == {p.user_id for p in DEMO_PRINCIPALS.values()}
    assert len(ALL_USERS) == 14


@pytest.mark.parametrize("name", DEMO_PRINCIPALS)
async def test_every_demo_user_can_sign_in(api: httpx.AsyncClient, name: str) -> None:
    expected = DEMO_PRINCIPALS[name]
    response = await sign_in(api, ALL_USERS[str(expected.user_id)].email)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["principal"] == expected.model_dump()
    me = await api.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json() == expected.model_dump()


async def test_wrong_password_and_unknown_email_look_the_same(api: httpx.AsyncClient) -> None:
    wrong = await sign_in(api, "priya@monsoontrails.example", "nope")
    unknown = await sign_in(api, "nobody@monsoontrails.example")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]


async def test_email_is_not_case_sensitive(api: httpx.AsyncClient) -> None:
    assert (await sign_in(api, " Priya@MonsoonTrails.example ")).status_code == 200


async def test_repeated_failures_are_limited_for_that_account_only(clock: None, api: httpx.AsyncClient) -> None:
    for _ in range(service.MAX_FAILURES):
        assert (await sign_in(api, "anita@tbo-ops.example", "nope")).status_code == 401
    blocked = await sign_in(api, "anita@tbo-ops.example")
    assert (blocked.status_code, blocked.json()["code"]) == (429, "rate_limited")
    assert (await sign_in(api, "omar@tbo-ops.example")).status_code == 200
    with time.frozen(T0 + service.FAILURE_WINDOW + timedelta(seconds=1)):
        assert (await sign_in(api, "anita@tbo-ops.example")).status_code == 200


STAFF_ONLY = [("GET", "/agencies"), ("GET", "/users"), ("GET", "/presence"), ("GET", "/presence/me")]


@pytest.mark.parametrize("name", DEMO_PRINCIPALS)
async def test_the_directory_is_for_staff_only(api: httpx.AsyncClient, name: str) -> None:
    principal = DEMO_PRINCIPALS[name]
    expected = 200 if principal.role in STAFF_ROLES else 403
    for method, path in STAFF_ONLY:
        assert (await api.request(method, path, headers=auth_headers(principal))).status_code == expected, path
        assert (await api.request(method, path)).status_code == 401
    if expected == 403:
        denied = await api.put("/presence/me", json={"status": "online"}, headers=auth_headers(principal))
        assert denied.status_code == 403


def test_the_role_list_is_the_one_tested_here() -> None:
    assert {p.role for p in DEMO_PRINCIPALS.values()} == set(get_args(Role)) - {"system"}


async def test_users_can_be_filtered_and_paged(api: httpx.AsyncClient) -> None:
    headers = auth_headers(DEMO_PRINCIPALS["vikram"])
    found = await api.get("/users", params={"role": "ops_agent", "region": "middle_east"}, headers=headers)
    assert [u["id"] for u in found.json()["items"]] == ["usr_anita", "usr_omar"]
    assert "password" not in found.text

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params = {"limit": "5"} | ({"cursor": cursor} if cursor else {})
        page = (await api.get("/users", params=params, headers=headers)).json()
        seen += [u["id"] for u in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == sorted(ALL_USERS)


async def test_presence_changes_only_for_the_caller(api: httpx.AsyncClient) -> None:
    headers = auth_headers(DEMO_PRINCIPALS["omar"])
    assert (await api.get("/presence/me", headers=headers)).json()["status"] == "offline"
    assert (await api.put("/presence/me", json={"status": "away"}, headers=headers)).json()["status"] == "away"
    everyone = {p["user_id"]: p["status"] for p in (await api.get("/presence", headers=headers)).json()}
    assert (everyone["usr_omar"], everyone["usr_anita"], len(everyone)) == ("away", "online", 8)
    assert (await api.put("/presence/me", json={"status": "asleep"}, headers=headers)).status_code == 422


async def test_an_agency_cannot_see_another_agency_or_its_users() -> None:
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        assert (await public.get_agency("agy_mns")).name == "Monsoon Trails"
        assert (await public.get_user("usr_priya_mns")).role == "agency_user"
        for lookup in (public.get_agency("agy_bnr"), public.get_user("usr_arjun_bnr"), public.get_user("usr_anita")):
            with pytest.raises(ProblemError) as caught:
                await lookup
            assert caught.value.code == "not_found"
        assert await public.list_staff() == []
        assert await public.list_presence() == []


async def test_staff_lookup_by_role_and_region() -> None:
    with tenancy.use(DEMO_PRINCIPALS["esha"]):
        assert len(await public.list_staff()) == 8
        assert [u.id for u in await public.list_staff("ops_agent", "india")] == ["usr_rahul"]
        assert await public.list_staff("agency_user") == []


async def test_the_app_role_cannot_read_hashes_or_change_accounts() -> None:
    for statement in (
        "SELECT password_hash FROM iam.app_user",
        "UPDATE iam.app_user SET role = 'admin' WHERE id = 'usr_anita'",
        "DELETE FROM iam.agency",
    ):
        with tenancy.use(DEMO_PRINCIPALS["admin"]), pytest.raises(DBAPIError, match="permission denied"):
            async with db.session() as session:
                await session.execute(text(statement))


async def test_seeding_twice_keeps_one_copy_and_restores_presence(api: httpx.AsyncClient) -> None:
    headers = auth_headers(DEMO_PRINCIPALS["anita"])
    await api.put("/presence/me", json={"status": "offline"}, headers=headers)
    await demo_users.load()
    assert (await api.get("/presence/me", headers=headers)).json()["status"] == "online"
    assert len((await api.get("/users", headers=headers)).json()["items"]) == 14
