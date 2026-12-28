import asyncio
import json
from aiokafka import AIOKafkaConsumer
from pydantic import ValidationError
from sqlalchemy import delete, select
from app.core.config import settings
from app.core.logging import KafkaTraceContext, logger
from app.db.session import AsyncSessionLocal
from app.models.cart import Cart, CartItem
from app.schemas.events import ArtworkForceUnlistedEvent, OrderCreatedEvent


class CartKafkaConsumer:
    """
    Асинхронный Kafka-консьюмер для обработки событий от order-service и catalog-service.
    """

    def __init__(self) -> None:
        self._consumer: AIOKafkaConsumer | None = None
        self._task: asyncio.Task | None = None
        self._running = False

    async def start(self) -> None:
        self._consumer = AIOKafkaConsumer(
            settings.KAFKA_ORDER_TOPIC,
            settings.KAFKA_CATALOG_TOPIC,
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            group_id=settings.KAFKA_GROUP_ID,
            auto_offset_reset="latest",
            enable_auto_commit=False,
            value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        )
        await self._consumer.start()
        self._running = True
        self._task = asyncio.create_task(self._consume_loop())
        logger.info(
            f"[KAFKA CONSUMER] Подписан на топики: "
            f"'{settings.KAFKA_ORDER_TOPIC}', '{settings.KAFKA_CATALOG_TOPIC}'"
        )

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        if self._consumer is not None:
            await self._consumer.stop()
            self._consumer = None
        logger.info("[KAFKA CONSUMER] Остановлен")

    async def _consume_loop(self) -> None:
        if self._consumer is None:
            return

        while self._running:
            try:
                async for msg in self._consumer:
                    if not self._running:
                        break
                    await self._handle_message(msg.value)
                    # Фиксируем смещение (offset) в Kafka только после успешной записи в БД
                    await self._consumer.commit()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error(f"[KAFKA CONSUMER ERROR] Ошибка в цикле чтения: {exc}")
                await asyncio.sleep(2)

    async def _handle_message(self, raw_payload: dict) -> None:
        if not isinstance(raw_payload, dict):
            return

        with KafkaTraceContext(raw_payload):
            event_type = raw_payload.get("event")

            # 1. Заказ успешно создан -> очищаем корзину, НЕ отправляя artwork_released в каталог
            if event_type == "order_created":
                try:
                    event = OrderCreatedEvent.model_validate(raw_payload)
                except ValidationError as exc:
                    logger.warning(f"[KAFKA VALIDATION WARN] Некорректный order_created: {exc}")
                    return

                await self._on_order_created(event)

            # 2. Админ принудительно снял картину с продажи -> убираем её из корзины
            elif event_type == "artwork_force_unlisted":
                try:
                    event = ArtworkForceUnlistedEvent.model_validate(raw_payload)
                except ValidationError as exc:
                    logger.warning(f"[KAFKA VALIDATION WARN] Некорректный artwork_force_unlisted: {exc}")
                    return

                await self._on_artwork_force_unlisted(event)

    async def _on_order_created(self, event: OrderCreatedEvent) -> None:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                if event.user_id:
                    # Удаляем корзину конкретного пользователя (позиции удалятся по CASCADE)
                    stmt = select(Cart).where(Cart.user_id == str(event.user_id))
                    result = await session.execute(stmt)
                    cart = result.scalar_one_or_none()
                    if cart:
                        await session.delete(cart)

                if event.artwork_ids:
                    # Дополнительная страховка: удаляем купленные картины из любых корзин по их ID
                    await session.execute(
                        delete(CartItem).where(CartItem.artwork_id.in_(event.artwork_ids))
                    )

        logger.info(
            f"[ORDER SYNC] Корзина очищена после создания заказа #{event.order_id} "
            f"(картины {event.artwork_ids} перешли в резерв заказа)"
        )

    async def _on_artwork_force_unlisted(self, event: ArtworkForceUnlistedEvent) -> None:
        if not event.artwork_ids:
            return

        async with AsyncSessionLocal() as session:
            async with session.begin():
                await session.execute(
                    delete(CartItem).where(CartItem.artwork_id.in_(event.artwork_ids))
                )

        logger.info(
            f"[CATALOG SYNC] Картины {event.artwork_ids} удалены из корзин "
            f"после принудительного снятия с продажи администратором"
        )


kafka_consumer = CartKafkaConsumer()
