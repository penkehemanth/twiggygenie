import asyncio
import json
import math
import random
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from .config import settings
from .database import SessionLocal
from .guardrails import ORDER_TRANSITIONS, haversine_km
from .models import Order, OrderSettlement, Restaurant, RiderAccount, User

RIDER_PROFILES = [
    {"rider_id": "DRV-01", "name": "Ravi Kumar", "rating": 4.9, "vehicle_no": "KA-01-EQ-4821", "city": "Bengaluru", "lat": 12.9716, "lng": 77.5946},
    {"rider_id": "DRV-02", "name": "Suresh M.", "rating": 4.8, "vehicle_no": "MH-02-DZ-1934", "city": "Mumbai", "lat": 19.0760, "lng": 72.8777},
    {"rider_id": "DRV-03", "name": "Ananya R.", "rating": 4.9, "vehicle_no": "DL-3C-AB-7740", "city": "Delhi", "lat": 28.6139, "lng": 77.2090},
    {"rider_id": "DRV-04", "name": "Vikram Singh", "rating": 4.7, "vehicle_no": "TS-09-FG-5512", "city": "Hyderabad", "lat": 17.3850, "lng": 78.4867},
    {"rider_id": "DRV-05", "name": "Karthik N.", "rating": 4.9, "vehicle_no": "TN-07-CD-8830", "city": "Bengaluru", "lat": 12.9810, "lng": 77.6120},
    {"rider_id": "DRV-06", "name": "Pooja Patel", "rating": 4.8, "vehicle_no": "MH-12-XY-3019", "city": "Pune", "lat": 18.5204, "lng": 73.8567},
    {"rider_id": "DRV-07", "name": "Arjun V.", "rating": 4.8, "vehicle_no": "TN-09-AZ-2211", "city": "Chennai", "lat": 13.0827, "lng": 80.2707},
]

rider_runtime_state: dict[str, dict[str, Any]] = {
    r["rider_id"]: {**r, "online": True} for r in RIDER_PROFILES
}


def sync_riders_from_db(db) -> None:
    """Load seeded & newly onboarded riders from RiderAccount into runtime dispatch pool."""
    rows = db.query(RiderAccount).all()
    for row in rows:
        rider_runtime_state[row.rider_id] = {
            "rider_id": row.rider_id,
            "name": row.name,
            "rating": row.rating,
            "vehicle_no": row.vehicle_no,
            "vehicle_type": row.vehicle_type,
            "phone": row.phone,
            "email": row.email,
            "city": row.city,
            "lat": row.lat,
            "lng": row.lng,
            "online": row.online,
        }


class OrderEventBroker:
    """In-memory pub/sub for live order status, partner, rider & ops SSE updates."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)

    def subscribe(self, channel: str) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._subscribers[channel].add(q)
        return q

    def unsubscribe(self, channel: str, q: asyncio.Queue[str]) -> None:
        self._subscribers[channel].discard(q)
        if not self._subscribers[channel]:
            self._subscribers.pop(channel, None)

    def publish(self, channel: str, event: dict[str, Any]) -> None:
        queues = list(self._subscribers.get(channel, ()))
        if not queues:
            return
        payload = json.dumps(event)
        for q in queues:
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass


class OrderTelemetryStore:
    """
    In-memory real-time state (Redis pattern) for driver GPS, backward-scheduled dispatch,
    batching, and dynamic 4-stage ETA recalculations.
    """

    def __init__(self) -> None:
        self._states: dict[str, dict[str, Any]] = {}

    def _choose_rider(self, order_id: str, city: str, r_lat: float, r_lng: float, declined: set[str]) -> tuple[dict[str, Any], bool]:
        online = [
            r for r in rider_runtime_state.values()
            if r["online"] and r["rider_id"] not in declined
        ]
        if not online:
            online = list(rider_runtime_state.values())

        same_city = [r for r in online if r["city"].lower() == (city or "").lower()] or online

        # Check Order Batching: can we bundle with an active rider within 2.5km who has 1 active trip?
        for r in same_city:
            active_for_r = [
                st for st in self._states.values()
                if st.get("rider_id") == r["rider_id"]
                and st.get("status") not in ("DELIVERED", "CANCELLED")
                and st.get("order_id") != order_id
            ]
            if len(active_for_r) == 1:
                dist = haversine_km(r["lat"], r["lng"], r_lat, r_lng)
                if dist <= 3.0:
                    return r, True

        # Pick nearest available rider
        same_city.sort(key=lambda r: haversine_km(r["lat"], r["lng"], r_lat, r_lng))
        return same_city[0], False

    def init_order(
        self,
        order: Order,
        rest: Restaurant | None,
        user: User | None,
    ) -> dict[str, Any]:
        if order.id in self._states:
            return self._states[order.id]

        r_lat = rest.lat if rest else 12.9716
        r_lng = rest.lng if rest else 77.5946
        u_lat = user.lat if user else r_lat + 0.015
        u_lng = user.lng if user else r_lng + 0.015
        city = rest.city if rest else (user.city if user else "Bengaluru")

        rng = random.Random(order.id)
        rider, batched = self._choose_rider(order.id, city, r_lat, r_lng, set())

        spawn_lat = rider["lat"] + rng.uniform(-0.004, 0.004)
        spawn_lng = rider["lng"] + rng.uniform(-0.004, 0.004)
        first_mile_km = haversine_km(spawn_lat, spawn_lng, r_lat, r_lng)
        last_mile_km = max(0.4, haversine_km(r_lat, r_lng, u_lat, u_lng))

        o2a_min = 2
        first_mile_min = max(2, round(first_mile_km * 2.5))
        last_mile_min = max(5, round(last_mile_km * 2.5))
        kitchen_prep_min = max(8, order.eta_minutes - last_mile_min)
        kitchen_delay_min = rng.choice([0, 0, 3])
        pickup_otp = str(rng.randint(1000, 9999))
        delivery_otp = str(random.Random(f"{order.id}:delivery").randint(1000, 9999))

        # Backward scheduling: if kitchen prep exceeds first-mile + 4 min, defer rider ping until kitchen warms up
        backward_wait = max(0, kitchen_prep_min - (first_mile_min + 4))
        dispatch_mode = "BACKWARD_SCHEDULED" if backward_wait > 0 else "IMMEDIATE_DISPATCH"
        now_ts = time.time()
        stage_durations = {
            "PLACED": max(60, o2a_min * 60),
            "ACCEPTED": max(60, first_mile_min * 30),
            "PREPARING": max(90, kitchen_prep_min * 60),
            "OUT_FOR_DELIVERY": max(90, last_mile_min * 60),
        }
        cur_dur = stage_durations.get(order.status, 120)

        state = {
            "order_id": order.id,
            "user_id": order.user_id,
            "restaurant_id": order.restaurant_id,
            "status": order.status,
            "pickup_otp": pickup_otp,
            "delivery_otp": delivery_otp,
            "food_ready": False,
            "rider_id": rider["rider_id"],
            "driver_name": rider["name"],
            "driver_rating": rider["rating"],
            "vehicle_no": rider["vehicle_no"],
            "rider_accepted": False,
            "rider_arrived": False,
            "batched": batched,
            "batch_id": f"BATCH-{rider['rider_id']}" if batched else None,
            "dispatch_mode": dispatch_mode,
            "backward_wait_minutes": backward_wait,
            "declined_rider_ids": [],
            "spawn_lat": round(spawn_lat, 5),
            "spawn_lng": round(spawn_lng, 5),
            "rest_lat": round(r_lat, 5),
            "rest_lng": round(r_lng, 5),
            "user_lat": round(u_lat, 5),
            "user_lng": round(u_lng, 5),
            "driver_lat": round(spawn_lat, 5),
            "driver_lng": round(spawn_lng, 5),
            "raw_lat": round(spawn_lat, 5),
            "raw_lng": round(spawn_lng, 5),
            "bearing_deg": 0,
            "speed_kmh": 0.0,
            "route_progress": 0.0,
            "trip_distance_km": round(last_mile_km, 2),
            "distance_remaining_km": round(last_mile_km, 2),
            "kitchen_delay_minutes": kitchen_delay_min,
            "delay_alert_sent": False,
            "alert_message": (
                f"{'Batched trip • ' if batched else ''}"
                + (
                    "Rider arrival synced so your food stays hot"
                    if backward_wait > 0
                    else "Assigning a nearby delivery partner"
                )
            ),
            "eta_breakdown": {
                "o2a_minutes": o2a_min,
                "first_mile_minutes": first_mile_min,
                "kitchen_prep_minutes": kitchen_prep_min,
                "last_mile_minutes": last_mile_min,
            },
            "remaining_eta_minutes": o2a_min + kitchen_prep_min + last_mile_min,
            "ticks_in_stage": 0,
            "stage_started_at": now_ts,
            "stage_durations": stage_durations,
            "stage_duration_seconds": cur_dur,
            "next_stage_in_seconds": cur_dur,
            "kalman_smoothed": True,
        }
        self._states[order.id] = state
        return state

    def reassign_rider(self, order: Order, rest: Restaurant | None, user: User | None, declined_rider_id: str) -> dict[str, Any]:
        st = self.init_order(order, rest, user)
        declined = set(st.get("declined_rider_ids", []))
        declined.add(declined_rider_id)
        st["declined_rider_ids"] = list(declined)

        city = rest.city if rest else "Bengaluru"
        rider, batched = self._choose_rider(order.id, city, st["rest_lat"], st["rest_lng"], declined)
        st["rider_id"] = rider["rider_id"]
        st["driver_name"] = rider["name"]
        st["driver_rating"] = rider["rating"]
        st["vehicle_no"] = rider["vehicle_no"]
        st["batched"] = batched
        st["batch_id"] = f"BATCH-{rider['rider_id']}" if batched else None
        st["rider_accepted"] = False
        st["alert_message"] = f"Re-dispatched to {rider['name']}"
        return st

    def get(self, order_id: str) -> dict[str, Any] | None:
        return self._states.get(order_id)

    def _bearing(self, lat1: float, lng1: float, lat2: float, lng2: float) -> int:
        dlng = math.radians(lng2 - lng1)
        y = math.sin(dlng) * math.cos(math.radians(lat2))
        x = math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) - math.sin(
            math.radians(lat1)
        ) * math.cos(math.radians(lat2)) * math.cos(dlng)
        return round((math.degrees(math.atan2(y, x)) + 360) % 360)

    def step_telemetry(self, order: Order, rest: Restaurant | None, user: User | None) -> dict[str, Any]:
        st = self.init_order(order, rest, user)
        st["status"] = order.status
        st["ticks_in_stage"] += 1

        now_ts = time.time()
        stage_durs = st.setdefault(
            "stage_durations",
            {"PLACED": 120, "ACCEPTED": 60, "PREPARING": 720, "OUT_FOR_DELIVERY": 600},
        )
        stage_dur = max(1, int(stage_durs.get(order.status, 120)))
        started_at = float(st.setdefault("stage_started_at", now_ts))
        elapsed = max(0.0, now_ts - started_at)
        remaining_stage_s = max(0, round(stage_dur - elapsed))
        st["stage_duration_seconds"] = stage_dur
        st["next_stage_in_seconds"] = remaining_stage_s

        alpha = 0.65
        noise_lat = random.uniform(-0.00035, 0.00035)
        noise_lng = random.uniform(-0.00035, 0.00035)

        if order.status == "PLACED":
            st["speed_kmh"] = 0.0
            st["route_progress"] = 0.0
            rem_after = (
                st["eta_breakdown"]["kitchen_prep_minutes"] * 60
                + st["eta_breakdown"]["last_mile_minutes"] * 60
            )
            st["remaining_eta_minutes"] = max(1, math.ceil((remaining_stage_s + rem_after) / 60))
        elif order.status in ("ACCEPTED", "PREPARING"):
            t = min(1.0, max(0.05, elapsed / stage_dur))
            target_lat = st["spawn_lat"] + (st["rest_lat"] - st["spawn_lat"]) * t
            target_lng = st["spawn_lng"] + (st["rest_lng"] - st["spawn_lng"]) * t
            raw_lat, raw_lng = target_lat + noise_lat, target_lng + noise_lng
            st["raw_lat"] = round(raw_lat, 5)
            st["raw_lng"] = round(raw_lng, 5)
            st["driver_lat"] = round(st["driver_lat"] * (1 - alpha) + raw_lat * alpha, 5)
            st["driver_lng"] = round(st["driver_lng"] * (1 - alpha) + raw_lng * alpha, 5)
            st["bearing_deg"] = self._bearing(st["driver_lat"], st["driver_lng"], st["rest_lat"], st["rest_lng"])
            st["speed_kmh"] = 21.5 if t < 1.0 else 0.0
            st["route_progress"] = round(t * 0.25, 2)

            if (
                order.status == "PREPARING"
                and st["kitchen_delay_minutes"] > 0
                and not st["delay_alert_sent"]
                and elapsed >= stage_dur * 0.35
            ):
                st["delay_alert_sent"] = True
                st["eta_breakdown"]["kitchen_prep_minutes"] += st["kitchen_delay_minutes"]
                stage_durs["PREPARING"] = stage_dur + st["kitchen_delay_minutes"] * 60
                stage_dur = stage_durs["PREPARING"]
                remaining_stage_s = max(0, round(stage_dur - elapsed))
                st["stage_duration_seconds"] = stage_dur
                st["next_stage_in_seconds"] = remaining_stage_s
                st["alert_message"] = (
                    f"Kitchen is a bit busy (+{st['kitchen_delay_minutes']}m prep) — "
                    "rider pickup synced so your food arrives hot."
                )

            rem_after = st["eta_breakdown"]["last_mile_minutes"] * 60
            if order.status == "ACCEPTED":
                rem_after += st["eta_breakdown"]["kitchen_prep_minutes"] * 60
            st["remaining_eta_minutes"] = max(1, math.ceil((remaining_stage_s + rem_after) / 60))

        elif order.status == "OUT_FOR_DELIVERY":
            t = min(1.0, max(0.05, elapsed / stage_dur))
            target_lat = st["rest_lat"] + (st["user_lat"] - st["rest_lat"]) * t
            target_lng = st["rest_lng"] + (st["user_lng"] - st["rest_lng"]) * t
            raw_lat, raw_lng = target_lat + noise_lat, target_lng + noise_lng
            st["raw_lat"] = round(raw_lat, 5)
            st["raw_lng"] = round(raw_lng, 5)
            st["driver_lat"] = round(st["driver_lat"] * (1 - alpha) + raw_lat * alpha, 5)
            st["driver_lng"] = round(st["driver_lng"] * (1 - alpha) + raw_lng * alpha, 5)
            st["bearing_deg"] = self._bearing(st["driver_lat"], st["driver_lng"], st["user_lat"], st["user_lng"])
            st["speed_kmh"] = round(random.uniform(22.0, 29.0), 1)
            st["route_progress"] = round(0.25 + t * 0.75, 2)
            rem_km = haversine_km(st["driver_lat"], st["driver_lng"], st["user_lat"], st["user_lng"])
            st["distance_remaining_km"] = round(rem_km, 2)
            st["remaining_eta_minutes"] = max(1, math.ceil(remaining_stage_s / 60))
            st["alert_message"] = f"{st['driver_name']} is on the way ({st['distance_remaining_km']} km away)."

        elif order.status == "DELIVERED":
            st["driver_lat"] = st["user_lat"]
            st["driver_lng"] = st["user_lng"]
            st["speed_kmh"] = 0.0
            st["route_progress"] = 1.0
            st["distance_remaining_km"] = 0.0
            st["remaining_eta_minutes"] = 0
            st["next_stage_in_seconds"] = 0
            st["alert_message"] = "Delivered right at your doorstep!"

        return dict(st)

    def reset_stage_ticks(self, order_id: str, new_status: str | None = None) -> None:
        st = self._states.get(order_id)
        if not st:
            return
        st["ticks_in_stage"] = 0
        st["stage_started_at"] = time.time()
        if new_status:
            dur = int((st.get("stage_durations") or {}).get(new_status, 120))
            st["stage_duration_seconds"] = dur
            st["next_stage_in_seconds"] = 0 if new_status in ("DELIVERED", "CANCELLED") else dur


def upsert_order_settlement(db, order: Order, tel: dict[str, Any] | None = None) -> OrderSettlement:
    """Compute Zomato-style Restaurant & Rider financial settlement ledger on order delivery."""
    gross = int(order.total_amount)
    pay = (getattr(order, "payment_method", "UPI") or "UPI").upper()
    rest_tip = int(getattr(order, "restaurant_tip", 0) or 0)
    rider_tip = int(getattr(order, "rider_tip", 0) or 0)

    commission = round(gross * 0.18, 2)
    gst = round(commission * 0.18, 2)
    # 0% MDR on UPI via Hyperswitch (razorpay_upi_0mdr) and COD; 2% on CARD / WALLET
    pg_fee = 0.0 if pay in {"COD", "UPI"} else round(gross * 0.02, 2)
    tds = round(gross * 0.01, 2)
    net_rest = round(gross - commission - gst - pg_fee - tds + rest_tip, 2)

    dist_km = float((tel or {}).get("trip_distance_km", 2.5))
    rider_id = (tel or {}).get("rider_id", "DRV-01")
    base_pay = 30
    dist_pay = max(10, round(dist_km * 8))
    hour = datetime.now().hour
    surge = 15 if (hour >= 22 or hour < 6) else 0
    total_rider = base_pay + dist_pay + surge + rider_tip
    cod_cash = gross if pay == "COD" else 0
    net_rider = total_rider - cod_cash

    existing = db.query(OrderSettlement).filter(OrderSettlement.order_id == order.id).first()
    if existing:
        existing.restaurant_tip = rest_tip
        existing.net_restaurant_payout = net_rest
        existing.rider_tip = rider_tip
        existing.total_rider_earning = total_rider
        existing.net_rider_payable = net_rider
        db.commit()
        return existing

    row = OrderSettlement(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        rider_id=rider_id,
        payment_method=pay,
        gross_amount=gross,
        commission_fee=commission,
        gst_on_commission=gst,
        pg_fee=pg_fee,
        tds_194o=tds,
        restaurant_tip=rest_tip,
        net_restaurant_payout=net_rest,
        rider_base_pay=base_pay,
        rider_distance_pay=dist_pay,
        rider_surge_pay=surge,
        rider_tip=rider_tip,
        total_rider_earning=total_rider,
        cod_cash_collected=cod_cash,
        net_rider_payable=net_rider,
    )
    db.add(row)
    db.commit()
    return row


order_broker = OrderEventBroker()
partner_broker = OrderEventBroker()
rider_broker = OrderEventBroker()
ops_broker = OrderEventBroker()
partner_settings: dict[str, dict[str, bool]] = {}
telemetry_store = OrderTelemetryStore()


def advance_active_orders_once(
    respect_manual_mode: bool = False,
    respect_stage_timing: bool = False,
) -> list[dict[str, Any]]:
    """Advance non-terminal orders by one lifecycle step and return events."""
    db = SessionLocal()
    events: list[dict[str, Any]] = []
    try:
        active = (
            db.query(Order)
            .filter(Order.status.in_(ORDER_TRANSITIONS[:-1]))
            .all()
        )
        now = datetime.now(timezone.utc)
        now_ts = time.time()
        for order in active:
            if respect_manual_mode and partner_settings.get(order.restaurant_id, {}).get("manual_mode"):
                continue
            try:
                idx = ORDER_TRANSITIONS.index(order.status)
            except ValueError:
                continue
            if idx + 1 >= len(ORDER_TRANSITIONS):
                continue

            rest = db.query(Restaurant).filter(Restaurant.id == order.restaurant_id).first()
            user = db.query(User).filter(User.id == order.user_id).first()

            if respect_stage_timing:
                st = telemetry_store.init_order(order, rest, user)
                stage_dur = max(1, int((st.get("stage_durations") or {}).get(order.status, 120)))
                elapsed = max(0.0, now_ts - float(st.get("stage_started_at", now_ts)))
                if elapsed < stage_dur:
                    continue

            next_status = ORDER_TRANSITIONS[idx + 1]
            order.status = next_status
            order.updated_at = now

            telemetry_store.reset_stage_ticks(order.id, new_status=next_status)
            tel = telemetry_store.step_telemetry(order, rest, user)
            if next_status == "DELIVERED":
                upsert_order_settlement(db, order, tel)

            events.append(
                {
                    "type": "order_status",
                    "order_id": order.id,
                    "user_id": order.user_id,
                    "restaurant_id": order.restaurant_id,
                    "restaurant_name": order.restaurant_name,
                    "status": next_status,
                    "eta_minutes": tel["remaining_eta_minutes"],
                    "telemetry": tel,
                    "updated_at": now.isoformat(),
                }
            )
        if events:
            db.commit()
    finally:
        db.close()

    for ev in events:
        order_broker.publish(ev["user_id"], ev)
        partner_broker.publish(ev["restaurant_id"], {"type": "order_status", **ev})
        ops_broker.publish("global", ev)
        rid = (ev.get("telemetry") or {}).get("rider_id")
        if rid:
            rider_broker.publish(rid, ev)
    return events


def pulse_live_gps_telemetry() -> None:
    """Emit high-frequency in-memory GPS telemetry without touching SQLite writes."""
    db = SessionLocal()
    try:
        active = (
            db.query(Order)
            .filter(Order.status.in_(ORDER_TRANSITIONS[:-1]))
            .all()
        )
        for order in active:
            rest = db.query(Restaurant).filter(Restaurant.id == order.restaurant_id).first()
            user = db.query(User).filter(User.id == order.user_id).first()
            tel = telemetry_store.step_telemetry(order, rest, user)
            order_broker.publish(
                order.user_id,
                {
                    "type": "driver_telemetry",
                    "order_id": order.id,
                    "user_id": order.user_id,
                    "status": order.status,
                    "telemetry": tel,
                },
            )
    finally:
        db.close()


async def run_order_simulator(stop_event: asyncio.Event) -> None:
    tick_count = 0
    while not stop_event.is_set():
        try:
            await asyncio.sleep(2.0)
            if stop_event.is_set():
                break
            tick_count += 1
            advance_active_orders_once(respect_manual_mode=True, respect_stage_timing=True)
            if tick_count % 2 == 0:
                pulse_live_gps_telemetry()
        except asyncio.CancelledError:
            break
        except Exception:
            await asyncio.sleep(1.0)
