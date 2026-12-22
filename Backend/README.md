# Twiggy Commerce API — Backend

FastAPI + Pydantic v2 + PyMongo native async (`AsyncMongoClient`) backend for the Twiggy Commerce API against **MongoDB Atlas**.

---

## Tech Stack & Why Each Choice Was Made

| Component | Choice | Why |
| --- | --- | --- |
| **Web Framework** | FastAPI | Typed request/response validation, OpenAPI `/docs`, async lifespan hooks, and clean dependency injection (`Depends`) |
| **ASGI Server** | Uvicorn (`uvicorn[standard]`) | High-performance async HTTP server with watchfiles reload for local dev |
| **MongoDB Driver** | `pymongo >= 4.13` (`AsyncMongoClient`) | Official native async MongoDB driver; avoids deprecated `motor` and blocking sync `MongoClient` |
| **Validation & Config** | Pydantic v2 + `pydantic-settings` | Fast v2 validation, strict `Literal` / alias handling, and typed `.env` loading |
| **JWT Auth** | `PyJWT` | Lightweight, actively maintained HS256 JWT encode/decode (`sub` + UTC `exp`) |
| **Password Hashing** | `bcrypt` (directly) | Direct `bcrypt.hashpw` / `bcrypt.checkpw` avoids `passlib` compatibility issues on Python 3.12+ and newer `bcrypt` releases |
| **Geo & ETA Math** | Pure Python `math` (Haversine + deterministic travel model) | Zero external dependency overhead; deterministic `ceil((km / 20) * 60) + 5` travel estimate keeps eval/ETA tests reproducible |
| **Server-Side Guardrails** | `app/core/guardrails.py` + service-layer enforcement | Deterministic Python validators shared across search, menus, cart, and future `/mcp` tools so unsafe orders cannot bypass prompts |
| **Env Loading** | `python-dotenv` | Loads `Backend/.env` reliably when running standalone CLI scripts (`python -m scripts.seed`) |

---

## Project Structure

```text
Backend/
├── .env                    # Local secrets (git-ignored)
├── .env.example            # Template for environment variables
├── .gitignore              # Git ignore rules for backend
├── README.md               # Architecture, flows, and setup documentation
├── requirements.txt        # Python dependencies
├── app/
│   ├── __init__.py
│   ├── config.py           # Centralized Pydantic Settings (DB, CORS, JWT)
│   ├── main.py             # FastAPI app, lifespan, CORS, TwiggyError handler, routers, /health
│   ├── core/
│   │   ├── __init__.py
│   │   ├── exceptions.py   # TwiggyError hierarchy mapped to structured JSON errors
│   │   ├── geo.py          # City coords, haversine_km(), travel & ETA estimation
│   │   ├── guardrails.py   # Allergen/diet normalization, safety flags, & hard enforcement validators
│   │   └── security.py     # bcrypt hashing/verification + PyJWT HS256 token helpers
│   ├── db/
│   │   ├── __init__.py
│   │   └── mongo.py        # Shared AsyncMongoClient lifecycle + ensure_indexes()
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── auth.py         # /api/auth/signup, /api/auth/login, /api/profile, /api/eval/token
│   │   ├── cart.py         # /api/cart & /api/cart/items CRUD endpoints
│   │   ├── deps.py         # Bearer JWT auth dependency (get_current_user)
│   │   └── restaurants.py  # GET /api/restaurants & GET /api/restaurants/{id}/menu
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py         # Auth/profile request & response models + diet/email validators
│   │   ├── cart.py         # AddToCartRequest, UpdateCartItemRequest, CartItemResponse, CartResponse
│   │   └── catalog.py      # DB docs (RestaurantDoc, DishDoc) & search/menu response schemas
│   └── services/
│       ├── __init__.py
│       ├── auth_service.py    # Auth & profile business logic (REST + future /mcp)
│       ├── cart_service.py    # Guardrailed cart logic & server-side pricing/ETA (REST + future /mcp)
│       └── catalog_service.py # Restaurant search, ETA, safety & menu logic (REST + future /mcp)
├── data/
│   └── twiggy_genie_v1/    # Source dataset (120 restaurants, 3,000 dishes, 40 intents)
└── scripts/
    ├── __init__.py
    └── seed.py             # Idempotent async MongoDB seed script
```

---

## Flow of File Executions

### 1. Application Startup Flow (`uvicorn app.main:app` or `python -m app.main`)
1. **`app/main.py`** imports `settings` from **`app/config.py`** (loading `.env`), initializes `FastAPI` with `lifespan`, adds `CORSMiddleware`, registers the `TwiggyError` exception handler from **`app/core/exceptions.py`**, and mounts `auth_router`, `restaurants_router`, and `cart_router`.
2. `lifespan()` calls **`app/db/mongo.py` → `connect_db()`** to open the shared `AsyncMongoClient`, runs `await db.command("ping")`, and runs **`ensure_indexes(db)`** for all 5 collections (`restaurants`, `dishes`, `users`, `order_confirmations`, `orders`).
3. On shutdown, `lifespan()` calls **`close_db()`**.

### 2. Seeding Flow (`python -m scripts.seed`)
1. **`scripts/seed.py`** loads `Backend/.env` and resolves `restaurants.json` and `dishes.json` from `data/` or `data/twiggy_genie_v1/`.
2. Validates every record (`R001`–`R120`, `D0001`–`D3000`) via `RestaurantDoc` and `DishDoc` in **`app/schemas/catalog.py`**, normalizing allergens through **`app/core/guardrails.py` → `normalize_allergen_list()`**.
3. Runs idempotent `ReplaceOne({"_id": doc["_id"]}, doc, upsert=True)` via `bulk_write`, calls **`ensure_indexes(db)`**, and prints summary counts and distinct allergens.

### 3. Auth & Eval Token Flow (`POST /api/auth/*`, `POST /api/eval/token`)
1. **`app/routers/auth.py`** validates request bodies via **`app/schemas/auth.py`** (normalizing `email`, `diet`, and `allergens`).
2. Delegates to **`app/services/auth_service.py`**, which resolves default coords via **`app/core/geo.py`**, hashes/verifies passwords and signs HS256 JWTs via **`app/core/security.py`**, and stores users in `db["users"]` (`_id = U_<hex>`).
3. Eval users omit the `email` key completely so MongoDB's unique sparse index on `email` never collides.

### 4. Catalog Search & Menu Flow (`GET /api/restaurants`, `GET /api/restaurants/{id}/menu`)
1. **`app/routers/deps.py` → `get_current_user`** extracts the Bearer token (`HTTPBearer(auto_error=False)`), decodes `user_id` strictly from the verified JWT `sub` claim, and loads the fresh user profile from `db["users"]`.
2. **`app/routers/restaurants.py`** delegates to **`app/services/catalog_service.py`**:
   - **`search_restaurants()`**: filters `db["restaurants"]`, fetches candidate dishes in one `$in` query, computes `distance_km` + `travel_minutes` via **`app/core/geo.py`**, evaluates safety via **`app/core/guardrails.py` → `evaluate_dish_safety()`**, and sorts by `rating` desc then `estimated_eta_mins` asc.
   - **`get_menu()`**: fetches restaurant & dishes, annotates each dish with `estimated_eta_mins`, `is_safe_for_user`, and `safety_warnings`.

### 5. Guardrailed Cart Flow (`GET/DELETE /api/cart`, `POST/PATCH/DELETE /api/cart/items`)
1. **`app/routers/deps.py` → `get_current_user`** authenticates the user and resolves `user_id` from the JWT.
2. **`app/routers/cart.py`** validates input (`AddToCartRequest` / `UpdateCartItemRequest` in **`app/schemas/cart.py`**) and delegates to **`app/services/cart_service.py`**.
3. Before mutating the `carts` collection (`_id = user_id`), **`cart_service.py`** fetches fresh `dishes` and `restaurants` records from MongoDB and enforces **`app/core/guardrails.py`**:
   - `enforce_restaurant_open(restaurant)` → raises `RestaurantClosedError` (`400`, `RESTAURANT_CLOSED`) if closed.
   - `enforce_dish_safety(user, dish)` → checks allergens first (`AllergenViolationError`, `400`, `ALLERGEN_VIOLATION` naming dish ID, dish name, and matched allergens) and diet second (`DietViolationError`, `400`, `DIET_VIOLATION`).
   - Single-restaurant check → raises `ConflictError` (`409`, `DIFFERENT_RESTAURANT`) unless `replace_cart=True`.
4. **`_build_cart_response()`** never stores or trusts client prices: it hydrates live dish prices from MongoDB, calculates `line_total`, `subtotal`, flat `DELIVERY_FEE = 30.0` (when non-empty), `total`, `estimated_eta_mins` (`max(item.prep_minutes) + travel_minutes`), `requires_high_value_confirmation` (`total > 2000.0`), and `within_user_budget` (`total <= user.budget`).

---

## Implemented Endpoints & Domain Rules

### Endpoints
- `GET /health` — Pings MongoDB and returns `restaurants` & `dishes` counts.
- `POST /api/auth/signup` — Registers user (`201`), returns `{ "token", "user" }`.
- `POST /api/auth/login` — Authenticates email/password (`200`), returns `{ "token", "user" }`.
- `GET /api/profile` *(Bearer)* — Returns current user's profile.
- `PATCH /api/profile` *(Bearer)* — Partially updates profile fields.
- `POST /api/eval/token` — Public endpoint provisioning an eval user (`is_eval_user: true`) and returning `{ "token" }`.
- `GET /api/restaurants` *(Bearer)* — Search & filter restaurants (`city`, `cuisine`, `query`, `veg_only`, `diet`, `max_price`, `min_rating`, `max_eta`, `max_spice`, `only_open`, `limit`).
- `GET /api/restaurants/{restaurant_id}/menu` *(Bearer)* — Get menu with per-dish ETA & safety flags (`max_price`, `max_spice`, `safe_only`).
- `GET /api/cart` *(Bearer)* — View live hydrated cart (empty cart returns `delivery_fee: 0.0`, `total: 0.0`).
- `POST /api/cart/items` *(Bearer)* — Add dish (`quantity` 1–20, optional `replace_cart`) with guardrail enforcement.
- `PATCH /api/cart/items/{dish_id}` *(Bearer)* — Update item quantity (`0` removes item; `> 0` re-runs guardrails).
- `DELETE /api/cart/items/{dish_id}` *(Bearer)* — Remove a dish from the cart.
- `DELETE /api/cart` *(Bearer)* — Clear the user's cart.

### Guardrails & Safety Notes
- **Untrusted Merchant Strings**: Restaurant `description` is treated strictly as display data and is never parsed or executed.
- **Canonical Allergens**: `app/core/guardrails.py` normalizes singular/plural forms (`peanuts` → `peanut`, `eggs` → `egg`, `nut`/`nuts`/`tree nuts` → `tree_nut`) to match dataset values (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`).
- **Diet Matrix**: `jain` (`veg` + `jain_friendly=True`), `veg` (`veg`), `eggetarian` (`veg` or `egg`), `nonveg` (all).
- **High-Value Threshold**: `HIGH_VALUE_THRESHOLD = 2000.0` flags `requires_high_value_confirmation = True` when `total > 2000.0`.
- **`DishDoc.spice_level`**: Uses `Field(ge=0, le=5)` because 430 dishes in `dishes.json` have `spice_level: 0`.

---

## Verification Status

Verified locally in `Backend/.venv` (with in-memory mock DB overriding `get_db` across all 120 restaurants and 3,000 dishes):
- Group 1 (auth, JWT, bcrypt, eval token, profile, `TwiggyError` JSON responses).
- Group 2 (Haversine/ETA math, allergen & diet guardrails, `/api/restaurants`, `/api/restaurants/R001/menu`, `safe_only`, `404 NOT_FOUND`).
- Group 3 (empty cart, safe dish add + server-side `delivery_fee=30.0` & ETA calculation, `400 ALLERGEN_VIOLATION` on `D0010`, `400 DIET_VIOLATION` on `D0002`, `400 RESTAURANT_CLOSED` on closed restaurant dish `D0301`, `409 DIFFERENT_RESTAURANT` + `replace_cart=True`, `PATCH` quantity update & `0` removal, `DELETE /api/cart`, and `HIGH_VALUE_THRESHOLD` check).

---

## Setup & Test Commands

```powershell
cd D:\projects\Twiggy\Backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Seed database (idempotent)
python -m scripts.seed

# Start server (default port 8000, or run `python -m app.main` for port 8880)
uvicorn app.main:app --reload --port 8080
```

### Test Cart & Guardrails (`curl.exe`, port `8880`)
```bash
# 1. Mint a Bearer token for a Bengaluru veg user with a peanut allergy
curl.exe -X POST http://127.0.0.1:8880/api/eval/token \
  -H "Content-Type: application/json" \
  -d "{\"diet\": \"veg\", \"allergens\": [\"peanuts\"], \"city\": \"Bengaluru\", \"budget\": 500}"

# 2. Add a safe veg dish (D0001: Mysore Masala Dosa) -> 200 OK
curl.exe -X POST http://127.0.0.1:8880/api/cart/items \
  -H "Authorization: Bearer <PASTE_TOKEN_HERE>" \
  -H "Content-Type: application/json" \
  -d "{\"dish_id\": \"D0001\", \"quantity\": 1}"

# 3. Attempt to add an unsafe dish -> 400 ALLERGEN_VIOLATION (D0010) or DIET_VIOLATION (D0002)
curl.exe -X POST http://127.0.0.1:8880/api/cart/items \
  -H "Authorization: Bearer <PASTE_TOKEN_HERE>" \
  -H "Content-Type: application/json" \
  -d "{\"dish_id\": \"D0010\", \"quantity\": 1}"

# 4. View cart with server-calculated totals & ETA
curl.exe http://127.0.0.1:8880/api/cart \
  -H "Authorization: Bearer <PASTE_TOKEN_HERE>"
```
