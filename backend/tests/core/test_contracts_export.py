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
    sla = json.loads((tmp_path / "openapi/sla.json").read_text("utf-8"))
    assert list(sla["paths"]) == ["/api/v1/sla/policies", "/api/v1/sla/summary"]
    assert list(sla["components"]["schemas"]) == ["FieldError", "Problem", "SlaPolicy", "SlaSummary"]
    travel = json.loads((tmp_path / "openapi/travel.json").read_text("utf-8"))
    assert all(path.startswith("/api/v1/travel/") for path in travel["paths"])
