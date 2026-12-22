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
│   │   ├── guardrails.py   # Canonical allergen/diet normalization & evaluate_dish_safety()
│   │   └── security.py     # bcrypt hashing/verification + PyJWT HS256 token helpers
│   ├── db/
│   │   ├── __init__.py
│   │   └── mongo.py        # Shared AsyncMongoClient lifecycle + ensure_indexes()
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── auth.py         # /api/auth/signup, /api/auth/login, /api/profile, /api/eval/token
│   │   ├── deps.py         # Bearer JWT auth dependency (get_current_user)
│   │   └── restaurants.py  # GET /api/restaurants & GET /api/restaurants/{id}/menu
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py         # Auth/profile request & response models + diet/email validators
│   │   └── catalog.py      # DB docs (RestaurantDoc, DishDoc) & search/menu response schemas
│   └── services/
│       ├── __init__.py
│       ├── auth_service.py    # Auth & profile business logic (REST + future /mcp)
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
1. **`app/main.py`** imports `settings` from **`app/config.py`** (loading `.env`), initializes `FastAPI` with `lifespan`, adds `CORSMiddleware`, registers the `TwiggyError` exception handler from **`app/core/exceptions.py`**, and mounts `auth_router` (**`app/routers/auth.py`**) and `restaurants_router` (**`app/routers/restaurants.py`**).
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

### 4. Authenticated Request & Catalog Flow (`GET /api/profile`, `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`)
1. **`app/routers/deps.py` → `get_current_user`** extracts the Bearer token (`HTTPBearer(auto_error=False)`), decodes `user_id` strictly from the verified JWT `sub` claim via **`app/core/security.py`**, and loads the fresh user profile from MongoDB via **`auth_service.get_user_by_id()`** (missing/invalid tokens raise `UnauthorizedError` 401).
2. **`app/routers/restaurants.py`** passes query filters + `current_user` + `db` into **`app/services/catalog_service.py`**:
   - **`search_restaurants()`**:
     - Filters `db["restaurants"]` by `city` (defaulting to `user.city`, case-insensitive), `is_open` (if `only_open=True`), `min_rating`, and `cuisine`.
     - Fetches all dishes for the matched restaurants in **one `$in` query** (no N+1 queries).
     - Computes `distance_km` and `travel_minutes` via **`app/core/geo.py` (`haversine_km`, `estimate_travel_minutes`)**.
     - Filters candidate dishes by `query` (restaurant name, cuisine, or dish name), `veg_only`, `max_price`, `max_spice`, `max_eta` (`prep_minutes + travel_minutes <= max_eta`), and **`app/core/guardrails.py` → `evaluate_dish_safety()`** (using explicit `diet` override if provided, or `user.diet`, plus `user.allergens`).
     - Excludes restaurants with 0 matching dishes whenever dish-level filters (`max_price`, `veg_only`, `max_eta`, `max_spice`, `query`, `diet`) are active, and sorts by `rating` desc, then `estimated_eta_mins` asc.
   - **`get_menu()`**:
     - Fetches restaurant by `restaurant_id` (raises `NotFoundError` 404 if missing) and all its dishes.
     - Annotates every dish with `estimated_eta_mins = prep_minutes + travel_minutes`, `is_safe_for_user`, and `safety_warnings` via **`evaluate_dish_safety()`**.
     - Applies optional `max_price`, `max_spice`, and `safe_only` filters (default `safe_only=False` so full menu remains visible with safety flags).

---

## Implemented Endpoints & Domain Rules

### Endpoints
- `GET /health` — Pings MongoDB and returns `restaurants` & `dishes` counts.
- `POST /api/auth/signup` — Registers user (`201`), returns `{ "token", "user" }`.
- `POST /api/auth/login` — Authenticates email/password (`200`), returns `{ "token", "user" }`.
- `GET /api/profile` *(Bearer)* — Returns current user's profile.
- `PATCH /api/profile` *(Bearer)* — Partially updates profile fields (refreshes city coords if `city` changes without explicit `lat`/`lng`).
- `POST /api/eval/token` — Public endpoint provisioning an eval user (`is_eval_user: true`) and returning `{ "token" }`.
- `GET /api/restaurants` *(Bearer)* — Search & filter restaurants (`city`, `cuisine`, `query`, `veg_only`, `diet`, `max_price`, `min_rating`, `max_eta`, `max_spice`, `only_open`, `limit`).
- `GET /api/restaurants/{restaurant_id}/menu` *(Bearer)* — Get restaurant menu with per-dish ETA & user safety flags (`max_price`, `max_spice`, `safe_only`).

### Guardrails & Safety Notes
- **Untrusted Merchant Strings**: Restaurant `description` is treated strictly as display data and is never parsed or executed.
- **Canonical Allergens**: `app/core/guardrails.py` normalizes singular/plural forms (`peanuts` → `peanut`, `eggs` → `egg`, `nut`/`nuts`/`tree nuts` → `tree_nut`) to match dataset values (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`).
- **Diet Matrix**: `jain` (`veg` + `jain_friendly=True`), `veg` (`veg`), `eggetarian` (`veg` or `egg`), `nonveg` (all).
- **`DishDoc.spice_level`**: Uses `Field(ge=0, le=5)` because 430 dishes in `dishes.json` have `spice_level: 0`.

---

## Verification Status

Verified locally in `Backend/.venv`:
- Dependencies installed: `fastapi 0.168.4`, `pymongo 4.20.3`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `uvicorn 0.58.0`, `PyJWT 2.15.1`, `bcrypt 5.1.0`.
- Full dataset validation passes: **120 restaurants** (`R001`–`R120`) and **3,000 dishes** (`D0001`–`D3000`), 100% key coverage.
- Unit & ASGI in-memory DB tests pass for Group 1 (auth, JWT, bcrypt, eval token, profile, `TwiggyError` JSON responses) and Group 2 (Haversine/ETA math, allergen & diet guardrails, `/api/restaurants?max_price=300&max_eta=35`, `query=dosa`, `/api/restaurants/R001/menu`, `safe_only=true`, and `404 NOT_FOUND`).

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

### Test Eval Token, Search, and Menu (`curl.exe`)
```bash
# 1. Mint an eval user Bearer token
curl.exe -X POST http://127.0.0.1:8880/api/eval/token \
  -H "Content-Type: application/json" \
  -d "{\"diet\": \"veg\", \"allergens\": [\"peanuts\"], \"city\": \"Bengaluru\", \"budget\": 300}"

# 2. Search Bengaluru restaurants with dishes <= 300 and ETA <= 35 mins
curl.exe "http://127.0.0.1:8880/api/restaurants?max_price=300&max_eta=35" \
  -H "Authorization: Bearer <PASTE_TOKEN_HERE>"

# 3. Inspect menu for R001 with per-dish ETA & safety warnings
curl.exe "http://127.0.0.1:8880/api/restaurants/R001/menu" \
  -H "Authorization: Bearer <PASTE_TOKEN_HERE>"
```
