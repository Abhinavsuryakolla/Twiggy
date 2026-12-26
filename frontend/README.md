# Twiggy Genie — Frontend

React + Vite + Tailwind CSS v4 frontend shell for the Twiggy Genie AI food-ordering assistant.

---

## Tech Stack & Why Each Choice Was Made

| Component | Choice | Why |
| --- | --- | --- |
| **Build Tool & Dev Server** | Vite (`@vitejs/plugin-react`) | Fast HMR, native ES modules, and compact production bundling (`vite build`) |
| **UI Framework** | React 19 (JSX) | Lightweight component state + Context API (`AuthContext`) without extra state-library boilerplate |
| **Styling** | Tailwind CSS v4 (`@tailwindcss/vite`) | Zero-config Vite plugin, clean utility-first responsive layout, and warm food-app palette (`orange` / `amber` / `stone` / `slate`) |
| **Icons** | `lucide-react` | Crisp, tree-shaken vector icons for diet badges, allergen pills, auth flows, and panel slots |
| **HTTP & Auth Client** | Native `fetch` (`src/lib/api.js`) | Attaches `Authorization: Bearer <token>` from `localStorage` to every authenticated call and avoids native `EventSource` (which cannot send custom Bearer headers) |
| **SSE Streaming Parser** | `fetch()` + `ReadableStream.getReader()` + `TextDecoder` (`src/lib/sse.js`) | Streams `POST /api/chat` and `GET /api/orders/{id}/stream` with Bearer auth, buffering split `\n\n` frames cleanly and supporting `AbortController` cancellation |
| **Markdown Rendering** | `react-markdown` (`src/components/ChatPanel.jsx`) | Renders Genie's itemized order previews, bold highlights, and bulleted restaurant summaries safely as React elements |

---

## Project Structure

```text
frontend/
├── .env.example                    # VITE_API_BASE_URL template (http://localhost:8000)
├── .gitignore                      # Ignores node_modules, dist, and local .env files
├── index.html                      # Document entry point
├── package.json                    # Scripts (dev, build, preview) and dependencies
├── vite.config.js                  # Vite + React + Tailwind v4 plugin configuration
└── src/
    ├── main.jsx                    # Mounts React root wrapped in <AuthProvider>
    ├── index.css                   # Tailwind v4 CSS entry & font defaults
    ├── App.jsx                     # Auth gate, mobile tab switcher, & 68%/32% 2-column workspace shell
    ├── context/
    │   └── AuthContext.jsx         # Token/user state, mount validation, login/signup/demo/profile helpers
    ├── lib/
    │   ├── api.js                  # Centralized apiFetch(), ApiError, token storage, & REST endpoint wrappers
    │   ├── constants.js            # 6 dataset cities, diet options, canonical allergen chips, & demo presets
    │   └── sse.js                  # Reusable streamPostSSE() / streamGetSSE() fetch ReadableStream SSE parser
    └── components/
        ├── AuthScreen.jsx          # Instant Demo Profile buttons + Sign In / Create Account tabs
        ├── CartPanel.jsx           # Live cart, veg/egg/nonveg + Jain badges, qty controls, budget/high-value banners
        ├── ChatPanel.jsx           # Streaming Genie chat UI, starter prompts, quick confirm chips, G3 status cards, history
        ├── OrderTracker.jsx        # 5-step SSE order progress stepper, cancel control, & collapsible past orders
        ├── ProfileBar.jsx          # Sticky header with City, Diet, Allergen, Budget pills & New Chat/Edit/Logout
        ├── ProfileModal.jsx        # Editable dietary/city/allergen/budget modal wired to PATCH /api/profile
        └── ToolCallTrace.jsx       # Collapsible G1 tool-call trace cards with guardrail block highlighting
```

---

## Flow of File Executions

### 1. Application Boot & Session Validation (`src/main.jsx` → `src/context/AuthContext.jsx`)
1. `src/main.jsx` renders `<AuthProvider>` around `<App />`.
2. `AuthContext` reads `twiggy_genie_token` from `localStorage` via `getStoredToken()` (`src/lib/api.js`).
3. If a token exists, `AuthContext` sets `initializing = true` and calls `GET /api/profile` (`api.getProfile(stored)`):
   - **Valid token:** Populates `user` and unlocks the authenticated workspace.
   - **`401 Unauthorized`:** Clears `localStorage`, resets `token` and `user` to `null`, and falls back to `<AuthScreen />`.

### 2. Authentication & 1-Click Instant Demo Login (`src/components/AuthScreen.jsx`)
1. **Instant Demo Profile (`POST /api/eval/token`):** Clicking any preset button (*Veg + No Peanuts — Bengaluru*, *Strict Jain Profile — Mumbai*, or *Non-Veg + Dairy-Free — Hyderabad*) calls `quickDemoLogin()`, stores the minted JWT in `localStorage`, fetches the hydrated profile from `GET /api/profile`, and enters the app immediately—ideal for incognito testing.
2. **Sign In / Create Account:**
   - **Sign In** calls `login()` (`POST /api/auth/login`), persisting the returned JWT and user profile.
   - **Create Account** captures Name, Email, Password (6+ chars), City (from the 6 dataset cities), Diet (`veg` / `jain` / `eggetarian` / `nonveg`), canonical Allergen chips (`peanut`, `dairy`, `gluten`, `tree_nut`, `soy`, `shellfish`, `egg`, `sesame`), and Default Budget (`₹`) and calls `signup()` (`POST /api/auth/signup`).
3. All API errors are normalized by `apiFetch()` into `ApiError` (`status`, `error_code`, `message`, `details`) matching FastAPI's `TwiggyError` schema.

### 3. Authenticated Workspace & Profile Editing (`src/App.jsx`, `ProfileBar.jsx`, `ProfileModal.jsx`)
1. `<App />` renders `<ProfileBar />` displaying the active user's **City**, **Diet badge**, **Allergen pills**, and **Budget**, plus **New Chat**, **Edit Profile**, and **Logout** actions.
2. Clicking **Edit Profile** opens `<ProfileModal />`, pre-populated from `user` (normalizing any allergen aliases via `normalizeAllergenKey()`). Submitting calls `updateUserProfile()` (`PATCH /api/profile`) and updates `AuthContext` live so `<ProfileBar />` and subsequent Genie turns reflect the new constraints immediately.
3. Below the header, `<App />` renders a responsive 2-column desktop layout (with a mobile tab switcher between **Genie Chat** and **Cart & Orders**):
   - **Left/Center (`~68%`):** `<ChatPanel />` wired with `onCartUpdated`, `onOrderPlaced`, and `resetSignal`.
   - **Right (`~32%`):** Live Cart & Order Tracker Panel slot updated automatically via SSE callbacks.

### 4. Streaming Genie Chat, Tool Trace & Session Switching (`src/lib/sse.js`, `ChatPanel.jsx`, `ToolCallTrace.jsx`)
1. **Sending a Turn (`streamPostSSE('/api/chat', ...)`):**
   - `<ChatPanel />` creates an `AbortController` (wired to the **Stop** button), appends the user message + streaming assistant placeholder, and calls `streamPostSSE()` with `Authorization: Bearer <token>`.
   - `src/lib/sse.js` reads `response.body.getReader()` with `TextDecoder('utf-8', { stream: true })`, buffers partial chunks across `\n\n` frame boundaries, and parses each `data: <json>` frame.
2. **Live SSE Event Handling:**
   - `session` updates `sessionId`.
   - `token` appends text deltas into the active assistant bubble with `<ReactMarkdown>` and a blinking cursor.
   - `tool_start` / `tool_end` update `<ToolCallTrace />` live (`running` spinner → green `OK` or red `ShieldAlert` highlighting guardrail codes like `ALLERGEN_VIOLATION`, `DIET_VIOLATION`, `RESTAURANT_CLOSED`, `HIGH_VALUE_CONFIRMATION_REQUIRED`, or `SAFETY_GUARDRAIL`).
   - `cart_updated` and `order_placed` invoke `onCartUpdated` / `onOrderPlaced` in `<App />` immediately without a manual page refresh.
   - `done` finalizes metrics (`latency_ms`, tokens, USD cost) and refreshes the session history dropdown (`GET /api/chat/sessions`).
3. **Quick Confirmation & History:**
   - When the latest assistant turn ran `preview_order` without `place_order`, quick-reply chips (**"Yes, place order"** / **"Yes, confirm high-value order (> ₹2,000)"** + **"Edit cart"**) let users send an explicit confirmation turn in one click.
   - The **History** dropdown fetches `GET /api/chat/sessions` and hydrates prior messages + `toolCalls` via `GET /api/chat/sessions/{id}` or deletes sessions via `DELETE /api/chat/sessions/{id}`.

### 5. Live Cart & Real-Time Order Status Tracker (`CartPanel.jsx`, `OrderTracker.jsx`)
1. **Live Cart Sync (`CartPanel.jsx`):**
   - Loads initial cart via `GET /api/cart` on mount and updates immediately on `cart_updated` SSE events from `ChatPanel`.
   - Renders restaurant open/closed status, ETA, veg/egg/non-veg dots, Jain pills, interactive `-` / `+` quantity updates (`PATCH /api/cart/items/{dish_id}`), item removal (`DELETE`), Clear Cart, Subtotal / ₹30 Delivery Fee / Total, budget status, and the `> ₹2,000` high-value guardrail banner.
   - **"Preview & Checkout in Chat"** queues `"Preview my cart so I can confirm and place the order"` into `<ChatPanel />` so checkout always goes through MCP preview + explicit user confirmation.
2. **Real-Time Order Tracker (`OrderTracker.jsx`):**
   - Loads orders via `GET /api/orders` on mount and switches to any newly placed order on `order_placed` SSE events.
   - While an active order is non-terminal (not `DELIVERED` or `CANCELLED`), opens `streamGetSSE('/api/orders/{id}/stream', ...)` with `AbortController` cleanup, updating the 5-step progress stepper (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) with timestamps from `status_history`.
   - Whenever the order transitions to a new stage, `onOrderStatusTransition` pushes an inline G3 live status pill directly into `<ChatPanel />`.
   - Displays **Cancel Order** (`POST /api/orders/{id}/cancel`) only while `status` is `PLACED` or `ACCEPTED`, plus a collapsible **Past Orders** list below.
   - Both `<CartPanel />` and `<OrderTracker />` stay mounted across right-sidebar tab switches so SSE order tracking continues uninterrupted while viewing the cart.

---

## Setup & Run Commands

```bash
cd frontend
cp .env.example .env   # Optional if backend runs on http://localhost:8000
npm install
npm run dev
```

Build verification:
```bash
npm run build
```
