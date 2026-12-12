FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CATALOG_PORT=8002 \
    LOG_LEVEL=INFO \
    DB_HOST=192.168.1.180 \
    DB_PORT=5432 \
    DB_NAME=catalog_db_dev \
    DB_USER=catalog_user_dev \
    KAFKA_BOOTSTRAP_SERVERS=kafka-service:9092 \
    KAFKA_CATALOG_TOPIC=catalog_events \
    KAFKA_ORDER_TOPIC=order_events \
    KAFKA_CART_TOPIC=cart_events \
    KAFKA_GROUP_ID=catalog-service-group

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

EXPOSE 8002

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${CATALOG_PORT}"]

