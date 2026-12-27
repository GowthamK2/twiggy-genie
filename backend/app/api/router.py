
from fastapi import APIRouter

from backend.app.api.addresses import router as addresses_router
from backend.app.api.auth import router as auth_router
from backend.app.api.cart import router as cart_router
from backend.app.api.catalogue import router as catalogue_router
from backend.app.api.chat import router as chat_router
from backend.app.api.checkout import router as checkout_router
from backend.app.api.conversations import router as conversations_router
from backend.app.api.group_orders import router as group_orders_router
from backend.app.api.health import router as health_router
from backend.app.api.orders import router as orders_router
from backend.app.api.profile import router as profile_router
from backend.app.api.readiness import router as readiness_router

api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(readiness_router)
api_router.include_router(auth_router)
api_router.include_router(profile_router)
api_router.include_router(addresses_router)
api_router.include_router(catalogue_router)
api_router.include_router(chat_router)
api_router.include_router(cart_router)
api_router.include_router(checkout_router)
api_router.include_router(orders_router)
api_router.include_router(conversations_router)

api_router.include_router(group_orders_router)
