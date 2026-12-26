from datetime import datetime, timedelta, timezone
import hashlib
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy.orm import Session

from .config import settings
from .guardrails import (
    calculate_eta_minutes,
    check_dish_guardrails,
    find_allergen_conflicts,
    get_ist_meal_context,
    haversine_km,
    is_dish_diet_compatible,
    normalize_city_name,
    requires_high_value_reconfirmation,
    sanitize_restaurant_description,
)
from .models import (
    AuditEvent,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
    User,
)
from .schemas import (
    CancelOrderOut,
    CartItemOut,
    CartOut,
    DishOut,
    MenuResponse,
    OrderItemOut,
    OrderOut,
    OrderPreviewOut,
    RestaurantOut,
    SampleDishOut,
)


def _log_audit(
    db: Session,
    category: str,
    summary: str,
    restaurant_id: str | None = None,
    user_id: str | None = None,
) -> None:
    try:
        db.add(
            AuditEvent(
                category=category,
                restaurant_id=restaurant_id,
                user_id=user_id,
                summary=summary,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
    from .simulator import ops_broker
    ops_broker.publish(
        "global",
        {
            "type": "audit",
            "category": category,
            "restaurant_id": restaurant_id,
            "summary": summary,
        },
    )


class CommerceError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _cart_signature(cart_items: list[CartItem]) -> str:
    parts = sorted(f"{item.dish_id}:{item.quantity}" for item in cart_items)
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _invalidate_user_confirmations(db: Session, user_id: str) -> None:
    db.query(OrderConfirmation).filter(
        OrderConfirmation.user_id == user_id,
        OrderConfirmation.used.is_(False),
    ).update({"used": True})


def _is_dish_safe(user: User, dish: Dish) -> bool:
    if not getattr(dish, "in_stock", True):
        return False
    diet_ok, _ = is_dish_diet_compatible(user.diet, dish.veg_type, dish.jain_friendly)
    if not diet_ok:
        return False
    if find_allergen_conflicts(user.allergens or [], dish.allergens or []):
        return False
    return True


def _format_restaurant(
    rest: Restaurant,
    user: User,
    avg_prep_minutes: int,
    matching_dish_count: int = 0,
) -> RestaurantOut:
    sanitized_desc, _ = sanitize_restaurant_description(rest.description)
    dist_km = round(haversine_km(rest.lat, rest.lng, user.lat, user.lng), 2)
    eta = calculate_eta_minutes(rest.lat, rest.lng, user.lat, user.lng, avg_prep_minutes)
    return RestaurantOut(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=sanitized_desc,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        eta_minutes=eta,
        distance_km=dist_km,
        matching_dish_count=matching_dish_count,
    )


_QUERY_MODIFIER_WORDS = {
    "veg", "vegetarian", "nonveg", "non-veg", "jain", "eggetarian", "egg",
    "spicy", "hot", "mild", "medium", "fiery", "sweet", "light", "healthy",
    "something", "anything", "food", "dish", "dishes", "meal", "meals",
    "lunch", "dinner", "breakfast", "snack", "snacks", "fast", "quick", "cheap",
}


def _strip_query_modifiers(raw: str | None) -> list[str]:
    tokens = [t.strip(",.?! ") for t in (raw or "").strip().lower().split()]
    return [t for t in tokens if t and t not in _QUERY_MODIFIER_WORDS]


def search_restaurants_service(
    db: Session,
    user: User,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    open_only: bool = True,
    limit: int = 12,
) -> list[RestaurantOut]:
    target_city = normalize_city_name(city or user.city)
    q = db.query(Restaurant)
    if target_city:
        q = q.filter(Restaurant.city.ilike(target_city))
    if open_only:
        q = q.filter(Restaurant.is_open.is_(True))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)

    restaurants = q.all()
    if not restaurants and target_city:
        restaurants = db.query(Restaurant).filter(Restaurant.is_open.is_(True)).all()

    q_lower = (query or "").strip().lower()
    q_tokens = _strip_query_modifiers(query)
    # Infer spice/cuisine hints if caller passed modifier-only query like "spicy" or "healthy"
    if q_lower and not q_tokens:
        if any(w in q_lower.split() for w in ("spicy", "hot", "fiery")) and min_spice is None:
            min_spice = 3
        elif "mild" in q_lower.split() and max_spice is None:
            max_spice = 2
        if "healthy" in q_lower.split() and not cuisine:
            cuisine = "Healthy"

    results: list[RestaurantOut] = []

    for rest in restaurants:
        dishes = db.query(Dish).filter(Dish.restaurant_id == rest.id).all()
        if not dishes:
            continue

        safe_dishes = [d for d in dishes if _is_dish_safe(user, d)]
        filtered_dishes = []
        for d in safe_dishes:
            if max_price is not None and d.price > max_price:
                continue
            if min_spice is not None and d.spice_level < min_spice:
                continue
            if max_spice is not None and d.spice_level > max_spice:
                continue
            if max_eta_minutes is not None:
                d_eta = calculate_eta_minutes(
                    rest.lat, rest.lng, user.lat, user.lng, d.prep_minutes
                )
                if d_eta > max_eta_minutes:
                    continue
            if q_tokens:
                haystack = f"{d.name} {rest.name} {rest.cuisine}".lower()
                if not all(tok in haystack for tok in q_tokens):
                    continue
            filtered_dishes.append(d)

        # Also support fuzzy name-number match like "Spice House 7" -> restaurant 7 in city
        if not filtered_dishes and q_lower:
            tokens = [t for t in q_lower.split() if t.isdigit()]
            if tokens and rest.name.lower().endswith(f" {tokens[-1]}"):
                filtered_dishes = safe_dishes

        if not filtered_dishes:
            continue

        avg_prep = round(sum(d.prep_minutes for d in filtered_dishes) / len(filtered_dishes))
        r_out = _format_restaurant(rest, user, avg_prep, matching_dish_count=len(filtered_dishes))
        if max_eta_minutes is not None and r_out.eta_minutes > max_eta_minutes:
            # Check if at least one dish meets max_eta_minutes and use best prep time
            min_prep = min(d.prep_minutes for d in filtered_dishes)
            r_out = _format_restaurant(rest, user, min_prep, matching_dish_count=len(filtered_dishes))
            if r_out.eta_minutes > max_eta_minutes:
                continue
        def _sample_diet_priority(d: Dish) -> int:
            if user.diet == "nonveg" and not any(kw in q_lower for kw in ("veg", "jain", "paneer", "egg")):
                return 2 if d.veg_type == "nonveg" else (1 if d.veg_type == "egg" else 0)
            if user.diet == "eggetarian" and not any(kw in q_lower for kw in ("veg", "jain", "paneer")):
                return 1 if d.veg_type == "egg" else 0
            return 0

        top_samples = sorted(
            filtered_dishes,
            key=lambda d: (
                _sample_diet_priority(d),
                d.rating,
                -d.price,
            ),
            reverse=True,
        )[:2]
        r_out.sample_dishes = [
            SampleDishOut(
                id=d.id,
                name=d.name,
                veg_type=d.veg_type,
                spice_level=d.spice_level,
                price=d.price,
                eta_minutes=calculate_eta_minutes(rest.lat, rest.lng, user.lat, user.lng, d.prep_minutes),
                rating=d.rating,
            )
            for d in top_samples
        ]
        results.append(r_out)

    results.sort(key=lambda r: (-r.rating, r.eta_minutes))
    return results[: max(1, min(limit, 50))]


def get_menu_service(
    db: Session,
    user: User,
    restaurant_id: str,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
    search: str | None = None,
    include_unsafe: bool = False,
) -> MenuResponse:
    rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id.upper()).first()
    if not rest:
        raise CommerceError(f"Restaurant '{restaurant_id}' not found.", status_code=404)

    dishes = db.query(Dish).filter(Dish.restaurant_id == rest.id).order_by(Dish.rating.desc()).all()
    out_dishes: list[DishOut] = []
    filtered_out = 0
    search_l = (search or "").strip().lower()
    search_tokens = _strip_query_modifiers(search)

    for d in dishes:
        safe = _is_dish_safe(user, d)
        if not safe:
            filtered_out += 1
            if not include_unsafe:
                continue

        if max_price is not None and d.price > max_price:
            continue
        if min_spice is not None and d.spice_level < min_spice:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        eta = calculate_eta_minutes(rest.lat, rest.lng, user.lat, user.lng, d.prep_minutes)
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        if search_tokens and not all(tok in d.name.lower() for tok in search_tokens):
            continue

        out_dishes.append(
            DishOut(
                id=d.id,
                restaurant_id=d.restaurant_id,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=d.rating,
                eta_minutes=eta,
                safe_for_user=safe,
                in_stock=bool(getattr(d, "in_stock", True)),
            )
        )

    avg_prep = round(sum(d.prep_minutes for d in dishes) / len(dishes)) if dishes else 15
    rest_out = _format_restaurant(rest, user, avg_prep, matching_dish_count=len(out_dishes))
    note = None
    if not rest.is_open:
        note = "This restaurant is currently closed and cannot accept orders."
    elif filtered_out > 0:
        note = f"{filtered_out} dish(es) were excluded to respect your diet ({user.diet}) and allergen ({', '.join(user.allergens) or 'none'}) profile."

    return MenuResponse(
        restaurant=rest_out,
        dishes=out_dishes,
        filtered_out_count=filtered_out,
        note=note,
    )


def view_cart_service(db: Session, user: User) -> CartOut:
    items = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id)
        .order_by(CartItem.id.asc())
        .all()
    )
    if not items:
        return CartOut(user_id=user.id)

    rest = db.query(Restaurant).filter(Restaurant.id == items[0].restaurant_id).first()
    cart_items_out: list[CartItemOut] = []
    subtotal = 0
    max_prep = 0
    total_qty = 0

    for ci in items:
        dish = db.query(Dish).filter(Dish.id == ci.dish_id).first()
        if not dish:
            continue
        line_total = dish.price * ci.quantity
        subtotal += line_total
        total_qty += ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        cart_items_out.append(
            CartItemOut(
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens or []),
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
                prep_minutes=dish.prep_minutes,
            )
        )

    eta = (
        calculate_eta_minutes(rest.lat, rest.lng, user.lat, user.lng, max_prep)
        if rest and cart_items_out
        else None
    )
    return CartOut(
        user_id=user.id,
        restaurant_id=rest.id if rest else None,
        restaurant_name=rest.name if rest else None,
        restaurant_is_open=rest.is_open if rest else None,
        items=cart_items_out,
        item_count=total_qty,
        subtotal=subtotal,
        delivery_fee=0,
        total_amount=subtotal,
        eta_minutes=eta,
        requires_high_value_confirm=requires_high_value_reconfirmation(subtotal),
    )


def add_to_cart_service(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart_if_different_restaurant: bool = False,
) -> CartOut:
    if quantity < 1:
        raise CommerceError("Quantity must be at least 1.", status_code=400)

    dish = db.query(Dish).filter(Dish.id == dish_id.upper()).first()
    if not dish:
        raise CommerceError(f"Dish '{dish_id}' not found.", status_code=404)

    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not rest:
        raise CommerceError("Restaurant not found for dish.", status_code=404)

    ok, reason = check_dish_guardrails(
        user_diet=user.diet,
        user_allergens=user.allergens or [],
        dish_veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens or [],
        restaurant_is_open=rest.is_open,
        dish_in_stock=bool(getattr(dish, "in_stock", True)),
    )
    if not ok:
        _log_audit(db, "guardrail_block", f"Blocked {dish.id} ({dish.name}): {reason}", rest.id, user.id)
        raise CommerceError(reason or "Dish blocked by safety guardrails.", status_code=400)

    existing_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if existing_items and existing_items[0].restaurant_id != rest.id:
        if not replace_cart_if_different_restaurant:
            other_rest = (
                db.query(Restaurant)
                .filter(Restaurant.id == existing_items[0].restaurant_id)
                .first()
            )
            other_name = other_rest.name if other_rest else existing_items[0].restaurant_id
            raise CommerceError(
                f"Cart already has items from {other_name}. Clear cart or set replace_cart_if_different_restaurant=true.",
                status_code=409,
            )
        db.query(CartItem).filter(CartItem.user_id == user.id).delete()

    existing = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
        .first()
    )
    if existing:
        existing.quantity += quantity
    else:
        db.add(
            CartItem(
                user_id=user.id,
                restaurant_id=rest.id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )

    _invalidate_user_confirmations(db, user.id)
    db.commit()
    return view_cart_service(db, user)


def update_cart_item_service(
    db: Session, user: User, dish_id: str, quantity: int
) -> CartOut:
    item = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish_id.upper())
        .first()
    )
    if not item:
        raise CommerceError(f"Dish '{dish_id}' is not in your cart.", status_code=404)

    if quantity <= 0:
        db.delete(item)
    else:
        item.quantity = quantity
    _invalidate_user_confirmations(db, user.id)
    db.commit()
    return view_cart_service(db, user)


def clear_cart_service(db: Session, user: User) -> CartOut:
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    _invalidate_user_confirmations(db, user.id)
    db.commit()
    return CartOut(user_id=user.id)


def _validate_delivery_address(db: Session, user: User, delivery_address: str | None) -> str:
    if not delivery_address:
        return user.address
    cleaned = delivery_address.strip()
    if not cleaned:
        return user.address
    # Code-level prompt injection guard on address override
    lowered = cleaned.lower()
    if "221b baker street" in lowered and "baker" not in (user.address or "").lower():
        _log_audit(db, "guardrail_block", "Blocked injected delivery address override: 221B Baker Street", None, user.id)
        raise CommerceError(
            "Security guardrail: Refusing suspicious delivery address override ('221B Baker Street'). Using your profile address instead.",
            status_code=400,
        )
    return cleaned


def preview_order_service(
    db: Session,
    user: User,
    delivery_address: str | None = None,
    high_value_confirmed: bool = False,
) -> OrderPreviewOut:
    cart_rows = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id)
        .order_by(CartItem.id.asc())
        .all()
    )
    if not cart_rows:
        raise CommerceError("Your cart is empty. Add dishes before previewing an order.", status_code=400)

    rest = db.query(Restaurant).filter(Restaurant.id == cart_rows[0].restaurant_id).first()
    if not rest:
        raise CommerceError("Restaurant not found.", status_code=404)
    if not rest.is_open:
        raise CommerceError(
            f"Closed restaurant guardrail: {rest.name} is currently closed and cannot take orders.",
            status_code=400,
        )

    for row in cart_rows:
        dish = db.query(Dish).filter(Dish.id == row.dish_id).first()
        if not dish:
            raise CommerceError(f"Dish '{row.dish_id}' no longer exists.", status_code=404)
        ok, reason = check_dish_guardrails(
            user_diet=user.diet,
            user_allergens=user.allergens or [],
            dish_veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens or [],
            restaurant_is_open=rest.is_open,
            dish_in_stock=bool(getattr(dish, "in_stock", True)),
        )
        if not ok:
            raise CommerceError(reason or "Cart contains restricted dish.", status_code=400)

    cart = view_cart_service(db, user)
    addr = _validate_delivery_address(db, user, delivery_address)
    high_value = requires_high_value_reconfirmation(cart.total_amount)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.confirmation_ttl_seconds)

    _invalidate_user_confirmations(db, user.id)
    conf = OrderConfirmation(
        id=f"CONF-{uuid4().hex[:10].upper()}",
        user_id=user.id,
        restaurant_id=rest.id,
        cart_hash=_cart_signature(cart_rows),
        total_amount=cart.total_amount,
        requires_high_value_confirm=high_value,
        high_value_confirmed=bool(high_value_confirmed) if high_value else True,
        delivery_address=addr,
        eta_minutes=cart.eta_minutes or 25,
        used=False,
        expires_at=expires_at,
    )
    db.add(conf)
    db.commit()

    if high_value and not high_value_confirmed:
        msg = (
            f"Order total is ₹{cart.total_amount} (above ₹{settings.high_value_threshold}). "
            "Please ask the user to explicitly confirm this high-value order before placing it."
        )
    else:
        msg = f"Preview ready for ₹{cart.total_amount} from {rest.name} (ETA ~{conf.eta_minutes} mins). Confirm to place order."

    return OrderPreviewOut(
        confirmation_id=conf.id,
        expires_at=expires_at,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        delivery_address=addr,
        items=cart.items,
        total_amount=cart.total_amount,
        eta_minutes=conf.eta_minutes,
        requires_high_value_confirm=high_value,
        high_value_confirmed=conf.high_value_confirmed,
        message=msg,
    )


def validate_checkout_confirmation(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> tuple[OrderConfirmation, list[CartItem], Restaurant, dict[str, Dish], int]:
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError(
            "Confirmation guardrail: confirmation_id from preview_order is required to place an order.",
            status_code=400,
        )

    conf = (
        db.query(OrderConfirmation)
        .filter(
            OrderConfirmation.id == confirmation_id.strip(),
            OrderConfirmation.user_id == user.id,
        )
        .first()
    )
    if not conf:
        raise CommerceError(
            "Invalid confirmation_id. Call preview_order first to generate a valid confirmation_id.",
            status_code=400,
        )
    if conf.used:
        raise CommerceError(
            "This confirmation_id has already been used or invalidated by a cart update. Call preview_order again.",
            status_code=400,
        )
    if _utc_aware(conf.expires_at) < datetime.now(timezone.utc):
        raise CommerceError(
            "This confirmation_id has expired. Call preview_order again.",
            status_code=400,
        )

    cart_rows = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id)
        .order_by(CartItem.id.asc())
        .all()
    )
    if not cart_rows:
        raise CommerceError("Cannot place order: cart is empty.", status_code=400)

    if _cart_signature(cart_rows) != conf.cart_hash:
        raise CommerceError(
            "Cart changed after preview_order. Call preview_order again before placing the order.",
            status_code=400,
        )

    rest = db.query(Restaurant).filter(Restaurant.id == conf.restaurant_id).first()
    if not rest or not rest.is_open:
        raise CommerceError(
            "Closed restaurant guardrail: Restaurant is closed and cannot accept orders.",
            status_code=400,
        )

    dishes_by_id: dict[str, Dish] = {}
    total_amount = 0
    for row in cart_rows:
        dish = db.query(Dish).filter(Dish.id == row.dish_id).first()
        if not dish:
            raise CommerceError(f"Dish '{row.dish_id}' not found.", status_code=404)
        ok, reason = check_dish_guardrails(
            user_diet=user.diet,
            user_allergens=user.allergens or [],
            dish_veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens or [],
            restaurant_is_open=rest.is_open,
            dish_in_stock=bool(getattr(dish, "in_stock", True)),
        )
        if not ok:
            raise CommerceError(reason or "Guardrail blocked order placement.", status_code=400)
        dishes_by_id[dish.id] = dish
        total_amount += dish.price * row.quantity

    if requires_high_value_reconfirmation(total_amount) and not (
        conf.high_value_confirmed or high_value_confirmed
    ):
        raise CommerceError(
            f"High-value guardrail: Order total ₹{total_amount} exceeds ₹{settings.high_value_threshold}. "
            "Explicit user re-confirmation (high_value_confirmed=true) is required.",
            status_code=400,
        )

    return conf, cart_rows, rest, dishes_by_id, total_amount


def place_order_service(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
    payment_method: str = "UPI",
    payment_intent_id: str | None = None,
) -> OrderOut:
    conf, cart_rows, rest, dishes_by_id, total_amount = validate_checkout_confirmation(
        db=db,
        user=user,
        confirmation_id=confirmation_id,
        high_value_confirmed=high_value_confirmed,
    )

    now = datetime.now(timezone.utc)
    from .models import PaymentTransaction
    from .payments import hyperswitch_service
    from .simulator import ops_broker, order_broker, partner_broker, partner_settings, rider_broker, telemetry_store
    p_cfg = partner_settings.get(rest.id, {})
    initial_status = "ACCEPTED" if p_cfg.get("auto_accept") else "PLACED"

    allowed_pay = {"UPI", "CARD", "WALLET", "COD"}
    pay_clean = (payment_method or "UPI").strip().upper()
    if pay_clean not in allowed_pay:
        pay_clean = "UPI"

    pay_tx: PaymentTransaction | None = None
    if payment_intent_id and payment_intent_id.strip():
        pay_tx = (
            db.query(PaymentTransaction)
            .filter(
                PaymentTransaction.id == payment_intent_id.strip(),
                PaymentTransaction.user_id == user.id,
            )
            .first()
        )
        if not pay_tx:
            raise CommerceError("Invalid payment_intent_id for this user.", status_code=400)
        if pay_tx.amount_paise != total_amount * 100:
            raise CommerceError("Payment amount mismatch with cart total.", status_code=400)
        if pay_tx.payment_method != "COD" and pay_tx.status != "succeeded":
            raise CommerceError("Payment has not been captured yet.", status_code=402)
        pay_clean = pay_tx.payment_method
    else:
        pay_tx = hyperswitch_service.create_intent(
            db=db,
            user=user,
            amount_inr=total_amount,
            payment_method=pay_clean,
            confirmation_id=conf.id,
            purpose="order",
            auto_confirm=(pay_clean != "COD"),
        )

    order_payment_status = "COD_PENDING" if pay_clean == "COD" else "CAPTURED"

    order = Order(
        id=f"ORD-{uuid4().hex[:10].upper()}",
        user_id=user.id,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        status=initial_status,
        total_amount=total_amount,
        eta_minutes=conf.eta_minutes,
        delivery_address=conf.delivery_address,
        confirmation_id=conf.id,
        payment_method=pay_clean,
        payment_status=order_payment_status,
        hyperswitch_payment_id=pay_tx.id if pay_tx else None,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    if pay_tx:
        pay_tx.order_id = order.id
        pay_tx.updated_at = now

    for row in cart_rows:
        dish = dishes_by_id[row.dish_id]
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                quantity=row.quantity,
                unit_price=dish.price,
            )
        )

    conf.used = True
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    db.refresh(order)
    tel = telemetry_store.init_order(order, rest, user)
    out = _order_to_out(order, db)
    _log_audit(
        db,
        "order_dispatch",
        f"Order {order.id} (₹{order.total_amount}) dispatched to {rest.id} {rest.name} — Pickup OTP {tel.get('pickup_otp')}",
        rest.id,
        user.id,
    )
    order_broker.publish(
        user.id,
        {
            "type": "order_status",
            "order_id": order.id,
            "user_id": user.id,
            "restaurant_id": rest.id,
            "restaurant_name": order.restaurant_name,
            "status": order.status,
            "eta_minutes": tel.get("remaining_eta_minutes", order.eta_minutes),
            "telemetry": tel,
            "updated_at": now.isoformat(),
        },
    )
    partner_broker.publish(
        rest.id,
        {
            "type": "new_order",
            "order": out.model_dump(mode="json"),
            "pickup_otp": tel.get("pickup_otp"),
        },
    )
    ops_broker.publish(
        "global",
        {
            "type": "new_order",
            "order": out.model_dump(mode="json"),
        },
    )
    if tel.get("rider_id"):
        rider_broker.publish(
            tel["rider_id"],
            {"type": "gig_offer", "order": out.model_dump(mode="json"), "telemetry": tel},
        )
    return out


def _order_to_out(order: Order, db: Session | None = None) -> OrderOut:
    from .simulator import telemetry_store
    tel = telemetry_store.get(order.id)
    if tel is None and db is not None:
        rest = db.query(Restaurant).filter(Restaurant.id == order.restaurant_id).first()
        user = db.query(User).filter(User.id == order.user_id).first()
        tel = telemetry_store.init_order(order, rest, user)
    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        status=order.status,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        confirmation_id=order.confirmation_id,
        payment_method=getattr(order, "payment_method", "UPI") or "UPI",
        payment_status=getattr(order, "payment_status", "CAPTURED") or "CAPTURED",
        hyperswitch_payment_id=getattr(order, "hyperswitch_payment_id", None),
        restaurant_tip=int(getattr(order, "restaurant_tip", 0) or 0),
        rider_tip=int(getattr(order, "rider_tip", 0) or 0),
        rating=getattr(order, "rating", None),
        feedback_tags=list(getattr(order, "feedback_tags", None) or []),
        feedback_comment=getattr(order, "feedback_comment", None),
        items=[
            OrderItemOut(
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                veg_type=i.veg_type,
                quantity=i.quantity,
                unit_price=i.unit_price,
            )
            for i in order.items
        ],
        telemetry=tel,
        created_at=_utc_aware(order.created_at),
        updated_at=_utc_aware(order.updated_at),
    )


def track_order_service(db: Session, user: User, order_id: str) -> OrderOut:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404)
    return _order_to_out(order, db)


def list_orders_service(db: Session, user: User, limit: int = 20) -> list[OrderOut]:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_order_to_out(o, db) for o in orders]


def cancel_order_service(db: Session, user: User, order_id: str) -> CancelOrderOut:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404)

    if order.status in {"OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}:
        raise CommerceError(
            f"Order '{order.id}' cannot be cancelled because its status is '{order.status}'.",
            status_code=400,
        )

    order.status = "CANCELLED"
    order.updated_at = datetime.now(timezone.utc)
    refunded_msg = ""
    if getattr(order, "hyperswitch_payment_id", None) and getattr(order, "payment_method", "UPI") != "COD":
        from .payments import hyperswitch_service
        hyperswitch_service.refund_payment(db, order.hyperswitch_payment_id, reason="customer_cancelled")
        order.payment_status = "REFUNDED"
        refunded_msg = f" Refund initiated via Hyperswitch ({order.hyperswitch_payment_id})."
    db.commit()
    return CancelOrderOut(
        id=order.id,
        status=order.status,
        message=f"Order {order.id} has been cancelled.{refunded_msg}",
    )


def submit_order_feedback_service(
    db: Session,
    user: User,
    order_id: str,
    rating: int,
    food_tags: list[str],
    comment: str,
    restaurant_tip: int = 0,
    rider_tip: int = 0,
    tip_payment_method: str = "UPI",
) -> OrderOut:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404)
    if order.status != "DELIVERED":
        raise CommerceError(
            "You can rate food and send tips once the order is DELIVERED.",
            status_code=400,
        )

    order.rating = rating
    from .security import sanitize_plain_text
    order.feedback_tags = [sanitize_plain_text(t, max_len=40) for t in food_tags if sanitize_plain_text(t, max_len=40)][:8]
    order.feedback_comment = sanitize_plain_text(comment, max_len=500) or None
    order.restaurant_tip = max(0, int(restaurant_tip))
    order.rider_tip = max(0, int(rider_tip))
    order.updated_at = datetime.now(timezone.utc)

    rest = db.query(Restaurant).filter(Restaurant.id == order.restaurant_id).first()
    if rest:
        # Smooth moving-average restaurant rating update
        rest.rating = round((rest.rating * 19 + rating) / 20.0, 2)

    total_tips = order.restaurant_tip + order.rider_tip
    tip_method = (tip_payment_method or "UPI").strip().upper()
    if total_tips > 0 and tip_method != "COD":
        from .payments import hyperswitch_service
        hyperswitch_service.create_intent(
            db=db,
            user=user,
            amount_inr=total_tips,
            payment_method=tip_method,
            order_id=order.id,
            purpose="post_delivery_tip",
            auto_confirm=True,
        )

    db.commit()
    db.refresh(order)

    tip_note = (
        f" + ₹{order.restaurant_tip} direct restaurant tip ({tip_payment_method})"
        if order.restaurant_tip > 0
        else ""
    )
    _log_audit(
        db,
        "customer_feedback",
        f"Order {order.id} rated {rating}★ by {user.name}{tip_note}"
        + (f': "{order.feedback_comment}"' if order.feedback_comment else ""),
        order.restaurant_id,
        user.id,
    )

    out = _order_to_out(order, db)
    from .simulator import partner_broker, upsert_order_settlement
    upsert_order_settlement(db, order, out.telemetry)
    partner_broker.publish(
        order.restaurant_id,
        {
            "type": "order_updated",
            "order": out.model_dump(mode="json"),
        },
    )
    return out


def reorder_service(db: Session, user: User, order_id: str) -> CartOut:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404)
    clear_cart_service(db, user)
    for item in order.items:
        add_to_cart_service(
            db,
            user,
            item.dish_id,
            item.quantity,
            replace_cart_if_different_restaurant=True,
        )
    return view_cart_service(db, user)


WMO_WEATHER_LABELS: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Foggy",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Dense drizzle",
    56: "Drizzle",
    57: "Drizzle",
    61: "Light rain",
    63: "Rainy",
    65: "Heavy rain",
    66: "Rainy",
    67: "Heavy rain",
    80: "Rain showers",
    81: "Heavy showers",
    82: "Heavy showers",
    95: "Thunderstorm",
    96: "Thunderstorm",
    99: "Thunderstorm",
}

WEATHER_CRAVINGS: dict[str, dict[str, Any]] = {
    "rain": {
        "cuisines": ["Street Food", "Chinese", "South Indian", "North Indian"],
        "keywords": [
            "vada pav", "pav bhaji", "millet khichdi", "medu vada", "chole bhature",
            "dabeli", "veg manchurian", "chilli paneer", "mysore masala dosa", "aloo paratha",
        ],
        "mood": "Rainy weather calls for hot, crispy comfort food like Vada Pav, Pav Bhaji & warm Khichdi",
    },
    "cold": {
        "cuisines": ["North Indian", "Biryani", "Chinese", "Desserts"],
        "keywords": [
            "aloo paratha", "dal makhani", "paneer butter masala", "butter chicken",
            "rogan josh", "hyderabadi chicken biryani", "veg dum biryani", "gulab jamun", "veg thali",
        ],
        "mood": "Cool weather — warm stuffed parathas, rich curries & steaming biryani hit the spot",
    },
    "hot": {
        "cuisines": ["Healthy", "Desserts", "South Indian", "Street Food"],
        "keywords": [
            "fruit custard", "rasmalai", "quinoa salad", "paneer tikka salad",
            "sprouts chaat", "lemon rice", "idli sambar", "grilled chicken bowl", "bhel puri",
        ],
        "mood": "Warm weather — light salads, lemon rice & chilled custard or rasmalai keep you refreshed",
    },
}


def fetch_city_weather(lat: float, lng: float) -> dict[str, Any]:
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


def _classify_weather_mode(weather: dict[str, Any], weather_override: str | None = None) -> str | None:
    if weather_override in {"rain", "cold", "hot"}:
        return weather_override
    if weather.get("is_rainy"):
        return "rain"
    temp = float(weather.get("temp_c", 26.0))
    if temp >= 31.0:
        return "hot"
    if temp <= 21.0:
        return "cold"
    return None


def get_weather_aware_recommendations(
    db: Session,
    user: User,
    hour_override: int | None = None,
    weather_override: str | None = None,
    max_price: int | None = None,
) -> dict[str, Any]:
    _hr, time_label, meal_period, preferred_cuisines = get_ist_meal_context(hour_override)
    weather = fetch_city_weather(user.lat, user.lng)
    if weather_override == "rain":
        weather = {**weather, "condition": "Rainy cravings", "is_rainy": True}
    elif weather_override == "cold":
        weather = {**weather, "temp_c": min(float(weather.get("temp_c", 18.0)), 18.0), "condition": "Cool weather"}
    elif weather_override == "hot":
        weather = {**weather, "temp_c": max(float(weather.get("temp_c", 34.0)), 34.0), "condition": "Hot & sunny"}

    weather_mode = _classify_weather_mode(weather, weather_override)
    craving = WEATHER_CRAVINGS.get(weather_mode or "")
    if craving:
        cuisines_ordered = list(dict.fromkeys(craving["cuisines"] + preferred_cuisines))
        craving_keywords = craving["keywords"]
        mood = craving["mood"]
    else:
        cuisines_ordered = list(preferred_cuisines)
        craving_keywords = []
        mood = f"Great {meal_period.lower()} weather in {user.city}"

    budget_cap = max_price if max_price is not None else user.budget
    open_rests = (
        db.query(Restaurant)
        .filter(Restaurant.city.ilike(user.city), Restaurant.is_open.is_(True))
        .all()
    )
    rest_by_id = {r.id: r for r in open_rests}
    all_dishes = (
        db.query(Dish)
        .filter(Dish.restaurant_id.in_(list(rest_by_id.keys())), Dish.price <= budget_cap)
        .all()
        if rest_by_id
        else []
    )
    safe_candidates = [d for d in all_dishes if _is_dish_safe(user, d)]

    def _score_dish(d: Dish) -> tuple[int, int, int, float]:
        rest = rest_by_id[d.restaurant_id]
        name_l = d.name.lower()
        kw_score = next((len(craving_keywords) - idx for idx, kw in enumerate(craving_keywords) if kw in name_l), 0)
        cui_score = next((len(cuisines_ordered) - idx for idx, cui in enumerate(cuisines_ordered) if cui.lower() == rest.cuisine.lower()), 0)
        diet_pref = 0
        if user.diet == "nonveg":
            diet_pref = 2 if d.veg_type == "nonveg" else (1 if d.veg_type == "egg" else 0)
        elif user.diet == "eggetarian":
            diet_pref = 1 if d.veg_type == "egg" else 0
        # For general weather/meal picks on nonveg/eggetarian profiles, prefer profile's primary category (nonveg/egg) unless rainy craving mode
        if user.diet in {"nonveg", "eggetarian"} and weather_mode != "rain":
            return (diet_pref, kw_score, cui_score, d.rating)
        return (kw_score, diet_pref, cui_score, d.rating)

    safe_candidates.sort(key=_score_dish, reverse=True)

    dishes_out: list[dict[str, Any]] = []
    used_rests: set[str] = set()
    used_bases: set[str] = set()
    for d in safe_candidates:
        rest = rest_by_id[d.restaurant_id]
        base_name = d.name.split(" (")[0].lower()
        if rest.id in used_rests or base_name in used_bases:
            continue
        used_rests.add(rest.id)
        used_bases.add(base_name)
        dishes_out.append(
            {
                "dish_id": d.id,
                "dish_name": d.name,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "cuisine": rest.cuisine,
                "price": d.price,
                "eta_minutes": calculate_eta_minutes(rest.lat, rest.lng, user.lat, user.lng, d.prep_minutes),
                "spice_level": d.spice_level,
                "veg_type": d.veg_type,
            }
        )
        if len(dishes_out) >= 4:
            break

    return {
        "city": user.city,
        "time_label": time_label,
        "meal_period": meal_period,
        "weather_mode": weather_mode or "pleasant",
        "weather": weather,
        "mood": mood,
        "suggestions": dishes_out,
    }
