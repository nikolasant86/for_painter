import asyncio
import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.clients.cart_client import cart_client
from app.clients.payment_client import payment_client
from app.core.config import settings
from app.core.logging import logger
from app.kafka.producer import kafka_producer
from app.models.order import Order, OrderItem


class OrderService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_order(
        self,
        *,
        customer_name: str,
        customer_contact: str,
        delivery_address: str | None = None,
        comment: str | None = None,
        items: list[dict] | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> tuple[Order, str | None]:
        from_cart_service = False
        order_items_data = items or []

        if not order_items_data:
            order_items_data = await cart_client.get_owner_cart_items(
                user_id=user_id,
                session_id=session_id,
            )
            from_cart_service = True

        if not order_items_data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Корзина пуста: невозможно оформить заказ без товаров",
            )

        total_amount = sum(
            (Decimal(str(item["price"])) for item in order_items_data),
            Decimal("0.00"),
        )
        artwork_ids = sorted(str(item["artwork_id"]) for item in order_items_data)

        # Формируем детерминированный ключ идемпотентности (владелец + состав картин + 2-минутный слот)
        now = datetime.now(timezone.utc)
        time_bucket = int(now.timestamp() // 120)
        owner_identity = str(user_id or session_id or customer_contact).strip().lower()
        raw_key = f"{owner_identity}:{','.join(artwork_ids)}:{time_bucket}"
        idempotency_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

        existing_stmt = (
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.idempotency_key == idempotency_key)
        )
        existing_order = (await self.session.execute(existing_stmt)).scalar_one_or_none()
        if existing_order is not None:
            user_email = customer_contact if "@" in customer_contact else None
            payment_url = await payment_client.create_payment(
                order_id=existing_order.id,
                amount=existing_order.total_amount,
                user_email=user_email,
                artwork_ids=[item.artwork_id for item in existing_order.items],
            )
            logger.info(
                f"[IDEMPOTENCY HIT] Возвращен существующий заказ #{existing_order.id} со ссылкой на оплату"
            )
            return existing_order, payment_url

        new_order = Order(
            user_id=user_id,
            session_id=session_id,
            customer_name=customer_name,
            customer_contact=customer_contact,
            delivery_address=delivery_address,
            comment=comment,
            total_amount=total_amount,
            status="pending_payment",
            idempotency_key=idempotency_key,
        )
        for item in order_items_data:
            new_order.items.append(
                OrderItem(
                    artwork_id=str(item["artwork_id"]),
                    title=str(item["title"]),
                    price=Decimal(str(item["price"])),
                )
            )

        self.session.add(new_order)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            logger.warning(
                "[DB UNIQUE INDEX BLOCKED] Параллельный дубль перехвачен, возвращаем основной заказ"
            )
            await asyncio.sleep(0.3)
            existing_order = (await self.session.execute(existing_stmt)).scalar_one_or_none()
            if existing_order is not None:
                user_email = customer_contact if "@" in customer_contact else None
                payment_url = await payment_client.create_payment(
                    order_id=existing_order.id,
                    amount=existing_order.total_amount,
                    user_email=user_email,
                    artwork_ids=[item.artwork_id for item in existing_order.items],
                )
                return existing_order, payment_url
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Заказ уже обрабатывается. Повторный запрос отклонён.",
            )

        await self.session.refresh(new_order)

        reserved_until = now + timedelta(hours=settings.ORDER_PAYMENT_HOURS)
        event_payload = {
            "event": "order_created",
            "order_id": new_order.id,
            "user_id": user_id,
            "session_id": session_id,
            "artwork_ids": artwork_ids,
            "reserved_until": reserved_until.isoformat(),
            "total_amount": float(total_amount),
            "customer_name": customer_name,
            "customer_contact": customer_contact,
            "timestamp": now.isoformat(),
        }
        await kafka_producer.publish_order_event(event_payload, key=str(new_order.id))

        user_email = customer_contact if "@" in customer_contact else None
        payment_url = await payment_client.create_payment(
            order_id=new_order.id,
            amount=total_amount,
            user_email=user_email,
            artwork_ids=artwork_ids,
        )

        if from_cart_service or user_id or session_id:
            await cart_client.clear_owner_cart(user_id=user_id, session_id=session_id)

        logger.info(
            f"[ORDER CREATED] Заказ #{new_order.id} создан на сумму {total_amount}, "
            f"payment_url={payment_url}"
        )
        return new_order, payment_url

    async def sync_status_from_payment_event(self, order_id: int, event_type: str) -> None:
        """Обновляет статус заказа по событию из payment_events (order_paid / order_cancelled)."""
        stmt = select(Order).where(Order.id == order_id)
        result = await self.session.execute(stmt)
        order = result.scalar_one_or_none()

        if order is None:
            logger.warning(f"[PAYMENT SYNC] Заказ #{order_id} не найден при обработке '{event_type}'")
            return

        if event_type == "order_paid" and order.status != "paid":
            order.status = "paid"
            await self.session.commit()
            logger.info(f"[PAYMENT SYNC] Заказ #{order_id} переведен в статус 'paid'")
        elif event_type == "order_cancelled" and order.status == "pending_payment":
            order.status = "cancelled"
            await self.session.commit()
            logger.info(f"[PAYMENT SYNC] Заказ #{order_id} переведен в статус 'cancelled'")

    # Методы confirm_order и cancel_order для ручного управления остаются без изменений
    async def confirm_order(self, order_id: int) -> Order:
        stmt = select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
        result = await self.session.execute(stmt)
        order = result.scalar_one_or_none()
        if order is None:
            raise HTTPException(status_code=404, detail=f"Заказ №{order_id} не найден")
        if order.status == "cancelled":
            raise HTTPException(status_code=400, detail=f"Заказ №{order_id} уже отменен")
        order.status = "paid"
        await self.session.commit()
        await self.session.refresh(order)
        artwork_ids = [item.artwork_id for item in order.items]
        await kafka_producer.publish_order_event(
            {
                "event": "order_paid",
                "order_id": order.id,
                "user_id": order.user_id,
                "session_id": order.session_id,
                "artwork_ids": artwork_ids,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            key=str(order.id),
        )
        return order

    async def cancel_order(self, order_id: int) -> Order:
        stmt = select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
        result = await self.session.execute(stmt)
        order = result.scalar_one_or_none()
        if order is None:
            raise HTTPException(status_code=404, detail=f"Заказ №{order_id} не найден")
        if order.status == "paid":
            raise HTTPException(status_code=400, detail=f"Оплаченный заказ №{order_id} нельзя отменить")
        order.status = "cancelled"
        await self.session.commit()
        await self.session.refresh(order)
        artwork_ids = [item.artwork_id for item in order.items]
        await kafka_producer.publish_order_event(
            {
                "event": "order_cancelled",
                "order_id": order.id,
                "user_id": order.user_id,
                "session_id": order.session_id,
                "artwork_ids": artwork_ids,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            key=str(order.id),
        )
        return order

    async def get_order_by_id(self, order_id: int) -> Order:
        stmt = (
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.id == order_id)
        )
        result = await self.session.execute(stmt)
        order = result.scalar_one_or_none()
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Заказ №{order_id} не найден",
            )
        return order
