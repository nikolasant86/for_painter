from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router as auth_router
from app.core.config import settings
from app.core.logging import attach_fastapi_logging, logger
from app.db.session import engine
from app.services.kafka_producer import kafka_producer


@asynccontextmanager
async def lifespan(app: FastAPI):
    await kafka_producer.start()
    yield
    await kafka_producer.stop()
    await engine.dispose()
    logger.info("[SHUTDOWN] Auth Service остановлен")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/auth/docs" if settings.ENVIRONMENT == "dev" else None,
    openapi_url="/api/auth/openapi.json" if settings.ENVIRONMENT == "dev" else None,
)

attach_fastapi_logging(
    app,
    service_name="auth-service",
    redis_url=getattr(settings, "REDIS_URL", None),
)

app.include_router(auth_router, prefix="/api/v1/auth", tags=["auth-v1"])
app.include_router(auth_router, prefix="/api/auth", tags=["auth-legacy"], include_in_schema=False)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": settings.PROJECT_NAME}
