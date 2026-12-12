import jwt
from jwt.exceptions import InvalidTokenError
from app.core.config import settings


def decode_access_token(token: str) -> str | None:
    """
    Проверяет подпись и срок действия JWT-токена от auth-service.
    Возвращает user_id (в виде строки) или None, если токен недействителен.
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        # Поддерживаем оба популярных варианта названия поля ID в payload (sub или user_id)
        user_id = payload.get("sub") or payload.get("user_id")
        if user_id is None:
            return None
        return str(user_id)
    except InvalidTokenError:
        return None

