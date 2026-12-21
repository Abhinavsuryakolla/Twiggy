# Twiggy Commerce API — Backend

Step 1 & Step 2 foundation for the Twiggy Commerce API backend built with **FastAPI**, **Pydantic v2**, and **PyMongo native async (`AsyncMongoClient`)** against **MongoDB Atlas**.

---

## Tech Stack

- **Python** 3.12+
- **FastAPI** — HTTP API framework with async lifespan management
- **Uvicorn** (`uvicorn[standard]`) — ASGI server
- **PyMongo >= 4.13** — native async driver (`from pymongo import AsyncMongoClient`; no `motor` or sync `MongoClient`)
- **Pydantic v2 & pydantic-settings** — schema validation and typed `.env` configuration
- **python-dotenv** — environment loading for CLI scripts

---

## Project Structure

```text
Backend/
├── .env                    # Local secrets (git-ignored)
├── .env.example            # Template for environment variables
├── .gitignore              # Git ignore rules for backend
├── README.md               # This documentation
├── requirements.txt        # Python dependencies
├── app/
│   ├── __init__.py
│   ├── config.py           # Centralized Pydantic Settings
│   ├── main.py             # FastAPI app, lifespan, CORS, GET /health
│   ├── core/
│   │   └── __init__.py     # Reserved for future core utilities
│   ├── db/
│   │   ├── __init__.py
│   │   └── mongo.py        # Shared AsyncMongoClient & index setup
│   ├── routers/
│   │   └── __init__.py     # Reserved for future API routers
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── catalog.py      # RestaurantDoc & DishDoc Pydantic models
│   └── services/
│       └── __init__.py     # Reserved for future business logic services
├── data/
│   └── twiggy_genie_v1/    # Source dataset (restaurants, dishes, intents)
└── scripts/
    ├── __init__.py
    └── seed.py             # Idempotent async MongoDB seed script
```

---

## What Has Been Done

### 1. Project Configuration & Environment
- Created `requirements.txt` with pinned minimum versions for FastAPI, Uvicorn, PyMongo `>=4.13`, Pydantic v2, `pydantic-settings`, and `python-dotenv`.
- Created `.env.example` with:
  - `MONGODB_URI`
  - `MONGODB_DB_NAME=twiggy`
  - `APP_ENV=development`
  - `CORS_ORIGINS=http://localhost:5173,http://localhost:3000`
- Implemented `app/config.py` with `Settings(BaseSettings)` to load `.env`, expose typed config values via a shared `settings` instance, and parse comma-separated `CORS_ORIGINS` into a `list[str]` using `Annotated[list[str], NoDecode]` and a `@field_validator`.

### 2. Async MongoDB Lifecycle & Indexes
Implemented `app/db/mongo.py` using a single shared `AsyncMongoClient` and `AsyncDatabase` reference:
- `connect_db()` — validates `MONGODB_URI` is set, initializes `AsyncMongoClient`, and binds `MONGODB_DB_NAME`.
- `get_db()` — returns the initialized `AsyncDatabase` (raises `RuntimeError` if called before `connect_db()`).
- `close_db()` — cleanly closes the client and resets references.
- `ensure_indexes()` — idempotently creates:
  - `restaurants`: compound index `(city ASC, is_open ASC, rating DESC)`
  - `dishes`: compound index `(restaurant_id ASC, veg_type ASC, price ASC)`
  - `users`: unique sparse index on `email`
  - `order_confirmations`: TTL index on `expires_at` with `expireAfterSeconds=0`
  - `orders`: compound index `(user_id ASC, placed_at DESC)`

### 3. Catalog Schemas & Dataset Alignment
Implemented `app/schemas/catalog.py` using Pydantic v2 with `ConfigDict(populate_by_name=True)`:
- **`RestaurantDoc`**: uses string `id: str = Field(alias="_id")` (preserves `R001`–`R120`, no `ObjectId`), covering all 11/11 keys in `restaurants.json`.
- **`DishDoc`**: uses string `id: str = Field(alias="_id")` (preserves `D0001`–`D3000`, no `ObjectId`), covering all 10/10 keys in `dishes.json`.
  - Includes `@field_validator("allergens", mode="before")` to strip whitespace, lowercase entries, drop empty values, handle `None`/empty strings/delimited strings, and deduplicate values.
  - **`spice_level` constraint adjusted to `Field(ge=0, le=5)`** because 430 dishes in `data/twiggy_genie_v1/dishes.json` have `spice_level: 0`.
- Both models accept `"id"` (from JSON) or `"_id"` (from MongoDB) on input and serialize with `model_dump(by_alias=True)` so MongoDB stores `_id` as the original string ID.

### 4. FastAPI App & Health Endpoint
Implemented `app/main.py`:
- `@asynccontextmanager async def lifespan(app)`: connects to MongoDB Atlas, runs `ping`, ensures indexes on startup, and cleanly closes the connection on shutdown.
- `CORSMiddleware` configured from `settings.CORS_ORIGINS`.
- `GET /health`: pings MongoDB and returns:
  ```json
  {
    "status": "ok",
    "database": "connected",
    "restaurants_count": 120,
    "dishes_count": 3000
  }
  ```
  Returns HTTP `503` if the database health check fails.

### 5. Idempotent Seed Script
Implemented `scripts/seed.py` (`python -m scripts.seed`):
- Loads `.env` from `Backend/.env` and locates `restaurants.json` and `dishes.json` in `data/` or `data/twiggy_genie_v1/`.
- Validates every record with `RestaurantDoc.model_validate()` and `DishDoc.model_validate()`.
- Upserts records via `ReplaceOne({"_id": doc["_id"]}, doc, upsert=True)` using `bulk_write(..., ordered=False)` so re-running never creates duplicates.
- Calls `ensure_indexes()` after seeding and prints summary counts (`upserted`, `modified`, `matched`, `total_in_db`) plus sorted distinct allergen values.

### 6. Git Ignore Rules
Added `.gitignore` in `Backend/` to ignore:
- Environment & secret files (`.env`, `.env.*`, while keeping `.env.example`)
- Virtual environments (`.venv/`, `venv/`, `env/`, `ENV/`)
- Python bytecode, caches, and build artifacts (`__pycache__/`, `*.py[cod]`, `*.egg-info/`, `dist/`, `build/`)
- Test/lint/type-check caches (`.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `.coverage`, `htmlcov/`)
- Logs and temp files (`*.log`, `logs/`, `tmp/`)
- Editor and OS metadata (`.vscode/`, `.idea/`, `.DS_Store`, `Thumbs.db`, `Desktop.ini`)

---

## Verification Status

Verified locally in `Backend/.venv`:
- Installed dependencies: `fastapi 0.168.4`, `pymongo 4.20.3`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `uvicorn 0.58.0`.
- `Settings` comma-separated `CORS_ORIGINS` parsing passes.
- `DishDoc` allergen normalization and `"id"` / `"_id"` aliasing pass.
- All dataset keys match catalog schemas with zero missing keys (`restaurants.json`: 11/11, `dishes.json`: 10/10).
- Full dataset validation passes: **120 restaurants** (`R001`–`R120`) and **3,000 dishes** (`D0001`–`D3000`).
- Distinct normalized allergens found: `['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']`.
- `/health` route is registered on `app.main.app`.

Pending (requires your live MongoDB Atlas `MONGODB_URI` in `.env`):
- Running `python -m scripts.seed` twice against Atlas to confirm idempotency.
- Starting `uvicorn` and verifying `GET /health` returns HTTP `200`.

---

## Setup & Verification Commands (PowerShell)

```powershell
cd D:\projects\Twiggy\Backend

# 1. Activate virtual environment (or create it if needed)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Configure environment variables
Copy-Item .env.example .env
# Edit .env and set your real MONGODB_URI

# 3. Seed MongoDB twice to prove idempotency
python -m scripts.seed
python -m scripts.seed

# 4. Run the API server
uvicorn app.main:app --reload
```

In a second terminal:
```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```
