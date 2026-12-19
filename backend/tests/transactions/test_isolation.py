from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS


async def test_operation_and_consent_rls(session):
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        await db.apply_tenant_settings(session)
    await session.execute(
        text("""
        INSERT INTO transactions.operation(id,agency_id,booking_ref,quote_id,state,details)
        VALUES ('opn_scope1','agy_mns','TBOH-418230','qte_scope1','consented','{}')
        """)
    )
    await session.execute(
        text("""
        INSERT INTO transactions.consent(id,agency_id,operation_id,quote_hash,decision,details)
        VALUES ('cns_scope1','agy_mns','opn_scope1','test-hash','approved','{}')
        """)
    )
    for name, expected in [("esha", 1), ("sup_azure", 0), ("priya_mns", 1), ("arjun_bnr", 0)]:
        with tenancy.use(DEMO_PRINCIPALS[name]):
            await db.apply_tenant_settings(session)
            assert (
                await session.scalar(text("select count(*) from transactions.operation where id='opn_scope1'"))
                == expected
            )
            assert (
                await session.scalar(text("select count(*) from transactions.consent where id='cns_scope1'"))
                == expected
            )
