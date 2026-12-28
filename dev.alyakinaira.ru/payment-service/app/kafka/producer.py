import json
import os
from aiokafka import AIOKafkaProducer
from fastapi import HTTPException, status
from app.core.config import settings
from app.core.logging import inject_kafka_context, logger


class KafkaPaymentProducer:
    def __init__(self) -> None:
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        if self._producer is not None:
            return
        try:
            self._producer = AIOKafkaProducer(
                bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
                client_id=f"payment-producer-{os.getpid()}",
                request_timeout_ms=5000,
                value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
                key_serializer=lambda k: str(k).encode("utf-8") if k is not None else None,
            )
            await self._producer.start()
            logger.info(f"[KAFKA PRODUCER] Запущен ({settings.KAFKA_BOOTSTRAP_SERVERS})")
        except Exception as exc:
            self._producer = None
            logger.error(f"[KAFKA PRODUCER ERROR] Не удалось запустить продюсер: {exc}")

    async def stop(self) -> None:
        if self._producer is not None:
            try:
                await self._producer.stop()
                logger.info("[KAFKA PRODUCER] Остановлен")
            except Exception as exc:
                logger.warning(f"[KAFKA PRODUCER WARN] Ошибка при остановке: {exc}")
            finally:
                self._producer = None

    async def publish_payment_event(self, event_payload: dict, key: str) -> None:
        if self._producer is None:
            await self.start()
        if self._producer is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Kafka producer не инициализирован",
            )
        try:
            enriched_payload = inject_kafka_context(event_payload)
            await self._producer.send_and_wait(
                topic=settings.KAFKA_PAYMENT_TOPIC,
                value=enriched_payload,
                key=key,
            )
        except Exception as exc:
            logger.error(f"[KAFKA PUBLISH ERROR] {exc}")
            await self.stop()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Не удалось отправить событие оплаты в Kafka: {exc}",
            ) from exc


kafka_producer = KafkaPaymentProducer()
