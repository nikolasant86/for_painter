import os
import sys
import json
import time
import threading
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
import psycopg2
from psycopg2.extras import RealDictCursor
from confluent_kafka import Producer, Consumer, KafkaError

# 🌟 1. НАСТРОЙКА КОНФИГУРАЦИИ
PORT = int(os.environ.get("CATALOG_PORT", "8002"))
LOG_LEVEL_NAME = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_LEVEL = getattr(logging, LOG_LEVEL_NAME, logging.INFO)

# Настройки PostgreSQL
DB_HOST = os.environ.get("DB_HOST", "192.168.1.180")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "catalog_db_dev")
DB_USER = os.environ.get("DB_USER", "catalog_user_dev")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")

# Настройки Kafka
KAFKA_BOOTSTRAP_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka-service:9092")
KAFKA_CATALOG_TOPIC = os.environ.get("KAFKA_CATALOG_TOPIC", "catalog_events")
KAFKA_ORDER_TOPIC = os.environ.get("KAFKA_ORDER_TOPIC", "order_events")
KAFKA_GROUP_ID = os.environ.get("KAFKA_GROUP_ID", "catalog-service-group")

# 🌟 2. НАСТРОЙКА ЛОГИРОВАНИЯ
class HealthCheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "GET /health" not in record.getMessage()

log_formatter = logging.Formatter(
    '[%(asctime)s] [%(process)d] [%(levelname)s] [CATALOG-SERVICE] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S %z'
)
stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(log_formatter)

logger = logging.getLogger("catalog_service")
logger.setLevel(LOG_LEVEL)
logger.addHandler(stdout_handler)
logger.propagate = False

INITIAL_ARTWORKS = [
    ("Цветы", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 4000, "media/catalog/cvetj-bumaga-akvarel.jpeg", 1),
    ("Груши", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 1000, "media/catalog/grushi-bumaga-akvarel.jpeg", 2),
    ("Сумеречное озеро", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 3000, "media/catalog/sumerechnoe-ozero.jpeg", 3),
    ("Корова на закате", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 10000, "media/catalog/korova-na-zakate.jpeg", 4),
    ("Корова в траве", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 5000, "media/catalog/korova-v-trave.jpeg", 5),
    ("Крыши", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 1000, "media/catalog/krjshi-bumaga-akvarel.jpeg", 6),
    ("Поздний вечер", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 3000, "media/catalog/pozdnii-vecher.jpeg", 7),
    ("Этюд с облаками", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 2000, "media/catalog/etud-s-oblakami.jpeg", 8),
    ("У озера", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 7000, "media/catalog/u-ozera.jpeg", 9),
    ("Яблоня", "Ирина Алякина", "Бумага, фломастеры", "18 см х 20 см", 3000, "media/catalog/yablonya-bumaga-flomaster.jpeg", 10),
    ("Восход луны", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 5000, "media/catalog/voshod-lunj.jpeg", 11),
    ("Яблони", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 10000, "media/catalog/yabloni-bumaga-akvarel.jpeg", 12),
    ("Ветер", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 3000, "media/catalog/veter.jpeg", 13),
    ("За огородами", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 3000, "media/catalog/za-ogorodami.jpeg", 14),
    ("Солнце", "Ирина Алякина", "Бумага, акварель", "18 см х 20 см", 2000, "media/catalog/solnce-bumaga-akvarel.jpeg", 15),
]


# 🌟 3. РАБОТА С БАЗОЙ ДАННЫХ POSTGRESQL
def get_db_connection():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        connect_timeout=5
    )


def init_database():
    conn = None
    try:
        conn = get_db_connection()
        with conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS artworks (
                        id SERIAL PRIMARY KEY,
                        title VARCHAR(255) NOT NULL,
                        author VARCHAR(255) NOT NULL,
                        material VARCHAR(255),
                        size VARCHAR(100),
                        price INTEGER NOT NULL,
                        image_url VARCHAR(500) NOT NULL,
                        is_available BOOLEAN DEFAULT TRUE,
                        status VARCHAR(32) DEFAULT 'available',
                        reserved_until TIMESTAMPTZ NULL,
                        sort_order INTEGER DEFAULT 0,
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    );
                """)
                # Мягкая миграция для уже существующей таблицы
                cur.execute("ALTER TABLE artworks ADD COLUMN IF NOT EXISTS status VARCHAR(32) DEFAULT 'available';")
                cur.execute("ALTER TABLE artworks ADD COLUMN IF NOT EXISTS reserved_until TIMESTAMPTZ NULL;")
                cur.execute("UPDATE artworks SET status = 'sold' WHERE is_available = FALSE AND status = 'available';")

                cur.execute("SELECT COUNT(*) FROM artworks;")
                count = cur.fetchone()[0]
                if count == 0:
                    cur.executemany("""
                        INSERT INTO artworks (title, author, material, size, price, image_url, sort_order)
                        VALUES (%s, %s, %s, %s, %s, %s, %s);
                    """, INITIAL_ARTWORKS)
                    logger.info(f"[DB INIT] Таблица 'artworks' создана и заполнена ({len(INITIAL_ARTWORKS)} картин).")
                else:
                    logger.info(f"[DB READY] Подключение к '{DB_NAME}' успешно (в каталоге {count} работ).")
    except Exception as e:
        logger.error(f"[DB ERROR] Ошибка инициализации базы данных: {e}")
    finally:
        if conn:
            conn.close()


# 🌟 4. KAFKA PRODUCER (ОТПРАВКА СОБЫТИЙ ПРОСМОТРА)
kafka_producer = None
producer_lock = threading.Lock()


def get_kafka_producer():
    global kafka_producer
    if kafka_producer is None:
        with producer_lock:
            if kafka_producer is None:
                try:
                    kafka_producer = Producer({
                        'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
                        'client.id': f'catalog-producer-{os.getpid()}',
                        'socket.timeout.ms': 2000,
                    })
                    logger.info(f"[KAFKA PRODUCER] Инициализирован ({KAFKA_BOOTSTRAP_SERVERS})")
                except Exception as e:
                    logger.error(f"[KAFKA PRODUCER ERROR] {e}")
    return kafka_producer


# 🌟 5. ФОНОВЫЙ KAFKA CONSUMER (РЕЗЕРВ, ВОЗВРАТ И ПОКУПКА)
stop_consumer_event = threading.Event()


def parse_int_ids(raw_ids) -> list[int]:
    result = []
    for item in raw_ids or []:
        try:
            result.append(int(item))
        except (ValueError, TypeError):
            logger.warning(f"[ORDER SYNC] Пропущен нечисловой artwork_id: {item}")
    return result


def order_events_consumer_loop():
    consumer = Consumer({
        'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
        'group.id': KAFKA_GROUP_ID,
        'auto.offset.reset': 'latest',
        'enable.auto.commit': False,
        'client.id': os.environ.get("HOSTNAME", "catalog-service-pod")
    })
    consumer.subscribe([KAFKA_ORDER_TOPIC])
    logger.info(f"[KAFKA CONSUMER] Подписка на топик заказов '{KAFKA_ORDER_TOPIC}'")

    try:
        while not stop_consumer_event.is_set():
            msg = consumer.poll(timeout=1.0)
            if msg is None:
                continue
            if msg.error():
                if msg.error().code() in (KafkaError._PARTITION_EOF, KafkaError.UNKNOWN_TOPIC_OR_PART):
                    time.sleep(2)
                    continue
                logger.error(f"[KAFKA CONSUMER ERROR] {msg.error()}")
                continue

            try:
                event = json.loads(msg.value().decode('utf-8'))
                event_type = event.get("event")
                artwork_ids = parse_int_ids(event.get("artwork_ids", []))

                if artwork_ids:
                    conn = get_db_connection()
                    try:
                        with conn:
                            with conn.cursor() as cur:
                                if event_type in ("artwork_reserved", "order_created"):
                                    reserved_until = event.get("reserved_until")
                                    cur.execute(
                                        """
                                        UPDATE artworks
                                        SET status = 'reserved',
                                            reserved_until = %s,
                                            is_available = TRUE
                                        WHERE id = ANY(%s) AND status != 'sold';
                                        """,
                                        (reserved_until, artwork_ids)
                                    )
                                    logger.info(f"[RESERVE] Картины {artwork_ids} отложены (событие '{event_type}')")

                                elif event_type in ("artwork_released", "order_cancelled"):
                                    cur.execute(
                                        """
                                        UPDATE artworks
                                        SET status = 'available',
                                            reserved_until = NULL,
                                            is_available = TRUE
                                        WHERE id = ANY(%s) AND status != 'sold';
                                        """,
                                        (artwork_ids,)
                                    )
                                    logger.info(f"[RELEASE] Картины {artwork_ids} возвращены в продажу (событие '{event_type}')")

                                elif event_type == "order_paid":
                                    cur.execute(
                                        """
                                        UPDATE artworks
                                        SET status = 'sold',
                                            reserved_until = NULL,
                                            is_available = FALSE
                                        WHERE id = ANY(%s);
                                        """,
                                        (artwork_ids,)
                                    )
                                    logger.info(f"[SOLD] Картины {artwork_ids} куплены и убраны со страницы (заказ #{event.get('order_id')})")
                    finally:
                        conn.close()

                consumer.commit(asynchronous=False)
            except Exception as e:
                logger.error(f"[ORDER SYNC ERROR] Ошибка обработки события заказа: {e}")
    finally:
        consumer.close()
        logger.info("[KAFKA CONSUMER] Остановлен")

# 🌟 6. ЖИЗНЕННЫЙ ЦИКЛ FASTAPI
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    consumer_thread = threading.Thread(target=order_events_consumer_loop, daemon=True)
    consumer_thread.start()
    yield
    stop_consumer_event.set()
    consumer_thread.join(timeout=5)


app = FastAPI(title="Alyakina Catalog Service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_client_ip(request: Request) -> str:
    xff = request.headers.get("X-Forwarded-For")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "Unknown IP"

logging.getLogger("uvicorn.access").addFilter(HealthCheckFilter())


# 🌟 7. ЭНДПОИНТЫ API
@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/catalog/items")
def get_catalog_items(request: Request):
    client_ip = get_client_ip(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # Автоматически возвращаем в продажу картины с истекшим сроком брони
                cur.execute("""
                    UPDATE artworks
                    SET status = 'available',
                        reserved_until = NULL,
                        is_available = TRUE
                    WHERE status = 'reserved'
                      AND reserved_until IS NOT NULL
                      AND reserved_until < NOW();
                """)

                # Отдаем все картины, кроме окончательно проданных (status = 'sold')
                cur.execute("""
                    SELECT
                        id,
                        title,
                        author,
                        material,
                        size,
                        price,
                        image_url,
                        is_available,
                        status,
                        reserved_until
                    FROM artworks
                    WHERE status != 'sold'
                    ORDER BY sort_order ASC, id ASC;
                """)
                items = cur.fetchall()
        logger.info(f"[CATALOG LIST] IP: {client_ip} загрузил каталог ({len(items)} работ)")
        return {"status": "success", "items": items}
    except Exception as e:
        logger.error(f"[CATALOG LIST ERROR] {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        if conn:
            conn.close()


@app.post("/api/catalog/items/{item_id}/view")
def register_item_view(item_id: int, request: Request):
    client_ip = get_client_ip(request)
    logger.info(f"[ARTWORK VIEW] IP: {client_ip} открыл карточку картины ID={item_id}")

    producer = get_kafka_producer()
    if producer:
        try:
            payload = json.dumps({
                "event": "artwork_viewed",
                "artwork_id": item_id,
                "client_ip": client_ip,
                "timestamp": time.time()
            })
            producer.produce(
                KAFKA_CATALOG_TOPIC,
                key=str(item_id).encode("utf-8"),
                value=payload.encode("utf-8")
            )
            producer.poll(0.05)
        except Exception as e:
            logger.warning(f"[KAFKA VIEW WARN] Не удалось отправить событие просмотра: {e}")

    return {"status": "recorded", "artwork_id": item_id}
