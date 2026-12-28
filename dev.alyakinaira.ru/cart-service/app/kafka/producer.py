import json
from datetime import datetime
from typing import Literal
from aiokafka import AIOKafkaProducer
from app.core.config import settings
from app.core.logging import inject_kafka_context, logger
from app.schemas.events import ArtworkReleasedEvent, ArtworkReservedEvent


class CartKafkaProducer:
    """
    Асинхронный Kafka-продюсер для отправки событий резервирования и освобождения картин.
    """

    def __init__(self) -> None:
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        self._producer = AIOKafkaProducer(
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
            key_serializer=lambda k: str(k).encode("utf-8") if k is not None else None,
            acks="all",  # Ждем подтверждения записи от брокера для надежности
            request_timeout_ms=5000,
        )
        await self._producer.start()
        logger.info(f"[KAFKA PRODUCER] Запущен ({settings.KAFKA_BOOTSTRAP_SERVERS})")

    async def stop(self) -> None:
        if self._producer is not None:
            await self._producer.stop()
            self._producer = None
            logger.info("[KAFKA PRODUCER] Остановлен")

    async def publish_reserved(
        self,
        artwork_id: int,
        expires_at: datetime,
        owner_type: Literal["user", "guest"],
        owner_id: str,
    ) -> None:
        """
        Публикует событие artwork_reserved -> catalog-service ставит картине статус 'reserved'.
        """
        event = ArtworkReservedEvent(
            artwork_ids=[artwork_id],
            reserved_until=expires_at.isoformat(),
            owner_type=owner_type,
            owner_id=owner_id,
        )
        await self._send(event.model_dump(), key=str(artwork_id))

    async def publish_released(
        self,
        artwork_ids: list[int],
        reason: Literal["manual", "expired"],
    ) -> None:
        """
        Публикует событие artwork_released -> catalog-service возвращает картины в 'available'.
        """
        if not artwork_ids:
            return

        # Отправляем отдельное сообщение с ключом каждого artwork_id для сохранения строгого порядка в партициях
        for art_id in artwork_ids:
            event = ArtworkReleasedEvent(
                artwork_ids=[art_id],
                reason=reason,
            )
            await self._send(event.model_dump(), key=str(art_id))

    async def _send(self, payload: dict, key: str) -> None:
        if self._producer is None:
            logger.error("[KAFKA PRODUCER ERROR] Продюсер не инициализирован, событие не отправлено")
            return

        try:
            enriched_payload = inject_kafka_context(payload)
            await self._producer.send_and_wait(
                topic=settings.KAFKA_CART_TOPIC,
                value=enriched_payload,
                key=key,
            )
            logger.info(
                f"[KAFKA SENT] Топик='{settings.KAFKA_CART_TOPIC}' | "
                f"Событие='{payload.get('event')}' | Ключ='{key}'"
            )
        except Exception as exc:
            logger.error(f"[KAFKA SEND ERROR] Не удалось отправить событие {payload}: {exc}")
            raise


kafka_producer = CartKafkaProducer()
