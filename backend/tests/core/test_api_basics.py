from collections.abc import Iterator
from datetime import timedelta
from typing import Annotated

import httpx
import pytest
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from opsdesk.core import tenancy, time
from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import install_error_handlers
from opsdesk.core.security import create_access_token, hash_password, verify_password
from opsdesk.core.tenancy import Principal
from opsdesk.core.testing import DEMO_PRINCIPALS, T0, auth_headers
from opsdesk.core.tracing import TraceIdMiddleware


class Body(BaseModel):
    password: int


@pytest.fixture
def client() -> Iterator[httpx.AsyncClient]:
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(TraceIdMiddleware)

    @app.get("/me")
    async def me(principal: CurrentPrincipal) -> str | None:
        assert tenancy.current().principal == principal
        return tenancy.current().agency_id

    @app.get("/lead")
    async def lead(principal: Annotated[Principal, Depends(require_roles("ops_lead"))]) -> str:
        return principal.display_name

    @app.post("/body")
    async def body(value: Body) -> None: ...

    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("secret detail")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    yield httpx.AsyncClient(transport=transport, base_url="http://test")


async def test_health_reports_the_database(api: httpx.AsyncClient) -> None:
    response = await api.get("/health")
    assert response.status_code == 200
    assert response.json()["db"] == "ok"
    assert response.headers["x-trace-id"]


async def test_the_tenant_context_is_set_from_the_token(client: httpx.AsyncClient) -> None:
    response = await client.get("/me", headers=auth_headers(DEMO_PRINCIPALS["priya_mns"]))
    assert response.json() == "agy_mns"


async def test_missing_bad_and_expired_tokens_are_rejected(client: httpx.AsyncClient) -> None:
    with time.frozen(T0):
        token, expires_at = create_access_token(DEMO_PRINCIPALS["anita"])
    headers = {"Authorization": f"Bearer {token}"}
    with time.frozen(expires_at - timedelta(seconds=1)):
        assert (await client.get("/me", headers=headers)).status_code == 200
    with time.frozen(expires_at):
        assert (await client.get("/me", headers=headers)).status_code == 401
    tampered = await client.get("/me", headers={"Authorization": f"Bearer {token[:-4]}AAAA"})
    assert tampered.status_code == 401
    missing = await client.get("/me")
    assert missing.status_code == 401
    assert missing.headers["content-type"] == "application/problem+json"
    assert missing.json()["code"] == "unauthenticated"


async def test_roles_are_enforced(client: httpx.AsyncClient) -> None:
    denied = await client.get("/lead", headers=auth_headers(DEMO_PRINCIPALS["anita"]))
    assert (denied.status_code, denied.json()["code"]) == (403, "forbidden")
    assert (await client.get("/lead", headers=auth_headers(DEMO_PRINCIPALS["vikram"]))).json() == "Vikram"


async def test_validation_errors_do_not_echo_the_submitted_value(client: httpx.AsyncClient) -> None:
    response = await client.post("/body", json={"password": "hunter-two"})
    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert response.json()["errors"][0]["field"] == "body.password"
    assert "hunter-two" not in response.text


async def test_unknown_routes_methods_and_crashes_are_problems(client: httpx.AsyncClient) -> None:
    for method, path, status, code in (
        ("GET", "/nope", 404, "not_found"),
        ("DELETE", "/me", 405, "method_not_allowed"),
        ("GET", "/crash", 500, "internal_error"),
    ):
        response = await client.request(method, path, headers={"X-Trace-Id": "trace-12345678"})
        assert (response.status_code, response.json()["code"]) == (status, code)
        assert response.json()["trace_id"] == response.headers["x-trace-id"] == "trace-12345678"
        assert "secret detail" not in response.text


def test_system_tokens_cannot_be_issued() -> None:
    with pytest.raises(ValueError, match="users only"):
        create_access_token(tenancy.system_principal())


def test_passwords_are_hashed() -> None:
    hashed = hash_password("example")
    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "example")
    assert not verify_password(hashed, "other")
    assert not verify_password("not-a-hash", "example")


async def test_a_body_that_is_not_text_is_a_validation_error(client: httpx.AsyncClient) -> None:
    response = await client.post("/body", content=b"\x80", headers={"Content-Type": "application/json"})
    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
