from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, Field


# --- Входящие запросы от фронтенда ---

class CartItemAddIn(BaseModel):
    artwork_id: int = Field(..., gt=0, description="ID картины из catalog-service")


class CartMergeIn(BaseModel):
    is_new_user: bool = Field(
        default=False,
        description="True при регистрации нового аккаунта (продлевает таймер на 20 мин), False при обычном входе",
    )


# --- Элемент корзины (обогащенный данными из catalog-service) ---

class CartItemOut(BaseModel):
    artwork_id: int
    title: str
    author: str
    material: str | None = None
    size: str | None = None
    price: Decimal
    image_url: str
    added_at: datetime
    expires_at: datetime
    seconds_left: int = Field(..., ge=0, description="Сколько секунд осталось до автосброса резерва")


# --- Итоговый ответ корзины для фронтенда ---

class CartOut(BaseModel):
    items: list[CartItemOut] = []
    total_items: int = 0
    total_amount: Decimal = Decimal("0.00")
    reservation_ttl_minutes: int


# --- Ответ на добавление товара (для всплывающего уведомления на фронтенде) ---

class CartItemAddedOut(BaseModel):
    status: str = "reserved"
    artwork_id: int
    expires_at: datetime
    reservation_ttl_minutes: int
    message: str


# --- Внутренний ответ для order-service при оформлении заказа ---

class InternalCartItemOut(BaseModel):
    artwork_id: int
    title: str
    price: Decimal
    expires_at: datetime


class InternalCartOut(BaseModel):
    user_id: str
    items: list[InternalCartItemOut]
    total_amount: Decimal

