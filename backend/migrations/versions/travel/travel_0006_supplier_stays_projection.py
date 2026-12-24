"""Tighten supplier stay RLS so hotels cannot read agency financials on travel.booking.

Replaces the broad SELECT policy on travel.booking (which exposed total, paid, agency_id, and agency_notes at
the SQL layer) with a SECURITY DEFINER projection function travel.supplier_stays() that returns only
non-commercial stay details for public.core_current_supplier().
"""

from alembic import op

revision = "travel_0006"
down_revision = "travel_0005"
branch_labels = None
depends_on = None

HAS_OWN_ITEM = (
    "EXISTS (SELECT 1 FROM travel.booking_item i "
    "WHERE i.booking_ref = travel.booking.booking_ref AND i.supplier_id = public.core_current_supplier())"
)


def upgrade() -> None:
    op.execute("DROP POLICY booking_supplier ON travel.booking")
    op.execute("""
        CREATE FUNCTION travel.supplier_stays()
        RETURNS TABLE (
            booking_ref text,
            item_id text,
            status text,
            hotel text,
            city text,
            room_type text,
            board text,
            check_in text,
            check_out text,
            nights integer,
            lead_guest text,
            guests text[]
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT
                b.booking_ref,
                i.id AS item_id,
                i.status,
                i.details->'hotel'->>'name' AS hotel,
                i.details->'hotel'->>'city' AS city,
                i.details->'hotel'->>'room_type' AS room_type,
                i.details->'hotel'->>'board' AS board,
                i.details->>'check_in' AS check_in,
                i.details->>'check_out' AS check_out,
                (i.details->'hotel'->>'nights')::integer AS nights,
                b.lead_traveller AS lead_guest,
                COALESCE(
                    (
                        SELECT array_agg(t.full_name ORDER BY t.id)
                        FROM travel.traveller t
                        WHERE t.booking_ref = b.booking_ref
                    ),
                    ARRAY[]::text[]
                ) AS guests
            FROM travel.booking_item i
            JOIN travel.booking b ON b.booking_ref = i.booking_ref
            WHERE public.core_current_supplier() IS NOT NULL
              AND i.supplier_id = public.core_current_supplier()
              AND i.details ? 'hotel'
              AND i.details->>'check_in' IS NOT NULL
              AND i.details->>'check_out' IS NOT NULL
            ORDER BY i.details->>'check_in', b.booking_ref
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION travel.supplier_stays() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION travel.supplier_stays() TO opsdesk_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION travel.supplier_stays()")
    op.execute(f"CREATE POLICY booking_supplier ON travel.booking FOR SELECT USING ({HAS_OWN_ITEM})")
