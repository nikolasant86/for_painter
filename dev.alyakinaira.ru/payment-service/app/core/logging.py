import logging
import sys
from app.core.config import settings


class HealthCheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "GET /health" not in record.getMessage()


def setup_logging() -> logging.Logger:
    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    formatter = logging.Formatter(
        "[%(asctime)s] [%(process)d] [%(levelname)s] [PAYMENT-SERVICE] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S %z",
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    service_logger = logging.getLogger("payment_service")
    service_logger.setLevel(log_level)
    service_logger.handlers.clear()
    service_logger.addHandler(handler)
    service_logger.propagate = False

    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.addFilter(HealthCheckFilter())

    return service_logger


logger = setup_logging()
