from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field


class PaymentCreateIn(BaseModel):
    order_id: int = Field(..., gt=0)
    amount: Decimal = Field(..., gt=0)
    currency: str | None = Field(default=None, max_length=10)
    user_email: str | None = Field(default=None, max_length=255)
    artwork_ids: list[str | int] = Field(default_factory=list)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payment_id: str
    order_id: int
    amount: Decimal
    currency: str
    status: str
    provider: str
    payment_url: str | None = None
    created_at: datetime
