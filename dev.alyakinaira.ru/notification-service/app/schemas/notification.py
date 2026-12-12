from datetime import datetime
from pydantic import BaseModel


class NotificationLogOut(BaseModel):
    id: int
    idempotency_key: str
    event_type: str
    recipient: str
    subject: str
    status: str
    error_message: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
