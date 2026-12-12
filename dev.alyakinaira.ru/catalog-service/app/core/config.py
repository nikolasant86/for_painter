from urllib.parse import quote_plus
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Основные параметры сервиса
    PROJECT_NAME: str = "Alyakina Catalog Service"
    VERSION: str = "2.0.0"
    CATALOG_PORT: int = 8002
    LOG_LEVEL: str = "INFO"

    # Параметры PostgreSQL (берутся из ConfigMap и Secret)
    DB_HOST: str = "192.168.1.180"
    DB_PORT: int = 5432
    DB_NAME: str = "catalog_db_dev"
    DB_USER: str = "catalog_user_dev"
    DB_PASSWORD: str = ""

    # Настройки пула соединений под лимит 128Mi RAM в Kubernetes
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_TIMEOUT: int = 10

    # Параметры Kafka
    KAFKA_BOOTSTRAP_SERVERS: str = "kafka-service:9092"
    KAFKA_CATALOG_TOPIC: str = "catalog_events"
    KAFKA_ORDER_TOPIC: str = "order_events"
    KAFKA_CART_TOPIC: str = "cart_events"
    KAFKA_PAYMENT_TOPIC: str = "payment_events"
    KAFKA_GROUP_ID: str = "catalog-service-group"

    @property
    def database_url(self) -> str:
        encoded_user = quote_plus(self.DB_USER)
        encoded_password = quote_plus(self.DB_PASSWORD)
        return (
            f"postgresql+asyncpg://{encoded_user}:{encoded_password}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )


settings = Settings()

