from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CartOwner, get_cart_owner, require_authenticated_user
from app.core.config import settings
from app.db.session import get_db
from app.schemas.cart import (
    CartItemAddedOut,
    CartItemAddIn,
    CartMergeIn,
    CartOut,
)
from app.services.cart_service import cart_service

router = APIRouter(prefix="/cart", tags=["Cart"])


@router.get("", response_model=CartOut)
async def get_current_cart(
    owner: CartOwner = Depends(get_cart_owner),
    db: AsyncSession = Depends(get_db),
) -> CartOut:
    """
    Возвращает текущую корзину пользователя или гостя (с актуальными данными картин
    и оставшимся временем резерва в секундах).
    """
    return await cart_service.get_cart(db=db, owner=owner)


@router.post("/items", response_model=CartItemAddedOut, status_code=status.HTTP_201_CREATED)
async def add_item_to_cart(
    payload: CartItemAddIn,
    owner: CartOwner = Depends(get_cart_owner),
    db: AsyncSession = Depends(get_db),
) -> CartItemAddedOut:
    """
    Добавляет картину в корзину, ставит резерв на 20 минут и возвращает данные
    для всплывающего уведомления на фронтенде.
    """
    return await cart_service.add_item(db=db, owner=owner, artwork_id=payload.artwork_id)


@router.delete("/items/{artwork_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_item_from_cart(
    artwork_id: int,
    owner: CartOwner = Depends(get_cart_owner),
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Удаляет картину из корзины вручную и возвращает её в статус 'В наличии'.
    """
    await cart_service.remove_item(db=db, owner=owner, artwork_id=artwork_id)


@router.post("/merge", response_model=CartOut)
async def merge_guest_cart(
    payload: CartMergeIn,
    request: Request,
    response: Response,
    user_id: str = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> CartOut:
    """
    Объединяет гостевую корзину (из cookie cart_session_id) с корзиной авторизованного пользователя.
    Вызывается фронтендом сразу после успешного входа или регистрации.
    """
    guest_session_id = request.cookies.get(settings.SESSION_COOKIE_NAME)

    merged_cart = await cart_service.merge_carts(
        db=db,
        user_id=user_id,
        session_id=guest_session_id,
        is_new_user=payload.is_new_user,
    )

    # После переноса товаров очищаем гостевую cookie в браузере, чтобы не оставлять мусор
    if guest_session_id:
        response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/")

    return merged_cart

