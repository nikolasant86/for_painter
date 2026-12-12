from datetime import datetime, timezone
from decimal import Decimal
import uuid
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.kafka.producer import kafka_producer
from app.models.payment import Payment
from app.providers.factory import get_payment_provider


class PaymentService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.provider = get_payment_provider()

    async def create_payment(
        self,
        *,
        order_id: int,
        amount: Decimal,
        user_email: str | None = None,
        artwork_ids: list[str] | None = None,
        currency: str | None = None,
    ) -> Payment:
        """
        Создает платеж для заказа (идемпотентно: если активный pending-платеж
        по этому order_id уже существует — возвращает его).
        """
        existing_stmt = (
            select(Payment)
            .where(
                Payment.order_id == order_id,
                Payment.status.in_(["pending", "succeeded"]),
            )
            .order_by(Payment.created_at.desc())
        )
        existing_result = await self.session.execute(existing_stmt)
        existing_payment = existing_result.scalars().first()

        if existing_payment is not None:
            if existing_payment.status == "succeeded":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Заказ №{order_id} уже оплачен",
                )
            return existing_payment

        payment_id = str(uuid.uuid4())
        resolved_currency = (currency or settings.PAYMENT_CURRENCY).upper()
        normalized_artworks = [str(item) for item in (artwork_ids or [])]

        provider_result = await self.provider.create_payment(
            payment_id=payment_id,
            order_id=order_id,
            amount=amount,
            currency=resolved_currency,
            user_email=user_email,
        )

        payment = Payment(
            id=payment_id,
            order_id=order_id,
            amount=amount,
            currency=resolved_currency,
            user_email=user_email,
            artwork_ids=normalized_artworks,
            provider=provider_result.provider_name,
            provider_payment_id=provider_result.provider_payment_id,
            payment_url=provider_result.payment_url,
            status="pending",
        )
        self.session.add(payment)
        await self.session.commit()
        await self.session.refresh(payment)

        logger.info(
            f"[PAYMENT CREATED] Создан платеж {payment.id} для заказа #{order_id} "
            f"на сумму {amount} {resolved_currency} (провайдер: {payment.provider})"
        )
        return payment

    async def get_payment_by_id(self, payment_id: str) -> Payment:
        stmt = select(Payment).where(Payment.id == payment_id)
        result = await self.session.execute(stmt)
        payment = result.scalar_one_or_none()
        if payment is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Платеж не найден",
            )
        return payment

    async def complete_payment(self, payment_id: str, action: str) -> Payment:
        """
        Обрабатывает результат оплаты ('pay' -> succeeded, 'cancel' -> cancelled)
        и публикует событие order_paid / order_cancelled в топик payment_events.
        """
        payment = await self.get_payment_by_id(payment_id)

        if payment.status == "succeeded":
            return payment
        if payment.status == "cancelled" and action == "cancel":
            return payment
        if payment.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Платеж уже завершен в статусе '{payment.status}'",
            )

        now = datetime.now(timezone.utc)

        if action == "pay":
            payment.status = "succeeded"
            event_name = "order_paid"
        elif action == "cancel":
            payment.status = "cancelled"
            event_name = "order_cancelled"
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Недопустимое действие платежа (ожидается 'pay' или 'cancel')",
            )

        await self.session.commit()
        await self.session.refresh(payment)

        event_payload = {
            "event": event_name,
            "payment_id": payment.id,
            "order_id": payment.order_id,
            "amount": float(payment.amount),
            "currency": payment.currency,
            "user_email": payment.user_email,
            "artwork_ids": payment.artwork_ids,
            "provider": payment.provider,
            "timestamp": now.isoformat(),
        }
        await kafka_producer.publish_payment_event(event_payload, key=str(payment.order_id))

        logger.info(
            f"[PAYMENT {payment.status.upper()}] Платеж {payment.id} (заказ #{payment.order_id}) -> "
            f"отправлено событие '{event_name}' в '{settings.KAFKA_PAYMENT_TOPIC}'"
        )
        return payment
