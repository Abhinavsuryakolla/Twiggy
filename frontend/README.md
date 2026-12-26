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
    │   └── constants.js            # 6 dataset cities, diet options, canonical allergen chips, & demo presets
    └── components/
        ├── AuthScreen.jsx          # Instant Demo Profile buttons + Sign In / Create Account tabs
        ├── ProfileBar.jsx          # Sticky header with City, Diet, Allergen, Budget pills & New Chat/Edit/Logout
        └── ProfileModal.jsx        # Editable dietary/city/allergen/budget modal wired to PATCH /api/profile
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
   - **Left/Center (`~68%`):** Genie Chat Panel slot (reset cleanly via `chatSessionVersion` when **New Chat** is clicked).
   - **Right (`~32%`):** Live Cart & Order Tracker Panel slot.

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
