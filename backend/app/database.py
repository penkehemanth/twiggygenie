from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


def normalize_database_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


DATABASE_URL = normalize_database_url(settings.database_url)
IS_SQLITE = DATABASE_URL.startswith("sqlite")

connect_args = {"check_same_thread": False} if IS_SQLITE else {}
engine_kwargs = {"connect_args": connect_args, "future": True}
if not IS_SQLITE:
    engine_kwargs.update({"pool_pre_ping": True, "pool_recycle": 300})

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema_migrations() -> None:
    """Safely apply lightweight column additions on existing SQLite/Postgres DBs."""
    with engine.begin() as conn:
        if IS_SQLITE:
            dish_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(dishes)")).fetchall()]
            if dish_cols and "in_stock" not in dish_cols:
                conn.execute(text("ALTER TABLE dishes ADD COLUMN in_stock BOOLEAN DEFAULT 1 NOT NULL"))

            user_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()]
            if user_cols and "phone" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN phone VARCHAR(32) DEFAULT '' NOT NULL"))

            order_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(orders)")).fetchall()]
            if order_cols:
                additions = {
                    "payment_method": "ALTER TABLE orders ADD COLUMN payment_method VARCHAR(32) DEFAULT 'UPI' NOT NULL",
                    "payment_status": "ALTER TABLE orders ADD COLUMN payment_status VARCHAR(32) DEFAULT 'CAPTURED' NOT NULL",
                    "hyperswitch_payment_id": "ALTER TABLE orders ADD COLUMN hyperswitch_payment_id VARCHAR(80)",
                    "restaurant_tip": "ALTER TABLE orders ADD COLUMN restaurant_tip INTEGER DEFAULT 0 NOT NULL",
                    "rider_tip": "ALTER TABLE orders ADD COLUMN rider_tip INTEGER DEFAULT 0 NOT NULL",
                    "rating": "ALTER TABLE orders ADD COLUMN rating INTEGER",
                    "feedback_tags": "ALTER TABLE orders ADD COLUMN feedback_tags JSON DEFAULT '[]' NOT NULL",
                    "feedback_comment": "ALTER TABLE orders ADD COLUMN feedback_comment TEXT",
                }
                for col, ddl in additions.items():
                    if col not in order_cols:
                        conn.execute(text(ddl))
        elif DATABASE_URL.startswith("postgresql"):
            conn.execute(text("ALTER TABLE dishes ADD COLUMN IF NOT EXISTS in_stock BOOLEAN DEFAULT TRUE NOT NULL"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS phone VARCHAR(32) DEFAULT '' NOT NULL"))
            for ddl in (
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_method VARCHAR(32) DEFAULT 'UPI' NOT NULL",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_status VARCHAR(32) DEFAULT 'CAPTURED' NOT NULL",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS hyperswitch_payment_id VARCHAR(80)",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS restaurant_tip INTEGER DEFAULT 0 NOT NULL",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS rider_tip INTEGER DEFAULT 0 NOT NULL",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS rating INTEGER",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS feedback_tags JSONB DEFAULT '[]'::jsonb NOT NULL",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS feedback_comment TEXT",
            ):
                conn.execute(text(ddl))
