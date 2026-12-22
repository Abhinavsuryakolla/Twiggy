from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_ALLERGEN_ALIASES: dict[str, str] = {
    "peanuts": "peanut",
    "eggs": "egg",
    "tree_nuts": "tree_nut",
    "tree nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree-nut": "tree_nut",
    "tree-nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
}


def normalize_allergens(value: Any) -> list[str]:
    """Normalize allergen labels to canonical lowercase, stripped, deduplicated strings."""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        items: Any = value.split(";") if ";" in value else value.split(",")
    elif isinstance(value, (list, tuple, set)):
        items = value
    else:
        return value

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = item if isinstance(item, str) else str(item)
        normalized = text.strip().lower()
        normalized = _ALLERGEN_ALIASES.get(normalized, normalized)
        if normalized and normalized not in seen:
            seen.add(normalized)
            cleaned.append(normalized)
    return cleaned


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
        return normalize_allergens(value)
