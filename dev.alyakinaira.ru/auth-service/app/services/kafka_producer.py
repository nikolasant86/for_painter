import json
from datetime import datetime, timezone
from typing import Any

from aiokafka import AIOKafkaProducer

from app.core.config import settings
from app.core.logging import inject_kafka_context, logger


class KafkaEventProducer:
    def __init__(self) -> None:
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        self._producer = AIOKafkaProducer(
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
            key_serializer=lambda k: k.encode("utf-8") if k else None,
            acks="all",
        )
        await self._producer.start()
        logger.info("Kafka producer started (%s)", settings.KAFKA_BOOTSTRAP_SERVERS)

    async def stop(self) -> None:
        if self._producer is not None:
            await self._producer.stop()
            self._producer = None
            logger.info("Kafka producer stopped")

    async def send_auth_event(
        self,
        event_type: str,
        user_id: str,
        payload: dict[str, Any],
    ) -> None:
        if self._producer is None:
            logger.warning("Kafka producer is not initialized, skipping event %s", event_type)
            return

        message = {
            "event_type": event_type,
            "user_id": user_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }

        try:
            enriched_message = inject_kafka_context(message)
            await self._producer.send_and_wait(
                topic=settings.KAFKA_AUTH_EVENTS_TOPIC,
                key=user_id,
                value=enriched_message,
            )
            logger.info("Sent Kafka event '%s' for user_id=%s", event_type, user_id)
        except Exception:
            logger.exception("Failed to send Kafka event '%s' for user_id=%s", event_type, user_id)


kafka_producer = KafkaEventProducer()
