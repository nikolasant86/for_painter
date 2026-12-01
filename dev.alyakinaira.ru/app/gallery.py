import os
import sys
import json
import logging
import time
import ipaddress
import threading
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from cerberus import Validator
from confluent_kafka import Producer

app = Flask(__name__, template_folder='templates')
CORS(app)

# 🌟 1. НАСТРОЙКА КОНФИГУРАЦИИ ИЗ ПЕРЕМЕННЫХ ОКРУЖЕНИЯ
PORT = int(os.environ.get("GALLERY_PORT", "8000"))
IMAGES_DIR = os.environ.get("GALLERY_IMAGES_DIR", "/app/media/nesessary/images")
LOG_LEVEL_NAME = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_LEVEL = getattr(logging, LOG_LEVEL_NAME, logging.INFO)

# Настройки Kafka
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
        print(f"[CONFIG WARNING] Не удалось распарсить PROJECT_MAP_JSON: {e}", file=sys.stderr)
    return DEFAULT_PROJECT_MAP


PROJECT_MAP = load_project_map()

# 🌟 2. НАСТРОЙКА ЛОГИРОВАНИЯ В STDOUT (ДЛЯ KUBECTL LOGS)
log_formatter = logging.Formatter(
    '[%(asctime)s] [%(process)d] [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S %z'
)

stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(log_formatter)
stdout_handler.setLevel(LOG_LEVEL)

app.logger.handlers.clear()
app.logger.addHandler(stdout_handler)
app.logger.setLevel(LOG_LEVEL)
app.logger.propagate = False

logging.root.handlers.clear()
logging.root.addHandler(stdout_handler)
logging.root.setLevel(LOG_LEVEL)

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


# 🌟 4. MIDDLEWARE ДЛЯ ЛОГИРОВАНИЯ ЗАПРОСОВ
@app.before_request
def start_timer():
    request._start_time = time.time()


@app.after_request
def log_request_info(response):
    if request.path in ('/favicon.ico', '/health'):
        return response

    client_ip = get_client_ip()
    user_agent = request.headers.get('User-Agent', 'Unknown Browser')
    duration_ms = round((time.time() - getattr(request, '_start_time', time.time())) * 1000, 2)

    app.logger.info(
        f"[REQ] Client IP: {client_ip} | Method: {request.method} | Path: {request.path} | "
        f"Status: {response.status_code} | Duration: {duration_ms}ms | User-Agent: {user_agent}"
    )
    return response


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
        app.logger.warning(f"[PROJECT 404] IP: {client_ip} запросил несуществующий проект '{project_id}'")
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

    app.logger.info(f"[PROJECT SUCCESS] IP: {client_ip} просматривает проект '{project_id}' ({len(media_list)} файлов)")
    return jsonify({
        "status": "success",
        "project_id": project_id,
        "title": current_map.get(project_id, project_id),
        "media": media_list
    })


@app.route('/api/image', methods=['GET'])
def get_image_info():
    image_id = request.args.get('image_id')
    client_ip = get_client_ip()

    if not image_id or not v.validate({"image_id": image_id}):
        return jsonify({"error": "Invalid or missing image_id"}), 400

    file_path = os.path.join(IMAGES_DIR, f"{image_id}.jpg")

    if not os.path.exists(file_path):
        app.logger.warning(f" IP: {client_ip} запросил файл '{image_id}.jpg'")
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
        "timestamp": time.time()
    })

    try:
        # Используем target_ip как ключ сообщения, чтобы запросы по одному IP попадали в одну партицию
        producer.produce(
            KAFKA_GEOIP_TOPIC,
            key=target_ip.encode('utf-8'),
            value=payload.encode('utf-8'),
            callback=kafka_delivery_callback
        )
        producer.poll(0.1)
        app.logger.info(f"[GEOIP QUEUED] Задача на определение города для IP '{target_ip}' отправлена в Kafka")
        return jsonify({
            "status": "processing",
            "ip": target_ip
        }), 202
    except Exception as e:
        app.logger.error(f"[KAFKA PRODUCE ERROR] Ошибка отправки IP '{target_ip}': {e}")
        return jsonify({"status": "error", "message": "Failed to queue location request"}), 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=PORT)
