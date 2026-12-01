import os
import sys
import json
import time
import signal
import logging
import requests
import redis
from confluent_kafka import Consumer, KafkaError, KafkaException

# 🌟 1. НАСТРОЙКА КОНФИГУРАЦИИ ИЗ ПЕРЕМЕННЫХ ОКРУЖЕНИЯ
LOG_LEVEL_NAME = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_LEVEL = getattr(logging, LOG_LEVEL_NAME, logging.INFO)
GEOIP_TIMEOUT = float(os.environ.get("GEOIP_TIMEOUT", "2.5"))

# Настройки Kafka
KAFKA_BOOTSTRAP_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka-service:9092")
KAFKA_GEOIP_TOPIC = os.environ.get("KAFKA_GEOIP_TOPIC", "geoip_requests")
KAFKA_GROUP_ID = os.environ.get("KAFKA_GROUP_ID", "geoip-worker-group")

# Настройки Redis (точно такие же, как в gallery-proxy)
REDIS_HOST = os.environ.get("REDIS_HOST", "redis-cache-service")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.environ.get("REDIS_PASSWORD", None)
CACHE_TTL = int(os.environ.get("LOCATION_CACHE_TTL", "7200"))  # 2 часа

# 🌟 2. НАСТРОЙКА ЛОГИРОВАНИЯ
log_formatter = logging.Formatter(
    '[%(asctime)s] [%(process)d] [%(levelname)s] [GEOIP-WORKER] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S %z'
)
stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(log_formatter)

logger = logging.getLogger("geoip_worker")
logger.setLevel(LOG_LEVEL)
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

# 🌟 4. ПРОВАЙДЕРЫ ГЕОЛОКАЦИИ (ПЕРЕНЕСЕНЫ ИЗ GALLERY.PY)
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

    target_ip = task.get("ip")
    is_private = task.get("is_private", False)

    if not target_ip:
        logger.warning(f"В сообщении отсутствует поле 'ip': {task}")
        return

    # Формируем ключ ровно в том виде, в котором его ищет gallery-proxy!
    cache_key = f"proxy:location:{target_ip}"

    # Дедупликация: проверяем, не успел ли другой запрос уже заполнить кэш
    try:
        if redis_client.exists(cache_key):
            logger.info(f"[CACHE SKIP] Город для IP '{target_ip}' уже есть в Redis, пропускаем внешний запрос.")
            return
    except Exception as e:
        logger.error(f"[REDIS CHECK ERROR] Ошибка проверки ключа {cache_key}: {e}")

    # Опрашиваем внешние GeoIP-провайдеры
    for provider_name, provider_fn in get_configured_providers():
        try:
            city, resolved_ip = provider_fn(target_ip, is_private)
            city = city or 'Неизвестный город'

            # Формируем JSON-ответ, идентичный тому, что раньше отдавал gallery.py
            result_payload = json.dumps({
                "status": "success",
                "provider": provider_name,
                "ip": resolved_ip,
                "city": city
            }, ensure_ascii=False)

            # Сохраняем в Redis на 2 часа (7200 сек)
            redis_client.set(cache_key, result_payload, ex=CACHE_TTL)
            logger.info(f"[SUCCESS] [{provider_name}] IP '{target_ip}' -> '{city}' сохранен в Redis ({cache_key})")
            return

        except Exception as e:
            logger.warning(f"[FALLBACK] Провайдер {provider_name} не ответил для '{target_ip}': {e}")

    logger.error(f"[FAILED] Все провайдеры недоступны для IP '{target_ip}'.")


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
        # Если воркер запустился впервые, читаем только новые сообщения (чтобы не разгребать старый архив)
        'auto.offset.reset': 'latest',
        # Отключаем автокоммит — подтверждаем прочтение вручную после сохранения в Redis
        'enable.auto.commit': False,
        # Идентификатор конкретного пода в логах брокера
        'client.id': os.environ.get("HOSTNAME", "geoip-worker-pod")
    }

    consumer = Consumer(consumer_conf)
    consumer.subscribe([KAFKA_GEOIP_TOPIC])
    logger.info(f"Воркер запущен. Подписка на топик '{KAFKA_GEOIP_TOPIC}' ({KAFKA_BOOTSTRAP_SERVERS}), группа '{KAFKA_GROUP_ID}'")

    try:
        while running:
            # Ждем новое сообщение до 1 секунды (чтобы не грузить CPU вхолостую и вовремя реагировать на SIGTERM)
            msg = consumer.poll(timeout=1.0)

            if msg is None:
                continue

            if msg.error():
                if msg.error().code() == KafkaError._PARTITION_EOF:
                    # Дошли до конца партиции — это штатная ситуация, просто ждем дальше
                    continue
                else:
                    raise KafkaException(msg.error())

            raw_value = msg.value().decode('utf-8')
            process_geoip_task(raw_value)

            # Фиксируем смещение (offset) в Kafka: сообщение обработано
            consumer.commit(asynchronous=False)

    except Exception as e:
        logger.critical(f"Критическая ошибка в цикле консьюмера: {e}")
    finally:
        logger.info("Закрываем соединение с Kafka (ребалансировка группы)...")
        consumer.close()
        logger.info("Воркер остановлен.")


if __name__ == '__main__':
    main()
