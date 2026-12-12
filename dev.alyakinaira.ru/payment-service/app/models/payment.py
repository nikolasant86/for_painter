from datetime import datetime
from decimal import Decimal
import uuid
from sqlalchemy import DateTime, Integer, JSON, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.session import Base


class Payment(Base):
    __tablename__ = "payments"

    # UUID в виде строки — безопасно отдавать в публичном URL оплаты
    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="RUB",
        server_default=text("'RUB'"),
    )
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Список ID картин для передачи в событие Kafka (order_paid / order_cancelled)
    artwork_ids: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    # Провайдер: mock | yookassa | tbank | robokassa
    provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="mock",
        server_default=text("'mock'"),
    )
    # Внешний ID транзакции в платёжном шлюзе (понадобится для ЮKassa / Т-Банка)
    provider_payment_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    payment_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    # Статусы: pending -> succeeded | cancelled | failed
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
