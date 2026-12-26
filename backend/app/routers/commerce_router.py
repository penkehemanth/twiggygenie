import asyncio
import json
from datetime import datetime
from uuid import uuid4
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import DEFAULT_CITY_COORDS, get_current_user, resolve_user_from_token
from ..commerce import (
    CommerceError,
    add_to_cart_service,
    cancel_order_service,
    clear_cart_service,
    get_menu_service,
    list_orders_service,
    place_order_service,
    preview_order_service,
    reorder_service,
    search_restaurants_service,
    submit_order_feedback_service,
    track_order_service,
    update_cart_item_service,
    view_cart_service,
)
from ..database import get_db
from ..models import Dish, GroupOrder, GroupOrderItem, Restaurant, User
from ..security import rate_limit_dependency, sanitize_plain_text
from ..schemas import (
    CancelOrderOut,
    CartItemInput,
    CartItemUpdate,
    CartOut,
    MenuResponse,
    OrderFeedbackRequest,
    OrderOut,
    OrderPreviewOut,
    PlaceOrderRequest,
    PreviewOrderRequest,
    RestaurantOut,
)
from ..simulator import order_broker

router = APIRouter(prefix="/api", tags=["commerce"])


def _handle_commerce_error(exc: CommerceError):
    raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/restaurants", response_model=list[RestaurantOut])
def search_restaurants(
    q: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = Query(default=None, ge=1),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=1, le=5),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    open_only: bool = True,
    limit: int = Query(default=12, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return search_restaurants_service(
        db=db,
        user=user,
        query=q,
        city=city,
        cuisine=cuisine,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        max_spice=max_spice,
        open_only=open_only,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
def get_menu(
    restaurant_id: str,
    max_price: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=1, le=5),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    search: str | None = None,
    include_unsafe: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return get_menu_service(
            db=db,
            user=user,
            restaurant_id=restaurant_id,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            max_eta_minutes=max_eta_minutes,
            search=search,
            include_unsafe=include_unsafe,
        )
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.get("/cart", response_model=CartOut)
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return view_cart_service(db, user)


@router.post("/cart/items", response_model=CartOut)
def add_cart_item(
    body: CartItemInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return add_to_cart_service(
            db=db,
            user=user,
            dish_id=body.dish_id,
            quantity=body.quantity,
            replace_cart_if_different_restaurant=body.replace_cart_if_different_restaurant,
        )
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.patch("/cart/items/{dish_id}", response_model=CartOut)
def update_cart_item(
    dish_id: str,
    body: CartItemUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return update_cart_item_service(db, user, dish_id, body.quantity)
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.delete("/cart", response_model=CartOut)
def clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return clear_cart_service(db, user)


@router.post("/orders/preview", response_model=OrderPreviewOut)
def preview_order(
    body: PreviewOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return preview_order_service(
            db=db,
            user=user,
            delivery_address=body.delivery_address,
            high_value_confirmed=body.high_value_confirmed,
        )
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.post("/orders", response_model=OrderOut)
def place_order(
    body: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        order = place_order_service(
            db=db,
            user=user,
            confirmation_id=body.confirmation_id,
            high_value_confirmed=body.high_value_confirmed,
            payment_method=body.payment_method,
        )
        order_broker.publish(
            user.id,
            {
                "type": "order_status",
                "order_id": order.id,
                "user_id": user.id,
                "restaurant_name": order.restaurant_name,
                "status": order.status,
                "eta_minutes": order.eta_minutes,
                "updated_at": order.updated_at.isoformat(),
            },
        )
        return order
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.get("/orders", response_model=list[OrderOut])
def list_orders(
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_orders_service(db, user, limit=limit)


@router.get("/orders/stream")
async def stream_orders(
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    auth_header = request.headers.get("authorization", "")
    raw_token = token
    if not raw_token and auth_header.lower().startswith("bearer "):
        raw_token = auth_header[7:].strip()
    user = resolve_user_from_token(raw_token or "", db)
    if not user:
        raise HTTPException(status_code=401, detail="Unauthorized SSE stream")

    queue = order_broker.subscribe(user.id)

    async def event_generator():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'user_id': user.id})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            order_broker.unsubscribe(user.id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/orders/{order_id}", response_model=OrderOut)
def track_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return track_order_service(db, user, order_id)
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.post("/orders/{order_id}/cancel", response_model=CancelOrderOut)
def cancel_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        res = cancel_order_service(db, user, order_id)
        order_broker.publish(
            user.id,
            {
                "type": "order_status",
                "order_id": res.id,
                "user_id": user.id,
                "status": res.status,
            },
        )
        return res
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.post("/orders/{order_id}/feedback", response_model=OrderOut)
def submit_order_feedback(
    order_id: str,
    body: OrderFeedbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return submit_order_feedback_service(
            db=db,
            user=user,
            order_id=order_id,
            rating=body.rating,
            food_tags=body.food_tags,
            comment=body.comment,
            restaurant_tip=body.restaurant_tip,
            rider_tip=body.rider_tip,
            tip_payment_method=body.tip_payment_method,
        )
    except CommerceError as exc:
        _handle_commerce_error(exc)


@router.post("/orders/{order_id}/reorder", response_model=CartOut)
def reorder(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return reorder_service(db, user, order_id)
    except CommerceError as exc:
        _handle_commerce_error(exc)


class GroupItemInput(BaseModel):
    contributor_name: str = Field(min_length=1, max_length=60)
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


@router.post("/group-orders")
def create_group_order(
    restaurant_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rest_name = None
    if restaurant_id:
        rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id.upper()).first()
        if not rest or not rest.is_open:
            raise HTTPException(status_code=400, detail="Restaurant not found or closed.")
        restaurant_id = rest.id
        rest_name = rest.name

    code = f"GRP-{uuid4().hex[:6].upper()}"
    grp = GroupOrder(
        code=code,
        host_user_id=user.id,
        restaurant_id=restaurant_id,
        restaurant_name=rest_name,
        city=user.city,
    )
    db.add(grp)
    db.commit()
    return {
        "code": grp.code,
        "city": grp.city,
        "restaurant_id": grp.restaurant_id,
        "restaurant_name": grp.restaurant_name,
        "share_path": f"/?group={grp.code}",
        "items": [],
        "total_amount": 0,
    }


@router.get("/group-orders/{code}")
def get_group_order(code: str, db: Session = Depends(get_db)):
    grp = db.query(GroupOrder).filter(GroupOrder.code == code.upper()).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found.")
    return {
        "code": grp.code,
        "city": grp.city,
        "restaurant_id": grp.restaurant_id,
        "restaurant_name": grp.restaurant_name,
        "status": grp.status,
        "items": [
            {
                "id": i.id,
                "contributor_name": i.contributor_name,
                "dish_id": i.dish_id,
                "dish_name": i.dish_name,
                "unit_price": i.unit_price,
                "quantity": i.quantity,
                "line_total": i.unit_price * i.quantity,
            }
            for i in grp.items
        ],
        "total_amount": sum(i.unit_price * i.quantity for i in grp.items),
    }


@router.post(
    "/group-orders/{code}/items",
    dependencies=[Depends(rate_limit_dependency("group_item", max_requests=30, window_seconds=60))],
)
def add_group_order_item(code: str, body: GroupItemInput, db: Session = Depends(get_db)):
    grp = db.query(GroupOrder).filter(GroupOrder.code == code.upper()).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found.")
    dish = db.query(Dish).filter(Dish.id == body.dish_id.upper()).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not rest or not rest.is_open:
        raise HTTPException(status_code=400, detail="Closed restaurant cannot accept items.")

    if grp.restaurant_id and grp.restaurant_id != rest.id:
        raise HTTPException(
            status_code=409,
            detail=f"Group order is locked to {grp.restaurant_name} ({grp.restaurant_id}).",
        )
    if not grp.restaurant_id:
        grp.restaurant_id = rest.id
        grp.restaurant_name = rest.name

    db.add(
        GroupOrderItem(
            group_code=grp.code,
            contributor_name=sanitize_plain_text(body.contributor_name, max_len=60) or "Friend",
            dish_id=dish.id,
            dish_name=dish.name,
            unit_price=dish.price,
            quantity=body.quantity,
        )
    )
    db.commit()
    return get_group_order(grp.code, db)


@router.post("/group-orders/{code}/import", response_model=CartOut)
def import_group_to_cart(
    code: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grp = db.query(GroupOrder).filter(GroupOrder.code == code.upper()).first()
    if not grp or not grp.items:
        raise HTTPException(status_code=400, detail="Group order has no items.")
    clear_cart_service(db, user)
    for item in grp.items:
        try:
            add_to_cart_service(db, user, item.dish_id, item.quantity, replace_cart_if_different_restaurant=True)
        except CommerceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return view_cart_service(db, user)


WMO_WEATHER_LABELS = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Foggy",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Dense drizzle",
    61: "Light rain",
    63: "Rainy",
    65: "Heavy rain",
    80: "Rain showers",
    81: "Heavy showers",
    95: "Thunderstorm",
}


def _fetch_city_weather(lat: float, lng: float) -> dict:
    try:
        r = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": lat, "longitude": lng, "current_weather": "true"},
            timeout=1.5,
        )
        if r.status_code == 200:
            cw = r.json().get("current_weather", {})
            code = int(cw.get("weathercode", 0))
            return {
                "temp_c": round(float(cw.get("temperature", 26.0)), 1),
                "weathercode": code,
                "condition": WMO_WEATHER_LABELS.get(code, "Pleasant"),
                "is_rainy": code >= 51,
                "is_live": True,
            }
    except Exception:
        pass
    return {
        "temp_c": 26.0,
        "weathercode": 1,
        "condition": "Pleasant",
        "is_rainy": False,
        "is_live": False,
    }


def _meal_period_for_hour(hour: int) -> tuple[str, list[str]]:
    if 5 <= hour < 11:
        return "Breakfast", ["South Indian", "Healthy"]
    if 11 <= hour < 16:
        return "Lunch", ["Biryani", "North Indian", "South Indian", "Healthy"]
    if 16 <= hour < 19:
        return "Evening Snacks", ["Street Food", "Desserts", "South Indian"]
    if 19 <= hour < 23:
        return "Dinner", ["North Indian", "Biryani", "Chinese", "South Indian"]
    return "Late Night", ["Biryani", "Desserts", "Street Food"]


@router.get("/suggestions")
def get_smart_suggestions(
    hour_override: int | None = Query(default=None, ge=0, le=23),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hour = hour_override if hour_override is not None else datetime.now().hour
    meal_period, preferred_cuisines = _meal_period_for_hour(hour)
    weather = _fetch_city_weather(user.lat, user.lng)

    if weather["is_rainy"]:
        weather_cuisines = ["Street Food", "South Indian", "North Indian"]
        mood = "Rainy weather calls for hot, crispy comfort food"
    elif weather["temp_c"] >= 31:
        weather_cuisines = ["Healthy", "Desserts", "South Indian"]
        mood = "Warm weather — light meals & cool treats fit best"
    elif weather["temp_c"] <= 20:
        weather_cuisines = ["Biryani", "North Indian", "Chinese"]
        mood = "Cool breeze — warm, hearty dishes hit the spot"
    else:
        weather_cuisines = preferred_cuisines
        mood = f"Great {meal_period.lower()} weather in {user.city}"

    cuisines_ordered = list(dict.fromkeys(weather_cuisines + preferred_cuisines))
    dishes_out = []
    for cui in cuisines_ordered:
        rests = search_restaurants_service(
            db=db, user=user, cuisine=cui, max_price=user.budget, limit=2
        )
        for rest in rests:
            menu = get_menu_service(db=db, user=user, restaurant_id=rest.id, max_price=user.budget)
            if menu.dishes:
                d = menu.dishes[0]
                dishes_out.append(
                    {
                        "dish_id": d.id,
                        "dish_name": d.name,
                        "restaurant_id": rest.id,
                        "restaurant_name": rest.name,
                        "cuisine": rest.cuisine,
                        "price": d.price,
                        "eta_minutes": d.eta_minutes,
                        "spice_level": d.spice_level,
                        "veg_type": d.veg_type,
                    }
                )
            if len(dishes_out) >= 4:
                break
        if len(dishes_out) >= 4:
            break

    return {
        "city": user.city,
        "meal_period": meal_period,
        "weather": weather,
        "mood": mood,
        "suggestions": dishes_out,
    }


@router.get("/public/restaurants")
def public_browse_restaurants(
    city: str = "Bengaluru",
    q: str | None = None,
    limit: int = Query(default=12, ge=1, le=30),
    db: Session = Depends(get_db),
):
    """Public open-restaurant listing for friends joining a shared Group Order link."""
    query = db.query(Restaurant).filter(Restaurant.is_open.is_(True), Restaurant.city.ilike(city))
    if q:
        query = query.filter(Restaurant.name.ilike(f"%{q}%") | Restaurant.cuisine.ilike(f"%{q}%"))
    rows = query.order_by(Restaurant.rating.desc()).limit(limit).all()
    return [{"id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine, "rating": r.rating} for r in rows]


@router.get("/public/restaurants/{restaurant_id}/menu")
def public_restaurant_menu(restaurant_id: str, db: Session = Depends(get_db)):
    rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id.upper()).first()
    if not rest or not rest.is_open:
        raise HTTPException(status_code=404, detail="Open restaurant not found.")
    dishes = db.query(Dish).filter(Dish.restaurant_id == rest.id).order_by(Dish.rating.desc()).all()
    return {
        "restaurant": {"id": rest.id, "name": rest.name, "cuisine": rest.cuisine, "city": rest.city},
        "dishes": [
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "price": d.price,
            }
            for d in dishes
        ],
    }
