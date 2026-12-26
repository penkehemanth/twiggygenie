import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import decode_token_claims, get_portal_claims
from ..commerce import _log_audit, _order_to_out
from ..database import get_db
from ..models import Order, OrderSettlement, Restaurant, RiderAccount, User
from ..simulator import (
    ops_broker,
    order_broker,
    partner_broker,
    rider_broker,
    rider_runtime_state,
    telemetry_store,
    upsert_order_settlement,
)

router = APIRouter(prefix="/api/rider", tags=["delivery-rider"])


def _authorize_rider(rider_id: str, claims: dict) -> str:
    rid = rider_id.strip().upper()
    if claims.get("role") == "ops":
        return rid
    if claims.get("role") == "rider" and claims.get("rider_id") == rid:
        return rid
    raise HTTPException(status_code=403, detail="Forbidden: Rider can only access their own trips.")


class RiderStatusBody(BaseModel):
    online: bool


class RiderActionBody(BaseModel):
    action: str  # accept_gig | decline_gig | arrived_restaurant | picked_up | delivered
    otp: str | None = None


def _mask_customer_pin_for_rider(out: dict) -> dict:
    tel = out.get("telemetry")
    if isinstance(tel, dict):
        tel_copy = dict(tel)
        tel_copy.pop("delivery_otp", None)
        out["telemetry"] = tel_copy
    return out


@router.get("/{rider_id}/dashboard")
def get_rider_dashboard(
    rider_id: str,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    rid = _authorize_rider(rider_id, claims)
    profile = rider_runtime_state.get(rid)
    if not profile:
        raise HTTPException(status_code=404, detail=f"Rider '{rid}' not found.")

    all_orders = db.query(Order).order_by(Order.created_at.desc()).limit(80).all()
    assigned_trips = []
    for o in all_orders:
        tel = telemetry_store.get(o.id)
        if tel and tel.get("rider_id") == rid and o.status not in ("DELIVERED", "CANCELLED"):
            assigned_trips.append(_mask_customer_pin_for_rider(_order_to_out(o, db).model_dump(mode="json")))

    settlements = (
        db.query(OrderSettlement)
        .filter(OrderSettlement.rider_id == rid)
        .order_by(OrderSettlement.created_at.desc())
        .limit(30)
        .all()
    )

    total_earnings = sum(s.total_rider_earning for s in settlements)
    cod_cash_in_hand = sum(s.cod_cash_collected for s in settlements)
    net_payable = sum(s.net_rider_payable for s in settlements)

    return {
        "rider": profile,
        "active_trips": assigned_trips,
        "wallet": {
            "total_earnings": total_earnings,
            "cod_cash_in_hand": cod_cash_in_hand,
            "net_payable": net_payable,
            "completed_trips": len(settlements),
        },
        "settlements": [
            {
                "order_id": s.order_id,
                "restaurant_id": s.restaurant_id,
                "payment_method": s.payment_method,
                "base_pay": s.rider_base_pay,
                "distance_pay": s.rider_distance_pay,
                "surge_pay": s.rider_surge_pay,
                "rider_tip": s.rider_tip,
                "total_earning": s.total_rider_earning,
                "cod_cash": s.cod_cash_collected,
                "net_payable": s.net_rider_payable,
            }
            for s in settlements
        ],
    }


@router.post("/{rider_id}/status")
def toggle_rider_online(
    rider_id: str,
    body: RiderStatusBody,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    rid = _authorize_rider(rider_id, claims)
    if rid not in rider_runtime_state:
        raise HTTPException(status_code=404, detail="Rider not found.")
    rider_runtime_state[rid]["online"] = body.online
    ra = db.query(RiderAccount).filter(RiderAccount.rider_id == rid).first()
    if ra:
        ra.online = body.online
        db.commit()
    return rider_runtime_state[rid]


@router.post("/{rider_id}/orders/{order_id}/action")
def rider_trip_action(
    rider_id: str,
    order_id: str,
    body: RiderActionBody,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    rid = _authorize_rider(rider_id, claims)
    oid = order_id.strip().upper()
    order = db.query(Order).filter(Order.id == oid).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    rest = db.query(Restaurant).filter(Restaurant.id == order.restaurant_id).first()
    user = db.query(User).filter(User.id == order.user_id).first()
    tel = telemetry_store.init_order(order, rest, user)
    if tel.get("rider_id") != rid and claims.get("role") != "ops":
        raise HTTPException(status_code=403, detail="This trip is assigned to another rider.")

    act = body.action.strip().lower()
    now = datetime.now(timezone.utc)

    if act == "accept_gig":
        tel["rider_accepted"] = True
        tel["alert_message"] = f"Rider {tel['driver_name']} accepted & heading to restaurant."
    elif act == "decline_gig":
        new_tel = telemetry_store.reassign_rider(order, rest, user, rid)
        new_rid = new_tel["rider_id"]
        out = _order_to_out(order, db).model_dump(mode="json")
        rider_broker.publish(new_rid, {"type": "gig_offer", "order": out, "telemetry": new_tel})
        partner_broker.publish(order.restaurant_id, {"type": "order_updated", "order": out})
        order_broker.publish(
            order.user_id,
            {
                "type": "driver_telemetry",
                "order_id": order.id,
                "user_id": order.user_id,
                "status": order.status,
                "telemetry": new_tel,
            },
        )
        ops_broker.publish("global", {"type": "order_updated", "order": out})
        _log_audit(db, "rider_action", f"Rider {rid} declined {oid}; re-dispatched to {new_rid}", order.restaurant_id, order.user_id)
        return out
    elif act == "arrived_restaurant":
        tel["rider_accepted"] = True
        tel["rider_arrived"] = True
        tel["route_progress"] = max(0.25, tel.get("route_progress", 0.25))
        tel["alert_message"] = f"Rider {tel['driver_name']} arrived at {order.restaurant_name}."
    elif act == "picked_up":
        if body.otp and body.otp.strip() != str(tel.get("pickup_otp")):
            raise HTTPException(status_code=400, detail=f"Invalid Pickup OTP. Expected {tel.get('pickup_otp')}.")
        order.status = "OUT_FOR_DELIVERY"
        tel["rider_accepted"] = True
        tel["rider_arrived"] = True
        tel["food_ready"] = True
        telemetry_store.reset_stage_ticks(order.id, new_status="OUT_FOR_DELIVERY")
        tel["route_progress"] = max(0.3, tel.get("route_progress", 0.3))
        tel["alert_message"] = f"Picked up by {tel['driver_name']} — en route to {order.delivery_address}!"
    elif act == "delivered":
        if body.otp and body.otp.strip() != str(tel.get("delivery_otp")):
            raise HTTPException(
                status_code=400,
                detail="Invalid Customer Delivery Code. Ask the customer for the 4-digit delivery PIN.",
            )
        order.status = "DELIVERED"
        tel["route_progress"] = 1.0
        tel["distance_remaining_km"] = 0.0
        tel["remaining_eta_minutes"] = 0
        telemetry_store.reset_stage_ticks(order.id, new_status="DELIVERED")
        tel["alert_message"] = (
            f"Delivered! Collected ₹{order.total_amount} COD."
            if (getattr(order, "payment_method", "UPI") == "COD")
            else "Delivered right at your doorstep!"
        )
        upsert_order_settlement(db, order, tel)
    else:
        raise HTTPException(status_code=400, detail=f"Unknown rider action '{body.action}'.")

    order.updated_at = now
    tel["status"] = order.status
    db.commit()
    db.refresh(order)

    out = _order_to_out(order, db).model_dump(mode="json")
    order_broker.publish(
        order.user_id,
        {
            "type": "order_status",
            "order_id": order.id,
            "user_id": order.user_id,
            "restaurant_name": order.restaurant_name,
            "status": order.status,
            "eta_minutes": tel["remaining_eta_minutes"],
            "telemetry": tel,
            "updated_at": now.isoformat(),
        },
    )
    partner_broker.publish(order.restaurant_id, {"type": "order_updated", "order": out})
    ops_broker.publish("global", {"type": "order_updated", "order": out})
    _log_audit(db, "rider_action", f"Rider {rid} '{act}' on {oid} -> {order.status}", order.restaurant_id, order.user_id)
    return _mask_customer_pin_for_rider(out)


@router.get("/{rider_id}/stream")
async def stream_rider_events(
    rider_id: str,
    request: Request,
    token: str | None = Query(default=None),
):
    claims = decode_token_claims(token or "")
    if not claims:
        raise HTTPException(status_code=401, detail="Unauthorized rider stream.")
    rid = _authorize_rider(rider_id, claims)
    queue = rider_broker.subscribe(rid)

    async def gen():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'rider_id': rid})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            rider_broker.unsubscribe(rid, queue)

    return StreamingResponse(gen(), media_type="text/event-stream")
