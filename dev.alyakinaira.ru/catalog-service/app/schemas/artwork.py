from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ArtworkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    author: str
    material: str | None = None
    size: str | None = None
    price: int
    image_url: str
    is_available: bool
    status: str
    reserved_until: datetime | None = None


class CatalogListResponse(BaseModel):
    status: str = "success"
    items: list[ArtworkRead]


class ArtworkViewResponse(BaseModel):
    status: str = "recorded"
    artwork_id: int

