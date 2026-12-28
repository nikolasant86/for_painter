import asyncio
import json
import os
from aiokafka import AIOKafkaConsumer
from aiokafka.errors import KafkaError
from app.core.config import settings
from app.core.logging import KafkaTraceContext, logger
from app.db.session import async_session_factory
from app.services.order_service import OrderService


class KafkaPaymentConsumer:
    def __init__(self) -> None:
        self._consumer: AIOKafkaConsumer | None = None
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._consume_loop(), name="kafka-payment-consumer")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        await self._cleanup_consumer()

    async def _cleanup_consumer(self) -> None:
        if self._consumer is not None:
            try:
                await self._consumer.stop()
                logger.info("[KAFKA CONSUMER] Остановлен")
            except Exception as exc:
                logger.warning(f"[KAFKA CONSUMER WARN] Ошибка при остановке: {exc}")
            finally:
                self._consumer = None

    async def _consume_loop(self) -> None:
        while True:
            try:
                logger.info(f"[KAFKA CONSUMER] Подключение к {settings.KAFKA_BOOTSTRAP_SERVERS}...")
                self._consumer = AIOKafkaConsumer(
                    settings.KAFKA_PAYMENT_TOPIC,
                    bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
                    group_id=settings.KAFKA_GROUP_ID,
                    auto_offset_reset="earliest",
                    enable_auto_commit=False,
                    client_id=os.environ.get("HOSTNAME", "order-service-pod"),
                )
                await self._consumer.start()
                logger.info(f"[KAFKA CONSUMER] Активен, подписка на топик: {settings.KAFKA_PAYMENT_TOPIC}")

                async for msg in self._consumer:
                    try:
                        if msg.value:
                            event = json.loads(msg.value.decode("utf-8"))
                            with KafkaTraceContext(event):
                                event_type = event.get("event")
                                order_id = event.get("order_id")
                                if order_id and event_type in ("order_paid", "order_cancelled"):
                                    async with async_session_factory() as session:
                                        service = OrderService(session)
                                        await service.sync_status_from_payment_event(
                                            order_id=int(order_id),
                                            event_type=event_type,
                                        )
                        await self._consumer.commit()
                    except Exception as exc:
                        logger.error(f"[PAYMENT SYNC ERROR] Ошибка обработки события оплаты: {exc}")
            except asyncio.CancelledError:
                break
            except KafkaError as exc:
                logger.error(f"[KAFKA CONSUMER ERROR] Сбой брокера: {exc}. Повтор через 3 сек...")
                await self._cleanup_consumer()
                await asyncio.sleep(3)
            except Exception as exc:
                logger.error(f"[KAFKA CONSUMER ERROR] Сбой консьюмера: {exc}. Повтор через 3 сек...")
                await self._cleanup_consumer()
                await asyncio.sleep(3)


kafka_consumer = KafkaPaymentConsumer()
