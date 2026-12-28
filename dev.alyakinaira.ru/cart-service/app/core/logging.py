import base64
import json
import logging
import os
import sys
import time
import traceback
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Optional

from app.core.config import settings

# === КОНТЕКСТНЫЕ ПЕРЕМЕННЫЕ ЗАПРОСА / СОБЫТИЯ ===
ctx_trace_id: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)
ctx_session_id: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
ctx_user_id: ContextVar[Optional[str]] = ContextVar("user_id", default=None)
ctx_user_email: ContextVar[Optional[str]] = ContextVar("user_email", default=None)
ctx_client_ip: ContextVar[Optional[str]] = ContextVar("client_ip", default=None)
ctx_geo_city: ContextVar[Optional[str]] = ContextVar("geo_city", default=None)


def extract_jwt_claims(auth_header: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Извлекает sub (user_id) и email из JWT-токена (только для контекста логов)."""
    if not auth_header or not auth_header.startswith("Bearer "):
        return None, None
    try:
        token = auth_header.split(" ", 1)[1]
        payload_part = token.split(".")[1]
        padded = payload_part + "=" * (-len(payload_part) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        return payload.get("sub"), payload.get("email")
    except Exception:
        return None, None


class GeoIPLookup:
    """Читает город из Redis (proxy:location:<ip>) с локальным кэшем в памяти."""
    def __init__(self, redis_url: Optional[str] = None):
        self._client = None
        self._local_cache: dict[str, str] = {}
        url = redis_url or os.getenv("REDIS_URL")
        if url:
            try:
                import redis
                self._client = redis.from_url(url, decode_responses=True, socket_timeout=0.1)
            except Exception:
                self._client = None

    def get_city(self, ip: Optional[str]) -> Optional[str]:
        if not ip or ip.startswith(("10.", "127.", "192.168.")):
            return None
        if ip in self._local_cache:
            return self._local_cache[ip]
        if not self._client:
            return None
        try:
            city = self._client.get(f"proxy:location:{ip}")
            if city:
                if len(self._local_cache) > 2000:
                    self._local_cache.clear()
                self._local_cache[ip] = city
            return city
        except Exception:
            return None


class UnifiedJsonFormatter(logging.Formatter):
    """Форматирует все логи в плоский JSON для Logstash."""
    def __init__(self, service_name: str):
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        log_obj: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "event": getattr(record, "event", "log_message"),
            "message": record.getMessage(),
        }

        context_fields = {
            "trace_id": ctx_trace_id.get(),
            "session_id": ctx_session_id.get(),
            "user_id": ctx_user_id.get(),
            "user_email": ctx_user_email.get(),
            "client_ip": ctx_client_ip.get(),
            "geo_city": ctx_geo_city.get(),
        }
        for key, value in context_fields.items():
            if value is not None:
                log_obj[key] = value

        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            log_obj.update(extra_data)

        if record.exc_info and record.exc_info[0] is not None:
            log_obj["exception_type"] = record.exc_info[0].__name__
            log_obj["stacktrace"] = "".join(traceback.format_exception(*record.exc_info))

        return json.dumps(log_obj, ensure_ascii=False)


def setup_logging(service_name: str = "cart-service") -> logging.Logger:
    log_level = getattr(logging, getattr(settings, "LOG_LEVEL", "INFO").upper(), logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(UnifiedJsonFormatter(service_name))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(log_level)

    # Отключаем стандартный текстовый access-лог Uvicorn (пишем свой JSON)
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.handlers.clear()
    uvicorn_access.propagate = False

    # Переводим системные ошибки Uvicorn на JSON
    for server_logger in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(server_logger)
        lg.handlers.clear()
        lg.addHandler(handler)
        lg.propagate = False

    # Глушим лишний шум сторонних библиотек
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("aiokafka").setLevel(logging.WARNING)

    service_logger = logging.getLogger(service_name)
    service_logger.setLevel(log_level)
    return service_logger


def attach_fastapi_logging(app, service_name: str = "cart-service", redis_url: Optional[str] = None) -> None:
    from fastapi import Request
    setup_logging(service_name)
    geo = GeoIPLookup(redis_url)
    access_logger = logging.getLogger("http.access")

    @app.middleware("http")
    async def logging_middleware(request: Request, call_next):
        # Не засоряем логи k8s-пробами здоровья
        if request.url.path in ("/health", "/healthz"):
            return await call_next(request)

        trace_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        session_id = request.headers.get("X-Session-ID") or request.cookies.get("sid") or request.cookies.get("cart_session_id")
        client_ip = (
            request.headers.get("X-Real-IP")
            or (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            or (request.client.host if request.client else None)
        )

        # Достаем пользователя из JWT или из внутренних заголовков межсервисного вызова
        jwt_uid, jwt_email = extract_jwt_claims(request.headers.get("Authorization"))
        user_id = jwt_uid or request.headers.get("X-User-ID")
        user_email = jwt_email or request.headers.get("X-User-Email")
        geo_city = request.headers.get("X-Geo-City") or geo.get_city(client_ip)

        t1 = ctx_trace_id.set(trace_id)
        t2 = ctx_session_id.set(session_id)
        t3 = ctx_user_id.set(user_id)
        t4 = ctx_user_email.set(user_email)
        t5 = ctx_client_ip.set(client_ip)
        t6 = ctx_geo_city.set(geo_city)

        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = trace_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            access_logger.info(
                f"{request.method} {request.url.path} -> {status_code}",
                extra={
                    "event": "http_request",
                    "extra_data": {
                        "http_method": request.method,
                        "http_path": request.url.path,
                        "http_status": status_code,
                        "duration_ms": duration_ms,
                        "user_agent": request.headers.get("User-Agent"),
                    },
                },
            )
            ctx_trace_id.reset(t1)
            ctx_session_id.reset(t2)
            ctx_user_id.reset(t3)
            ctx_user_email.reset(t4)
            ctx_client_ip.reset(t5)
            ctx_geo_city.reset(t6)


def get_trace_headers() -> dict[str, str]:
    """Заголовки для проброса контекста в другие микросервисы по HTTP."""
    headers: dict[str, str] = {}
    if ctx_trace_id.get():
        headers["X-Request-ID"] = ctx_trace_id.get()
    if ctx_session_id.get():
        headers["X-Session-ID"] = ctx_session_id.get()
    if ctx_user_id.get():
        headers["X-User-ID"] = ctx_user_id.get()
    if ctx_user_email.get():
        headers["X-User-Email"] = ctx_user_email.get()
    if ctx_client_ip.get():
        headers["X-Real-IP"] = ctx_client_ip.get()
    if ctx_geo_city.get():
        headers["X-Geo-City"] = ctx_geo_city.get()
    return headers


def inject_kafka_context(payload: dict[str, Any]) -> dict[str, Any]:
    """Добавляет _trace_context в сообщение перед отправкой в Kafka."""
    enriched = dict(payload)
    enriched["_trace_context"] = {
        "trace_id": ctx_trace_id.get() or str(uuid.uuid4()),
        "session_id": ctx_session_id.get(),
        "user_id": ctx_user_id.get(),
        "user_email": ctx_user_email.get(),
        "client_ip": ctx_client_ip.get(),
        "geo_city": ctx_geo_city.get(),
    }
    return enriched


class KafkaTraceContext:
    """Восстанавливает контекст пользователя при чтении события из Kafka."""
    def __init__(self, payload: dict[str, Any]):
        self.ctx = payload.get("_trace_context") or {}
        self.tokens = []

    def __enter__(self):
        self.tokens = [
            ctx_trace_id.set(self.ctx.get("trace_id") or str(uuid.uuid4())),
            ctx_session_id.set(self.ctx.get("session_id")),
            ctx_user_id.set(self.ctx.get("user_id")),
            ctx_user_email.set(self.ctx.get("user_email")),
            ctx_client_ip.set(self.ctx.get("client_ip")),
            ctx_geo_city.set(self.ctx.get("geo_city")),
        ]
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        for var, token in zip(
            (ctx_trace_id, ctx_session_id, ctx_user_id, ctx_user_email, ctx_client_ip, ctx_geo_city),
            self.tokens,
        ):
            var.reset(token)


logger = setup_logging("cart-service")
