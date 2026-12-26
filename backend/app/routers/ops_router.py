import asyncio
import json
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import decode_token_claims, hash_password, require_ops_claims
from ..commerce import _log_audit, _order_to_out
from ..database import get_db
from ..models import AuditEvent, Dish, Order, OrderSettlement, PartnerAccount, Restaurant
from ..simulator import ops_broker, partner_settings, rider_runtime_state, telemetry_store

router = APIRouter(prefix="/api/ops", tags=["platform-ops"])


@router.get("/overview")
def get_ops_overview(
    city: str | None = None,
    q: str | None = None,
    status_filter: str = Query(default="all"),  # all, open, closed
    _claims: dict = Depends(require_ops_claims),
    db: Session = Depends(get_db),
):
    restaurants = db.query(Restaurant).order_by(Restaurant.id.asc()).all()
    dishes = db.query(Dish).all()
    orders = db.query(Order).order_by(Order.created_at.desc()).all()
    audits = db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(40).all()
    settlements = db.query(OrderSettlement).all()
    partner_accounts = {pa.restaurant_id: pa for pa in db.query(PartnerAccount).all()}

    dishes_by_rest = defaultdict(list)
    out_of_stock_count = 0
    for d in dishes:
        dishes_by_rest[d.restaurant_id].append(d)
        if not getattr(d, "in_stock", True):
            out_of_stock_count += 1

    orders_by_rest = defaultdict(list)
    status_counts = defaultdict(int)
    total_gmv = 0
    total_restaurant_tips = 0
    for o in orders:
        orders_by_rest[o.restaurant_id].append(o)
        status_counts[o.status] += 1
        if o.status != "CANCELLED":
            total_gmv += o.total_amount
            total_restaurant_tips += int(getattr(o, "restaurant_tip", 0) or 0)

    city_stats_map: dict[str, dict] = {}
    for r in restaurants:
        cs = city_stats_map.setdefault(
            r.city,
            {"city": r.city, "restaurants": 0, "open_restaurants": 0, "orders": 0, "active_orders": 0, "gmv": 0},
        )
        cs["restaurants"] += 1
        if r.is_open:
            cs["open_restaurants"] += 1
        for o in orders_by_rest[r.id]:
            cs["orders"] += 1
            if o.status not in ("DELIVERED", "CANCELLED"):
                cs["active_orders"] += 1
            if o.status != "CANCELLED":
                cs["gmv"] += o.total_amount

    rest_rows = []
    q_low = (q or "").strip().lower()
    for r in restaurants:
        if city and r.city.lower() != city.strip().lower():
            continue
        if status_filter == "open" and not r.is_open:
            continue
        if status_filter == "closed" and r.is_open:
            continue
        if q_low and q_low not in r.name.lower() and q_low not in r.id.lower() and q_low not in r.cuisine.lower():
            continue

        r_orders = orders_by_rest[r.id]
        r_dishes = dishes_by_rest[r.id]
        cfg = partner_settings.get(r.id, {"auto_accept": False, "manual_mode": False})
        active_cnt = sum(1 for o in r_orders if o.status not in ("DELIVERED", "CANCELLED"))
        unaccepted_cnt = sum(1 for o in r_orders if o.status == "PLACED")
        rev = sum(o.total_amount for o in r_orders if o.status != "CANCELLED")
        oos_cnt = sum(1 for d in r_dishes if not getattr(d, "in_stock", True))

        pa = partner_accounts.get(r.id)
        rest_rows.append(
            {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "partner_email": pa.email if pa else f"partner.{r.id.lower()}@twiggy.local",
                "is_open": r.is_open,
                "rating": r.rating,
                "manual_mode": cfg.get("manual_mode", False),
                "auto_accept": cfg.get("auto_accept", False),
                "total_orders": len(r_orders),
                "active_orders": active_cnt,
                "unaccepted_orders": unaccepted_cnt,
                "revenue": rev,
                "out_of_stock_dishes": oos_cnt,
                "total_dishes": len(r_dishes),
            }
        )

    # Sort restaurants with active orders / unaccepted orders first
    rest_rows.sort(key=lambda x: (-x["unaccepted_orders"], -x["active_orders"], -x["total_orders"], x["id"]))

    active_orders = [
        _order_to_out(o, db).model_dump(mode="json")
        for o in orders[:50]
        if o.status not in ("DELIVERED", "CANCELLED")
    ]
    recent_orders = [_order_to_out(o, db).model_dump(mode="json") for o in orders[:25]]

    delayed_count = sum(
        1
        for o in orders
        if o.status not in ("DELIVERED", "CANCELLED")
        and (telemetry_store.get(o.id) or {}).get("kitchen_delay_minutes", 0) > 0
    )
    now = datetime.now(timezone.utc)
    sla_breaches = []
    for o in orders:
        if o.status == "PLACED":
            created = o.created_at.replace(tzinfo=timezone.utc) if o.created_at.tzinfo is None else o.created_at
            age_s = (now - created).total_seconds()
            if age_s > 45:
                sla_breaches.append({"order_id": o.id, "restaurant_id": o.restaurant_id, "age_seconds": round(age_s)})

    platform_commission = round(sum(s.commission_fee + s.gst_on_commission for s in settlements), 2)
    net_rest_payouts = round(sum(s.net_restaurant_payout for s in settlements), 2)
    rider_payouts = sum(s.total_rider_earning for s in settlements)

    fleet = []
    for r_id, r_info in rider_runtime_state.items():
        active_cnt = sum(
            1
            for o in orders
            if o.status not in ("DELIVERED", "CANCELLED")
            and (telemetry_store.get(o.id) or {}).get("rider_id") == r_id
        )
        fleet.append({**r_info, "active_trips": active_cnt})

    return {
        "kpis": {
            "total_restaurants": len(restaurants),
            "open_restaurants": sum(1 for r in restaurants if r.is_open),
            "closed_or_paused": sum(1 for r in restaurants if not r.is_open),
            "total_dishes": len(dishes),
            "out_of_stock_dishes": out_of_stock_count,
            "total_orders": len(orders),
            "active_orders": sum(
                cnt for st, cnt in status_counts.items() if st not in ("DELIVERED", "CANCELLED")
            ),
            "unaccepted_orders": status_counts["PLACED"],
            "sla_breaches": len(sla_breaches),
            "delayed_orders": delayed_count,
            "delivered_orders": status_counts["DELIVERED"],
            "cancelled_orders": status_counts["CANCELLED"],
            "total_gmv": total_gmv,
            "total_restaurant_tips": total_restaurant_tips,
            "platform_commission_revenue": platform_commission,
            "net_restaurant_payouts": net_rest_payouts,
            "total_rider_payouts": rider_payouts,
            "guardrail_blocks": sum(1 for a in audits if a.category == "guardrail_block"),
        },
        "sla_breaches": sla_breaches,
        "fleet": fleet,
        "cities": sorted(city_stats_map.values(), key=lambda c: -c["orders"]),
        "restaurants": rest_rows,
        "active_orders": active_orders,
        "recent_orders": recent_orders,
        "audit_events": [
            {
                "id": a.id,
                "category": a.category,
                "restaurant_id": a.restaurant_id,
                "user_id": a.user_id,
                "summary": a.summary,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
    }


@router.get("/stream")
async def stream_ops_events(request: Request, token: str | None = Query(default=None)):
    claims = decode_token_claims(token or "")
    if not claims or claims.get("role") != "ops":
        raise HTTPException(status_code=401, detail="Ops Admin role required for /api/ops/stream.")
    queue = ops_broker.subscribe("global")

    async def gen():
        try:
            yield f"data: {json.dumps({'type': 'connected'})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            ops_broker.unsubscribe("global", queue)

    return StreamingResponse(gen(), media_type="text/event-stream")


class OpsPartnerPasswordBody(BaseModel):
    new_password: str = Field(min_length=6, max_length=128)
    email: str | None = Field(default=None, max_length=255)


@router.post("/partners/{restaurant_id}/credentials")
def ops_set_partner_credentials(
    restaurant_id: str,
    body: OpsPartnerPasswordBody,
    _claims: dict = Depends(require_ops_claims),
    db: Session = Depends(get_db),
):
    """Allow Ops Admin to assign or update unique login credentials for any partner restaurant."""
    rid = restaurant_id.strip().upper()
    rest = db.query(Restaurant).filter(Restaurant.id == rid).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    pa = db.query(PartnerAccount).filter(PartnerAccount.restaurant_id == rid).first()
    if not pa:
        pa = PartnerAccount(
            restaurant_id=rid,
            owner_name=f"{rest.name} Manager",
            email=(body.email or f"partner.{rid.lower()}@twiggy.local").strip().lower(),
            phone="+91-9800000000",
            fssai_no=f"FSSAI-{rid}-2026",
            password_hash=hash_password(body.new_password),
        )
        db.add(pa)
    else:
        pa.password_hash = hash_password(body.new_password)
        if body.email and body.email.strip():
            pa.email = body.email.strip().lower()
    db.commit()
    _log_audit(db, "admin_action", f"Ops updated credentials for {rid} ({pa.email})", rid)
    return {"ok": True, "restaurant_id": rid, "email": pa.email}
