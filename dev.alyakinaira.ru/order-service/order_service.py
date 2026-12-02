import json
import os
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional

from aiokafka import AIOKafkaProducer
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base, relationship, selectinload

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@192.168.1.180:5432/orders_db_dev",
)
KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka-service:9092")
KAFKA_ORDER_TOPIC = os.getenv("KAFKA_ORDER_TOPIC", "order_events")
CART_RESERVE_MINUTES = int(os.getenv("CART_RESERVE_MINUTES", "30"))
ORDER_PAYMENT_HOURS = int(os.getenv("ORDER_PAYMENT_HOURS", "24"))

engine = create_async_engine(DATABASE_URL, echo=False, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
Base = declarative_base()


# --- Модели БД ---
class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String(255), nullable=False)
    customer_contact = Column(String(255), nullable=False)
    delivery_address = Column(String(500), nullable=True)
    comment = Column(String(1000), nullable=True)
    total_amount = Column(Numeric(10, 2), nullable=False)
    # Статусы: pending_payment -> paid / cancelled
    status = Column(String(50), default="pending_payment", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    artwork_id = Column(String(100), nullable=False)
    title = Column(String(255), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)

    order = relationship("Order", back_populates="items")


# --- Pydantic-схемы ---
class CartReserveIn(BaseModel):
    artwork_id: str | int
    session_id: Optional[str] = Field(None, max_length=128)


class CartItemIn(BaseModel):
    artwork_id: str | int
    title: str
    price: Decimal = Field(..., ge=0)


class OrderCreateIn(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=255)
    customer_contact: str = Field(..., min_length=1, max_length=255)
    delivery_address: Optional[str] = Field(None, max_length=500)
    comment: Optional[str] = Field(None, max_length=1000)
    items: List[CartItemIn] = Field(..., min_length=1)


class OrderOut(BaseModel):
    order_id: int
    status: str
    total_amount: Decimal
    artwork_ids: List[str]
    created_at: datetime


# --- Жизненный цикл приложения ---
kafka_producer: Optional[AIOKafkaProducer] = None

class HealthCheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "GET /health" not in record.getMessage()

@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.getLogger("uvicorn.access").addFilter(HealthCheckFilter())
    global kafka_producer
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    kafka_producer = AIOKafkaProducer(
        bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
        value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
    )
    await kafka_producer.start()
    try:
        yield
    finally:
        if kafka_producer:
            await kafka_producer.stop()
        await engine.dispose()


app = FastAPI(title="Alyakina Order Service", version="1.1.0", lifespan=lifespan)


async def publish_event(event_payload: dict, key: str) -> None:
    if kafka_producer is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Kafka producer не инициализирован",
        )
    try:
        await kafka_producer.send_and_wait(
            KAFKA_ORDER_TOPIC,
            value=event_payload,
            key=key.encode("utf-8"),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Не удалось отправить событие в Kafka: {exc}",
        ) from exc


@app.get("/health")
async def health():
    return {"status": "ok", "service": "order-service"}


# 1. Добавление в корзину -> статус "отложено" (reserved)
@app.post("/api/cart/reserve", status_code=status.HTTP_200_OK)
async def reserve_artwork(payload: CartReserveIn):
    artwork_id = str(payload.artwork_id)
    now = datetime.now(timezone.utc)
    reserved_until = now + timedelta(minutes=CART_RESERVE_MINUTES)

    event_payload = {
        "event": "artwork_reserved",
        "artwork_ids": [artwork_id],
        "session_id": payload.session_id,
        "reserved_until": reserved_until.isoformat(),
        "timestamp": now.isoformat(),
    }
    await publish_event(event_payload, key=artwork_id)
    return {
        "status": "reserved",
        "artwork_id": artwork_id,
        "reserved_until": reserved_until.isoformat(),
    }


# 2. Удаление из корзины / отказ -> возврат в продажу (available)
@app.post("/api/cart/release", status_code=status.HTTP_200_OK)
async def release_artwork(payload: CartReserveIn):
    artwork_id = str(payload.artwork_id)
    now = datetime.now(timezone.utc)

    event_payload = {
        "event": "artwork_released",
        "artwork_ids": [artwork_id],
        "session_id": payload.session_id,
        "timestamp": now.isoformat(),
    }
    await publish_event(event_payload, key=artwork_id)
    return {"status": "released", "artwork_id": artwork_id}


# 3. Оформление заказа -> ожидание оплаты (картина остается в статусе "отложено")
@app.post("/api/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(payload: OrderCreateIn):
    total_amount = sum((item.price for item in payload.items), Decimal("0.00"))
    artwork_ids = [str(item.artwork_id) for item in payload.items]

    async with AsyncSessionLocal() as session:
        async with session.begin():
            new_order = Order(
                customer_name=payload.customer_name,
                customer_contact=payload.customer_contact,
                delivery_address=payload.delivery_address,
                comment=payload.comment,
                total_amount=total_amount,
                status="pending_payment",
            )
            for item in payload.items:
                new_order.items.append(
                    OrderItem(
                        artwork_id=str(item.artwork_id),
                        title=item.title,
                        price=item.price,
                    )
                )
            session.add(new_order)
            await session.flush()
            await session.refresh(new_order)

            order_id: int = new_order.id
            order_status: str = new_order.status
            created_at: datetime = new_order.created_at

    now = datetime.now(timezone.utc)
    reserved_until = now + timedelta(hours=ORDER_PAYMENT_HOURS)

    event_payload = {
        "event": "order_created",
        "order_id": order_id,
        "artwork_ids": artwork_ids,
        "reserved_until": reserved_until.isoformat(),
        "total_amount": float(total_amount),
        "customer_name": payload.customer_name,
        "customer_contact": payload.customer_contact,
        "timestamp": now.isoformat(),
    }
    await publish_event(event_payload, key=str(order_id))

    return OrderOut(
        order_id=order_id,
        status=order_status,
        total_amount=total_amount,
        artwork_ids=artwork_ids,
        created_at=created_at,
    )


# 4. Успешная покупка / подтверждение оплаты -> убираем картину со страницы
@app.post("/api/orders/{order_id}/confirm", response_model=OrderOut)
async def confirm_order(order_id: int):
    async with AsyncSessionLocal() as session:
        async with session.begin():
            stmt = select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
            result = await session.execute(stmt)
            order = result.scalar_one_or_none()

            if order is None:
                raise HTTPException(status_code=404, detail=f"Заказ №{order_id} не найден")
            if order.status == "cancelled":
                raise HTTPException(status_code=400, detail=f"Заказ №{order_id} уже отменен")

            order.status = "paid"
            await session.flush()

            artwork_ids = [item.artwork_id for item in order.items]
            total_amount = order.total_amount
            created_at = order.created_at

    event_payload = {
        "event": "order_paid",
        "order_id": order_id,
        "artwork_ids": artwork_ids,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    await publish_event(event_payload, key=str(order_id))

    return OrderOut(
        order_id=order_id,
        status="paid",
        total_amount=total_amount,
        artwork_ids=artwork_ids,
        created_at=created_at,
    )


# 5. Отмена заказа (клиент передумал / не оплатил) -> возвращаем карточку в продажу
@app.post("/api/orders/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(order_id: int):
    async with AsyncSessionLocal() as session:
        async with session.begin():
            stmt = select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
            result = await session.execute(stmt)
            order = result.scalar_one_or_none()

            if order is None:
                raise HTTPException(status_code=404, detail=f"Заказ №{order_id} не найден")
            if order.status == "paid":
                raise HTTPException(status_code=400, detail=f"Оплаченный заказ №{order_id} нельзя отменить")

            order.status = "cancelled"
            
            # Забираем данные до завершения транзакции, чтобы избежать DetachedInstanceError
            artwork_ids = [item.artwork_id for item in order.items]
            total_amount = order.total_amount
            created_at = order.created_at

    event_payload = {
        "event": "order_cancelled",
        "order_id": order_id,
        "artwork_ids": artwork_ids,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    await publish_event(event_payload, key=str(order_id))

    return OrderOut(
        order_id=order_id,
        status="cancelled",
        total_amount=total_amount,
        artwork_ids=artwork_ids,
        created_at=created_at,
    )
