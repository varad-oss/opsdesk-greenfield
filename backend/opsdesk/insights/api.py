"""HTTP routes, mounted under /api/v1 (contract §9.1). I0 stubs; theme extraction is M2-13."""

from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from opsdesk.cases.public import Ticket, TicketFilters, find_tickets
from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES, not_found
from opsdesk.core.pagination import Page, PageParams, paginate
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.insights.public import ProductLink, Theme
from opsdesk.platform.public import enqueue_job

router = APIRouter(tags=["insights"], responses=PROBLEM_RESPONSES)
Manager = Annotated[Principal, Depends(require_roles("escalation_manager", "ops_lead", "admin"))]

_THEMES = {
    "thm_refund_delay": ("refund delay", "Refunds that take longer than promised."),
    "thm_airspace_disruption": ("airspace disruption", "Trips affected by an airspace closure."),
    "thm_name_correction": ("name correction", "Traveller names that need correcting."),
    "thm_overbooking": ("overbooking", "Hotels that cannot honour a booking."),
}
_links: dict[str, ProductLink] = {}


class NewProductLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system: Literal["jira", "github", "url"]
    key_or_url: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _only_web_links(self) -> Self:
        # It is shown as a link, so anything with a scheme must be a web address.
        is_web = self.key_or_url.startswith(("https://", "http://"))
        if not is_web and (self.system == "url" or ":" in self.key_or_url):
            raise ValueError("must be an http(s) address, or an issue key")
        return self


class RecomputeResponse(BaseModel):
    job_id: str


async def _tickets(theme_id: str) -> list[Ticket]:
    return await find_tickets(TicketFilters(theme_id=theme_id))


async def _theme(theme_id: str) -> Theme:
    if theme_id not in _THEMES:
        raise not_found("theme")
    label, description = _THEMES[theme_id]
    tickets = await _tickets(theme_id)
    return Theme(
        id=theme_id,
        label=label,
        description=description,
        created_by="human",
        ticket_count_7d=len(tickets),
        trend="flat",
        sample_ticket_ids=[t.id for t in tickets[:5]],
        product_link=_links.get(theme_id),
    )


@router.get("/insights/themes")
async def themes(_: Manager, window: Annotated[Literal["7d"], Query()] = "7d") -> list[Theme]:
    return [await _theme(theme_id) for theme_id in _THEMES]


@router.get("/insights/themes/{theme_id}/tickets")
async def theme_tickets(_: Manager, theme_id: str, page: Annotated[PageParams, Query()]) -> Page[Ticket]:
    await _theme(theme_id)
    return paginate(await _tickets(theme_id), page)


@router.post("/insights/themes/{theme_id}/product-link")
async def link_product(
    principal: Annotated[Principal, Depends(require_roles("ops_lead"))], theme_id: str, body: NewProductLink
) -> ProductLink:
    await _theme(theme_id)
    actor = ActorRef.from_principal(principal)
    _links[theme_id] = ProductLink(theme_id=theme_id, created_by=actor, created_at=now(), **body.model_dump())
    return _links[theme_id]


@router.post("/insights/recompute")
async def recompute(_: Annotated[Principal, Depends(require_roles("ops_lead", "admin"))]) -> RecomputeResponse:
    return RecomputeResponse(job_id=await enqueue_job("insights.recompute", {}))
