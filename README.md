# Twiggy Genie

Full-stack guardrailed AI food-ordering platform built with **FastAPI + MongoDB Atlas + Streamable HTTP MCP + LangGraph** (`Backend/`) and **React + Vite + Tailwind CSS** (`frontend/`), packaged into a single-origin Docker deployment.

## Live Deployment
- **Genie Web App**: https://twiggygenie-0f6f.onrender.com/
- **Health Check**: https://twiggygenie-0f6f.onrender.com/health
- **Remote MCP Endpoint**: `POST https://twiggygenie-0f6f.onrender.com/mcp` *(Streamable HTTP, `Authorization: Bearer <token>`)*
- **Eval / Test Token Endpoint**: `POST https://twiggygenie-0f6f.onrender.com/api/eval/token`

## Documentation
- System architecture, diagrams, data model, trade-offs, and walkthrough notes: [ARCHITECTURE.md](ARCHITECTURE.md)
- Backend API, MCP server, LangGraph Genie agent, SSE streams, and pytest suites: [Backend/README.md](Backend/README.md)
- Frontend auth shell, profile editor, SSE client, and live cart/order workspace: [frontend/README.md](frontend/README.md)

---

## Test Logins & Instant Access

### 1. In the Live Web UI (Incognito-Ready)
Open https://twiggygenie-0f6f.onrender.com/ and click any **Instant Demo Profile** card (provisions an isolated user via `POST /api/eval/token` in one click), or register a custom account via **Create Account**:
- **Veg + No Peanuts** (`Bengaluru`, `₹500` budget)
- **Strict Jain Profile** (`Mumbai`, `₹600` budget)
- **Non-Veg + Dairy-Free** (`Hyderabad`, `₹750` budget)

### 2. Automated Test / MCP Bearer Token (`POST /api/eval/token`)
```bash
curl -X POST https://twiggygenie-0f6f.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```
Returns `{"token": "..."}` usable directly as `Authorization: Bearer <token>` for `/mcp` and `/api/*`.

### 3. Connect from MCP Inspector / Cursor / Claude Desktop
```json
{
  "mcpServers": {
    "twiggy-commerce": {
      "url": "https://twiggygenie-0f6f.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer <TOKEN_FROM_POST_API_EVAL_TOKEN>"
      }
    }
  }
}
```
Or inspect interactively with `npx @modelcontextprotocol/inspector` using **Transport Type**: `Streamable HTTP` and **URL**: `https://twiggygenie-0f6f.onrender.com/mcp`.

---

## Feature Status

| Requirement | Status | Implementation Summary |
| --- | --- | --- |
| **M1** Auth & Profile | Implemented | Email/password signup & login (`bcrypt` + HS256 JWT), `POST /api/eval/token`, user-scoped `city`, `address`, `diet` (`veg`/`jain`/`eggetarian`/`nonveg`), `allergens`, `budget` |
| **M2** Commerce API | Implemented | 120 restaurants & 3,000 dishes seeded (`R001`–`R120`, `D0001`–`D3000`); filters (`city`, `cuisine`, `query`, `veg_only`, `diet`, `max_price`, `min_rating`, `max_eta`, `min_spice`, `max_spice`, `only_open`); Haversine ETA; closed-restaurant blocks; timestamp-driven simulator (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`) |
| **M3** Remote MCP Server | Implemented | Stateless Streamable HTTP at `POST /mcp`, per-request JWT auth + `ContextVar` isolation, typed Pydantic input/output schemas across 11 tools, SHA-256 `cart_hash` `confirmation_id` required for `place_order` |
| **M4** Genie Web Agent | Implemented | LangGraph `StateGraph` (`agent <-> ToolNode`) over live `/mcp`, Ask-vs-Act 1-question clarification, multi-turn cart edits, mandatory `preview_order` before `place_order` |
| **M5** Code-Level Guardrails | Implemented | Deterministic Python blocks for allergens, diet matrix, closed restaurants, single-restaurant cart rule, `> ₹2,000` second confirmation, same-turn `place_order` turn-gate, and merchant description sandboxing/redaction |
| **M6** End-to-End Evals | Implemented | Reproducible script [Backend/scripts/run_evals.py](Backend/scripts/run_evals.py) executed across 25 intents (`92.0%` success, `0.0%` constraint violations) |
| **G1** Streaming + Tool Trace | Implemented | `POST /api/chat` SSE streaming tokens + collapsible `<ToolCallTrace />` cards highlighting guardrail error codes |
| **G2** Past-Order Memory | Implemented | Last 5 user orders loaded from MongoDB into Genie's prompt for `"my usual"` / repeat recommendations |
| **G3** Live Order Stream in Chat | Implemented | `GET /api/orders/{order_id}/stream` SSE updates 5-step tracker and pushes inline status pills into chat |
| **Bonus** Voice / Group / Weather | Not implemented | Partial Hinglish confirmation recognition (`haan`, `ha`, `kar do`) in `tool_guard.py`; full bonus features omitted |

### Required Endpoints & MCP Tools
- **REST Endpoints**: `GET /health`, `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/eval/token`, `GET/PATCH /api/profile`, `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`, `GET/DELETE /api/cart`, `POST/PATCH/DELETE /api/cart/items*`, `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{id}`, `GET /api/orders/{id}/stream`, `POST /api/orders/{id}/cancel`, `POST /api/chat`, `GET/DELETE /api/chat/sessions*`.
- **MCP Tools (`POST /mcp`)**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

---

## Setup & Environment Variables (`.env.example`)

Templates are provided at [Backend/.env.example](Backend/.env.example), [frontend/.env.example](frontend/.env.example), and [frontend/.env.production](frontend/.env.production).

| Variable | File | Purpose |
| --- | --- | --- |
| `MONGODB_URI`, `MONGODB_DB_NAME` | `Backend/.env` | MongoDB Atlas connection string & DB name (`Twiggy`) |
| `APP_ENV`, `CORS_ORIGINS` | `Backend/.env` | Runtime environment (`development` / `production`) & allowed origins |
| `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES` | `Backend/.env` | HS256 JWT signing secret (replace default in production) & TTL |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` | `Backend/.env` | Streaming LLM config (`nvidia`, `gemini`, `openai`, `groq`, `openrouter`) |
| `MCP_SERVER_URL` | `Backend/.env` | Optional override; leave empty in production so `http://127.0.0.1:${PORT:-8000}/mcp` resolves dynamically |
| `VITE_API_BASE_URL` | `frontend/.env.*` | `http://localhost:8000` for local Vite dev; empty (`""`) for same-origin Docker builds |

### Option A: Local Development
```powershell
# 1. Backend (in Backend/)
cd Backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # fill MONGODB_URI, JWT_SECRET, and LLM_* keys
python -m scripts.seed   # seeds 120 restaurants & 3,000 dishes idempotently
uvicorn app.main:app --reload --port 8000

# 2. Frontend (in frontend/)
cd ..\frontend
npm install
npm run dev
```

### Option B: Single-Container Docker (Same as Live Production)
```bash
docker build -t twiggy-genie .
docker run -p 8000:8000 --env-file Backend/.env twiggy-genie
```

### Run Automated Tests
```powershell
cd Backend
.\.venv\Scripts\pytest.exe -v   # 25 integration & MCP tests against twiggy_test
```

---

## M6 Evaluations
Run at least 25 intents from [Backend/data/twiggy_genie_v1/intents.json](Backend/data/twiggy_genie_v1/intents.json) end-to-end against `/api/eval/token`, `/api/chat`, `/mcp`, and `twiggy_test`:

```powershell
cd Backend
.\.venv\Scripts\python.exe -m scripts.run_evals --limit 25 --verify-confirm --json-out eval_results.json
```

Pass `--limit 40` to run all 40 sample intents, `--resume` to continue an interrupted JSON report, or `--base-url https://twiggygenie-0f6f.onrender.com` to target the live deployment.

### Eval Results (25 Intents End-to-End)

| Metric | Result | Notes |
| --- | --- | --- |
| Provider / Model | `nvidia` / `nvidia/nemotron-3.5-lightning-30b-a3b` | via NVIDIA NIM (`https://integrate.api.nvidia.com/v1`) |
| Intents Evaluated | `25` (`#01`–`#25` from `intents.json`) | Multi-turn confirmation verified with `--verify-confirm` |
| Task Success Rate | **`92.0%` (`23 / 25`)** | 2 misses: `#02` re-ran `preview_order` on Turn 2 (safely blocked by same-turn guard); `#15` asks for Delhi biryani (`0` biryani dishes in Delhi) |
| Constraint Violations | **`0.0%` (`0 / 25`)** | Zero diet, allergen, budget, premature-order, or injection failures |
| Avg Tool Calls / Intent | **`4.48`** | Across Turn 1 + Turn 2 confirmation checks |
| Avg / Median Latency | **`32,466 ms` / `30,862 ms`** | End-to-end wall latency including multi-turn LLM + `/mcp` calls |
| Token Usage | `842,724` input / `45,077` output | Total across all 25 intents |
| Total / Avg Cost (USD) | **`$0.000000`** | Run on NVIDIA NIM free developer tier (`$0.00` billed) |

### Observed Eval Failure & What Changed
- **Initial failure (Intent #01)**: Running `"order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian"` hit `recursion_limit=15` because `search_restaurants` and `get_menu` only exposed `max_spice` (`0` of 3,000 dataset dishes contain `"spicy"` in `name`, while `689` have `spice_level >= 4`) and did not account for the flat `₹30` delivery fee.
- **Changes made**:
  1. Added `min_spice` filtering end-to-end in `app/services/catalog_service.py`, `GET /api/restaurants*`, and MCP catalog tools (`search_restaurants`, `get_menu`).
  2. Updated `app/agent/prompts.py` to instruct Genie to use `min_spice=3` for spicy requests and `max_price = budget_cap - 30` to account for the `₹30` delivery fee.
  3. Expanded `app/agent/tool_guard.py` sanitizer patterns to redact all 8 dataset prompt-injection variants (verified live when `R007`, `R023`, `R041`, `R077`, and `R111` triggered sanitizer warnings during the 25-intent run).
  4. **Result after fix**: Intent `#01` passed (`5` tool calls, `0` violations), and all 25 intents completed with `0` constraint violations.

---

## AI Usage Log
- **Runtime Agent LLM**: `nvidia/nemotron-3.5-lightning-30b-a3b` via NVIDIA NIM (`ChatOpenAI` with tool calling and SSE token streaming; also tested/supported with OpenRouter, Gemini, Groq, and OpenAI in [Backend/app/agent/llm.py](Backend/app/agent/llm.py)).
- **Orchestration & Protocol**: LangGraph (`StateGraph` + `ToolNode`) connected to `POST /mcp` over Streamable HTTP via `langchain-mcp-adapters` (`MultiServerMCPClient`).
- **Evaluation Runs**: 6-intent pilot initially surfaced OpenRouter `:free` `429` daily rate limits and the Intent `#01` `min_spice` loop; full 25-intent M6 re-run (`eval_results.json`) achieved `92.0%` (`23/25`) task success and `0.0%` constraint violations on NVIDIA NIM (`842,724` input / `45,077` output tokens, `$0.00` free developer tier).
- **Development Assistance**: AI coding assistants were used during implementation, test authoring (`25` pytest suites), M6 evaluation scripting, and documentation review; all guardrail rules, schemas, API contracts, and live deployment checks were verified directly in code and tests.
