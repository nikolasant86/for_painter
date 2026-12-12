from fastapi import APIRouter
from app.api.v1.endpoints import orders

api_router = APIRouter()

# Новое версионированное API
api_router.include_router(
    orders.router,
    prefix="/api/v1/orders",
    tags=["Orders v1"],
)

# Обратная совместимость со старыми путями
api_router.include_router(
    orders.router,
    prefix="/api/orders",
    tags=["Orders Legacy"],
    include_in_schema=False,
)

