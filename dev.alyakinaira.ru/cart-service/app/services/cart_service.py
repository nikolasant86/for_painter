import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CartOwner
from app.core.config import settings
from app.kafka.producer import kafka_producer
from app.models.cart import Cart, CartItem
from app.schemas.cart import (
    CartItemAddedOut,
    CartItemOut,
    CartOut,
    InternalCartItemOut,
    InternalCartOut,
)
from app.services.catalog_client import catalog_client

logger = logging.getLogger(__name__)


class CartService:
    """
    Основной слой бизнес-логики управления корзиной, таймерами резерва и слиянием.
    """

    async def _get_or_create_cart(self, db: AsyncSession, owner: CartOwner) -> Cart:
        if owner.user_id:
            stmt = select(Cart).where(Cart.user_id == owner.user_id)
        else:
            stmt = select(Cart).where(Cart.session_id == owner.session_id)

        result = await db.execute(stmt)
        cart = result.scalar_one_or_none()

        if cart is None:
            cart = Cart(
                user_id=owner.user_id,
                session_id=None if owner.user_id else owner.session_id,
                status="active",
            )
            db.add(cart)
            await db.flush()
            await db.refresh(cart)

        return cart

    async def _cleanup_expired_in_cart(self, db: AsyncSession, cart: Cart) -> None:
        """
        Мгновенно отсекает просроченные позиции при обращении к корзине,
        даже если фоновый воркер еще не успел добежать до них.
        """
        now = datetime.now(timezone.utc)
        expired_ids = [item.artwork_id for item in cart.items if item.expires_at <= now]
        if not expired_ids:
            return

        await db.execute(
            delete(CartItem).where(
                CartItem.cart_id == cart.id,
                CartItem.artwork_id.in_(expired_ids),
            )
        )
        await db.flush()
        await db.refresh(cart)
        await kafka_producer.publish_released(artwork_ids=expired_ids, reason="expired")

    async def get_cart(self, db: AsyncSession, owner: CartOwner) -> CartOut:
        """
        1. Возвращает текущую корзину, обогащенную данными из catalog-service.
        """
        cart = await self._get_or_create_cart(db, owner)
        await self._cleanup_expired_in_cart(db, cart)
        await db.commit()

        if not cart.items:
            return CartOut(
                items=[],
                total_items=0,
                total_amount=Decimal("0.00"),
                reservation_ttl_minutes=settings.RESERVATION_TTL_MINUTES,
            )

        artworks_map = await catalog_client.get_artworks_map()
        now = datetime.now(timezone.utc)

        items_out: list[CartItemOut] = []
        total_amount = Decimal("0.00")

        for item in sorted(cart.items, key=lambda x: x.added_at):
            artwork = artworks_map.get(item.artwork_id)
            if not artwork or artwork["status"] == "sold":
                continue

            seconds_left = max(0, int((item.expires_at - now).total_seconds()))
            price = artwork["price"]
            total_amount += price

            items_out.append(
                CartItemOut(
                    artwork_id=item.artwork_id,
                    title=artwork["title"],
                    author=artwork["author"],
                    material=artwork["material"],
                    size=artwork["size"],
                    price=price,
                    image_url=artwork["image_url"],
                    added_at=item.added_at,
                    expires_at=item.expires_at,
                    seconds_left=seconds_left,
                )
            )

        return CartOut(
            items=items_out,
            total_items=len(items_out),
            total_amount=total_amount,
            reservation_ttl_minutes=settings.RESERVATION_TTL_MINUTES,
        )

    async def add_item(
        self, db: AsyncSession, owner: CartOwner, artwork_id: int
    ) -> CartItemAddedOut:
        """
        2. Добавляет картину в корзину и ставит резерв на 20 минут.
        """
        # Сначала проверяем существование и доступность картины в каталоге
        artwork = await catalog_client.get_artwork_by_id(artwork_id)

        cart = await self._get_or_create_cart(db, owner)
        await self._cleanup_expired_in_cart(db, cart)

        # Проверяем, не лежит ли эта картина уже в корзине этого же пользователя
        for existing in cart.items:
            if existing.artwork_id == artwork_id:
                await db.commit()
                return CartItemAddedOut(
                    status="reserved",
                    artwork_id=artwork_id,
                    expires_at=existing.expires_at,
                    reservation_ttl_minutes=settings.RESERVATION_TTL_MINUTES,
                    message=f"Картина «{artwork['title']}» уже находится в вашей корзине",
                )

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=settings.RESERVATION_TTL_MINUTES)

        new_item = CartItem(
            cart_id=cart.id,
            artwork_id=artwork_id,
            added_at=now,
            expires_at=expires_at,
        )
        db.add(new_item)

        try:
            # UNIQUE-ограничение на artwork_id в БД сработает здесь при одновременном клике двух покупателей
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Картина «{artwork['title']}» только что была отложена другим покупателем",
            ) from exc

        # Уведомляем catalog-service через Kafka, чтобы перевести картину в статус "Отложено"
        owner_type = "user" if owner.user_id else "guest"
        owner_id = str(owner.user_id or owner.session_id)
        await kafka_producer.publish_reserved(
            artwork_id=artwork_id,
            expires_at=expires_at,
            owner_type=owner_type,
            owner_id=owner_id,
        )

        return CartItemAddedOut(
            status="reserved",
            artwork_id=artwork_id,
            expires_at=expires_at,
            reservation_ttl_minutes=settings.RESERVATION_TTL_MINUTES,
            message=(
                f"Картина «{artwork['title']}» добавлена в корзину. "
                f"Резерв закреплен за вами на {settings.RESERVATION_TTL_MINUTES} минут."
            ),
        )

    async def remove_item(self, db: AsyncSession, owner: CartOwner, artwork_id: int) -> None:
        """
        3. Ручное удаление картины из корзины -> мгновенный возврат в продажу.
        """
        cart = await self._get_or_create_cart(db, owner)

        stmt = (
            delete(CartItem)
            .where(CartItem.cart_id == cart.id, CartItem.artwork_id == artwork_id)
            .returning(CartItem.artwork_id)
        )
        result = await db.execute(stmt)
        deleted_id = result.scalar_one_or_none()
        await db.commit()

        if deleted_id is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Картина не найдена в вашей корзине",
            )

        await kafka_producer.publish_released(artwork_ids=[deleted_id], reason="manual")

    async def merge_carts(
        self,
        db: AsyncSession,
        user_id: str,
        session_id: str | None,
        is_new_user: bool,
    ) -> CartOut:
        """
        4. Объединяет гостевую корзину (session_id) с корзиной пользователя (user_id).
        - При регистрации (is_new_user=True) обновляет таймер на свежие 20 минут.
        - При обычном входе (is_new_user=False) сохраняет исходные таймеры без продления.
        """
        user_owner = CartOwner(user_id=user_id)
        user_cart = await self._get_or_create_cart(db, user_owner)
        await self._cleanup_expired_in_cart(db, user_cart)

        if session_id:
            guest_stmt = select(Cart).where(Cart.session_id == session_id)
            guest_res = await db.execute(guest_stmt)
            guest_cart = guest_res.scalar_one_or_none()

            if guest_cart is not None and guest_cart.id != user_cart.id:
                await self._cleanup_expired_in_cart(db, guest_cart)

                existing_user_artworks = {item.artwork_id for item in user_cart.items}
                items_to_move = [
                    item.artwork_id
                    for item in guest_cart.items
                    if item.artwork_id not in existing_user_artworks
                ]

                if items_to_move:
                    # Переносим позиции напрямую в БД без риска каскадного удаления через ORM
                    await db.execute(
                        update(CartItem)
                        .where(
                            CartItem.cart_id == guest_cart.id,
                            CartItem.artwork_id.in_(items_to_move),
                        )
                        .values(cart_id=user_cart.id)
                    )

                # Удаляем оставшиеся дубли и саму гостевую корзину через Core delete
                await db.execute(delete(CartItem).where(CartItem.cart_id == guest_cart.id))
                await db.execute(delete(Cart).where(Cart.id == guest_cart.id))
                await db.flush()

                # Обновляем состояние user_cart из БД после Core-запросов
                db.expire(user_cart)
                user_cart = await self._get_or_create_cart(db, user_owner)

        # Если это регистрация нового пользователя — даем свежие 20 минут на все товары в корзине
        if is_new_user and user_cart.items:
            new_expires_at = datetime.now(timezone.utc) + timedelta(
                minutes=settings.RESERVATION_TTL_MINUTES
            )
            for item in user_cart.items:
                item.expires_at = new_expires_at
            await db.flush()

            # Сообщаем каталогу обновленное время окончания резерва
            for item in user_cart.items:
                await kafka_producer.publish_reserved(
                    artwork_id=item.artwork_id,
                    expires_at=new_expires_at,
                    owner_type="user",
                    owner_id=user_id,
                )

        await db.commit()
        return await self.get_cart(db, user_owner)

    async def get_cart_for_checkout(self, db: AsyncSession, user_id: str) -> InternalCartOut:

        """
        5. Закрытый метод для order-service при оформлении заказа.
        Использует SELECT ... FOR UPDATE для защиты от одновременного создания дублей заказа.
        """
        stmt = select(Cart).where(Cart.user_id == user_id).with_for_update()
        result = await db.execute(stmt)
        cart = result.scalar_one_or_none()

        if cart is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Корзина пользователя не найдена",
            )

        await self._cleanup_expired_in_cart(db, cart)

        if not cart.items:
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Корзина пуста или время резерва картин истекло",
            )

        artworks_map = await catalog_client.get_artworks_map()
        items_out: list[InternalCartItemOut] = []
        total_amount = Decimal("0.00")

        for item in cart.items:
            artwork = artworks_map.get(item.artwork_id)
            if not artwork or artwork["status"] == "sold":
                await db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Картина ID={item.artwork_id} больше недоступна для покупки",
                )

            price = artwork["price"]
            total_amount += price
            items_out.append(
                InternalCartItemOut(
                    artwork_id=item.artwork_id,
                    title=artwork["title"],
                    price=price,
                    expires_at=item.expires_at,
                )
            )

        cart.status = "checking_out"
        await db.commit()

        return InternalCartOut(
            user_id=user_id,
            items=items_out,
            total_amount=total_amount,
        )


cart_service = CartService()

