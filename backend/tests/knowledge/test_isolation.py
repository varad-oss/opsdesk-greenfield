from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS


async def test_kb_scope_and_dimensions(owner_session):
    # The KB is populated by the owner. Insert and read in one transaction under different roles.
    await owner_session.execute(
        text("""
        INSERT INTO knowledge.kb_document
        (id,agency_scope,title,kind,version,effective_from,source_label)
        VALUES ('kbd_private','agy_mns','Agency terms','policy','v1',CURRENT_DATE,'Demo'),
               ('kbd_shared',NULL,'Global terms','policy','v1',CURRENT_DATE,'Demo')
        """)
    )
    await owner_session.execute(
        text("""
        INSERT INTO knowledge.kb_chunk(id,agency_scope,document_id,section,text,embedding)
        SELECT id,agency_scope,id,'Terms','Refund terms',array_fill(0.1::real,ARRAY[384])::vector
        FROM knowledge.kb_document WHERE id IN ('kbd_private','kbd_shared')
        """)
    )
    await owner_session.execute(text("SET LOCAL ROLE opsdesk_app"))
    for name, count in [("priya_mns", 2), ("arjun_bnr", 1), ("anita", 2)]:
        with tenancy.use(DEMO_PRINCIPALS[name]):
            await db.apply_tenant_settings(owner_session)
            for table in ("kb_document", "kb_chunk"):
                assert (
                    await owner_session.scalar(
                        text(f"select count(*) from knowledge.{table} where id in ('kbd_private','kbd_shared')")
                    )
                    == count
                )
