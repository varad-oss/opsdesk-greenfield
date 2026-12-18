"""FastAPI dependencies for authentication and roles."""

from collections.abc import Awaitable, Callable
from typing import Annotated

import structlog
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from opsdesk.core.errors import ProblemError
from opsdesk.core.security import decode_access_token
from opsdesk.core.tenancy import Principal, Role, set_current

_bearer = HTTPBearer(auto_error=False, description="Access token from POST /api/v1/auth/login")


async def current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    """Authenticate the request and set its tenant context. Must stay async: a sync dependency
    runs in a worker thread and the context variable would be lost."""
    if credentials is None:
        raise ProblemError("unauthenticated", detail="The access token is missing, invalid or expired.")
    principal = decode_access_token(credentials.credentials)
    set_current(principal)
    structlog.contextvars.bind_contextvars(user_id=principal.user_id, agency_id=principal.agency_id)
    return principal


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]


def require_roles(*roles: Role) -> Callable[[Principal], Awaitable[Principal]]:
    """Usage: principal: Annotated[Principal, Depends(require_roles("ops_lead", "admin"))]"""
    allowed = frozenset(roles)

    async def check(principal: CurrentPrincipal) -> Principal:
        if principal.role not in allowed:
            raise ProblemError("forbidden")
        return principal

    return check
