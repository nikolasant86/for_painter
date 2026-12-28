from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import attach_fastapi_logging, logger
from app.db.seed import seed_initial_artworks
from app.db.session import async_session_factory, engine
from app.kafka.consumer import kafka_consumer
from app.kafka.producer import kafka_producer

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Начальное наполнение БД при пустой таблице
    async with async_session_factory() as session:
        await seed_initial_artworks(session)

    # 2. Запуск Kafka Producer
    await kafka_producer.start()

    # 3. Запуск Kafka Consumer в фоне (если брокер недоступен на старте — не блокируем запуск HTTP)
    try:
        await kafka_consumer.start()
    except Exception as e:
        logger.error(f"[KAFKA CONSUMER ERROR] Ошибка старта консьюмера: {e}")

    yield

    # Корректное завершение работы при остановке пода
    await kafka_consumer.stop()
    await kafka_producer.stop()
    await engine.dispose()
    logger.info("[APP] Сервис каталога остановлен")

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
)

attach_fastapi_logging(
    app,
    service_name="catalog-service",
    redis_url=getattr(settings, "REDIS_URL", None),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}

app.include_router(api_router)
