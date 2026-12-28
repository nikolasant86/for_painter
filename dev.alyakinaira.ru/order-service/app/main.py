from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.session import engine
from app.kafka.consumer import kafka_consumer
from app.kafka.producer import kafka_producer
from app.core.logging import attach_fastapi_logging, logger

@asynccontextmanager
async def lifespan(app: FastAPI):
    await kafka_producer.start()
    try:
        await kafka_consumer.start()
    except Exception as exc:
        logger.error(f"[KAFKA CONSUMER ERROR] Ошибка старта консьюмера: {exc}")

    try:
        yield
    finally:
        await kafka_consumer.stop()
        await kafka_producer.stop()
        await engine.dispose()
        logger.info("[APP] Сервис заказов остановлен")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

attach_fastapi_logging(
    app,
    service_name="order-service",
    redis_url=getattr(settings, "REDIS_URL", None),
)

@app.get("/health", tags=["Health"])
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "order-service"}


app.include_router(api_router)
