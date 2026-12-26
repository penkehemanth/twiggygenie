import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import decode_token_claims, get_portal_claims
from ..commerce import _log_audit, _order_to_out
from ..database import get_db
from ..models import Dish, Order, OrderSettlement, Restaurant, User
from ..simulator import (
    ops_broker,
    order_broker,
    partner_broker,
    partner_settings,
    rider_broker,
    telemetry_store,
    upsert_order_settlement,
)

router = APIRouter(prefix="/api/partner", tags=["restaurant-partner"])


def _authorize_partner(restaurant_id: str, claims: dict) -> str:
    rid = restaurant_id.strip().upper()
    if claims.get("role") == "ops":
        return rid
    if claims.get("role") == "partner" and claims.get("restaurant_id") == rid:
        return rid
    raise HTTPException(
        status_code=403,
        detail="Forbidden: You can only manage your own restaurant.",
    )


class PartnerSettingsBody(BaseModel):
    is_open: bool | None = None
    auto_accept: bool | None = None
    manual_mode: bool | None = None


class DishAvailabilityBody(BaseModel):
    in_stock: bool | None = None
    prep_minutes: int | None = Field(default=None, ge=3, le=90)


class PartnerOrderActionBody(BaseModel):
    action: str  # accept, reject, start_preparing, add_delay, mark_ready, handover_rider, mark_delivered
    prep_minutes: int | None = Field(default=None, ge=3, le=90)
    extra_minutes: int = Field(default=5, ge=1, le=45)
    reason: str = "Restaurant is currently unable to fulfill this order."
    otp: str | None = None


@router.get("/restaurants")
def list_partner_restaurants(
    city: str | None = None,
    q: str | None = None,
    limit: int = Query(default=40, ge=1, le=120),
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    query = db.query(Restaurant)
    if claims.get("role") == "partner":
        query = query.filter(Restaurant.id == claims.get("restaurant_id"))
    if city:
        query = query.filter(Restaurant.city.ilike(city.strip()))
    if q:
        query = query.filter(Restaurant.name.ilike(f"%{q.strip()}%") | Restaurant.id.ilike(f"%{q.strip()}%"))
    rows = query.order_by(Restaurant.id.asc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "city": r.city,
            "cuisine": r.cuisine,
            "is_open": r.is_open,
            "rating": r.rating,
        }
        for r in rows
    ]


@router.get("/{restaurant_id}/dashboard")
def get_partner_dashboard(
    restaurant_id: str,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    rid = _authorize_partner(restaurant_id, claims)
    rest = db.query(Restaurant).filter(Restaurant.id == rid).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    cfg = partner_settings.setdefault(rid, {"auto_accept": False, "manual_mode": False})
    orders = (
        db.query(Order)
        .filter(Order.restaurant_id == rid)
        .order_by(Order.created_at.desc())
        .limit(30)
        .all()
    )
    dishes = db.query(Dish).filter(Dish.restaurant_id == rid).order_by(Dish.name.asc()).all()
    tips_earned = sum(int(getattr(o, "restaurant_tip", 0) or 0) for o in orders)
    settlements = (
        db.query(OrderSettlement)
        .filter(OrderSettlement.restaurant_id == rid)
        .order_by(OrderSettlement.created_at.desc())
        .limit(30)
        .all()
    )

    return {
        "restaurant": {
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "cuisine": rest.cuisine,
            "is_open": rest.is_open,
            "rating": rest.rating,
            "auto_accept": cfg["auto_accept"],
            "manual_mode": cfg["manual_mode"],
            "tips_earned": tips_earned,
            "net_payout_total": round(sum(s.net_restaurant_payout for s in settlements), 2),
            "commission_total": round(sum(s.commission_fee + s.gst_on_commission for s in settlements), 2),
        },
        "orders": [_order_to_out(o, db).model_dump(mode="json") for o in orders],
        "settlements": [
            {
                "order_id": s.order_id,
                "payment_method": s.payment_method,
                "gross_amount": s.gross_amount,
                "commission_fee": s.commission_fee,
                "gst_on_commission": s.gst_on_commission,
                "pg_fee": s.pg_fee,
                "tds_194o": s.tds_194o,
                "restaurant_tip": s.restaurant_tip,
                "net_payout": s.net_restaurant_payout,
            }
            for s in settlements
        ],
        "dishes": [
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "in_stock": bool(getattr(d, "in_stock", True)),
            }
            for d in dishes
        ],
    }


@router.post("/{restaurant_id}/settings")
def update_partner_settings(
    restaurant_id: str,
    body: PartnerSettingsBody,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    rid = _authorize_partner(restaurant_id, claims)
    rest = db.query(Restaurant).filter(Restaurant.id == rid).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    if body.is_open is not None:
        rest.is_open = body.is_open
        db.commit()
        _log_audit(
            db,
            "kitchen_action",
            f"{rest.id} {rest.name} set {'OPEN' if rest.is_open else 'BUSY PAUSE (CLOSED)'}",
            rest.id,
        )

    cfg = partner_settings.setdefault(rid, {"auto_accept": False, "manual_mode": False})
    if body.auto_accept is not None:
        cfg["auto_accept"] = body.auto_accept
    if body.manual_mode is not None:
        cfg["manual_mode"] = body.manual_mode

    partner_broker.publish(
        rid,
        {
            "type": "settings_updated",
            "is_open": rest.is_open,
            "auto_accept": cfg["auto_accept"],
            "manual_mode": cfg["manual_mode"],
        },
    )
    return {
        "id": rest.id,
        "is_open": rest.is_open,
        "auto_accept": cfg["auto_accept"],
        "manual_mode": cfg["manual_mode"],
    }


@router.patch("/{restaurant_id}/dishes/{dish_id}")
def update_partner_dish(
    restaurant_id: str,
    dish_id: str,
    body: DishAvailabilityBody,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    rid = _authorize_partner(restaurant_id, claims)
    did = dish_id.strip().upper()
    dish = db.query(Dish).filter(Dish.id == did, Dish.restaurant_id == rid).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found at this restaurant.")

    if body.in_stock is not None:
        dish.in_stock = body.in_stock
    if body.prep_minutes is not None:
        dish.prep_minutes = body.prep_minutes
    db.commit()
    _log_audit(
        db,
        "kitchen_action",
        f"{rid} updated {dish.name} ({did}): in_stock={dish.in_stock}, prep={dish.prep_minutes}m",
        rid,
    )

    return {
        "id": dish.id,
        "name": dish.name,
        "in_stock": bool(dish.in_stock),
        "prep_minutes": dish.prep_minutes,
    }


@router.post("/{restaurant_id}/orders/{order_id}/action")
def partner_order_action(
    restaurant_id: str,
    order_id: str,
    body: PartnerOrderActionBody,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    rid = _authorize_partner(restaurant_id, claims)
    oid = order_id.strip().upper()
    order = db.query(Order).filter(Order.id == oid, Order.restaurant_id == rid).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found for this restaurant.")

    rest = db.query(Restaurant).filter(Restaurant.id == rid).first()
    user = db.query(User).filter(User.id == order.user_id).first()
    tel = telemetry_store.init_order(order, rest, user)
    act = body.action.strip().lower()
    now = datetime.now(timezone.utc)

    if act == "accept":
        order.status = "ACCEPTED"
        if body.prep_minutes:
            tel["eta_breakdown"]["kitchen_prep_minutes"] = body.prep_minutes
            tel.setdefault("stage_durations", {})["PREPARING"] = max(90, body.prep_minutes * 60)
            tel["remaining_eta_minutes"] = (
                tel["eta_breakdown"]["o2a_minutes"]
                + body.prep_minutes
                + tel["eta_breakdown"]["last_mile_minutes"]
            )
            order.eta_minutes = tel["remaining_eta_minutes"]
        telemetry_store.reset_stage_ticks(order.id, new_status="ACCEPTED")
        tel["alert_message"] = f"Accepted by {order.restaurant_name} kitchen."
    elif act == "reject":
        if order.status in ("OUT_FOR_DELIVERY", "DELIVERED"):
            raise HTTPException(status_code=400, detail="Cannot reject after rider pickup.")
        order.status = "CANCELLED"
        if getattr(order, "hyperswitch_payment_id", None) and getattr(order, "payment_method", "UPI") != "COD":
            from ..payments import hyperswitch_service
            hyperswitch_service.refund_payment(db, order.hyperswitch_payment_id, reason=f"partner_rejected:{body.reason}")
            order.payment_status = "REFUNDED"
        telemetry_store.reset_stage_ticks(order.id, new_status="CANCELLED")
        tel["alert_message"] = f"Order declined by {order.restaurant_name}: {body.reason}"
    elif act == "start_preparing":
        order.status = "PREPARING"
        telemetry_store.reset_stage_ticks(order.id, new_status="PREPARING")
        tel["alert_message"] = f"Chef is preparing your order at {order.restaurant_name}."
    elif act == "add_delay":
        tel["kitchen_delay_minutes"] += body.extra_minutes
        tel["eta_breakdown"]["kitchen_prep_minutes"] += body.extra_minutes
        durs = tel.setdefault("stage_durations", {})
        durs["PREPARING"] = int(durs.get("PREPARING", 720)) + body.extra_minutes * 60
        tel["remaining_eta_minutes"] += body.extra_minutes
        order.eta_minutes = tel["remaining_eta_minutes"]
        tel["alert_message"] = (
            f"Kitchen is slightly busy (+{body.extra_minutes}m) at {order.restaurant_name}. "
            "Rider arrival adjusted."
        )
    elif act == "mark_ready":
        tel["food_ready"] = True
        tel["alert_message"] = f"Order packed & ready for pickup! OTP: {tel['pickup_otp']}"
    elif act == "handover_rider":
        if body.otp and body.otp.strip() != str(tel.get("pickup_otp")):
            raise HTTPException(
                status_code=400,
                detail=f"Pickup OTP mismatch. Expected {tel.get('pickup_otp')}.",
            )
        order.status = "OUT_FOR_DELIVERY"
        tel["food_ready"] = True
        tel["rider_accepted"] = True
        tel["rider_arrived"] = True
        telemetry_store.reset_stage_ticks(order.id, new_status="OUT_FOR_DELIVERY")
        tel["route_progress"] = max(0.25, tel.get("route_progress", 0.25))
        tel["alert_message"] = f"Handed over to {tel['driver_name']} — on the way!"
    elif act == "mark_delivered":
        order.status = "DELIVERED"
        tel["route_progress"] = 1.0
        tel["distance_remaining_km"] = 0.0
        tel["remaining_eta_minutes"] = 0
        telemetry_store.reset_stage_ticks(order.id, new_status="DELIVERED")
        tel["alert_message"] = "Delivered right at your doorstep!"
        upsert_order_settlement(db, order, tel)
    else:
        raise HTTPException(status_code=400, detail=f"Unknown action '{body.action}'.")

    order.updated_at = now
    tel["status"] = order.status
    db.commit()
    db.refresh(order)

    out = _order_to_out(order, db).model_dump(mode="json")
    status_evt = {
        "type": "order_status",
        "order_id": order.id,
        "user_id": order.user_id,
        "restaurant_id": rid,
        "restaurant_name": order.restaurant_name,
        "status": order.status,
        "eta_minutes": tel["remaining_eta_minutes"],
        "telemetry": tel,
        "updated_at": now.isoformat(),
    }
    order_broker.publish(order.user_id, status_evt)
    partner_broker.publish(rid, {"type": "order_updated", "order": out})
    ops_broker.publish("global", {"type": "order_updated", "order": out})
    if tel.get("rider_id"):
        rider_broker.publish(tel["rider_id"], {**status_evt, "order": out})
    _log_audit(db, "kitchen_action", f"{rid} action '{act}' on {order.id} -> {order.status}", rid, order.user_id)
    return out


@router.get("/{restaurant_id}/stream")
async def stream_partner_events(
    restaurant_id: str,
    request: Request,
    token: str | None = Query(default=None),
):
    claims = decode_token_claims(token or "")
    if not claims:
        raise HTTPException(status_code=401, detail="Unauthorized partner stream.")
    rid = _authorize_partner(restaurant_id, claims)
    queue = partner_broker.subscribe(rid)

    async def gen():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'restaurant_id': rid})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            partner_broker.unsubscribe(rid, queue)

    return StreamingResponse(gen(), media_type="text/event-stream")
