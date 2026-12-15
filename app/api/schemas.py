"""Request bodies for the REST API (validated by Pydantic)."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

CLIENT_ID = r"^[A-Za-z0-9_-]{4,32}$"


class PublishRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=10, examples=["AAPL"])
    price: float = Field(gt=0, lt=1_000_000, examples=[201.5])


class FeedControl(BaseModel):
    running: Optional[bool] = None
    interval: Optional[float] = Field(default=None, ge=0.5, le=10)


class AlertRequest(BaseModel):
    client_id: str = Field(pattern=CLIENT_ID)
    symbol: str = Field(min_length=1, max_length=10)
    direction: Literal["above", "below"]
    threshold: float = Field(gt=0, lt=1_000_000)
