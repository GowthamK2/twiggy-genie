from fastapi import APIRouter

from backend.app.api.health import router as health_router
from backend.app.api.readiness import router as readiness_router

api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(readiness_router)