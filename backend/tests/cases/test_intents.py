"""The type of a ticket: suggested from its text, chosen by hand, and every correction audited (M2-09)."""

import asyncio
from typing import Any

import httpx
import pytest

from opsdesk.ai import intents as ai_intents
from opsdesk.ai.embeddings import HashEmbedder
from opsdesk.cases import intents
from opsdesk.core.testing import as_user
from opsdesk.platform.testing import audit_log

pytestmark = pytest.mark.usefixtures("demo_world")
REFUND = {"title": "Refund not received", "description": "Nine days and no refund."}
VAGUE = {"title": "Something happened", "description": "Call me back."}


async def create(api: httpx.AsyncClient, **fields: Any) -> dict[str, Any]:
    body = {"agency_id": "agy_mns", "requester_id": "usr_priya_mns", "created_via": "portal"} | fields
    headers = as_user("priya_mns") | {"Idempotency-Key": "k"}
    response = await api.post("/tickets", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def intent_of(ticket: dict[str, Any]) -> tuple[Any, Any]:
    return ticket["intent_code"], ticket["intent_source"]


async def test_suggestions_come_with_confidence_and_a_reason(api: httpx.AsyncClient) -> None:
    body = {"text": "Refund not received, nine days now"}
    found = (await api.post("/intents/suggest", json=body, headers=as_user("priya_mns"))).json()
    assert found[0]["code"] == "refund_status"
    assert 0.4 <= found[0]["confidence"] <= 1
    assert found[0]["rationale"] == "mentions 'refund not received'"


async def test_a_ticket_without_a_type_gets_the_suggested_one(api: httpx.AsyncClient) -> None:
    ticket = await create(api, **REFUND)
    assert intent_of(ticket) == ("refund_status", "suggested")
    assert ticket["intent_confidence"] >= 0.4


async def test_a_weak_guess_is_not_recorded(api: httpx.AsyncClient) -> None:
    ticket = await create(api, **VAGUE)
    assert (*intent_of(ticket), ticket["intent_confidence"]) == (None, None, None)


async def test_a_chosen_type_is_kept(api: httpx.AsyncClient) -> None:
    ticket = await create(api, **REFUND, intent_code="refund_dispute")
    assert (*intent_of(ticket), ticket["intent_confidence"]) == ("refund_dispute", "manual", None)


async def test_the_server_checks_that_a_type_was_really_suggested(api: httpx.AsyncClient) -> None:
    ticket = await create(api, **REFUND, intent_code="refund_status", intent_source="suggested")
    assert intent_of(ticket) == ("refund_status", "suggested")
    assert ticket["intent_confidence"] >= 0.4


async def test_a_false_claim_counts_as_chosen_by_hand(api: httpx.AsyncClient) -> None:
    ticket = await create(api, **VAGUE, intent_code="no_show", intent_source="suggested")
    assert (*intent_of(ticket), ticket["intent_confidence"]) == ("no_show", "manual", None)


async def test_a_broken_suggester_does_not_stop_a_ticket(
    api: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: Any, **__: Any) -> Any:
        raise RuntimeError("model missing")

    monkeypatch.setattr(intents, "suggest_intents", broken)
    assert intent_of(await create(api, **REFUND)) == (None, None)


async def test_a_correction_is_audited_and_in_the_history(api: httpx.AsyncClient) -> None:
    ticket = await create(api, **REFUND)
    path, anita = f"/tickets/{ticket['id']}", as_user("anita")
    for _ in range(2):  # the second time changes nothing
        changed = (await api.patch(path, json={"intent_code": "refund_dispute"}, headers=anita)).json()
    assert (*intent_of(changed), changed["intent_confidence"]) == ("refund_dispute", "manual", None)

    [entry] = await audit_log("ticket", ticket["id"])
    assert (entry.action, entry.actor.id) == ("cases.intent_changed", "usr_anita")
    assert entry.data == {
        "from": "refund_status",
        "from_source": "suggested",
        "from_confidence": ticket["intent_confidence"],
        "to": "refund_dispute",
        "to_source": "manual",
    }
    history = (await api.get(f"{path}/timeline", headers=anita)).json()["items"]
    assert history[-1]["summary"] == "Type changed from Refund status to Refund dispute"


async def test_an_agency_cannot_change_the_type(api: httpx.AsyncClient) -> None:
    ticket = await create(api, **REFUND)
    body = {"intent_code": "other"}
    response = await api.patch(f"/tickets/{ticket['id']}", json=body, headers=as_user("priya_mns"))
    assert response.status_code == 403
    assert await audit_log("ticket", ticket["id"]) == []


async def test_suggestions_that_arrive_together_on_a_fresh_server_agree(monkeypatch: pytest.MonkeyPatch) -> None:
    class SlowEmbedder(HashEmbedder):
        async def embed(self, texts: list[str]) -> list[list[float]]:
            await asyncio.sleep(0)  # lets the other requests run, as the real model does
            return await super().embed(texts)

    monkeypatch.setattr(ai_intents, "get_embedder", SlowEmbedder)
    monkeypatch.setattr(ai_intents, "_example_vectors", {})
    text = "Invoice for TBOH-415907\nPlease send the GST invoice."

    async def arrive(turns: int) -> list[ai_intents.IntentSuggestion]:
        for _ in range(turns):
            await asyncio.sleep(0)
        return await ai_intents.suggest_intents(text)

    together = await asyncio.gather(*(arrive(turns) for turns in range(5)))
    later = await ai_intents.suggest_intents(text)
    assert later[0].code == "invoice_request"
    assert together == [later] * 5
