from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS


async def test_document_and_analysis_are_private(session):
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        await db.apply_tenant_settings(session)
    await session.execute(
        text("""
        INSERT INTO documents.document(id,agency_id,uploaded_by,filename,mime,size_bytes,sha256,status)
        VALUES ('doc_scope1','agy_mns','usr_priya_mns','notice.pdf','application/pdf',12,'hash1','analyzed')
        """)
    )
    await session.execute(
        text("""
        INSERT INTO documents.document_analysis(id,agency_id,document_id,details)
        VALUES ('dan_scope1','agy_mns','doc_scope1','{}')
        """)
    )
    for name, allowed in [("anita", 1), ("sup_lotus", 0), ("priya_mns", 1), ("arjun_bnr", 0)]:
        with tenancy.use(DEMO_PRINCIPALS[name]):
            await db.apply_tenant_settings(session)
            assert (
                await session.scalar(text("select count(*) from documents.document where id='doc_scope1'")) == allowed
            )
            assert (
                await session.scalar(
                    text("select count(*) from documents.document_analysis where document_id='doc_scope1'")
                )
                == allowed
            )
