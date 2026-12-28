from decimal import Decimal
import httpx
from fastapi import HTTPException, status
from app.core.config import settings
from app.core.logging import get_trace_headers, logger


class CartServiceClient:
    def __init__(self) -> None:
        self.base_url = settings.CART_SERVICE_URL.rstrip("/")
        self.headers = {
            "X-Internal-API-Key": settings.INTERNAL_API_KEY,
        }

    def _build_owner_params(
        self,
        user_id: str | None,
        session_id: str | None,
    ) -> dict[str, str]:
        params: dict[str, str] = {}
        if user_id:
            params["user_id"] = user_id
        if session_id:
            params["session_id"] = session_id
        return params

    async def get_owner_cart_items(
        self,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> list[dict]:
        """Запрашивает состав корзины покупателя у cart-service по внутреннему API."""
        params = self._build_owner_params(user_id, session_id)
        if not params:
            return []

        url = f"{self.base_url}/api/v1/cart/internal/items"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                headers = {**self.headers, **get_trace_headers()}
                response = await client.get(url, params=params, headers=headers)
                if response.status_code == status.HTTP_404_NOT_FOUND:
                    return []
                response.raise_for_status()
                data = response.json()
                # Поддерживаем ответ как в виде списка, так и в виде {"items": [...]}
                if isinstance(data, list):
                    return data
                return data.get("items", [])
        except httpx.HTTPStatusError as exc:
            logger.error(f"[CART CLIENT ERROR] HTTP {exc.response.status_code} от cart-service: {exc.response.text}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Ошибка получения состава корзины из cart-service",
            ) from exc
        except httpx.RequestError as exc:
            logger.error(f"[CART CLIENT ERROR] Сетевая ошибка при обращении к cart-service: {exc}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Сервис корзины временно недоступен",
            ) from exc

    async def clear_owner_cart(
        self,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        """Очищает корзину покупателя после успешного создания заказа."""
        params = self._build_owner_params(user_id, session_id)
        if not params:
            return

        url = f"{self.base_url}/api/v1/cart/internal/clear"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                headers = {**self.headers, **get_trace_headers()}
                response = await client.post(url, params=params, headers=headers)
                if response.status_code not in (status.HTTP_200_OK, status.HTTP_204_NO_CONTENT, status.HTTP_404_NOT_FOUND):
                    response.raise_for_status()
        except Exception as exc:
            # Ошибка очистки корзины не должна откатывать уже созданный заказ
            logger.warning(f"[CART CLIENT WARN] Не удалось очистить корзину после заказа: {exc}")


cart_client = CartServiceClient()

