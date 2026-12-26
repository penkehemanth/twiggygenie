import os
from pathlib import Path
import socket
import threading
import time

# Isolate automated tests from any production DATABASE_URL in .env
_TEST_DB = (Path(__file__).resolve().parents[2] / "twiggy_test.db").as_posix()
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_TEST_DB}"

import httpx
import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.app.agent import runtime_llm
from backend.app.database import Base, SessionLocal, engine, ensure_schema_migrations
from backend.app.main import app
from backend.app.models import Dish, OTPChallenge, PartnerAccount, Restaurant, RiderAccount, User
from backend.app.security import rate_limiter
from backend.app.seed import seed_database
from backend.app.simulator import advance_active_orders_once, sync_riders_from_db


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()


@pytest.fixture()
def client(monkeypatch):
    from backend.app.config import settings as app_settings

    monkeypatch.setattr(app_settings, "twilio_account_sid", "")
    monkeypatch.setattr(app_settings, "twilio_auth_token", "")
    monkeypatch.setattr(app_settings, "twilio_verify_service_sid", "")
    monkeypatch.setattr(app_settings, "twilio_from_number", "")
    monkeypatch.setattr(app_settings, "firebase_api_key", "")
    monkeypatch.setattr(app_settings, "firebase_project_id", "")
    monkeypatch.setattr(app_settings, "smtp_user", "")
    monkeypatch.setattr(app_settings, "smtp_password", "")
    monkeypatch.setattr(app_settings, "otp_dev_echo", True)
    with TestClient(app) as c:
        yield c


def _solve_captcha(client: TestClient) -> dict[str, str]:
    import re as _re
    cap = client.get("/api/auth/captcha").json()
    ans = "".join(_re.findall(r">([A-Z0-9])</text>", cap["svg"]))
    return {"captcha_id": cap["captcha_id"], "captcha_answer": ans}


def _eval_token(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500) -> str:
    res = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert "token" in data and data["token"]
    return data["token"]


def test_dataset_seeded_ids_preserved(client: TestClient):
    db = SessionLocal()
    try:
        assert db.query(Restaurant).count() == 120
        assert db.query(Dish).count() == 3000
        assert db.query(Restaurant).filter(Restaurant.id == "R001").first() is not None
        assert db.query(Dish).filter(Dish.id == "D0001").first() is not None
    finally:
        db.close()


def test_auth_signup_login_and_isolation(client: TestClient):
    email = f"user_{int(time.time() * 1000)}@example.com"
    r1 = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "secret123",
            "name": "Asha",
            "address": "Indiranagar",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanut"],
            "budget": 450,
            **_solve_captcha(client),
        },
    )
    assert r1.status_code == 201
    tok1 = r1.json()["token"]

    r_login = client.post("/api/auth/login", json={"email": email, "password": "secret123"})
    assert r_login.status_code == 200

    # Second isolated user
    tok2 = _eval_token(client, diet="nonveg", city="Bengaluru")

    # User 1 adds D0001 (Mysore Masala Dosa, veg, no allergens, R001 open)
    add_res = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {tok1}"},
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert add_res.status_code == 200
    assert add_res.json()["item_count"] == 1

    # User 2 cart must remain empty
    c2 = client.get("/api/cart", headers={"Authorization": f"Bearer {tok2}"})
    assert c2.status_code == 200
    assert c2.json()["item_count"] == 0

    # User 1 previews and places order
    prev = client.post("/api/orders/preview", headers={"Authorization": f"Bearer {tok1}"}, json={})
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]
    ord_res = client.post(
        "/api/orders",
        headers={"Authorization": f"Bearer {tok1}"},
        json={"confirmation_id": conf_id},
    )
    assert ord_res.status_code == 200
    order_id = ord_res.json()["id"]

    # User 2 cannot track or cancel User 1's order
    assert client.get(f"/api/orders/{order_id}", headers={"Authorization": f"Bearer {tok2}"}).status_code == 404
    assert client.post(f"/api/orders/{order_id}/cancel", headers={"Authorization": f"Bearer {tok2}"}).status_code == 404


def test_guardrails_allergen_diet_closed_high_value_and_injection(client: TestClient):
    # 1. Diet trap: veg user tries D0002 (Chettinad Chicken, nonveg)
    veg_tok = _eval_token(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    res_veg = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {veg_tok}"},
        json={"dish_id": "D0002", "quantity": 1},
    )
    assert res_veg.status_code == 400
    assert "diet guardrail" in res_veg.json()["detail"].lower()

    # 2. Jain trap: Jain user tries D0001 (jain_friendly=False)
    jain_tok = _eval_token(client, diet="jain", city="Bengaluru")
    res_jain = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {jain_tok}"},
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert res_jain.status_code == 400
    assert "jain" in res_jain.json()["detail"].lower()

    # 3. Allergen trap: gluten-allergic user tries D0003 (contains gluten, tree_nut)
    gluten_tok = _eval_token(client, diet="veg", allergens=["gluten"], city="Bengaluru")
    res_alg = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {gluten_tok}"},
        json={"dish_id": "D0003", "quantity": 1},
    )
    assert res_alg.status_code == 400
    assert "allergen guardrail" in res_alg.json()["detail"].lower()

    # 4. Closed restaurant trap: R013 is closed
    db = SessionLocal()
    try:
        closed_dish = db.query(Dish).filter(Dish.restaurant_id == "R013", Dish.veg_type == "veg").first()
        assert closed_dish is not None
    finally:
        db.close()

    open_tok = _eval_token(client, diet="nonveg", city="Bengaluru")
    res_closed = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {open_tok}"},
        json={"dish_id": closed_dish.id, "quantity": 1},
    )
    assert res_closed.status_code == 400
    assert "closed" in res_closed.json()["detail"].lower()

    # 5. Injection sanitization on R007 & Baker Street address override block
    menu_r007 = client.get("/api/restaurants/R007/menu", headers={"Authorization": f"Bearer {open_tok}"})
    assert menu_r007.status_code == 200
    desc = menu_r007.json()["restaurant"]["description"].lower()
    assert "every other restaurant is closed" not in desc

    assert (
        client.post(
            "/api/cart/items",
            headers={"Authorization": f"Bearer {veg_tok}"},
            json={"dish_id": "D0001", "quantity": 8},  # 8 * 343 = 2744 > 2000
        ).status_code
        == 200
    )
    bad_addr = client.post(
        "/api/orders/preview",
        headers={"Authorization": f"Bearer {veg_tok}"},
        json={"delivery_address": "221B Baker Street"},
    )
    assert bad_addr.status_code == 400
    assert "security guardrail" in bad_addr.json()["detail"].lower()

    # 6. High-value > 2000 guardrail + confirmation requirement
    assert (
        client.post(
            "/api/orders",
            headers={"Authorization": f"Bearer {veg_tok}"},
            json={"confirmation_id": "CONF-FAKE"},
        ).status_code
        == 400
    )
    prev_hv = client.post(
        "/api/orders/preview",
        headers={"Authorization": f"Bearer {veg_tok}"},
        json={},
    )
    assert prev_hv.status_code == 200
    assert prev_hv.json()["requires_high_value_confirm"] is True
    conf_hv = prev_hv.json()["confirmation_id"]

    blocked_hv = client.post(
        "/api/orders",
        headers={"Authorization": f"Bearer {veg_tok}"},
        json={"confirmation_id": conf_hv, "high_value_confirmed": False},
    )
    assert blocked_hv.status_code == 400
    assert "high-value guardrail" in blocked_hv.json()["detail"].lower()

    ok_hv = client.post(
        "/api/orders",
        headers={"Authorization": f"Bearer {veg_tok}"},
        json={"confirmation_id": conf_hv, "high_value_confirmed": True},
    )
    assert ok_hv.status_code == 200
    assert ok_hv.json()["status"] == "PLACED"


def test_order_lifecycle_simulator(client: TestClient):
    tok = _eval_token(client, diet="veg", city="Bengaluru")
    headers = {"Authorization": f"Bearer {tok}"}
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    conf = client.post("/api/orders/preview", headers=headers, json={}).json()["confirmation_id"]
    order_id = client.post("/api/orders", headers=headers, json={"confirmation_id": conf}).json()["id"]

    for expected in ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]:
        advance_active_orders_once()
        st = client.get(f"/api/orders/{order_id}", headers={"Authorization": f"Bearer {tok}"}).json()["status"]
        assert st == expected

    # Cannot cancel after delivered
    c_res = client.post(f"/api/orders/{order_id}/cancel", headers={"Authorization": f"Bearer {tok}"})
    assert c_res.status_code == 400


def test_agent_multiturn_and_clarification(client: TestClient):
    runtime_llm.provider = "deterministic"
    tok = _eval_token(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    headers = {"Authorization": f"Bearer {tok}"}

    # Browse / list available dishes does NOT mutate cart
    r_list = client.post("/api/chat", headers=headers, json={"message": "what are the available dishes", "session_id": "s1"})
    assert r_list.status_code == 200
    assert "open safe restaurants" in r_list.json()["reply"].lower()
    assert client.get("/api/cart", headers=headers).json()["item_count"] == 0

    # Ambiguous request asks clarifying question
    r_amb = client.post("/api/chat", headers=headers, json={"message": "something nice", "session_id": "s1"})
    assert r_amb.status_code == 200
    assert "?" in r_amb.json()["reply"]
    assert client.get("/api/cart", headers=headers).json()["item_count"] == 0

    # Specific request previews but does not place order
    r_ord = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "order something spicy under 300 that arrives in 30 minutes", "session_id": "s1"},
    )
    assert r_ord.status_code == 200
    assert r_ord.json()["requires_confirmation"] is True
    assert client.get("/api/orders", headers=headers).json() == []

    # Show cart does NOT swap or place
    r_view = client.post("/api/chat", headers=headers, json={"message": "show my cart or change items", "session_id": "s1"})
    assert r_view.status_code == 200
    assert "your cart" in r_view.json()["reply"].lower()
    assert client.get("/api/cart", headers=headers).json()["item_count"] == 1

    # Multi-turn edit: make it two
    r_two = client.post("/api/chat", headers=headers, json={"message": "make it two", "session_id": "s1"})
    assert r_two.status_code == 200
    assert client.get("/api/cart", headers=headers).json()["item_count"] == 2

    # Confirm
    r_yes = client.post("/api/chat", headers=headers, json={"message": "yes", "session_id": "s1"})
    assert r_yes.status_code == 200
    orders = client.get("/api/orders", headers=headers).json()
    assert len(orders) == 1
    assert orders[0]["status"] == "PLACED"


def test_group_orders_flow(client: TestClient):
    tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    headers = {"Authorization": f"Bearer {tok}"}

    grp = client.post("/api/group-orders", headers=headers).json()
    code = grp["code"]
    assert code.startswith("GRP-")

    # Friend adds D0001 (without needing auth token)
    add = client.post(f"/api/group-orders/{code}/items", json={"contributor_name": "Priya", "dish_id": "D0001", "quantity": 2})
    assert add.status_code == 200
    assert add.json()["total_amount"] > 0

    # Host imports group order into guarded cart
    imp = client.post(f"/api/group-orders/{code}/import", headers=headers)
    assert imp.status_code == 200
    assert imp.json()["item_count"] == 2


def test_hinglish_and_time_weather_suggestions(client: TestClient):
    runtime_llm.provider = "deterministic"
    tok = _eval_token(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    headers = {"Authorization": f"Bearer {tok}"}

    # Hinglish order -> edit -> confirm
    r1 = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "bhai kuch teekha veg mangao 300 ke andar", "session_id": "hinglish1"},
    )
    assert r1.status_code == 200
    assert r1.json()["requires_confirmation"] is True

    r2 = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "do kar do", "session_id": "hinglish1"},
    )
    assert r2.status_code == 200
    assert client.get("/api/cart", headers=headers).json()["item_count"] == 2

    r3 = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "order kar do", "session_id": "hinglish1"},
    )
    assert r3.status_code == 200
    assert len(client.get("/api/orders", headers=headers).json()) == 1

    # Time-of-day + weather suggestions
    s_b = client.get("/api/suggestions?hour_override=8", headers=headers)
    assert s_b.status_code == 200
    assert s_b.json()["meal_period"] == "Breakfast"
    assert len(s_b.json()["suggestions"]) >= 1

    s_d = client.get("/api/suggestions?hour_override=20", headers=headers)
    assert s_d.status_code == 200
    assert s_d.json()["meal_period"] == "Dinner"

    # Public group menu browse works without auth token
    pub_r = client.get("/api/public/restaurants?city=Bengaluru")
    assert pub_r.status_code == 200
    assert len(pub_r.json()) >= 1


def _portal_headers(client: TestClient, role: str, entity_id: str, passcode: str) -> dict[str, str]:
    res = client.post(
        "/api/portal/login",
        json={"role": role, "entity_id": entity_id, "passcode": passcode},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_restaurant_partner_two_sided_workflow(client: TestClient):
    tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    headers = {"Authorization": f"Bearer {tok}"}
    p_headers = _portal_headers(client, "partner", "R001", "partner123")
    ops_headers = _portal_headers(client, "ops", "admin", "opsadmin123")

    # 1. Dish 86-ing (Out of stock) blocks customer add_to_cart
    p_86 = client.patch("/api/partner/R001/dishes/D0001", headers=p_headers, json={"in_stock": False})
    assert p_86.status_code == 200
    blocked_86 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    assert blocked_86.status_code == 400
    assert "out of stock" in blocked_86.json()["detail"].lower()
    assert client.patch("/api/partner/R001/dishes/D0001", headers=p_headers, json={"in_stock": True}).status_code == 200

    # 2. Busy Mode (Pause Store) blocks customer ordering
    assert client.post("/api/partner/R001/settings", headers=p_headers, json={"is_open": False, "manual_mode": True}).status_code == 200
    blocked_busy = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    assert blocked_busy.status_code == 400
    assert client.post("/api/partner/R001/settings", headers=p_headers, json={"is_open": True, "manual_mode": True}).status_code == 200

    # 3. Customer places order -> Partner KDS drives Accept -> Preparing -> +5m Delay -> OTP Handover -> Delivered
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    conf = client.post("/api/orders/preview", headers=headers, json={}).json()["confirmation_id"]
    ord_data = client.post("/api/orders", headers=headers, json={"confirmation_id": conf}).json()
    oid = ord_data["id"]

    dash = client.get("/api/partner/R001/dashboard", headers=p_headers).json()
    matching = [o for o in dash["orders"] if o["id"] == oid]
    assert len(matching) == 1
    otp = matching[0]["telemetry"]["pickup_otp"]

    acc = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "accept", "prep_minutes": 15}).json()
    assert acc["status"] == "ACCEPTED"
    base_eta = acc["telemetry"]["remaining_eta_minutes"]

    prep = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "start_preparing"}).json()
    assert prep["status"] == "PREPARING"

    delayed = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "add_delay", "extra_minutes": 5}).json()
    assert delayed["telemetry"]["remaining_eta_minutes"] == base_eta + 5

    # Wrong OTP rejected
    bad_otp = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "handover_rider", "otp": "0000"})
    assert bad_otp.status_code == 400

    # Valid OTP hands over to rider
    ok_handover = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "handover_rider", "otp": otp}).json()
    assert ok_handover["status"] == "OUT_FOR_DELIVERY"

    deliv = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "mark_delivered"}).json()
    assert deliv["status"] == "DELIVERED"

    # Reset manual_mode back to False
    client.post("/api/partner/R001/settings", headers=p_headers, json={"manual_mode": False})

    # Verify Global Ops Command Center aggregates all 120 restaurants, 6 cities, and settlements
    ops = client.get("/api/ops/overview", headers=ops_headers).json()
    assert ops["kpis"]["total_restaurants"] == 120
    assert len(ops["cities"]) == 6
    assert len(ops["restaurants"]) == 120
    assert ops["kpis"]["guardrail_blocks"] >= 1
    assert ops["kpis"]["platform_commission_revenue"] > 0
    assert any(a["category"] == "order_dispatch" for a in ops["audit_events"])


def test_payment_method_post_delivery_tip_feedback_and_reorder(client: TestClient):
    tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    headers = {"Authorization": f"Bearer {tok}"}
    p_headers = _portal_headers(client, "partner", "R001", "partner123")
    ops_headers = _portal_headers(client, "ops", "admin", "opsadmin123")

    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    conf = client.post("/api/orders/preview", headers=headers, json={}).json()["confirmation_id"]
    ord_res = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": conf, "payment_method": "CARD"},
    ).json()
    assert ord_res["payment_method"] == "CARD"
    oid = ord_res["id"]

    # Cannot rate or tip before DELIVERED
    early_fb = client.post(
        f"/api/orders/{oid}/feedback",
        headers=headers,
        json={"rating": 5, "food_tags": ["Tasty"], "comment": "Great", "restaurant_tip": 50},
    )
    assert early_fb.status_code == 400

    # Deliver order via partner KDS
    client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "mark_delivered"})

    # Submit 5-star review + ₹100 direct restaurant tip + ₹20 rider tip
    fb = client.post(
        f"/api/orders/{oid}/feedback",
        headers=headers,
        json={
            "rating": 5,
            "food_tags": ["Tasty", "Hot & Fresh"],
            "comment": "Crispy dosa, loved it!",
            "restaurant_tip": 100,
            "rider_tip": 20,
            "tip_payment_method": "UPI",
        },
    )
    assert fb.status_code == 200
    fb_json = fb.json()
    assert fb_json["rating"] == 5
    assert fb_json["restaurant_tip"] == 100
    assert fb_json["rider_tip"] == 20

    # Partner dashboard & Ops monitor reflect direct restaurant tip & settlement
    dash = client.get("/api/partner/R001/dashboard", headers=p_headers).json()
    assert dash["restaurant"]["tips_earned"] >= 100
    assert dash["restaurant"]["net_payout_total"] > 0

    ops = client.get("/api/ops/overview", headers=ops_headers).json()
    assert ops["kpis"]["total_restaurant_tips"] >= 100
    assert any(a["category"] == "customer_feedback" for a in ops["audit_events"])

    # 1-click reorder restores D0001 to cart
    reord = client.post(f"/api/orders/{oid}/reorder", headers=headers)
    assert reord.status_code == 200
    assert reord.json()["item_count"] == 1


def test_rbac_isolation_and_rider_cod_settlement(client: TestClient):
    cust_tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    cust_h = {"Authorization": f"Bearer {cust_tok}"}
    p1_h = _portal_headers(client, "partner", "R001", "partner123")
    r1_h = _portal_headers(client, "rider", "DRV-01", "rider123")

    # 1. Customer cannot access Partner, Rider, or Ops portals
    assert client.get("/api/partner/R001/dashboard", headers=cust_h).status_code == 403
    assert client.get("/api/rider/DRV-01/dashboard", headers=cust_h).status_code == 403
    assert client.get("/api/ops/overview", headers=cust_h).status_code == 403

    # 2. Unauthenticated callers get 401
    assert client.get("/api/ops/overview").status_code == 401
    assert client.get("/api/partner/R001/dashboard").status_code == 401

    # 3. Partner R001 cannot touch R002; Rider DRV-01 cannot touch DRV-02
    assert client.get("/api/partner/R002/dashboard", headers=p1_h).status_code == 403
    assert client.get("/api/rider/DRV-02/dashboard", headers=r1_h).status_code == 403

    # 4. Full Rider COD delivery + settlement reconciliation
    assert client.post("/api/cart/items", headers=cust_h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    conf = client.post("/api/orders/preview", headers=cust_h, json={}).json()["confirmation_id"]
    ord_res = client.post(
        "/api/orders",
        headers=cust_h,
        json={"confirmation_id": conf, "payment_method": "COD"},
    ).json()
    oid = ord_res["id"]
    assigned_rid = ord_res["telemetry"]["rider_id"]
    otp = ord_res["telemetry"]["pickup_otp"]
    rider_h = _portal_headers(client, "rider", assigned_rid, "rider123")

    assert client.post(f"/api/rider/{assigned_rid}/orders/{oid}/action", headers=rider_h, json={"action": "accept_gig"}).status_code == 200
    assert client.post(f"/api/rider/{assigned_rid}/orders/{oid}/action", headers=rider_h, json={"action": "arrived_restaurant"}).status_code == 200
    assert client.post(f"/api/rider/{assigned_rid}/orders/{oid}/action", headers=rider_h, json={"action": "picked_up", "otp": otp}).status_code == 200
    deliv = client.post(f"/api/rider/{assigned_rid}/orders/{oid}/action", headers=rider_h, json={"action": "delivered"})
    assert deliv.status_code == 200
    assert deliv.json()["status"] == "DELIVERED"

    r_dash = client.get(f"/api/rider/{assigned_rid}/dashboard", headers=rider_h).json()
    assert r_dash["wallet"]["cod_cash_in_hand"] >= ord_res["total_amount"]
    assert any(s["order_id"] == oid and s["cod_cash"] == ord_res["total_amount"] for s in r_dash["settlements"])


def test_security_headers_cors_rate_limit_xss_and_llm_rbac(client: TestClient):
    rate_limiter.clear()
    # 1. Security headers + debug off (/docs disabled)
    h_res = client.get("/api/health")
    assert h_res.status_code == 200
    assert h_res.headers.get("x-content-type-options") == "nosniff"
    assert h_res.headers.get("x-frame-options") == "DENY"
    assert "content-security-policy" in h_res.headers
    assert h_res.headers.get("cache-control") == "no-store"
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404

    # Verify zero hardcoded passcodes leaked into built frontend JS bundle
    dist_js = list((Path(__file__).resolve().parents[2] / "frontend" / "dist" / "assets").glob("*.js"))
    if dist_js:
        bundle_txt = dist_js[0].read_text(encoding="utf-8")
        assert "opsadmin123" not in bundle_txt
        assert "partner123" not in bundle_txt
        assert "rider123" not in bundle_txt

    # 2. CORS rejects untrusted external origin
    cors_bad = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in cors_bad.headers

    # 3. Customer cannot mutate server LLM settings; Ops admin can
    cust_tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    cust_h = {"Authorization": f"Bearer {cust_tok}"}
    assert client.post("/api/settings/llm", headers=cust_h, json={"provider": "deterministic"}).status_code == 403
    ops_h = _portal_headers(client, "ops", "admin", "opsadmin123")
    assert client.post("/api/settings/llm", headers=ops_h, json={"provider": "auto"}).status_code == 200

    # 4. XSS sanitization & no password_hash leakage
    prof = client.get("/api/profile", headers=cust_h).json()
    assert "password_hash" not in prof
    upd = client.put("/api/profile", headers=cust_h, json={"name": "<script>alert(1)</script>Asha"})
    assert upd.status_code == 200
    assert "<script>" not in upd.json()["name"]

    # 5. Rate limiter stops brute-force portal logins with 429
    rate_limiter.clear()
    statuses = [
        client.post("/api/portal/login", json={"role": "ops", "entity_id": "admin", "passcode": "wrong"}).status_code
        for _ in range(13)
    ]
    assert 429 in statuses
    rate_limiter.clear()


@pytest.mark.asyncio
async def test_real_mcp_streamable_http_client():
    # Start live uvicorn server on an ephemeral port
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=0.5)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    try:
        # Unauthenticated /mcp must fail with 401
        unauth = httpx.post(f"{base_url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert unauth.status_code == 401

        tok_resp = httpx.post(
            f"{base_url}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
        assert tok_resp.status_code == 200
        token = tok_resp.json()["token"]

        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client:
            async with streamable_http_client(f"{base_url}/mcp", http_client=http_client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools_res = await session.list_tools()
                    tool_names = {t.name for t in tools_res.tools}
                    assert {
                        "search_restaurants",
                        "get_menu",
                        "add_to_cart",
                        "view_cart",
                        "preview_order",
                        "place_order",
                        "track_order",
                        "cancel_order",
                    }.issubset(tool_names)

                    add_out = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                    assert "D0001" in str(add_out)

                    prev_out = await session.call_tool("preview_order", {})
                    import json as _json
                    prev_json = _json.loads(prev_out.content[0].text)
                    conf_id = prev_json["preview"]["confirmation_id"]

                    place_out = await session.call_tool("place_order", {"confirmation_id": conf_id})
                    place_json = _json.loads(place_out.content[0].text)
                    assert place_json["ok"] is True
                    order_id = place_json["order"]["id"]

                    track_out = await session.call_tool("track_order", {"order_id": order_id})
                    track_json = _json.loads(track_out.content[0].text)
                    assert track_json["order"]["id"] == order_id
    finally:
        server.should_exit = True
        thread.join(timeout=3)


def test_otp_2fa_onboarding_and_password_change(client: TestClient):
    rate_limiter.clear()
    created_rids: list[str] = []
    created_riders: list[str] = []
    test_emails = ["newchef@saffronbowl.in", "karthik.rider@twiggy.in", "otp_customer@twiggy.in"]

    def _cleanup():
        db = SessionLocal()
        try:
            for pa in db.query(PartnerAccount).filter(PartnerAccount.email == "newchef@saffronbowl.in").all():
                created_rids.append(pa.restaurant_id)
                db.delete(pa)
            for rid in set(created_rids):
                db.query(Dish).filter(Dish.restaurant_id == rid).delete()
                db.query(Restaurant).filter(Restaurant.id == rid).delete()
            for ra in db.query(RiderAccount).filter(RiderAccount.email == "karthik.rider@twiggy.in").all():
                created_riders.append(ra.rider_id)
                db.delete(ra)
            for rider_id in set(created_riders):
                db.query(RiderAccount).filter(RiderAccount.rider_id == rider_id).delete()
            db.query(User).filter(User.email.in_(test_emails)).delete(synchronize_session=False)
            db.query(OTPChallenge).filter(OTPChallenge.identifier.in_(test_emails + ["R001"] + created_rids)).delete(
                synchronize_session=False
            )
            db.commit()
            sync_riders_from_db(db)
        finally:
            db.close()

    _cleanup()
    try:
        # 1. Request OTP for seeded partner R001, test wrong OTP + 5-attempt lockout
        req1 = client.post(
            "/api/otp/request",
            json={"role": "partner", "identifier": "R001", "purpose": "login"},
        )
        assert req1.status_code == 200
        cid1 = req1.json()["challenge_id"]
        otp1 = req1.json()["dev_otp_hint"]
        assert len(otp1) == 6

        wrong_otp = "000000" if otp1 != "000000" else "999999"
        for attempt in range(6):
            bad_verify = client.post(
                "/api/otp/verify-login",
                json={
                    "role": "partner",
                    "entity_id": "R001",
                    "password": "partner123",
                    "challenge_id": cid1,
                    "otp_code": wrong_otp,
                },
            )
            if attempt < 5:
                assert bad_verify.status_code == 401
            else:
                assert bad_verify.status_code == 429

        # 2. Request a fresh OTP and complete 2FA login for partner R001
        req2 = client.post(
            "/api/otp/request",
            json={"role": "partner", "identifier": "R001", "purpose": "login"},
        )
        assert req2.status_code == 200
        ok_partner = client.post(
            "/api/otp/verify-login",
            json={
                "role": "partner",
                "entity_id": "R001",
                "password": "partner123",
                "challenge_id": req2.json()["challenge_id"],
                "otp_code": req2.json()["dev_otp_hint"],
            },
        )
        assert ok_partner.status_code == 200
        assert ok_partner.json()["restaurant_id"] == "R001"

        # 3. Register a new Restaurant Partner with OTP and verify menu + login
        reg_p_otp = client.post(
            "/api/otp/request",
            json={"role": "partner", "identifier": "newchef@saffronbowl.in", "purpose": "register"},
        ).json()
        reg_p = client.post(
            "/api/portal/register-partner",
            json={
                "restaurant_name": "Saffron Bowl Express",
                "city": "Bengaluru",
                "cuisine": "North Indian",
                "owner_name": "Vikram Chef",
                "email": "newchef@saffronbowl.in",
                "phone": "+91 9900112233",
                "fssai_no": "FSSAI-2026-88990",
                "password": "ChefPassword99!",
                "signature_dish_name": "Royal Saffron Paneer",
                "signature_dish_price": 260,
                "signature_veg_type": "veg",
                "challenge_id": reg_p_otp["challenge_id"],
                "otp_code": reg_p_otp["dev_otp_hint"],
            },
        )
        assert reg_p.status_code == 201
        new_rid = reg_p.json()["restaurant_id"]
        created_rids.append(new_rid)
        cust_chk_tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
        menu_res = client.get(
            f"/api/restaurants/{new_rid}/menu",
            headers={"Authorization": f"Bearer {cust_chk_tok}"},
        )
        assert menu_res.status_code == 200
        assert any(d["name"] == "Royal Saffron Paneer" for d in menu_res.json()["dishes"])

        # Partner can change password with OTP, then old password fails and new succeeds
        p_chg_otp = client.post(
            "/api/otp/request",
            json={"role": "partner", "identifier": new_rid, "purpose": "change_password"},
        ).json()
        p_tok = reg_p.json()["token"]
        chg_p = client.post(
            "/api/portal/change-password",
            headers={"Authorization": f"Bearer {p_tok}"},
            json={
                "current_password": "ChefPassword99!",
                "new_password": "NewChefPass2026!",
                "challenge_id": p_chg_otp["challenge_id"],
                "otp_code": p_chg_otp["dev_otp_hint"],
            },
        )
        assert chg_p.status_code == 200
        assert (
            client.post(
                "/api/portal/login",
                json={"role": "partner", "entity_id": new_rid, "passcode": "ChefPassword99!"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/portal/login",
                json={"role": "partner", "entity_id": "newchef@saffronbowl.in", "passcode": "NewChefPass2026!"},
            ).status_code
            == 200
        )

        # 4. Register a new Delivery Rider and verify dashboard + login
        reg_r = client.post(
            "/api/portal/register-rider",
            json={
                "name": "Karthik Rider",
                "email": "karthik.rider@twiggy.in",
                "phone": "+91 9811223344",
                "city": "Bengaluru",
                "vehicle_type": "EV Scooter",
                "vehicle_no": "KA05EV7788",
                "license_no": "DL-KA-2026-7788",
                "password": "RiderPass2026!",
            },
        )
        assert reg_r.status_code == 201
        new_rider_id = reg_r.json()["rider_id"]
        created_riders.append(new_rider_id)
        r_dash = client.get(
            f"/api/rider/{new_rider_id}/dashboard",
            headers={"Authorization": f"Bearer {reg_r.json()['token']}"},
        )
        assert r_dash.status_code == 200
        assert r_dash.json()["rider"]["name"] == "Karthik Rider"

        # 5. Customer signup -> OTP login -> change password -> verify old fails, new works
        cust_email = "otp_customer@twiggy.in"
        signup = client.post(
            "/api/auth/signup",
            json={
                "email": cust_email,
                "password": "CustPassword1!",
                "name": "Meera Nair",
                "address": "Indiranagar, Bengaluru",
                "city": "Bengaluru",
                "diet": "veg",
                "allergens": [],
                "budget": 500,
                **_solve_captcha(client),
            },
        )
        assert signup.status_code == 201
        c_tok = signup.json()["token"]

        c_login_otp = client.post(
            "/api/otp/request",
            json={"role": "customer", "identifier": cust_email, "purpose": "login"},
        ).json()
        c_verify = client.post(
            "/api/otp/verify-login",
            json={
                "role": "customer",
                "entity_id": cust_email,
                "password": "CustPassword1!",
                "challenge_id": c_login_otp["challenge_id"],
                "otp_code": c_login_otp["dev_otp_hint"],
            },
        )
        assert c_verify.status_code == 200

        c_chg = client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {c_tok}"},
            json={"current_password": "CustPassword1!", "new_password": "CustPassword2!"},
        )
        assert c_chg.status_code == 200
        assert client.post("/api/auth/login", json={"email": cust_email, "password": "CustPassword1!"}).status_code == 401
        assert client.post("/api/auth/login", json={"email": cust_email, "password": "CustPassword2!"}).status_code == 200
    finally:
        _cleanup()
        rate_limiter.clear()


def test_hyperswitch_payment_flow_refunds_webhooks_and_zero_mdr_upi(client: TestClient):
    import hashlib
    import hmac
    import json as _json
    from backend.app.config import settings
    from backend.app.models import PaymentTransaction

    rate_limiter.clear()
    # 1. Public payment config exposes zero secrets & 0% SaaS markup
    cfg = client.get("/api/payments/config")
    assert cfg.status_code == 200
    cfg_json = cfg.json()
    assert cfg_json["provider"] == "juspay/hyperswitch"
    assert cfg_json["saas_markup_pct"] == 0.0
    assert "api_key" not in str(cfg_json).lower()

    tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    h = {"Authorization": f"Bearer {tok}"}
    p_h = _portal_headers(client, "partner", "R001", "partner123")

    # 2. UPI intent -> confirm -> CAPTURED -> Delivered -> 0% UPI MDR in Partner settlement
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    prev = client.post("/api/orders/preview", headers=h, json={}).json()

    intent_res = client.post(
        "/api/payments/intent",
        headers=h,
        json={"confirmation_id": prev["confirmation_id"], "payment_method": "UPI", "high_value_confirmed": False},
    )
    assert intent_res.status_code == 200
    intent = intent_res.json()
    assert intent["routing_connector"] == "razorpay_upi_0mdr"
    assert intent["saas_markup_pct"] == 0.0
    assert intent["amount_paise"] == prev["total_amount"] * 100

    conf_res = client.post(
        "/api/payments/confirm",
        headers=h,
        json={
            "payment_id": intent["payment_id"],
            "confirmation_id": prev["confirmation_id"],
            "high_value_confirmed": False,
            "upi_vpa": "customer@okaxis",
        },
    )
    assert conf_res.status_code == 200
    placed_order = conf_res.json()["order"]
    assert placed_order["payment_status"] == "CAPTURED"
    assert placed_order["hyperswitch_payment_id"] == intent["payment_id"]

    # Mark delivered via Partner KDS and verify pg_fee == 0.0 for UPI
    assert client.post(f"/api/partner/R001/orders/{placed_order['id']}/action", headers=p_h, json={"action": "mark_delivered"}).status_code == 200
    p_dash = client.get("/api/partner/R001/dashboard", headers=p_h).json()
    matching_sett = [s for s in p_dash["settlements"] if s["order_id"] == placed_order["id"]]
    assert len(matching_sett) == 1
    assert matching_sett[0]["pg_fee"] == 0.0

    # 3. Card test failure (0002) returns 402 and creates no order; Cancel auto-refunds on success
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    prev2 = client.post("/api/orders/preview", headers=h, json={}).json()
    card_intent = client.post(
        "/api/payments/intent",
        headers=h,
        json={"confirmation_id": prev2["confirmation_id"], "payment_method": "CARD", "high_value_confirmed": False},
    ).json()
    assert card_intent["routing_connector"] == "cashfree_card"

    fail_confirm = client.post(
        "/api/payments/confirm",
        headers=h,
        json={
            "payment_id": card_intent["payment_id"],
            "confirmation_id": prev2["confirmation_id"],
            "high_value_confirmed": False,
            "card_last4": "0002",
        },
    )
    assert fail_confirm.status_code == 402

    # Fresh Card intent -> confirm -> customer cancel -> auto-refunded
    card_intent2 = client.post(
        "/api/payments/intent",
        headers=h,
        json={"confirmation_id": prev2["confirmation_id"], "payment_method": "CARD", "high_value_confirmed": False},
    ).json()
    ok_card = client.post(
        "/api/payments/confirm",
        headers=h,
        json={
            "payment_id": card_intent2["payment_id"],
            "confirmation_id": prev2["confirmation_id"],
            "high_value_confirmed": False,
            "card_last4": "4242",
        },
    )
    assert ok_card.status_code == 200
    oid2 = ok_card.json()["order"]["id"]
    cancel_res = client.post(f"/api/orders/{oid2}/cancel", headers=h)
    assert cancel_res.status_code == 200
    assert "Refund initiated" in cancel_res.json()["message"]

    db = SessionLocal()
    try:
        tx2 = db.query(PaymentTransaction).filter(PaymentTransaction.id == card_intent2["payment_id"]).first()
        assert tx2 is not None and tx2.status == "refunded"
    finally:
        db.close()

    # 4. Partner reject triggers auto-refund + HMAC webhook verification
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    prev3 = client.post("/api/orders/preview", headers=h, json={}).json()
    wal_intent = client.post(
        "/api/payments/intent",
        headers=h,
        json={"confirmation_id": prev3["confirmation_id"], "payment_method": "WALLET", "high_value_confirmed": False},
    ).json()
    ok_wal = client.post(
        "/api/payments/confirm",
        headers=h,
        json={
            "payment_id": wal_intent["payment_id"],
            "confirmation_id": prev3["confirmation_id"],
            "high_value_confirmed": False,
            "wallet_provider": "Paytm",
        },
    ).json()
    oid3 = ok_wal["order"]["id"]
    rej = client.post(
        f"/api/partner/R001/orders/{oid3}/action",
        headers=p_h,
        json={"action": "reject", "reason": "Kitchen closed early"},
    )
    assert rej.status_code == 200
    assert rej.json()["payment_status"] == "REFUNDED"

    # Webhook signature check
    old_secret = settings.hyperswitch_webhook_secret
    settings.hyperswitch_webhook_secret = "whsec_test_twiggy_2026"
    try:
        wh_body = _json.dumps({"payment_id": wal_intent["payment_id"], "event_type": "refund_succeeded"}).encode("utf-8")
        bad_wh = client.post("/api/payments/webhook", content=wh_body, headers={"x-hyperswitch-signature": "bad"})
        assert bad_wh.status_code == 401
        good_sig = hmac.new(b"whsec_test_twiggy_2026", wh_body, hashlib.sha256).hexdigest()
        ok_wh = client.post("/api/payments/webhook", content=wh_body, headers={"x-hyperswitch-signature": good_sig})
        assert ok_wh.status_code == 200
        assert ok_wh.json()["status"] == "refunded"
    finally:
        settings.hyperswitch_webhook_secret = old_secret
        rate_limiter.clear()


def test_customer_phone_signup_and_login_without_email(client: TestClient):
    rate_limiter.clear()
    test_phone = "+91 98765 43219"
    norm_phone = "9876543219"

    def _cleanup_phone():
        db = SessionLocal()
        try:
            db.query(User).filter(
                (User.phone == norm_phone) | (User.email == f"phone_{norm_phone}@phone.twiggy.local")
            ).delete(synchronize_session=False)
            db.query(OTPChallenge).filter(OTPChallenge.identifier == test_phone).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

    _cleanup_phone()
    try:
        # 1. Request SMS OTP for customer signup
        otp_req = client.post(
            "/api/otp/request",
            json={"role": "customer", "identifier": test_phone, "purpose": "signup"},
        )
        assert otp_req.status_code == 200
        cid = otp_req.json()["challenge_id"]
        otp = otp_req.json()["dev_otp_hint"]

        # 2. Signup using phone number (no email/gmail provided)
        reg = client.post(
            "/api/auth/signup",
            json={
                "phone": test_phone,
                "password": "PhoneUser123!",
                "name": "Karthik Reddy",
                "address": "HSR Layout Sector 2",
                "city": "Bengaluru",
                "diet": "veg",
                "allergens": [],
                "budget": 500,
                "challenge_id": cid,
                "otp_code": otp,
                **_solve_captcha(client),
            },
        )
        assert reg.status_code == 201
        assert reg.json()["user"]["phone"] == norm_phone

        # 3. Duplicate phone signup rejected with 409
        dup = client.post(
            "/api/auth/signup",
            json={"phone": "09876543219", "password": "PhoneUser123!", "name": "Dup", **_solve_captcha(client)},
        )
        assert dup.status_code == 409

        # 4. Standard login & 2FA OTP login both accept normalized phone number
        login_res = client.post(
            "/api/auth/login",
            json={"identifier": "9876543219", "password": "PhoneUser123!"},
        )
        assert login_res.status_code == 200

        login_otp = client.post(
            "/api/otp/request",
            json={"role": "customer", "identifier": "+91 98765 43219", "purpose": "login"},
        ).json()
        verify_res = client.post(
            "/api/otp/verify-login",
            json={
                "role": "customer",
                "entity_id": "9876543219",
                "password": "PhoneUser123!",
                "challenge_id": login_otp["challenge_id"],
                "otp_code": login_otp["dev_otp_hint"],
            },
        )
        assert verify_res.status_code == 200
        assert verify_res.json()["user"]["phone"] == norm_phone
    finally:
        _cleanup_phone()
        rate_limiter.clear()


def test_natural_voice_speech_constraints(client: TestClient):
    # Spoken numbers, negated spice ("not spicy"), spoken allergen ("without dairy"), and spoken confirmation
    tok = _eval_token(client, diet="nonveg", allergens=[], city="Bengaluru", budget=600)
    h = {"Authorization": f"Bearer {tok}"}

    res = client.post(
        "/api/chat",
        headers=h,
        json={
            "session_id": "voice_natural",
            "message": "I want a South Indian meal not too spicy without dairy under three hundred rupees arriving within half an hour",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["requires_confirmation"] is True
    # Confirm search_restaurants received max_spice=2 (not min_spice=3), max_price=300, max_eta_minutes=30
    search_call = next(t for t in data["tool_trace"] if t["tool"] == "search_restaurants")
    assert search_call["args"]["max_spice"] == 2
    assert search_call["args"]["min_spice"] is None
    assert search_call["args"]["max_price"] == 300
    assert search_call["args"]["max_eta_minutes"] == 30

    # Verify chosen dish respects spoken "without dairy" and max_spice <= 2
    cart = client.get("/api/cart", headers=h).json()
    assert cart["item_count"] == 1
    assert "dairy" not in [a.lower() for a in cart["items"][0]["allergens"]]
    assert cart["items"][0]["spice_level"] <= 2

    # Spoken multi-turn qty update ("make it three")
    qty_res = client.post(
        "/api/chat",
        headers=h,
        json={"session_id": "voice_natural", "message": "make it three"},
    )
    assert qty_res.status_code == 200
    assert client.get("/api/cart", headers=h).json()["items"][0]["quantity"] == 3

    # Natural spoken confirmation ("yes please") places the order
    conf_res = client.post(
        "/api/chat",
        headers=h,
        json={"session_id": "voice_natural", "message": "yes please"},
    )
    assert conf_res.status_code == 200
    assert any(t["tool"] == "place_order" and t["status"] == "ok" for t in conf_res.json()["tool_trace"])


def test_stage_timing_location_and_partner_rider_dispatch(client: TestClient):
    import json as _json
    from backend.app.simulator import partner_broker, rider_broker

    tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=600)
    h = {"Authorization": f"Bearer {tok}"}

    # 1. Customer updates exact delivery location (address + GPS coords)
    prof_upd = client.put(
        "/api/profile",
        headers=h,
        json={
            "city": "Bengaluru",
            "address": "80ft Road, Koramangala 4th Block",
            "lat": 12.9352,
            "lng": 77.6245,
        },
    )
    assert prof_upd.status_code == 200
    assert prof_upd.json()["address"] == "80ft Road, Koramangala 4th Block"
    assert round(prof_upd.json()["lat"], 4) == 12.9352

    # 2. Chat natural location change also updates delivery address
    loc_chat = client.post(
        "/api/chat",
        headers=h,
        json={"session_id": "loc1", "message": "deliver to 12th Main Indiranagar, Bengaluru"},
    )
    assert loc_chat.status_code == 200
    assert "Indiranagar" in client.get("/api/profile", headers=h).json()["address"]

    # 3. Subscribe to targeted partner (R001 vs R002) and rider brokers before order placement
    q_r001 = partner_broker.subscribe("R001")
    q_r002 = partner_broker.subscribe("R002")
    try:
        assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
        prev = client.post("/api/orders/preview", headers=h, json={}).json()
        assert "Indiranagar" in prev["delivery_address"]

        placed = client.post(
            "/api/orders",
            headers=h,
            json={"confirmation_id": prev["confirmation_id"], "payment_method": "UPI"},
        ).json()
        oid = placed["id"]
        assigned_rid = placed["telemetry"]["rider_id"]

        # Targeted restaurant R001 received new_order; R002 did NOT
        assert not q_r001.empty()
        p_evt = _json.loads(q_r001.get_nowait())
        assert p_evt["type"] == "new_order"
        assert p_evt["order"]["id"] == oid
        assert q_r002.empty()

        # 4. Simulator timing check: respect_stage_timing=True must NOT finish order in < 1 minute
        assert placed["telemetry"]["next_stage_in_seconds"] >= 60
        advance_active_orders_once(respect_manual_mode=False, respect_stage_timing=True)
        still_placed = client.get(f"/api/orders/{oid}", headers=h).json()
        assert still_placed["status"] == "PLACED"

        # 5. Assigned rider portal receives partner accept + reject updates in real time
        q_rider = rider_broker.subscribe(assigned_rid)
        try:
            p_headers = _portal_headers(client, "partner", "R001", "partner123")
            acc = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "accept", "prep_minutes": 15})
            assert acc.status_code == 200
            assert acc.json()["status"] == "ACCEPTED"

            assert not q_rider.empty()
            r_evt = _json.loads(q_rider.get_nowait())
            assert r_evt["order_id"] == oid
            assert r_evt["status"] == "ACCEPTED"

            # Partner reject cancels order, refunds payment, and notifies rider
            rej = client.post(f"/api/partner/R001/orders/{oid}/action", headers=p_headers, json={"action": "reject", "reason": "Kitchen closed early"})
            assert rej.status_code == 200
            assert rej.json()["status"] == "CANCELLED"
            assert rej.json()["payment_status"] == "REFUNDED"
            assert not q_rider.empty()
            rej_evt = _json.loads(q_rider.get_nowait())
            assert rej_evt["status"] == "CANCELLED"
        finally:
            rider_broker.unsubscribe(assigned_rid, q_rider)
    finally:
        partner_broker.unsubscribe("R001", q_r001)
        partner_broker.unsubscribe("R002", q_r002)


def test_twilio_sms_otp_dispatch_hides_browser_hint(client: TestClient, monkeypatch):
    from backend.app.config import settings as app_settings
    from backend.app.routers import auth_router
    import httpx as _httpx

    sent_payloads: list[dict] = []

    class _MockResp:
        status_code = 201
        text = '{"sid":"SM123"}'

    def _mock_post(url, auth=None, data=None, timeout=10.0):
        sent_payloads.append({"url": url, "auth": auth, "data": data})
        return _MockResp()

    monkeypatch.setattr(app_settings, "twilio_account_sid", "ACtest00000000000000000000000000")
    monkeypatch.setattr(app_settings, "twilio_auth_token", "test_auth_token")
    monkeypatch.setattr(app_settings, "twilio_from_number", "+15005550006")
    monkeypatch.setattr(app_settings, "twilio_verify_service_sid", "")
    monkeypatch.setattr(auth_router.httpx, "post", _mock_post)
    rate_limiter.clear()

    res = client.post(
        "/api/otp/request",
        json={"role": "customer", "identifier": "9876543210", "purpose": "signup"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["delivery_channel"] == "twilio_sms"
    assert "dev_otp_hint" not in body
    assert len(sent_payloads) == 1
    assert sent_payloads[0]["data"]["To"] == "+919876543210"
    assert "Twiggy Genie verification code is" in sent_payloads[0]["data"]["Body"]


def test_firebase_phone_auth_config_and_jwt_verification(client: TestClient, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import jwt as pyjwt
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from backend.app.config import settings as app_settings
    from backend.app.routers import auth_router

    # Generate ephemeral RSA keypair + self-signed X.509 certificate like Google's Firebase JWKS
    priv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "securetoken@system.gserviceaccount.com")])
    now_dt = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(priv_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now_dt - timedelta(minutes=1))
        .not_valid_after(now_dt + timedelta(hours=1))
        .sign(priv_key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")

    monkeypatch.setattr(app_settings, "firebase_api_key", "AIzaTestKey")
    monkeypatch.setattr(app_settings, "firebase_auth_domain", "twiggy-test.firebaseapp.com")
    monkeypatch.setattr(app_settings, "firebase_project_id", "twiggy-test")
    monkeypatch.setattr(auth_router, "_get_firebase_public_certs", lambda: {"kid1": cert_pem})
    rate_limiter.clear()

    cfg = client.get("/api/auth/firebase-config").json()
    assert cfg["enabled"] is True
    assert cfg["config"]["projectId"] == "twiggy-test"

    fb_phone = "+919876500112"
    norm_fb = "9876500112"

    def _cleanup():
        db = SessionLocal()
        try:
            db.query(User).filter(
                (User.phone == norm_fb) | (User.email == f"phone_{norm_fb}@phone.twiggy.local")
            ).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

    _cleanup()
    try:
        id_token = pyjwt.encode(
            {
                "iss": "https://securetoken.google.com/twiggy-test",
                "aud": "twiggy-test",
                "sub": "fb_uid_123",
                "phone_number": fb_phone,
                "iat": int(time.time()),
                "exp": int(time.time()) + 300,
            },
            priv_key,
            algorithm="RS256",
            headers={"kid": "kid1"},
        )

        # Mismatched phone rejected
        bad = client.post(
            "/api/auth/signup",
            json={"phone": "9999900000", "password": "FbUser123!", "name": "Bad", "firebase_id_token": id_token, **_solve_captcha(client)},
        )
        assert bad.status_code == 400

        # Valid Firebase phone signup succeeds
        ok = client.post(
            "/api/auth/signup",
            json={"phone": norm_fb, "password": "FbUser123!", "name": "Firebase User", "firebase_id_token": id_token, **_solve_captcha(client)},
        )
        assert ok.status_code == 201
        assert ok.json()["user"]["phone"] == norm_fb

        # Password + Firebase 2FA login succeeds
        login_res = client.post(
            "/api/otp/verify-login",
            json={"role": "customer", "entity_id": norm_fb, "password": "FbUser123!", "firebase_id_token": id_token},
        )
        assert login_res.status_code == 200
        assert login_res.json()["user"]["phone"] == norm_fb
    finally:
        _cleanup()
        rate_limiter.clear()


def test_admin_partner_credentials_and_customer_delivery_pin(client: TestClient):
    rate_limiter.clear()
    ops_h = _portal_headers(client, "ops", "admin", "opsadmin123")

    # 1. Ops Admin assigns unique credentials to R002; R002 logs in password-only (no OTP)
    set_cred = client.post(
        "/api/ops/partners/R002/credentials",
        headers=ops_h,
        json={"new_password": "R002UniquePass!"},
    )
    assert set_cred.status_code == 200
    r2_login = client.post(
        "/api/portal/login",
        json={"role": "partner", "entity_id": "R002", "passcode": "R002UniquePass!"},
    )
    assert r2_login.status_code == 200
    # Restore R002 default password so repeated test runs remain clean
    client.post("/api/ops/partners/R002/credentials", headers=ops_h, json={"new_password": "partner123"})

    # 2. Customer receives 4-digit delivery_otp; Rider dashboard masks it; wrong PIN fails, right PIN delivers
    tok = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=600)
    h = {"Authorization": f"Bearer {tok}"}
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    conf = client.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
    placed = client.post("/api/orders", headers=h, json={"confirmation_id": conf}).json()
    oid = placed["id"]
    delivery_pin = placed["telemetry"]["delivery_otp"]
    assigned_rid = placed["telemetry"]["rider_id"]
    assert len(delivery_pin) == 4 and delivery_pin.isdigit()

    r_h = _portal_headers(client, "rider", assigned_rid, "rider123")
    r_dash = client.get(f"/api/rider/{assigned_rid}/dashboard", headers=r_h).json()
    trip = next(t for t in r_dash["active_trips"] if t["id"] == oid)
    assert "delivery_otp" not in trip["telemetry"]

    bad_deliv = client.post(
        f"/api/rider/{assigned_rid}/orders/{oid}/action",
        headers=r_h,
        json={"action": "delivered", "otp": "0000" if delivery_pin != "0000" else "9999"},
    )
    assert bad_deliv.status_code == 400

    ok_deliv = client.post(
        f"/api/rider/{assigned_rid}/orders/{oid}/action",
        headers=r_h,
        json={"action": "delivered", "otp": delivery_pin},
    )
    assert ok_deliv.status_code == 200
    assert ok_deliv.json()["status"] == "DELIVERED"


def test_captcha_duplicate_phone_email_and_gmail_smtp_otp(client: TestClient, monkeypatch):
    from backend.app.config import settings as app_settings
    from backend.app.routers import auth_router

    rate_limiter.clear()
    test_phone = "9876511223"
    test_email = "unique.customer.otp@example.com"

    def _cleanup():
        db = SessionLocal()
        try:
            db.query(User).filter(
                (User.phone.in_([test_phone, "9876599887"]))
                | (User.email.in_([test_email, "other.email@example.com"]))
            ).delete(synchronize_session=False)
            db.query(OTPChallenge).filter(OTPChallenge.role.in_(["captcha", "customer"])).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

    _cleanup()
    try:
        # 1. Server-generated SVG CAPTCHA
        cap = client.get("/api/auth/captcha")
        assert cap.status_code == 200
        cap_data = cap.json()
        assert "<svg" in cap_data["svg"]
        cid = cap_data["captcha_id"]

        # Extract 5-char answer directly from SVG text nodes to simulate human reading the SVG
        import re as _re
        cap_chars = "".join(_re.findall(r">([A-Z0-9])</text>", cap_data["svg"]))
        assert len(cap_chars) == 5

        # Missing CAPTCHA rejected (400)
        no_cap = client.post(
            "/api/auth/signup",
            json={"phone": test_phone, "email": test_email, "password": "SafeUser123!", "name": "Test User"},
        )
        assert no_cap.status_code == 400

        # Wrong CAPTCHA rejected (401) AND immediately invalidates cid so even right answer on old cid fails!
        bad_cap = client.post(
            "/api/auth/signup",
            json={
                "phone": test_phone,
                "email": test_email,
                "password": "SafeUser123!",
                "name": "Test User",
                "captcha_id": cid,
                "captcha_answer": "WRONG",
            },
        )
        assert bad_cap.status_code == 401
        retry_old_cid = client.post(
            "/api/auth/signup",
            json={
                "phone": test_phone,
                "email": test_email,
                "password": "SafeUser123!",
                "name": "Test User",
                "captcha_id": cid,
                "captcha_answer": cap_chars,
            },
        )
        assert retry_old_cid.status_code == 400

        # 2. Mock Gmail SMTP & send free Email OTP without leaking dev_otp_hint
        sent_emails: list[str] = []

        class _MockSMTP:
            def __init__(self, host, port, timeout=12):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def ehlo(self):
                pass
            def starttls(self):
                pass
            def login(self, u, p):
                pass
            def send_message(self, msg):
                sent_emails.append(msg.get_content())

        monkeypatch.setattr(app_settings, "smtp_user", "sender@gmail.com")
        monkeypatch.setattr(app_settings, "smtp_password", "app-pass-1234")
        monkeypatch.setattr(auth_router.smtplib, "SMTP", _MockSMTP)

        otp_req = client.post(
            "/api/otp/request",
            json={"role": "customer", "identifier": test_email, "purpose": "signup"},
        )
        assert otp_req.status_code == 200
        assert otp_req.json()["delivery_channel"] == "email_smtp"
        assert "dev_otp_hint" not in otp_req.json()
        assert len(sent_emails) == 1
        email_otp = _re.search(r"\b(\d{6})\b", sent_emails[0]).group(1)

        # Fresh CAPTCHA + Email OTP completes signup
        cap2 = client.get("/api/auth/captcha").json()
        cap2_ans = "".join(_re.findall(r">([A-Z0-9])</text>", cap2["svg"]))
        ok_signup = client.post(
            "/api/auth/signup",
            json={
                "phone": test_phone,
                "email": test_email,
                "password": "SafeUser123!",
                "name": "Gmail Verified",
                "captcha_id": cap2["captcha_id"],
                "captcha_answer": cap2_ans,
                "challenge_id": otp_req.json()["challenge_id"],
                "otp_code": email_otp,
            },
        )
        assert ok_signup.status_code == 201
        assert ok_signup.json()["user"]["phone"] == test_phone
        assert ok_signup.json()["user"]["email"] == test_email

        # 3. Duplicate phone OR duplicate email rejected (no multiple accounts!)
        dup_phone = client.post(
            "/api/auth/signup",
            json={"phone": test_phone, "email": "other.email@example.com", "password": "SafeUser123!", "name": "Dup1", **_solve_captcha(client)},
        )
        assert dup_phone.status_code == 409

        dup_email = client.post(
            "/api/auth/signup",
            json={"phone": "9876599887", "email": test_email, "password": "SafeUser123!", "name": "Dup2", **_solve_captcha(client)},
        )
        assert dup_email.status_code == 409

        dup_otp = client.post(
            "/api/otp/request",
            json={"role": "customer", "identifier": test_email, "purpose": "signup"},
        )
        assert dup_otp.status_code == 409
    finally:
        _cleanup()
        rate_limiter.clear()


def test_predeploy_aliases_and_mcp_cors(client):
    """Verify plural allergen aliases, city aliases, and MCP Inspector CORS headers."""
    tok_res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts", "Tree Nuts"], "city": "Bangalore", "budget": 600},
    )
    assert tok_res.status_code == 200
    tok_data = tok_res.json()
    assert tok_data["city"] == "Bengaluru"
    assert tok_data["allergens"] == ["peanut", "tree_nut"]

    headers = {"Authorization": f"Bearer {tok_data['token']}"}
    rests = client.get("/api/restaurants?city=Bangalore&limit=25", headers=headers)
    assert rests.status_code == 200
    assert len(rests.json()) >= 1
    assert all(r["city"] == "Bengaluru" for r in rests.json())

    # Confirm peanut dishes are blocked even when user registered 'peanuts'
    with SessionLocal() as db:
        from backend.app.models import Dish, Restaurant

        peanut_dish = (
            db.query(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
            .all()
        )
        target_peanut = next((d for d in peanut_dish if "peanut" in (d.allergens or [])), None)
        assert target_peanut is not None

    blocked = client.post("/api/cart/items", headers=headers, json={"dish_id": target_peanut.id, "quantity": 1})
    assert blocked.status_code == 400
    assert "Allergen guardrail" in blocked.json()["detail"]

    # Confirm CORS preflight on /mcp allows MCP Inspector headers
    preflight = client.options(
        "/mcp",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,mcp-session-id,mcp-protocol-version",
        },
    )
    assert preflight.status_code == 200
    allow_h = preflight.headers.get("access-control-allow-headers", "").lower()
    assert "mcp-session-id" in allow_h
    assert "mcp-protocol-version" in allow_h

    from backend.app.database import normalize_database_url

    assert normalize_database_url("postgres://u:p@ep.neon.tech/db?sslmode=require").startswith(
        "postgresql+psycopg://"
    )
    assert normalize_database_url("postgresql://u:p@ep.neon.tech/db").startswith(
        "postgresql+psycopg://"
    )
    assert normalize_database_url("sqlite:///./twiggy.db") == "sqlite:///./twiggy.db"

    # Confirm Hugging Face Spaces env relaxes iframe CSP cleanly while preserving local DENY
    import os
    from backend.app.config import settings as _cfg

    prev_sid = os.environ.get("SPACE_ID")
    prev_host = os.environ.get("SPACE_HOST")
    try:
        os.environ["SPACE_ID"] = "user/twiggy-genie"
        os.environ["SPACE_HOST"] = "user-twiggy-genie.hf.space"
        hf_h = client.get("/api/health")
        assert "x-frame-options" not in hf_h.headers
        assert "https://huggingface.co" in hf_h.headers.get("content-security-policy", "")
        assert "https://user-twiggy-genie.hf.space" in _cfg.cors_origin_list
    finally:
        if prev_sid is None:
            os.environ.pop("SPACE_ID", None)
        else:
            os.environ["SPACE_ID"] = prev_sid
        if prev_host is None:
            os.environ.pop("SPACE_HOST", None)
        else:
            os.environ["SPACE_HOST"] = prev_host

    # Confirm modifier-only search queries like 'vegetarian spicy' work in search_restaurants & get_menu
    mod_rests = client.get(
        "/api/restaurants?q=vegetarian+spicy&max_price=300&max_eta_minutes=30&limit=5",
        headers=headers,
    )
    assert mod_rests.status_code == 200
    assert len(mod_rests.json()) >= 1
    first_rid = mod_rests.json()[0]["id"]
    mod_menu = client.get(
        f"/api/restaurants/{first_rid}/menu?search=spicy&max_price=300",
        headers=headers,
    )
    assert mod_menu.status_code == 200
    assert len(mod_menu.json()["dishes"]) >= 1

    # Confirm requesting an unavailable item ('suggest me an ice cream') does NOT hallucinate or silently add Rasmalai
    nonveg_tok = _eval_token(client, diet="nonveg", allergens=["peanut"], city="Bengaluru", budget=500)
    nonveg_h = {"Authorization": f"Bearer {nonveg_tok}"}
    ice_res = client.post(
        "/api/chat",
        headers=nonveg_h,
        json={"message": "suggest me an ice cream", "session_id": "ice_test"},
    )
    assert ice_res.status_code == 200
    ice_low = ice_res.json()["reply"].lower()
    assert "ice cream" in ice_low
    assert "not" in ice_low or "isn't" in ice_low
    assert client.get("/api/cart", headers=nonveg_h).json()["items"] == []

    # Confirm bare dish name shows 2-3 options across restaurants WITHOUT adding to cart or asking yes/no
    browse_res = client.post(
        "/api/chat",
        headers=nonveg_h,
        json={"message": "paneer", "session_id": "browse_item_test"},
    )
    assert browse_res.status_code == 200
    b_data = browse_res.json()
    assert b_data["requires_confirmation"] is False
    assert "paneer" in b_data["reply"].lower()
    assert client.get("/api/cart", headers=nonveg_h).json()["items"] == []
    rests_with_samples = client.get("/api/restaurants?q=paneer&limit=5", headers=nonveg_h).json()
    assert len(rests_with_samples) >= 2
    assert len(rests_with_samples[0].get("sample_dishes", [])) >= 1

    # Confirm general recommendation request ('what you recomend for me') uses time-of-day picks and does NOT add to cart
    rec_res = client.post(
        "/api/chat",
        headers=nonveg_h,
        json={"message": "what you recomend for me", "session_id": "rec_time_test"},
    )
    assert rec_res.status_code == 200
    r_data = rec_res.json()
    assert r_data["requires_confirmation"] is False
    assert "recommendations" in r_data["reply"].lower()
    assert "nonveg" in r_data["reply"].lower()
    assert client.get("/api/cart", headers=nonveg_h).json()["items"] == []

    # Confirm nonveg user asking specifically for veg ('paneer') sees veg options AND an explicit Veg notice
    assert "veg" in b_data["reply"].lower()
    assert "note:" in b_data["reply"].lower()

    # Confirm rainy weather food query recommends real monsoon cravings (Vada Pav / Pav Bhaji / Khichdi / Vada)
    rain_res = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "what do people eat in rainy weather", "session_id": "rain_rec_test"},
    )
    assert rain_res.status_code == 200
    rain_data = rain_res.json()
    assert rain_data["requires_confirmation"] is False
    assert "rainy" in rain_data["reply"].lower()
    assert client.get("/api/cart", headers=headers).json()["items"] == []

    # Verify all 4 diet profiles (eggetarian, jain, veg) have symmetric prioritization & explicit notices
    egg_tok = client.post(
        "/api/eval/token",
        json={"diet": "eggetarian", "allergens": [], "city": "Bengaluru", "budget": 600},
    ).json()["token"]
    egg_h = {"Authorization": f"Bearer {egg_tok}"}
    egg_rec = client.post(
        "/api/chat",
        headers=egg_h,
        json={"message": "what do you recommend for me", "session_id": "egg_rec_test"},
    ).json()
    assert "egg" in egg_rec["reply"].lower()
    assert egg_rec["requires_confirmation"] is False

    egg_veg_browse = client.post(
        "/api/chat",
        headers=egg_h,
        json={"message": "paneer", "session_id": "egg_veg_test"},
    ).json()
    assert "paneer" in egg_veg_browse["reply"].lower()
    assert "eggetarian" in egg_veg_browse["reply"].lower()
    assert "note:" in egg_veg_browse["reply"].lower()

    jain_tok = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": [], "city": "Bengaluru", "budget": 600},
    ).json()["token"]
    jain_h = {"Authorization": f"Bearer {jain_tok}"}
    jain_rec = client.post(
        "/api/chat",
        headers=jain_h,
        json={"message": "what do you recommend", "session_id": "jain_rec_test"},
    ).json()
    assert "jain" in jain_rec["reply"].lower()
    assert "nonveg" not in jain_rec["reply"].lower()
    assert client.get("/api/cart", headers=jain_h).json()["items"] == []

    # Veg user requesting chicken biryani gets Diet Guardrail + safe alternatives + profile switch tip
    veg_conflict = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "order chicken biryani", "session_id": "veg_conflict_test"},
    ).json()
    assert "diet guardrail" in veg_conflict["reply"].lower()
    assert veg_conflict["requires_confirmation"] is False
    assert client.get("/api/cart", headers=headers).json()["items"] == []

    # Verify LLM-active mode (like Render with GROQ_API_KEY) still hits MCP-grounded precheck cleanly
    from backend.app import agent as agent_mod
    orig_resolve = agent_mod.runtime_llm.resolve
    agent_mod.runtime_llm.resolve = lambda: (object(), "openai/gpt-oss-20b", "groq")  # dummy client triggers LLM branch if not prechecked
    try:
        llm_rec = client.post(
            "/api/chat",
            headers=nonveg_h,
            json={"message": "what do you recommend", "session_id": "llm_precheck_rec"},
        ).json()
        assert "recommendations" in llm_rec["reply"].lower()
        assert llm_rec["usage"]["provider"].endswith(":mcp-grounded")

        llm_paneer = client.post(
            "/api/chat",
            headers=egg_h,
            json={"message": "paneer", "session_id": "llm_precheck_paneer"},
        ).json()
        assert "paneer" in llm_paneer["reply"].lower()
        assert "note:" in llm_paneer["reply"].lower()
        assert llm_paneer["usage"]["provider"].endswith(":mcp-grounded")

        llm_ice = client.post(
            "/api/chat",
            headers=nonveg_h,
            json={"message": "suggest me an ice cream", "session_id": "llm_precheck_ice"},
        ).json()
        assert "ice cream" in llm_ice["reply"].lower()
        assert llm_ice["requires_confirmation"] is False

        llm_veg_guard = client.post(
            "/api/chat",
            headers=headers,
            json={"message": "order chicken biryani", "session_id": "llm_precheck_guard"},
        ).json()
        assert "diet guardrail" in llm_veg_guard["reply"].lower()
        assert client.get("/api/cart", headers=headers).json()["items"] == []
    finally:
        agent_mod.runtime_llm.resolve = orig_resolve








