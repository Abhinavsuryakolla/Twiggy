from httpx import AsyncClient


async def _mint_eval_headers(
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
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}


async def test_eval_token_creates_isolated_profile(client: AsyncClient) -> None:
    res1 = await client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanuts", "Tree Nuts"],
            "city": "Bengaluru",
            "budget": 350,
        },
    )
    res2 = await client.post(
        "/api/eval/token",
        json={
            "diet": "jain",
            "allergens": [],
            "city": "Mumbai",
            "budget": 600,
        },
    )
    assert res1.status_code == 200
    assert res2.status_code == 200

    tok1 = res1.json()["token"]
    tok2 = res2.json()["token"]
    assert tok1 != tok2

    prof1 = await client.get(
        "/api/profile", headers={"Authorization": f"Bearer {tok1}"}
    )
    prof2 = await client.get(
        "/api/profile", headers={"Authorization": f"Bearer {tok2}"}
    )
    assert prof1.status_code == 200
    assert prof2.status_code == 200

    p1 = prof1.json()
    p2 = prof2.json()
    assert p1["id"] != p2["id"]
    assert p1["diet"] == "veg"
    assert p1["allergens"] == ["peanut", "tree_nut"]
    assert p1["city"] == "Bengaluru"
    assert p1["budget"] == 350.0
    assert p2["diet"] == "jain"
    assert p2["city"] == "Mumbai"
    assert p2["budget"] == 600.0


async def test_signup_login_duplicate_email_and_profile_update(
    client: AsyncClient,
) -> None:
    unauth = await client.get("/api/profile")
    assert unauth.status_code == 401
    assert unauth.json()["error_code"] == "UNAUTHORIZED"

    signup_payload = {
        "email": "Alice@Example.com",
        "password": "password123",
        "name": "Alice",
        "city": "Pune",
        "diet": "veg",
        "allergens": ["peanuts"],
        "budget": 450.0,
    }
    res = await client.post("/api/auth/signup", json=signup_payload)
    assert res.status_code == 201
    body = res.json()
    assert "token" in body
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["allergens"] == ["peanut"]

    dup = await client.post("/api/auth/signup", json=signup_payload)
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "CONFLICT"

    bad_login = await client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error_code"] == "UNAUTHORIZED"

    login = await client.post(
        "/api/auth/login",
        json={"email": "ALICE@example.com", "password": "password123"},
    )
    assert login.status_code == 200
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    patch = await client.patch(
        "/api/profile",
        headers=headers,
        json={"city": "Delhi", "diet": "jain", "budget": 800.0},
    )
    assert patch.status_code == 200
    updated = patch.json()
    assert updated["city"] == "Delhi"
    assert updated["diet"] == "jain"
    assert updated["budget"] == 800.0
    assert updated["lat"] == 28.6139


async def test_user_isolation_across_cart_confirmation_and_orders(
    client: AsyncClient,
) -> None:
    hdr_a = await _mint_eval_headers(client, diet="veg", city="Bengaluru", budget=500)
    hdr_b = await _mint_eval_headers(client, diet="veg", city="Bengaluru", budget=500)

    add_res = await client.post(
        "/api/cart/items",
        headers=hdr_a,
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert add_res.status_code == 200

    cart_b = await client.get("/api/cart", headers=hdr_b)
    assert cart_b.status_code == 200
    assert cart_b.json()["items"] == []

    preview_a = await client.post("/api/orders/preview", headers=hdr_a)
    assert preview_a.status_code == 200
    conf_id = preview_a.json()["confirmation_id"]

    # User B cannot use User A's confirmation_id
    steal_conf = await client.post(
        "/api/orders",
        headers=hdr_b,
        json={"confirmation_id": conf_id},
    )
    assert steal_conf.status_code == 400
    assert steal_conf.json()["error_code"] == "INVALID_CONFIRMATION_ID"

    # User A places order cleanly
    place_a = await client.post(
        "/api/orders",
        headers=hdr_a,
        json={"confirmation_id": conf_id},
    )
    assert place_a.status_code == 201
    order_id = place_a.json()["id"]

    # User B cannot track or cancel User A's order
    track_b = await client.get(f"/api/orders/{order_id}", headers=hdr_b)
    assert track_b.status_code == 404
    assert track_b.json()["error_code"] == "NOT_FOUND"

    cancel_b = await client.post(f"/api/orders/{order_id}/cancel", headers=hdr_b)
    assert cancel_b.status_code == 404
    assert cancel_b.json()["error_code"] == "NOT_FOUND"
