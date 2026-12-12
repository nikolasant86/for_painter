import uuid
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, field_validator


# --- Исходящие события от cart-service (в топик cart_events) ---

class ArtworkReservedEvent(BaseModel):
    event: Literal["artwork_reserved"] = "artwork_reserved"
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    artwork_ids: list[int]
    reserved_until: str
    owner_type: Literal["user", "guest"]
    owner_id: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ArtworkReleasedEvent(BaseModel):
    event: Literal["artwork_released"] = "artwork_released"
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    artwork_ids: list[int]
    reason: Literal["manual", "expired"]
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# --- Входящие события в cart-service (из order_events и catalog_events) ---

class OrderCreatedEvent(BaseModel):
    event: Literal["order_created"]
    order_id: int
    user_id: str | None = None
    artwork_ids: list[int] = []

    @field_validator("artwork_ids", mode="before")
    @classmethod
    def parse_artwork_ids(cls, raw_ids: list) -> list[int]:
        """
        Приводит ID картин к int, так как order-service может прислать их строками ["1", "2"].
        """
        result: list[int] = []
        for item in raw_ids or []:
            try:
                result.append(int(item))
            except (ValueError, TypeError):
                continue
        return result


class ArtworkForceUnlistedEvent(BaseModel):
    event: Literal["artwork_force_unlisted"]
    artwork_ids: list[int] = []

    @field_validator("artwork_ids", mode="before")
    @classmethod
    def parse_artwork_ids(cls, raw_ids: list) -> list[int]:
        result: list[int] = []
        for item in raw_ids or []:
            try:
                result.append(int(item))
            except (ValueError, TypeError):
                continue
        return result

