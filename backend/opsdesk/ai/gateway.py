"""ModelGateway: one entry point for every model call (contract §14).

Providers: scripted (fixtures, default for tests/CI), replay (record once, replay after),
anthropic and openai_compat (live). Every call is metered in paise and charged to its run's budget.
"""

import hashlib
import json
import re
import time
from collections.abc import Awaitable, Callable, Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol

import structlog
from pydantic import BaseModel, Field, ValidationError

from opsdesk.core.config import REPO_ROOT, get_settings
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money

log = structlog.get_logger(__name__)

ModelTier = Literal["fast", "smart", "vision"]

# Frozen purpose names (contract §14). Entries ending in "." are prefixes.
PURPOSES = (
    "nlu.parse",
    "plan.adapt",
    "investigate.",
    "reason.rank",
    "converse.compose",
    "verify.critique",
    "handoff.summarize",
    "intents.suggest",
    "themes.extract",
    "documents.classify",
    "documents.extract.",
    "documents.vision_extract",
)


def check_purpose(purpose: str) -> None:
    if not any(purpose.startswith(p) and len(purpose) > len(p) if p.endswith(".") else purpose == p for p in PURPOSES):
        raise ValueError(f"unknown model purpose {purpose!r}; purposes are frozen in contract §14")


class ToolSchema(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class RequestMetadata(BaseModel):
    run_id: str | None = None
    step_id: str | None = None
    agency_id: str | None = None
    module: str = "ai"


class ModelRequest(BaseModel):
    purpose: str
    tier: ModelTier = "fast"
    system: str = ""
    messages: list[ChatMessage]
    tools: list[ToolSchema] | None = None
    max_tokens: int = 1024
    temperature: float = 0.0
    metadata: RequestMetadata = Field(default_factory=RequestMetadata)


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any]


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class ModelResponse(BaseModel):
    text: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    cost: Money = Field(default_factory=Money.zero)
    model: str = ""
    latency_ms: int = 0
    provider: str = ""
    cached: bool = False


class MissingFixtureError(LookupError):
    """A scripted or replay lookup found nothing. The message says exactly what to add."""


# ---------------------------------------------------------------- keys


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalised_input(req: ModelRequest) -> str:
    """What the fixture hash covers: system, messages and offered tool names, whitespace-collapsed."""
    body = {
        "system": _norm(req.system),
        "messages": [{"role": m.role, "content": _norm(m.content)} for m in req.messages],
        "tools": sorted(t.name for t in req.tools or []),
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def input_hash(req: ModelRequest) -> str:
    return hashlib.sha256(normalised_input(req).encode()).hexdigest()


# ---------------------------------------------------------------- pricing

# ₹ per million tokens (input, output). shortcut: indicative list prices at ~₹85/USD, refresh before RC1.
PRICE_INR_PER_MTOK: dict[str, tuple[int, int]] = {
    "claude-haiku": (85, 425),
    "claude-sonnet": (255, 1275),
    "claude-opus": (425, 2125),
    "claude-fable": (425, 2125),
    # The demo runs on Gemini's free tier (23 Dec), so a call really costs nothing. Put list prices here
    # before moving to a paid key.
    "gemini-": (0, 0),
}
DEFAULT_PRICE_INR_PER_MTOK = (255, 1275)


def price_call(model: str, usage: Usage) -> Money:
    rate_in, rate_out = next(
        (rates for prefix, rates in PRICE_INR_PER_MTOK.items() if model.startswith(prefix)), DEFAULT_PRICE_INR_PER_MTOK
    )
    # paise = tokens * ₹/Mtok * 100 / 1e6, rounded up so tiny calls still cost something
    paise_x = usage.input_tokens * rate_in * 100 + usage.output_tokens * rate_out * 100
    return Money(amount_minor=-(-paise_x // 1_000_000))


# ---------------------------------------------------------------- providers


class Provider(Protocol):
    name: str

    async def __call__(self, req: ModelRequest, model: str) -> ModelResponse: ...


class FixtureStore:
    """Scripted responses keyed by (purpose, input hash), from backend/opsdesk/*/fixtures/model/*.json.

    File format: {"fixtures": [{"purpose": ..., "input_hash": ..., "response": {"text"?: ..., "tool_calls"?: [...]},
    "note"?: ...}]}.
    """

    def __init__(self, files: Iterable[Path]) -> None:
        self._items: dict[tuple[str, str], dict[str, Any]] = {}
        for path in sorted(files):
            for item in json.loads(path.read_text(encoding="utf-8")).get("fixtures", []):
                key = (item["purpose"], item["input_hash"])
                if key in self._items:
                    raise ValueError(f"duplicate model fixture {key} in {path}")
                self._items[key] = item["response"]

    @classmethod
    def discover(cls, root: Path | None = None) -> "FixtureStore":
        root = root or REPO_ROOT / "backend" / "opsdesk"
        return cls(root.glob("*/fixtures/model/*.json"))

    def get(self, purpose: str, key: str) -> dict[str, Any] | None:
        return self._items.get((purpose, key))

    def items(self) -> list[tuple[tuple[str, str], dict[str, Any]]]:
        return sorted(self._items.items())


def _missing(req: ModelRequest, key: str, where: str) -> MissingFixtureError:
    return MissingFixtureError(
        f"no {where} for purpose={req.purpose!r} input_hash={key}. Add to a fixtures/model/*.json file:\n"
        + json.dumps({"purpose": req.purpose, "input_hash": key, "response": {"text": "..."}}, indent=2)
        + f"\nnormalised input: {normalised_input(req)}"
    )


class ScriptedProvider:
    name = "scripted"

    def __init__(self, store: FixtureStore) -> None:
        self.store = store

    async def __call__(self, req: ModelRequest, model: str) -> ModelResponse:
        key = input_hash(req)
        found = self.store.get(req.purpose, key)
        if found is None:
            raise _missing(req, key, "scripted fixture")
        return ModelResponse.model_validate({**found, "model": "scripted", "provider": self.name})


class ReplayProvider:
    """Replays <dir>/<purpose>/<hash>.json; records through `live` when given and nothing is recorded yet."""

    name = "replay"

    def __init__(self, directory: Path, live: Provider | None) -> None:
        self.directory = directory
        self.live = live

    async def __call__(self, req: ModelRequest, model: str) -> ModelResponse:
        key = input_hash(req)
        path = self.directory / req.purpose / f"{key}.json"
        if path.exists():
            return ModelResponse.model_validate({**json.loads(path.read_text(encoding="utf-8")), "cached": True})
        if self.live is None:
            raise _missing(req, key, f"replay recording under {self.directory}")
        resp = await self.live(req, model)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(resp.model_dump_json(indent=2))
        return resp


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str) -> None:
        import anthropic

        self.client = anthropic.AsyncAnthropic(api_key=api_key)

    async def __call__(self, req: ModelRequest, model: str) -> ModelResponse:
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
            "messages": [m.model_dump() for m in req.messages],
        }
        if req.system:
            kwargs["system"] = req.system
        if req.tools:
            kwargs["tools"] = [t.model_dump() for t in req.tools]
        msg = await self.client.messages.create(**kwargs)
        texts = [b.text for b in msg.content if b.type == "text"]
        calls = [ToolCall(name=b.name, arguments=dict(b.input)) for b in msg.content if b.type == "tool_use"]
        return ModelResponse(
            text="".join(texts) or None,
            tool_calls=calls,
            usage=Usage(input_tokens=msg.usage.input_tokens, output_tokens=msg.usage.output_tokens),
            model=model,
            provider=self.name,
        )


class OpenAICompatProvider:
    name = "openai_compat"

    def __init__(self, base_url: str, api_key: str) -> None:
        import openai

        self.client = openai.AsyncOpenAI(base_url=base_url or None, api_key=api_key or "unused")

    async def __call__(self, req: ModelRequest, model: str) -> ModelResponse:
        messages: list[dict[str, Any]] = [{"role": "system", "content": req.system}] if req.system else []
        messages += [m.model_dump() for m in req.messages]
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
            "messages": messages,
        }
        if req.tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
                }
                for t in req.tools
            ]
        out = await self.client.chat.completions.create(**kwargs)
        choice = out.choices[0].message
        calls = [
            ToolCall(name=c.function.name, arguments=json.loads(c.function.arguments or "{}"))
            for c in choice.tool_calls or []
            if c.type == "function"
        ]
        usage = out.usage
        return ModelResponse(
            text=choice.content,
            tool_calls=calls,
            usage=Usage(
                input_tokens=usage.prompt_tokens if usage else 0, output_tokens=usage.completion_tokens if usage else 0
            ),
            model=model,
            provider=self.name,
        )


# ---------------------------------------------------------------- gateway


class Budget:
    """Per-run ₹ spend. shortcut: in-process only; persisted on agent.run by the agent, which re-seeds on resume."""

    def __init__(self, limit: Money) -> None:
        self.limit = limit
        self.spent: dict[str, Money] = {}

    def check(self, run_id: str | None) -> None:
        if run_id and self.spent.get(run_id, Money.zero()) >= self.limit:
            raise ProblemError("budget_exceeded", detail=f"Run {run_id} has used its model budget.")

    def charge(self, run_id: str | None, cost: Money) -> None:
        if run_id:
            self.spent[run_id] = self.spent.get(run_id, Money.zero()) + cost


def _json_text(text: str) -> str:
    """Model JSON may come wrapped in a code fence or prose; keep the outermost object."""
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text


_failed_purposes: set[str] = set()


def fail_purposes(purposes: Iterable[str]) -> None:
    """Test/eval hook: force matching model purposes to raise ProblemError('upstream_unavailable')."""
    _failed_purposes.update(purposes)


def clear_failed_purposes() -> None:
    """Clear any active model-failure overrides."""
    _failed_purposes.clear()


def _is_purpose_failed(purpose: str) -> bool:
    return any(purpose == p or (p.endswith(".") and purpose.startswith(p)) for p in _failed_purposes)


class ModelGateway:
    def __init__(self, provider: Provider, models: dict[str, str], budget: Budget) -> None:
        self.provider = provider
        self.models = models
        self.budget = budget
        self.on_call: list[Callable[[ModelRequest, ModelResponse], Awaitable[None]]] = []

    async def complete(self, req: ModelRequest) -> ModelResponse:
        check_purpose(req.purpose)
        if _is_purpose_failed(req.purpose):
            raise ProblemError("upstream_unavailable", detail=f"Model call for {req.purpose} is unavailable.")
        run_id = req.metadata.run_id
        self.budget.check(run_id)
        model = self.models.get(req.tier) or self.models.get("smart") or ""
        started = time.perf_counter()
        resp = await self.provider(req, model)
        resp.latency_ms = int((time.perf_counter() - started) * 1000)
        if resp.provider not in ("scripted",) and not resp.cached:
            resp.cost = price_call(resp.model or model, resp.usage)
        self.budget.charge(run_id, resp.cost)
        # Purposes, sizes and cost only: prompt contents can hold traveller data.
        log.info(
            "model_call",
            purpose=req.purpose,
            provider=resp.provider,
            model=resp.model,
            run_id=run_id,
            tokens_in=resp.usage.input_tokens,
            tokens_out=resp.usage.output_tokens,
            cost_paise=resp.cost.amount_minor,
            latency_ms=resp.latency_ms,
            cached=resp.cached,
        )
        for hook in self.on_call:
            await hook(req, resp)
        return resp

    async def structured[T: BaseModel](self, req: ModelRequest, schema: type[T]) -> T:
        """Ask for JSON matching `schema`; one repair retry, then upstream_rejected."""
        system = (
            f"{req.system}\n\nReply with one JSON object only, matching this JSON Schema:\n"
            f"{json.dumps(schema.model_json_schema(), sort_keys=True)}"
        ).strip()
        first = req.model_copy(update={"system": system})
        resp = await self.complete(first)
        try:
            return schema.model_validate_json(_json_text(resp.text or ""))
        except ValidationError as exc:
            problem = exc.errors(include_url=False, include_input=False)[:5]
        repair = first.model_copy(
            update={
                "messages": [
                    *first.messages,
                    ChatMessage(role="assistant", content=resp.text or ""),
                    ChatMessage(
                        role="user",
                        content=f"That reply did not match the schema: {json.dumps(problem, default=str)}. "
                        "Reply again with the corrected JSON object only.",
                    ),
                ]
            }
        )
        resp = await self.complete(repair)
        try:
            return schema.model_validate_json(_json_text(resp.text or ""))
        except ValidationError as exc:
            raise ProblemError(
                "upstream_rejected", detail=f"Model output for {req.purpose} did not match {schema.__name__}."
            ) from exc


def build_gateway(provider_name: str | None = None) -> ModelGateway:
    s = get_settings()
    name = provider_name or s.model_provider
    models = {"fast": s.model_fast, "smart": s.model_smart, "vision": s.model_vision}

    def live() -> Provider | None:
        if s.anthropic_api_key:
            return AnthropicProvider(s.anthropic_api_key)
        if s.openai_compat_base_url:
            return OpenAICompatProvider(s.openai_compat_base_url, s.openai_compat_api_key)
        return None

    provider: Provider
    if name == "scripted":
        provider = ScriptedProvider(FixtureStore.discover())
    elif name == "replay":
        provider = ReplayProvider(s.model_replay_dir, live())
    elif name == "live":
        resolved = live()
        if resolved is None:
            raise ProblemError(
                "upstream_unavailable",
                detail="No live model provider configured (set ANTHROPIC_API_KEY or OPSDESK_OPENAI_COMPAT_BASE_URL).",
            )
        provider = resolved
    elif name == "anthropic":
        provider = AnthropicProvider(s.anthropic_api_key)
    else:
        provider = OpenAICompatProvider(s.openai_compat_base_url, s.openai_compat_api_key)
    return ModelGateway(provider, models, Budget(Money.rupees(s.model_budget_inr_per_run)))


@lru_cache
def get_gateway() -> ModelGateway:
    return build_gateway()
