"""Read handlers for contract §11.2."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.time import UtcDatetime
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.core.types import SourceRef
from opsdesk.knowledge import public
from opsdesk.knowledge.schemas import KbHit, Kind, PolicyRule

READERS: frozenset[Role] = STAFF_ROLES | {"agency_user", "supplier", "system"}


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=500)
    kind: Kind | None = None
    effective_at: date | UtcDatetime | None = None
    k: int = Field(default=6, ge=1, le=50)


class SearchOutput(BaseModel):
    hits: list[KbHit]


class RuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=128)


async def _search(_ctx: ToolContext, data: SearchInput) -> ToolOutput[SearchOutput]:
    hits = await public.search(data.query, data.kind, data.effective_at, data.k)
    return ToolOutput(SearchOutput(hits=hits), f"{len(hits)} policy matches", [h.source for h in hits])


async def _rule(ctx: ToolContext, data: RuleInput) -> ToolOutput[PolicyRule]:
    rule = await public.get_rule(data.code)
    source = SourceRef(
        kind="policy_kb",
        ref=rule.code,
        as_of=ctx.now,
        label=f"{rule.code} · {rule.version} · effective {rule.effective_from}",
    )
    return ToolOutput(rule, rule.description, [source])


# M1 currently consumes private KbSearchOutput and PolicyRuleSnapshot instances.
# Switch both reads into TOOLS when the agent accepts the shared response models.
KNOWLEDGE_TOOLS = [
    ToolSpec(
        name="knowledge.search",
        description="Find effective policy sections visible to this user.",
        input_model=SearchInput,
        output_model=SearchOutput,
        owner="M3",
        side_effect="read",
        idempotent=True,
        source_kind="policy_kb",
        allowed_roles=READERS,
        handler=guarded(READERS, _search),
    ),
    ToolSpec(
        name="knowledge.get_policy_rule",
        description="Look up the current machine-readable rule by code.",
        input_model=RuleInput,
        output_model=PolicyRule,
        owner="M3",
        side_effect="read",
        idempotent=True,
        source_kind="policy_kb",
        allowed_roles=READERS,
        handler=guarded(READERS, _rule),
    ),
]
TOOLS: list[ToolSpec] = []
