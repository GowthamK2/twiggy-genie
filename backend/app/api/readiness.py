
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core.logging import get_logger
from backend.app.db.session import engine

router = APIRouter(tags=["Health"])

logger = get_logger(__name__)


class ReadinessResponse(BaseModel):
    status: str
    database: str


def check_database() -> bool:
    """Check whether the database can execute a query."""
    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT 1")
            ).scalar_one()

            return result == 1

    except SQLAlchemyError as exc:
        logger.warning(
            "Database readiness check failed: %s",
            type(exc).__name__,
        )
        return False


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        503: {
            "model": ReadinessResponse,
            "description": "Database unavailable",
        }
    },
)
def readiness_check():
    """Report whether the application is ready."""

    if not check_database():
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "unavailable",
            },
        )

    return ReadinessResponse(
        status="ready",
        database="connected",
    )
