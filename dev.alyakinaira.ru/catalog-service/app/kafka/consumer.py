import asyncio
from datetime import datetime
import json
import os
from aiokafka import AIOKafkaConsumer
from aiokafka.errors import KafkaError
from app.core.config import settings
from app.core.logging import KafkaTraceContext, logger
from app.db.session import async_session_factory
from app.services.catalog_service import CatalogService

RESERVE_EVENTS = {
    "artwork_reserved",
    "order_created",
    "cart_item_added",
    "cart_reserved",
}

RELEASE_EVENTS = {
    "artwork_released",
    "order_cancelled",
    "cart_item_removed",
    "cart_expired",
    "cart_cleared",
}

SOLD_EVENTS = {
    "order_paid",
}

def extract_artwork_ids(event: dict) -> list[int]:
    """Извлекает ID картин как из списка 'artwork_ids', так и из одиночного поля 'artwork_id'."""
    raw_items: list = []
    if isinstance(event.get("artwork_ids"), list):
        raw_items.extend(event["artwork_ids"])
    if event.get("artwork_id") is not None:
        raw_items.append(event["artwork_id"])

    result: list[int] = []
    for item in raw_items:
        try:
            val = int(item)
            if val not in result:
                result.append(val)
        except (ValueError, TypeError):
            logger.warning(f"[KAFKA SYNC] Пропущен нечисловой artwork_id: {item}")
    return result

def parse_reserved_until(raw_value: str | int | float | None) -> datetime | None:
    """Преобразует ISO-строку или Unix timestamp из события в timezone-aware datetime."""
    if raw_value is None:
        return None
    if isinstance(raw_value, (int, float)):
        return datetime.fromtimestamp(raw_value).astimezone()
    if isinstance(raw_value, str):
        try:
            return datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        except ValueError:
            logger.warning(f"[KAFKA SYNC] Некорректный формат reserved_until: {raw_value}")
    return None

class KafkaEventsConsumer:
    def __init__(self) -> None:
        self._consumer: AIOKafkaConsumer | None = None
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._consume_loop(), name="kafka-events-consumer")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        if self._consumer is not None:
            try:
                await self._consumer.stop()
                logger.info("[KAFKA CONSUMER] Остановлен")
            except Exception as e:
                logger.warning(f"[KAFKA CONSUMER WARN] Ошибка при остановке: {e}")
            finally:
                self._consumer = None

    async def _handle_message(self, topic: str, raw_value: bytes | None) -> None:
        if not raw_value:
            return

        event = json.loads(raw_value.decode("utf-8"))
        with KafkaTraceContext(event):
            event_type = event.get("event")
            artwork_ids = extract_artwork_ids(event)

            if not artwork_ids or not event_type:
                return

            async with async_session_factory() as session:
                service = CatalogService(session)

                if event_type in RESERVE_EVENTS:
                    reserved_until = parse_reserved_until(event.get("reserved_until"))
                    updated = await service.reserve_artworks(artwork_ids, reserved_until)
                    logger.info(
                        f"[RESERVE] Топик '{topic}': картины {artwork_ids} отложены "
                        f"(событие '{event_type}', обновлено: {updated})"
                    )

                elif event_type in RELEASE_EVENTS:
                    updated = await service.release_artworks(artwork_ids)
                    logger.info(
                        f"[RELEASE] Топик '{topic}': картины {artwork_ids} возвращены в продажу "
                        f"(событие '{event_type}', обновлено: {updated})"
                    )

                elif event_type in SOLD_EVENTS:
                    updated = await service.mark_artworks_sold(artwork_ids)
                    logger.info(
                        f"[SOLD] Топик '{topic}': картины {artwork_ids} куплены и сняты с витрины "
                        f"(заказ #{event.get('order_id')}, обновлено: {updated})"
                    )

    async def _consume_loop(self) -> None:
        topics = [settings.KAFKA_ORDER_TOPIC, settings.KAFKA_PAYMENT_TOPIC, settings.KAFKA_CART_TOPIC]
        while True:
            try:
                logger.info(f"[KAFKA CONSUMER] Подключение к {settings.KAFKA_BOOTSTRAP_SERVERS}...")
                self._consumer = AIOKafkaConsumer(
                    *topics,
                    bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
                    group_id=settings.KAFKA_GROUP_ID,
                    auto_offset_reset="earliest",
                    enable_auto_commit=False,
                    client_id=os.environ.get("HOSTNAME", "catalog-service-pod"),
                )
                await self._consumer.start()
                logger.info(f"[KAFKA CONSUMER] Активен, подписка на топики: {topics}")

                async for msg in self._consumer:
                    try:
                        await self._handle_message(msg.topic, msg.value)
                        await self._consumer.commit()
                    except Exception as e:
                        logger.error(
                            f"[KAFKA SYNC ERROR] Ошибка обработки сообщения из '{msg.topic}': {e}"
                        )
            except asyncio.CancelledError:
                break
            except KafkaError as e:
                logger.error(f"[KAFKA CONSUMER ERROR] Сбой брокера: {e}. Повтор через 3 сек...")
                await self._cleanup_consumer()
                await asyncio.sleep(3)
            except Exception as e:
                logger.error(f"[KAFKA CONSUMER ERROR] Сбой консьюмера: {e}. Повтор через 3 сек...")
                await self._cleanup_consumer()
                await asyncio.sleep(3)

    async def _cleanup_consumer(self) -> None:
        if self._consumer is not None:
            try:
                await self._consumer.stop()
            except Exception:
                pass
            self._consumer = None

kafka_consumer = KafkaEventsConsumer()
