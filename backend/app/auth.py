from datetime import datetime, timedelta, timezone
import re
from uuid import uuid4

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import func
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .guardrails import normalize_allergens, normalize_city_name, normalize_diet
from .models import Restaurant, User
from .schemas import EvalTokenRequest, ProfileResponse

bearer_scheme = HTTPBearer(auto_error=False)

DEFAULT_CITY_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(
    user_id: str,
    expires_delta: timedelta | None = None,
    role: str = "customer",
    extra_claims: dict | None = None,
) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    payload = {"sub": user_id, "role": role, "exp": expire, "jti": uuid4().hex}
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token_claims(token: str) -> dict | None:
    try:
        return jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except JWTError:
        return None


def decode_access_token(token: str) -> str | None:
    claims = decode_token_claims(token)
    return claims.get("sub") if claims else None


def resolve_city_coords(db: Session, city: str) -> tuple[str, float, float]:
    city_clean = normalize_city_name(city) or "Bengaluru"
    row = (
        db.query(
            Restaurant.city,
            func.avg(Restaurant.lat),
            func.avg(Restaurant.lng),
        )
        .filter(func.lower(Restaurant.city) == city_clean.lower())
        .group_by(Restaurant.city)
        .first()
    )
    if row:
        return str(row[0]), float(row[1]), float(row[2])
    coords = DEFAULT_CITY_COORDS.get(city_clean.lower(), (12.9716, 77.5946))
    return city_clean.title(), coords[0], coords[1]


def normalize_phone(raw: str | None) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def find_customer_by_identifier(db: Session, identifier: str) -> User | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    if "@" in ident:
        return db.query(User).filter(User.email == ident.lower()).first()
    norm = normalize_phone(ident)
    if len(norm) < 7:
        return None
    return (
        db.query(User)
        .filter((User.phone == norm) | (User.email == f"phone_{norm}@phone.twiggy.local"))
        .first()
    )


def user_to_profile(user: User) -> ProfileResponse:
    return ProfileResponse(
        id=user.id,
        email=user.email,
        phone=getattr(user, "phone", "") or "",
        name=user.name,
        address=user.address,
        city=user.city,
        lat=user.lat,
        lng=user.lng,
        diet=user.diet,
        allergens=list(user.allergens or []),
        budget=user.budget,
    )


def create_eval_user_and_token(db: Session, req: EvalTokenRequest) -> tuple[User, str]:
    try:
        diet = normalize_diet(req.diet)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    city_name, lat, lng = resolve_city_coords(db, req.city)
    allergens = normalize_allergens(req.allergens)
    user_id = f"eval_{uuid4().hex[:12]}"
    user = User(
        id=user_id,
        email=f"{user_id}@eval.twiggy.local",
        name=f"Eval User ({city_name})",
        password_hash=hash_password(uuid4().hex),
        address=f"Central Avenue, {city_name}",
        city=city_name,
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=allergens,
        budget=req.budget,
        is_eval=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id)
    return user, token


def resolve_user_from_token(token: str, db: Session) -> User | None:
    user_id = decode_access_token(token)
    if not user_id:
        return None
    return db.query(User).filter(User.id == user_id).first()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = resolve_user_from_token(credentials.credentials, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_portal_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Portal authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    claims = decode_token_claims(credentials.credentials)
    if not claims or claims.get("role") not in {"partner", "rider", "ops"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Customer accounts cannot access Partner, Rider, or Ops portals.",
        )
    return claims


def require_ops_claims(claims: dict = Depends(get_portal_claims)) -> dict:
    if claims.get("role") != "ops":
        raise HTTPException(status_code=403, detail="Ops Admin role required.")
    return claims
