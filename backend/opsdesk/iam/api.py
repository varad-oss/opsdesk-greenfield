"""HTTP routes, mounted under /api/v1 (contract §9.1)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from opsdesk.core import db
from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.pagination import Page, PageParams, decode_cursor, encode_cursor
from opsdesk.core.security import create_access_token
from opsdesk.core.tenancy import STAFF_ROLES, Principal, Region, Role
from opsdesk.core.time import UtcDatetime, now
from opsdesk.iam import repository, service
from opsdesk.iam.public import Agency, Presence, PresenceStatus, User, list_presence

router = APIRouter(tags=["iam"], responses=PROBLEM_RESPONSES)
Staff = Annotated[Principal, Depends(require_roles(*STAFF_ROLES))]


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class LoginResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_at: UtcDatetime
    principal: Principal


class PresenceUpdate(BaseModel):
    status: PresenceStatus


class UserQuery(PageParams):
    role: Role | None = None
    region: Region | None = None


def _after(cursor: str | None) -> str:
    return str(decode_cursor(cursor, 1)[0]) if cursor else ""


@router.post("/auth/login", responses={429: PROBLEM_RESPONSES[409] | {"description": "Too many failed sign-ins"}})
async def login(body: LoginRequest, request: Request) -> LoginResponse:
    client = request.client.host if request.client else "unknown"
    principal = await service.authenticate(body.email.strip(), body.password, client)
    token, expires_at = create_access_token(principal)
    return LoginResponse(access_token=token, expires_at=expires_at, principal=principal)


@router.get("/auth/me")
async def me(principal: CurrentPrincipal) -> Principal:
    return principal


@router.get("/agencies")
async def list_agencies(_: Staff, page: Annotated[PageParams, Query()]) -> Page[Agency]:
    async with db.session() as session:
        rows = await repository.agencies(session, _after(page.cursor), page.limit + 1)
    items = [Agency.model_validate(row) for row in rows[: page.limit]]
    return Page(items=items, next_cursor=encode_cursor(items[-1].id) if len(rows) > page.limit else None)


@router.get("/users")
async def list_users(_: Staff, query: Annotated[UserQuery, Query()]) -> Page[User]:
    async with db.session() as session:
        rows = await repository.users(
            session,
            roles=[query.role] if query.role else None,
            region=query.region,
            after=_after(query.cursor),
            limit=query.limit + 1,
        )
    items = [User.model_validate(row) for row in rows[: query.limit]]
    return Page(items=items, next_cursor=encode_cursor(items[-1].id) if len(rows) > query.limit else None)


@router.get("/presence")
async def all_presence(_: Staff) -> list[Presence]:
    return await list_presence()


@router.get("/presence/me")
async def my_presence(principal: Staff) -> Presence:
    assert principal.user_id is not None
    async with db.session() as session:
        rows = await repository.presence(session, principal.user_id)
    if not rows:  # never set
        return Presence(user_id=principal.user_id, status="offline", updated_at=now())
    return Presence.model_validate(rows[0])


@router.put("/presence/me")
async def set_my_presence(principal: Staff, body: PresenceUpdate) -> Presence:
    assert principal.user_id is not None
    async with db.session() as session:
        await repository.set_presence(session, principal.user_id, body.status)
        rows = await repository.presence(session, principal.user_id)
    return Presence.model_validate(rows[0])
