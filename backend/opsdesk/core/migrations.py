"""Helpers for Alembic migrations in every module (contract §7)."""

from alembic import op


def _ident(name: str) -> str:
    if not name.replace("_", "").isalnum():
        raise ValueError(f"unsafe identifier {name!r}")
    return f'"{name}"'


def create_module_schema(schema: str) -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {_ident(schema)}")
    op.execute(f"GRANT USAGE ON SCHEMA {_ident(schema)} TO opsdesk_app")


def drop_module_schema(schema: str) -> None:
    op.execute(f"DROP SCHEMA IF EXISTS {_ident(schema)} CASCADE")


def enable_agency_rls(schema: str, table: str) -> None:
    """Row-level security for a table with an agency_id column."""
    target = f"{_ident(schema)}.{_ident(table)}"
    rule = "core_is_staff() OR agency_id = core_current_agency()"
    op.execute(f"ALTER TABLE {target} ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_ident(table + '_agency')} ON {target} USING ({rule}) WITH CHECK ({rule})")


def make_append_only(schema: str, table: str) -> None:
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {_ident(schema)}.{_ident(table)} FROM opsdesk_app")
