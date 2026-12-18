"""M1 endpoints, events and stream against the contract tables, then fuzzed against our own OpenAPI document."""

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.checks import CHECKS

from opsdesk.agent import api as agent_api
from opsdesk.agent.events import STREAM_EVENT_NAMES
from opsdesk.contracts_export import module_events, module_tools
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.main import create_app

PREFIX = "/api/v1"
ENDPOINTS = {
    "POST /assist/sessions", "GET /assist/sessions", "GET /assist/sessions/{session_id}",
    "POST /assist/sessions/{session_id}/messages", "GET /assist/sessions/{session_id}/stream",
    "POST /assist/sessions/{session_id}/consent", "GET /agent/runs", "GET /agent/runs/{run_id}",
    "GET /agent/runs/{run_id}/stream", "GET /agent/tickets/{ticket_id}/brief",
    "POST /agent/tickets/{ticket_id}/copilot",
    "GET /agent/disruptions/{disruption_id}/plan", "GET /agent/evals/latest",
}  # fmt: skip
app = create_app()


def test_every_contract_endpoint_exists() -> None:
    actual = {
        f"{method.upper()} {path.removeprefix(PREFIX)}"
        for path, item in app.openapi()["paths"].items()
        for method, operation in item.items()
        if "agent" in operation.get("tags", [])
    }
    assert actual == ENDPOINTS


def test_events_stream_and_tools_match_the_contract() -> None:
    exported = module_events("agent")
    assert set(exported["events"]) == {
        "agent.run.started", "agent.run.completed", "agent.run.failed", "agent.handoff.created", "agent.followup.due",
    }  # fmt: skip
    stream_names = {v["properties"]["event"]["const"] for v in exported["stream"]["$defs"].values() if "event" in
                    v.get("properties", {})}  # fmt: skip
    assert stream_names == set(STREAM_EVENT_NAMES)
    assert {t["name"] for t in module_tools("agent")} == {"agent.schedule_follow_up", "agent.create_handoff_brief"}


config = schemathesis.Config()
config.projects.default.generation.update(allow_extra_parameters=False)
schema = schemathesis.openapi.from_asgi(f"{PREFIX}/openapi.json", app, config=config).include(tag="agent")
WANTED = ["not_a_server_error", "status_code_conformance", "content_type_conformance", "response_schema_conformance"]


@pytest.fixture(autouse=True)
def _no_stream_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)


@pytest.mark.parametrize("name", ["priya_mns", "anita", "vikram"])
@schema.parametrize()
@settings(max_examples=12, deadline=None, derandomize=True, suppress_health_check=list(HealthCheck))
def test_responses_match_the_openapi_document(case: schemathesis.Case, name: str, migrated_db: None) -> None:
    wanted = WANTED if case.method == "GET" else [*WANTED, "negative_data_rejection"]
    case.call_and_validate(headers=auth_headers(DEMO_PRINCIPALS[name]), checks=CHECKS.get_by_names(wanted))
