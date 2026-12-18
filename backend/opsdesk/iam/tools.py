"""Agent tools (contract §11.2)."""

from pydantic import BaseModel, ConfigDict

from opsdesk.core.tenancy import Role
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.iam.public import Agency, get_agency

AGENCY_ONLY: frozenset[Role] = frozenset({"agency_user"})


class NoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


async def _my_agency(ctx: ToolContext, _: NoInput) -> ToolOutput[Agency]:
    assert ctx.principal.agency_id is not None  # every agency_user has one
    agency = await get_agency(ctx.principal.agency_id)
    return ToolOutput(agency, f"{agency.name}, {agency.city}")


TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="iam.get_my_agency",
        description="Profile of the travel agency the user works for: name, city, region and time zone.",
        input_model=NoInput,
        output_model=Agency,
        side_effect="read",
        allowed_roles=AGENCY_ONLY,
        idempotent=True,
        source_kind="opsdesk_ledger",
        owner="M2",
        handler=guarded(AGENCY_ONLY, _my_agency),
    )
]
