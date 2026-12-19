"""Tests for M1-20 staff copilot (/api/v1/agent/tickets/{ticket_id}/copilot)."""

from __future__ import annotations

import httpx
import pytest

from opsdesk.ai.public import ModelResponse, Usage
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers


def h(user: str) -> dict[str, str]:
    return auth_headers(DEMO_PRINCIPALS[user])


@pytest.mark.parametrize("ask", ["summarize", "next_best_action", "draft_reply", "investigate"])
async def test_copilot_all_actions_on_seeded_refund_ticket(api: httpx.AsyncClient, demo_world: None, ask: str) -> None:
    ticket_id = "tkt_10988"
    before_ticket = (await api.get(f"/tickets/{ticket_id}", headers=h("anita"))).json()

    resp = await api.post(f"/agent/tickets/{ticket_id}/copilot", json={"ask": ask}, headers=h("anita"))
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["run_id"]
    assert run_id.startswith("run_")

    detail_resp = await api.get(f"/agent/runs/{run_id}", headers=h("anita"))
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()

    assert detail["run"]["id"] == run_id
    assert detail["run"]["ticket_id"] == ticket_id
    assert detail["run"]["trigger"] == "copilot"
    assert detail["run"]["status"] == "completed"
    assert detail["run"]["stage"] == "done"

    steps_by_name = {s["name"]: s for s in detail["steps"]}
    assert {"cases.get_ticket", "sla.get_ticket_sla", "cases.get_linked_tickets"} <= set(steps_by_name)
    assert {"travel.get_booking", "travel.get_refunds", "travel.get_cancellation_policy"} <= set(steps_by_name)
    assert f"copilot.{ask}" in steps_by_name
    for tool_name in ("cases.get_ticket", "sla.get_ticket_sla", "travel.get_booking", "travel.get_refunds"):
        assert steps_by_name[tool_name]["status"] == "ok", steps_by_name[tool_name]

    primary = next((f for f in detail["findings"] if (f.get("data") or {}).get("ask") == ask), None)
    assert primary is not None, detail["findings"]
    assert primary["data"]["content"].strip()
    all_claims = " ".join(f["claim"] for f in detail["findings"])
    assert "OD-10988" in all_claims
    assert "RF-77120" in all_claims
    assert "₹42,750.00" in all_claims
    assert all(f["source"]["kind"] for f in detail["findings"])

    if ask in ("next_best_action", "investigate"):
        assert "knowledge.search" in steps_by_name and steps_by_name["knowledge.search"]["status"] == "ok"
        assert detail["options"], f"expected ResolutionOptions for {ask}"
        assert "RF-77120" in detail["options"][0]["title"]

    if ask == "draft_reply":
        draft = primary["data"].get("draft") or ""
        assert "OD-10988" in draft
        assert "TBOH-415907" in draft
        assert "RF-77120" in draft
        assert "₹42,750.00" in draft

    if ask == "investigate":
        brief_resp = await api.get(f"/agent/tickets/{ticket_id}/brief", headers=h("anita"))
        assert brief_resp.status_code == 200, brief_resp.text
        brief = brief_resp.json()
        assert brief["id"] == primary["data"]["brief_id"]
        assert brief["ticket_id"] == ticket_id
        assert brief["bookings"] == ["TBOH-415907"]
        assert brief["calculations"]
        assert brief["recommended_next_steps"]
        assert brief["sources_checked"]

    # Listed under ticket runs.
    runs = (await api.get(f"/agent/runs?ticket_id={ticket_id}", headers=h("anita"))).json()["items"]
    assert any(r["id"] == run_id for r in runs)

    # Strict read-only guarantee: ticket status and updated_at must not change.
    after_ticket = (await api.get(f"/tickets/{ticket_id}", headers=h("anita"))).json()
    assert after_ticket["status"] == before_ticket["status"]
    assert after_ticket["updated_at"] == before_ticket["updated_at"]


async def test_copilot_on_seeded_disruption_ticket(api: httpx.AsyncClient, demo_world: None) -> None:
    ticket_id = "tkt_11007"
    resp = await api.post(f"/agent/tickets/{ticket_id}/copilot", json={"ask": "next_best_action"}, headers=h("vikram"))
    assert resp.status_code == 200, resp.text
    detail = (await api.get(f"/agent/runs/{resp.json()['run_id']}", headers=h("vikram"))).json()

    steps_by_name = {s["name"]: s for s in detail["steps"]}
    assert "travel.get_advisories" in steps_by_name and steps_by_name["travel.get_advisories"]["status"] == "ok"
    assert any(f["source"]["kind"] == "official_advisory" for f in detail["findings"])
    primary = next(f for f in detail["findings"] if (f.get("data") or {}).get("ask") == "next_best_action")
    assert primary["data"]["actions"]
    assert detail["options"]
    assert any(o["kind"] == "waiver_then_cancel" for o in detail["options"])


async def test_copilot_draft_reply_uses_llm_polish_when_available(
    api: httpx.AsyncClient, demo_world: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_requests = []

    class _FakeGateway:
        async def complete(self, req: object) -> ModelResponse:
            captured_requests.append(req)
            return ModelResponse(
                text=(
                    "Hi Priya,\n\nYour Kapoor refund RF-77120 for TBOH-415907 is being tracked with finance. "
                    "We will update you shortly.\n\nRegards,\nOpsDesk"
                ),
                usage=Usage(input_tokens=42, output_tokens=28),
                cost=Money(amount_minor=15),
                model="fake-fast",
                latency_ms=18,
            )

    monkeypatch.setattr("opsdesk.agent.copilot.get_gateway", lambda: _FakeGateway())

    resp = await api.post("/agent/tickets/tkt_10988/copilot", json={"ask": "draft_reply"}, headers=h("anita"))
    assert resp.status_code == 200, resp.text
    detail = (await api.get(f"/agent/runs/{resp.json()['run_id']}", headers=h("anita"))).json()

    assert len(captured_requests) == 1
    assert captured_requests[0].purpose == "converse.compose"
    assert captured_requests[0].metadata.run_id == detail["run"]["id"]
    assert captured_requests[0].metadata.agency_id == "agy_mns"
    assert detail["run"]["model_calls"] == 1
    assert detail["run"]["tokens_in"] == 42
    assert detail["run"]["tokens_out"] == 28
    assert detail["run"]["cost"] == {"amount_minor": 15, "currency": "INR"}
    llm_steps = [s for s in detail["steps"] if s["kind"] == "llm"]
    assert len(llm_steps) == 1 and llm_steps[0]["name"] == "converse.compose"
    primary = next(f for f in detail["findings"] if (f.get("data") or {}).get("ask") == "draft_reply")
    assert "RF-77120" in primary["data"]["draft"]


async def test_copilot_draft_reply_rejects_hallucinated_claims_and_falls_back(
    api: httpx.AsyncClient, demo_world: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _HallucinatingGateway:
        async def complete(self, req: object) -> ModelResponse:
            return ModelResponse(
                text="Hi team, we issued a bonus refund of ₹99,999.00 under ref RF-00001 on 2027-01-01.",
                usage=Usage(input_tokens=30, output_tokens=20),
                cost=Money(amount_minor=10),
                model="fake-fast",
            )

    monkeypatch.setattr("opsdesk.agent.copilot.get_gateway", lambda: _HallucinatingGateway())

    resp = await api.post("/agent/tickets/tkt_10988/copilot", json={"ask": "draft_reply"}, headers=h("anita"))
    assert resp.status_code == 200, resp.text
    detail = (await api.get(f"/agent/runs/{resp.json()['run_id']}", headers=h("anita"))).json()

    guardrails = [
        s for s in detail["steps"] if s["kind"] == "guardrail" and s["name"] == "copilot.draft_reply_verifier"
    ]
    assert len(guardrails) == 1 and guardrails[0]["status"] == "error"
    primary = next(f for f in detail["findings"] if (f.get("data") or {}).get("ask") == "draft_reply")
    draft = primary["data"]["draft"]
    assert "99,999" not in draft
    assert "RF-00001" not in draft
    assert "RF-77120" in draft
    assert "₹42,750.00" in draft


async def test_copilot_rbac_and_not_found(api: httpx.AsyncClient, demo_world: None) -> None:
    forbidden = await api.post("/agent/tickets/tkt_10988/copilot", json={"ask": "summarize"}, headers=h("priya_mns"))
    assert forbidden.status_code == 403

    missing = await api.post("/agent/tickets/tkt_does_not_exist/copilot", json={"ask": "summarize"}, headers=h("anita"))
    assert missing.status_code == 404

    unauth = await api.post("/agent/tickets/tkt_10988/copilot", json={"ask": "summarize"})
    assert unauth.status_code == 401
