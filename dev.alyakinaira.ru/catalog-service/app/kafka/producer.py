import json
import os
import time
from aiokafka import AIOKafkaProducer
from app.core.config import settings
from app.core.logging import inject_kafka_context, logger

class KafkaCatalogProducer:
    def __init__(self) -> None:
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        try:
            self._producer = AIOKafkaProducer(
                bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
                client_id=f"catalog-producer-{os.getpid()}",
                request_timeout_ms=2000,
                value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
                key_serializer=lambda k: str(k).encode("utf-8") if k is not None else None,
            )
            await self._producer.start()
            logger.info(f"[KAFKA PRODUCER] Запущен ({settings.KAFKA_BOOTSTRAP_SERVERS})")
        except Exception as e:
            self._producer = None
            logger.error(f"[KAFKA PRODUCER ERROR] Не удалось запустить продюсер: {e}")

    async def stop(self) -> None:
        if self._producer is not None:
            try:
                await self._producer.stop()
                logger.info("[KAFKA PRODUCER] Остановлен")
            except Exception as e:
                logger.warning(f"[KAFKA PRODUCER WARN] Ошибка при остановке: {e}")
            finally:
                self._producer = None

    async def send_artwork_viewed(self, item_id: int, client_ip: str) -> None:
        if self._producer is None:
            logger.warning("[KAFKA VIEW WARN] Продюсер не инициализирован, событие пропущено")
            return

        payload = {
            "event": "artwork_viewed",
            "artwork_id": item_id,
            "client_ip": client_ip,
            "timestamp": time.time(),
        }
        try:
            enriched_payload = inject_kafka_context(payload)
            await self._producer.send_and_wait(
                topic=settings.KAFKA_CATALOG_TOPIC,
                key=item_id,
                value=enriched_payload,
            )
        except Exception as e:
            logger.warning(f"[KAFKA VIEW WARN] Не удалось отправить событие просмотра: {e}")

kafka_producer = KafkaCatalogProducer()
