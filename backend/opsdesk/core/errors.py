"""RFC 9457 problem+json errors (contract §6). Raise ProblemError only, never HTTPException."""

from collections.abc import Sequence
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from opsdesk.core.tracing import TRACE_HEADER, current_trace_id

log = structlog.get_logger(__name__)

# code -> (default status, default title)
ERROR_CODES: dict[str, tuple[int, str]] = {
    "validation_failed": (422, "The request is invalid"),
    "unauthenticated": (401, "Sign in to continue"),
    "forbidden": (403, "Your role does not allow this"),
    "not_found": (404, "Not found"),
    "conflict": (409, "The resource is in a conflicting state"),
    "invalid_transition": (409, "That state change is not allowed"),
    "idempotency_key_reused": (409, "The idempotency key was used for a different request"),
    "consent_required": (409, "The operation needs consent first"),
    "consent_mismatch": (409, "Consent does not match the current quote"),
    "quote_expired": (409, "The quote has expired"),
    "approval_required": (409, "The operation needs approval first"),
    "policy_violation": (422, "Policy does not allow this operation"),
    "upstream_unavailable": (503, "An upstream system is unavailable"),
    "upstream_rejected": (502, "An upstream system rejected the request"),
    "budget_exceeded": (429, "The model budget for this run is exhausted"),
    "rate_limited": (429, "Too many requests"),
    "unsupported_document": (415, "This document type or size is not accepted"),
    # Framework-level codes, see contracts/changes/2026-12-18-core-framework-error-codes.md
    "method_not_allowed": (405, "Method not allowed"),
    "internal_error": (500, "Something went wrong"),
}


class FieldError(BaseModel):
    field: str
    message: str


class Problem(BaseModel):
    type: str
    title: str
    status: int
    detail: str
    instance: str
    code: str
    trace_id: str
    errors: list[FieldError] | None = None


class ProblemError(Exception):
    def __init__(
        self,
        code: str,
        status: int | None = None,
        title: str | None = None,
        detail: str = "",
        errors: Sequence[FieldError] | None = None,
    ) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code {code!r}; register it in the contract §6.2")
        default_status, default_title = ERROR_CODES[code]
        self.code = code
        self.status = status or default_status
        self.title = title or default_title
        self.detail = detail or self.title
        self.errors = list(errors) if errors else None
        super().__init__(f"{code}: {self.detail}")

    def to_problem(self, instance: str = "") -> Problem:
        return Problem(
            type=f"https://opsdesk.example/problems/{self.code.replace('_', '-')}",
            title=self.title,
            status=self.status,
            detail=self.detail,
            instance=instance,
            code=self.code,
            trace_id=current_trace_id(),
            errors=self.errors,
        )


def not_found(what: str = "resource") -> ProblemError:
    """Missing and not-visible look identical, so foreign IDs are never confirmed."""
    return ProblemError("not_found", detail=f"No such {what}.")


def problem_response(error: ProblemError, instance: str) -> JSONResponse:
    headers = {TRACE_HEADER: current_trace_id()}
    if error.status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        error.to_problem(instance).model_dump(exclude_none=True),
        status_code=error.status,
        media_type="application/problem+json",
        headers=headers,
    )


async def _on_problem(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ProblemError)
    return problem_response(exc, request.url.path)


async def _on_validation(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # Submitted values are left out on purpose: they can hold passwords or traveller data.
    errors = [FieldError(field=".".join(str(p) for p in e["loc"]), message=e["msg"]) for e in exc.errors()]
    return problem_response(ProblemError("validation_failed", errors=errors), request.url.path)


async def _on_http(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = {401: "unauthenticated", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}.get(
        exc.status_code, "validation_failed" if exc.status_code < 500 else "internal_error"
    )
    # FastAPI answers 400 to an unreadable body; the registry has one status for invalid requests.
    status = 422 if exc.status_code == 400 else exc.status_code
    error = ProblemError(code, status=status, detail=HTTPStatus(status).phrase)
    response = problem_response(error, request.url.path)
    for name, value in (exc.headers or {}).items():
        response.headers[name] = value
    return response


def unstorable(error: DataError) -> ProblemError:
    """Postgres refused a value itself, for example text with a NUL character or a number out of range."""
    log.warning("unstorable_value", error=str(error.orig))
    return ProblemError("validation_failed", detail="A value contains characters or numbers that cannot be stored.")


async def _on_data_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DataError)
    return problem_response(unstorable(exc), request.url.path)


async def _on_unhandled(request: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled_exception", path=request.url.path, exc_info=exc)
    return problem_response(ProblemError("internal_error"), request.url.path)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ProblemError, _on_problem)
    app.add_exception_handler(RequestValidationError, _on_validation)
    app.add_exception_handler(StarletteHTTPException, _on_http)
    app.add_exception_handler(DataError, _on_data_error)
    app.add_exception_handler(Exception, _on_unhandled)


def _problem_doc(title: str) -> dict[str, Any]:
    schema = {"$ref": "#/components/schemas/Problem"}
    return {"model": Problem, "description": title, "content": {"application/problem+json": {"schema": schema}}}


# Documents the error body in OpenAPI. Usage: APIRouter(tags=[...], responses=PROBLEM_RESPONSES)
PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: _problem_doc("Sign in to continue"),
    403: _problem_doc("Your role does not allow this"),
    404: _problem_doc("Not found, or not visible to you"),
    409: _problem_doc("The resource is in a conflicting state"),
    422: _problem_doc("The request is invalid"),
}
