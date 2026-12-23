import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from opsdesk.ai.gateway import (
    Budget,
    ChatMessage,
    FixtureStore,
    MissingFixtureError,
    ModelGateway,
    ModelRequest,
    ModelResponse,
    ReplayProvider,
    RequestMetadata,
    ScriptedProvider,
    Usage,
    check_purpose,
    input_hash,
    price_call,
)
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money


class Parsed(BaseModel):
    intent: str
    count: int


def req(content: str = "Cancel TBOH-418230", purpose: str = "nlu.parse", run_id: str | None = "run_t") -> ModelRequest:
    return ModelRequest(
        purpose=purpose,
        system="Parse it.",
        messages=[ChatMessage(role="user", content=content)],
        metadata=RequestMetadata(run_id=run_id),
    )


def store(tmp_path: Path, *entries: tuple[ModelRequest, dict[str, object]]) -> FixtureStore:
    path = tmp_path / "fx.json"
    items = [{"purpose": r.purpose, "input_hash": input_hash(r), "response": resp} for r, resp in entries]
    path.write_text(json.dumps({"fixtures": items}))
    return FixtureStore([path])


def gateway(provider: object, limit_rupees: int = 25) -> ModelGateway:
    return ModelGateway(
        provider, {"fast": "claude-haiku-x", "smart": "claude-sonnet-x"}, Budget(Money.rupees(limit_rupees))
    )  # type: ignore[arg-type]


async def test_scripted_returns_fixture_and_hash_ignores_whitespace(tmp_path: Path) -> None:
    gw = gateway(ScriptedProvider(store(tmp_path, (req(), {"text": "hello"}))))
    resp = await gw.complete(req("  Cancel   TBOH-418230 "))
    assert resp.text == "hello"
    assert resp.provider == "scripted"


async def test_missing_fixture_names_purpose_hash_and_input(tmp_path: Path) -> None:
    gw = gateway(ScriptedProvider(store(tmp_path)))
    with pytest.raises(MissingFixtureError) as exc:
        await gw.complete(req("something new"))
    msg = str(exc.value)
    assert "nlu.parse" in msg and input_hash(req("something new")) in msg and "something new" in msg


def test_unknown_purpose_is_refused() -> None:
    check_purpose("investigate.supplier")
    check_purpose("documents.extract.hotel_voucher")
    for bad in ("nlu.guess", "investigate.", "chat"):
        with pytest.raises(ValueError):
            check_purpose(bad)


async def test_structured_validates_with_one_repair_retry(tmp_path: Path) -> None:
    gw0 = gateway(ScriptedProvider(store(tmp_path)))
    first = req().model_copy()
    # Build the exact requests structured() sends, so the fixture hashes match.
    with pytest.raises(MissingFixtureError):
        await gw0.structured(first, Parsed)
    sent: list[ModelRequest] = []

    class Echo:
        name = "fake"
        replies = iter(['{"intent": "cancellation"}', '```json\n{"intent": "cancellation", "count": 1}\n```'])

        async def __call__(self, r: ModelRequest, model: str) -> ModelResponse:
            sent.append(r)
            return ModelResponse(text=next(self.replies), provider="scripted")

    out = await gateway(Echo()).structured(first, Parsed)
    assert out == Parsed(intent="cancellation", count=1)
    assert len(sent) == 2 and "did not match the schema" in sent[1].messages[-1].content


async def test_structured_gives_up_after_repair() -> None:
    class Bad:
        name = "fake"

        async def __call__(self, r: ModelRequest, model: str) -> ModelResponse:
            return ModelResponse(text="not json", provider="scripted")

    with pytest.raises(ProblemError) as exc:
        await gateway(Bad()).structured(req(), Parsed)
    assert exc.value.code == "upstream_rejected"


def test_pricing_is_integer_paise_rounded_up() -> None:
    assert price_call("claude-haiku-4", Usage(input_tokens=1_000_000, output_tokens=0)) == Money.rupees(85)
    assert price_call("claude-haiku-4", Usage(input_tokens=1, output_tokens=0)).amount_minor == 1
    assert price_call("unknown", Usage()).amount_minor == 0


def test_gemini_free_tier_costs_nothing_rather_than_the_sonnet_default() -> None:
    usage = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert price_call("gemini-3-flash-preview", usage) == Money.zero()
    assert price_call("gemini-3.5-flash-lite", usage) == Money.zero()


async def test_budget_exceeded_stops_the_run() -> None:
    class Live:
        name = "anthropic"

        async def __call__(self, r: ModelRequest, model: str) -> ModelResponse:
            return ModelResponse(text="ok", provider="anthropic", model=model, usage=Usage(output_tokens=1_000_000))

    gw = gateway(Live(), limit_rupees=500)
    resp = await gw.complete(req())  # sonnet-priced? tier fast -> haiku: ₹425 output
    assert resp.cost == Money.rupees(425)
    await gw.complete(req())  # 425 < 500, allowed; now 850 spent
    with pytest.raises(ProblemError) as exc:
        await gw.complete(req())
    assert exc.value.code == "budget_exceeded"
    await gw.complete(req(run_id="run_other"))  # other runs unaffected


async def test_replay_records_once_then_replays(tmp_path: Path) -> None:
    calls = 0

    class Live:
        name = "anthropic"

        async def __call__(self, r: ModelRequest, model: str) -> ModelResponse:
            nonlocal calls
            calls += 1
            return ModelResponse(text="live answer", provider="anthropic", model=model)

    gw = gateway(ReplayProvider(tmp_path, Live()))
    assert (await gw.complete(req())).text == "live answer"
    again = await gw.complete(req())
    assert again.text == "live answer" and again.cached and calls == 1
    assert again.cost == Money.zero()

    with pytest.raises(MissingFixtureError):
        await gateway(ReplayProvider(tmp_path, None)).complete(req("not recorded"))
