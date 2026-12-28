from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import attach_fastapi_logging, logger
from app.kafka.consumer import kafka_consumer


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s on port %s", settings.APP_NAME, settings.NOTIFICATION_PORT)
    await kafka_consumer.start()
    yield
    await kafka_consumer.stop()
    logger.info("Stopped %s", settings.APP_NAME)


app = FastAPI(
    title="Notification Service",
    version="1.0.0",
    lifespan=lifespan,
)

attach_fastapi_logging(
    app,
    service_name="notification-service",
    redis_url=getattr(settings, "REDIS_URL", None),
)

app.include_router(api_router)


@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
