from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "notification-service"
    NOTIFICATION_PORT: int = 8007
    LOG_LEVEL: str = "INFO"

    # Путь к директории HTML-шаблонов (монтируется из ConfigMap)
    TEMPLATES_DIR: str = "/app/templates"

    # PostgreSQL (note_db_dev / note_db)
    DB_HOST: str = "192.168.1.180"
    DB_PORT: int = 5432
    DB_NAME: str = "note_db_dev"
    DB_USER: str = "note_user_dev"
    DB_PASSWORD: str = ""

    # Kafka
    KAFKA_BOOTSTRAP_SERVERS: str = "kafka-service:9092"
    KAFKA_AUTH_EVENTS_TOPIC: str = "auth_events"
    KAFKA_ORDER_TOPIC: str = "order_events"
    KAFKA_PAYMENT_TOPIC: str = "payment_events"
    KAFKA_GROUP_ID: str = "notification-service-group"

    # Внутренние URL смежных микросервисов
    ORDER_SERVICE_URL: str = "http://order-service:8003"
    CATALOG_SERVICE_URL: str = "http://catalog-service:8002"

    # SMTP Stalwart Mail (через HAProxy по доменному имени для SNI и PROXY protocol v2)
    SMTP_HOST: str = "mail.alyakinaira.ru"
    SMTP_PORT: int = 465
    SMTP_USE_TLS: bool = True
    SMTP_USERNAME: str = "noreply@alyakinaira.ru"
    SMTP_PASSWORD: str = ""
    SMTP_FROM_NAME: str = "Ирина Алякина — Художник-иллюстратор"
    ADMIN_EMAIL: str = "Irina@alyakinaira.ru"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )


settings = Settings()
