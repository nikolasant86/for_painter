from fastapi import APIRouter
from app.api.v1.endpoints import notifications

api_router = APIRouter()

api_router.include_router(
    notifications.router,
    prefix="/api/v1/notifications",
    tags=["Notifications v1"],
)

api_router.include_router(
    notifications.router,
    prefix="/api/notifications",
    tags=["Notifications Legacy"],
    include_in_schema=False,
)
