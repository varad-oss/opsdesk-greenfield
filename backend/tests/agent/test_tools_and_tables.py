from datetime import timedelta

import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.agent import public
from opsdesk.agent.models import SessionRow
from opsdesk.agent.testing import store
from opsdesk.agent.tools import TOOLS, NewHandoffBrief, ScheduleFollowUp
from opsdesk.core import db, tenancy, time
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.core.tools import ToolContext

TOOL = {t.name: t for t in TOOLS}


@pytest.fixture(autouse=True)
def fresh_store() -> None:
    store.cache_clear()


def ctx(user: str, key: str = "run_1:stp_1:tool") -> ToolContext:
    return ToolContext(
        principal=DEMO_PRINCIPALS[user].as_ai_agent(),
        run_id="run_1",
        step_id="stp_1",
        idempotency_key=key,
        trace_id="t",
        now=time.now(),
    )


def test_tool_catalog_matches_the_contract() -> None:
    assert set(TOOL) == {"agent.schedule_follow_up", "agent.create_handoff_brief"}
    for spec in TOOLS:
        assert spec.side_effect == "write" and spec.idempotent and spec.owner == "M1"


async def test_schedule_follow_up_is_idempotent_and_future_only() -> None:
    handler = TOOL["agent.schedule_follow_up"].handler
    due = time.now() + timedelta(hours=24)
    first = await handler(ctx("priya_mns"), ScheduleFollowUp(ticket_id="tkt_a", due_at=due, check="refund_status"))
    again = await handler(ctx("priya_mns"), ScheduleFollowUp(ticket_id="tkt_a", due_at=due, check="refund_status"))
    assert first.ok and first.data and again.data and first.data.id == again.data.id
    assert first.data.created_by["type"] == "ai_agent"

    late = ctx("priya_mns", "k2")
    past = await handler(late, ScheduleFollowUp(ticket_id="tkt_a", due_at=late.now, check="custom"))
    assert not past.ok and past.error and past.error.code == "validation_failed"

    supplier = await handler(ctx("sup_azure", "k3"), ScheduleFollowUp(ticket_id="tkt_a", due_at=due, check="custom"))
    assert not supplier.ok and supplier.error and supplier.error.code == "forbidden"


async def test_handoff_brief_is_idempotent_and_readable_through_public() -> None:
    handler = TOOL["agent.create_handoff_brief"].handler
    data = NewHandoffBrief(ticket_id="tkt_b", intent="refund_status", current_state="pending", confidence=0.7)
    first = await handler(ctx("anita"), data)
    again = await handler(ctx("anita"), data)
    assert first.data and again.data and first.data.id == again.data.id
    assert await public.get_brief("tkt_b") == first.data
    assert await public.get_brief("tkt_none") is None


async def test_agent_rows_are_isolated_by_agency(owner_session: AsyncSession, session: AsyncSession) -> None:
    await owner_session.execute(
        insert(SessionRow).values(
            id="ses_rls_test", agency_id="agy_mns", user_id="usr_priya_mns", status="active", ticket_ids=[]
        )
    )
    await owner_session.commit()
    try:
        for user, expected in (("priya_mns", 1), ("arjun_bnr", 0), ("anita", 1)):
            with tenancy.use(DEMO_PRINCIPALS[user]):
                await db.apply_tenant_settings(session)
                rows = (await session.execute(select(SessionRow.id).where(SessionRow.id == "ses_rls_test"))).all()
                assert len(rows) == expected, user
    finally:
        await owner_session.execute(SessionRow.__table__.delete().where(SessionRow.id == "ses_rls_test"))
        await owner_session.commit()
