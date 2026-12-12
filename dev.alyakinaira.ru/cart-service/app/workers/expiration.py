import asyncio
import logging
from datetime import datetime, timezone
from sqlalchemy import delete
from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.kafka.producer import kafka_producer
from app.models.cart import CartItem

logger = logging.getLogger(__name__)


class ReservationExpirationWorker:
    """
    Фоновый процесс, который каждые N секунд находит позиции с истекшим
    таймером резерва (expires_at <= now), удаляет их из БД и отправляет
    событие artwork_released в Kafka.
    """

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info(
            f"[EXPIRATION WORKER] Запущен (проверка каждые "
            f"{settings.EXPIRATION_CHECK_INTERVAL_SECONDS} сек.)"
        )

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("[EXPIRATION WORKER] Остановлен")

    async def _run_loop(self) -> None:
        while self._running:
            try:
                await self.release_expired_items()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error(f"[EXPIRATION WORKER ERROR] Ошибка при очистке резервов: {exc}")

            await asyncio.sleep(settings.EXPIRATION_CHECK_INTERVAL_SECONDS)

    async def release_expired_items(self) -> list[int]:
        """
        Атомарно удаляет просроченные записи из cart_items и возвращает список
        освобожденных artwork_id.
        """
        now = datetime.now(timezone.utc)
        released_ids: list[int] = []

        async with AsyncSessionLocal() as session:
            async with session.begin():
                # DELETE ... RETURNING гарантирует, что при нескольких репликах сервиса
                # каждая просроченная запись будет удалена и обработана ровно один раз
                stmt = (
                    delete(CartItem)
                    .where(CartItem.expires_at <= now)
                    .returning(CartItem.artwork_id)
                )
                result = await session.execute(stmt)
                released_ids = list(result.scalars().all())

        if released_ids:
            logger.info(f"[RESERVE EXPIRED] Истекло время брони (20 мин) для картин: {released_ids}")
            await kafka_producer.publish_released(artwork_ids=released_ids, reason="expired")

        return released_ids


expiration_worker = ReservationExpirationWorker()

