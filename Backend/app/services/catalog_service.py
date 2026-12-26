import re
from collections import defaultdict
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.core.exceptions import NotFoundError
from app.core.geo import estimate_travel_minutes, get_city_coords, haversine_km
from app.core.guardrails import evaluate_dish_safety
from app.schemas.auth import UserProfileResponse, normalize_diet
from app.schemas.catalog import (
    MenuDishItem,
    MenuResponse,
    RestaurantSearchItem,
    RestaurantSearchResponse,
)


def _get_user_attr(user: Any, key: str, default: Any = None) -> Any:
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)


def _extract_user_context(
    user: dict[str, Any] | UserProfileResponse,
) -> tuple[str, float, float, str, list[str]]:
    city = str(_get_user_attr(user, "city", "Bengaluru") or "Bengaluru")
    default_lat, default_lng = get_city_coords(city)
    raw_lat = _get_user_attr(user, "lat", None)
    raw_lng = _get_user_attr(user, "lng", None)
    lat = float(raw_lat) if raw_lat is not None else default_lat
    lng = float(raw_lng) if raw_lng is not None else default_lng
    diet = str(_get_user_attr(user, "diet", "nonveg") or "nonveg")
    allergens = list(_get_user_attr(user, "allergens", []) or [])
    return city, lat, lng, diet, allergens


def _build_restaurant_search_item(
    rest: dict[str, Any],
    distance_km: float,
    estimated_eta_mins: int,
    min_dish_price: float | None,
    matching_dishes_count: int,
) -> RestaurantSearchItem:
    return RestaurantSearchItem(
        id=rest["_id"],
        name=rest["name"],
        city=rest["city"],
        cuisine=rest["cuisine"],
        description=rest["description"],
        lat=rest["lat"],
        lng=rest["lng"],
        rating=rest["rating"],
        open_hours=rest["open_hours"],
        is_open=rest["is_open"],
        price_band=rest["price_band"],
        distance_km=distance_km,
        estimated_eta_mins=estimated_eta_mins,
        min_dish_price=min_dish_price,
        matching_dishes_count=matching_dishes_count,
    )


async def search_restaurants(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    veg_only: bool = False,
    diet: str | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    only_open: bool = True,
    limit: int = 20,
) -> RestaurantSearchResponse:
    """Search restaurants and filter menus using user location, ETA, and dietary safety."""
    user_city, user_lat, user_lng, user_diet, user_allergens = _extract_user_context(user)
    target_city = (city or user_city).strip()

    rest_filter: dict[str, Any] = {
        "city": {"$regex": f"^{re.escape(target_city)}$", "$options": "i"}
    }
    if only_open:
        rest_filter["is_open"] = True
    if min_rating is not None:
        rest_filter["rating"] = {"$gte": min_rating}
    if cuisine and cuisine.strip():
        rest_filter["cuisine"] = {"$regex": re.escape(cuisine.strip()), "$options": "i"}

    restaurants = await db["restaurants"].find(rest_filter).to_list(length=None)
    if not restaurants:
        return RestaurantSearchResponse(city=target_city, total=0, restaurants=[])

    rest_ids = [r["_id"] for r in restaurants]
    all_dishes = (
        await db["dishes"].find({"restaurant_id": {"$in": rest_ids}}).to_list(length=None)
    )
    dishes_by_rest: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for dish in all_dishes:
        dishes_by_rest[dish["restaurant_id"]].append(dish)

    effective_diet = normalize_diet(diet) if diet is not None else user_diet
    safety_user = {"diet": effective_diet, "allergens": user_allergens}

    query_lower = query.strip().lower() if query and query.strip() else None
    has_dish_filters = any(
        [
            max_price is not None,
            veg_only,
            max_eta is not None,
            min_spice is not None,
            max_spice is not None,
            query_lower is not None,
            diet is not None,
        ]
    )

    items: list[RestaurantSearchItem] = []
    for rest in restaurants:
        distance_km = haversine_km(user_lat, user_lng, rest["lat"], rest["lng"])
        travel_mins = estimate_travel_minutes(distance_km)
        rest_dishes = dishes_by_rest.get(rest["_id"], [])

        rest_matches_query = bool(
            query_lower
            and (
                query_lower in rest["name"].lower()
                or query_lower in rest["cuisine"].lower()
            )
        )

        matching_dishes: list[dict[str, Any]] = []
        for dish in rest_dishes:
            if query_lower and not rest_matches_query:
                if query_lower not in dish["name"].lower():
                    continue
            if veg_only and dish.get("veg_type") != "veg":
                continue
            is_safe, _ = evaluate_dish_safety(safety_user, dish)
            if not is_safe:
                continue
            if max_price is not None and dish["price"] > max_price:
                continue
            if min_spice is not None and dish["spice_level"] < min_spice:
                continue
            if max_spice is not None and dish["spice_level"] > max_spice:
                continue
            if max_eta is not None and (dish["prep_minutes"] + travel_mins) > max_eta:
                continue
            matching_dishes.append(dish)

        if has_dish_filters and not matching_dishes:
            continue

        if matching_dishes:
            min_prep = min(d["prep_minutes"] for d in matching_dishes)
            min_dish_price: float | None = float(min(d["price"] for d in matching_dishes))
        else:
            min_prep = min((d["prep_minutes"] for d in rest_dishes), default=0)
            min_dish_price = None

        items.append(
            _build_restaurant_search_item(
                rest=rest,
                distance_km=distance_km,
                estimated_eta_mins=min_prep + travel_mins,
                min_dish_price=min_dish_price,
                matching_dishes_count=len(matching_dishes),
            )
        )

    items.sort(key=lambda r: (-r.rating, r.estimated_eta_mins))
    limited = items[:limit]
    return RestaurantSearchResponse(
        city=target_city,
        total=len(limited),
        restaurants=limited,
    )


async def get_menu(
    db: AsyncDatabase,
    user: dict[str, Any] | UserProfileResponse,
    restaurant_id: str,
    max_price: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    safe_only: bool = False,
) -> MenuResponse:
    """Fetch a restaurant's menu annotated with per-dish ETA and user safety flags."""
    rest = await db["restaurants"].find_one({"_id": restaurant_id})
    if rest is None:
        raise NotFoundError(f"Restaurant '{restaurant_id}' not found.")

    _, user_lat, user_lng, _, _ = _extract_user_context(user)
    distance_km = haversine_km(user_lat, user_lng, rest["lat"], rest["lng"])
    travel_mins = estimate_travel_minutes(distance_km)

    raw_dishes = (
        await db["dishes"].find({"restaurant_id": restaurant_id}).to_list(length=None)
    )

    safe_dishes: list[dict[str, Any]] = []
    menu_items: list[MenuDishItem] = []

    for dish in raw_dishes:
        is_safe, warnings = evaluate_dish_safety(user, dish)
        if is_safe:
            safe_dishes.append(dish)

        if max_price is not None and dish["price"] > max_price:
            continue
        if min_spice is not None and dish["spice_level"] < min_spice:
            continue
        if max_spice is not None and dish["spice_level"] > max_spice:
            continue
        if safe_only and not is_safe:
            continue

        menu_items.append(
            MenuDishItem(
                id=dish["_id"],
                restaurant_id=dish["restaurant_id"],
                name=dish["name"],
                veg_type=dish["veg_type"],
                jain_friendly=dish["jain_friendly"],
                spice_level=dish["spice_level"],
                allergens=dish.get("allergens", []),
                price=dish["price"],
                prep_minutes=dish["prep_minutes"],
                rating=dish["rating"],
                estimated_eta_mins=dish["prep_minutes"] + travel_mins,
                is_safe_for_user=is_safe,
                safety_warnings=warnings,
            )
        )

    menu_items.sort(key=lambda d: (-d.rating, d.id))

    if menu_items:
        min_prep = min(d.prep_minutes for d in menu_items)
    else:
        min_prep = min((d["prep_minutes"] for d in raw_dishes), default=0)

    min_dish_price = (
        float(min(d["price"] for d in safe_dishes)) if safe_dishes else None
    )

    restaurant_summary = _build_restaurant_search_item(
        rest=rest,
        distance_km=distance_km,
        estimated_eta_mins=min_prep + travel_mins,
        min_dish_price=min_dish_price,
        matching_dishes_count=len(safe_dishes),
    )

    return MenuResponse(
        restaurant=restaurant_summary,
        total_dishes=len(menu_items),
        dishes=menu_items,
    )
