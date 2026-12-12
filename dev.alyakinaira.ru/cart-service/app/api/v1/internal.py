from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import verify_internal_api_key
from app.db.session import get_db
from app.schemas.cart import InternalCartOut
from app.services.cart_service import cart_service

router = APIRouter(
    prefix="/internal/cart",
    tags=["Internal (Service-to-Service)"],
    dependencies=[Depends(verify_internal_api_key)],
)


@router.get("/{user_id}", response_model=InternalCartOut)
async def get_cart_for_order_checkout(
    user_id: str,
    db: AsyncSession = Depends(get_db),
) -> InternalCartOut:
    """
    Закрытый эндпоинт для order-service.
    Блокирует корзину на время оформления заказа (SELECT ... FOR UPDATE),
    проверяет актуальность резервов и возвращает список товаров с ценами.
    """
    return await cart_service.get_cart_for_checkout(db=db, user_id=user_id)

