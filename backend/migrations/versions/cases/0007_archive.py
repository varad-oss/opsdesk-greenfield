"""Closed tickets that left the working table (contract §9.2). Exports read both tables."""

from alembic import op

from opsdesk.core.migrations import enable_agency_rls

revision = "cases_0007"
down_revision = "cases_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The same columns as cases.ticket, so that archiving is INSERT ... SELECT. A new column goes into both tables.
    op.execute("CREATE TABLE cases.ticket_archive (LIKE cases.ticket)")
    op.execute("ALTER TABLE cases.ticket_archive ADD CONSTRAINT pk_ticket_archive PRIMARY KEY (id)")
    op.create_unique_constraint("uq_ticket_archive_ticket_number", "ticket_archive", ["ticket_number"], schema="cases")
    op.create_index("ix_ticket_archive_created_at_id", "ticket_archive", ["created_at", "id"], schema="cases")
    enable_agency_rls("cases", "ticket_archive")


def downgrade() -> None:
    op.drop_table("ticket_archive", schema="cases")
