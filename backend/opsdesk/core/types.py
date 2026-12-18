"""DTOs shared by every module (contract §8.1)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from opsdesk.core.tenancy import Principal
from opsdesk.core.time import UtcDatetime

SourceKind = Literal[
    "opsdesk_ledger",
    "booking_system",
    "supplier_system",
    "flight_status",
    "official_advisory",
    "policy_kb",
    "case_history",
    "uploaded_document",
    "agency_statement",
    "web",
]


class ActorRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["user", "ai_agent", "system", "supplier"]
    id: str | None = None
    display_name: str
    on_behalf_of: str | None = None

    @classmethod
    def from_principal(cls, principal: Principal) -> "ActorRef":
        if principal.acting_as == "ai_agent":
            return cls(type="ai_agent", display_name="OpsDesk agent", on_behalf_of=principal.user_id)
        if principal.role == "system":
            return cls(type="system", display_name=principal.display_name)
        kind: Literal["supplier", "user"] = "supplier" if principal.role == "supplier" else "user"
        return cls(type=kind, id=principal.user_id, display_name=principal.display_name)


class SourceRef(BaseModel):
    kind: SourceKind
    ref: str
    label: str
    as_of: UtcDatetime
    url: str | None = None
