"""Agent tool interface (contract §11.1). Domain modules import these types from here."""

import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from opsdesk.core.errors import Problem
from opsdesk.core.tenancy import Principal, Role
from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import SourceKind, SourceRef

SideEffect = Literal["read", "compute", "propose", "communicate", "write", "transact"]
_TOOL_NAME = re.compile(r"^[a-z]+\.[a-z]+(_[a-z]+)*$")


class ToolContext(BaseModel):
    principal: Principal
    run_id: str
    step_id: str
    session_id: str | None = None
    ticket_id: str | None = None
    idempotency_key: str
    trace_id: str
    now: UtcDatetime


class ToolResult[T](BaseModel):
    ok: bool
    data: T | None = None
    error: Problem | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    as_of: UtcDatetime
    summary: str = Field(max_length=200)


class ToolSpec(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True, protected_namespaces=())

    name: str
    version: int = 1
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    side_effect: SideEffect
    requires_consent: bool = False
    approval_policy: Literal["never", "threshold", "always"] = "never"
    allowed_roles: frozenset[Role]
    idempotent: bool
    model_visible: bool = True
    source_kind: SourceKind
    timeout_s: float = 8.0
    owner: Literal["M1", "M2", "M3"]
    handler: Callable[[ToolContext, Any], Awaitable[ToolResult[Any]]]

    @model_validator(mode="after")
    def _enforce_safety_rules(self) -> Self:
        if not _TOOL_NAME.match(self.name):
            raise ValueError(f"tool name must be <module>.<verb>_<object>, got {self.name!r}")
        if self.side_effect in ("write", "communicate", "transact") and not self.idempotent:
            raise ValueError(f"{self.name}: {self.side_effect} tools must be idempotent")
        if self.requires_consent != (self.side_effect == "transact"):
            raise ValueError(f"{self.name}: requires_consent must be true for transact tools and only for them")
        if self.side_effect == "transact" and self.model_visible:
            raise ValueError(f"{self.name}: transact tools are never offered to the model")
        return self
