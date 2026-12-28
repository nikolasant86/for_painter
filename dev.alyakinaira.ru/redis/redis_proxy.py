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
from urllib.parse import quote
import redis
import requests
from flask import Flask, Response, g, jsonify, request
from flask_cors import CORS

# === КОНТЕКСТНЫЕ ПЕРЕМЕННЫЕ ЗАПРОСА ===
ctx_trace_id: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)
ctx_session_id: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
ctx_user_id: ContextVar[Optional[str]] = ContextVar("user_id", default=None)
ctx_user_email: ContextVar[Optional[str]] = ContextVar("user_email", default=None)
ctx_client_ip: ContextVar[Optional[str]] = ContextVar("client_ip", default=None)
ctx_geo_city: ContextVar[Optional[str]] = ContextVar("geo_city", default=None)

def extract_jwt_claims(auth_header: Optional[str]) -> tuple[Optional[str], Optional[str]]:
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

class UnifiedJsonFormatter(logging.Formatter):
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

app = Flask(__name__)
CORS(app)

# ⚙️ НАСТРОЙКИ СЕТИ И БЕЗОПАСНОСТИ ДЛЯ PRODUCTION
ORIGINAL_BACKEND_URL = os.environ.get("ORIGINAL_BACKEND_URL", "http://gallery:8000")
REDIS_HOST = os.environ.get("REDIS_HOST", "redis-cache-service")
REDIS_PORT = int(os.environ.get("REDIS_PORT", 6379))
REDIS_PASSWORD = os.environ.get("REDIS_PASSWORD", None)

r = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    password=REDIS_PASSWORD,
    decode_responses=False
)

CACHE_TIMEOUT = 7200  # Тотальный кэш на 2 часа (в секундах)

# === ЕДИНАЯ НАСТРОЙКА JSON-ЛОГИРОВАНИЯ ===
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(UnifiedJsonFormatter("gallery-proxy"))

logger = logging.getLogger("proxy_logger")
logger.handlers.clear()
logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False

logging.root.handlers.clear()
logging.root.addHandler(handler)
logging.root.setLevel(logging.INFO)

for server_logger in ("gunicorn", "gunicorn.error"):
    lg = logging.getLogger(server_logger)
    lg.handlers.clear()
    lg.addHandler(handler)
    lg.propagate = False

for noisy_logger in ("wsgi", "werkzeug", "gunicorn.access"):
    lg = logging.getLogger(noisy_logger)
    lg.handlers.clear()
    lg.propagate = False

_local_geo_cache: dict[str, str] = {}

def resolve_geo_city(ip: Optional[str]) -> Optional[str]:
    if not ip or ip.startswith(("10.", "127.", "192.168.")):
        return None
    if ip in _local_geo_cache:
        return _local_geo_cache[ip]
    try:
        raw = r.get(f"proxy:location:{ip}")
        if raw:
            data = json.loads(raw.decode("utf-8"))
            city = data.get("city")
            if city:
                if len(_local_geo_cache) > 2000:
                    _local_geo_cache.clear()
                _local_geo_cache[ip] = city
            return city
    except Exception:
        pass
    return None

def get_client_ip():
    real_ip = request.headers.get('X-Real-IP')
    if real_ip:
        return real_ip.strip()
    raw_x_forwarded = request.headers.get('X-Forwarded-For')
    if raw_x_forwarded:
        ips = [ip.strip() for ip in raw_x_forwarded.split(',') if ip.strip()]
        if ips:
            return ips[0]
    return str(request.remote_addr or "127.0.0.1")

def get_forward_headers():
    """Формирует заголовки для прозрачной передачи сквозного контекста, IP и User-Agent на бэкенд."""
    client_ip = get_client_ip()
    existing_xff = request.headers.get('X-Forwarded-For')
    xff = f"{existing_xff}, {request.remote_addr}" if existing_xff else client_ip
    headers = {
        "X-Real-IP": client_ip,
        "X-Forwarded-For": xff,
        "X-Forwarded-Proto": request.headers.get('X-Forwarded-Proto', 'https'),
        "User-Agent": request.headers.get('User-Agent', 'Proxy-Cache/1.0'),
    }
    if ctx_trace_id.get():
        headers["X-Request-ID"] = ctx_trace_id.get()
    if ctx_session_id.get():
        headers["X-Session-ID"] = ctx_session_id.get()
    if ctx_user_id.get():
        headers["X-User-ID"] = ctx_user_id.get()
    if ctx_user_email.get():
        headers["X-User-Email"] = ctx_user_email.get()
    if ctx_geo_city.get():
        headers["X-Geo-City"] = quote(ctx_geo_city.get())
    if request.headers.get("Authorization"):
        headers["Authorization"] = request.headers.get("Authorization")
    return headers

@app.before_request
def start_timer_and_context():
    g._start_time = time.perf_counter()
    if request.path in ('/favicon.ico', '/health'):
        return

    trace_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    session_id = request.headers.get("X-Session-ID") or request.cookies.get("sid")
    client_ip = get_client_ip()
    jwt_uid, jwt_email = extract_jwt_claims(request.headers.get("Authorization"))
    user_id = jwt_uid or request.headers.get("X-User-ID")
    user_email = jwt_email or request.headers.get("X-User-Email")
    geo_city = request.headers.get("X-Geo-City") or resolve_geo_city(client_ip)

    g._ctx_tokens = (
        ctx_trace_id.set(trace_id),
        ctx_session_id.set(session_id),
        ctx_user_id.set(user_id),
        ctx_user_email.set(user_email),
        ctx_client_ip.set(client_ip),
        ctx_geo_city.set(geo_city),
    )

@app.after_request
def log_request_result(response):
    if request.path in ('/favicon.ico', '/health'):
        return response

    trace_id = ctx_trace_id.get()
    if trace_id:
        response.headers["X-Request-ID"] = trace_id

    duration_ms = round((time.perf_counter() - getattr(g, '_start_time', time.perf_counter())) * 1000, 2)
    cache_status = response.headers.get('X-Cache', 'MISS')

    logger.info(
        f"{request.method} {request.path} -> {response.status_code} ({cache_status})",
        extra={
            "event": "http_request",
            "extra_data": {
                "http_method": request.method,
                "http_path": request.path,
                "http_status": response.status_code,
                "duration_ms": duration_ms,
                "cache_status": cache_status,
                "user_agent": request.headers.get('User-Agent', 'Unknown'),
            },
        },
    )
    return response

@app.teardown_request
def cleanup_context(exc=None):
    tokens = getattr(g, "_ctx_tokens", None)
    if tokens:
        ctx_trace_id.reset(tokens[0])
        ctx_session_id.reset(tokens[1])
        ctx_user_id.reset(tokens[2])
        ctx_user_email.reset(tokens[3])
        ctx_client_ip.reset(tokens[4])
        ctx_geo_city.reset(tokens[5])

@app.errorhandler(Exception)
def handle_internal_exception(e):
    logger.exception(
        f"Критическая ошибка прокси-сервера: {e}",
        extra={"event": "proxy_internal_error"},
    )
    return jsonify({"error": "Internal Proxy Error", "message": str(e)}), 500

# 🌟 1. ОБЩИЙ ОБРАБОТЧИК (HTML, JSON API, ТЕКСТ)
@app.route('/', defaults={'path': ''}, methods=['GET'])
@app.route('/<path:path>', methods=['GET'])
def proxy_gateway(path):
    if path == 'health':
        return jsonify({"status": "ok"}), 200

    if path.startswith('media/'):
        return handle_binary_media_cache(path)

    if path == 'api/location':
        return handle_user_location_cache()

    cache_key = f"text_cache:{request.full_path}"
    force_refresh = request.headers.get('Cache-Control') == 'no-cache'

    if not force_refresh:
        try:
            cached_response = r.get(cache_key)
            if cached_response:
                content_type = 'application/json' if path.startswith('api/') else 'text/html; charset=utf-8'
                return cached_response, 200, {'Content-Type': content_type, 'X-Cache': 'HIT'}
        except Exception as cache_err:
            logger.error(f"Redis read error for key {cache_key}: {str(cache_err)}")

    try:
        response = requests.get(
            f"{ORIGINAL_BACKEND_URL}/{path}",
            params=request.args,
            headers=get_forward_headers(),
            timeout=15
        )
        if response.status_code == 200:
            try:
                r.set(cache_key, response.content, ex=CACHE_TIMEOUT)
            except Exception as cache_err:
                logger.error(f"Redis write error for key {cache_key}: {str(cache_err)}")
        return response.content, response.status_code, dict(response.headers)
    except Exception as e:
        logger.error(f"Backend connection failed ({ORIGINAL_BACKEND_URL}/{path}): {str(e)}")
        return jsonify({"error": "Original backend unavailable"}), 502

# 🌟 2. КЭШИРОВАНИЕ ГЕОЛОКАЦИИ ПО IP (2 ЧАСА)
def handle_user_location_cache():
    client_ip = get_client_ip()
    cache_key = f"proxy:location:{client_ip}"

    try:
        cached_data = r.get(cache_key)
        if cached_data:
            return cached_data, 200, {'Content-Type': 'application/json', 'X-Cache': 'HIT'}
    except Exception as cache_err:
        logger.error(f"Redis location read error: {str(cache_err)}")

    try:
        response = requests.get(
            f"{ORIGINAL_BACKEND_URL}/api/location",
            params=request.args,
            headers=get_forward_headers(),
            timeout=5
        )
        if response.status_code == 200:
            try:
                r.set(cache_key, response.content, ex=7200)
            except Exception as cache_err:
                logger.error(f"Redis location write error: {str(cache_err)}")
        return response.content, response.status_code, dict(response.headers)
    except Exception as e:
        logger.error(f"Location endpoint communication failed: {str(e)}")
        return jsonify({"error": "Original backend unavailable"}), 502

# 🌟 3. ТОТАЛЬНОЕ КЭШИРОВАНИЕ ИЗОБРАЖЕНИЙ И ВИДЕО (БИНАРНЫЕ ДАННЫЕ)
def handle_binary_media_cache(path):
    cache_key = f"media_cache:{path}"

    try:
        cached_file = r.get(cache_key)
        cached_meta = r.get(f"{cache_key}:type")

        if cached_file and cached_meta:
            return Response(cached_file, mimetype=cached_meta.decode('utf-8'), headers={'X-Cache': 'HIT'})
    except Exception as cache_err:
        logger.error(f"Redis media read error for {path}: {str(cache_err)}")

    try:
        response = requests.get(
            f"{ORIGINAL_BACKEND_URL}/{path}",
            headers=get_forward_headers(),
            timeout=30
        )
        if response.status_code == 200:
            content_type = response.headers.get('Content-Type', 'application/octet-stream')
            try:
                r.set(cache_key, response.content, ex=CACHE_TIMEOUT)
                r.set(f"{cache_key}:type", content_type.encode('utf-8'), ex=CACHE_TIMEOUT)
            except Exception as cache_err:
                logger.error(f"Redis media write error for {path}: {str(cache_err)}")

            return Response(response.content, mimetype=content_type)
        return response.content, response.status_code, dict(response.headers)
    except Exception as e:
        logger.error(f"Failed to fetch media source from backend ({path}): {str(e)}")
        return jsonify({"error": "Media server unavailable"}), 502

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8001)
