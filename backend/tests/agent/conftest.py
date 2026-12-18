from collections.abc import Iterator

import pytest

from opsdesk.agent import api as agent_api


@pytest.fixture(autouse=True)
def _finite_streams() -> Iterator[None]:
    """Tests read whole SSE bodies, so session streams end once the session is idle."""
    agent_api.STREAM_FOLLOW = False
    yield
    agent_api.STREAM_FOLLOW = True
