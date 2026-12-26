import hashlib
import hmac
import re
import secrets
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from uuid import uuid4

import httpx
import jwt
from cryptography.x509 import load_pem_x509_certificate
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..auth import (
    create_access_token,
    create_eval_user_and_token,
    decode_token_claims,
    find_customer_by_identifier,
    get_current_user,
    get_portal_claims,
    hash_password,
    normalize_phone,
    resolve_city_coords,
    user_to_profile,
    verify_password,
)
from ..config import settings
from ..database import get_db
from ..guardrails import normalize_allergens, normalize_diet
from ..models import Dish, OTPChallenge, PartnerAccount, Restaurant, RiderAccount, User
from ..schemas import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    SignupRequest,
)
from ..security import rate_limit_dependency, sanitize_plain_text
from ..simulator import sync_riders_from_db

router = APIRouter(tags=["auth"])

# Runtime overrideable hash for Ops Admin password changes
_ops_password_hash: str = hash_password(settings.ops_passcode)


def _hash_otp(otp: str) -> str:
    return hashlib.sha256(f"{settings.jwt_secret}:{otp.strip()}".encode("utf-8")).hexdigest()


def _format_e164_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    s = re.sub(r"[\s()-]+", "", raw.strip())
    if "@" in s:
        return None
    digits = re.sub(r"\D", "", s)
    if len(digits) < 10 or len(digits) > 15:
        return None
    if s.startswith("+"):
        return f"+{digits}"
    if len(digits) == 10:
        return f"+91{digits}"
    return f"+{digits}"


def _resolve_otp_phone(db: Session, role: str, identifier: str) -> str | None:
    direct = _format_e164_phone(identifier)
    if direct:
        return direct
    ident = identifier.strip()
    if role == "customer":
        u = find_customer_by_identifier(db, ident)
        return _format_e164_phone(u.phone if u else None)
    if role == "partner":
        pa = (
            db.query(PartnerAccount)
            .filter((PartnerAccount.restaurant_id == ident.upper()) | (PartnerAccount.email == ident.lower()))
            .first()
        )
        p = _format_e164_phone(pa.phone if pa else None)
        if p and re.match(r"^\+919800000\d{3}$", p):
            return None
        return p
    if role == "rider":
        ra = (
            db.query(RiderAccount)
            .filter((RiderAccount.rider_id == ident.upper()) | (RiderAccount.email == ident.lower()))
            .first()
        )
        p = _format_e164_phone(ra.phone if ra else None)
        if p and re.match(r"^\+919700000\d{3}$", p):
            return None
        return p
    return None


def _smtp_configured() -> bool:
    return bool(settings.smtp_user.strip() and settings.smtp_password.strip())


def _send_gmail_otp(to_email: str, otp: str) -> str:
    msg = EmailMessage()
    msg["Subject"] = f"{otp} is your Twiggy Genie verification code"
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_user.strip()}>"
    msg["To"] = to_email
    msg.set_content(
        f"Hi,\n\nYour Twiggy Genie 6-digit verification code is: {otp}\n\n"
        "This code expires in 5 minutes. If you didn't request this, ignore this email.\n"
    )
    try:
        with smtplib.SMTP(settings.smtp_host.strip(), int(settings.smtp_port), timeout=12) as server:
            server.ehlo()
            server.starttls()
            server.login(settings.smtp_user.strip(), settings.smtp_password.strip())
            server.send_message(msg)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Email OTP delivery failed: {str(exc)[:160]}") from exc
    return "email_smtp"


def _twilio_configured() -> bool:
    return bool(
        settings.twilio_account_sid.strip()
        and settings.twilio_auth_token.strip()
        and (settings.twilio_verify_service_sid.strip() or settings.twilio_from_number.strip())
    )


def _send_twilio_otp(to_phone: str, otp: str) -> str:
    sid = settings.twilio_account_sid.strip()
    token = settings.twilio_auth_token.strip()
    verify_sid = settings.twilio_verify_service_sid.strip()
    from_num = settings.twilio_from_number.strip()

    if verify_sid:
        r = httpx.post(
            f"https://verify.twilio.com/v2/Services/{verify_sid}/Verifications",
            auth=(sid, token),
            data={"To": to_phone, "Channel": "sms"},
            timeout=10.0,
        )
        if r.status_code >= 400:
            err_txt = r.text
            if "21608" in err_txt or "unverified" in err_txt.lower():
                raise HTTPException(
                    status_code=400,
                    detail="Twilio Trial can only text Verified Caller IDs (your verified number +919553360064 works, or verify more numbers in Twilio Console / enable Firebase Blaze billing).",
                )
            raise HTTPException(status_code=502, detail=f"Twilio Verify failed: {err_txt[:180]}")
        return "twilio_verify"

    r = httpx.post(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        auth=(sid, token),
        data={
            "From": from_num,
            "To": to_phone,
            "Body": f"Your Twiggy Genie verification code is {otp}. Valid for 5 minutes.",
        },
        timeout=10.0,
    )
    if r.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Twilio SMS failed: {r.text[:180]}")
    return "twilio_sms"


def _verify_and_consume_otp(
    db: Session, challenge_id: str, otp_code: str, role: str
) -> None:
    label = "CAPTCHA" if role == "captcha" else "OTP"
    ch = db.query(OTPChallenge).filter(OTPChallenge.id == challenge_id.strip()).first()
    if not ch or ch.role != role:
        raise HTTPException(status_code=400, detail=f"Invalid {label} challenge.")
    if ch.used:
        raise HTTPException(status_code=400, detail=f"{label} already used. Request a new code.")
    exp = ch.expires_at.replace(tzinfo=timezone.utc) if ch.expires_at.tzinfo is None else ch.expires_at
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail=f"{label} expired. Request a new code.")
    if ch.attempts >= 5:
        raise HTTPException(status_code=429, detail=f"Too many wrong {label} attempts. Request a new code.")

    ch.attempts += 1
    if ch.identifier.startswith("twilio_verify:"):
        to_phone = ch.identifier.split("twilio_verify:", 1)[1]
        verify_sid = settings.twilio_verify_service_sid.strip()
        r = httpx.post(
            f"https://verify.twilio.com/v2/Services/{verify_sid}/VerificationCheck",
            auth=(settings.twilio_account_sid.strip(), settings.twilio_auth_token.strip()),
            data={"To": to_phone, "Code": otp_code.strip()},
            timeout=10.0,
        )
        ok = r.status_code < 400 and r.json().get("status") == "approved"
        if not ok:
            db.commit()
            raise HTTPException(status_code=401, detail="Incorrect 6-digit OTP code.")
    elif not hmac.compare_digest(_hash_otp(otp_code), ch.otp_hash):
        if role == "captcha":
            ch.used = True
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Incorrect CAPTCHA code. Please enter the new code." if role == "captcha" else "Incorrect 6-digit OTP code.",
        )

    ch.used = True
    db.commit()


_FIREBASE_CERTS_URL = (
    "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
)
_firebase_certs_cache: dict[str, object] = {"expires_at": 0.0, "certs": {}}


def _firebase_configured() -> bool:
    return bool(settings.firebase_api_key.strip() and settings.firebase_project_id.strip())


def _get_firebase_public_certs() -> dict[str, str]:
    now = time.time()
    cached = _firebase_certs_cache.get("certs") or {}
    if cached and now < float(_firebase_certs_cache.get("expires_at") or 0):
        return dict(cached)  # type: ignore[arg-type]
    r = httpx.get(_FIREBASE_CERTS_URL, timeout=8.0)
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail="Unable to fetch Firebase public keys.")
    certs = r.json()
    _firebase_certs_cache["certs"] = certs
    _firebase_certs_cache["expires_at"] = now + 3600.0
    return certs


def _verify_firebase_id_token(id_token: str) -> dict:
    project_id = settings.firebase_project_id.strip()
    if not project_id:
        raise HTTPException(status_code=400, detail="Firebase Phone Auth is not configured.")
    try:
        header = jwt.get_unverified_header(id_token)
        kid = header.get("kid")
        if not kid:
            raise HTTPException(status_code=401, detail="Invalid Firebase token header.")
        certs = _get_firebase_public_certs()
        pem = certs.get(kid)
        if not pem:
            _firebase_certs_cache["expires_at"] = 0.0
            certs = _get_firebase_public_certs()
            pem = certs.get(kid)
        if not pem:
            raise HTTPException(status_code=401, detail="Unknown Firebase signing key.")
        pub_key = load_pem_x509_certificate(pem.encode("utf-8")).public_key()
        claims = jwt.decode(
            id_token,
            key=pub_key,
            algorithms=["RS256"],
            audience=project_id,
            issuer=f"https://securetoken.google.com/{project_id}",
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired Firebase phone verification.") from exc

    if not claims.get("phone_number"):
        raise HTTPException(status_code=401, detail="Firebase token does not contain a verified phone number.")
    return claims


def _phones_match(a: str | None, b: str | None) -> bool:
    na = normalize_phone(a or "")
    nb = normalize_phone(b or "")
    if not na or not nb:
        return False
    return na == nb or na[-10:] == nb[-10:]


@router.get("/api/auth/captcha")
def get_signup_captcha(db: Session = Depends(get_db)):
    """Generate a single-use distorted SVG CAPTCHA challenge to block bot & child spam signups."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "".join(secrets.choice(alphabet) for _ in range(5))
    cid = f"CAP-{uuid4().hex[:10].upper()}"
    ch = OTPChallenge(
        id=cid,
        role="captcha",
        identifier="signup_captcha",
        purpose="captcha",
        otp_hash=_hash_otp(code),
        attempts=0,
        used=False,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db.add(ch)
    db.commit()

    # Render clean SVG with tilted glyphs + interference lines (XSS-safe as data:image/svg+xml)
    glyphs = []
    colors = ("#e23744", "#f97316", "#fb7185", "#ea580c", "#be123c")
    for idx, ch_char in enumerate(code):
        x = 22 + idx * 34 + secrets.randbelow(5)
        y = 33 + (secrets.randbelow(9) - 4)
        rot = secrets.randbelow(28) - 14
        col = colors[idx % len(colors)]
        glyphs.append(
            f'<text x="{x}" y="{y}" fill="{col}" font-size="24" font-family="monospace" '
            f'font-weight="700" transform="rotate({rot} {x} {y})">{ch_char}</text>'
        )
    lines = []
    for _ in range(4):
        x1, y1 = secrets.randbelow(40), secrets.randbelow(46)
        x2, y2 = 140 + secrets.randbelow(50), secrets.randbelow(46)
        lines.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#fb7185" stroke-opacity="0.45" stroke-width="1.5"/>'
        )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="196" height="48" viewBox="0 0 196 48">'
        '<rect width="196" height="48" rx="10" fill="#1b0d10"/>'
        + "".join(lines)
        + "".join(glyphs)
        + "</svg>"
    )
    return {
        "captcha_id": cid,
        "svg": svg,
        "expires_in_seconds": 300,
        "email_otp_enabled": _smtp_configured(),
    }


@router.get("/api/auth/firebase-config")
def get_firebase_web_config():
    if not _firebase_configured():
        return {"enabled": False, "config": None}
    return {
        "enabled": True,
        "config": {
            "apiKey": settings.firebase_api_key.strip(),
            "authDomain": settings.firebase_auth_domain.strip(),
            "projectId": settings.firebase_project_id.strip(),
            "storageBucket": settings.firebase_storage_bucket.strip(),
            "messagingSenderId": settings.firebase_messaging_sender_id.strip(),
            "appId": settings.firebase_app_id.strip(),
        },
    }


@router.post(
    "/api/auth/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency("signup", max_requests=10, window_seconds=60))],
)
def signup(req: SignupRequest, db: Session = Depends(get_db)):
    if not req.captcha_id or not req.captcha_answer or not req.captcha_answer.strip():
        raise HTTPException(status_code=400, detail="CAPTCHA verification is required to create an account.")
    _verify_and_consume_otp(db, req.captcha_id, req.captcha_answer.strip().upper(), "captcha")

    norm_phone = normalize_phone(req.phone) if req.phone else ""
    if req.firebase_id_token:
        fb_claims = _verify_firebase_id_token(req.firebase_id_token)
        fb_phone = normalize_phone(fb_claims["phone_number"])
        if norm_phone and not _phones_match(norm_phone, fb_phone):
            raise HTTPException(status_code=400, detail="Verified Firebase phone does not match signup phone.")
        norm_phone = norm_phone or fb_phone
    elif req.challenge_id and req.otp_code:
        _verify_and_consume_otp(db, req.challenge_id, req.otp_code, "customer")

    if (req.phone or req.firebase_id_token) and len(norm_phone) < 7:
        raise HTTPException(status_code=400, detail="Enter a valid phone number (at least 7 digits).")
    if norm_phone and db.query(User).filter(User.phone == norm_phone).first():
        raise HTTPException(status_code=409, detail="An account with this phone number already exists.")

    email_val = req.email.lower() if req.email else f"phone_{norm_phone}@phone.twiggy.local"
    if db.query(User).filter(User.email == email_val).first():
        raise HTTPException(
            status_code=409,
            detail="An account with this phone number already exists." if not req.email else "An account with this email already exists.",
        )

    try:
        diet = normalize_diet(req.diet)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    city_name, lat, lng = resolve_city_coords(db, req.city)
    clean_name = sanitize_plain_text(req.name, max_len=120) or "Twiggy User"
    clean_addr = sanitize_plain_text(req.address, max_len=255) or "City Center"
    user = User(
        id=f"usr_{uuid4().hex[:12]}",
        email=email_val,
        phone=norm_phone,
        name=clean_name,
        password_hash=hash_password(req.password),
        address=clean_addr,
        city=city_name,
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=normalize_allergens(req.allergens),
        budget=req.budget,
        is_eval=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id)
    return AuthResponse(token=token, user=user_to_profile(user))


@router.post(
    "/api/auth/login",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit_dependency("login", max_requests=15, window_seconds=60))],
)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    ident = req.identifier or req.phone or (str(req.email) if req.email else "")
    user = find_customer_by_identifier(db, ident)
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid phone/email or password.")
    token = create_access_token(user.id)
    return AuthResponse(token=token, user=user_to_profile(user))


@router.get("/api/profile", response_model=ProfileResponse)
def get_profile(user: User = Depends(get_current_user)):
    return user_to_profile(user)


@router.put("/api/profile", response_model=ProfileResponse)
def update_profile(
    req: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if req.name is not None:
        user.name = sanitize_plain_text(req.name, max_len=120) or user.name
    if req.phone is not None:
        norm = normalize_phone(req.phone)
        if len(norm) < 7:
            raise HTTPException(status_code=400, detail="Enter a valid phone number.")
        conflict = db.query(User).filter(User.phone == norm, User.id != user.id).first()
        if conflict:
            raise HTTPException(status_code=409, detail="Phone number is already in use.")
        user.phone = norm
    if req.address is not None:
        user.address = sanitize_plain_text(req.address, max_len=255) or user.address
    if req.city is not None:
        city_name, lat, lng = resolve_city_coords(db, req.city)
        user.city = city_name
        user.lat = lat
        user.lng = lng
    if req.lat is not None and req.lng is not None:
        user.lat = float(req.lat)
        user.lng = float(req.lng)
    if req.diet is not None:
        try:
            user.diet = normalize_diet(req.diet)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if req.allergens is not None:
        user.allergens = normalize_allergens(req.allergens)
    if req.budget is not None:
        user.budget = req.budget

    db.commit()
    db.refresh(user)
    return user_to_profile(user)


@router.post(
    "/api/eval/token",
    response_model=EvalTokenResponse,
    dependencies=[Depends(rate_limit_dependency("eval_token", max_requests=120, window_seconds=60))],
)
def eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)):
    """Contract endpoint for automated tests: creates a fresh isolated user with profile and returns MCP bearer token."""
    user, token = create_eval_user_and_token(db, req)
    return EvalTokenResponse(
        token=token,
        user_id=user.id,
        city=user.city,
        diet=user.diet,
        allergens=list(user.allergens or []),
        budget=user.budget,
    )


class OTPRequestBody(BaseModel):
    role: str = Field(min_length=2, max_length=24)  # customer | partner | rider | ops
    identifier: str = Field(min_length=2, max_length=255)
    purpose: str = Field(default="login", max_length=32)


@router.post(
    "/api/otp/request",
    dependencies=[Depends(rate_limit_dependency("otp_req", max_requests=15, window_seconds=60))],
)
def request_otp(body: OTPRequestBody, db: Session = Depends(get_db)):
    role = body.role.strip().lower()
    if role not in {"customer", "partner", "rider", "ops"}:
        raise HTTPException(status_code=400, detail="Unsupported OTP role.")

    otp = str(secrets.randbelow(900000) + 100000)
    cid = f"OTP-{uuid4().hex[:10].upper()}"
    ident_clean = body.identifier.strip()
    is_email = "@" in ident_clean

    if role == "customer" and body.purpose.strip().lower() == "signup":
        if is_email and db.query(User).filter(User.email == ident_clean.lower()).first():
            raise HTTPException(status_code=409, detail="An account with this email already exists. Please log in instead.")
        norm_p = normalize_phone(ident_clean)
        if not is_email and norm_p and db.query(User).filter(User.phone == norm_p).first():
            raise HTTPException(status_code=409, detail="An account with this phone number already exists. Please log in instead.")

    to_phone = None if is_email else _resolve_otp_phone(db, role, ident_clean)

    delivery_channel = "sandbox"
    stored_identifier = sanitize_plain_text(ident_clean, max_len=255)
    if is_email and _smtp_configured():
        delivery_channel = _send_gmail_otp(ident_clean.lower(), otp)
    elif _twilio_configured() and to_phone:
        delivery_channel = _send_twilio_otp(to_phone, otp)
        if delivery_channel == "twilio_verify":
            stored_identifier = f"twilio_verify:{to_phone}"

    ch = OTPChallenge(
        id=cid,
        role=role,
        identifier=stored_identifier,
        purpose=sanitize_plain_text(body.purpose, max_len=32) or "login",
        otp_hash=_hash_otp(otp),
        attempts=0,
        used=False,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db.add(ch)
    db.commit()

    if delivery_channel == "email_smtp":
        local, dom = ident_clean.lower().split("@", 1)
        masked_em = f"{local[:2]}***@{dom}"
        return {
            "challenge_id": cid,
            "expires_in_seconds": 300,
            "delivery_channel": "email_smtp",
            "message": f"6-digit verification code sent to {masked_em}.",
        }

    if delivery_channel != "sandbox" and to_phone:
        masked = f"{to_phone[:3]}****{to_phone[-4:]}"
        return {
            "challenge_id": cid,
            "expires_in_seconds": 300,
            "delivery_channel": delivery_channel,
            "message": f"6-digit OTP sent via SMS to {masked}.",
        }

    resp = {
        "challenge_id": cid,
        "expires_in_seconds": 300,
        "delivery_channel": "sandbox",
        "message": (
            "6-digit OTP generated in local sandbox mode (add SMTP_USER & SMTP_PASSWORD in .env for live Gmail OTP)."
            if is_email
            else "6-digit OTP generated in local sandbox mode."
        ),
    }
    if is_email and not _smtp_configured() and not settings.otp_dev_echo:
        raise HTTPException(
            status_code=503,
            detail="Gmail SMTP is not configured yet. Add SMTP_USER and a Google App Password (SMTP_PASSWORD) in .env to send real Email OTPs.",
        )

    if settings.otp_dev_echo or (role in {"partner", "rider", "ops"} and not to_phone):
        resp["dev_otp_hint"] = otp
    return resp


class OTPVerifyLoginBody(BaseModel):
    role: str  # customer | partner | rider | ops
    entity_id: str = Field(default="", max_length=255)  # email/phone for customer, restaurant_id/email for partner, rider_id/email for rider
    password: str = Field(min_length=1, max_length=128)
    challenge_id: str | None = Field(default=None, min_length=4, max_length=64)
    otp_code: str | None = Field(default=None, min_length=6, max_length=6)
    firebase_id_token: str | None = None


class FirebasePhoneLoginBody(BaseModel):
    firebase_id_token: str = Field(min_length=20)
    identifier: str | None = Field(default=None, max_length=255)


def _authenticate_portal(db: Session, role: str, entity_raw: str, password: str) -> dict:
    entity = entity_raw.strip()
    if role == "partner":
        pa = (
            db.query(PartnerAccount)
            .filter(
                (PartnerAccount.restaurant_id == entity.upper())
                | (PartnerAccount.email == entity.lower())
            )
            .first()
        )
        if not pa or not verify_password(password, pa.password_hash):
            raise HTTPException(status_code=401, detail="Invalid partner credentials.")
        rest = db.query(Restaurant).filter(Restaurant.id == pa.restaurant_id).first()
        tok = create_access_token(
            user_id=f"partner_{pa.restaurant_id}",
            role="partner",
            extra_claims={"restaurant_id": pa.restaurant_id, "name": rest.name if rest else pa.restaurant_id},
        )
        return {
            "token": tok,
            "role": "partner",
            "restaurant_id": pa.restaurant_id,
            "name": rest.name if rest else pa.owner_name,
        }

    if role == "rider":
        ra = (
            db.query(RiderAccount)
            .filter(
                (RiderAccount.rider_id == entity.upper())
                | (RiderAccount.email == entity.lower())
            )
            .first()
        )
        if not ra or not verify_password(password, ra.password_hash):
            raise HTTPException(status_code=401, detail="Invalid rider credentials.")
        tok = create_access_token(
            user_id=ra.rider_id,
            role="rider",
            extra_claims={"rider_id": ra.rider_id, "name": ra.name},
        )
        return {"token": tok, "role": "rider", "rider_id": ra.rider_id, "name": ra.name}

    if role == "ops":
        if not verify_password(password, _ops_password_hash):
            raise HTTPException(status_code=401, detail="Invalid ops admin credentials.")
        tok = create_access_token(
            user_id="ops_admin",
            role="ops",
            extra_claims={"name": "Twiggy Ops Admin"},
        )
        return {"token": tok, "role": "ops", "name": "Twiggy Ops Admin"}

    raise HTTPException(status_code=400, detail="Role must be 'partner', 'rider', or 'ops'.")


@router.post(
    "/api/otp/verify-login",
    dependencies=[Depends(rate_limit_dependency("otp_verify", max_requests=15, window_seconds=60))],
)
def otp_verify_login(body: OTPVerifyLoginBody, db: Session = Depends(get_db)):
    role = body.role.strip().lower()
    fb_claims = None
    if body.firebase_id_token:
        fb_claims = _verify_firebase_id_token(body.firebase_id_token)
    elif body.challenge_id and body.otp_code:
        _verify_and_consume_otp(db, body.challenge_id, body.otp_code, role)
    else:
        raise HTTPException(status_code=400, detail="Provide OTP code or Firebase phone verification.")

    if role == "customer":
        user = find_customer_by_identifier(db, body.entity_id)
        if not user and fb_claims:
            user = find_customer_by_identifier(db, fb_claims["phone_number"])
        if not user or not verify_password(body.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid phone/email or password.")
        if fb_claims and user.phone and not _phones_match(user.phone, fb_claims["phone_number"]):
            raise HTTPException(status_code=401, detail="Verified phone does not match this account.")
        tok = create_access_token(user.id)
        return {"token": tok, "role": "customer", "user": user_to_profile(user).model_dump(mode="json")}

    return _authenticate_portal(db, role, body.entity_id, body.password)


@router.post(
    "/api/auth/firebase-login",
    dependencies=[Depends(rate_limit_dependency("firebase_login", max_requests=15, window_seconds=60))],
)
def firebase_phone_login(body: FirebasePhoneLoginBody, db: Session = Depends(get_db)):
    fb_claims = _verify_firebase_id_token(body.firebase_id_token)
    fb_phone = fb_claims["phone_number"]
    user = find_customer_by_identifier(db, fb_phone)
    if not user and body.identifier:
        cand = find_customer_by_identifier(db, body.identifier)
        if cand and _phones_match(cand.phone, fb_phone):
            user = cand
    if not user:
        raise HTTPException(
            status_code=404,
            detail="No Twiggy customer account found for this verified phone number. Please Sign Up first.",
        )
    tok = create_access_token(user.id)
    return {"token": tok, "role": "customer", "user": user_to_profile(user).model_dump(mode="json")}


class PortalLoginRequest(BaseModel):
    role: str = Field(min_length=2, max_length=16)  # partner | rider | ops
    entity_id: str = Field(default="", max_length=255)
    passcode: str = Field(min_length=1, max_length=128)


@router.post(
    "/api/portal/login",
    dependencies=[Depends(rate_limit_dependency("portal_login", max_requests=12, window_seconds=60))],
)
def portal_login(body: PortalLoginRequest, db: Session = Depends(get_db)):
    """Role-scoped credential login for Restaurant Partners, Delivery Riders, and Ops Admins."""
    return _authenticate_portal(db, body.role.strip().lower(), body.entity_id, body.passcode.strip())


class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    challenge_id: str | None = None
    otp_code: str | None = None


@router.post("/api/auth/change-password")
def customer_change_password(
    body: ChangePasswordBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if body.challenge_id and body.otp_code:
        _verify_and_consume_otp(db, body.challenge_id, body.otp_code, "customer")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"ok": True, "message": "Password updated successfully."}


@router.post("/api/portal/change-password")
def portal_change_password(
    body: ChangePasswordBody,
    claims: dict = Depends(get_portal_claims),
    db: Session = Depends(get_db),
):
    global _ops_password_hash
    role = claims.get("role")
    if body.challenge_id and body.otp_code:
        _verify_and_consume_otp(db, body.challenge_id, body.otp_code, role)

    if role == "partner":
        pa = db.query(PartnerAccount).filter(PartnerAccount.restaurant_id == claims.get("restaurant_id")).first()
        if not pa or not verify_password(body.current_password, pa.password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        pa.password_hash = hash_password(body.new_password)
        db.commit()
        return {"ok": True, "message": "Partner password updated successfully."}

    if role == "rider":
        ra = db.query(RiderAccount).filter(RiderAccount.rider_id == claims.get("rider_id")).first()
        if not ra or not verify_password(body.current_password, ra.password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        ra.password_hash = hash_password(body.new_password)
        db.commit()
        return {"ok": True, "message": "Rider password updated successfully."}

    if role == "ops":
        if not verify_password(body.current_password, _ops_password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        _ops_password_hash = hash_password(body.new_password)
        return {"ok": True, "message": "Ops Admin password updated successfully."}

    raise HTTPException(status_code=403, detail="Unsupported portal role.")


class RegisterPartnerBody(BaseModel):
    restaurant_name: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=64)
    cuisine: str = Field(min_length=2, max_length=64)
    owner_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=32)
    fssai_no: str = Field(default="FSSAI-NEW-2026", min_length=4, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    signature_dish_name: str = Field(default="Special Thali", min_length=2, max_length=120)
    signature_dish_price: int = Field(default=220, ge=50, le=2000)
    signature_veg_type: str = Field(default="veg")
    challenge_id: str | None = None
    otp_code: str | None = None


@router.post(
    "/api/portal/register-partner",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency("reg_partner", max_requests=10, window_seconds=60))],
)
def register_partner(body: RegisterPartnerBody, db: Session = Depends(get_db)):
    if db.query(PartnerAccount).filter(PartnerAccount.email == body.email.lower()).first():
        raise HTTPException(status_code=409, detail="Partner email is already registered.")
    if body.challenge_id and body.otp_code:
        _verify_and_consume_otp(db, body.challenge_id, body.otp_code, "partner")

    city_name, lat, lng = resolve_city_coords(db, body.city)
    next_rest_num = db.query(Restaurant).count() + 1
    rid = f"R{next_rest_num:03d}"
    while db.query(Restaurant).filter(Restaurant.id == rid).first():
        next_rest_num += 1
        rid = f"R{next_rest_num:03d}"

    clean_rname = sanitize_plain_text(body.restaurant_name, 120)
    clean_cuisine = sanitize_plain_text(body.cuisine, 64)
    rest = Restaurant(
        id=rid,
        name=clean_rname,
        city=city_name,
        cuisine=clean_cuisine,
        description=f"{clean_cuisine} favourites in {city_name}, cooked fresh.",
        lat=lat,
        lng=lng,
        rating=4.5,
        open_hours="09:00-23:30",
        is_open=True,
        price_band=2,
    )
    db.add(rest)
    db.flush()

    next_dish_num = db.query(Dish).count() + 1
    did = f"D{next_dish_num:04d}"
    while db.query(Dish).filter(Dish.id == did).first():
        next_dish_num += 1
        did = f"D{next_dish_num:04d}"

    vtype = body.signature_veg_type.strip().lower()
    if vtype not in {"veg", "egg", "nonveg"}:
        vtype = "veg"

    db.add(
        Dish(
            id=did,
            restaurant_id=rid,
            name=sanitize_plain_text(body.signature_dish_name, 120),
            veg_type=vtype,
            jain_friendly=(vtype == "veg"),
            spice_level=2,
            allergens=[],
            price=body.signature_dish_price,
            prep_minutes=15,
            rating=4.5,
            in_stock=True,
        )
    )
    db.add(
        PartnerAccount(
            restaurant_id=rid,
            owner_name=sanitize_plain_text(body.owner_name, 120),
            email=body.email.lower(),
            phone=sanitize_plain_text(body.phone, 32),
            fssai_no=sanitize_plain_text(body.fssai_no, 64),
            password_hash=hash_password(body.password),
        )
    )
    db.commit()

    tok = create_access_token(
        user_id=f"partner_{rid}",
        role="partner",
        extra_claims={"restaurant_id": rid, "name": clean_rname},
    )
    return {
        "token": tok,
        "role": "partner",
        "restaurant_id": rid,
        "name": clean_rname,
        "email": body.email.lower(),
    }


class RegisterRiderBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=32)
    city: str = Field(min_length=2, max_length=64)
    vehicle_type: str = Field(default="Bike", min_length=2, max_length=32)
    vehicle_no: str = Field(min_length=4, max_length=32)
    license_no: str = Field(default="DL-VERIFIED-2026", min_length=4, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    challenge_id: str | None = None
    otp_code: str | None = None


@router.post(
    "/api/portal/register-rider",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency("reg_rider", max_requests=10, window_seconds=60))],
)
def register_rider(body: RegisterRiderBody, db: Session = Depends(get_db)):
    if db.query(RiderAccount).filter(RiderAccount.email == body.email.lower()).first():
        raise HTTPException(status_code=409, detail="Rider email is already registered.")
    if body.challenge_id and body.otp_code:
        _verify_and_consume_otp(db, body.challenge_id, body.otp_code, "rider")

    city_name, lat, lng = resolve_city_coords(db, body.city)
    next_num = db.query(RiderAccount).count() + 1
    rid = f"DRV-{next_num:02d}"
    while db.query(RiderAccount).filter(RiderAccount.rider_id == rid).first():
        next_num += 1
        rid = f"DRV-{next_num:02d}"

    clean_name = sanitize_plain_text(body.name, 120)
    rider = RiderAccount(
        rider_id=rid,
        name=clean_name,
        email=body.email.lower(),
        phone=sanitize_plain_text(body.phone, 32),
        city=city_name,
        vehicle_type=sanitize_plain_text(body.vehicle_type, 32),
        vehicle_no=sanitize_plain_text(body.vehicle_no, 32).upper(),
        license_no=sanitize_plain_text(body.license_no, 64).upper(),
        rating=4.8,
        online=True,
        lat=lat,
        lng=lng,
        password_hash=hash_password(body.password),
    )
    db.add(rider)
    db.commit()
    sync_riders_from_db(db)

    tok = create_access_token(
        user_id=rid,
        role="rider",
        extra_claims={"rider_id": rid, "name": clean_name},
    )
    return {
        "token": tok,
        "role": "rider",
        "rider_id": rid,
        "name": clean_name,
        "email": body.email.lower(),
    }
