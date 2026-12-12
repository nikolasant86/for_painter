from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, Field


class CartItemIn(BaseModel):
    artwork_id: str | int
    title: str
    price: Decimal = Field(..., ge=0)


class OrderCreateIn(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=255)
    customer_contact: str = Field(..., min_length=1, max_length=255)
    delivery_address: str | None = Field(None, max_length=500)
    comment: str | None = Field(None, max_length=1000)
    # Опционально: если не передано, состав заказа берется из cart-service
    items: list[CartItemIn] | None = None


class OrderOut(BaseModel):
    order_id: int
    status: str
    total_amount: Decimal
    payment_url: str | None = None
    artwork_ids: list[str]
    created_at: datetime | None = None

class OrderItemDetailOut(BaseModel):
    artwork_id: str
    title: str
    price: Decimal


class OrderDetailOut(BaseModel):
    order_id: int
    status: str
    total_amount: Decimal
    customer_name: str
    customer_contact: str
    delivery_address: str | None = None
    comment: str | None = None
    user_id: str | None = None
    session_id: str | None = None
    items: list[OrderItemDetailOut]
    created_at: datetime | None = None
