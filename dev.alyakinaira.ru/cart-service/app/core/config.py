from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Alyakina Cart Service"
    API_V1_PREFIX: str = "/api/v1"
    PORT: int = 8005

    # PostgreSQL 17 (cart_db_dev)
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/cart_db_dev"

    # Kafka (KRaft)
    KAFKA_BOOTSTRAP_SERVERS: str = "localhost:9092"
    KAFKA_CART_TOPIC: str = "cart_events"
    KAFKA_ORDER_TOPIC: str = "order_events"
    KAFKA_CATALOG_TOPIC: str = "catalog_events"
    KAFKA_GROUP_ID: str = "cart-service-group"

    # Интеграции и безопасность
    CATALOG_SERVICE_URL: str = "http://catalog-service:8002"
    INTERNAL_API_KEY: str = "change-me-internal-secret"
    JWT_SECRET_KEY: str = "change-me-jwt-secret"
    JWT_ALGORITHM: str = "HS256"

    # Бизнес-правила корзины и Cookie
    RESERVATION_TTL_MINUTES: int = 20
    EXPIRATION_CHECK_INTERVAL_SECONDS: int = 15
    SESSION_COOKIE_NAME: str = "cart_session_id"
    SESSION_COOKIE_MAX_AGE: int = 60 * 60 * 24 * 1  # 1 день

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

