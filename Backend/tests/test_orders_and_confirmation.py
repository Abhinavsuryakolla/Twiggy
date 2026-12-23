from datetime import datetime, timedelta, timezone

from httpx import AsyncClient
from pymongo.asynchronous.database import AsyncDatabase


async def _veg_headers(client: AsyncClient, budget: float = 500.0) -> dict[str, str]:
    res = await client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanuts"],
            "city": "Bengaluru",
            "budget": budget,
        },
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_order_happy_path_and_replay_rejection(client: AsyncClient) -> None:
    headers = await _veg_headers(client, budget=500.0)

    add_res = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
    )
    assert add_res.status_code == 200

    prev_res = await client.post("/api/orders/preview", headers=headers)
    assert prev_res.status_code == 200
    prev = prev_res.json()
    conf_id = prev["confirmation_id"]
    assert prev["total"] == 373.0

    # Fake confirmation_id rejected
    fake_res = await client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": "conf_does_not_exist"},
    )
    assert fake_res.status_code == 400
    assert fake_res.json()["error_code"] == "INVALID_CONFIRMATION_ID"

    # Place order cleanly
    place_res = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": conf_id}
    )
    assert place_res.status_code == 201
    order = place_res.json()
    assert order["status"] == "PLACED"
    assert order["total"] == 373.0

    # Cart cleared after placing order
    cart_after = await client.get("/api/cart", headers=headers)
    assert cart_after.status_code == 200
    assert cart_after.json()["items"] == []

    # Track order works
    track_res = await client.get(f"/api/orders/{order['id']}", headers=headers)
    assert track_res.status_code == 200
    assert track_res.json()["id"] == order["id"]

    # Reusing already-used confirmation_id rejected
    replay_res = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": conf_id}
    )
    assert replay_res.status_code == 400
    assert replay_res.json()["error_code"] == "CONFIRMATION_ALREADY_USED"


async def test_expired_and_tampered_confirmation_rejected(
    client: AsyncClient, test_db: AsyncDatabase
) -> None:
    headers = await _veg_headers(client, budget=500.0)

    await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
    )
    prev = (await client.post("/api/orders/preview", headers=headers)).json()
    conf_id = prev["confirmation_id"]

    # Modify cart after preview -> CART_MODIFIED_AFTER_PREVIEW
    await client.patch(
        "/api/cart/items/D0001", headers=headers, json={"quantity": 2}
    )
    tampered = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": conf_id}
    )
    assert tampered.status_code == 400
    assert tampered.json()["error_code"] == "CART_MODIFIED_AFTER_PREVIEW"

    # Backdate expires_at -> CONFIRMATION_EXPIRED
    await test_db["order_confirmations"].update_one(
        {"_id": conf_id},
        {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}},
    )
    expired = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": conf_id}
    )
    assert expired.status_code == 400
    assert expired.json()["error_code"] == "CONFIRMATION_EXPIRED"


async def test_order_simulator_progression_and_cancellation(
    client: AsyncClient, test_db: AsyncDatabase
) -> None:
    headers = await _veg_headers(client, budget=1000.0)

    # Order 1: cancel while PLACED -> succeeds
    await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
    )
    prev1 = (await client.post("/api/orders/preview", headers=headers)).json()
    ord1 = (
        await client.post(
            "/api/orders",
            headers=headers,
            json={"confirmation_id": prev1["confirmation_id"]},
        )
    ).json()
    cancel1 = await client.post(f"/api/orders/{ord1['id']}/cancel", headers=headers)
    assert cancel1.status_code == 200
    assert cancel1.json()["status"] == "CANCELLED"

    # Order 2: test simulator stages 20s -> ACCEPTED, 50s -> PREPARING, 100s -> OUT_FOR_DELIVERY, 160s -> DELIVERED
    await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
    )
    prev2 = (await client.post("/api/orders/preview", headers=headers)).json()
    ord2 = (
        await client.post(
            "/api/orders",
            headers=headers,
            json={"confirmation_id": prev2["confirmation_id"]},
        )
    ).json()
    oid2 = ord2["id"]

    # 20s -> ACCEPTED (and still cancellable)
    await test_db["orders"].update_one(
        {"_id": oid2},
        {"$set": {"placed_at": datetime.now(timezone.utc) - timedelta(seconds=20)}},
    )
    trk_20 = (await client.get(f"/api/orders/{oid2}", headers=headers)).json()
    assert trk_20["status"] == "ACCEPTED"
    assert [h["status"] for h in trk_20["status_history"]] == ["PLACED", "ACCEPTED"]

    # 50s -> PREPARING (cancellation now blocked with 409 ORDER_CANNOT_BE_CANCELLED)
    await test_db["orders"].update_one(
        {"_id": oid2},
        {"$set": {"placed_at": datetime.now(timezone.utc) - timedelta(seconds=50)}},
    )
    trk_50 = (await client.get(f"/api/orders/{oid2}", headers=headers)).json()
    assert trk_50["status"] == "PREPARING"
    assert [h["status"] for h in trk_50["status_history"]] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
    ]

    cancel_late = await client.post(f"/api/orders/{oid2}/cancel", headers=headers)
    assert cancel_late.status_code == 409
    assert cancel_late.json()["error_code"] == "ORDER_CANNOT_BE_CANCELLED"

    # 100s -> OUT_FOR_DELIVERY
    await test_db["orders"].update_one(
        {"_id": oid2},
        {"$set": {"placed_at": datetime.now(timezone.utc) - timedelta(seconds=100)}},
    )
    trk_100 = (await client.get(f"/api/orders/{oid2}", headers=headers)).json()
    assert trk_100["status"] == "OUT_FOR_DELIVERY"

    # 160s -> DELIVERED
    await test_db["orders"].update_one(
        {"_id": oid2},
        {"$set": {"placed_at": datetime.now(timezone.utc) - timedelta(seconds=160)}},
    )
    trk_160 = (await client.get(f"/api/orders/{oid2}", headers=headers)).json()
    assert trk_160["status"] == "DELIVERED"
    assert [h["status"] for h in trk_160["status_history"]] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]

    # Order list returns both orders
    history = (await client.get("/api/orders", headers=headers)).json()
    assert history["total"] == 2
