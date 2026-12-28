from decimal import Decimal
from typing import Any
import httpx
from fastapi import HTTPException, status
from app.core.config import settings
from app.core.logging import get_trace_headers, logger


class CatalogClient:
    """
    Асинхронный HTTP-клиент для получения актуальных данных о картинах из catalog-service.
    """

    def __init__(self) -> None:
        self.base_url = settings.CATALOG_SERVICE_URL.rstrip("/")
        self.timeout = httpx.Timeout(3.0, connect=1.5)

    async def get_artworks_map(self) -> dict[int, dict[str, Any]]:
        """
        Запрашивает актуальный список картин из catalog-service (/api/catalog/items)
        и возвращает словарь {artwork_id: artwork_data} для быстрого поиска O(1).
        """
        url = f"{self.base_url}/api/catalog/items"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, headers=get_trace_headers())
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            logger.error(f"[CATALOG CLIENT TIMEOUT] Превышено время ожидания {url}: {exc}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Сервис каталога временно не отвечает, попробуйте через несколько секунд",
            ) from exc
        except httpx.HTTPError as exc:
            logger.error(f"[CATALOG CLIENT ERROR] Ошибка запроса к {url}: {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Ошибка связи с сервисом каталога",
            ) from exc

        items = data.get("items", [])
        artworks_map: dict[int, dict[str, Any]] = {}
        for item in items:
            try:
                art_id = int(item["id"])
                artworks_map[art_id] = {
                    "id": art_id,
                    "title": item.get("title", "Без названия"),
                    "author": item.get("author", "Неизвестный автор"),
                    "material": item.get("material"),
                    "size": item.get("size"),
                    "price": Decimal(str(item.get("price", 0))),
                    "image_url": item.get("image_url", ""),
                    "status": item.get("status", "available"),
                    "is_available": bool(item.get("is_available", True)),
                }
            except (KeyError, ValueError, TypeError) as exc:
                logger.warning(f"[CATALOG CLIENT PARSE WARN] Некорректная карточка картины: {exc}")
                continue

        return artworks_map

    async def get_artwork_by_id(self, artwork_id: int) -> dict[str, Any]:
        """
        Возвращает актуальную информацию по одной картине или выбрасывает 404/409,
        если картина не найдена или уже продана.
        """
        artworks_map = await self.get_artworks_map()
        artwork = artworks_map.get(artwork_id)

        if artwork is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Картина ID={artwork_id} не найдена или уже продана",
            )

        if artwork["status"] == "sold" or not artwork["is_available"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Картина «{artwork['title']}» уже продана или снята с продажи",
            )

        return artwork


catalog_client = CatalogClient()
