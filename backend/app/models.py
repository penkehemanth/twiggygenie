from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="Twiggy User")
    phone: Mapped[str] = mapped_column(String(32), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    address: Mapped[str] = mapped_column(String(255), default="City Center")
    city: Mapped[str] = mapped_column(String(64), default="Bengaluru", index=True)
    lat: Mapped[float] = mapped_column(Float, default=12.9716)
    lng: Mapped[float] = mapped_column(Float, default=77.5946)
    diet: Mapped[str] = mapped_column(String(32), default="veg")
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)
    budget: Mapped[int] = mapped_column(Integer, default=500)
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    cart_items: Mapped[list["CartItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    orders: Mapped[list["Order"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    city: Mapped[str] = mapped_column(String(64), index=True)
    cuisine: Mapped[str] = mapped_column(String(64), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float, default=4.0)
    open_hours: Mapped[str] = mapped_column(String(32), default="10:00-23:00")
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    price_band: Mapped[int] = mapped_column(Integer, default=2)

    dishes: Mapped[list["Dish"]] = relationship(
        back_populates="restaurant", cascade="all, delete-orphan"
    )


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(160), index=True)
    veg_type: Mapped[str] = mapped_column(String(16), index=True)  # veg, egg, nonveg
    jain_friendly: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    spice_level: Mapped[int] = mapped_column(Integer, default=2)
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)
    price: Mapped[int] = mapped_column(Integer, index=True)
    prep_minutes: Mapped[int] = mapped_column(Integer, default=15)
    rating: Mapped[float] = mapped_column(Float, default=4.0)
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="dishes")


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("user_id", "dish_id", name="uq_user_dish"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(String(16), ForeignKey("restaurants.id"))
    dish_id: Mapped[str] = mapped_column(String(16), ForeignKey("dishes.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped["User"] = relationship(back_populates="cart_items")
    dish: Mapped["Dish"] = relationship()
    restaurant: Mapped["Restaurant"] = relationship()


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(String(16))
    cart_hash: Mapped[str] = mapped_column(String(64))
    total_amount: Mapped[int] = mapped_column(Integer)
    requires_high_value_confirm: Mapped[bool] = mapped_column(Boolean, default=False)
    high_value_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_address: Mapped[str] = mapped_column(String(255))
    eta_minutes: Mapped[int] = mapped_column(Integer)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(String(16), ForeignKey("restaurants.id"))
    restaurant_name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(32), default="PLACED", index=True)
    total_amount: Mapped[int] = mapped_column(Integer)
    eta_minutes: Mapped[int] = mapped_column(Integer)
    delivery_address: Mapped[str] = mapped_column(String(255))
    confirmation_id: Mapped[str] = mapped_column(String(64))
    payment_method: Mapped[str] = mapped_column(String(32), default="UPI")
    payment_status: Mapped[str] = mapped_column(String(32), default="CAPTURED")
    hyperswitch_payment_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    restaurant_tip: Mapped[int] = mapped_column(Integer, default=0)
    rider_tip: Mapped[int] = mapped_column(Integer, default=0)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    feedback_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    feedback_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped["User"] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("orders.id"), index=True
    )
    dish_id: Mapped[str] = mapped_column(String(16))
    dish_name: Mapped[str] = mapped_column(String(160))
    veg_type: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)

    order: Mapped["Order"] = relationship(back_populates="items")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id"), index=True
    )
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user, assistant
    content: Mapped[str] = mapped_column(Text)
    tool_trace: Mapped[list[dict]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GroupOrder(Base):
    __tablename__ = "group_orders"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    host_user_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    restaurant_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str] = mapped_column(String(64), default="Bengaluru")
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    items: Mapped[list["GroupOrderItem"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )


class GroupOrderItem(Base):
    __tablename__ = "group_order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_code: Mapped[str] = mapped_column(String(16), ForeignKey("group_orders.code"), index=True)
    contributor_name: Mapped[str] = mapped_column(String(80))
    dish_id: Mapped[str] = mapped_column(String(16), ForeignKey("dishes.id"))
    dish_name: Mapped[str] = mapped_column(String(160))
    unit_price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer, default=1)

    group: Mapped["GroupOrder"] = relationship(back_populates="items")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(32), index=True)  # order_dispatch, guardrail_block, kitchen_action
    restaurant_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrderSettlement(Base):
    __tablename__ = "order_settlements"

    order_id: Mapped[str] = mapped_column(String(64), ForeignKey("orders.id"), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(String(16), index=True)
    rider_id: Mapped[str] = mapped_column(String(32), index=True)
    payment_method: Mapped[str] = mapped_column(String(32))
    gross_amount: Mapped[int] = mapped_column(Integer)
    commission_fee: Mapped[float] = mapped_column(Float)
    gst_on_commission: Mapped[float] = mapped_column(Float)
    pg_fee: Mapped[float] = mapped_column(Float)
    tds_194o: Mapped[float] = mapped_column(Float)
    restaurant_tip: Mapped[int] = mapped_column(Integer, default=0)
    net_restaurant_payout: Mapped[float] = mapped_column(Float)
    rider_base_pay: Mapped[int] = mapped_column(Integer, default=30)
    rider_distance_pay: Mapped[int] = mapped_column(Integer, default=0)
    rider_surge_pay: Mapped[int] = mapped_column(Integer, default=0)
    rider_tip: Mapped[int] = mapped_column(Integer, default=0)
    total_rider_earning: Mapped[int] = mapped_column(Integer, default=0)
    cod_cash_collected: Mapped[int] = mapped_column(Integer, default=0)
    net_rider_payable: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PartnerAccount(Base):
    __tablename__ = "partner_accounts"

    restaurant_id: Mapped[str] = mapped_column(String(16), ForeignKey("restaurants.id"), primary_key=True)
    owner_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(32))
    fssai_no: Mapped[str] = mapped_column(String(64), default="FSSAI-PENDING")
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RiderAccount(Base):
    __tablename__ = "rider_accounts"

    rider_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(32))
    city: Mapped[str] = mapped_column(String(64), default="Bengaluru", index=True)
    vehicle_type: Mapped[str] = mapped_column(String(32), default="Bike")
    vehicle_no: Mapped[str] = mapped_column(String(32))
    license_no: Mapped[str] = mapped_column(String(64), default="DL-VERIFIED")
    rating: Mapped[float] = mapped_column(Float, default=4.8)
    online: Mapped[bool] = mapped_column(Boolean, default=True)
    lat: Mapped[float] = mapped_column(Float, default=12.9716)
    lng: Mapped[float] = mapped_column(Float, default=77.5946)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OTPChallenge(Base):
    __tablename__ = "otp_challenges"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    role: Mapped[str] = mapped_column(String(24), index=True)
    identifier: Mapped[str] = mapped_column(String(255), index=True)
    purpose: Mapped[str] = mapped_column(String(32), default="login")
    otp_hash: Mapped[str] = mapped_column(String(128))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), index=True)
    order_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("orders.id"), nullable=True, index=True)
    confirmation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    purpose: Mapped[str] = mapped_column(String(32), default="order")
    provider: Mapped[str] = mapped_column(String(32), default="hyperswitch_sandbox")
    routing_connector: Mapped[str] = mapped_column(String(64), default="razorpay_upi_0mdr")
    payment_method: Mapped[str] = mapped_column(String(32), default="UPI")
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    status: Mapped[str] = mapped_column(String(32), default="requires_confirmation", index=True)
    client_secret: Mapped[str] = mapped_column(String(128))
    raw_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
