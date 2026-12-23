import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.core.exceptions import (
    ConfirmationError,
    ConflictError,
    HighValueConfirmationRequiredError,
    NotFoundError,
    ValidationDomainError,
)
from app.core.geo import estimate_eta_minutes, haversine_km
from app.core.guardrails import (
    HIGH_VALUE_THRESHOLD,
    enforce_dish_safety,
    enforce_restaurant_open,
    requires_high_value_confirmation,
)
from app.schemas.auth import UserProfileResponse
from app.schemas.cart import CartItemResponse
from app.schemas.order import (
    OrderListResponse,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatus,
    StatusHistoryEntry,
)
from app.services.cart_service import (
    DELIVERY_FEE,
    _get_user_id,
    _get_user_location_and_budget,
)

CONFIRMATION_TTL_MINUTES = 10
SIMULATOR_STAGES: list[tuple[int, OrderStatus]] = [
    (0, "PLACED"),
    (15, "ACCEPTED"),
    (45, "PREPARING"),
    (90, "OUT_FOR_DELIVERY"),
    (150, "DELIVERED"),
]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_cart_hash(restaurant_id: str, items: list[dict[str, Any]]) -> str:
    """Compute a canonical SHA-256 digest of restaurant_id and sorted item tuples."""
    canonical = {
        "restaurant_id": restaurant_id,
        "items": sorted(
            (
                str(item["dish_id"]),
                int(item["quantity"]),
                round(float(item["price"]), 2),
            )
            for item in items
        ),
    }
    encoded = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


async def _load_and_hydrate_cart(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
) -> tuple[dict[str, Any], list[CartItemResponse], list[dict[str, Any]], float, float, float, int, str] | None:
    """Fetch cart, live restaurant, and live dishes; returns None if cart is empty."""
    user_id = _get_user_id(user)
    cart_doc = await db["carts"].find_one({"_id": user_id})
    raw_items = list((cart_doc or {}).get("items", []))
    if not raw_items:
        return None

    restaurant_id = cart_doc["restaurant_id"]
    restaurant = await db["restaurants"].find_one({"_id": restaurant_id})
    if restaurant is None:
        raise NotFoundError(f"Restaurant '{restaurant_id}' not found.")

    dish_ids = [entry["dish_id"] for entry in raw_items]
    dish_docs = await db["dishes"].find({"_id": {"$in": dish_ids}}).to_list(length=None)
    dish_map = {d["_id"]: d for d in dish_docs}

    items: list[CartItemResponse] = []
    ordered_dishes: list[dict[str, Any]] = []
    for entry in raw_items:
        dish = dish_map.get(entry["dish_id"])
        if dish is None:
            raise NotFoundError(f"Dish '{entry['dish_id']}' no longer exists.")
        ordered_dishes.append(dish)
        quantity = int(entry["quantity"])
        price = float(dish["price"])
        items.append(
            CartItemResponse(
                dish_id=dish["_id"],
                name=dish["name"],
                price=price,
                quantity=quantity,
                line_total=round(price * quantity, 2),
                prep_minutes=int(dish["prep_minutes"]),
                veg_type=dish["veg_type"],
                jain_friendly=bool(dish["jain_friendly"]),
                allergens=list(dish.get("allergens", [])),
            )
        )

    subtotal = round(sum(item.line_total for item in items), 2)
    delivery_fee = DELIVERY_FEE
    total = round(subtotal + delivery_fee, 2)

    user_lat, user_lng, _ = _get_user_location_and_budget(user)
    distance_km = haversine_km(
        user_lat, user_lng, restaurant["lat"], restaurant["lng"]
    )
    max_prep = max(item.prep_minutes for item in items)
    estimated_eta_mins = estimate_eta_minutes(max_prep, distance_km)

    cart_hash = compute_cart_hash(
        restaurant["_id"], [item.model_dump() for item in items]
    )
    return (
        restaurant,
        items,
        ordered_dishes,
        subtotal,
        delivery_fee,
        total,
        estimated_eta_mins,
        cart_hash,
    )


def _enforce_cart_guardrails(
    user: dict[str, Any] | UserProfileResponse,
    restaurant: dict[str, Any],
    dishes: list[dict[str, Any]],
) -> None:
    enforce_restaurant_open(restaurant)
    for dish in dishes:
        enforce_dish_safety(user, dish)


def _doc_to_order_response(doc: dict[str, Any]) -> OrderResponse:
    return OrderResponse(
        id=doc["_id"],
        user_id=doc["user_id"],
        restaurant_id=doc["restaurant_id"],
        restaurant_name=doc["restaurant_name"],
        items=[CartItemResponse.model_validate(i) for i in doc["items"]],
        subtotal=float(doc["subtotal"]),
        delivery_fee=float(doc["delivery_fee"]),
        total=float(doc["total"]),
        estimated_eta_mins=int(doc["estimated_eta_mins"]),
        status=doc["status"],
        status_history=[
            StatusHistoryEntry(status=entry["status"], at=_ensure_utc(entry["at"]))
            for entry in doc.get("status_history", [])
        ],
        placed_at=_ensure_utc(doc["placed_at"]),
    )


async def _sync_order_status(
    db: AsyncDatabase, order_doc: dict[str, Any]
) -> dict[str, Any]:
    """Advance order status deterministically based on elapsed seconds since placed_at."""
    if order_doc["status"] in ("DELIVERED", "CANCELLED"):
        return order_doc

    placed_at = _ensure_utc(order_doc["placed_at"])
    elapsed = (datetime.now(timezone.utc) - placed_at).total_seconds()

    existing_history = list(order_doc.get("status_history", []))
    seen_statuses = {entry["status"] for entry in existing_history}
    new_entries: list[dict[str, Any]] = []
    latest_status: OrderStatus = order_doc["status"]

    for threshold_secs, stage_status in SIMULATOR_STAGES:
        if elapsed >= threshold_secs:
            latest_status = stage_status
            if stage_status not in seen_statuses:
                seen_statuses.add(stage_status)
                new_entries.append(
                    {
                        "status": stage_status,
                        "at": placed_at + timedelta(seconds=threshold_secs),
                    }
                )

    if new_entries or latest_status != order_doc["status"]:
        updated_history = existing_history + new_entries
        await db["orders"].update_one(
            {"_id": order_doc["_id"]},
            {"$set": {"status": latest_status, "status_history": updated_history}},
        )
        return {
            **order_doc,
            "status": latest_status,
            "status_history": updated_history,
        }

    return order_doc


async def preview_order(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
) -> OrderPreviewResponse:
    """Validate cart & guardrails and issue a single-use 10-minute confirmation token."""
    hydrated = await _load_and_hydrate_cart(db, user)
    if hydrated is None:
        raise ValidationDomainError(
            "Cannot preview an empty cart.", error_code="EMPTY_CART"
        )

    (
        restaurant,
        items,
        ordered_dishes,
        subtotal,
        delivery_fee,
        total,
        estimated_eta_mins,
        cart_hash,
    ) = hydrated

    _enforce_cart_guardrails(user, restaurant, ordered_dishes)

    user_id = _get_user_id(user)
    _, _, user_budget = _get_user_location_and_budget(user)
    high_value = requires_high_value_confirmation(total)

    warnings: list[str] = []
    if high_value:
        warnings.append(
            f"Order total ₹{total:.2f} exceeds ₹{HIGH_VALUE_THRESHOLD:.0f}; "
            "explicit high-value confirmation (confirm_high_value=true) is required."
        )
    if total > user_budget:
        warnings.append(
            f"Order total ₹{total:.2f} exceeds your budget of ₹{user_budget:.2f}."
        )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=CONFIRMATION_TTL_MINUTES)
    confirmation_id = f"conf_{uuid4().hex[:16]}"

    conf_doc = {
        "_id": confirmation_id,
        "user_id": user_id,
        "restaurant_id": restaurant["_id"],
        "restaurant_name": restaurant["name"],
        "cart_hash": cart_hash,
        "items_snapshot": [item.model_dump() for item in items],
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "estimated_eta_mins": estimated_eta_mins,
        "requires_high_value_confirmation": high_value,
        "used": False,
        "created_at": now,
        "expires_at": expires_at,
    }
    await db["order_confirmations"].insert_one(conf_doc)

    return OrderPreviewResponse(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        restaurant_id=restaurant["_id"],
        restaurant_name=restaurant["name"],
        items=items,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=total,
        estimated_eta_mins=estimated_eta_mins,
        requires_high_value_confirmation=high_value,
        warnings=warnings,
    )


async def place_order(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> OrderResponse:
    """Validate confirmation token, cart hash, and guardrails, then place order."""
    user_id = _get_user_id(user)
    conf = await db["order_confirmations"].find_one(
        {"_id": confirmation_id, "user_id": user_id}
    )
    if conf is None:
        raise ConfirmationError(
            "Invalid or unknown confirmation_id.",
            error_code="INVALID_CONFIRMATION_ID",
        )
    if conf.get("used", False):
        raise ConfirmationError(
            "This confirmation_id has already been used.",
            error_code="CONFIRMATION_ALREADY_USED",
        )

    now = datetime.now(timezone.utc)
    if now > _ensure_utc(conf["expires_at"]):
        raise ConfirmationError(
            "This confirmation_id has expired. Please preview your order again.",
            error_code="CONFIRMATION_EXPIRED",
        )

    hydrated = await _load_and_hydrate_cart(db, user)
    if hydrated is None:
        raise ConfirmationError(
            "Cart is empty or was modified after preview. Please preview again.",
            error_code="CART_MODIFIED_AFTER_PREVIEW",
        )

    (
        restaurant,
        items,
        ordered_dishes,
        subtotal,
        delivery_fee,
        total,
        estimated_eta_mins,
        cart_hash,
    ) = hydrated

    if cart_hash != conf["cart_hash"]:
        raise ConfirmationError(
            "Cart contents or prices changed after preview. Please preview again.",
            error_code="CART_MODIFIED_AFTER_PREVIEW",
        )

    _enforce_cart_guardrails(user, restaurant, ordered_dishes)

    if requires_high_value_confirmation(total) and not confirm_high_value:
        raise HighValueConfirmationRequiredError(
            (
                f"Order total ₹{total:.2f} exceeds ₹{HIGH_VALUE_THRESHOLD:.0f}. "
                "Ask the user to explicitly confirm this high-value order and retry "
                "with confirm_high_value=true."
            ),
            details={
                "confirmation_id": confirmation_id,
                "total": total,
                "threshold": HIGH_VALUE_THRESHOLD,
            },
        )

    claimed = await db["order_confirmations"].find_one_and_update(
        {"_id": confirmation_id, "user_id": user_id, "used": False},
        {"$set": {"used": True, "used_at": now}},
    )
    if claimed is None:
        raise ConfirmationError(
            "This confirmation_id has already been used.",
            error_code="CONFIRMATION_ALREADY_USED",
        )

    order_id = f"ORD_{uuid4().hex[:12]}"
    order_doc = {
        "_id": order_id,
        "user_id": user_id,
        "restaurant_id": restaurant["_id"],
        "restaurant_name": restaurant["name"],
        "items": [item.model_dump() for item in items],
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "estimated_eta_mins": estimated_eta_mins,
        "status": "PLACED",
        "status_history": [{"status": "PLACED", "at": now}],
        "placed_at": now,
    }
    await db["orders"].insert_one(order_doc)
    await db["carts"].delete_one({"_id": user_id})

    return _doc_to_order_response(order_doc)


async def track_order(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    order_id: str,
) -> OrderResponse:
    """Fetch a user-owned order and sync its timestamp-driven simulator status."""
    user_id = _get_user_id(user)
    order_doc = await db["orders"].find_one({"_id": order_id, "user_id": user_id})
    if order_doc is None:
        raise NotFoundError(f"Order '{order_id}' not found.")

    synced = await _sync_order_status(db, order_doc)
    return _doc_to_order_response(synced)


async def list_orders(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    limit: int = 20,
) -> OrderListResponse:
    """List user orders newest-first with active statuses synced."""
    user_id = _get_user_id(user)
    docs = (
        await db["orders"]
        .find({"user_id": user_id})
        .sort("placed_at", DESCENDING)
        .limit(limit)
        .to_list(length=None)
    )
    orders: list[OrderResponse] = []
    for doc in docs:
        synced = await _sync_order_status(db, doc)
        orders.append(_doc_to_order_response(synced))
    return OrderListResponse(total=len(orders), orders=orders)


async def cancel_order(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    order_id: str,
) -> OrderResponse:
    """Cancel an order if its true synced status is PLACED or ACCEPTED."""
    user_id = _get_user_id(user)
    order_doc = await db["orders"].find_one({"_id": order_id, "user_id": user_id})
    if order_doc is None:
        raise NotFoundError(f"Order '{order_id}' not found.")

    synced = await _sync_order_status(db, order_doc)
    current_status = synced["status"]
    if current_status not in ("PLACED", "ACCEPTED"):
        raise ConflictError(
            f"Order '{order_id}' cannot be cancelled because its status is '{current_status}'.",
            error_code="ORDER_CANNOT_BE_CANCELLED",
            details={"order_id": order_id, "status": current_status},
        )

    now = datetime.now(timezone.utc)
    updated_history = list(synced.get("status_history", [])) + [
        {"status": "CANCELLED", "at": now}
    ]
    await db["orders"].update_one(
        {"_id": order_id, "user_id": user_id},
        {"$set": {"status": "CANCELLED", "status_history": updated_history}},
    )
    synced = {
        **synced,
        "status": "CANCELLED",
        "status_history": updated_history,
    }
    return _doc_to_order_response(synced)
