from urllib.parse import quote_plus
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Основные параметры сервиса
    PROJECT_NAME: str = "Alyakina Payment Service"
    VERSION: str = "1.0.0"
    PAYMENT_PORT: int = 8006
    LOG_LEVEL: str = "INFO"

    # Публичный базовый URL сайта (для формирования ссылки payment_url и возврата после оплаты)
    PUBLIC_BASE_URL: str = "https://alyakinaira.ru"

    # PostgreSQL (нечувствительные параметры по умолчанию для dev-стенда)
    DB_HOST: str = "192.168.1.180"
    DB_PORT: int = 5432
    DB_NAME: str = "payments_db_dev"
    DB_USER: str = "payments_user_dev"
    DB_PASSWORD: str = ""
    DATABASE_URL: str | None = None

    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_TIMEOUT: int = 10

    # Kafka
    KAFKA_BOOTSTRAP_SERVERS: str = "kafka-service:9092"
    KAFKA_PAYMENT_TOPIC: str = "payment_events"

    # Настройки платежного провайдера (mock | yookassa | tbank | robokassa)
    PAYMENT_PROVIDER: str = "mock"
    PAYMENT_CURRENCY: str = "RUB"

    # Межсервисный ключ (обязателен из .env или K8s Secret)
    INTERNAL_API_KEY: str = Field(..., min_length=1)

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def ensure_asyncpg_scheme(cls, value: str | None) -> str | None:
        if isinstance(value, str) and value.strip():
            if value.startswith("postgres://"):
                return value.replace("postgres://", "postgresql+asyncpg://", 1)
            if value.startswith("postgresql://"):
                return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    @property
    def async_database_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        encoded_user = quote_plus(self.DB_USER)
        encoded_password = quote_plus(self.DB_PASSWORD)
        return (
            f"postgresql+asyncpg://{encoded_user}:{encoded_password}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )


settings = Settings()
