from collections.abc import Iterator

import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent.standins import use_standin_tools


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "real_m3_tools: run against real Postgres-backed M3 tools without standins",
    )


@pytest.fixture(autouse=True)
def _finite_streams() -> Iterator[None]:
    """Tests read whole SSE bodies, so session streams end once the session is idle."""
    agent_api.STREAM_FOLLOW = False
    yield
    agent_api.STREAM_FOLLOW = True


@pytest.fixture(autouse=True)
def _standin_tools_for_synthetic_tests(request: pytest.FixtureRequest) -> Iterator[None]:
    """Default synthetic agent unit tests to StandinWorld; real M3 cutover tests opt out via marker."""
    if request.node.get_closest_marker("real_m3_tools") is not None:
        with use_standin_tools(False):
            yield
        return
    with use_standin_tools(True):
        yield
