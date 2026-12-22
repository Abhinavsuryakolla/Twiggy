from typing import Any

from app.core.exceptions import (
    AllergenViolationError,
    DietViolationError,
    RestaurantClosedError,
)

HIGH_VALUE_THRESHOLD = 2000.0

_ALLERGEN_ALIASES: dict[str, str] = {
    "peanuts": "peanut",
    "eggs": "egg",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree-nut": "tree_nut",
    "tree-nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
}


def _get_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def normalize_allergen(value: str) -> str:
    """Normalize a single allergen label to its canonical lowercase singular form."""
    cleaned = str(value).strip().lower()
    return _ALLERGEN_ALIASES.get(cleaned, cleaned)


def _iter_allergen_items(values: Any) -> list[str]:
    if values is None or values == "":
        return []
    if isinstance(values, str):
        raw_items: Any = values.split(";") if ";" in values else values.split(",")
    elif isinstance(values, (list, tuple, set)):
        raw_items = values
    else:
        return []

    out: list[str] = []
    for item in raw_items:
        normalized = normalize_allergen(item)
        if normalized:
            out.append(normalized)
    return out


def normalize_allergens(values: Any) -> set[str]:
    """Normalize allergen collection into a deduplicated set of canonical strings."""
    return set(_iter_allergen_items(values))


def normalize_allergen_list(values: Any) -> list[str]:
    """Normalize allergen collection into an order-preserving deduplicated list."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in _iter_allergen_items(values):
        if item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


def evaluate_dish_safety(user: Any, dish: dict[str, Any]) -> tuple[bool, list[str]]:
    """Evaluate whether a dish satisfies a user's allergen and dietary constraints."""
    warnings: list[str] = []

    user_allergens = normalize_allergens(_get_attr_or_key(user, "allergens", []))
    dish_allergens = normalize_allergens(dish.get("allergens", []))
    overlap = sorted(user_allergens & dish_allergens)
    if overlap:
        warnings.append(f"Contains allergen(s): {', '.join(overlap)}")

    user_diet = str(_get_attr_or_key(user, "diet", "nonveg")).strip().lower()
    veg_type = str(dish.get("veg_type", "")).strip().lower()
    jain_friendly = bool(dish.get("jain_friendly", False))

    if user_diet == "jain":
        if veg_type != "veg" or not jain_friendly:
            warnings.append("Not Jain-friendly")
    elif user_diet == "veg":
        if veg_type != "veg":
            warnings.append(f"Not vegetarian (contains {veg_type})")
    elif user_diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            warnings.append(f"Not eggetarian (contains {veg_type})")

    return len(warnings) == 0, warnings


def enforce_restaurant_open(restaurant: dict[str, Any]) -> None:
    """Raise RestaurantClosedError if the target restaurant is closed."""
    if not restaurant.get("is_open", False):
        rest_id = restaurant.get("_id") or restaurant.get("id")
        rest_name = restaurant.get("name", rest_id or "")
        raise RestaurantClosedError(
            f"Restaurant '{rest_name}' ({rest_id}) is currently closed.",
            details={
                "restaurant_id": rest_id,
                "restaurant_name": rest_name,
                "is_open": False,
            },
        )


def enforce_dish_safety(user: Any, dish: dict[str, Any]) -> None:
    """Hard-block dishes that violate the user's allergen or diet restrictions."""
    is_safe, warnings = evaluate_dish_safety(user, dish)
    if is_safe:
        return

    user_allergens = normalize_allergens(_get_attr_or_key(user, "allergens", []))
    dish_allergens = normalize_allergens(dish.get("allergens", []))
    overlap = sorted(user_allergens & dish_allergens)
    dish_id = dish.get("_id") or dish.get("id")
    dish_name = dish.get("name", "")

    if overlap:
        raise AllergenViolationError(
            f"Dish {dish_id} ({dish_name}) contains restricted allergen(s): {', '.join(overlap)}.",
            details={
                "dish_id": dish_id,
                "dish_name": dish_name,
                "matched_allergens": overlap,
                "warnings": warnings,
            },
        )

    user_diet = str(_get_attr_or_key(user, "diet", "nonveg")).strip().lower()
    veg_type = str(dish.get("veg_type", "")).strip().lower()
    jain_friendly = bool(dish.get("jain_friendly", False))
    reason = "; ".join(warnings) if warnings else f"Incompatible with {user_diet} diet"
    raise DietViolationError(
        f"Dish {dish_id} ({dish_name}) violates your '{user_diet}' diet: {reason}.",
        details={
            "dish_id": dish_id,
            "dish_name": dish_name,
            "user_diet": user_diet,
            "dish_veg_type": veg_type,
            "jain_friendly": jain_friendly,
            "warnings": warnings,
        },
    )


def requires_high_value_confirmation(total: float) -> bool:
    """Return True when order total exceeds the high-value confirmation threshold."""
    return total > HIGH_VALUE_THRESHOLD
