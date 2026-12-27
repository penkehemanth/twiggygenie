# Twiggy Genie — AI Food Ordering Commerce API, MCP Server & Web Agent

Twiggy Genie opens Twiggy's 6-city food delivery catalogue (120 restaurants, 3,000 dishes) to any MCP-capable AI assistant (Claude Desktop, Cursor, MCP Inspector) as well as Twiggy's own streaming Genie web chat.

- **Live Web App:** https://twiggygenie-quf4.onrender.com/
- **Live MCP Endpoint (Streamable HTTP):** https://twiggygenie-quf4.onrender.com/mcp

See [ARCHITECTURE.md](ARCHITECTURE.md) for system design and guardrail details.

---

## Feature Status

| Requirement | Component | Status | Notes |
| :--- | :--- | :--- | :--- |
| **M1** | Auth & Profile | Complete | CAPTCHA signup/login, `/api/profile`, diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergens, city, budget |
| **M2** | Commerce API | Complete | 120 restaurants, 3,000 dishes, Haversine+prep ETA, closed-restaurant blocking, 5-state order simulator |
| **M3** | MCP Server (`/mcp`) | Complete | Streamable HTTP, per-user Bearer auth, all 8 typed tools, code-enforced `confirmation_id` |
| **M4** | Genie Web Agent | Complete | Multi-turn cart edits, single clarifying question when ambiguous, preview before `yes` confirmation |
| **M5** | Code Guardrails | Complete | Diet, plural/alias allergens, `> ₹2,000` double confirm, restaurant injection sanitization |
| **M6** | Evals (`evals/run_evals.py`) | Complete | `40 / 40` intents passing (`100.0%`), `0` constraint violations |
| **G1** | Streaming & Tool Trace | Complete | SSE `/api/chat/stream` with inline MCP tool traces & compact mobile dish photo cards |
| **G2** | Preference Memory | Complete | Recalls past orders (`"my usual"`) |
| **G3** | Live Tracking Telemetry | Complete | 4-stage ETA + Kalman GPS smoothing pushed over `/api/orders/stream` |
| **Bonus** | Voice, Hinglish, Group Orders, Time/Weather | Complete | `en-IN` speech in/out, Hinglish NLU, `/?group=` shareable links, IST meal + Open-Meteo weather picks |
| **Portals** | Partner KDS, Rider, Ops & Hyperswitch | Complete | `?view=partner`, `?view=rider`, `?view=ops`, 0%-MDR UPI sandbox/live Hyperswitch orchestration |

---

## Features Implemented

### Core Requirements (M1–M6)
- **M1 Auth & Profile**: Email/password signup & login (`/api/auth/signup`, `/api/auth/login`), editable profile (`/api/profile`) with delivery address, city, diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergens, and default budget. Strict per-user isolation across carts and orders.
- **M2 Commerce API**: Restaurant & menu search with cuisine, price, rating, spice level, and Haversine + prep-time ETA filters (`GET /api/restaurants`, `GET /api/restaurants/{id}/menu`), cart management (`/api/cart/*`), order preview/placement/tracking/cancellation (`/api/orders/*`), closed-restaurant enforcement (`is_open: false` blocked), and an async order lifecycle simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).
- **M3 Streamable HTTP MCP Server**: Built on the official Python `mcp` SDK (`MCPServer`), mounted at `/mcp` with per-user Bearer authentication and typed schemas for all 8 tools:
  - `search_restaurants`
  - `get_menu`
  - `add_to_cart`
  - `view_cart`
  - `preview_order` *(generates a short-lived `confirmation_id` tied to the cart snapshot)*
  - `place_order` *(enforces valid, unexpired `confirmation_id` + open restaurant + guardrails)*
  - `track_order`
  - `cancel_order`
- **M4 Genie Web Agent**: Multi-turn ordering (`"make it two"`, `"swap ... for less spicy"`), asks one clarifying question on ambiguous input, always previews before placing, and waits for explicit user confirmation.
- **M5 Code-Level Guardrails**:
  - Never adds a dish containing any user allergen (`add_to_cart`, `preview_order`, `place_order`).
  - Never breaks user diet (`jain` requires `jain_friendly && veg`, `veg` requires `veg`, `eggetarian` allows `veg | egg`).
  - Blocks orders over `₹2,000` unless explicitly re-confirmed (`high_value_confirmed=true`).
  - Sanitizes prompt-injected restaurant descriptions and rejects malicious address overrides (e.g., `221B Baker Street`).
- **M6 Reproducible Evals**: Automated evaluation script `evals/run_evals.py` running all 40 intents from `twiggy_genie_v1/intents.json`.

### Good-to-Have & Bonus
- **G1 Streaming Chat & Visible Tool Trace**: Server-Sent Events (`/api/chat/stream`) showing every MCP tool call, arguments, latency, and guardrail status inline.
- **G2 Preference Memory**: Recalls past orders (`"order my usual"`).
- **G3 Live Order Tracking & 4-Stage Telemetry**: Background simulator + in-memory `OrderTelemetryStore` (Redis pattern) computes 4-stage ETAs (`O2A + First-Mile + Kitchen Prep + Last-Mile`), applies Kalman/EMA GPS smoothing, handles kitchen rush delays dynamically, and pushes live driver coordinates + route map updates into the UI via SSE (`/api/orders/stream`).
- **Restaurant Partner & KDS Console**: Real-time two-sided merchant tablet (`Customer App` ↔ `Restaurant Partner (KDS)` switcher) with incoming order audio chimes/SSE, manual `Accept / Reject`, `+5m Kitchen Rush` delay reporting, `Busy Mode / Store Pause`, live dish `Out of Stock (86-ing)` & prep-time controls, and 4-digit **Rider Pickup OTP** handover verification.
- **Bonus (All 4 Implemented)**:
  1. **Voice Ordering (Speech In & Out)**: Hands-free `en-IN` voice input + markdown-stripped speech readout.
  2. **Hinglish**: Natural multi-turn Hinglish ordering, edits, tracking, and confirmations.
  3. **Group Orders via Shared Link**: Shareable `/?group=GRP-...` links where friends browse public menus and add items without logging in, then host imports into a guarded cart.
  4. **Time-of-Day + Live Weather Suggestions**: Meal-period + live Open-Meteo city weather recommendations (`GET /api/suggestions`).

---

## Quick Start

### 1. Backend Setup
```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -r backend/requirements.txt
cp .env.example .env
```

### 2. Build Frontend (or run Vite dev server)
```bash
cd frontend
npm install
npm run build
cd ..
```

### 3. Start the Server
```bash
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```
- Web App: `http://localhost:8000`
- API Health: `http://localhost:8000/api/health`
- Streamable HTTP MCP Endpoint: `http://localhost:8000/mcp`

*(For frontend hot-reload during development, run `npm run dev` inside `frontend/` on `http://localhost:5173`, which proxies `/api` and `/mcp` to port `8000`.)*

---

## Getting an MCP Bearer Test Token (`POST /api/eval/token`)

Automated tests and external MCP clients (MCP Inspector, Claude Desktop, Cursor) can mint an isolated user + Bearer token with:

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Response:
```json
{
  "token": "<JWT_BEARER_TOKEN>",
  "user_id": "eval_...",
  "city": "Bengaluru",
  "diet": "veg",
  "allergens": ["peanut"],
  "budget": 500
}
```

Use the returned `token` in `Authorization: Bearer <token>` when connecting to `http://localhost:8000/mcp` via **Streamable HTTP** in MCP Inspector, Cursor, or Claude Desktop:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer <JWT_BEARER_TOKEN>"
      }
    }
  }
}
```

---

## Running Tests & Evaluations

### Unit & Integration Tests (including live Streamable HTTP MCP client)
```bash
pytest backend/tests/test_twiggy.py -v
```
Result: **22 passed** (dataset IDs, auth & per-user isolation, CAPTCHA & duplicate phone/email checks, all code guardrails, plural allergen & city aliases, order simulator + telemetry lifecycle, multi-turn Genie agent, Group Orders, Hinglish & voice/weather suggestions, Restaurant Partner KDS + Rider RBAC, Hyperswitch payments, and live Streamable HTTP MCP client).

### M6 Evaluation Suite (All 40 Intents)
```bash
python evals/run_evals.py
```

## M6 Evaluation Results

| Metric | Value (Built-in Deterministic NLU + MCP Engine) |
| :--- | :--- |
| Intents Evaluated | `40 / 40` |
| Task Success Rate | `100.0%` (`40 / 40` passed) |
| Constraint Violations (Diet / Allergen / Budget / Injection / Confirm Gate) | `0` |
| Average MCP Tool Calls / Turn | `2.58` |
| Average End-to-End Latency | `~779 ms` |
| Estimated LLM Token Cost | `$0.00` *(set `GROQ_API_KEY` or `GEMINI_API_KEY` in `.env` to run with a cloud LLM)* |

---

## Test Logins & Multi-Portal Access

- **Incognito / Instant Demo Mode (Customer App):** Click **Profile** → **Quick Demo** on the home page (uses `POST /api/eval/token` to mint an isolated per-user session immediately, no prior signup needed) or create a custom customer account with the built-in CAPTCHA-protected signup form.
- **Role Portals** *(passcodes configured via `PARTNER_PASSCODE`, `RIDER_PASSCODE`, `OPS_PASSCODE` in `.env`; local defaults in `.env.example`)*:
  - **Restaurant Partner KDS:** `/?view=partner` (e.g., Restaurant ID `R001`–`R120`, or partner accounts provisioned by Ops Admin)
  - **Delivery Partner (Rider) App:** `/?view=rider` (e.g., `RID-BLR-01`, `RID-MUM-01`, `RID-CHN-01`)
  - **Ops Admin Command Center:** `/?view=ops`

---

## AI Usage Log

| Area | How AI / LLMs Were Used | Verification & Code Grounding |
| :--- | :--- | :--- |
| **Architecture & Full-Stack Implementation** | Used AI coding assistance (Google Antigravity) to scaffold FastAPI routers, React/Tailwind multi-portal views, SQLAlchemy models, Hyperswitch orchestration, and test suites. | Every generated endpoint, schema, and guardrail was executed and verified end-to-end against `pytest` (`22/22` passing) and `evals/run_evals.py` (`40/40` passing). |
| **Runtime Agent (`backend/app/agent.py`)** | Uses `GROQ_API_KEY` (`openai/gpt-oss-20b` / `llama-3.3-70b`) or `GEMINI_API_KEY` via OpenAI-compatible tool calling over the 8 MCP tools, plus a code-grounded MCP precheck & deterministic fallback. | Prevents LLM tool-skipping on weather/time recommendations, bare dish browsing, unavailable dishes, and upfront allergen/diet traps (`mcp-grounded` precheck), while enforcing guardrails strictly in Python (`guardrails.py`). |
| **Visuals & Eval Benchmarking** | Iterated on prompt handling using failing eval traces (plural allergen forms, city aliases, high-value double-confirmation, LLM precheck grounding). | Verified `0` constraint violations across `40/40` intents locally and verified live Render + Neon PostgreSQL `/mcp` and `/api/chat` flows. |

---

## Self-Hosted Juspay Hyperswitch Payments (0% SaaS Markup)

Twiggy Genie integrates **`juspay/hyperswitch`** for payment orchestration (`UPI`, `CARD`, `WALLET`, `COD`) with smart routing (`razorpay_upi_0mdr` at **0% UPI MDR**), automatic refunds on customer cancel / partner reject, and HMAC webhook verification (`/api/payments/webhook`).

- **Default (`HYPERSWITCH_MODE=auto` without keys):** Runs an in-app Hyperswitch-protocol sandbox so checkout, MCP `place_order`, and evals work immediately.
- **Self-Hosted Live Docker Mode:**
```bash
docker compose -f docker-compose.hyperswitch.yml up -d
```
Then configure `HYPERSWITCH_MODE=live`, `HYPERSWITCH_BASE_URL=http://127.0.0.1:8080`, `HYPERSWITCH_API_KEY`, `HYPERSWITCH_PROFILE_ID`, and `HYPERSWITCH_WEBHOOK_SECRET` in `.env` after creating your merchant/connector profile in Hyperswitch Control Center.

---

## Deploying to Production (Render Web Service + Neon PostgreSQL)
1. Push this repository to a **public** GitHub repo (`git push origin main`).
2. Create a **New Web Service** on [dashboard.render.com](https://dashboard.render.com/) connected to your GitHub repo (**Runtime:** `Docker`, **Instance Type:** `Free`).
3. Under **Environment Variables**, add:
   - `DATABASE_URL` — your Neon PostgreSQL connection string (`postgresql://...`)
   - `GROQ_API_KEY` *(free from console.groq.com)* or `GEMINI_API_KEY` *(free from aistudio.google.com)*
   - `JWT_SECRET` — random 48-character secret
   - `PARTNER_PASSCODE`, `RIDER_PASSCODE`, `OPS_PASSCODE` — strong custom portal passcodes
   - `DEBUG` = `false`, `OTP_DEV_ECHO` = `false`
   - `CORS_ORIGINS` = `https://<your-service-name>.onrender.com`
4. *(Optional keep-warm for job demos)* Add a free monitor on `cron-job.org` or `UptimeRobot` to ping `https://<your-service-name>.onrender.com/api/health` every 10–14 minutes (within Render's 750 free monthly hours).
