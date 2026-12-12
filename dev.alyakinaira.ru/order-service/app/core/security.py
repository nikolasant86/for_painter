import jwt
from jwt import InvalidTokenError
from app.core.config import settings


def decode_access_token(token: str) -> str | None:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        sub = payload.get("sub") or payload.get("user_id")
        return str(sub) if sub is not None else None
    except InvalidTokenError:
        return None

