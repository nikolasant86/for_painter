from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.logging import logger
from app.db.session import get_db_session
from app.kafka.producer import kafka_producer
from app.schemas.artwork import ArtworkViewResponse, CatalogListResponse
from app.services.catalog_service import CatalogService

router = APIRouter()


def get_client_ip(request: Request) -> str:
    xff = request.headers.get("X-Forwarded-For")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "Unknown IP"


@router.get("/items", response_model=CatalogListResponse)
async def get_catalog_items(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> CatalogListResponse:
    client_ip = get_client_ip(request)
    try:
        service = CatalogService(session)
        items = await service.get_active_catalog()
        logger.info(f"[CATALOG LIST] IP: {client_ip} загрузил каталог ({len(items)} работ)")
        return CatalogListResponse(items=items)
    except Exception as e:
        logger.error(f"[CATALOG LIST ERROR] {e}")
        raise HTTPException(status_code=500, detail="Database error")


@router.post("/items/{item_id}/view", response_model=ArtworkViewResponse)
async def register_item_view(
    item_id: int,
    request: Request,
) -> ArtworkViewResponse:
    client_ip = get_client_ip(request)
    logger.info(f"[ARTWORK VIEW] IP: {client_ip} открыл карточку картины ID={item_id}")

    await kafka_producer.send_artwork_viewed(item_id=item_id, client_ip=client_ip)
    return ArtworkViewResponse(artwork_id=item_id)

