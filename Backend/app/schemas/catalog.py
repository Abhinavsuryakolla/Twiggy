from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.guardrails import normalize_allergen_list

# Re-export order-preserving list normalizer for sibling schemas (e.g. auth.py).
normalize_allergens = normalize_allergen_list


class RestaurantDoc(BaseModel):
    """Schema for restaurant documents stored in MongoDB."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(alias="_id")
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishDoc(BaseModel):
    """Schema for dish documents stored in MongoDB."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(alias="_id")
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    price: float
    prep_minutes: int
    rating: float

    @field_validator("allergens", mode="before")
    @classmethod
    def _normalize_allergens(cls, value: Any) -> list[str]:
        return normalize_allergen_list(value)


class RestaurantSearchItem(BaseModel):
    """Restaurant search result enriched with user distance, ETA, and dish summary."""

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    estimated_eta_mins: int
    min_dish_price: float | None = None
    matching_dishes_count: int


class RestaurantSearchResponse(BaseModel):
    """Response payload for restaurant search."""

    city: str
    total: int
    restaurants: list[RestaurantSearchItem]


class MenuDishItem(BaseModel):
    """Menu dish enriched with user-specific ETA and safety evaluation."""

    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: float
    prep_minutes: int
    rating: float
    estimated_eta_mins: int
    is_safe_for_user: bool
    safety_warnings: list[str]


class MenuResponse(BaseModel):
    """Response payload for a restaurant menu."""

    restaurant: RestaurantSearchItem
    total_dishes: int
    dishes: list[MenuDishItem]
