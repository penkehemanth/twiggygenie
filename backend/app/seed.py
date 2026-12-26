import json
from sqlalchemy.orm import Session

from .auth import hash_password
from .config import DATASET_DIR, settings
from .database import ensure_schema_migrations
from .models import Dish, PartnerAccount, Restaurant, RiderAccount
from .simulator import RIDER_PROFILES, sync_riders_from_db


def seed_database(db: Session, force: bool = False) -> dict[str, int]:
    ensure_schema_migrations()
    existing_restaurants = db.query(Restaurant).count()
    existing_dishes = db.query(Dish).count()
    if existing_restaurants > 0 and existing_dishes > 0 and not force:
        _seed_portal_accounts(db)
        sync_riders_from_db(db)
        return {"restaurants": existing_restaurants, "dishes": existing_dishes}

    if force:
        db.query(Dish).delete()
        db.query(Restaurant).delete()
        db.commit()

    restaurants_path = DATASET_DIR / "restaurants.json"
    dishes_path = DATASET_DIR / "dishes.json"

    with restaurants_path.open("r", encoding="utf-8") as f:
        restaurants_data = json.load(f)
    with dishes_path.open("r", encoding="utf-8") as f:
        dishes_data = json.load(f)

    restaurants = [
        Restaurant(
            id=r["id"],
            name=r["name"],
            city=r["city"],
            cuisine=r["cuisine"],
            description=r.get("description", ""),
            lat=float(r["lat"]),
            lng=float(r["lng"]),
            rating=float(r["rating"]),
            open_hours=r.get("open_hours", "10:00-23:00"),
            is_open=bool(r.get("is_open", True)),
            price_band=int(r.get("price_band", 2)),
        )
        for r in restaurants_data
    ]
    db.bulk_save_objects(restaurants)

    dishes = [
        Dish(
            id=d["id"],
            restaurant_id=d["restaurant_id"],
            name=d["name"],
            veg_type=d["veg_type"],
            jain_friendly=bool(d.get("jain_friendly", False)),
            spice_level=int(d.get("spice_level", 2)),
            allergens=[a.lower() for a in d.get("allergens", [])],
            price=int(d["price"]),
            prep_minutes=int(d.get("prep_minutes", 15)),
            rating=float(d.get("rating", 4.0)),
        )
        for d in dishes_data
    ]
    db.bulk_save_objects(dishes)
    db.commit()
    _seed_portal_accounts(db)
    sync_riders_from_db(db)
    return {"restaurants": len(restaurants), "dishes": len(dishes)}


def _seed_portal_accounts(db: Session) -> None:
    if db.query(PartnerAccount).count() == 0:
        p_hash = hash_password(settings.partner_passcode)
        rests = db.query(Restaurant).all()
        db.bulk_save_objects(
            [
                PartnerAccount(
                    restaurant_id=r.id,
                    owner_name=f"{r.name} Manager",
                    email=f"partner.{r.id.lower()}@twiggy.local",
                    phone=f"+91-98000{idx:05d}",
                    fssai_no=f"FSSAI-{r.id}-2026",
                    password_hash=p_hash,
                )
                for idx, r in enumerate(rests, start=1)
            ]
        )
        db.commit()

    if db.query(RiderAccount).count() == 0:
        r_hash = hash_password(settings.rider_passcode)
        db.bulk_save_objects(
            [
                RiderAccount(
                    rider_id=r["rider_id"],
                    name=r["name"],
                    email=f"{r['rider_id'].lower()}@rider.twiggy.local",
                    phone=f"+91-97000{idx:05d}",
                    city=r["city"],
                    vehicle_type="Bike",
                    vehicle_no=r["vehicle_no"],
                    license_no=f"DL-{r['rider_id']}-IND",
                    rating=r["rating"],
                    online=True,
                    lat=r["lat"],
                    lng=r["lng"],
                    password_hash=r_hash,
                )
                for idx, r in enumerate(RIDER_PROFILES, start=1)
            ]
        )
        db.commit()
