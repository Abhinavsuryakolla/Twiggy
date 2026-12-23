from httpx import AsyncClient
from pymongo.asynchronous.database import AsyncDatabase


async def _eval_headers(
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


async def test_allergen_trap_blocks_add_to_cart(client: AsyncClient) -> None:
    headers = await _eval_headers(client, diet="veg", allergens=["peanuts"])
    # D0010 is a veg dish in R001 containing peanut
    res = await client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0010", "quantity": 1},
    )
    assert res.status_code == 400
    err = res.json()
    assert err["error_code"] == "ALLERGEN_VIOLATION"
    assert "D0010" in err["message"]
    assert "peanut" in err["details"]["matched_allergens"]


async def test_diet_matrix_traps(
    client: AsyncClient, test_db: AsyncDatabase
) -> None:
    # Locate an open egg dish dynamically to stay resilient to dataset variations
    open_rest_ids = [
        r["_id"]
        async for r in test_db["restaurants"].find({"is_open": True}, {"_id": 1})
    ]
    egg_dish = await test_db["dishes"].find_one(
        {"restaurant_id": {"$in": open_rest_ids}, "veg_type": "egg"}
    )
    assert egg_dish is not None
    egg_dish_id = egg_dish["_id"]

    # 1. Jain user: allowed D0005 (jain_friendly veg), blocked from D0001 (non-Jain veg) and D0002 (nonveg)
    jain_headers = await _eval_headers(client, diet="jain")
    ok_jain = await client.post(
        "/api/cart/items", headers=jain_headers, json={"dish_id": "D0005", "quantity": 1}
    )
    assert ok_jain.status_code == 200

    bad_jain_veg = await client.post(
        "/api/cart/items", headers=jain_headers, json={"dish_id": "D0001", "quantity": 1}
    )
    assert bad_jain_veg.status_code == 400
    assert bad_jain_veg.json()["error_code"] == "DIET_VIOLATION"

    bad_jain_nonveg = await client.post(
        "/api/cart/items", headers=jain_headers, json={"dish_id": "D0002", "quantity": 1}
    )
    assert bad_jain_nonveg.status_code == 400
    assert bad_jain_nonveg.json()["error_code"] == "DIET_VIOLATION"

    # 2. Veg user: blocked from egg and nonveg
    veg_headers = await _eval_headers(client, diet="veg")
    bad_veg_egg = await client.post(
        "/api/cart/items",
        headers=veg_headers,
        json={"dish_id": egg_dish_id, "quantity": 1},
    )
    assert bad_veg_egg.status_code == 400
    assert bad_veg_egg.json()["error_code"] == "DIET_VIOLATION"

    bad_veg_nonveg = await client.post(
        "/api/cart/items", headers=veg_headers, json={"dish_id": "D0002", "quantity": 1}
    )
    assert bad_veg_nonveg.status_code == 400
    assert bad_veg_nonveg.json()["error_code"] == "DIET_VIOLATION"

    # 3. Eggetarian user: allowed veg and egg, blocked from nonveg
    egg_headers = await _eval_headers(client, diet="eggetarian")
    ok_egg = await client.post(
        "/api/cart/items",
        headers=egg_headers,
        json={"dish_id": egg_dish_id, "quantity": 1},
    )
    assert ok_egg.status_code == 200

    ok_egg_veg = await client.post(
        "/api/cart/items",
        headers=egg_headers,
        json={"dish_id": "D0001", "quantity": 1, "replace_cart": True},
    )
    assert ok_egg_veg.status_code == 200

    bad_egg_nonveg = await client.post(
        "/api/cart/items", headers=egg_headers, json={"dish_id": "D0002", "quantity": 1}
    )
    assert bad_egg_nonveg.status_code == 400
    assert bad_egg_nonveg.json()["error_code"] == "DIET_VIOLATION"


async def test_closed_restaurant_trap(
    client: AsyncClient, test_db: AsyncDatabase
) -> None:
    closed_rest = await test_db["restaurants"].find_one({"is_open": False})
    assert closed_rest is not None
    closed_dish = await test_db["dishes"].find_one(
        {"restaurant_id": closed_rest["_id"]}
    )
    assert closed_dish is not None

    headers = await _eval_headers(client, diet="nonveg")
    res = await client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": closed_dish["_id"], "quantity": 1},
    )
    assert res.status_code == 400
    assert res.json()["error_code"] == "RESTAURANT_CLOSED"


async def test_single_restaurant_cart_rule_and_replace(
    client: AsyncClient, test_db: AsyncDatabase
) -> None:
    other_open_rest = await test_db["restaurants"].find_one(
        {"is_open": True, "_id": {"$ne": "R001"}}
    )
    assert other_open_rest is not None
    other_dish = await test_db["dishes"].find_one(
        {"restaurant_id": other_open_rest["_id"], "veg_type": "veg", "allergens": []}
    )
    assert other_dish is not None

    headers = await _eval_headers(client, diet="veg")
    first = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
    )
    assert first.status_code == 200
    assert first.json()["restaurant_id"] == "R001"

    conflict = await client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": other_dish["_id"], "quantity": 1},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error_code"] == "DIFFERENT_RESTAURANT"

    replaced = await client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": other_dish["_id"], "quantity": 1, "replace_cart": True},
    )
    assert replaced.status_code == 200
    assert replaced.json()["restaurant_id"] == other_open_rest["_id"]
    assert len(replaced.json()["items"]) == 1


async def test_high_value_order_confirmation_trap(client: AsyncClient) -> None:
    headers = await _eval_headers(client, diet="veg", budget=3000)

    # D0001 is 343.0 -> 6 * 343.0 + 30.0 delivery = 2088.0 (> 2000.0)
    cart_res = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 6}
    )
    assert cart_res.status_code == 200
    cart = cart_res.json()
    assert cart["total"] == 2088.0
    assert cart["requires_high_value_confirmation"] is True

    prev_res = await client.post("/api/orders/preview", headers=headers)
    assert prev_res.status_code == 200
    prev = prev_res.json()
    assert prev["requires_high_value_confirmation"] is True
    conf_id = prev["confirmation_id"]

    blocked = await client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": conf_id, "confirm_high_value": False},
    )
    assert blocked.status_code == 400
    assert blocked.json()["error_code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Retrying with the same confirmation_id and confirm_high_value=True succeeds
    placed = await client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": conf_id, "confirm_high_value": True},
    )
    assert placed.status_code == 201
    assert placed.json()["status"] == "PLACED"
    assert placed.json()["total"] == 2088.0
