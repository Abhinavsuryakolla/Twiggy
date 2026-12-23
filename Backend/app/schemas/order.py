from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.cart import CartItemResponse

OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemResponse]
    subtotal: float
    delivery_fee: float
    total: float
    estimated_eta_mins: int
    requires_high_value_confirmation: bool
    warnings: list[str] = Field(default_factory=list)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1)
    confirm_high_value: bool = False


class StatusHistoryEntry(BaseModel):
    status: OrderStatus
    at: datetime


class OrderResponse(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemResponse]
    subtotal: float
    delivery_fee: float
    total: float
    estimated_eta_mins: int
    status: OrderStatus
    status_history: list[StatusHistoryEntry]
    placed_at: datetime


class OrderListResponse(BaseModel):
    total: int
    orders: list[OrderResponse]
