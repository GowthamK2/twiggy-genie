
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from backend.app.api.eval_token import router as eval_router
from backend.app.api.health import HealthResponse, health_check
from backend.app.api.router import api_router
from backend.app.core.config import get_settings
from backend.app.core.exceptions import register_exception_handlers
from backend.app.core.logging import configure_logging, get_logger
from backend.app.mcp.server import create_mcp_runtime

settings = get_settings()

configure_logging(settings.log_level)

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(
    application: FastAPI,
) -> AsyncIterator[None]:
    logger.info(
        "Starting %s version %s",
        settings.app_name,
        settings.app_version,
    )

    logger.info(
        "Application environment: %s",
        settings.app_env,
    )

    runtime = create_mcp_runtime()

    async with runtime.server.session_manager.run():
        application.state.mcp_runtime = runtime

        logger.info(
            "MCP session manager started"
        )

        try:
            yield

        finally:
            application.state.mcp_runtime = None

            logger.info(
                "MCP session manager shutting down"
            )

    logger.info(
        "Twiggy Genie shutting down"
    )


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "AI-powered food ordering platform with "
        "Commerce API and Model Context Protocol integration."
    ),
    debug=(
        settings.app_debug
        and settings.app_env != "production"
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(
    api_router,
    prefix=settings.api_prefix,
)

app.include_router(eval_router)

register_exception_handlers(app)


frontend_dist = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "dist"
)

serve_frontend = (
    settings.app_env == "production"
    and (frontend_dist / "index.html").is_file()
)


def root() -> dict[str, str]:
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "documentation": "/docs",
    }


if not serve_frontend:
    app.add_api_route(
        "/",
        root,
        methods=["GET"],
        tags=["Application"],
    )


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
)
def root_health() -> HealthResponse:
    return health_check()


class MCPEndpoint:
    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        application = scope["app"]

        runtime = getattr(
            application.state,
            "mcp_runtime",
            None,
        )

        if runtime is None:
            response = JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "MCP_UNAVAILABLE",
                        "message": (
                            "MCP service is unavailable"
                        ),
                    }
                },
            )

            await response(
                scope,
                receive,
                send,
            )

            return

        internal_scope = dict(scope)

        internal_scope["path"] = "/"
        internal_scope["raw_path"] = b"/"
        internal_scope["root_path"] = ""

        await runtime.application(
            internal_scope,
            receive,
            send,
        )


app.router.routes.append(
    Route(
        "/mcp",
        endpoint=MCPEndpoint(),
        methods=[
            "GET",
            "POST",
            "DELETE",
        ],
        name="mcp",
    )
)

# Keep this mount after API and MCP routes.
if serve_frontend:
    app.mount(
        "/",
        StaticFiles(
            directory=frontend_dist,
            html=True,
        ),
        name="frontend",
    )
