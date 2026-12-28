import base64
import ipaddress
import json
import logging
import os
import sys
import threading
import time
import traceback
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Optional

from cerberus import Validator
from confluent_kafka import Producer
from flask import Flask, g, jsonify, request, send_from_directory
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

class GeoIPLookup:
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

app = Flask(__name__, template_folder='templates')
CORS(app)

# 🌟 1. НАСТРОЙКА КОНФИГУРАЦИИ ИЗ ПЕРЕМЕННЫХ ОКРУЖЕНИЯ
PORT = int(os.environ.get("GALLERY_PORT", "8000"))
IMAGES_DIR = os.environ.get("GALLERY_IMAGES_DIR", "/app/media/nesessary/images")
LOG_LEVEL_NAME = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_LEVEL = getattr(logging, LOG_LEVEL_NAME, logging.INFO)

KAFKA_BOOTSTRAP_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka-service:9092")
KAFKA_GEOIP_TOPIC = os.environ.get("KAFKA_GEOIP_TOPIC", "geoip_requests")

DEFAULT_PROJECT_MAP = {
    "terem-muhi-book": "Терем мухи",
    "arthur_conan_doel_lost_world": "Затерянный мир",
    "b_shergin_magic_ring": "Волшебное кольцо",
    "illustrations_to_tail_about_fisher_and_fish": "Сказка о рыбаке и рыбке",
    "l_n_tolstoy_assirian_king_assarkhadon": "Ассирийский царь Асархадон",
    "tail_who_is_bigger": "Хвост, кто больше?",
    "painters_book_diary_monstera": "Дневник монстеры"
}

def load_project_map():
    raw_json = os.environ.get("PROJECT_MAP_JSON", "").strip()
    if not raw_json:
        return DEFAULT_PROJECT_MAP
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            return parsed
    except Exception as e:
        app.logger.warning(f"[CONFIG WARNING] Не удалось распарсить PROJECT_MAP_JSON: {e}")
    return DEFAULT_PROJECT_MAP

PROJECT_MAP = load_project_map()

# 🌟 2. ЕДИНАЯ НАСТРОЙКА JSON-ЛОГИРОВАНИЯ
stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(UnifiedJsonFormatter("gallery-app"))
stdout_handler.setLevel(LOG_LEVEL)

app.logger.handlers.clear()
app.logger.addHandler(stdout_handler)
app.logger.setLevel(LOG_LEVEL)
app.logger.propagate = False

logging.root.handlers.clear()
logging.root.addHandler(stdout_handler)
logging.root.setLevel(LOG_LEVEL)

for server_logger in ("gunicorn", "gunicorn.error", "werkzeug"):
    lg = logging.getLogger(server_logger)
    lg.handlers.clear()
    lg.addHandler(stdout_handler)
    lg.propagate = False

gunicorn_access = logging.getLogger("gunicorn.access")
gunicorn_access.handlers.clear()
gunicorn_access.propagate = False

geo_lookup = GeoIPLookup(os.environ.get("REDIS_URL"))

schema = {"image_id": {"type": "string", "required": True}}
v = Validator(schema)

# 🌟 2.1 ИНИЦИАЛИЗАЦИЯ KAFKA PRODUCER (ПОТОКОБЕЗОПАСНАЯ ДЛЯ GTHREAD)
kafka_producer = None
producer_lock = threading.Lock()

def get_kafka_producer():
    global kafka_producer
    if kafka_producer is None:
        with producer_lock:
            if kafka_producer is None:
                try:
                    conf = {
                        'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
                        'client.id': f'gallery-producer-{os.getpid()}',
                        'socket.timeout.ms': 2000,
                        'message.timeout.ms': 3000,
                    }
                    kafka_producer = Producer(conf)
                    app.logger.info(f"[KAFKA] Producer инициализирован ({KAFKA_BOOTSTRAP_SERVERS})")
                except Exception as e:
                    app.logger.error(f"[KAFKA ERROR] Не удалось создать Producer: {e}")
    return kafka_producer

def kafka_delivery_callback(err, msg):
    if err is not None:
        app.logger.error(f"[KAFKA DELIVERY ERROR] Ошибка доставки в {msg.topic()}: {err}")

# 🌟 3. ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ДЛЯ РАБОТЫ С IP
def get_client_ip():
    real_ip = request.headers.get('X-Real-IP')
    if real_ip:
        return real_ip.strip()
    raw_x_forwarded = request.headers.get('X-Forwarded-For')
    if raw_x_forwarded:
        return raw_x_forwarded.split(',')[0].strip()
    return request.remote_addr or "Unknown IP"

def is_private_ip(ip_str):
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return True

# 🌟 4. MIDDLEWARE ДЛЯ СКВОЗНОГО КОНТЕКСТА И ЛОГИРОВАНИЯ ЗАПРОСОВ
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
    geo_city = request.headers.get("X-Geo-City") or geo_lookup.get_city(client_ip)

    g._ctx_tokens = (
        ctx_trace_id.set(trace_id),
        ctx_session_id.set(session_id),
        ctx_user_id.set(user_id),
        ctx_user_email.set(user_email),
        ctx_client_ip.set(client_ip),
        ctx_geo_city.set(geo_city),
    )

@app.after_request
def log_request_info(response):
    if request.path in ('/favicon.ico', '/health'):
        return response

    trace_id = ctx_trace_id.get()
    if trace_id:
        response.headers["X-Request-ID"] = trace_id

    duration_ms = round((time.perf_counter() - getattr(g, '_start_time', time.perf_counter())) * 1000, 2)
    app.logger.info(
        f"{request.method} {request.path} -> {response.status_code}",
        extra={
            "event": "http_request",
            "extra_data": {
                "http_method": request.method,
                "http_path": request.path,
                "http_status": response.status_code,
                "duration_ms": duration_ms,
                "user_agent": request.headers.get("User-Agent"),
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

# 🌟 5. ЭНДПОИНТЫ API И HEALTHCHECK
@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({"status": "ok"}), 200

@app.route('/api/project/<project_id>', methods=['GET'])
def get_project_media(project_id):
    client_ip = get_client_ip()
    current_map = load_project_map()
    project_dir = os.path.join(IMAGES_DIR, project_id)

    if not os.path.exists(project_dir) or not os.path.isdir(project_dir):
        app.logger.warning(
            f"Запрошен несуществующий проект '{project_id}'",
            extra={"event": "project_not_found", "extra_data": {"project_id": project_id}},
        )
        return jsonify({"error": f"Project '{project_id}' not found"}), 404

    allowed_extensions = {
        '.jpg': 'image', '.jpeg': 'image', '.png': 'image', '.webp': 'image',
        '.mp4': 'video', '.webm': 'video', '.ogg': 'video'
    }

    media_list = []
    for filename in sorted(os.listdir(project_dir)):
        ext = os.path.splitext(filename)[1].lower()
        if ext in allowed_extensions:
            media_list.append({
                "type": allowed_extensions[ext],
                "src": f"/media/{project_id}/{filename}"
            })

    app.logger.info(
        f"Просмотр проекта '{project_id}' ({len(media_list)} файлов)",
        extra={"event": "project_viewed", "extra_data": {"project_id": project_id, "media_count": len(media_list)}},
    )
    return jsonify({
        "status": "success",
        "project_id": project_id,
        "title": current_map.get(project_id, project_id),
        "media": media_list
    })

@app.route('/api/image', methods=['GET'])
def get_image_info():
    image_id = request.args.get('image_id')

    if not image_id or not v.validate({"image_id": image_id}):
        return jsonify({"error": "Invalid or missing image_id"}), 400

    file_path = os.path.join(IMAGES_DIR, f"{image_id}.jpg")

    if not os.path.exists(file_path):
        app.logger.warning(
            f"Запрошен несуществующий файл '{image_id}.jpg'",
            extra={"event": "image_not_found", "extra_data": {"image_id": image_id}},
        )
        return jsonify({"error": "Image not found"}), 404

    return jsonify({
        "status": "success",
        "image_id": image_id,
        "size": os.path.getsize(file_path),
        "url": f"/media/{image_id}.jpg"
    })

@app.route('/media/<path:filename>')
def serve_media(filename):
    return send_from_directory(IMAGES_DIR, filename)

@app.route('/api/location', methods=['GET'])
def get_user_location():
    client_ip_from_js = request.args.get('client_ip')
    raw_x_forwarded = request.headers.get('X-Forwarded-For')
    remote_addr = request.remote_addr

    if client_ip_from_js and not is_private_ip(client_ip_from_js):
        target_ip = client_ip_from_js
    elif raw_x_forwarded:
        target_ip = raw_x_forwarded.split(',')[0].strip()
    else:
        target_ip = remote_addr or "127.0.0.1"

    producer = get_kafka_producer()
    if not producer:
        return jsonify({"status": "error", "message": "Kafka producer unavailable"}), 503

    payload = json.dumps({
        "ip": target_ip,
        "is_private": is_private_ip(target_ip),
        "timestamp": time.time(),
        "_trace_context": {
            "trace_id": ctx_trace_id.get() or str(uuid.uuid4()),
            "session_id": ctx_session_id.get(),
            "user_id": ctx_user_id.get(),
            "user_email": ctx_user_email.get(),
            "client_ip": ctx_client_ip.get() or target_ip,
            "geo_city": ctx_geo_city.get(),
        },
    }, ensure_ascii=False)

    try:
        producer.produce(
            KAFKA_GEOIP_TOPIC,
            key=target_ip.encode('utf-8'),
            value=payload.encode('utf-8'),
            callback=kafka_delivery_callback
        )
        producer.poll(0.1)
        app.logger.info(
            f"Задача на определение города для IP '{target_ip}' отправлена в Kafka",
            extra={"event": "geoip_queued", "extra_data": {"target_ip": target_ip}},
        )
        return jsonify({
            "status": "processing",
            "ip": target_ip
        }), 202
    except Exception as e:
        app.logger.error(f"[KAFKA PRODUCE ERROR] Ошибка отправки IP '{target_ip}': {e}")
        return jsonify({"status": "error", "message": "Failed to queue location request"}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=PORT)
