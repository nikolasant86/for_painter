import uuid
from dataclasses import dataclass
from fastapi import Depends, Header, HTTPException, Request, Response, status
from app.core.config import settings
from app.core.security import decode_access_token


@dataclass
class CartOwner:
    user_id: str | None = None
    session_id: str | None = None

    @property
    def is_authenticated(self) -> bool:
        return self.user_id is not None


async def get_cart_owner(
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
) -> CartOwner:
    """
    Определяет владельца корзины:
    1. Если передан валидный Bearer JWT -> возвращает CartOwner(user_id=...).
    2. Иначе берет session_id из cookie (или генерирует новый UUID и ставит Set-Cookie).
    """
    # 1. Проверяем авторизацию по JWT
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
        user_id = decode_access_token(token)
        if user_id:
            return CartOwner(user_id=user_id)

    # 2. Если пользователь не авторизован (гость) — работаем через cookie
    session_id = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not session_id:
        session_id = str(uuid.uuid4())
        response.set_cookie(
            key=settings.SESSION_COOKIE_NAME,
            value=session_id,
            max_age=settings.SESSION_COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            path="/",
        )

    return CartOwner(session_id=session_id)


async def require_authenticated_user(
    authorization: str | None = Header(default=None),
) -> str:
    """
    Строгая зависимость для методов, доступных только после входа/регистрации
    (например, POST /api/v1/cart/merge).
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется авторизация (Bearer token)",
        )

    token = authorization.removeprefix("Bearer ").strip()
    user_id = decode_access_token(token)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный или просроченный токен",
        )

    return user_id


async def verify_internal_api_key(
    x_internal_api_key: str | None = Header(default=None, alias="X-Internal-API-Key"),
) -> None:
    """
    Защита закрытых внутренних эндпоинтов (например, для запросов от order-service).
    """
    if not x_internal_api_key or x_internal_api_key != settings.INTERNAL_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ запрещен: неверный внутренний ключ API",
        )

