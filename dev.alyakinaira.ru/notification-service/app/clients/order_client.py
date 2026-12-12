from typing import Any
import httpx
from app.core.config import settings
from app.core.logging import logger


class OrderClient:
    def __init__(self) -> None:
        self._base_url = settings.ORDER_SERVICE_URL.rstrip("/")

    async def get_order_details(self, order_id: int) -> dict[str, Any] | None:
        url = f"{self._base_url}/api/v1/orders/{order_id}"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(url)
                if response.status_code == 200:
                    return response.json()
                logger.warning(
                    "[ORDER CLIENT] Не удалось получить заказ #%s: status=%s, body=%s",
                    order_id,
                    response.status_code,
                    response.text,
                )
        except Exception as exc:
            logger.error("[ORDER CLIENT ERROR] Ошибка запроса заказа #%s: %s", order_id, exc)
        return None


order_client = OrderClient()

