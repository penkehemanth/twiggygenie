from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import secrets
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy.orm import Session

from .config import settings
from .models import Order, PaymentTransaction, User

ROUTING_TABLE: dict[str, tuple[str, str]] = {
    "UPI": ("razorpay_upi_0mdr", "0% UPI MDR (Zero SaaS Markup)"),
    "CARD": ("cashfree_card", "Smart Card Routing (0% SaaS Markup)"),
    "WALLET": ("paytm_wallet", "Wallet Rail (0% SaaS Markup)"),
    "COD": ("cod_cash", "Cash Collected by Rider"),
}


class PaymentError(Exception):
    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class HyperswitchService:
    """Client & local protocol sandbox for juspay/hyperswitch payment orchestration."""

    def resolve_mode(self) -> str:
        mode = (settings.hyperswitch_mode or "auto").strip().lower()
        has_live = bool(settings.hyperswitch_base_url.strip() and settings.hyperswitch_api_key.strip())
        if mode == "live":
            if not has_live:
                raise PaymentError(
                    "HYPERSWITCH_MODE=live requires HYPERSWITCH_BASE_URL and HYPERSWITCH_API_KEY.",
                    status_code=500,
                )
            return "live"
        if mode == "auto" and has_live:
            return "live"
        return "sandbox"

    def normalize_method(self, payment_method: str) -> str:
        method = (payment_method or "UPI").strip().upper()
        if method not in ROUTING_TABLE:
            raise PaymentError("Unsupported payment_method. Use UPI, CARD, WALLET, or COD.", status_code=400)
        return method

    def select_routing_connector(self, payment_method: str) -> tuple[str, str]:
        method = self.normalize_method(payment_method)
        return ROUTING_TABLE[method]

    def _live_headers(self) -> dict[str, str]:
        headers = {
            "api-key": settings.hyperswitch_api_key.strip(),
            "Content-Type": "application/json",
        }
        if settings.hyperswitch_profile_id.strip():
            headers["X-Profile-Id"] = settings.hyperswitch_profile_id.strip()
        return headers

    def _to_out_dict(self, tx: PaymentTransaction, next_action_url: str | None = None) -> dict[str, Any]:
        _, fee_note = self.select_routing_connector(tx.payment_method)
        return {
            "payment_id": tx.id,
            "order_id": tx.order_id,
            "confirmation_id": tx.confirmation_id,
            "purpose": tx.purpose,
            "provider": tx.provider,
            "routing_connector": tx.routing_connector,
            "fee_note": fee_note,
            "saas_markup_pct": 0.0,
            "payment_method": tx.payment_method,
            "amount_inr": tx.amount_paise // 100,
            "amount_paise": tx.amount_paise,
            "currency": tx.currency,
            "status": tx.status,
            "client_secret": tx.client_secret,
            "next_action_url": next_action_url,
        }

    def public_config(self) -> dict[str, Any]:
        mode = self.resolve_mode()
        return {
            "provider": "juspay/hyperswitch",
            "mode": mode,
            "publishable_key": settings.hyperswitch_publishable_key,
            "currency": "INR",
            "saas_markup_pct": 0.0,
            "methods": [
                {
                    "method": m,
                    "connector": conn,
                    "fee_note": note,
                }
                for m, (conn, note) in ROUTING_TABLE.items()
            ],
        }

    def create_intent(
        self,
        db: Session,
        user: User,
        amount_inr: int,
        payment_method: str,
        confirmation_id: str | None = None,
        order_id: str | None = None,
        purpose: str = "order",
        auto_confirm: bool = False,
    ) -> PaymentTransaction:
        method = self.normalize_method(payment_method)
        if amount_inr <= 0:
            raise PaymentError("Payment amount must be greater than zero.", status_code=400)

        connector, fee_note = self.select_routing_connector(method)
        amount_paise = int(amount_inr) * 100
        mode = self.resolve_mode()
        now = datetime.now(timezone.utc)

        if method == "COD":
            tx = PaymentTransaction(
                id=f"pay_hs_cod_{uuid4().hex[:14]}",
                user_id=user.id,
                order_id=order_id,
                confirmation_id=confirmation_id,
                purpose=purpose,
                provider=f"hyperswitch_{mode}",
                routing_connector=connector,
                payment_method="COD",
                amount_paise=amount_paise,
                currency="INR",
                status="requires_cash_collection",
                client_secret=f"cod_{secrets.token_hex(8)}",
                raw_metadata={"fee_note": fee_note, "saas_markup_pct": 0.0},
                created_at=now,
                updated_at=now,
            )
            db.add(tx)
            db.commit()
            db.refresh(tx)
            return tx

        payment_id = f"pay_hs_{uuid4().hex[:16]}"
        client_secret = f"{payment_id}_secret_{secrets.token_hex(10)}"
        status_val = "succeeded" if auto_confirm else "requires_confirmation"
        provider_label = "hyperswitch_sandbox"
        meta: dict[str, Any] = {"fee_note": fee_note, "saas_markup_pct": 0.0, "routing_rule": connector}

        if mode == "live" and not auto_confirm:
            base = settings.hyperswitch_base_url.rstrip("/")
            payload = {
                "amount": amount_paise,
                "currency": "INR",
                "confirm": False,
                "capture_method": "automatic",
                "customer_id": user.id,
                "email": user.email,
                "description": f"Twiggy Genie {purpose}",
                "metadata": {
                    "twiggy_user_id": user.id,
                    "confirmation_id": confirmation_id or "",
                    "preferred_method": method,
                    "preferred_connector": connector,
                },
            }
            try:
                resp = httpx.post(
                    f"{base}/payments",
                    headers=self._live_headers(),
                    json=payload,
                    timeout=10.0,
                )
                resp.raise_for_status()
                data = resp.json()
                payment_id = str(data.get("payment_id") or payment_id)
                client_secret = str(data.get("client_secret") or client_secret)
                status_val = str(data.get("status") or "requires_confirmation")
                provider_label = "hyperswitch_live"
                meta["hyperswitch_status"] = status_val
                if data.get("connector"):
                    connector = str(data["connector"])
            except httpx.HTTPError as exc:
                raise PaymentError(f"Hyperswitch API error creating payment intent: {exc}", status_code=502) from exc

        tx = PaymentTransaction(
            id=payment_id,
            user_id=user.id,
            order_id=order_id,
            confirmation_id=confirmation_id,
            purpose=purpose,
            provider=provider_label,
            routing_connector=connector,
            payment_method=method,
            amount_paise=amount_paise,
            currency="INR",
            status=status_val,
            client_secret=client_secret,
            raw_metadata=meta,
            created_at=now,
            updated_at=now,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        return tx

    def confirm_intent(
        self,
        db: Session,
        payment_id: str,
        user_id: str,
        payment_details: dict[str, Any] | None = None,
    ) -> tuple[PaymentTransaction, str | None]:
        tx = db.query(PaymentTransaction).filter(PaymentTransaction.id == payment_id.strip()).first()
        if not tx or tx.user_id != user_id:
            raise PaymentError("Payment intent not found for this user.", status_code=404)
        if tx.status == "succeeded":
            return tx, None
        if tx.status == "refunded":
            raise PaymentError("Payment intent was already refunded.", status_code=400)

        details = payment_details or {}
        next_action_url: str | None = None
        mode = self.resolve_mode()

        if tx.provider == "hyperswitch_live" and mode == "live":
            base = settings.hyperswitch_base_url.rstrip("/")
            method_map = {"UPI": "upi", "CARD": "card", "WALLET": "wallet"}
            body: dict[str, Any] = {
                "payment_method": method_map.get(tx.payment_method, "upi"),
                "client_secret": tx.client_secret,
            }
            if tx.payment_method == "UPI":
                body["payment_method_type"] = "upi_collect"
                if details.get("upi_vpa"):
                    body["payment_method_data"] = {
                        "upi": {"vpa_id": str(details["upi_vpa"]).strip()}
                    }
            elif tx.payment_method == "WALLET":
                body["payment_method_type"] = str(details.get("wallet_provider") or "paytm").lower()

            try:
                resp = httpx.post(
                    f"{base}/payments/{tx.id}/confirm",
                    headers=self._live_headers(),
                    json=body,
                    timeout=12.0,
                )
                data = resp.json()
                if resp.status_code >= 400:
                    tx.status = "failed"
                    tx.updated_at = datetime.now(timezone.utc)
                    db.commit()
                    raise PaymentError(data.get("error", {}).get("message") or "Hyperswitch confirmation failed.", status_code=402)
                hs_status = str(data.get("status") or "succeeded")
                tx.status = "succeeded" if hs_status == "succeeded" else hs_status
                next_action = data.get("next_action") or {}
                if isinstance(next_action, dict):
                    next_action_url = next_action.get("redirect_to_url")
            except httpx.HTTPError as exc:
                raise PaymentError(f"Hyperswitch confirm failed: {exc}", status_code=502) from exc
        else:
            # Local Hyperswitch-protocol sandbox validation
            upi_vpa = str(details.get("upi_vpa") or "").strip().lower()
            card_last4 = str(details.get("card_last4") or "").strip()
            if tx.payment_method == "UPI":
                if upi_vpa == "fail@upi":
                    tx.status = "failed"
                    tx.updated_at = datetime.now(timezone.utc)
                    db.commit()
                    raise PaymentError("UPI collect declined by customer VPA (sandbox test failure).", status_code=402)
                if upi_vpa and "@" not in upi_vpa:
                    raise PaymentError("Enter a valid UPI ID (example: name@okaxis).", status_code=400)
            elif tx.payment_method == "CARD":
                if card_last4 == "0002":
                    tx.status = "failed"
                    tx.updated_at = datetime.now(timezone.utc)
                    db.commit()
                    raise PaymentError("Card declined by issuer (sandbox test card 0002).", status_code=402)
                if card_last4 and (len(card_last4) != 4 or not card_last4.isdigit()):
                    raise PaymentError("Card last 4 digits must be numeric.", status_code=400)

            tx.status = "succeeded"
            tx.raw_metadata = {
                **(tx.raw_metadata or {}),
                "upi_vpa": upi_vpa or None,
                "card_last4": card_last4 or None,
                "wallet_provider": details.get("wallet_provider") or None,
            }

        tx.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(tx)
        return tx, next_action_url

    def refund_payment(self, db: Session, payment_id: str, reason: str = "order_cancelled") -> PaymentTransaction | None:
        if not payment_id:
            return None
        tx = db.query(PaymentTransaction).filter(PaymentTransaction.id == payment_id.strip()).first()
        if not tx or tx.payment_method == "COD" or tx.status != "succeeded":
            return tx

        if tx.provider == "hyperswitch_live" and self.resolve_mode() == "live":
            base = settings.hyperswitch_base_url.rstrip("/")
            try:
                resp = httpx.post(
                    f"{base}/refunds",
                    headers=self._live_headers(),
                    json={"payment_id": tx.id, "amount": tx.amount_paise, "reason": reason},
                    timeout=10.0,
                )
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise PaymentError(f"Hyperswitch refund failed: {exc}", status_code=502) from exc

        tx.status = "refunded"
        tx.raw_metadata = {**(tx.raw_metadata or {}), "refund_reason": reason}
        tx.updated_at = datetime.now(timezone.utc)
        if tx.order_id:
            order = db.query(Order).filter(Order.id == tx.order_id).first()
            if order:
                order.payment_status = "REFUNDED"
                order.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(tx)
        return tx

    def verify_and_apply_webhook(
        self,
        db: Session,
        raw_body: bytes,
        signature: str | None,
    ) -> dict[str, Any]:
        secret = (settings.hyperswitch_webhook_secret or "").strip()
        if secret:
            if not signature:
                raise PaymentError("Missing Hyperswitch webhook signature.", status_code=401)
            sig_clean = signature.strip().lower()
            digest_256 = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
            digest_512 = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()
            if not (hmac.compare_digest(sig_clean, digest_256) or hmac.compare_digest(sig_clean, digest_512)):
                raise PaymentError("Invalid Hyperswitch webhook signature.", status_code=401)

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            raise PaymentError("Invalid webhook JSON payload.", status_code=400) from exc

        content = payload.get("content", {}).get("object", {}) if isinstance(payload.get("content"), dict) else {}
        payment_id = str(payload.get("payment_id") or content.get("payment_id") or "").strip()
        event_type = str(payload.get("event_type") or "").strip().lower()
        incoming_status = str(payload.get("status") or content.get("status") or "").strip().lower()

        if not payment_id:
            raise PaymentError("Webhook missing payment_id.", status_code=400)

        tx = db.query(PaymentTransaction).filter(PaymentTransaction.id == payment_id).first()
        if not tx:
            raise PaymentError("PaymentTransaction not found for webhook.", status_code=404)

        status_map = {
            "payment_succeeded": ("succeeded", "CAPTURED"),
            "succeeded": ("succeeded", "CAPTURED"),
            "payment_failed": ("failed", "FAILED"),
            "failed": ("failed", "FAILED"),
            "refund_succeeded": ("refunded", "REFUNDED"),
            "refunded": ("refunded", "REFUNDED"),
        }
        mapped = status_map.get(event_type) or status_map.get(incoming_status)
        if mapped:
            tx_status, order_pay_status = mapped
            tx.status = tx_status
            tx.updated_at = datetime.now(timezone.utc)
            if tx.order_id:
                order = db.query(Order).filter(Order.id == tx.order_id).first()
                if order:
                    order.payment_status = order_pay_status
                    order.updated_at = datetime.now(timezone.utc)
            db.commit()

        return {"ok": True, "payment_id": tx.id, "status": tx.status}


hyperswitch_service = HyperswitchService()
