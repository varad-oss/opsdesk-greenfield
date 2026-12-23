"""A booking the agent finds is no longer listed as missing, in the saved session the agency sees."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import nlu
from opsdesk.agent.events import AgentStreamEvent, IssueIdentifiedEvent
from opsdesk.agent.runtime import AgentRuntime, get_runtime
from opsdesk.agent.standins import standin_store
from opsdesk.agent.testing import store
from opsdesk.core.testing import as_user


@pytest.fixture(autouse=True)
async def fresh_runtime(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


@pytest.mark.parametrize(
    "message",
    [
        "Please cancel TBOH-418230 for the Raos, flight cancelled",
        "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of "
        "the airspace closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor "
        "refund for Phuket still hasn't come, it's been 9 days. And can you check the Singapore booking for "
        "Ms Iyer next month is reconfirmed?",
    ],
    ids=["by-reference", "flagship-by-traveller-name"],
)
async def test_a_found_booking_is_not_shown_as_still_needed(
    api: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, message: str
) -> None:
    # A live model lists the reference as missing even when the agency named the travellers.
    real = nlu.reconcile

    def model_says_reference_missing(text: str, raw: nlu.NluParseOutput) -> nlu.ReconciledNlu:
        result = real(text, raw)
        for issue in result.issues:
            issue.missing = [*issue.missing, "booking_ref"]
        return result

    monkeypatch.setattr(nlu, "reconcile", model_says_reference_missing)

    # Record each issue as it was when announced: the runtime keeps the live objects, so a replay of the
    # stream would show later edits and hide what the page actually received.
    sent_missing: dict[str, list[str]] = {}
    real_emit = AgentRuntime._emit

    def recording_emit(self: AgentRuntime, session_id: str, event: AgentStreamEvent) -> None:
        if isinstance(event, IssueIdentifiedEvent):
            sent_missing[event.data.id] = list(event.data.missing)
        real_emit(self, session_id, event)

    monkeypatch.setattr(AgentRuntime, "_emit", recording_emit)

    headers = as_user("priya_mns")
    sid = (await api.post("/assist/sessions", json={}, headers=headers)).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": message},
        headers={**headers, "Idempotency-Key": "missing-ref-1"},
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=headers)).json()
    assert view["issues"], "the request should become an issue"
    assert [issue["missing"] for issue in view["issues"]] == [[] for _ in view["issues"]]
    assert any("TBOH-418230" in issue["entities"]["booking_refs"] for issue in view["issues"])

    # The open page builds the issues from events as they are sent, so the last one sent for each issue
    # must agree with the saved session.
    assert sent_missing, "the run should announce its issues"
    assert all(missing == [] for missing in sent_missing.values()), sent_missing
