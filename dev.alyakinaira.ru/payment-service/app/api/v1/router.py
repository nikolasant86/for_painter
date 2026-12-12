from fastapi import APIRouter
from app.api.v1.endpoints import payments

api_router = APIRouter()

api_router.include_router(
    payments.router,
    prefix="/api/v1/payments",
    tags=["Payments v1"],
)

api_router.include_router(
    payments.router,
    prefix="/api/payments",
    tags=["Payments Legacy"],
    include_in_schema=False,
)
