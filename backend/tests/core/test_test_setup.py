"""Test modules may start the app while they are imported. That must never reach the development database."""

from opsdesk.core.config import get_settings

AT_IMPORT = get_settings()


def test_settings_point_at_the_test_database_before_any_test_module_is_imported() -> None:
    assert AT_IMPORT.env == "test"
    assert "/opsdesk_test" in AT_IMPORT.database_url
    assert "/opsdesk_test" in AT_IMPORT.database_admin_url
    assert not AT_IMPORT.background_loops
