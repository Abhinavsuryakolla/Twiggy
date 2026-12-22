from typing import Literal

from pydantic import BaseModel, Field


class AddToCartRequest(BaseModel):
    dish_id: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1, le=20)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=20)


class CartItemResponse(BaseModel):
    dish_id: str
    name: str
    price: float
    quantity: int
    line_total: float
    prep_minutes: int
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[str]


class CartResponse(BaseModel):
    user_id: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    is_restaurant_open: bool | None = None
    items: list[CartItemResponse] = Field(default_factory=list)
    item_count: int = 0
    subtotal: float = 0.0
    delivery_fee: float = 0.0
    total: float = 0.0
    estimated_eta_mins: int | None = None
    requires_high_value_confirmation: bool = False
    within_user_budget: bool = True
