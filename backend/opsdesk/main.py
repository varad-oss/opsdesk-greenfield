"""Application factory. Not expected to change after I0."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from typing import Literal

import structlog
from fastapi import APIRouter, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from opsdesk.core import db
from opsdesk.core.config import REPO_ROOT, get_settings
from opsdesk.core.errors import install_error_handlers
from opsdesk.core.events import subscribe
from opsdesk.core.idempotency import IdempotencyMiddleware
from opsdesk.core.jobs import register_jobs, run_job_loop
from opsdesk.core.tracing import TRACE_HEADER, TraceIdMiddleware, configure_logging
from opsdesk.core.web import mount_web
from opsdesk.modules import MODULES

API_PREFIX = "/api/v1"
WEB_DIST: Path = REPO_ROOT / "web" / "dist"
log = structlog.get_logger(__name__)
health_router = APIRouter(tags=["platform"])


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    db: Literal["ok", "unavailable"]
    version: str


@health_router.get("/health")
async def health(response: Response) -> Health:
    try:
        async with db.get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        response.status_code = 503
        return Health(status="degraded", db="unavailable", version=version("opsdesk"))
    return Health(status="ok", db="ok", version=version("opsdesk"))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    job_loop = asyncio.create_task(run_job_loop()) if get_settings().background_loops else None
    try:
        yield
    finally:
        if job_loop is not None:
            job_loop.cancel()
            with suppress(asyncio.CancelledError):
                await job_loop
        await db.dispose_engine()


def _operation_id(route: APIRoute) -> str:
    return f"{route.tags[0]}_{route.name}" if route.tags else route.name


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="OpsDesk API",
        version=version("opsdesk"),
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
    )
    install_error_handlers(app)
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origin_list,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", TRACE_HEADER, "Last-Event-ID"],
        expose_headers=[TRACE_HEADER, "Content-Disposition"],
    )
    app.add_middleware(TraceIdMiddleware)

    app.include_router(health_router, prefix=API_PREFIX)
    for module in MODULES:
        app.include_router(import_module(f"opsdesk.{module}.api").router, prefix=API_PREFIX)
        register_jobs(import_module(f"opsdesk.{module}.jobs").JOBS)
        for pattern, handler in import_module(f"opsdesk.{module}.events").SUBSCRIPTIONS:
            subscribe(pattern, handler)
    mount_web(app, WEB_DIST)
    return app


app = create_app()
