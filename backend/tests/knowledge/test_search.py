"""Real HTTP reads and tool calls against scoped PostgreSQL rows."""

from datetime import timedelta

import pytest
from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.scenario import SeedContext
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user, tool_context
from opsdesk.knowledge import public
from opsdesk.knowledge.seed import seed as seed_knowledge
from opsdesk.knowledge.tools import KNOWLEDGE_TOOLS
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.transactions import ledger
from opsdesk.transactions import public as transactions
from opsdesk.travel import public as travel

CODE = "waiver.force_majeure.airspace"


@pytest.fixture
async def world(migrated_db, frozen_clock):
    data = flagship(frozen_clock)
    await load(data)
    return data


async def test_exact_policy_with_provenance_and_repeat_seed(api, world, owner_session):
    headers = as_user("priya_mns")
    query = {"q": "airspace closure waiver"}
    response = await api.get("/knowledge/search", params=query, headers=headers)
    assert response.status_code == 200, response.text
    hit = response.json()[0]
    assert hit["section"] == hit["source"]["ref"] == CODE
    assert hit["source"]["kind"] == "policy_kb" and hit["version"] == "v1"
    assert hit["effective_from"] == "2025-01-01" and "2025-01-01" in hit["source"]["label"]
    assert "cancellation notice" in hit["text"]
    await seed_knowledge(SeedContext(session=owner_session, now=world.t0), world)
    await owner_session.commit()
    assert (await api.get("/knowledge/search", params=query, headers=headers)).json() == response.json()
    for code, values in world.sections["knowledge"]["rules"].items():
        result = await api.get("/knowledge/policies/" + code, headers=headers)
        assert result.status_code == 200 and result.json()["rule"] == values
    assert (await api.get("/knowledge/policies/unknown", headers=headers)).status_code == 404


async def test_filters_and_scope(api, world):
    path = "/knowledge/search"
    assert (await api.get(path, params={"q": "waiver"})).status_code == 401
    assert (await api.get("/knowledge/policies/" + CODE)).status_code == 401
    for name in ("priya_mns", "anita", "arjun_bnr", "sup_azure"):
        response = await api.get(path, params={"q": "monsoon", "kind": "faq"}, headers=as_user(name))
        assert response.status_code == 200
        private = name in ("priya_mns", "anita")
        assert [h["document_id"] for h in response.json()] == (["kbd_mns"] if private else [])
    headers = as_user("arjun_bnr")
    for when, expected in [
        ("2024-12-31", "kbd_refunds_archive"),
        ("2025-01-01", "kbd_refunds"),
        ("2025-01-01T00:30:00+01:00", "kbd_refunds_archive"),
    ]:
        result = await api.get(path, params={"q": "refund", "kind": "policy", "effective_at": when}, headers=headers)
        assert result.json()[0]["document_id"] == expected
    for params in (
        {"q": "   "},
        {"q": "A" * 501},
        {"q": "waiver", "kind": "bad"},
        {"q": "refund", "effective_at": "wrong"},
    ):
        assert (await api.get(path, params=params, headers=headers)).status_code == 422


async def test_tool_scope_and_rule_permissions(world):
    search, rule = KNOWLEDGE_TOOLS
    ctx = tool_context(DEMO_PRINCIPALS["arjun_bnr"])
    result = await search.handler(ctx, search.input_model(query="monsoon", kind="faq"))
    assert result.ok and not result.data.hits and not result.sources
    result = await rule.handler(ctx, rule.input_model(code=CODE))
    assert result.ok and result.data.rule["evidence_required"] and result.sources[0].ref == CODE
    with tenancy.use(ctx.principal):
        async with db.session() as session:
            assert not await session.scalar(
                text("SELECT has_table_privilege(current_user, 'knowledge.policy_rule', 'INSERT,UPDATE,DELETE')")
            )
        assert (await public.search(CODE, k=1))[0].score == 1


async def test_disabled_rule_blocks_offer_and_quote(world, frozen_clock):
    ref = "TBOH-418230"
    data = world.model_copy(deep=True)
    data.sections["knowledge"]["rules"]["retention.date_change.same_rate"]["enabled"] = False
    await load(data)
    try:
        with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
            assert await travel.find_alternatives(ref) == []
            with pytest.raises(ProblemError, match="policy_violation"):
                await transactions.quote(
                    "change_dates",
                    ref,
                    [],
                    {"check_in": (frozen_clock + timedelta(days=3)).date().isoformat()},
                    ledger.current_actor(),
                )
    finally:
        await load(world)
