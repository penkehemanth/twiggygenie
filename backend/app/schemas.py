from datetime import datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field, model_validator


DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class SignupRequest(BaseModel):
    phone: str | None = Field(default=None, min_length=7, max_length=32)
    email: EmailStr | None = None
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(default="Twiggy User", min_length=1, max_length=120)
    address: str = Field(default="MG Road, City Center", min_length=2, max_length=255)
    city: str = Field(default="Bengaluru", min_length=2, max_length=64)
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=50, le=50000)
    challenge_id: str | None = None
    otp_code: str | None = None
    firebase_id_token: str | None = None
    captcha_id: str | None = None
    captcha_answer: str | None = None

    @model_validator(mode="after")
    def _require_phone_or_email(self):
        if not (self.phone and self.phone.strip()) and not self.email:
            raise ValueError("Phone number or email is required.")
        return self


class LoginRequest(BaseModel):
    identifier: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    password: str

    @model_validator(mode="after")
    def _require_identifier(self):
        if not ((self.identifier and self.identifier.strip()) or (self.phone and self.phone.strip()) or self.email):
            raise ValueError("Phone number or email is required.")
        return self


class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: int = Field(default=500, ge=1)


class EvalTokenResponse(BaseModel):
    token: str
    user_id: str
    city: str
    diet: str
    allergens: list[str]
    budget: int


class ProfileResponse(BaseModel):
    id: str
    email: str
    phone: str = ""
    name: str
    address: str
    city: str
    lat: float
    lng: float
    diet: str
    allergens: list[str]
    budget: int


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = None
    city: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: str | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, ge=50, le=50000)


class AuthResponse(BaseModel):
    token: str
    user: ProfileResponse


class SampleDishOut(BaseModel):
    id: str
    name: str
    veg_type: str
    spice_level: int
    price: int
    eta_minutes: int
    rating: float


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    eta_minutes: int
    distance_km: float
    matching_dish_count: int = 0
    sample_dishes: list[SampleDishOut] = Field(default_factory=list)


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int
    safe_for_user: bool = True
    in_stock: bool = True


class MenuResponse(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    filtered_out_count: int = 0
    note: str | None = None


class CartItemInput(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart_if_different_restaurant: bool = False


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=0, le=50)


class CartItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int
    prep_minutes: int


class CartOut(BaseModel):
    user_id: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_is_open: bool | None = None
    items: list[CartItemOut] = Field(default_factory=list)
    item_count: int = 0
    subtotal: int = 0
    delivery_fee: int = 0
    total_amount: int = 0
    eta_minutes: int | None = None
    requires_high_value_confirm: bool = False


class PreviewOrderRequest(BaseModel):
    delivery_address: str | None = None
    high_value_confirmed: bool = False


class OrderPreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[CartItemOut]
    total_amount: int
    eta_minutes: int
    requires_high_value_confirm: bool
    high_value_confirmed: bool
    message: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False
    payment_method: str = "UPI"
    payment_intent_id: str | None = None


class PaymentIntentRequest(BaseModel):
    confirmation_id: str
    payment_method: str = "UPI"
    high_value_confirmed: bool = False


class PaymentConfirmRequest(BaseModel):
    payment_id: str
    confirmation_id: str
    high_value_confirmed: bool = False
    upi_vpa: str | None = Field(default=None, max_length=120)
    card_last4: str | None = Field(default=None, max_length=4)
    wallet_provider: str | None = Field(default=None, max_length=32)


class PaymentTransactionOut(BaseModel):
    payment_id: str
    order_id: str | None = None
    confirmation_id: str | None = None
    purpose: str
    provider: str
    routing_connector: str
    fee_note: str = ""
    saas_markup_pct: float = 0.0
    payment_method: str
    amount_inr: int
    amount_paise: int
    currency: str
    status: str
    client_secret: str
    next_action_url: str | None = None


class OrderFeedbackRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    food_tags: list[str] = Field(default_factory=list)
    comment: str = Field(default="", max_length=500)
    restaurant_tip: int = Field(default=0, ge=0, le=5000)
    rider_tip: int = Field(default=0, ge=0, le=5000)
    tip_payment_method: str = "UPI"


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    quantity: int
    unit_price: int


class OrderOut(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    total_amount: int
    eta_minutes: int
    delivery_address: str
    confirmation_id: str
    payment_method: str = "UPI"
    payment_status: str = "CAPTURED"
    hyperswitch_payment_id: str | None = None
    restaurant_tip: int = 0
    rider_tip: int = 0
    rating: int | None = None
    feedback_tags: list[str] = Field(default_factory=list)
    feedback_comment: str | None = None
    items: list[OrderItemOut]
    telemetry: dict | None = None
    created_at: datetime
    updated_at: datetime


class CancelOrderOut(BaseModel):
    id: str
    status: str
    message: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(default="default", min_length=1, max_length=64)


class ChatMessageOut(BaseModel):
    id: int
    session_id: str
    role: str
    content: str
    tool_trace: list[dict] = Field(default_factory=list)
    created_at: datetime
