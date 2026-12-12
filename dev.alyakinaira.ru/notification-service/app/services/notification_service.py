from datetime import datetime
from typing import Any
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.catalog_client import catalog_client
from app.clients.order_client import order_client
from app.core.config import settings
from app.core.logging import logger
from app.models.notification import NotificationLog, OrderContact, UserContact
from app.services.email_sender import render_template, send_html_email


class NotificationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _is_already_processed(self, idempotency_key: str) -> bool:
        stmt = select(NotificationLog.id).where(
            NotificationLog.idempotency_key == idempotency_key,
            NotificationLog.status == "sent",
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none() is not None

    async def _send_and_log(
        self,
        *,
        idempotency_key: str,
        event_type: str,
        recipient: str,
        subject: str,
        html_body: str,
        text_fallback: str,
    ) -> None:
        if await self._is_already_processed(idempotency_key):
            logger.info("[IDEMPOTENT SKIP] Уведомление '%s' уже отправлялось", idempotency_key)
            return

        log_entry = NotificationLog(
            idempotency_key=idempotency_key,
            event_type=event_type,
            recipient=recipient,
            subject=subject,
            status="pending",
        )
        self.session.add(log_entry)
        try:
            await self.session.flush()
        except IntegrityError:
            await self.session.rollback()
            logger.info("[IDEMPOTENT SKIP] Конкурентный дубль '%s'", idempotency_key)
            return

        try:
            await send_html_email(
                to_email=recipient,
                subject=subject,
                html_body=html_body,
                text_fallback=text_fallback,
            )
            log_entry.status = "sent"
            await self.session.commit()
        except Exception as exc:
            log_entry.status = "failed"
            log_entry.error_message = str(exc)
            await self.session.commit()
            logger.exception("[SMTP ERROR] Не удалось отправить '%s' -> '%s'", idempotency_key, recipient)

    async def _resolve_customer_email(
        self,
        *,
        explicit_email: str | None = None,
        order_id: int | None = None,
        user_id: str | None = None,
        customer_contact: str | None = None,
    ) -> str | None:
        # 1. Если заказ привязан к авторизованному аккаунту — приоритет у email учётной записи (user_id)
        if not user_id and order_id is not None:
            oc = await self.session.scalar(
                select(OrderContact).where(OrderContact.order_id == order_id)
            )
            if oc and oc.user_id:
                user_id = oc.user_id

        if user_id:
            uc = await self.session.scalar(
                select(UserContact).where(UserContact.user_id == str(user_id))
            )
            if uc and uc.email and "@" in uc.email:
                return uc.email.strip().lower()

        # 2. Для гостевых заказов — используем email из платежа или контакта в форме заказа
        if explicit_email and "@" in explicit_email:
            return explicit_email.strip().lower()

        if customer_contact and "@" in customer_contact:
            return customer_contact.strip().lower()

        if order_id is not None:
            oc = await self.session.scalar(
                select(OrderContact).where(OrderContact.order_id == order_id)
            )
            if oc and oc.email and "@" in oc.email:
                return oc.email.strip().lower()

        return None

    async def _enrich_order_items(self, raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for item in raw_items:
            art_id = item.get("artwork_id")
            catalog_data = await catalog_client.get_artwork_details(art_id) if art_id else None
            enriched.append(
                {
                    "artwork_id": art_id,
                    "title": item.get("title") or (catalog_data or {}).get("title") or f"Работа #{art_id}",
                    "price": item.get("price"),
                    "dimensions": (catalog_data or {}).get("dimensions") or (catalog_data or {}).get("size"),
                    "medium": (catalog_data or {}).get("medium") or (catalog_data or {}).get("technique"),
                    "packaging": (catalog_data or {}).get("packaging"),
                }
            )
        return enriched

    # --- 1. Событие регистрации пользователя ---
    async def handle_user_registered(self, message: dict[str, Any]) -> None:
        user_id = str(message.get("user_id", ""))
        payload = message.get("payload") or {}
        email = (payload.get("email") or "").strip().lower()
        full_name = payload.get("full_name") or "Ценитель искусства"
        verify_url = payload.get("verify_url")

        if not email:
            return

        # Сохраняем/обновляем контакт пользователя
        existing = await self.session.scalar(
            select(UserContact).where(UserContact.user_id == user_id)
        )
        if existing:
            existing.email = email
            existing.full_name = full_name
        else:
            self.session.add(UserContact(user_id=user_id, email=email, full_name=full_name))
        await self.session.commit()

        if not verify_url:
            return

        subject = "Подтверждение регистрации на сайте Ирины Алякиной"
        html_body = render_template(
            "user_verify_email.html",
            full_name=full_name,
            verify_url=verify_url,
        )
        text_fallback = (
            f"Здравствуйте, {full_name}!\n\n"
            f"Для завершения регистрации подтвердите ваш email по ссылке:\n{verify_url}\n\n"
            f"С уважением, Ирина Алякина."
        )
        await self._send_and_log(
            idempotency_key=f"user_registered:{user_id}",
            event_type="user_registered",
            recipient=email,
            subject=subject,
            html_body=html_body,
            text_fallback=text_fallback,
        )

    async def _resolve_customer_name(
        self,
        *,
        order_id: int | None = None,
        user_id: str | None = None,
        fallback_name: str | None = None,
    ) -> str:
        if not user_id and order_id is not None:
            oc = await self.session.scalar(
                select(OrderContact).where(OrderContact.order_id == order_id)
            )
            if oc and oc.user_id:
                user_id = oc.user_id

        if user_id:
            uc = await self.session.scalar(
                select(UserContact).where(UserContact.user_id == str(user_id))
            )
            if uc and uc.full_name:
                return uc.full_name

        return fallback_name or "Покупатель"

    # --- 2. Событие создания заказа (бронирования) ---
    async def handle_order_created(self, message: dict[str, Any]) -> None:
        order_id = message.get("order_id")
        if order_id is None:
            return

        order_details = await order_client.get_order_details(int(order_id)) or {}
        user_id = order_details.get("user_id") or message.get("user_id")
        raw_customer_name = order_details.get("customer_name") or message.get("customer_name")
        customer_name = await self._resolve_customer_name(
            order_id=int(order_id),
            user_id=str(user_id) if user_id else None,
            fallback_name=raw_customer_name,
        )
        customer_contact = order_details.get("customer_contact") or message.get("customer_contact") or ""
        delivery_address = order_details.get("delivery_address") or "Не указан"
        comment = order_details.get("comment") or "Без комментариев"
        total_amount = order_details.get("total_amount") or message.get("total_amount")
        reserved_until = message.get("reserved_until")

        email = await self._resolve_customer_email(
            order_id=int(order_id),
            user_id=str(user_id) if user_id else None,
            customer_contact=customer_contact,
        )

        # Сохраняем связку заказа и контактов для будущих статусов
        existing_oc = await self.session.scalar(
            select(OrderContact).where(OrderContact.order_id == int(order_id))
        )
        if not existing_oc:
            self.session.add(
                OrderContact(
                    order_id=int(order_id),
                    user_id=str(user_id) if user_id else None,
                    email=email,
                    customer_name=customer_name,
                )
            )
            await self.session.commit()

        items = await self._enrich_order_items(order_details.get("items") or [])

        # Отправляем письмо покупателю, если есть email
        if email:
            subject = f"Заказ №{order_id} оформлен — бронь картины"
            html_body = render_template(
                "user_order_created.html",
                order_id=order_id,
                customer_name=customer_name,
                items=items,
                total_amount=total_amount,
                delivery_address=delivery_address,
                comment=comment,
                reserved_until=reserved_until,
            )
            titles_str = ", ".join(i["title"] for i in items) or "выбранные работы"
            text_fallback = (
                f"Здравствуйте, {customer_name}!\n\n"
                f"Ваш заказ №{order_id} ({titles_str}) на сумму {total_amount} руб. успешно создан.\n"
                f"Адрес / способ доставки: {delivery_address}\n"
                f"Комментарий: {comment}\n"
            )
            await self._send_and_log(
                idempotency_key=f"order_created:customer:{order_id}",
                event_type="order_created",
                recipient=email,
                subject=subject,
                html_body=html_body,
                text_fallback=text_fallback,
            )

    # --- 3. Событие успешной оплаты заказа ---
    async def handle_order_paid(self, message: dict[str, Any]) -> None:
        order_id = message.get("order_id")
        if order_id is None:
            return

        order_details = await order_client.get_order_details(int(order_id)) or {}
        user_id = order_details.get("user_id") or message.get("user_id")
        customer_name = await self._resolve_customer_name(order_id=int(order_id), user_id=str(user_id) if user_id else None, fallback_name=order_details.get("customer_name"),
        )
        customer_contact = order_details.get("customer_contact") or ""
        delivery_address = order_details.get("delivery_address") or "Не указан"
        comment = order_details.get("comment") or "Без комментариев"
        total_amount = message.get("amount") or order_details.get("total_amount")
        currency = message.get("currency") or "RUB"
        payment_id = message.get("payment_id") or "Подтверждено вручную"

        email = await self._resolve_customer_email(
            explicit_email=message.get("user_email"),
            order_id=int(order_id),
            user_id=str(user_id) if user_id else None,
            customer_contact=customer_contact,
        )
        items = await self._enrich_order_items(order_details.get("items") or [])
        titles_str = ", ".join(i["title"] for i in items) or "выбранные работы"

        # 3.1. Письмо покупателю об оплате
        if email:
            customer_subject = f"Оплата заказа №{order_id} получена — спасибо за покупку!"
            customer_html = render_template(
                "user_order_paid.html",
                order_id=order_id,
                customer_name=customer_name,
                items=items,
                total_amount=total_amount,
                currency=currency,
                delivery_address=delivery_address,
                comment=comment,
            )
            customer_text = (
                f"Здравствуйте, {customer_name}!\n\n"
                f"Оплата по заказу №{order_id} ({titles_str}) на сумму {total_amount} {currency} успешно получена.\n"
                f"Мы свяжемся с вами для передачи трек-номера и уточнения деталей отправки.\n"
            )
            await self._send_and_log(
                idempotency_key=f"order_paid:customer:{order_id}",
                event_type="order_paid",
                recipient=email,
                subject=customer_subject,
                html_body=customer_html,
                text_fallback=customer_text,
            )

        # 3.2. Письмо художнику-администратору (Irina@alyakinaira.ru)
        admin_subject = f"🎨 Новая покупка! Заказ №{order_id}: {titles_str}"
        admin_html = render_template(
            "admin_order_paid.html",
            order_id=order_id,
            customer_name=customer_name,
            customer_contact=customer_contact or email or "Не указан",
            customer_email=email,
            items=items,
            total_amount=total_amount,
            currency=currency,
            delivery_address=delivery_address,
            comment=comment,
            payment_id=payment_id,
            paid_at=datetime.now().strftime("%d.%m.%Y %H:%M"),
        )
        admin_text = (
            f"Новая оплаченная работа! Заказ №{order_id}\n"
            f"Работы: {titles_str}\n"
            f"Сумма: {total_amount} {currency}\n"
            f"Покупатель: {customer_name} ({customer_contact or email})\n"
            f"Способ / адрес доставки: {delivery_address}\n"
            f"Комментарий по упаковке и доставке: {comment}\n"
        )
        await self._send_and_log(
            idempotency_key=f"order_paid:admin:{order_id}",
            event_type="order_paid_admin",
            recipient=settings.ADMIN_EMAIL,
            subject=admin_subject,
            html_body=admin_html,
            text_fallback=admin_text,
        )

    # --- 4. Событие отмены заказа ---
    async def handle_order_cancelled(self, message: dict[str, Any]) -> None:
        order_id = message.get("order_id")
        if order_id is None:
            return

        order_details = await order_client.get_order_details(int(order_id)) or {}
        user_id = order_details.get("user_id") or message.get("user_id")
        customer_name = await self._resolve_customer_name(order_id=int(order_id), user_id=str(user_id) if user_id else None, fallback_name=order_details.get("customer_name"),
        )
        customer_contact = order_details.get("customer_contact") or ""

        email = await self._resolve_customer_email(
            explicit_email=message.get("user_email"),
            order_id=int(order_id),
            user_id=str(user_id) if user_id else None,
            customer_contact=customer_contact,
        )
        if not email:
            return

        items = await self._enrich_order_items(order_details.get("items") or [])
        subject = f"Заказ №{order_id} отменён"
        html_body = render_template(
            "user_order_cancelled.html",
            order_id=order_id,
            customer_name=customer_name,
            items=items,
        )
        text_fallback = (
            f"Здравствуйте, {customer_name}!\n\n"
            f"Ваш заказ №{order_id} был отменён, а бронь на работы снята.\n"
            f"Если у вас остались вопросы, вы всегда можете оформить заказ повторно на сайте alyakinaira.ru.\n"
        )
        await self._send_and_log(
            idempotency_key=f"order_cancelled:customer:{order_id}",
            event_type="order_cancelled",
            recipient=email,
            subject=subject,
            html_body=html_body,
            text_fallback=text_fallback,
        )
