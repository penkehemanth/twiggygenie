from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..commerce import CommerceError, place_order_service, validate_checkout_confirmation
from ..database import get_db
from ..models import User
from ..payments import PaymentError, hyperswitch_service
from ..schemas import PaymentConfirmRequest, PaymentIntentRequest
from ..simulator import order_broker

router = APIRouter(prefix="/api/payments", tags=["payments"])


def _handle_payment_error(exc: PaymentError):
    raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/config")
def get_payment_config():
    return hyperswitch_service.public_config()


@router.post("/intent")
def create_payment_intent(
    body: PaymentIntentRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        conf, _cart_rows, _rest, _dishes, total_amount = validate_checkout_confirmation(
            db=db,
            user=user,
            confirmation_id=body.confirmation_id,
            high_value_confirmed=body.high_value_confirmed,
        )
        tx = hyperswitch_service.create_intent(
            db=db,
            user=user,
            amount_inr=total_amount,
            payment_method=body.payment_method,
            confirmation_id=conf.id,
            purpose="order",
            auto_confirm=False,
        )
        return hyperswitch_service._to_out_dict(tx)
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    except PaymentError as exc:
        _handle_payment_error(exc)


@router.post("/confirm")
def confirm_payment_and_place_order(
    body: PaymentConfirmRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        # Validate cart & guardrails before capturing money
        validate_checkout_confirmation(
            db=db,
            user=user,
            confirmation_id=body.confirmation_id,
            high_value_confirmed=body.high_value_confirmed,
        )
        tx, next_action_url = hyperswitch_service.confirm_intent(
            db=db,
            payment_id=body.payment_id,
            user_id=user.id,
            payment_details={
                "upi_vpa": body.upi_vpa,
                "card_last4": body.card_last4,
                "wallet_provider": body.wallet_provider,
            },
        )
        try:
            order = place_order_service(
                db=db,
                user=user,
                confirmation_id=body.confirmation_id,
                high_value_confirmed=body.high_value_confirmed,
                payment_method=tx.payment_method,
                payment_intent_id=tx.id,
            )
        except CommerceError as exc:
            # Capture-before-order guard: refund immediately if order creation failed mid-flight
            if tx.status == "succeeded":
                hyperswitch_service.refund_payment(db, tx.id, reason="order_creation_failed")
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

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
        return {
            "payment": hyperswitch_service._to_out_dict(tx, next_action_url=next_action_url),
            "order": order.model_dump(mode="json"),
        }
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    except PaymentError as exc:
        _handle_payment_error(exc)


@router.post("/webhook")
async def hyperswitch_webhook(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    sig = (
        request.headers.get("x-webhook-signature-512")
        or request.headers.get("x-hyperswitch-signature")
        or request.headers.get("x-webhook-signature")
    )
    try:
        return hyperswitch_service.verify_and_apply_webhook(db=db, raw_body=raw, signature=sig)
    except PaymentError as exc:
        _handle_payment_error(exc)
