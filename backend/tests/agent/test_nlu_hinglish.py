"""M1-23 tests: Hindi and Hinglish NLU entity extraction, reconciliation, and F1_HINGLISH eval."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import nlu
from opsdesk.agent.evals.metrics import score
from opsdesk.agent.evals.runner import play
from opsdesk.agent.evals.scenario import load_all
from opsdesk.agent.evals.world import StandinWorld
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import standin_store
from opsdesk.agent.testing import store
from opsdesk.ai.public import clear_failed_purposes

F1_HINGLISH_MSG = (
    "Namaste, Mr & Mrs Rao BOM-DXB SkyIndus SI 421 se jaa rahe the lekin airspace closure ki wajah se "
    "airline ne flight cancel kar di, notice attach kiya hai. Please unka Dubai hotel bina kisi charge ke "
    "cancel kar do. Aur Kapoor ka Phuket refund abhi tak nahi aaya hai, 9 din ho gaye. Saath hi Ms Iyer ka "
    "agle mahine wala Singapore booking reconfirm hua hai kya, check kar do?"
)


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


def test_hinglish_and_hindi_deterministic_extractors() -> None:
    text = (
        "Namaste, Rao ji ka TBOH-418230 kal check-in hai aur 18,400 rupaye ya 2 lakh charge nahi chahiye. "
        "Kapoor sahab ka फुकेत refund aur अगले महीने की सिंगापुर booking check karo."
    )
    assert nlu.extract_booking_refs(text) == ["TBOH-418230"]
    names = nlu.extract_traveller_names(text)
    assert "Rao" in names
    assert "Kapoor" in names

    dates = nlu.extract_dates(text)
    assert "kal" in dates
    assert "अगले महीने" in dates

    amounts = [m.amount_minor for m in nlu.extract_amounts(text)]
    assert 1_840_000 in amounts
    assert 20_000_000 in amounts

    # Regression checks: Devanagari रुपये/रुपए/हज़ार/लाख, trailing dot in 'rs.',
    # and Devanagari word boundaries (कल must not match inside नकल; बाली must not match inside कबाली).
    assert [m.amount_minor for m in nlu.extract_amounts("5,000 रुपये aur 2,500 rs. ya 3 हज़ार या 1 लाख रुपए")] == [
        500_000,
        250_000,
        300_000,
        10_000_000,
    ]
    assert nlu.extract_dates("यह रसीद की नकल है") == []
    assert nlu.extract_cities("कबाली फिल्म") == []

    cities = nlu.extract_cities(text)
    assert "Phuket" in cities
    assert "Singapore" in cities


def test_hinglish_f1_extractors_and_reconciliation() -> None:
    assert nlu.extract_flights(F1_HINGLISH_MSG) == ["SI 421"]
    assert nlu.extract_cities(F1_HINGLISH_MSG) == ["Dubai", "Phuket", "Singapore"]
    assert "agle mahine" in nlu.extract_dates(F1_HINGLISH_MSG)
    names = nlu.extract_traveller_names(F1_HINGLISH_MSG)
    assert "Rao" in names
    assert "Kapoor" in names
    assert "Iyer" in names


async def test_hinglish_and_devanagari_nlu_parse() -> None:
    parsed = await nlu.parse(F1_HINGLISH_MSG)
    assert len(parsed.issues) == 3
    assert [(i.intent_code, i.explicit_request) for i in parsed.issues] == [
        ("cancellation", "cancel_booking"),
        ("refund_status", "refund_chase"),
        ("reconfirmation", "information"),
    ]
    assert parsed.issues[0].cities == ["Dubai"]
    assert parsed.issues[0].entities.flights == ["SI 421"]
    assert parsed.issues[1].cities == ["Phuket"]
    assert parsed.issues[2].cities == ["Singapore"]

    hindi_msg = "नमस्ते, Ms Iyer की सिंगापुर बुकिंग TBOH-421664 अगले महीने के लिए reconfirm है क्या?"
    hindi_parsed = await nlu.parse(hindi_msg)
    assert len(hindi_parsed.issues) == 1
    assert hindi_parsed.issues[0].intent_code == "reconfirmation"
    assert hindi_parsed.issues[0].entities.booking_refs == ["TBOH-421664"]
    assert hindi_parsed.issues[0].cities == ["Singapore"]


async def test_f1_hinglish_eval_scenario_passes_end_to_end(api: httpx.AsyncClient) -> None:
    scenarios = {s.id: s for s in load_all()}
    assert "F1_HINGLISH" in scenarios
    scenario = scenarios["F1_HINGLISH"]
    world = StandinWorld()
    rec = await play(scenario, api, world=world)
    res = score(scenario, rec)
    assert res.violations == [], f"F1_HINGLISH hard violations: {res.violations}"
    assert res.passed, f"F1_HINGLISH failed: {res.failures}"
    assert res.issue_f1 == 1.0


def test_hinglish_review_regressions() -> None:
    # Currency prefix + Indian unit must not emit a spurious unmultiplied base amount.
    assert [m.amount_minor for m in nlu.extract_amounts("₹2 lakh refund chahiye")] == [20_000_000]
    assert [m.amount_minor for m in nlu.extract_amounts("Rs. 5 hazar")] == [500_000]

    # Known cities paired with Hinglish possessives must not be extracted as traveller names.
    assert nlu.extract_traveller_names("Udaipur ka hotel cancel karo") == []
    assert nlu.extract_traveller_names("Chennai ki booking check karo") == []

    # Capitalized Hinglish honorifics should still match traveller names.
    assert nlu.extract_traveller_names("Anil Rao Ji ka booking cancel karo") == ["Anil Rao"]
