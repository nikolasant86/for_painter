FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    LOG_LEVEL=INFO \
    GEOIP_TIMEOUT=2.5 \
    KAFKA_BOOTSTRAP_SERVERS=kafka-service:9092 \
    KAFKA_GEOIP_TOPIC=geoip_requests \
    KAFKA_GROUP_ID=geoip-worker-group \
    REDIS_HOST=redis-cache-service \
    REDIS_PORT=6379 \
    LOCATION_CACHE_TTL=7200

WORKDIR /app

RUN pip install --no-cache-dir \
    confluent-kafka \
    redis \
    requests

COPY geoip_worker.py .

# Запускаем напрямую через exec, чтобы Python получил PID 1 и корректно ловил SIGTERM от Kubernetes
CMD ["python", "geoip_worker.py"]
