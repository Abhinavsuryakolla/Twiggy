from datetime import datetime, timezone
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.core.exceptions import ConflictError, NotFoundError
from app.core.geo import estimate_eta_minutes, get_city_coords, haversine_km
from app.core.guardrails import (
    enforce_dish_safety,
    enforce_restaurant_open,
    requires_high_value_confirmation,
)
from app.schemas.auth import UserProfileResponse
from app.schemas.cart import CartItemResponse, CartResponse

DELIVERY_FEE = 30.0
MAX_ITEM_QUANTITY = 20


def _get_user_field(user: Any, key: str, default: Any = None) -> Any:
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)


def _get_user_id(user: dict[str, Any] | UserProfileResponse) -> str:
    if isinstance(user, dict):
        uid = user.get("_id") or user.get("id")
        if not uid:
            raise ValueError("User document must contain '_id' or 'id'.")
        return str(uid)
    return str(user.id)


def _get_user_location_and_budget(
    user: dict[str, Any] | UserProfileResponse,
) -> tuple[float, float, float]:
    city = str(_get_user_field(user, "city", "Bengaluru") or "Bengaluru")
    default_lat, default_lng = get_city_coords(city)
    raw_lat = _get_user_field(user, "lat", None)
    raw_lng = _get_user_field(user, "lng", None)
    lat = float(raw_lat) if raw_lat is not None else default_lat
    lng = float(raw_lng) if raw_lng is not None else default_lng
    budget = float(_get_user_field(user, "budget", 500.0) or 500.0)
    return lat, lng, budget


async def _build_cart_response(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    cart_doc: dict[str, Any] | None,
) -> CartResponse:
    """Hydrate live restaurant/dish data and compute server-side totals & ETA."""
    user_id = _get_user_id(user)
    user_lat, user_lng, user_budget = _get_user_location_and_budget(user)

    raw_items = (cart_doc or {}).get("items", [])
    if not raw_items:
        return CartResponse(
            user_id=user_id,
            within_user_budget=(0.0 <= user_budget),
        )

    restaurant_id = cart_doc.get("restaurant_id") if cart_doc else None
    restaurant = (
        await db["restaurants"].find_one({"_id": restaurant_id})
        if restaurant_id
        else None
    )

    dish_ids = [entry["dish_id"] for entry in raw_items]
    dish_docs = await db["dishes"].find({"_id": {"$in": dish_ids}}).to_list(length=None)
    dish_map = {d["_id"]: d for d in dish_docs}

    items: list[CartItemResponse] = []
    for entry in raw_items:
        dish = dish_map.get(entry["dish_id"])
        if dish is None:
            continue
        quantity = int(entry["quantity"])
        price = float(dish["price"])
        line_total = round(price * quantity, 2)
        items.append(
            CartItemResponse(
                dish_id=dish["_id"],
                name=dish["name"],
                price=price,
                quantity=quantity,
                line_total=line_total,
                prep_minutes=int(dish["prep_minutes"]),
                veg_type=dish["veg_type"],
                jain_friendly=bool(dish["jain_friendly"]),
                allergens=list(dish.get("allergens", [])),
            )
        )

    if not items:
        return CartResponse(
            user_id=user_id,
            within_user_budget=(0.0 <= user_budget),
        )

    item_count = sum(item.quantity for item in items)
    subtotal = round(sum(item.line_total for item in items), 2)
    delivery_fee = DELIVERY_FEE
    total = round(subtotal + delivery_fee, 2)

    estimated_eta_mins: int | None = None
    if restaurant is not None:
        distance_km = haversine_km(
            user_lat, user_lng, restaurant["lat"], restaurant["lng"]
        )
        max_prep = max(item.prep_minutes for item in items)
        estimated_eta_mins = estimate_eta_minutes(max_prep, distance_km)

    return CartResponse(
        user_id=user_id,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant["name"] if restaurant else None,
        is_restaurant_open=bool(restaurant["is_open"]) if restaurant else None,
        items=items,
        item_count=item_count,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=total,
        estimated_eta_mins=estimated_eta_mins,
        requires_high_value_confirmation=requires_high_value_confirmation(total),
        within_user_budget=(total <= user_budget),
    )


async def _save_cart(
    db: AsyncDatabase,
    user_id: str,
    restaurant_id: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    cart_doc = {
        "_id": user_id,
        "user_id": user_id,
        "restaurant_id": restaurant_id,
        "items": items,
        "updated_at": datetime.now(timezone.utc),
    }
    await db["carts"].replace_one({"_id": user_id}, cart_doc, upsert=True)
    return cart_doc


async def get_cart(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
) -> CartResponse:
    """Fetch the authenticated user's cart."""
    user_id = _get_user_id(user)
    cart_doc = await db["carts"].find_one({"_id": user_id})
    return await _build_cart_response(db, user, cart_doc)


async def add_item(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> CartResponse:
    """Validate guardrails and add/increment a dish in the user's cart."""
    dish = await db["dishes"].find_one({"_id": dish_id})
    if dish is None:
        raise NotFoundError(f"Dish '{dish_id}' not found.")

    restaurant = await db["restaurants"].find_one({"_id": dish["restaurant_id"]})
    if restaurant is None:
        raise NotFoundError(f"Restaurant '{dish['restaurant_id']}' not found.")

    enforce_restaurant_open(restaurant)
    enforce_dish_safety(user, dish)

    user_id = _get_user_id(user)
    existing_cart = await db["carts"].find_one({"_id": user_id})
    existing_items = list((existing_cart or {}).get("items", []))
    existing_rest_id = (existing_cart or {}).get("restaurant_id")

    if existing_items and existing_rest_id != restaurant["_id"]:
        if not replace_cart:
            current_rest = await db["restaurants"].find_one(
                {"_id": existing_rest_id}, {"name": 1}
            )
            current_name = current_rest["name"] if current_rest else existing_rest_id
            raise ConflictError(
                (
                    f"Cart already contains items from '{current_name}' ({existing_rest_id}). "
                    "Clear your cart or pass replace_cart=True to switch restaurants."
                ),
                error_code="DIFFERENT_RESTAURANT",
                details={
                    "current_restaurant_id": existing_rest_id,
                    "current_restaurant_name": current_name,
                    "new_restaurant_id": restaurant["_id"],
                    "new_restaurant_name": restaurant["name"],
                },
            )
        new_items = [
            {"dish_id": dish_id, "quantity": min(quantity, MAX_ITEM_QUANTITY)}
        ]
    else:
        new_items = [dict(entry) for entry in existing_items]
        found = False
        for entry in new_items:
            if entry["dish_id"] == dish_id:
                entry["quantity"] = min(
                    int(entry["quantity"]) + quantity, MAX_ITEM_QUANTITY
                )
                found = True
                break
        if not found:
            new_items.append(
                {"dish_id": dish_id, "quantity": min(quantity, MAX_ITEM_QUANTITY)}
            )

    cart_doc = await _save_cart(db, user_id, restaurant["_id"], new_items)
    return await _build_cart_response(db, user, cart_doc)


async def update_item(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    dish_id: str,
    quantity: int,
) -> CartResponse:
    """Update item quantity (or remove when quantity == 0) with live guardrail checks."""
    user_id = _get_user_id(user)
    cart_doc = await db["carts"].find_one({"_id": user_id})
    existing_items = list((cart_doc or {}).get("items", []))
    if not existing_items or not any(i["dish_id"] == dish_id for i in existing_items):
        raise NotFoundError(f"Dish '{dish_id}' is not in your cart.")

    if quantity == 0:
        return await remove_item(db, user, dish_id)

    dish = await db["dishes"].find_one({"_id": dish_id})
    if dish is None:
        raise NotFoundError(f"Dish '{dish_id}' not found.")

    restaurant = await db["restaurants"].find_one({"_id": dish["restaurant_id"]})
    if restaurant is None:
        raise NotFoundError(f"Restaurant '{dish['restaurant_id']}' not found.")

    enforce_restaurant_open(restaurant)
    enforce_dish_safety(user, dish)

    updated_items = [dict(entry) for entry in existing_items]
    for entry in updated_items:
        if entry["dish_id"] == dish_id:
            entry["quantity"] = min(quantity, MAX_ITEM_QUANTITY)
            break

    saved_doc = await _save_cart(db, user_id, restaurant["_id"], updated_items)
    return await _build_cart_response(db, user, saved_doc)


async def remove_item(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    dish_id: str,
) -> CartResponse:
    """Remove a dish from the user's cart; delete cart if empty."""
    user_id = _get_user_id(user)
    cart_doc = await db["carts"].find_one({"_id": user_id})
    existing_items = list((cart_doc or {}).get("items", []))
    if not existing_items or not any(i["dish_id"] == dish_id for i in existing_items):
        raise NotFoundError(f"Dish '{dish_id}' is not in your cart.")

    remaining = [dict(i) for i in existing_items if i["dish_id"] != dish_id]
    if not remaining:
        await db["carts"].delete_one({"_id": user_id})
        return await _build_cart_response(db, user, None)

    saved_doc = await _save_cart(db, user_id, cart_doc["restaurant_id"], remaining)
    return await _build_cart_response(db, user, saved_doc)


async def clear_cart(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
) -> CartResponse:
    """Delete the user's cart and return an empty CartResponse."""
    user_id = _get_user_id(user)
    await db["carts"].delete_one({"_id": user_id})
    return await _build_cart_response(db, user, None)
