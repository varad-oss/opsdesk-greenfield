"""Raw SQL uses the app role so the test exercises PostgreSQL policies directly."""

from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS


async def test_participating_supplier_only(session):
    async def assume(name):
        with tenancy.use(DEMO_PRINCIPALS[name]):
            await db.apply_tenant_settings(session)

    await assume("anita")
    await session.execute(
        text("""
        INSERT INTO supply.side_conversation(id,agency_id,ticket_id,subject,status,created_by)
        VALUES ('sdc_testscope','agy_mns','tkt_10988','Refund update','open','{}')
        """)
    )
    await session.execute(
        text("""
        INSERT INTO supply.side_participant(id,agency_id,side_conversation_id,kind,ref,display_name,added_at)
        VALUES ('participant_testscope','agy_mns','sdc_testscope','supplier','sup_lotus_bay','Lotus Bay',now())
        """)
    )
    await session.execute(
        text("""
        INSERT INTO supply.side_message(id,agency_id,side_conversation_id,author,body)
        VALUES ('sdm_testscope','agy_mns','sdc_testscope','{}','Waiting for release')
        """)
    )
    for name, expected in [("anita", 1), ("sup_lotus", 1), ("sup_azure", 0), ("priya_mns", 0), ("arjun_bnr", 0)]:
        await assume(name)
        for table, key in [
            ("side_conversation", "id"),
            ("side_participant", "side_conversation_id"),
            ("side_message", "side_conversation_id"),
        ]:
            assert (
                await session.scalar(text(f"select count(*) from supply.{table} where {key}='sdc_testscope'"))
                == expected
            )
