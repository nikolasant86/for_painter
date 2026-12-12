from fastapi import APIRouter
from app.api.v1.endpoints import catalog

api_router = APIRouter()

# Новое версионированное API
api_router.include_router(
    catalog.router,
    prefix="/api/v1/catalog",
    tags=["Catalog v1"],
)

# Обратная совместимость со старыми путями
api_router.include_router(
    catalog.router,
    prefix="/api/catalog",
    tags=["Catalog Legacy"],
    include_in_schema=False,
)

