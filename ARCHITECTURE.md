# Twiggy Genie — Architecture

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
