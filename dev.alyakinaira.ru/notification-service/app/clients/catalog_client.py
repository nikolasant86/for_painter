from typing import Any
import httpx
from app.core.config import settings
from app.core.logging import get_trace_headers, logger


class CatalogClient:
    def __init__(self) -> None:
        self._base_url = settings.CATALOG_SERVICE_URL.rstrip("/")

    async def get_artwork_details(self, artwork_id: str | int) -> dict[str, Any] | None:
        url = f"{self._base_url}/api/v1/catalog/items"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(url, headers=get_trace_headers())
                if response.status_code == 200:
                    items = response.json().get("items") or []
                    for item in items:
                        if str(item.get("id")) == str(artwork_id):
                            return item
        except Exception as exc:
            logger.warning("[CATALOG CLIENT] Не удалось получить данные работы #%s: %s", artwork_id, exc)
        return None


catalog_client = CatalogClient()
