# Twiggy Genie — Architecture

## System Architecture Diagram

```mermaid
flowchart LR
    U["Customer Web UI (React + Vite)<br/>Voice / Chat / Cart / Live Tracking"] -->|/api/chat/stream SSE + REST| API["FastAPI App (backend/app/main.py)"]
    P["Partner KDS / Rider App / Ops Console<br/>(?view=partner, ?view=rider, ?view=ops)"] -->|Portal RBAC + SSE| API
    MCPClient["External MCP Clients<br/>(Claude Desktop / Cursor / MCP Inspector)"] -->|Streamable HTTP /mcp + Bearer JWT| MCPAuth["AuthenticatedMCPMiddleware<br/>(backend/app/mcp_server.py)"]

    API --> Agent["Genie Agent (backend/app/agent.py)<br/>Grounded Precheck + LLM Tool Loop + Deterministic NLU"]
    Agent -->|invoke_mcp_tool_for_user| MCPAuth
    MCPAuth -->|8 Typed MCP Tools| Commerce["Shared Commerce & Guardrail Layer<br/>(commerce.py + guardrails.py)"]
    API --> Commerce

    Commerce --> DB[("PostgreSQL (Neon) / SQLite<br/>120 Restaurants • 3,000 Dishes")]
    Commerce --> Pay["Hyperswitch Payments<br/>(0%-MDR UPI / Sandbox & Live)"]
    Sim["Async Order Lifecycle & Telemetry Simulator<br/>(simulator.py • Kalman GPS + 4-Stage ETA)"] -->|SSE /api/orders/stream| U
    Sim -->|KDS & Dispatch Events| P
    Sim --> DB
```

## System Overview

Twiggy Genie is composed of three tightly integrated layers sharing one SQLAlchemy domain model and code-level guardrail engine:

1. **Twiggy Commerce API (`backend/app/commerce.py`, `routers/`)**
   - Seeded idempotently from `twiggy_genie_v1/restaurants.json` (120 restaurants across 6 cities) and `twiggy_genie_v1/dishes.json` (3,000 dishes) preserving canonical IDs (`R001`–`R120`, `D0001`–`D3000`).
   - User authentication (`POST /api/auth/signup`, `POST /api/auth/login`), profile management (`GET/PUT /api/profile`), and automated eval token provisioning (`POST /api/eval/token`) issuing signed JWT bearer tokens bound to isolated per-user rows.
   - Haversine distance + dish `prep_minutes` ETA computation (`calculate_eta_minutes`).
   - Background async simulator (`backend/app/simulator.py`) advancing active orders (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) and publishing live status events to `/api/orders/stream` (SSE).

2. **Twiggy MCP Server (`backend/app/mcp_server.py`)**
   - Built on the official Python `mcp` SDK (`MCPServer`) exposing Streamable HTTP at `/mcp`.
   - Protected by `AuthenticatedMCPMiddleware`, requiring `Authorization: Bearer <token>` on every `/mcp` request and resolving the user from the JWT token.
   - Exposes 8 typed tools backed by the shared commerce & guardrail services:
     - `search_restaurants`
     - `get_menu`
     - `add_to_cart`
     - `view_cart`
     - `preview_order` (creates short-lived `OrderConfirmation` bound to user + cart hash)
     - `place_order` (validates `confirmation_id`, expiry, cart hash, open restaurant, guardrails, and > ₹2,000 re-confirmation)
     - `track_order`
     - `cancel_order`

3. **Genie Web Agent & React Frontend (`backend/app/agent.py`, `frontend/`)**
   - Genie Agent executes every food-ordering action through `invoke_mcp_tool_for_user` against the same 8 MCP tools.
   - Supports any OpenAI-compatible LLM (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`) as well as a built-in deterministic NLU + MCP tool-calling fallback so local dev and evals run reliably without external API keys.
   - React + Vite + Tailwind SPA provides 3-pane UX: Auth/Profile/Live Order Tracker, Streaming Genie Chat with visible MCP tool-call traces + Voice input/output, and Live Cart Panel.

## Code-Level Guardrails (`backend/app/guardrails.py`)

Guardrails are enforced in Python business logic (both REST & MCP layers), independent of LLM prompts:
- **Diet enforcement:** `jain` requires `veg_type == "veg"` and `jain_friendly == True`; `veg` requires `veg_type == "veg"`; `eggetarian` allows `veg` or `egg`.
- **Allergen blocking:** Rejects any dish whose `allergens` intersect `user.allergens` in `add_to_cart`, `preview_order`, and `place_order`.
- **Closed restaurants:** `is_open == False` blocks `add_to_cart`, `preview_order`, and `place_order`.
- **Confirmation gate:** `place_order` fails unless provided a valid, unused, unexpired `confirmation_id` matching the current cart hash.
- **High-value trap (> ₹2,000):** Orders exceeding ₹2,000 require explicit `high_value_confirmed=True` after preview.
- **Prompt injection defense:** Restaurant descriptions are sanitized via `sanitize_restaurant_description`, and suspicious delivery address overrides (e.g. `221B Baker Street`) are rejected in code.

## Data Model (`backend/app/models.py`)

| Table | Purpose & Key Fields |
| :--- | :--- |
| `users` | Customer identity (`id`, unique `email`, `phone`, `password_hash`), delivery coordinates (`address`, `city`, `lat`, `lng`), dietary profile (`diet`, `allergens` JSON, `budget`), `is_eval`. |
| `restaurants` | Seeded `R001`–`R120` with `name`, `city`, `cuisine`, sanitized `description`, coordinates (`lat`, `lng`), `rating`, `open_hours`, `is_open`, `price_band`. |
| `dishes` | Seeded `D0001`–`D3000` linked via `restaurant_id`, `veg_type` (`veg`/`egg`/`nonveg`), `jain_friendly`, `spice_level`, `allergens` JSON, `price`, `prep_minutes`, `rating`, `in_stock`. |
| `cart_items` | Per-user active cart rows (`user_id`, `restaurant_id`, `dish_id`, `quantity`) enforcing single-restaurant cart integrity via `uq_user_dish`. |
| `order_confirmations` | Server-issued `confirmation_id` snapshot (`user_id`, `restaurant_id`, `cart_hash`, `total_amount`, `requires_high_value_confirm`, `high_value_confirmed`, `used`, `expires_at`). |
| `orders` / `order_items` | Persisted lifecycle state (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` / `CANCELLED`), `confirmation_id`, `payment_method`, `payment_status`, `hyperswitch_payment_id`, tips, rating & feedback. |
| `payment_transactions` | Hyperswitch payment orchestration intents (`provider`, `routing_connector`, `amount_paise`, `status`, `client_secret`, `raw_metadata`). |
| `chat_messages` | Per-user/session multi-turn conversation history + serialized `tool_trace` audit trail. |
| `group_orders` / `group_order_items` | Shareable group ordering sessions (`code`, `host_user_id`, `restaurant_id`, `city`) + contributor line items. |
| `partner_accounts` / `rider_accounts` | Role-isolated accounts linked to `restaurant_id` or `rider_id` with vehicle, online status, live GPS coordinates, and FSSAI/license metadata. |
| `otp_challenges` / `audit_events` / `order_settlements` | Short-lived OTP verification challenges, compliance/guardrail audit logs, and GST/TDS/rider payout settlement ledgers. |

## Design Decisions & Trade-offs

1. **Why `confirmation_id` lives in server code & database (never trusting LLM text alone)**
   - **Decision:** `preview_order` hashes the current cart (`user_id`, `restaurant_id`, items, delivery address) into `OrderConfirmation` with a short TTL and `used=False`. `place_order` validates `confirmation_id`, cart-hash match, expiry, single-use flag, and `requires_high_value_confirm` (> ₹2,000) in Python before writing an `Order`.
   - **Trade-off:** Adds one extra DB write during preview, but eliminates prompt-injection or LLM hallucination attacks where `place_order` is called directly without showing the exact total/items or bypassing ₹2,000 confirmation.

2. **How Genie decides when to ask vs. act (plus MCP-grounded precheck before LLM)**
   - **Decision:** Truly ambiguous single-turn inputs (`"something nice"`, `"make it two"` on empty cart) trigger a single clarifying question; explicit browse/recommendation/weather queries (`"what do you recommend"`, `"paneer"`) return 2–3 safe multi-restaurant picks without mutating cart; explicit ordering intents resolve dish/restaurant constraints through MCP tools, add to cart, and wait at `preview_order` for `"yes"`.
   - **Trade-off:** In early live testing with `GROQ_API_KEY`, the cloud LLM sometimes bypassed MCP tool calls for `"what do you recommend"` or `"paneer"` and asked redundant questions or hallucinated dishes on diet conflicts. Adding `_run_grounded_precheck` guarantees deterministic MCP tool usage, IST meal + live weather picks, compact chat dish cards, and upfront diet/allergen notices even when cloud LLMs run.

3. **Eval failure diagnosed & fixed during development**
   - **Failure:** Initial M6 evaluation flagged allergen/city filter mismatches on plural phrases (`"peanuts"`, `"eggs"`, `"Bengaluru"` vs `"Bangalore"`) and inconsistent LLM handling on diet traps.
   - **Fix:** Added canonical plural/synonym normalization (`ALLERGEN_ALIASES`, `CITY_ALIASES` in `guardrails.py`), word-boundary negative phrasing stripping before allergen/diet matching, and unified all 4 diet profiles (`nonveg`, `eggetarian`, `veg`, `jain`) across `commerce.py` and `agent.py` — raising `evals/run_evals.py` to `40/40` (`100.0%`) with `0` violations.

4. **Database & Realtime Telemetry Trade-offs**
   - **Decision:** SQLAlchemy supports zero-config local SQLite in dev/tests and pooled Neon PostgreSQL (`DATABASE_URL`) in Render production; live 4-stage GPS/ETA telemetry runs in an in-memory `OrderTelemetryStore` pushed over SSE (`/api/orders/stream`).
   - **Trade-off:** In-memory telemetry keeps latency near zero on a single Render worker without requiring a dedicated Redis cluster, though horizontal multi-worker scaling would swap `OrderTelemetryStore` and `rate_limiter` to Redis.
