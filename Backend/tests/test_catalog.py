from httpx import AsyncClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.geo import estimate_eta_minutes, haversine_km


async def _auth_headers(
    client: AsyncClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: float = 500.0,
) -> dict[str, str]:
    res = await client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_search_restaurants_filters_and_sorting(
    client: AsyncClient, test_db: AsyncDatabase
) -> None:
    headers = await _auth_headers(client, diet="veg", city="Bengaluru", budget=500)

    res = await client.get(
        "/api/restaurants",
        headers=headers,
        params={
            "max_price": 350,
            "min_rating": 4.0,
            "max_eta": 45,
            "only_open": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["city"] == "Bengaluru"
    assert data["total"] > 0

    restaurants = data["restaurants"]
    assert all(r["city"] == "Bengaluru" for r in restaurants)
    assert all(r["is_open"] is True for r in restaurants)
    assert all(r["rating"] >= 4.0 for r in restaurants)
    assert all(r["estimated_eta_mins"] <= 45 for r in restaurants)
    assert all(r["min_dish_price"] <= 350 for r in restaurants)
    assert all(r["matching_dishes_count"] > 0 for r in restaurants)

    sort_keys = [(-r["rating"], r["estimated_eta_mins"]) for r in restaurants]
    assert sort_keys == sorted(sort_keys)

    # Verify cuisine filter & explicit city override
    cuisine_res = await client.get(
        "/api/restaurants",
        headers=headers,
        params={"city": "Mumbai", "cuisine": "South Indian"},
    )
    assert cuisine_res.status_code == 200
    c_data = cuisine_res.json()
    assert c_data["city"] == "Mumbai"
    assert c_data["total"] > 0
    assert all("south indian" in r["cuisine"].lower() for r in c_data["restaurants"])

    # Verify only_open=false includes closed restaurants such as R013
    closed_rest = await test_db["restaurants"].find_one({"is_open": False})
    assert closed_rest is not None
    all_city_res = await client.get(
        "/api/restaurants",
        headers=headers,
        params={"city": closed_rest["city"], "only_open": False, "limit": 100},
    )
    assert all_city_res.status_code == 200
    ids_with_closed = {r["id"] for r in all_city_res.json()["restaurants"]}
    assert closed_rest["_id"] in ids_with_closed


async def test_menu_ids_eta_and_safety_flags(
    client: AsyncClient, test_db: AsyncDatabase
) -> None:
    veg_peanut_headers = await _auth_headers(
        client, diet="veg", allergens=["peanuts"], city="Bengaluru"
    )
    profile = (await client.get("/api/profile", headers=veg_peanut_headers)).json()

    menu_res = await client.get("/api/restaurants/R001/menu", headers=veg_peanut_headers)
    assert menu_res.status_code == 200
    menu = menu_res.json()

    assert menu["restaurant"]["id"] == "R001"
    assert menu["total_dishes"] == 25
    dishes_by_id = {d["id"]: d for d in menu["dishes"]}
    assert "D0001" in dishes_by_id

    # Verify deterministic ETA = prep_minutes + travel_minutes
    rest_doc = await test_db["restaurants"].find_one({"_id": "R001"})
    assert rest_doc is not None
    dist = haversine_km(profile["lat"], profile["lng"], rest_doc["lat"], rest_doc["lng"])
    d0001 = dishes_by_id["D0001"]
    assert d0001["estimated_eta_mins"] == estimate_eta_minutes(d0001["prep_minutes"], dist)

    # D0001: Mysore Masala Dosa (veg, no allergens) -> safe for veg+peanut user
    assert d0001["is_safe_for_user"] is True
    assert d0001["safety_warnings"] == []

    # D0002: Chettinad Chicken (nonveg) -> unsafe for veg user
    assert dishes_by_id["D0002"]["is_safe_for_user"] is False
    assert dishes_by_id["D0002"]["safety_warnings"]

    # D0010: contains peanut -> unsafe for peanut-allergic user
    assert dishes_by_id["D0010"]["is_safe_for_user"] is False
    assert any("peanut" in w.lower() for w in dishes_by_id["D0010"]["safety_warnings"])

    # Jain profile marks non-Jain veg dish D0001 unsafe, Jain veg dish D0005 safe
    jain_headers = await _auth_headers(client, diet="jain", city="Bengaluru")
    jain_menu = (
        await client.get("/api/restaurants/R001/menu", headers=jain_headers)
    ).json()
    jain_by_id = {d["id"]: d for d in jain_menu["dishes"]}
    assert jain_by_id["D0001"]["is_safe_for_user"] is False
    assert jain_by_id["D0005"]["is_safe_for_user"] is True

    # Unknown restaurant -> 404 NOT_FOUND
    missing = await client.get("/api/restaurants/R999/menu", headers=veg_peanut_headers)
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "NOT_FOUND"

    # min_spice filter returns only high-spice safe dishes matching max_price
    spicy_menu = await client.get(
        "/api/restaurants/R001/menu",
        headers=veg_peanut_headers,
        params={"min_spice": 4, "safe_only": True},
    )
    assert spicy_menu.status_code == 200
    spicy_dishes = spicy_menu.json()["dishes"]
    assert len(spicy_dishes) > 0
    assert all(d["spice_level"] >= 4 and d["is_safe_for_user"] for d in spicy_dishes)

    spicy_search = await client.get(
        "/api/restaurants",
        headers=veg_peanut_headers,
        params={"min_spice": 3, "max_price": 270, "max_eta": 30},
    )
    assert spicy_search.status_code == 200
    assert spicy_search.json()["total"] > 0
