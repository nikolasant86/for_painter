import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.base import Base
from app.db.session import engine
from app.kafka.consumer import kafka_consumer
from app.kafka.producer import kafka_producer
from app.workers.expiration import expiration_worker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


class HealthCheckFilter(logging.Filter):
    """
    Отключает спам в логах доступа uvicorn от регулярных проверок /healthz и /health.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        return "GET /healthz" not in message and "GET /health" not in message


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Подключаем фильтр логов для health-проверок
    logging.getLogger("uvicorn.access").addFilter(HealthCheckFilter())

    # 1. Инициализируем таблицы в PostgreSQL (cart_db_dev), если они еще не созданы
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("[DB READY] Таблицы 'carts' и 'cart_items' проверены/созданы")

    # 2. Запускаем Kafka Producer и Consumer
    await kafka_producer.start()
    await kafka_consumer.start()

    # 3. Запускаем фоновый воркер 20-минутного таймера резервирования
    await expiration_worker.start()

    try:
        yield
    finally:
        # Корректно останавливаем все фоновые процессы при выключении контейнера
        await expiration_worker.stop()
        await kafka_consumer.stop()
        await kafka_producer.stop()
        await engine.dispose()
        logger.info("[SHUTDOWN] Cart Service корректно остановлен")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    lifespan=lifespan,
)

# Настройка CORS (с поддержкой передачи cookie cart_session_id с фронтенда)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # В продакшене лучше заменить на конкретный домен фронтенда
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Подключаем все роутеры версии v1 (/api/v1/cart/... и /api/v1/internal/cart/...)
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/healthz", tags=["System"])
@app.get("/health", tags=["System"], include_in_schema=False)
async def health_check():
    return {"status": "ok", "service": "cart-service"}

