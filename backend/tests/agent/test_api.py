"""API contract and real-runtime behaviour tests for /api/v1/assist and /api/v1/agent."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent.events import STREAM, STREAM_EVENT_NAMES
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import standin_store
from opsdesk.agent.testing import store
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers

F1_CANCEL = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure. Please cancel their Dubai hotel booking TBOH-418230."
)


def h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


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


async def start_cancel(api: httpx.AsyncClient, user: str = "priya_mns") -> tuple[str, str]:
    created = await api.post("/assist/sessions", json={}, headers=h(user))
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]
    sent = await api.post(
        f"/assist/sessions/{session_id}/messages",
        json={"content": F1_CANCEL},
        headers=h(user, "k-1"),
    )
    assert sent.status_code == 202, sent.text
    await get_runtime().wait_idle(session_id)
    return session_id, sent.json()["run_id"]


def sse_events(body: str) -> list[dict[str, Any]]:
    out = []
    for block in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in fields:
            out.append(fields)
    return out


async def test_cancel_session_view_has_requested_cancellation_first(api: httpx.AsyncClient) -> None:
    session_id, _ = await start_cancel(api)
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()

    assert [i["intent_code"] for i in view["issues"]] == ["cancellation"]
    cancel_id = view["issues"][0]["id"]
    cancel_options = sorted((o for o in view["options"] if o["issue_id"] == cancel_id), key=lambda o: o["rank"])
    first = cancel_options[0]
    assert first["kind"] == "cancel" and first["is_requested_action"] and not first["is_retention_offer"]
    assert first["charge"] == {"amount_minor": 1_840_000, "currency": "INR"}
    [consent] = view["consent_requests"]
    assert consent["state"] == "pending" and len(consent["quote_hash"]) == 64
    assert view["operations"][0]["state"] == "awaiting_consent"
    assert all(f["source"]["kind"] for f in view["findings"])


async def test_message_idempotency_and_required_key(api: httpx.AsyncClient) -> None:
    session_id, run_id = await start_cancel(api)
    again = await api.post(
        f"/assist/sessions/{session_id}/messages", json={"content": F1_CANCEL}, headers=h("priya_mns", "k-1")
    )
    assert again.status_code == 202 and again.json()["run_id"] == run_id
    missing = await api.post(f"/assist/sessions/{session_id}/messages", json={"content": "x"}, headers=h("priya_mns"))
    assert missing.status_code == 422
    follow = await api.post(
        f"/assist/sessions/{session_id}/messages", json={"content": "status?"}, headers=h("priya_mns", "k-2")
    )
    assert follow.json()["run_id"] != run_id
    await get_runtime().wait_idle(session_id)
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    assert view["messages"][-1]["role"] == "assistant"


async def test_other_agency_and_other_roles_cannot_reach_the_session(api: httpx.AsyncClient) -> None:
    session_id, run_id = await start_cancel(api)
    for method, path, body in (
        ("GET", f"/assist/sessions/{session_id}", None),
        ("GET", f"/assist/sessions/{session_id}/stream", None),
        ("POST", f"/assist/sessions/{session_id}/messages", {"content": "hi"}),
        ("GET", f"/agent/runs/{run_id}", None),
    ):
        response = await api.request(method, path, json=body, headers=h("arjun_bnr", "k-x"))
        assert response.status_code == 404, (path, response.text)
    # Earlier tests may leave Arjun's own sessions in the shared database; none of Priya's may appear.
    listed = (await api.get("/assist/sessions", headers=h("arjun_bnr"))).json()["items"]
    assert session_id not in {item["id"] for item in listed}
    assert {item["agency_id"] for item in listed} <= {"agy_bnr"}
    assert (await api.post("/assist/sessions", json={}, headers=h("anita"))).status_code == 403
    assert (await api.get("/assist/sessions")).status_code == 401


async def test_consent_binds_to_the_quote_hash(api: httpx.AsyncClient) -> None:
    session_id, _ = await start_cancel(api)
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    consent = view["consent_requests"][0]
    url = f"/assist/sessions/{session_id}/consent"
    body = {"consent_request_id": consent["id"], "quote_hash": "0" * 64, "decision": "approved"}

    stale = await api.post(url, json=body, headers=h("priya_mns", "c-1"))
    assert stale.status_code == 409 and stale.json()["code"] == "consent_mismatch"

    body["quote_hash"] = consent["quote_hash"]
    ok = await api.post(url, json=body, headers=h("priya_mns", "c-2"))
    assert ok.status_code == 200 and ok.json()["state"] == "approved"
    await get_runtime().wait_idle(session_id)
    assert (await api.post(url, json=body, headers=h("priya_mns", "c-3"))).json()["state"] == "approved"

    flip = await api.post(url, json=body | {"decision": "declined"}, headers=h("priya_mns", "c-4"))
    assert flip.status_code == 409 and flip.json()["code"] == "invalid_transition"
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    assert view["operations"][0]["state"] == "verified"

    unknown = await api.post(url, json=body | {"consent_request_id": "crq_nope"}, headers=h("priya_mns", "c-5"))
    assert unknown.status_code == 404


async def test_declining_withdraws_the_operation(api: httpx.AsyncClient) -> None:
    session_id, _ = await start_cancel(api)
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    consent = view["consent_requests"][0]
    body = {"consent_request_id": consent["id"], "quote_hash": consent["quote_hash"], "decision": "declined"}
    assert (await api.post(f"/assist/sessions/{session_id}/consent", json=body, headers=h("priya_mns", "d"))).json()[
        "state"
    ] == "declined"
    await get_runtime().wait_idle(session_id)
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    assert view["operations"][0]["state"] == "withdrawn"


async def test_stream_uses_frozen_event_names_and_resumes(api: httpx.AsyncClient) -> None:
    session_id, run_id = await start_cancel(api)
    response = await api.get(f"/assist/sessions/{session_id}/stream", headers=h("priya_mns"))
    assert response.headers["content-type"].startswith("text/event-stream")
    events = sse_events(response.text)
    names = [e["event"] for e in events]
    assert names[0] == "run.started" and names[-1] == "run.waiting"
    assert set(names) <= set(STREAM_EVENT_NAMES)
    assert {"issue.identified", "finding.added", "options.presented", "consent.requested"} <= set(names)
    for e in events:
        STREAM.validate_json(f'{{"event": "{e["event"]}", "data": {e["data"]}}}')
    assert [int(e["id"]) for e in events] == list(range(len(events)))

    resumed = sse_events(
        (await api.get(f"/assist/sessions/{session_id}/stream", headers=h("priya_mns") | {"Last-Event-ID": "4"})).text
    )
    assert resumed[0]["id"] == "5" and len(resumed) == len(events) - 5

    staff = await api.get(f"/agent/runs/{run_id}/stream", headers=h("anita"))
    assert sse_events(staff.text)[0]["event"] == "run.started"


async def test_runs_briefs_and_staff_endpoints(
    api: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from opsdesk.agent.evals import report as eval_report

    monkeypatch.setattr(eval_report, "REPORTS_DIR", tmp_path / "no_eval_reports")
    session_id, run_id = await start_cancel(api)
    runs = (await api.get(f"/agent/runs?session_id={session_id}", headers=h("anita"))).json()["items"]
    assert [r["id"] for r in runs] == [run_id] and runs[0]["status"] == "waiting_user"

    staff = (await api.get(f"/agent/runs/{run_id}", headers=h("anita"))).json()
    own = (await api.get(f"/agent/runs/{run_id}", headers=h("priya_mns"))).json()
    assert staff["steps"] and all(s["kind"] != "llm" for s in own["steps"])
    assert own["run"]["cost"]["amount_minor"] == 0
    assert (await api.get("/agent/runs", headers=h("priya_mns"))).status_code == 403

    # Trigger an out-of-scope message to create a real hand-off brief in Postgres.
    oob = await api.post("/assist/sessions", json={}, headers=h("priya_mns"))
    oob_sid = oob.json()["id"]
    await api.post(
        f"/assist/sessions/{oob_sid}/messages",
        json={"content": "Where is our Kapoor refund RF-77120?"},
        headers=h("priya_mns", "k-oob"),
    )
    await get_runtime().wait_idle(oob_sid)
    oob_view = (await api.get(f"/assist/sessions/{oob_sid}", headers=h("priya_mns"))).json()
    ticket_id = oob_view["handoffs"][0]["ticket_id"]
    brief = (await api.get(f"/agent/tickets/{ticket_id}/brief", headers=h("esha"))).json()
    assert brief["recommended_next_steps"]
    assert (await api.get("/agent/tickets/tkt_unknown/brief", headers=h("esha"))).status_code == 404

    copilot = await api.post(f"/agent/tickets/{ticket_id}/copilot", json={"ask": "summarize"}, headers=h("anita"))
    assert copilot.status_code == 200 and copilot.json()["run_id"].startswith("run_")
    evals_missing = await api.get("/agent/evals/latest", headers=h("vikram"))
    assert evals_missing.status_code == 404 and evals_missing.json()["code"] == "not_found"
    assert (await api.get("/agent/evals/latest", headers=h("priya_mns"))).status_code == 403
    plan = await api.get("/agent/disruptions/dsr_dxb/plan", headers=h("vikram"))
    assert plan.status_code == 200 and plan.json()["items"][0]["booking_ref"] == "TBOH-418230"
    assert (await api.get("/agent/disruptions/dsr_dxb/plan", headers=h("anita"))).status_code == 403
