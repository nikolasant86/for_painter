from dataclasses import dataclass
from fastapi import Header, HTTPException, Request, status
from app.core.config import settings
from app.core.security import decode_access_token


@dataclass
class OrderCustomer:
    user_id: str
    session_id: str | None = None


async def get_order_customer(
    request: Request,
    authorization: str | None = Header(default=None),
) -> OrderCustomer:
    user_id: str | None = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
        user_id = decode_access_token(token)

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Для оформления заказа необходимо войти в аккаунт или зарегистрироваться",
        )

    session_id = request.cookies.get(settings.SESSION_COOKIE_NAME)
    return OrderCustomer(user_id=user_id, session_id=session_id)
