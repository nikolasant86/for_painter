FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    CATALOG_PORT=8002 \
    LOG_LEVEL=INFO \
    DB_HOST=192.168.1.180 \
    DB_PORT=5432 \
    DB_NAME=catalog_db_dev \
    DB_USER=catalog_user_dev \
    KAFKA_BOOTSTRAP_SERVERS=kafka-service:9092 \
    KAFKA_CATALOG_TOPIC=catalog_events \
    KAFKA_ORDER_TOPIC=order_events \
    KAFKA_GROUP_ID=catalog-service-group

WORKDIR /app

RUN pip install --no-cache-dir \
    fastapi \
    uvicorn \
    psycopg2-binary \
    confluent-kafka

COPY catalog_service.py .

EXPOSE 8002

CMD ["uvicorn", "catalog_service:app", "--host", "0.0.0.0", "--port", "8002"]
