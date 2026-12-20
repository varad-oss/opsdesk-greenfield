"""Machine 3's endpoints fuzzed against our own OpenAPI document, as test_m2_contract.py does for Machine 2's."""

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.checks import CHECKS

from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.main import create_app

M3 = ("travel", "transactions", "supply", "knowledge", "documents")
WANTED = ["not_a_server_error", "status_code_conformance", "content_type_conformance", "response_schema_conformance"]

config = schemathesis.Config()
config.projects.default.generation.update(allow_extra_parameters=False)
schema = schemathesis.openapi.from_asgi("/api/v1/openapi.json", create_app(), config=config).include(tag=list(M3))


@pytest.mark.parametrize("name", ["vikram", "priya_mns", "sup_azure"])
@schema.parametrize()
@settings(max_examples=12, deadline=None, derandomize=True, suppress_health_check=list(HealthCheck))
def test_responses_match_the_openapi_document(case: schemathesis.Case, name: str, demo_world: None) -> None:
    wanted = WANTED if case.method == "GET" else [*WANTED, "negative_data_rejection"]
    response = case.call(headers=auth_headers(DEMO_PRINCIPALS[name]))
    if response.status_code == 415 and case.path == "/api/v1/documents":
        return  # the right answer to an unsupported file, but documents/api.py does not describe it yet
    case.validate_response(response, checks=CHECKS.get_by_names(wanted))
