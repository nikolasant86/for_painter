import json
import logging
import os
import signal
import sys
import traceback
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Optional

import redis
import requests
from confluent_kafka import Consumer, KafkaError, KafkaException

# === КОНТЕКСТНЫЕ ПЕРЕМЕННЫЕ ЗАДАЧИ ===
ctx_trace_id: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)
ctx_session_id: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
ctx_user_id: ContextVar[Optional[str]] = ContextVar("user_id", default=None)
ctx_user_email: ContextVar[Optional[str]] = ContextVar("user_email", default=None)
ctx_client_ip: ContextVar[Optional[str]] = ContextVar("client_ip", default=None)
ctx_geo_city: ContextVar[Optional[str]] = ContextVar("geo_city", default=None)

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

# 🌟 1. НАСТРОЙКА КОНФИГУРАЦИИ ИЗ ПЕРЕМЕННЫХ ОКРУЖЕНИЯ
LOG_LEVEL_NAME = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_LEVEL = getattr(logging, LOG_LEVEL_NAME, logging.INFO)
GEOIP_TIMEOUT = float(os.environ.get("GEOIP_TIMEOUT", "2.5"))

KAFKA_BOOTSTRAP_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka-service:9092")
KAFKA_GEOIP_TOPIC = os.environ.get("KAFKA_GEOIP_TOPIC", "geoip_requests")
KAFKA_GROUP_ID = os.environ.get("KAFKA_GROUP_ID", "geoip-worker-group")

REDIS_HOST = os.environ.get("REDIS_HOST", "redis-cache-service")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.environ.get("REDIS_PASSWORD", None)
CACHE_TTL = int(os.environ.get("LOCATION_CACHE_TTL", "7200"))  # 2 часа

# 🌟 2. ЕДИНАЯ НАСТРОЙКА JSON-ЛОГИРОВАНИЯ
stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(UnifiedJsonFormatter("geoip-worker"))

logger = logging.getLogger("geoip-worker")
logger.setLevel(LOG_LEVEL)
logger.handlers.clear()
logger.addHandler(stdout_handler)
logger.propagate = False

# 🌟 3. ПОДКЛЮЧЕНИЕ К REDIS
redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    password=REDIS_PASSWORD,
    decode_responses=True,
    socket_timeout=3
)

# 🌟 4. ПРОВАЙДЕРЫ ГЕОЛОКАЦИИ
def fetch_from_ipwhois(target_ip, is_private):
    url = 'https://ipwho.is' if is_private else f'https://ipwho.is/{target_ip}?lang=ru'
    resp = requests.get(url, timeout=GEOIP_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if data.get('success'):
        return data.get('city'), data.get('ip', target_ip)
    raise ValueError(data.get('message', 'ipwho.is unsuccessful'))

def fetch_from_ipapico(target_ip, is_private):
    url = 'https://ipapi.co' if is_private else f'https://ipapi.co/{target_ip}/json/'
    resp = requests.get(url, headers={'User-Agent': 'alyakinaira-gallery/1.0'}, timeout=GEOIP_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if not data.get('error') and data.get('city'):
        return data.get('city'), data.get('ip', target_ip)
    raise ValueError(data.get('reason', 'ipapi.co unsuccessful'))

def fetch_from_ipinfo(target_ip, is_private):
    url = 'https://ipinfo.io' if is_private else f'https://ipinfo.io/{target_ip}/json'
    resp = requests.get(url, timeout=GEOIP_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if data.get('city'):
        return data.get('city'), data.get('ip', target_ip)
    raise ValueError('ipinfo.io city missing')

def fetch_from_ipapicom(target_ip, is_private):
    url = 'http://ip-api.com' if is_private else f'http://ip-api.com/{target_ip}?lang=ru'
    resp = requests.get(url, timeout=GEOIP_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if data.get('status') == 'success':
        return data.get('city'), data.get('query', target_ip)
    raise ValueError(data.get('message', 'ip-api.com unsuccessful'))

ALL_PROVIDERS = {
    "ipwho.is": fetch_from_ipwhois,
    "ipapi.co": fetch_from_ipapico,
    "ipinfo.io": fetch_from_ipinfo,
    "ip-api.com": fetch_from_ipapicom,
}

def get_configured_providers():
    raw_list = os.environ.get("GEOIP_PROVIDERS", "ipwho.is,ipapi.co,ipinfo.io,ip-api.com")
    names = [name.strip() for name in raw_list.split(",") if name.strip() in ALL_PROVIDERS]
    return [(name, ALL_PROVIDERS[name]) for name in names] or list(ALL_PROVIDERS.items())

# 🌟 5. ОБРАБОТКА ОДНОГО СООБЩЕНИЯ ИЗ KAFKA
def process_geoip_task(payload_str):
    try:
        task = json.loads(payload_str)
    except json.JSONDecodeError:
        logger.error(f"Получен битый JSON из Kafka, пропускаем: {payload_str}")
        return

    trace_ctx = task.get("_trace_context") or {}
    target_ip = task.get("ip")
    is_private = task.get("is_private", False)

    t1 = ctx_trace_id.set(trace_ctx.get("trace_id") or str(uuid.uuid4()))
    t2 = ctx_session_id.set(trace_ctx.get("session_id"))
    t3 = ctx_user_id.set(trace_ctx.get("user_id"))
    t4 = ctx_user_email.set(trace_ctx.get("user_email"))
    t5 = ctx_client_ip.set(trace_ctx.get("client_ip") or target_ip)
    t6 = ctx_geo_city.set(trace_ctx.get("geo_city"))

    try:
        if not target_ip:
            logger.warning(f"В сообщении отсутствует поле 'ip': {task}")
            return

        cache_key = f"proxy:location:{target_ip}"

        # Дедупликация: проверяем, не успел ли другой запрос уже заполнить кэш
        try:
            cached_raw = redis_client.get(cache_key)
            if cached_raw:
                try:
                    cached_city = json.loads(cached_raw).get("city")
                except Exception:
                    cached_city = cached_raw
                ctx_geo_city.set(cached_city)
                logger.info(
                    f"Город для IP '{target_ip}' уже есть в Redis ({cached_city}), пропускаем внешний запрос",
                    extra={"event": "geoip_cache_hit", "extra_data": {"target_ip": target_ip, "cache_key": cache_key}},
                )
                return
        except Exception as e:
            logger.error(f"[REDIS CHECK ERROR] Ошибка проверки ключа {cache_key}: {e}")

        # Опрашиваем внешние GeoIP-провайдеры
        for provider_name, provider_fn in get_configured_providers():
            try:
                city, resolved_ip = provider_fn(target_ip, is_private)
                city = city or 'Неизвестный город'
                ctx_geo_city.set(city)

                result_payload = json.dumps({
                    "status": "success",
                    "provider": provider_name,
                    "ip": resolved_ip,
                    "city": city
                }, ensure_ascii=False)

                redis_client.set(cache_key, result_payload, ex=CACHE_TTL)
                logger.info(
                    f"[{provider_name}] IP '{target_ip}' -> '{city}' сохранен в Redis ({cache_key})",
                    extra={
                        "event": "geoip_resolved",
                        "extra_data": {
                            "provider": provider_name,
                            "target_ip": target_ip,
                            "resolved_ip": resolved_ip,
                            "cache_key": cache_key,
                        },
                    },
                )
                return

            except Exception as e:
                logger.warning(
                    f"Провайдер {provider_name} не ответил для '{target_ip}': {e}",
                    extra={"event": "geoip_provider_fallback", "extra_data": {"provider": provider_name, "target_ip": target_ip}},
                )

        logger.error(
            f"Все провайдеры недоступны для IP '{target_ip}'",
            extra={"event": "geoip_failed", "extra_data": {"target_ip": target_ip}},
        )
    finally:
        ctx_trace_id.reset(t1)
        ctx_session_id.reset(t2)
        ctx_user_id.reset(t3)
        ctx_user_email.reset(t4)
        ctx_client_ip.reset(t5)
        ctx_geo_city.reset(t6)

# 🌟 6. ГЛАВНЫЙ ЦИКЛ КОНСЬЮМЕРА И GRACEFUL SHUTDOWN
running = True

def handle_shutdown_signal(signum, frame):
    global running
    logger.info(f"Получен сигнал остановки ({signum}). Завершаем работу после текущего сообщения...")
    running = False

signal.signal(signal.SIGINT, handle_shutdown_signal)
signal.signal(signal.SIGTERM, handle_shutdown_signal)

def main():
    consumer_conf = {
        'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
        'group.id': KAFKA_GROUP_ID,
        'auto.offset.reset': 'latest',
        'enable.auto.commit': False,
        'client.id': os.environ.get("HOSTNAME", "geoip-worker-pod")
    }

    consumer = Consumer(consumer_conf)
    consumer.subscribe([KAFKA_GEOIP_TOPIC])
    logger.info(f"Воркер запущен. Подписка на топик '{KAFKA_GEOIP_TOPIC}' ({KAFKA_BOOTSTRAP_SERVERS}), группа '{KAFKA_GROUP_ID}'")

    try:
        while running:
            msg = consumer.poll(timeout=1.0)

            if msg is None:
                continue

            if msg.error():
                if msg.error().code() == KafkaError._PARTITION_EOF:
                    continue
                else:
                    raise KafkaException(msg.error())

            raw_value = msg.value().decode('utf-8')
            process_geoip_task(raw_value)
            consumer.commit(asynchronous=False)

    except Exception as e:
        logger.critical(f"Критическая ошибка в цикле консьюмера: {e}")
    finally:
        logger.info("Закрываем соединение с Kafka (ребалансировка группы)...")
        consumer.close()
        logger.info("Воркер остановлен.")

if __name__ == '__main__':
    main()
