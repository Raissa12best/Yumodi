"""Database tables. SQLite on a laptop, PostgreSQL in production: only DATABASE_URL changes."""
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import DATABASE_URL


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def owner(**kw) -> Mapped[int]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), **kw)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(60), default="")
    prefs: Mapped[dict] = mapped_column(JSON, default=dict)
    credits: Mapped[int] = mapped_column(default=0)
    pass_until: Mapped[datetime | None]
    created: Mapped[datetime] = mapped_column(default=now)


class Code(Base):
    """A one-time login code. Only its hash is kept."""
    __tablename__ = "codes"
    phone: Mapped[str] = mapped_column(String(16), primary_key=True)
    hash: Mapped[str] = mapped_column(String(64))
    expires: Mapped[datetime]
    sent: Mapped[datetime] = mapped_column(default=now)
    tries: Mapped[int] = mapped_column(default=0)


class PantryItem(Base):
    __tablename__ = "pantry"
    __table_args__ = (UniqueConstraint("user_id", "food"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    food: Mapped[str] = mapped_column(String(30))
    use_by: Mapped[datetime]


class Mark(Base):
    """Something a person did with a recipe or a cook: save, unlock, stars, follow."""
    __tablename__ = "marks"
    __table_args__ = (UniqueConstraint("user_id", "kind", "item"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    kind: Mapped[str] = mapped_column(String(10))
    item: Mapped[str] = mapped_column(String(60))
    value: Mapped[int] = mapped_column(default=1)
    at: Mapped[datetime] = mapped_column(default=now)


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (UniqueConstraint("user_id", "week"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    week: Mapped[str] = mapped_column(String(10))
    days: Mapped[list] = mapped_column(JSON)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (Index("ix_payments_user_at", "user_id", "at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = owner()
    bundle: Mapped[str] = mapped_column(String(10))
    rwf: Mapped[int]
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    at: Mapped[datetime] = mapped_column(default=now)


class PriceReport(Base):
    """A price a shopper saw. Kept apart from the official survey prices."""
    __tablename__ = "price_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    market_id: Mapped[int] = mapped_column(index=True)
    food: Mapped[str] = mapped_column(String(30))
    rwf: Mapped[int]
    at: Mapped[datetime] = mapped_column(default=now)


SQLITE = DATABASE_URL.startswith("sqlite")
if SQLITE:
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 15})

    @event.listens_for(engine, "connect")
    def _speed_up(conn, _):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
else:
    engine = create_engine(DATABASE_URL, pool_size=20, max_overflow=20, pool_pre_ping=True)

SessionLocal = sessionmaker(engine, expire_on_commit=False)


def session():
    with SessionLocal() as s:
        yield s


def create_tables() -> None:
    Base.metadata.create_all(engine)
