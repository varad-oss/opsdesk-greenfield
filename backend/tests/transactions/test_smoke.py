from opsdesk.core.testing import assert_module_surface


def test_module_exposes_the_contract_surface() -> None:
    assert_module_surface("transactions")
