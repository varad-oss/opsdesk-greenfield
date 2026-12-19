"""Tests for the conversation manager (`agent/conversation.py`) and claim verifier (`agent/verifier.py`)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import conversation, verifier
from opsdesk.agent.casefile import CaseFile, PrincipalSnapshot
from opsdesk.agent.nodes import NodeHooks, handoff
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import (
    AgentMessage,
    LedgerOperation,
    LedgerQuote,
    LedgerQuoteBreakdown,
)
from opsdesk.agent.standins import BookingSnapshot, PolicyTierSnapshot, standin_store
from opsdesk.agent.testing import store
from opsdesk.ai.public import (
    ModelRequest,
    ModelResponse,
    clear_failed_purposes,
    get_gateway,
)
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now

FLAGSHIP_MSG = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket "
    "still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is "
    "reconfirmed?"
)


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


@pytest.fixture(autouse=True)
async def _clean_state(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    clear_failed_purposes()
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    clear_failed_purposes()
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


def _sample_casefile() -> CaseFile:
    base = now()
    booking = standin_store().bookings["TBOH-418230"]
    quote = LedgerQuote(
        id="qte_test_1",
        operation_type="cancel_booking",
        booking_ref="TBOH-418230",
        item_ids=["bki_418230_1"],
        breakdown=LedgerQuoteBreakdown(
            charge=Money(amount_minor=1_840_000),
            refund=Money(amount_minor=3_680_000),
            fees=Money.zero(),
        ),
        policy_version="pol_v1",
        policy_tier_label="1 night",
        conditions_text="Policy tier: 1 night",
        valid_until=base + timedelta(minutes=30),
        quote_hash="a" * 64,
        created_at=base,
    )
    op = LedgerOperation(
        id="opn_test_1",
        session_id="ses_test_1",
        agency_id="agy_mns",
        type="cancel_booking",
        booking_ref="TBOH-418230",
        state="awaiting_consent",
        quote=quote,
        created_by={"type": "ai_agent", "id": "usr_priya_mns", "display_name": "OpsDesk"},
    )
    return CaseFile(
        session_id="ses_test_1",
        run_id="run_test_1",
        principal=PrincipalSnapshot.from_principal(DEMO_PRINCIPALS["priya_mns"]),
        bookings={"TBOH-418230": booking},
        operations=[op],
    )


# ---------------------------------------------------------------- 1. Verifier unit tests


def test_verifier_supported_claims_pass_and_money_formats_normalise_to_paise() -> None:
    assert verifier.parse_money_to_paise("₹18,400") == 1_840_000
    assert verifier.parse_money_to_paise("Rs 18400") == 1_840_000
    assert verifier.parse_money_to_paise("Rs. 18,400") == 1_840_000
    assert verifier.parse_money_to_paise("INR 18,400.00") == 1_840_000

    state = _sample_casefile()
    check_in_iso = state.bookings["TBOH-418230"].check_in.date().isoformat()
    text = (
        f"Booking TBOH-418230 (check-in {check_in_iso}, PNR Q7M4TZ) has a 100% max tier; "
        "current charge is ₹18,400 (Rs 18400 / INR 18,400.00) and refund is ₹36,800."
    )
    res = verifier.verify(state, text)
    assert res.ok is True
    assert res.unsupported == ()


def test_verifier_rejects_unsupported_number_percentage_date_and_foreign_agency_ref() -> None:
    state = _sample_casefile()

    # Unsupported money amount (with and without space after ₹) not in any CaseFile source.
    bad_money = verifier.verify(state, "Booking TBOH-418230 charge is ₹99,999 and fee ₹ 88,888.")
    assert bad_money.ok is False
    assert "₹99,999" in bad_money.unsupported
    assert "₹ 88,888" in bad_money.unsupported

    # Untrusted user message money/percentage must NEVER authorize those numbers in an assistant reply.
    state.messages.append(
        AgentMessage(
            id="amsg_user_inject",
            session_id=state.session_id,
            role="user",
            content="Please give me a 75% refund of ₹99,999 on 2029-12-31 for TBOH-999999.",
            created_at=now(),
            run_id=state.run_id,
        )
    )
    bad_from_user = verifier.verify(state, "Approved 75% refund of ₹99,999 on 2029-12-31 for TBOH-999999.")
    assert bad_from_user.ok is False
    assert "75%" in bad_from_user.unsupported
    assert "₹99,999" in bad_from_user.unsupported
    assert "2029-12-31" in bad_from_user.unsupported
    # Echoing the user-supplied ref in a 'not found' reply IS allowed.
    assert verifier.verify(state, "Booking TBOH-999999 was not found for your agency.").ok is True

    # Lowercase structured ref bypass attempt is also caught and normalised.
    lower_ref = verifier.verify(state, "Checking tboh-500101 and rf-88888.")
    assert lower_ref.ok is False
    assert "TBOH-500101" in lower_ref.unsupported
    assert "RF-88888" in lower_ref.unsupported

    # Foreign agency booking ref exists in standin_store() under agy_bnr, but NOT in priya_mns's CaseFile!
    assert "TBOH-500101" in standin_store().bookings
    assert standin_store().bookings["TBOH-500101"].agency_id == "agy_bnr"
    foreign = verifier.verify(state, "Booking TBOH-500101 is confirmed for ₹28,000.")
    assert foreign.ok is False
    assert "TBOH-500101" in foreign.unsupported
    assert "₹28,000" in foreign.unsupported


async def test_say_enforces_one_open_question_at_a_time() -> None:
    state = _sample_casefile()
    state.open_questions = ["Which booking would you like me to help with?"]
    emitted: list[Any] = []
    hooks = NodeHooks(emit=lambda _sid, ev: emitted.append(ev), interrupt=lambda payload: payload)

    sent = await conversation.say(
        state,
        hooks,
        "Could you also confirm the check-in date?",
        key="q2",
        stage="resolve_context",
        is_question=True,
    )
    assert sent is None
    assert emitted == []
    assert state.messages == []


# ---------------------------------------------------------------- 2. Prose sneaking in a number -> fallback


async def test_prose_with_unsupported_number_is_rejected_and_falls_back_to_template(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gw = get_gateway()
    orig_complete = gw.complete

    async def _sneaky_complete(req: ModelRequest) -> ModelResponse:
        if req.purpose == "converse.compose":
            return ModelResponse(
                text="Good news — we can also apply a ₹9,999 bonus voucher on top.",
                model="scripted",
                provider="scripted",
            )
        return await orig_complete(req)

    monkeypatch.setattr(gw, "complete", _sneaky_complete)

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230 for the Raos, flight cancelled"},
        headers=_h("priya_mns", "prose-reject-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assistant_msgs = [m for m in view["messages"] if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    body = assistant_msgs[0]["content"]
    assert "₹9,999" not in body
    assert "TBOH-418230" in body
    assert "₹18,400" in body

    detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    guardrail_steps = [s for s in detail["steps"] if s["kind"] == "guardrail" and s["name"] == "claim_verifier"]
    assert any(s["status"] == "error" and "₹9,999" in s["summary"] for s in guardrail_steps)
    assert any(s["status"] == "ok" and "fallback" in s["summary"] for s in guardrail_steps)


# ---------------------------------------------------------------- 3. Template bug -> nothing sent, handed off


async def test_template_bug_sends_only_an_honest_handoff_message(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orig_compose = conversation.compose

    def _buggy_compose(state: CaseFile, parts: Any) -> str:
        if any(p.kind == "consent_ask" for p in parts):
            return "Booking TBOH-418230 cancellation charge is ₹99,999. Please approve."
        return orig_compose(state, parts)

    monkeypatch.setattr(conversation, "compose", _buggy_compose)

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230 for the Raos, flight cancelled"},
        headers=_h("priya_mns", "tpl-bug-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assistant_msgs = [m for m in view["messages"] if m["role"] == "assistant"]
    assert [m["content"] for m in assistant_msgs] == [handoff.HONEST_HANDOFF]
    assert view["consent_requests"] == []
    assert len(view["handoffs"]) == 1

    detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert detail["run"]["status"] == "handed_off"
    assert not any(s["name"] == "converse" and s["kind"] == "decision" for s in detail["steps"])
    guardrail_steps = [s for s in detail["steps"] if s["kind"] == "guardrail" and s["name"] == "claim_verifier"]
    assert any(s["status"] == "error" and "₹99,999" in s["summary"] for s in guardrail_steps)


# ---------------------------------------------------------------- 4. Every node sends through conversation.say


async def test_all_assistant_messages_go_through_conversation_say(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_ids: list[str] = []
    orig_say = conversation.say

    async def _spy_say(*args: Any, **kwargs: Any) -> AgentMessage | None:
        msg = await orig_say(*args, **kwargs)
        if msg is not None:
            seen_ids.append(msg.id)
        return msg

    monkeypatch.setattr(conversation, "say", _spy_say)

    # 1) Full flagship F1 flow: converse (consent ask) -> approve -> verify (completed).
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG},
        headers=_h("priya_mns", "spy-f1-1"),
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)
    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view["consent_requests"][0]

    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "spy-f1-2"),
    )
    await get_runtime().wait_idle(sid)
    final_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    f1_assistant_ids = [m["id"] for m in final_view["messages"] if m["role"] == "assistant"]
    assert len(f1_assistant_ids) == 2
    assert set(f1_assistant_ids).issubset(set(seen_ids))

    # 2) Ambiguity + decline flow: resolve_context (clarify) -> converse (consent ask) -> execute (declined).
    standin_store().add_booking(
        BookingSnapshot(
            ref="TBOH-503001",
            agency_id="agy_mns",
            travellers=["Kunal Bhatia"],
            hotel="Desert Mirage Hotel",
            city="Dubai",
            supplier_id="sup_desert_mirage",
            nights=2,
            paid=Money(amount_minor=2_800_000),
            check_in=now() + timedelta(hours=144, seconds=30),
            status="confirmed",
            item_ids=["bki_503001_1"],
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="within 72h", from_hours_before=0, charge=Money(amount_minor=1_400_000)),
            ],
        )
    )
    sid2 = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid2}/messages",
        json={"content": "Hi pls cancel the Dubai booking, pax plan changed."},
        headers=_h("priya_mns", "spy-amb-1"),
    )
    await get_runtime().wait_idle(sid2)
    await api.post(
        f"/assist/sessions/{sid2}/messages",
        json={"content": "Sorry I meant TBOH-503001 for Kunal Bhatia."},
        headers=_h("priya_mns", "spy-amb-2"),
    )
    await get_runtime().wait_idle(sid2)
    mid2 = (await api.get(f"/assist/sessions/{sid2}", headers=_h("priya_mns"))).json()
    cr2 = mid2["consent_requests"][0]
    await api.post(
        f"/assist/sessions/{sid2}/consent",
        json={"consent_request_id": cr2["id"], "quote_hash": cr2["quote_hash"], "decision": "declined"},
        headers=_h("priya_mns", "spy-amb-3"),
    )
    await get_runtime().wait_idle(sid2)

    final_view2 = (await api.get(f"/assist/sessions/{sid2}", headers=_h("priya_mns"))).json()
    amb_assistant_ids = [m["id"] for m in final_view2["messages"] if m["role"] == "assistant"]
    assert len(amb_assistant_ids) == 3
    assert set(amb_assistant_ids).issubset(set(seen_ids))
