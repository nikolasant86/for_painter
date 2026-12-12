from datetime import datetime
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.artwork import Artwork


class CatalogService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def release_expired_reservations(self) -> int:
        """Автоматически возвращает в продажу картины с истекшим сроком брони."""
        stmt = (
            update(Artwork)
            .where(
                Artwork.status == "reserved",
                Artwork.reserved_until.is_not(None),
                Artwork.reserved_until < func.now(),
            )
            .values(
                status="available",
                reserved_until=None,
                is_available=True,
            )
        )
        result = await self.session.execute(stmt)
        return result.rowcount or 0

    async def get_active_catalog(self) -> list[Artwork]:
        """Сбрасывает истекшие резервы и возвращает все непроданные работы."""
        await self.release_expired_reservations()
        await self.session.commit()

        stmt = (
            select(Artwork)
            .where(Artwork.status != "sold")
            .order_by(Artwork.sort_order.asc(), Artwork.id.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def reserve_artworks(
        self,
        artwork_ids: list[int],
        reserved_until: datetime | None = None,
    ) -> int:
        """Переводит картины в статус 'reserved', если они еще не проданы."""
        if not artwork_ids:
            return 0

        stmt = (
            update(Artwork)
            .where(
                Artwork.id.in_(artwork_ids),
                Artwork.status != "sold",
            )
            .values(
                status="reserved",
                reserved_until=reserved_until,
                is_available=True,
            )
        )
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount or 0

    async def release_artworks(self, artwork_ids: list[int]) -> int:
        """Возвращает картины в свободную продажу (если они не были куплены)."""
        if not artwork_ids:
            return 0

        stmt = (
            update(Artwork)
            .where(
                Artwork.id.in_(artwork_ids),
                Artwork.status != "sold",
            )
            .values(
                status="available",
                reserved_until=None,
                is_available=True,
            )
        )
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount or 0

    async def mark_artworks_sold(self, artwork_ids: list[int]) -> int:
        """Окончательно снимает картины с продажи после оплаты заказа."""
        if not artwork_ids:
            return 0

        stmt = (
            update(Artwork)
            .where(Artwork.id.in_(artwork_ids))
            .values(
                status="sold",
                reserved_until=None,
                is_available=False,
            )
        )
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount or 0

