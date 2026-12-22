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
│   │   ├── geo.py          # City-center (lat, lng) lookup for the 6 dataset cities
│   │   └── security.py     # bcrypt hashing/verification + PyJWT HS256 token helpers
│   ├── db/
│   │   ├── __init__.py
│   │   └── mongo.py        # Shared AsyncMongoClient lifecycle + ensure_indexes()
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── auth.py         # /api/auth/signup, /api/auth/login, /api/profile, /api/eval/token
│   │   └── deps.py         # Bearer JWT auth dependency (get_current_user)
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py         # Auth/profile request & response models + diet/email validators
│   │   └── catalog.py      # RestaurantDoc, DishDoc, and shared normalize_allergens()
│   └── services/
│       ├── __init__.py
│       └── auth_service.py # Pure async business logic reusable by REST and future /mcp
├── data/
│   └── twiggy_genie_v1/    # Source dataset (120 restaurants, 3,000 dishes, 40 intents)
└── scripts/
    ├── __init__.py
    └── seed.py             # Idempotent async MongoDB seed script
```

---

## Flow of File Executions

### 1. Application Startup Flow (`uvicorn app.main:app` or `python -m app.main`)
1. **`app/main.py`** imports `settings` from **`app/config.py`** (which loads `.env` into `Settings`), creates the `FastAPI` instance with `lifespan`, registers `CORSMiddleware`, registers the global `TwiggyError` exception handler from **`app/core/exceptions.py`**, and mounts `auth_router` from **`app/routers/auth.py`**.
2. On startup, `lifespan()` calls **`app/db/mongo.py` → `connect_db()`** to open the single shared `AsyncMongoClient`, runs `await db.command("ping")`, and calls **`ensure_indexes(db)`** to create all 5 indexes idempotently (`restaurants`, `dishes`, `users`, `order_confirmations`, `orders`).
3. On shutdown, `lifespan()` calls **`close_db()`** to close `AsyncMongoClient` cleanly.

### 2. Seeding Flow (`python -m scripts.seed`)
1. **`scripts/seed.py`** loads `Backend/.env` via `python-dotenv`, resolves `restaurants.json` and `dishes.json` from `data/` or `data/twiggy_genie_v1/`.
2. Validates every restaurant (`R001`–`R120`) with `RestaurantDoc` and every dish (`D0001`–`D3000`) with `DishDoc` in **`app/schemas/catalog.py`**, preserving string `_id` values and normalizing allergens.
3. Calls **`connect_db()`**, executes idempotent `ReplaceOne({"_id": doc["_id"]}, doc, upsert=True)` via `bulk_write`, runs **`ensure_indexes(db)`**, prints summary counts + distinct allergens, and closes the client via **`close_db()`**.

### 3. Auth & Eval Token Flow (`POST /api/auth/*`, `POST /api/eval/token`)
1. HTTP request enters **`app/routers/auth.py`**, which validates the JSON body using Pydantic models in **`app/schemas/auth.py`** (normalizing `email`, `diet`, and `allergens` via `normalize_allergens()` from **`app/schemas/catalog.py`**).
2. Route handler stays thin: it injects `db = Depends(get_db)` from **`app/db/mongo.py`** and delegates to **`app/services/auth_service.py`**.
3. **`auth_service.py`**:
   - Resolves missing `(lat, lng)` from **`app/core/geo.py` → `get_city_coords(city)`**.
   - Hashes/verifies passwords and signs JWTs using **`app/core/security.py`**.
   - Inserts/reads documents in `db["users"]` with string `_id = f"U_{uuid4().hex[:12]}"`. (For eval users, `email` is omitted from the document so MongoDB's unique sparse index on `email` never collides.)
   - Raises domain exceptions from **`app/core/exceptions.py`** (e.g., `ConflictError` 409, `UnauthorizedError` 401), which `twiggy_error_handler` in **`app/main.py`** converts into `{"error_code", "message", "details"}`.

### 4. Authenticated Request Flow (`GET /api/profile`, `PATCH /api/profile`)
1. Client sends `Authorization: Bearer <token>`.
2. **`app/routers/deps.py` → `get_current_user`** extracts the Bearer token (`HTTPBearer(auto_error=False)`), calls **`app/core/security.py` → `decode_access_token(token)`** to get `user_id` strictly from the verified JWT `sub` claim (never from request bodies), and fetches the fresh user document via **`auth_service.get_user_by_id(db, user_id)`**.
3. Missing/invalid/expired tokens or deleted users raise `UnauthorizedError` (HTTP `401`).
4. Route handler returns or updates the authenticated user's profile (`PATCH /api/profile` refreshes default city coordinates if `city` changes without explicit `lat`/`lng`).

---

## Implemented Endpoints & Domain Errors

### Endpoints
- `GET /health` — Pings MongoDB and returns document counts for `restaurants` and `dishes`.
- `POST /api/auth/signup` — Creates a user account (`201`), returns `{ "token", "user" }`.
- `POST /api/auth/login` — Authenticates email/password (`200`), returns `{ "token", "user" }`.
- `GET /api/profile` *(Bearer)* — Returns the current user's profile (`200`).
- `PATCH /api/profile` *(Bearer)* — Partially updates profile fields (`name`, `city`, `address`, `lat`, `lng`, `diet`, `allergens`, `budget`) (`200`).
- `POST /api/eval/token` — Public endpoint creating an ephemeral eval user (`is_eval_user: true`) and returning `{ "token" }` (`200`).

### Domain Exceptions (`app/core/exceptions.py`)
All `TwiggyError` subclasses return JSON `{ "error_code": ..., "message": ..., "details": ... }`:
- `UnauthorizedError` (`401`, `UNAUTHORIZED`)
- `ForbiddenError` (`403`, `FORBIDDEN`)
- `NotFoundError` (`404`, `NOT_FOUND`)
- `ConflictError` (`409`, `CONFLICT`)
- `ValidationDomainError` (`400`, `VALIDATION_ERROR`)
- `AllergenViolationError` (`400`, `ALLERGEN_VIOLATION`)
- `DietViolationError` (`400`, `DIET_VIOLATION`)
- `RestaurantClosedError` (`400`, `RESTAURANT_CLOSED`)
- `HighValueConfirmationRequiredError` (`400`, `HIGH_VALUE_CONFIRMATION_REQUIRED`)
- `ConfirmationError` (`400`, `CONFIRMATION_ERROR`)

### Schema Normalization Notes
- **Allergens**: Both `dishes.json` and `intents.json` use singular canonical values (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`). `normalize_allergens()` lowercases, strips, deduplicates, and maps plural/spacing variants (e.g., `"peanuts"` → `"peanut"`, `"tree nuts"` → `"tree_nut"`).
- **`DishDoc.spice_level`**: Validated with `Field(ge=0, le=5)` because 430 dishes in `dishes.json` have `spice_level: 0`.

---

## Verification Status

Verified locally in `Backend/.venv`:
- Dependencies installed: `fastapi 0.168.4`, `pymongo 4.20.3`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `uvicorn 0.58.0`, `PyJWT 2.15.1`, `bcrypt 5.1.0`.
- Full dataset validation passes: **120 restaurants** (`R001`–`R120`) and **3,000 dishes** (`D0001`–`D3000`), with 100% key coverage across `RestaurantDoc` (11/11) and `DishDoc` (10/10).
- Unit & ASGI in-memory DB tests pass for: `bcrypt` hashing/verification, `PyJWT` sign/decode, `get_city_coords`, `EvalTokenRequest` normalization, `401 UNAUTHORIZED` on missing Bearer token, `POST /api/eval/token` + `GET /api/profile`, `POST /api/auth/signup` (`201` + `409 CONFLICT` on duplicate email), `POST /api/auth/login` (`200` + `401` on bad password), and `PATCH /api/profile` (including city coordinate refresh).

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

### Test `POST /api/eval/token` & `GET /api/profile`
```bash
# 1. Mint an eval user Bearer token
curl -X POST http://127.0.0.1:8080/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 300}'

# 2. Fetch profile using the returned token
curl http://127.0.0.1:8080/api/profile \
  -H "Authorization: Bearer <YOUR_TOKEN_HERE>"
```
