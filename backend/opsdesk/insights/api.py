"""HTTP routes, mounted under /api/v1 (contract §9.1)."""

from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from opsdesk.cases.public import Ticket
from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.pagination import Page, PageParams
from opsdesk.core.tenancy import Principal
from opsdesk.core.types import ActorRef
from opsdesk.insights import service
from opsdesk.insights.public import ProductLink, ProductSystem, Theme
from opsdesk.platform.public import enqueue_job

router = APIRouter(tags=["insights"], responses=PROBLEM_RESPONSES)
Manager = Annotated[Principal, Depends(require_roles("escalation_manager", "ops_lead", "admin"))]


class NewProductLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system: ProductSystem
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


@router.get("/insights/themes")
async def themes(_: Manager, window: Annotated[Literal["7d"], Query()] = "7d") -> list[Theme]:
    """Themes that came up in the window, the most frequent first. The trend compares it with the week before."""
    return await service.top_themes()


@router.get("/insights/themes/{theme_id}/tickets")
async def theme_tickets(_: Manager, theme_id: str, page: Annotated[PageParams, Query()]) -> Page[Ticket]:
    """The tickets `ticket_count_7d` counts, newest first."""
    return await service.theme_tickets(theme_id, page)


@router.post("/insights/themes/{theme_id}/product-link")
async def link_product(
    principal: Annotated[Principal, Depends(require_roles("ops_lead"))], theme_id: str, body: NewProductLink
) -> ProductLink:
    """Replaces the theme's earlier link."""
    return await service.link_product(theme_id, body.system, body.key_or_url, ActorRef.from_principal(principal))


@router.post("/insights/recompute")
async def recompute(_: Annotated[Principal, Depends(require_roles("ops_lead", "admin"))]) -> RecomputeResponse:
    """Sorts recent tickets into themes again. `insights.themes.recomputed` announces the end."""
    return RecomputeResponse(job_id=await enqueue_job("insights.recompute", {}))
