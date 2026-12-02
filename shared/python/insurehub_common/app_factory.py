"""Standard FastAPI app construction so every service behaves the same at the edges."""

import logging
from collections.abc import Callable, Sequence
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from insurehub_common.http import UpstreamError
from insurehub_common.observability import RequestIdMiddleware, configure_logging
from insurehub_common.settings import CommonSettings

logger = logging.getLogger("insurehub")


def create_app(
    *,
    service_name: str,
    version: str,
    settings: CommonSettings,
    routers: Sequence[APIRouter],
    on_startup: Callable[[], None] | None = None,
    health_check: Callable[[], bool] | None = None,
) -> FastAPI:
    settings.assert_safe_for_environment()
    configure_logging(service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if on_startup:
            on_startup()
        logger.info("startup", extra={"extra_fields": {"version": version}})
        yield

    docs = settings.enable_docs
    app = FastAPI(
        title=service_name,
        version=version,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.add_middleware(RequestIdMiddleware)

    @app.get("/health", tags=["ops"])
    def health() -> JSONResponse:
        ok = health_check() if health_check else True
        return JSONResponse(
            status_code=200 if ok else 503,
            content={"status": "ok" if ok else "degraded", "service": service_name},
        )

    @app.exception_handler(UpstreamError)
    async def upstream_error(_: Request, exc: UpstreamError) -> JSONResponse:
        logger.warning(
            "upstream_error",
            extra={"extra_fields": {"upstream": exc.service, "detail": exc.detail}},
        )
        return JSONResponse(
            status_code=502,
            content={"detail": "upstream_unavailable", "upstream": exc.service},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Strip the echoed input so we never reflect submitted secrets back in errors.
        errors = [
            {"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422, content={"detail": "validation_error", "errors": errors}
        )

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "internal_error"})

    for router in routers:
        app.include_router(router)
    return app
