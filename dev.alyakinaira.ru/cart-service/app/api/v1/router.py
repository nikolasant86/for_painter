from fastapi import APIRouter
from app.api.v1 import cart, internal

api_router = APIRouter()
api_router.include_router(cart.router)
api_router.include_router(internal.router)

