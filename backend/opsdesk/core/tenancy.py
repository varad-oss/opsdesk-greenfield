"""Who is asking, and which rows they may see (contract §5)."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

from pydantic import BaseModel, ConfigDict

from opsdesk.core.tracing import current_trace_id

Role = Literal["agency_user", "ops_agent", "escalation_manager", "ops_lead", "admin", "supplier", "system"]
Region = Literal["india", "middle_east", "southeast_asia", "europe", "global"]
STAFF_ROLES: frozenset[Role] = frozenset({"ops_agent", "escalation_manager", "ops_lead", "admin"})


class Principal(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: str | None = None
    role: Role
    agency_id: str | None = None
    supplier_id: str | None = None
    region: str | None = None
    display_name: str
    acting_as: Literal["human", "ai_agent"] = "human"

    @property
    def is_staff(self) -> bool:
        return self.role in STAFF_ROLES

    def as_ai_agent(self) -> "Principal":
        return self.model_copy(update={"acting_as": "ai_agent"})


class TenantContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    principal: Principal
    agency_id: str | None = None
    supplier_id: str | None = None
    is_staff: bool = False
    trace_id: str

    @classmethod
    def for_principal(cls, principal: Principal) -> "TenantContext":
        return cls(
            principal=principal,
            agency_id=principal.agency_id,
            supplier_id=principal.supplier_id,
            is_staff=principal.is_staff,
            trace_id=current_trace_id(),
        )


_current: ContextVar[TenantContext | None] = ContextVar("opsdesk_tenant", default=None)


def current() -> TenantContext:
    context = _current.get()
    if context is None:
        raise RuntimeError("no tenant context: use deps.current_principal or tenancy.use(principal)")
    return context


def current_or_none() -> TenantContext | None:
    return _current.get()


def set_current(principal: Principal) -> TenantContext:
    context = TenantContext.for_principal(principal)
    _current.set(context)
    return context


@contextmanager
def use(principal: Principal) -> Iterator[TenantContext]:
    """Run a block as a principal (jobs, event handlers, tests)."""
    context = TenantContext.for_principal(principal)
    token = _current.set(context)
    try:
        yield context
    finally:
        _current.reset(token)


def system_principal(agency_id: str | None = None) -> Principal:
    """Jobs run as system and see agency rows only when an agency scope is given."""
    return Principal(role="system", agency_id=agency_id, display_name="OpsDesk")
