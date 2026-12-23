"""M2 endpoints and events against the contract tables, then fuzzed against our own OpenAPI document."""

import asyncio

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.checks import CHECKS

from opsdesk.cases.testing import reset_demo_tickets
from opsdesk.contracts_export import module_events
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.iam import demo_users
from opsdesk.main import create_app

ENDPOINTS = """
POST /auth/login|GET /auth/me|GET /agencies|GET /users|GET /presence/me|PUT /presence/me|GET /presence
GET /tickets|POST /tickets|GET /tickets/{ticket_id}|PATCH /tickets/{ticket_id}|POST /tickets/{ticket_id}/status
POST /tickets/{ticket_id}/messages|GET /tickets/{ticket_id}/messages|GET /tickets/{ticket_id}/timeline
GET /tickets/{ticket_id}/linked|POST /tickets/{ticket_id}/assign|POST /tickets/{ticket_id}/unassign
POST /tickets/{ticket_id}/route|GET /tickets/{ticket_id}/routing|POST /tickets/{ticket_id}/escalate
GET /escalations|POST /escalations/{escalation_id}/accept|POST /escalations/{escalation_id}/resolve
POST /escalations/{escalation_id}/return|GET /views|GET /views/{view}|GET /intents|POST /intents/suggest
GET /sla/policies|GET /sla/summary|GET /insights/themes|GET /tickets/{ticket_id}/rating|PUT /tickets/{ticket_id}/rating
GET /insights/themes/{theme_id}/tickets|POST /insights/themes/{theme_id}/product-link
POST /insights/recompute|GET /exports/tickets.csv|GET /exports/tickets.ndjson|GET /events/stream|GET /audit
GET /notifications|POST /notifications/{notification_id}/read|GET /health
"""
EVENTS = {
    "cases": {"cases.ticket.created", "cases.ticket.updated", "cases.ticket.status_changed", "cases.ticket.assigned",
              "cases.ticket.escalated", "cases.message.added"},
    "sla": {"sla.ticket.at_risk", "sla.ticket.breached"},
    "insights": {"insights.themes.recomputed"},
}  # fmt: skip
M2 = ("iam", "cases", "routing", "sla", "insights", "exports", "platform")
app = create_app()
PREFIX = "/api/v1"


def test_every_contract_endpoint_exists() -> None:
    expected = {line.strip() for line in ENDPOINTS.replace("\n", "|").split("|") if line.strip()}
    actual = {
        f"{method.upper()} {path.removeprefix(PREFIX)}"
        for path, item in app.openapi()["paths"].items()
        for method, operation in item.items()
        if set(operation["tags"]) & set(M2)
    }
    assert actual == expected


@pytest.mark.parametrize("module", EVENTS)
def test_the_event_catalog_is_complete(module: str) -> None:
    assert set(module_events(module)["events"]) == EVENTS[module]


def test_status_changes_use_the_contract_field_names() -> None:
    schema = module_events("cases")["events"]["cases.ticket.status_changed"]
    assert set(schema["properties"]) == {"ticket_id", "from", "to"}


@pytest.fixture(scope="module")
def demo_accounts(migrated_db: None) -> None:
    asyncio.run(demo_users.load())
    asyncio.run(reset_demo_tickets())


config = schemathesis.Config()
# Unknown query parameters are ignored, as usual on the web.
config.projects.default.generation.update(allow_extra_parameters=False)
schema = (
    schemathesis.openapi.from_asgi(f"{PREFIX}/openapi.json", app, config=config)
    .include(tag=list(M2))
    .exclude(path=f"{PREFIX}/events/stream")  # never ends; covered in tests/platform
)
WANTED = ["not_a_server_error", "status_code_conformance", "content_type_conformance", "response_schema_conformance"]


@pytest.mark.parametrize("name", ["vikram", "priya_mns"])
@schema.parametrize()
@settings(max_examples=12, deadline=None, derandomize=True, suppress_health_check=list(HealthCheck))
def test_responses_match_the_openapi_document(case: schemathesis.Case, name: str, demo_accounts: None) -> None:
    # Invalid bodies must be refused. Query strings are lenient: every value is text, and the last duplicate wins.
    wanted = WANTED if case.method == "GET" else [*WANTED, "negative_data_rejection"]
    case.call_and_validate(headers=auth_headers(DEMO_PRINCIPALS[name]), checks=CHECKS.get_by_names(wanted))
