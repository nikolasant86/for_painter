FROM python:3.14-slim

# Отключаем буферизацию вывода Python и задаем базовые настройки
ENV PYTHONUNBUFFERED=1 \
    GALLERY_PORT=8000 \
    GALLERY_IMAGES_DIR=/app/media/nesessary/images \
    GUNICORN_WORKERS=4 \
    GUNICORN_THREADS=2 \
    LOG_LEVEL=info \
    KAFKA_BOOTSTRAP_SERVERS=kafka-service:9092 \
    KAFKA_GEOIP_TOPIC=geoip_requests

WORKDIR /app

# Устанавливаем зависимости (requests больше не нужен, так как запросы в интернет ушли в воркер)
RUN pip install --no-cache-dir \
    flask \
    gunicorn \
    flask-cors \
    cerberus \
    confluent-kafka

# Копируем код приложения и шаблоны
COPY gallery.py .

EXPOSE 8000

# Сохраняем ваш оригинальный запуск через sh -c + exec для подстановки переменных из ConfigMap
CMD ["sh", "-c", "exec gunicorn \
    --workers ${GUNICORN_WORKERS} \
    --threads ${GUNICORN_THREADS} \
    --worker-class gthread \
    --bind 0.0.0.0:${GALLERY_PORT} \
    --error-logfile - \
    --log-level ${LOG_LEVEL} \
    --capture-output \
    gallery:app"]
