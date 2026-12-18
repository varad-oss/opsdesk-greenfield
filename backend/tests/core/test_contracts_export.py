import json
from pathlib import Path

from opsdesk.contracts_export import export
from opsdesk.core.testing import BACKEND
from opsdesk.modules import MODULES


def test_committed_snapshots_match_the_code(tmp_path: Path) -> None:
    export(tmp_path)
    for kind in ("openapi", "events", "tools"):
        for module in MODULES:
            name = f"{kind}/{module}.json"
            committed = (BACKEND.parent / "contracts" / name).read_text("utf-8")
            assert committed == (tmp_path / name).read_text("utf-8"), f"{name} is stale: run make contracts"


def test_each_openapi_file_holds_only_its_module(tmp_path: Path) -> None:
    export(tmp_path)
    platform = json.loads((tmp_path / "openapi/platform.json").read_text("utf-8"))
    assert list(platform["paths"]) == ["/api/v1/health"]
    assert list(platform["components"]["schemas"]) == ["Health"]
    assert json.loads((tmp_path / "openapi/travel.json").read_text("utf-8"))["paths"] == {}
