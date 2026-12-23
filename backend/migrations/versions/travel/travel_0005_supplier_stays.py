"""Let a hotel read the stays booked at its property: the booked item, its booking and its travellers.

Read-only and additive: the agency and staff policies are unchanged. Payments, refunds and cancellation terms stay
agency-only, so a hotel never sees what the agency paid. A NULL supplier (anyone who is not a hotel) matches nothing.
"""

from alembic import op

revision = "travel_0005"
down_revision = "travel_0004"
branch_labels = None
depends_on = None

OWN_ITEM = "supplier_id = public.core_current_supplier()"
HAS_OWN_ITEM = (
    "EXISTS (SELECT 1 FROM travel.booking_item i "
    "WHERE i.booking_ref = {table}.booking_ref AND i.supplier_id = public.core_current_supplier())"
)


def upgrade() -> None:
    op.execute(f"CREATE POLICY booking_item_supplier ON travel.booking_item FOR SELECT USING ({OWN_ITEM})")
    for table in ("booking", "traveller"):
        rule = HAS_OWN_ITEM.format(table=f"travel.{table}")
        op.execute(f"CREATE POLICY {table}_supplier ON travel.{table} FOR SELECT USING ({rule})")


def downgrade() -> None:
    for table in ("traveller", "booking", "booking_item"):
        op.execute(f"DROP POLICY {table}_supplier ON travel.{table}")
