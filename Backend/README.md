# Twiggy Commerce API — Backend

FastAPI + Pydantic v2 + PyMongo native async (`AsyncMongoClient`) backend for the Twiggy Commerce API against **MongoDB Atlas**.

---

## Tech Stack & Why Each Choice Was Made

| Component | Choice | Why |
| --- | --- | --- |
| **Web Framework** | FastAPI | Typed request/response validation, OpenAPI `/docs`, async lifespan hooks, and clean dependency injection (`Depends`) |
| **ASGI Server** | Uvicorn (`uvicorn[standard]`) | High-performance async HTTP server with watchfiles reload for local dev |
| **MongoDB Driver** | `pymongo >= 4.13` (`AsyncMongoClient(..., tz_aware=True)`) | Official native async MongoDB driver (avoids deprecated `motor` and sync `MongoClient`); `tz_aware=True` prevents naive/aware UTC datetime comparison bugs |
| **Validation & Config** | Pydantic v2 + `pydantic-settings` | Fast v2 validation, strict `Literal` / alias handling, and typed `.env` loading |
| **JWT Auth** | `PyJWT` | Lightweight, actively maintained HS256 JWT encode/decode (`sub` + UTC `exp`) |
| **Password Hashing** | `bcrypt` (directly) | Direct `bcrypt.hashpw` / `bcrypt.checkpw` avoids `passlib` compatibility issues on Python 3.12+ and newer `bcrypt` releases |
| **Geo & ETA Math** | Pure Python `math` (Haversine + deterministic travel model) | Zero external dependency overhead; deterministic `ceil((km / 20) * 60) + 5` travel estimate keeps eval/ETA tests reproducible |
| **Server-Side Guardrails** | `app/core/guardrails.py` + service-layer enforcement | Deterministic Python validators shared across search, menus, cart, orders, and future `/mcp` tools so unsafe actions cannot bypass prompts |
| **Two-Step Order Confirmation** | SHA-256 `cart_hash` + 10-min TTL + atomic `find_one_and_update` | Prevents stale/modified carts, replay attacks, and race conditions without distributed locks |
| **Order Simulator** | Deterministic timestamp-driven state machine (`SIMULATOR_STAGES`) | Crash-proof and server-restart safe; avoids fragile in-memory `asyncio.sleep()` loops |
| **Test Suite** | `pytest` + `pytest-asyncio` + `httpx.AsyncClient` + `mcp.ClientSession` (`streamablehttp_client`) | Runs REST integration tests via `ASGITransport` and real end-to-end MCP tests over TCP against an in-process Uvicorn server backed by `twiggy_test` |
| **Env Loading** | `python-dotenv` | Loads `Backend/.env` reliably when running standalone CLI scripts (`python -m scripts.seed`) |
| **MCP Server** | `mcp >= 1.14.0, < 2.0.0` (`FastMCP`, Streamable HTTP) | Official Python MCP SDK mounted at `/mcp` (`stateless_http=True`, `json_response=True`) with per-request `ContextVar` JWT isolation via `MCPBearerAuthMiddleware` |
| **MCP Tool Schemas & Errors** | Pydantic v2 `Annotated[..., Field(...)]` + `structured_output=True` + `MCPErrorPayload` | Exposes full JSON input/output schemas to MCP clients, reuses Phase 1 services directly without duplicating guardrails, and converts `TwiggyError` subclasses into compact JSON `isError=True` results without stack traces |
| **Agent Orchestration** | `langgraph` (`StateGraph` + `ToolNode`, `recursion_limit=15`) | Explicit cyclic `agent <-> tools` loop with native `astream_events(..., version="v2")` token & tool streaming and hard step-cap protection against infinite loops |
| **MCP Client Bridge** | `langchain-mcp-adapters` (`MultiServerMCPClient`) | Connects Genie directly to our live `/mcp` Streamable HTTP endpoint using the user's exact `Authorization: Bearer <token>` header (using `await client.get_tools()`, avoiding the deprecated `async with MultiServerMCPClient(...)` pattern) |
| **Configurable LLM Layer** | `langchain-google-genai` + `langchain-openai` (`get_chat_model`) | `.env`-driven `LLM_PROVIDER` (`gemini`, `openai`, `groq`, `openrouter`, `nvidia`), `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` with `streaming=True` and per-1M-token USD cost estimation (`estimate_cost_usd`) |
| **Code-Level Agent Guardrails** | `app/agent/tool_guard.py` (`wrap_mcp_tools`) | Wraps loaded MCP tools to sandbox untrusted merchant `description` fields (`[MERCHANT_DESCRIPTION_DATA_ONLY: ...]`, stripping/logging injections) and enforce a code-level turn-gate + `> ₹2,000` second-confirmation gate on `place_order` |
| **Chat Persistence & SSE** | MongoDB `chat_sessions` + FastAPI `StreamingResponse` (`text/event-stream`) | Persists per-user chat history, derived titles, and `session_state` (`pending_confirmation_id`, `pending_total`, `high_value_warned`) scoped strictly by `user_id`, while streaming tokens, tool events, live `cart_updated`, and `order_placed` SSE frames |
| **Live Order Tracking SSE** | `GET /api/orders/{order_id}/stream` (polling `order_service.track_order` every 2s) | Reuses the deterministic timestamp simulator to emit `order_status` updates on change (plus ~10s `: ping` heartbeats) and auto-closes at `DELIVERED` or `CANCELLED` |

---

## Project Structure

```text
Backend/
├── .env                    # Local secrets (git-ignored)
├── .env.example            # Template for environment variables
├── .gitignore              # Git ignore rules for backend
├── pytest.ini              # Pytest config (session async loop + pythonpath)
├── README.md               # Architecture, flows, and setup documentation
├── requirements.txt        # Python dependencies (runtime + test)
├── app/
│   ├── __init__.py
│   ├── config.py           # Centralized Pydantic Settings (DB, CORS, JWT, LLM_*, MCP_SERVER_URL)
│   ├── main.py             # FastAPI app, AsyncExitStack lifespan, CORS, TwiggyError handler, routers, /health, & /mcp mount
│   ├── agent/
│   │   ├── __init__.py     # Genie AI Agent package marker
│   │   ├── llm.py          # Configurable streaming LLM factory (gemini/openai/groq/openrouter) + estimate_cost_usd()
│   │   ├── prompts.py      # build_system_prompt(): live profile, G2 past-order memory, ask-vs-act policy, injection defense
│   │   ├── tool_guard.py   # Untrusted merchant description sandboxing + code-level place_order turn & >₹2,000 gates
│   │   └── genie.py        # LangGraph StateGraph <-> ToolNode loop, stream_genie_turn(), & run_genie_turn()
│   ├── core/
│   │   ├── __init__.py
│   │   ├── exceptions.py   # TwiggyError hierarchy mapped to structured JSON errors
│   │   ├── geo.py          # City coords, haversine_km(), travel & ETA estimation
│   │   ├── guardrails.py   # Allergen/diet normalization, safety flags, & hard enforcement validators
│   │   └── security.py     # bcrypt hashing/verification + PyJWT HS256 token helpers
│   ├── db/
│   │   ├── __init__.py
│   │   └── mongo.py        # Shared tz-aware AsyncMongoClient lifecycle + ensure_indexes()
│   ├── mcp/
│   │   ├── __init__.py
│   │   ├── auth.py         # MCPBearerAuthMiddleware & current_mcp_user_var ContextVar isolation
│   │   ├── errors.py       # MCPErrorPayload, raise_mcp_tool_error(), & @mcp_tool_errors wrapper
│   │   ├── server.py       # FastMCP (stateless Streamable HTTP at /mcp), tool registration, & get_mcp_asgi_app()
│   │   ├── tools_cart.py   # add_to_cart, view_cart, update_cart_item, remove_from_cart, clear_cart
│   │   ├── tools_catalog.py # search_restaurants & get_menu calling catalog_service directly
│   │   └── tools_orders.py # preview_order, place_order, track_order, cancel_order
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── auth.py         # /api/auth/signup, /api/auth/login, /api/profile, /api/eval/token
│   │   ├── cart.py         # /api/cart & /api/cart/items CRUD endpoints
│   │   ├── chat.py         # POST /api/chat (SSE), GET/DELETE /api/chat/sessions*
│   │   ├── deps.py         # Bearer JWT auth dependencies (get_current_user, get_bearer_token)
│   │   ├── orders.py       # /api/orders/preview, /api/orders, /{id}, /{id}/stream (SSE), /{id}/cancel
│   │   └── restaurants.py  # GET /api/restaurants & GET /api/restaurants/{id}/menu
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py         # Auth/profile request & response models + diet/email validators
│   │   ├── cart.py         # AddToCartRequest, UpdateCartItemRequest, CartItemResponse, CartResponse
│   │   ├── catalog.py      # DB docs (RestaurantDoc, DishDoc) & search/menu response schemas
│   │   ├── chat.py         # ChatRequest, ChatMessage, ChatSessionSummary, ChatSessionDetail
│   │   └── order.py        # OrderStatus, OrderPreviewResponse, PlaceOrderRequest, OrderResponse, OrderListResponse
│   └── services/
│       ├── __init__.py
│       ├── auth_service.py    # Auth & profile business logic (REST + future /mcp)
│       ├── cart_service.py    # Guardrailed cart logic & server-side pricing/ETA (REST + future /mcp)
│       ├── catalog_service.py # Restaurant search, ETA, safety & menu logic (REST + future /mcp)
│       ├── chat_service.py    # User-scoped MongoDB chat_sessions persistence & session CRUD
│       └── order_service.py   # Two-step confirmation, order placement, simulator, history & cancel
├── data/
│   └── twiggy_genie_v1/    # Source dataset (120 restaurants, 3,000 dishes, 40 intents)
├── scripts/
│   ├── __init__.py
│   └── seed.py             # Idempotent async MongoDB seed script
└── tests/
    ├── conftest.py                     # Session-seeded twiggy_test DB, shared mcp_server_url Uvicorn fixture, cleanup, AsyncClient
    ├── test_eval_token_and_auth.py     # Eval token, signup/login, profile, & cross-user isolation
    ├── test_catalog.py                 # Search filters, sorting, menu IDs, ETA, & safety flags
    ├── test_chat_and_streams.py        # chat_sessions index, SSE /api/chat persistence/isolation, & /api/orders/{id}/stream
    ├── test_genie_agent.py             # Genie LLM factory, prompts, tool_guard sandboxing/turn-gates, & live /mcp agent flow
    ├── test_guardrails.py              # Allergen, diet matrix, closed restaurant, single-rest, & high-value traps
    ├── test_orders_and_confirmation.py # Preview/place, replay/expiry/tamper blocks, simulator, & cancel
    └── test_mcp_server.py              # End-to-end Streamable HTTP MCP tests via mcp.ClientSession + in-process Uvicorn
```

---

## Flow of File Executions

### 1. Application Startup Flow (`uvicorn app.main:app` or `python -m app.main`)
1. **`app/main.py`** loads `settings` from **`app/config.py`**, initializes `FastAPI` with an `AsyncExitStack`-backed `lifespan`, attaches `CORSMiddleware` (exposing `Mcp-Session-Id` for browser MCP Inspector), registers the `TwiggyError` JSON handler from **`app/core/exceptions.py`**, includes `auth_router`, `restaurants_router`, `cart_router`, and `orders_router`, defines `/health`, and mounts **`app/mcp/server.py` → `get_mcp_asgi_app()`** at `"/"` last so `POST /mcp` hits without a `307` redirect.
2. `lifespan()` calls **`app/db/mongo.py` → `connect_db()`** (creating the shared `AsyncMongoClient(..., tz_aware=True)`), runs `ping`, executes **`ensure_indexes(db)`** (`restaurants`, `dishes`, `users`, `order_confirmations` TTL, `orders`), registers `close_db()`, and enters **`mcp.session_manager.run()`**.
3. On shutdown, `AsyncExitStack` exits `mcp.session_manager.run()` cleanly and calls **`close_db()`**.

### 2. Seeding Flow (`python -m scripts.seed`)
1. **`scripts/seed.py`** loads `Backend/.env`, reads `restaurants.json` (`R001`–`R120`) and `dishes.json` (`D0001`–`D3000`), validates every document through **`app/schemas/catalog.py`** (normalizing allergens via **`app/core/guardrails.py`**), upserts idempotently via `ReplaceOne` + `bulk_write`, and calls **`ensure_indexes(db)`**.

### 3. Auth & Eval Token Flow (`POST /api/auth/*`, `POST /api/eval/token`)
1. **`app/routers/auth.py`** validates payloads via **`app/schemas/auth.py`** and delegates to **`app/services/auth_service.py`**.
2. **`auth_service.py`** resolves missing coordinates via **`app/core/geo.py`**, hashes/verifies passwords and signs JWTs via **`app/core/security.py`**, and stores users in `db["users"]` (eval users omit `email` so MongoDB's unique sparse index never collides).

### 4. Catalog & Guardrailed Cart Flow (`GET /api/restaurants*`, `/api/cart*`)
1. **`app/routers/deps.py` → `get_current_user`** extracts the Bearer JWT, decodes `user_id` strictly from `sub`, and loads the fresh user profile from MongoDB.
2. **`app/routers/restaurants.py`** → **`app/services/catalog_service.py`**: filters restaurants/menus, calculates `haversine_km` & ETA via **`app/core/geo.py`**, and flags dish safety via **`app/core/guardrails.py` → `evaluate_dish_safety()`**.
3. **`app/routers/cart.py`** → **`app/services/cart_service.py`**: enforces `enforce_restaurant_open()`, `enforce_dish_safety()`, and single-restaurant cart isolation before saving `{dish_id, quantity}` in `db["carts"]`; always hydrates live prices, `DELIVERY_FEE = 30.0`, ETA, and `requires_high_value_confirmation` (`total > 2000.0`) from MongoDB.

### 5. Two-Step Order Confirmation, Simulator & Cancellation Flow (`/api/orders*`)
1. **Preview (`POST /api/orders/preview`)**:
   - **`app/routers/orders.py`** authenticates via `get_current_user` and calls **`app/services/order_service.py` → `preview_order()`**.
   - Loads cart (raises `ValidationDomainError` `EMPTY_CART` if empty), re-fetches live restaurant & dishes from MongoDB, re-runs `enforce_restaurant_open` and `enforce_dish_safety` on every item, computes `compute_cart_hash(restaurant_id, items)` (SHA-256), generates `conf_<hex>` with `expires_at = now + 10 min`, attaches high-value/budget warnings, and inserts into `db["order_confirmations"]` (auto-cleaned by MongoDB's TTL index).
2. **Place Order (`POST /api/orders`)**:
   - **`order_service.py` → `place_order(db, user, confirmation_id, confirm_high_value)`**:
     - Verifies `order_confirmations` doc exists for `user_id` (`INVALID_CONFIRMATION_ID`), is unused (`CONFIRMATION_ALREADY_USED`), and is unexpired (`CONFIRMATION_EXPIRED`).
     - Re-loads & hydrates current cart and verifies `compute_cart_hash` matches `conf["cart_hash"]` (`CART_MODIFIED_AFTER_PREVIEW`).
     - Re-runs `enforce_restaurant_open` and `enforce_dish_safety` for every item.
     - Enforces high-value check: if `total > 2000` and `not confirm_high_value`, raises `HighValueConfirmationRequiredError` (`HIGH_VALUE_CONFIRMATION_REQUIRED`) **without** marking the confirmation used so the user can re-confirm and retry.
     - Atomically claims the token via `find_one_and_update(..., used=False -> used=True)`, inserts `ORD_<hex>` into `db["orders"]` (`status="PLACED"`), and deletes the user's cart.
3. **Track & History (`GET /api/orders/{order_id}`, `GET /api/orders`)**:
   - **`_sync_order_status()`** compares `utcnow() - placed_at` against `SIMULATOR_STAGES`:
     - `0s`: `PLACED` → `15s`: `ACCEPTED` → `45s`: `PREPARING` → `90s`: `OUT_FOR_DELIVERY` → `150s`: `DELIVERED`
   - Appends any reached stages to `status_history` with deterministic timestamps (`placed_at + threshold`), persists changes to MongoDB if updated, and skips terminal states (`DELIVERED`, `CANCELLED`).
4. **Cancel (`POST /api/orders/{order_id}/cancel`)**:
   - Runs `_sync_order_status()` first to verify the true current stage; only allows cancellation when `status in ("PLACED", "ACCEPTED")`, otherwise raises `ConflictError` (`409`, `ORDER_CANNOT_BE_CANCELLED`).

### 6. Automated Test Execution Flow (`pytest -v`)
1. **`pytest.ini`** sets `pythonpath = .`, `asyncio_mode = auto`, and session-scoped event loops so `AsyncMongoClient` shares one loop across all fixtures and async tests.
2. **`tests/conftest.py`** (`test_db`, session-scoped) connects to **`twiggy_test`** (refusing to run if `TEST_MONGODB_DB_NAME` matches the dev DB or lacks `"test"`), seeds `restaurants` (120) and `dishes` (3,000) once via `load_and_validate_catalog()`, creates indexes via `ensure_indexes()`, and overrides `app.dependency_overrides[get_db]`.
3. `clean_mutable_collections` (`autouse=True`) wipes `users`, `carts`, `orders`, and `order_confirmations` before and after every test.
4. `client` creates `httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")` for REST tests, while **`tests/test_mcp_server.py`** binds a free localhost port with an in-process `uvicorn.Server` (backed by `twiggy_test`) and exercises `/mcp` over real HTTP via **`mcp.ClientSession`** + **`streamablehttp_client`**.

### 7. Remote Streamable HTTP MCP Flow (`POST /mcp`)
1. **`app/mcp/server.py`** configures `FastMCP` with `stateless_http=True`, `json_response=True`, `streamable_http_path="/mcp"`, and `TransportSecuritySettings(enable_dns_rebinding_protection=False)`, registers all 11 tools via **`register_catalog_tools(mcp)`**, **`register_cart_tools(mcp)`**, and **`register_order_tools(mcp)`**, and wraps `mcp.streamable_http_app()` with **`MCPBearerAuthMiddleware`**.
2. **`app/mcp/auth.py` → `MCPBearerAuthMiddleware`** intercepts HTTP requests whose `scope["path"]` starts with `/mcp` (allowing `OPTIONS` preflight through), extracts `Authorization: Bearer <token>`, decodes `user_id` via `decode_access_token()`, and fetches the user from `get_db()["users"]`.
3. Missing, malformed, expired, or unknown-user tokens receive an immediate `401` JSON response (`{"error_code": "UNAUTHORIZED", "message": "Valid Bearer token required for /mcp"}`).
4. Valid requests bind `user_doc` into `current_mcp_user_var` (`ContextVar`), await the inner `FastMCP` ASGI app inside `try`, and always reset the `ContextVar` token in `finally` for concurrency-safe user isolation.
5. **Catalog, Cart & Order Tool Execution (`app/mcp/tools_catalog.py`, `app/mcp/tools_cart.py`, `app/mcp/tools_orders.py`, `app/mcp/errors.py`)**:
   - Each tool reads `db = get_db()` and `user = get_current_mcp_user()` and delegates directly to **`app/services/catalog_service.py`**, **`app/services/cart_service.py`**, or **`app/services/order_service.py`**—preserving exact dataset IDs (`R001`–`R120`, `D0001`–`D3000`), server-side guardrails, and timestamp-driven order status simulation (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`).
   - `preview_order` validates cart guardrails and issues a short-lived `confirmation_id` (`conf_...`) + high-value/budget warnings; `place_order` requires that `confirmation_id` (plus `confirm_high_value=True` when total > ₹2,000), verifies the SHA-256 `cart_hash`, atomically marks it used, creates `ORD_...`, and clears the cart.
   - Restaurant `description` fields remain plain data strings inside `RestaurantSearchItem` and are never interpolated into prompts or instructions.
   - `@mcp_tool_errors` catches any `TwiggyError` (`AllergenViolationError`, `DietViolationError`, `RestaurantClosedError`, `ConflictError`, `NotFoundError`, `ConfirmationError`, `HighValueConfirmationRequiredError`, etc.) and calls `raise_mcp_tool_error()` to emit a compact JSON `MCPErrorPayload` (`ok=False`, `error_code`, `message`, `details`) via `ValueError` (serialized by FastMCP as `isError=True` without raw tracebacks).

### 8. Genie AI Agent Execution Flow (`app/agent/`)
1. **Entry (`app/agent/genie.py`)**:
   - Callers invoke `stream_genie_turn(db, user, bearer_token, messages, session_state)` (yielding `token`, `tool_start`, `tool_end`, and `turn_complete` events) or `run_genie_turn(...)` (returning the final `turn_complete` dict with `assistant_text`, `tool_calls`, `updated_session_state`, and token/latency/cost `metrics`).
   - `_normalize_messages()` converts dict or `BaseMessage` history to LangChain messages and extracts `latest_user_message`.
2. **Profile + Preference Memory + Prompting (`app/agent/prompts.py`)**:
   - `_load_past_orders()` queries the user's last 5 orders from `db["orders"]` (G2 Preference Memory) without bypassing `/mcp` for catalog/cart/order actions.
   - `build_system_prompt(user, past_orders, guard_state)` injects live user constraints (`city`, `diet`, `allergens`, `budget`), recent restaurant/dish favorites, pending confirmation state, the 5-rule Ask-vs-Act policy (clarify once only if genuinely ambiguous; act immediately when actionable; multi-turn cart edits; mandatory `preview_order` summary before `place_order`; dedicated second confirmation when `total > ₹2,000`), and prompt-injection defense rules.
3. **Remote `/mcp` Tool Loading & Guardrail Wrapping (`app/agent/tool_guard.py`)**:
   - `_load_guarded_mcp_tools()` instantiates `MultiServerMCPClient({"twiggy": {"transport": "streamable_http", "url": settings.MCP_SERVER_URL, "headers": {"Authorization": "Bearer <token>"}}})` and awaits `client.get_tools()`.
   - `wrap_mcp_tools()` wraps every loaded tool in a `StructuredTool` calling `orig_tool.ainvoke(..., config={"callbacks": []})` (suppressing duplicate nested callback events):
     - **Untrusted-data sandboxing:** `search_restaurants` and `get_menu` responses have restaurant `description` fields sanitized (stripping & logging obvious injection directives) and wrapped in `[MERCHANT_DESCRIPTION_DATA_ONLY: ...]`.
     - **Code-level `place_order` turn-gate & high-value gate:** `preview_order` records `preview_called_this_turn = True`, `pending_confirmation_id`, and `pending_total` (cart-mutating tools clear pending confirmation). Any `place_order` call in the same turn as `preview_order`, without a pending preview, or without explicit approval in `latest_user_message` is blocked before hitting `/mcp` (`BLOCKED BY SAFETY GUARDRAIL`). If `pending_total > 2000` and `high_value_warned` is `False`, `place_order` is blocked once, `high_value_warned` flips to `True`, and the model is instructed to request a dedicated second confirmation.
4. **LLM & Graph Execution (`app/agent/llm.py`, `app/agent/genie.py`)**:
   - `get_chat_model()` builds a `streaming=True` `ChatGoogleGenerativeAI` or `ChatOpenAI` instance from `settings.LLM_PROVIDER` (`gemini`, `openai`, `groq`, `openrouter`, `nvidia`), `LLM_MODEL`, `LLM_API_KEY`, and `LLM_BASE_URL`.
   - `build_genie_graph()` compiles a `StateGraph(GenieGraphState)` (`START -> agent -> conditional(tools | END) -> ToolNode -> agent`) and executes `astream_events(..., config={"recursion_limit": 15}, version="v2")`, tracking input/output tokens and computing `estimate_cost_usd()`.

### 9. Chat SSE Streaming & Persistence Flow (`POST /api/chat`, `/api/chat/sessions*`)
1. **`app/routers/deps.py` → `get_bearer_token`** extracts the caller's exact raw JWT from `Authorization: Bearer <token>`, alongside `get_current_user`.
2. **`app/routers/chat.py` → `chat_stream()`** validates `ChatRequest` (`app/schemas/chat.py`) and calls **`app/services/chat_service.py` → `get_or_create_session(db, current_user.id, session_id)`** before opening the stream (generating `chat_<hex>` or verifying `user_id` ownership—returning `404` for cross-user access).
3. Inside `StreamingResponse(..., media_type="text/event-stream")`:
   - Emits `{"type": "session", "session_id": ...}` first.
   - Calls **`stream_genie_turn()`** with the full persisted message history + new user message, current `session_state`, and raw `bearer_token` (so Genie's `MultiServerMCPClient` hits `/mcp` as that user).
   - Forwards `token`, `tool_start`, and `tool_end` frames (`data: <json>\n\n`). Whenever `tool_end` succeeds for `add_to_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`, `preview_order`, or `place_order`, fetches fresh **`cart_service.get_cart()`** and emits `{"type": "cart_updated", "cart": ...}`; on `place_order` success, also emits `{"type": "order_placed", "order": ...}`.
   - On `turn_complete`, calls **`chat_service.append_turn()`** to persist both `user` and `assistant` messages, `tool_calls`, updated `session_state`, and a short `title` derived from the first user message into `db["chat_sessions"]` (indexed on `(user_id, updated_at DESC)`), then emits `{"type": "done", "session_id": ..., "metrics": ...}`. Exceptions inside the stream emit `{"type": "error", "message": ...}` gracefully.
4. `GET /api/chat/sessions`, `GET /api/chat/sessions/{session_id}`, and `DELETE /api/chat/sessions/{session_id}` enforce strict `user_id` filtering in **`chat_service.py`**.

### 10. Live Order Status SSE Stream Flow (`GET /api/orders/{order_id}/stream`)
1. **`app/routers/orders.py` → `stream_order_status()`** verifies ownership by calling **`order_service.track_order(db, current_user, order_id)`** before starting the SSE stream (`404` if missing or owned by another user).
2. Immediately emits `{"type": "order_status", "order": ...}` on connect, then polls `order_service.track_order()` every 2 seconds (checking `await request.is_disconnected()`), emitting a new `order_status` event whenever `status` transitions (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` / `CANCELLED`) and a `: ping\n\n` heartbeat comment every ~10 seconds of idle polling.
3. Automatically closes the stream once `status` reaches `DELIVERED` or `CANCELLED`.

---

## Implemented Endpoints & MCP Tools

- `GET /health` — MongoDB ping + `restaurants` & `dishes` counts.
- `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/eval/token` — Auth & eval token minting.
- `GET /api/profile`, `PATCH /api/profile` *(Bearer)* — View/update user profile.
- `GET /api/restaurants`, `GET /api/restaurants/{restaurant_id}/menu` *(Bearer)* — Search, ETA, & safety-annotated menus.
- `GET/DELETE /api/cart`, `POST/PATCH/DELETE /api/cart/items*` *(Bearer)* — Guardrailed per-user cart.
- `POST /api/orders/preview` *(Bearer)* — Preview cart & issue 10-minute confirmation token.
- `POST /api/orders` *(Bearer)* — Place order (`201`) with `confirmation_id` & optional `confirm_high_value`.
- `GET /api/orders` *(Bearer)* — List user's orders newest-first (auto-synced).
- `GET /api/orders/{order_id}` *(Bearer)* — Track single order (auto-synced).
- `GET /api/orders/{order_id}/stream` *(Bearer)* — Real-time SSE order status stream (emits `order_status` on transitions, `: ping` heartbeats, auto-closes on `DELIVERED` / `CANCELLED`).
- `POST /api/orders/{order_id}/cancel` *(Bearer)* — Cancel order (`PLACED` / `ACCEPTED` only).
- `POST /api/chat` *(Bearer)* — SSE chat stream backed by Genie AI Agent + MongoDB `chat_sessions` persistence (`session`, `token`, `tool_start`, `tool_end`, `cart_updated`, `order_placed`, `done`, `error`).
- `GET /api/chat/sessions`, `GET /api/chat/sessions/{session_id}`, `DELETE /api/chat/sessions/{session_id}` *(Bearer)* — User-scoped chat session history management.
- `POST /mcp` *(Bearer)* — Remote Streamable HTTP MCP endpoint (`stateless_http=True`, `json_response=True`, `OPTIONS` CORS preflight enabled) exposing:
  - Catalog tools: `search_restaurants`, `get_menu`
  - Cart tools: `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`
  - Order tools: `preview_order`, `place_order`, `track_order`, `cancel_order`

---

## Verification Status

Verified against live MongoDB Atlas **`twiggy_test`** (`Backend\.venv\Scripts\pytest.exe -v`):
- **`24 passed in 36.35s`** across all 7 integration suites (plus **`3 passed in 14.92s`** standalone on `pytest -v tests/test_chat_and_streams.py`):
  - `tests/test_eval_token_and_auth.py` (3 tests): eval token provisioning & normalization, signup/login/duplicate email/profile update, cross-user isolation across cart, `confirmation_id`, and orders.
  - `tests/test_catalog.py` (2 tests): city/cuisine/price/rating/ETA/`only_open` search filters & sorting, `R001` menu IDs (`D0001` etc.), ETA math, veg/Jain/allergen `is_safe_for_user` flags, and `404 NOT_FOUND`.
  - `tests/test_chat_and_streams.py` (3 tests): `chat_sessions` `(user_id, updated_at)` index, 2-turn `POST /api/chat` SSE streaming (`session`, `token`, `tool_start`, `tool_end`, `cart_updated`, `order_placed`, `done`, `error`) + MongoDB persistence + cross-user `404` isolation + session CRUD, and `GET /api/orders/{order_id}/stream` live transition to `DELIVERED`.
  - `tests/test_genie_agent.py` (4 tests): `estimate_cost_usd` & multi-provider `get_chat_model` factory, `build_system_prompt` profile/memory/policy/defense injection, `tool_guard` merchant description sandboxing + same-turn/`> ₹2,000` `place_order` blocks, and 2-turn `stream_genie_turn` / `run_genie_turn` end-to-end execution over real `/mcp` Streamable HTTP.
  - `tests/test_guardrails.py` (5 tests): peanut `ALLERGEN_VIOLATION`, `jain`/`veg`/`eggetarian` `DIET_VIOLATION` matrix, closed restaurant `RESTAURANT_CLOSED`, single-restaurant `409 DIFFERENT_RESTAURANT` + `replace_cart=True`, and `> ₹2,000` `HIGH_VALUE_CONFIRMATION_REQUIRED` + `confirm_high_value=True`.
  - `tests/test_orders_and_confirmation.py` (3 tests): happy path (`preview -> place -> cart cleared -> track`), fake/reused/expired/tampered confirmation rejections, timestamp-driven simulator (`ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`), and `PLACED` cancel vs `409 ORDER_CANNOT_BE_CANCELLED` in `PREPARING`.
  - `tests/test_mcp_server.py` (4 tests, real Streamable HTTP over in-process Uvicorn + `mcp.ClientSession` / `streamablehttp_client`):
    1. `test_mcp_authentication_and_cors`: `/health` `200`, missing/garbage/expired Bearer token `401`, `OPTIONS /mcp` CORS preflight.
    2. `test_mcp_tool_contract_and_schemas`: `session.list_tools()` confirms all 8 required tools with non-empty `inputSchema` & `outputSchema`.
    3. `test_mcp_full_ordering_happy_path`: `POST /api/eval/token` → `search_restaurants` → `get_menu(R001)` → `add_to_cart(D0001)` → `view_cart` → `preview_order` → `place_order` → `track_order` → `cancel_order` + `ContextVar` cleanup.
    4. `test_mcp_guardrail_traps_and_isolation`: `ALLERGEN_VIOLATION`, `DIET_VIOLATION` (Jain), `RESTAURANT_CLOSED`, `INVALID_CONFIRMATION_ID`, `CONFIRMATION_ALREADY_USED`, `CART_MODIFIED_AFTER_PREVIEW`, `HIGH_VALUE_CONFIRMATION_REQUIRED` + `confirm_high_value=True`, and User B cart/confirmation isolation.

---

## Setup & Test Commands

```powershell
cd D:\projects\Twiggy\Backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Run full integration test suite against isolated twiggy_test DB
pytest -v

# Seed dev database (idempotent)
python -m scripts.seed

# Start server (default port 8000, or run `python -m app.main` for port 8880)
uvicorn app.main:app --reload --port 8080
```

### Test Two-Step Order Flow (`curl.exe`, port `8880`)
```bash
# 1. Mint token, add safe dish D0001
curl.exe -X POST http://127.0.0.1:8880/api/eval/token \
  -H "Content-Type: application/json" \
  -d "{\"diet\": \"veg\", \"allergens\": [\"peanuts\"], \"city\": \"Bengaluru\", \"budget\": 500}"

curl.exe -X POST http://127.0.0.1:8880/api/cart/items \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d "{\"dish_id\": \"D0001\", \"quantity\": 1}"

# 2. Preview order (returns confirmation_id)
curl.exe -X POST http://127.0.0.1:8880/api/orders/preview \
  -H "Authorization: Bearer <TOKEN>"

# 3. Place order using confirmation_id
curl.exe -X POST http://127.0.0.1:8880/api/orders \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d "{\"confirmation_id\": \"<CONFIRMATION_ID>\", \"confirm_high_value\": false}"

# 4. Track order (status advances automatically at 15s, 45s, 90s, 150s)
curl.exe http://127.0.0.1:8880/api/orders/<ORDER_ID> \
  -H "Authorization: Bearer <TOKEN>"
```

### Verify Remote Streamable HTTP MCP Endpoint (`curl.exe`, port `8880`)
```bash
# 1. Verify /health still returns 200
curl.exe -i http://127.0.0.1:8880/health

# 2. Verify POST /mcp without Bearer token returns 401 UNAUTHORIZED
curl.exe -i -X POST http://127.0.0.1:8880/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2025-03-26\",\"capabilities\":{},\"clientInfo\":{\"name\":\"curl-check\",\"version\":\"1.0\"}}}"

# 3. Mint eval token and call POST /mcp initialize (returns 200 OK directly, no 307 redirect)
curl.exe -X POST http://127.0.0.1:8880/api/eval/token \
  -H "Content-Type: application/json" \
  -d "{\"diet\":\"veg\",\"allergens\":[\"peanuts\"],\"city\":\"Bengaluru\",\"budget\":500}"

curl.exe -i -X POST http://127.0.0.1:8880/mcp \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2025-03-26\",\"capabilities\":{},\"clientInfo\":{\"name\":\"curl-check\",\"version\":\"1.0\"}}}"
```

### Verify Live with MCP Inspector (`npx @modelcontextprotocol/inspector`)
1. Start the Twiggy backend server on port `8880`:
   ```powershell
   cd D:\projects\Twiggy\Backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8880
   ```
2. Mint a Bearer JWT via `POST /api/eval/token` (copy the returned `token`):
   ```powershell
   curl.exe -X POST http://127.0.0.1:8880/api/eval/token `
     -H "Content-Type: application/json" `
     -d "{\"diet\":\"veg\",\"allergens\":[\"peanuts\"],\"city\":\"Bengaluru\",\"budget\":500}"
   ```
3. Launch MCP Inspector in a separate terminal:
   ```powershell
   npx @modelcontextprotocol/inspector
   ```
4. In the MCP Inspector UI:
   - Set **Transport Type** to `Streamable HTTP`.
   - Set **URL** to `http://127.0.0.1:8880/mcp`.
   - Under **Authentication / Custom Headers**, add header `Authorization` with value `Bearer <TOKEN>`.
   - Click **Connect**, then inspect **Tools** (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`, etc.) and run tool calls interactively.

### Cursor / Claude Desktop Configuration (`mcpServers`)
```json
{
  "mcpServers": {
    "twiggy-commerce": {
      "url": "http://127.0.0.1:8880/mcp",
      "headers": {
        "Authorization": "Bearer <TOKEN_FROM_POST_API_EVAL_TOKEN>"
      }
    }
  }
}
```

### Verify Genie Agent 2-Turn Flow Live (`run_genie_turn` against running server)
Ensure `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, and `MCP_SERVER_URL=http://127.0.0.1:8000/mcp` are set in `Backend/.env`, start the server on port `8000` (`uvicorn app.main:app --host 127.0.0.1 --port 8000`), and run:
```powershell
cd D:\projects\Twiggy\Backend
.\.venv\Scripts\python.exe -c "import asyncio, httpx; from app.db.mongo import connect_db, close_db; from app.agent.genie import run_genie_turn
async def main():
    db = await connect_db()
    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8000') as http:
            tok = (await http.post('/api/eval/token', json={'diet':'veg','allergens':['peanuts'],'city':'Bengaluru','budget':500})).json()['token']
            user = (await http.get('/api/profile', headers={'Authorization': f'Bearer {tok}'})).json()
        msgs = [{'role': 'user', 'content': 'find me a veg dish under ₹300'}]
        t1 = await run_genie_turn(db, user, tok, msgs, session_state={})
        print('TURN 1:', t1['assistant_text'], '\nMETRICS:', t1['metrics'])
        msgs += [{'role': 'assistant', 'content': t1['assistant_text']}, {'role': 'user', 'content': 'yes'}]
        t2 = await run_genie_turn(db, user, tok, msgs, session_state=t1['updated_session_state'])
        print('TURN 2:', t2['assistant_text'], '\nMETRICS:', t2['metrics'])
    finally:
        await close_db()
asyncio.run(main())"
```

### Verify Live SSE Output from `POST /api/chat` (`curl -N`)
Start the server (`uvicorn app.main:app --host 127.0.0.1 --port 8000`), mint a token via `POST /api/eval/token`, and stream `POST /api/chat`:
```bash
# 1. Mint Bearer token
curl -s -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'

# 2. Stream Genie SSE events in real time
curl -N -X POST http://127.0.0.1:8000/api/chat \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"message":"find me a veg dish under ₹300"}'
```
