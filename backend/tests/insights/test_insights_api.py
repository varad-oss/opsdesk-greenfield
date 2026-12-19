from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.core import db, tenancy
from opsdesk.core.config import get_settings
from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.core.time import frozen, now
from opsdesk.insights.jobs import JOBS
from opsdesk.insights.seed import seed

NEW = {"requester_id": "usr_wei_mrl", "agency_id": "agy_mrl", "description": "Please check.", "created_via": "portal"}


@pytest.fixture(autouse=True)
async def clean(demo_world: None) -> None:
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with AsyncSession(engine) as session, session.begin():
        await seed(SeedContext(session=session, now=now()), Scenario(name="none", t0=now(), agencies=[], users=[]))
    await engine.dispose()


@pytest.fixture
def start(clean: None) -> Iterator[datetime]:
    at = now()
    with frozen(at):
        yield at


async def themes(api: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
    response = await api.get("/insights/themes", params={"window": "7d"}, headers=as_user("vikram"))
    assert response.status_code == 200, response.text
    return {theme["label"]: theme for theme in response.json()}


async def create(api: httpx.AsyncClient, title: str, intent_code: str | None = None) -> str:
    headers = as_user("wei_mrl") | {"Idempotency-Key": uuid4().hex}
    response = await api.post("/tickets", json=NEW | {"title": title, "intent_code": intent_code}, headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def recompute() -> None:
    with tenancy.use(tenancy.system_principal()):  # as the job runner does
        await JOBS[0].handler({})


async def test_managers_see_the_week_s_themes_with_sample_tickets(api: httpx.AsyncClient) -> None:
    found = await themes(api)
    assert set(found) == {"refund delay", "airspace disruption", "name correction", "overbooking"}
    for theme in found.values():
        page = (await api.get(f"/insights/themes/{theme['id']}/tickets", headers=as_user("esha"))).json()
        assert [t["id"] for t in page["items"]] == theme["sample_ticket_ids"]
        assert (theme["ticket_count_7d"], theme["trend"], theme["created_by"]) == (1, "up", "human")
        assert theme["description"]
    assert (await api.get("/insights/themes", headers=as_user("anita"))).status_code == 403
    assert (await api.get("/insights/themes", headers=as_user("priya_mns"))).status_code == 403
    assert (await api.get("/insights/themes/thm_missing/tickets", headers=as_user("vikram"))).status_code == 404


async def test_the_biggest_theme_is_first_and_the_trend_compares_two_weeks(
    api: httpx.AsyncClient, start: datetime
) -> None:
    with frozen(start - timedelta(days=9)):
        old = [await create(api, "Name is misspelt", "amendment_name") for _ in range(2)]
    for _ in range(6):
        await create(api, "The invoice is missing", "invoice_request")
    await recompute()
    response = await api.get("/insights/themes", headers=as_user("vikram"))
    first = response.json()[0]
    assert (first["id"], first["ticket_count_7d"], first["trend"]) == ("thm_invoice_request", 6, "up")
    assert len(first["sample_ticket_ids"]) == 5
    names = (await themes(api))["name correction"]
    assert (names["ticket_count_7d"], names["trend"]) == (1, "down")
    page = (await api.get("/insights/themes/thm_name_correction/tickets", headers=as_user("vikram"))).json()
    assert not {t["id"] for t in page["items"]} & set(old)  # the list matches the count


async def test_the_tickets_of_a_theme_are_paged(api: httpx.AsyncClient, start: datetime) -> None:
    made = {await create(api, "The invoice is missing", "invoice_request") for _ in range(3)}
    await recompute()
    url, seen, cursor = "/insights/themes/thm_invoice_request/tickets", [], None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (await api.get(url, params=params, headers=as_user("vikram"))).json()
        seen += [t["id"] for t in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert len(seen) == 3 and set(seen) == made


async def test_the_job_groups_tickets_and_keeps_what_people_chose(api: httpx.AsyncClient) -> None:
    ticket = await create(api, "Name is misspelt", "amendment_name")
    unclear = await create(api, "Hello", "other")
    before = (await api.get("/tickets/tkt_10988", headers=as_user("vikram"))).json()
    await recompute()

    async def theme_ids(ticket_id: str) -> list[str]:
        return list((await api.get(f"/tickets/{ticket_id}", headers=as_user("vikram"))).json()["theme_ids"])

    assert await theme_ids(ticket) == ["thm_name_correction"]  # an existing theme with the same name is reused
    assert await theme_ids(unclear) == []
    after = (await api.get("/tickets/tkt_10988", headers=as_user("vikram"))).json()
    assert after == before and after["theme_ids"] == ["thm_refund_delay"]
    # A corrected type moves the job's own choice.
    change = await api.patch(f"/tickets/{ticket}", json={"intent_code": "invoice_request"}, headers=as_user("vikram"))
    assert change.status_code == 200, change.text
    await recompute()
    assert await theme_ids(ticket) == ["thm_invoice_request"]
    assert (await themes(api))["Invoice request"]["created_by"] == "ai"


async def test_the_job_announces_the_themes(api: httpx.AsyncClient) -> None:
    async with db.session() as session:
        await session.execute(text("DELETE FROM platform.outbox_event"))
    await recompute()
    async with db.session() as session:
        rows = (await session.execute(text("SELECT type, agency_id, data FROM platform.outbox_event"))).all()
    assert [(row.type, row.agency_id) for row in rows] == [("insights.themes.recomputed", None)]
    assert "thm_refund_delay" in rows[0].data["theme_ids"]


async def test_a_lead_links_a_theme_to_product_work(api: httpx.AsyncClient) -> None:
    url, body = "/insights/themes/thm_refund_delay/product-link", {"system": "jira", "key_or_url": "PAY-12"}
    assert (await api.post(url, json=body, headers=as_user("esha"))).status_code == 403
    assert (await api.post(url, json=body, headers=as_user("vikram"))).json()["key_or_url"] == "PAY-12"
    await api.post(url, json=body | {"key_or_url": "PAY-13"}, headers=as_user("vikram"))
    await db.dispose_engine()  # kept in the database, not in memory
    link = (await themes(api))["refund delay"]["product_link"]
    assert (link["key_or_url"], link["created_by"]["id"]) == ("PAY-13", "usr_vikram")
    missing = await api.post("/insights/themes/thm_missing/product-link", json=body, headers=as_user("vikram"))
    assert missing.status_code == 404
    unsafe = {"system": "url", "key_or_url": "javascript:alert(1)"}
    assert (await api.post(url, json=unsafe, headers=as_user("vikram"))).status_code == 422


async def test_agencies_cannot_read_product_links_or_other_tickets_themes(api: httpx.AsyncClient) -> None:
    await create(api, "The invoice is missing", "invoice_request")
    await recompute()
    body = {"system": "jira", "key_or_url": "PAY-12"}
    await api.post("/insights/themes/thm_refund_delay/product-link", json=body, headers=as_user("vikram"))
    seen = {}
    for user in ("priya_mns", "vikram"):
        with tenancy.use(DEMO_PRINCIPALS[user]):
            async with db.session() as session:
                links = await session.scalar(text("SELECT count(*) FROM insights.product_link"))
                agencies = set(await session.scalars(text("SELECT agency_id FROM insights.ticket_theme")))
        seen[user] = (links, agencies)
    assert seen["priya_mns"] == (0, {"agy_mns"})
    assert seen["vikram"][0] == 1 and seen["vikram"][1] > {"agy_mns", "agy_mrl"}


async def test_recompute_returns_a_job(api: httpx.AsyncClient) -> None:
    assert (await api.post("/insights/recompute", headers=as_user("vikram"))).json()["job_id"].startswith("job_")
    assert (await api.post("/insights/recompute", headers=as_user("esha"))).status_code == 403
    assert [spec.kind for spec in JOBS] == ["insights.recompute"]
