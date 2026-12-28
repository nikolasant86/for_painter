import asyncio
import json
from aiokafka import AIOKafkaConsumer

from app.core.config import settings
from app.core.logging import KafkaTraceContext, logger
from app.db.session import async_session_factory
from app.services.notification_service import NotificationService


class NotificationKafkaConsumer:
    def __init__(self) -> None:
        self._consumer: AIOKafkaConsumer | None = None
        self._task: asyncio.Task | None = None
        self._running = False

    async def start(self) -> None:
        topics = [
            settings.KAFKA_AUTH_EVENTS_TOPIC,
            settings.KAFKA_ORDER_TOPIC,
            settings.KAFKA_PAYMENT_TOPIC,
        ]
        self._consumer = AIOKafkaConsumer(
            *topics,
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            group_id=settings.KAFKA_GROUP_ID,
            auto_offset_reset="earliest",
            enable_auto_commit=True,
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
        )
        await self._consumer.start()
        self._running = True
        self._task = asyncio.create_task(self._consume_loop())
        logger.info(
            "[KAFKA CONSUMER] Запущен (%s), подписка на топики: %s",
            settings.KAFKA_BOOTSTRAP_SERVERS,
            topics,
        )

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        if self._consumer is not None:
            await self._consumer.stop()
            self._consumer = None
            logger.info("[KAFKA CONSUMER] Остановлен")

    async def _consume_loop(self) -> None:
        assert self._consumer is not None
        try:
            async for msg in self._consumer:
                if not self._running:
                    break
                await self._dispatch(msg.topic, msg.value)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("[KAFKA CONSUMER ERROR] Сбой цикла чтения сообщений")

    async def _dispatch(self, topic: str, payload: dict) -> None:
        if not isinstance(payload, dict):
            return

        with KafkaTraceContext(payload):
            event_name = payload.get("event_type") or payload.get("event")
            logger.info("[KAFKA EVENT] Топик='%s' | Событие='%s'", topic, event_name)

            async with async_session_factory() as session:
                service = NotificationService(session)
                try:
                    if topic == settings.KAFKA_AUTH_EVENTS_TOPIC and event_name == "user_registered":
                        await service.handle_user_registered(payload)
                    elif topic == settings.KAFKA_ORDER_TOPIC:
                        if event_name == "order_created":
                            await service.handle_order_created(payload)
                        elif event_name == "order_paid":
                            await service.handle_order_paid(payload)
                        elif event_name == "order_cancelled":
                            await service.handle_order_cancelled(payload)
                    elif topic == settings.KAFKA_PAYMENT_TOPIC:
                        if event_name == "order_paid":
                            await service.handle_order_paid(payload)
                        elif event_name == "order_cancelled":
                            await service.handle_order_cancelled(payload)
                except Exception:
                    logger.exception(
                        "[EVENT HANDLER ERROR] Ошибка обработки события '%s' из топика '%s'",
                        event_name,
                        topic,
                    )


kafka_consumer = NotificationKafkaConsumer()
