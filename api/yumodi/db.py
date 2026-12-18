"""Database tables. SQLite on a laptop, PostgreSQL in production: only DATABASE_URL changes."""
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint, create_engine, event, inspect, text, true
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
    role: Mapped[str] = mapped_column(String(10), default="user", server_default="user")  # "admin" is given by grant.py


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
    # Test-mode payments move no money, so they are never revenue. Every payment before this column was test mode.
    test: Mapped[bool] = mapped_column(default=True, server_default=true())


class Event(Base):
    """One thing a person did, recorded once it succeeded. Tracking started when this table was added."""
    __tablename__ = "events"
    __table_args__ = (Index("ix_events_user_at", "user_id", "at"), Index("ix_events_kind_at", "kind", "at"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    kind: Mapped[str] = mapped_column(String(12))
    ref: Mapped[str | None] = mapped_column(String(60))  # the recipe or payment it is about, or the chat topic
    tag: Mapped[str | None] = mapped_column(String(12))  # the chat language or the bundle
    status: Mapped[str | None] = mapped_column(String(10))
    credits: Mapped[int] = mapped_column(default=0)  # credits spent by this event
    key: Mapped[str | None] = mapped_column(String(80), unique=True)  # the same key twice is one event
    at: Mapped[datetime] = mapped_column(default=now, index=True)  # UTC, like every time in this database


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


# Columns added after the first release. create_all makes new tables but never changes an existing one,
# so these are added here with a default for the rows already there. Nothing is removed or rewritten.
ADDED = {"users": {"role": "VARCHAR(10) NOT NULL DEFAULT 'user'"},
         "payments": {"test": "BOOLEAN NOT NULL DEFAULT TRUE"}}


UPGRADE_LOCK = 734_150_221  # any fixed number: the PostgreSQL lock every server takes while upgrading


def _apply(c) -> list[str]:
    """The upgrade itself, on a connection that already holds the upgrade lock."""
    Base.metadata.create_all(c)
    added, have = [], inspect(c)
    for table, cols in ADDED.items():
        old = {col["name"] for col in have.get_columns(table)}
        for name, sql in cols.items():
            if name not in old:
                c.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sql}"))
                added.append(f"{table}.{name}")
    return added


def upgrade(eng) -> list[str]:
    """Brings an older database up to date, keeping all its data. Safe to run again: returns what it added.

    Several servers may start at once. Each takes a lock first, so one upgrades and the others wait, then find
    nothing left to do. Both databases undo a half-done upgrade if anything fails.
    """
    if eng.dialect.name == "sqlite":
        # BEGIN IMMEDIATE takes SQLite's write lock: the others wait (busy timeout) until COMMIT.
        with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                added = _apply(c)
            except BaseException:
                c.exec_driver_sql("ROLLBACK")
                raise
            c.exec_driver_sql("COMMIT")
            return added
    with eng.begin() as c:  # PostgreSQL changes tables inside a transaction, so the lock covers all of it
        if eng.dialect.name == "postgresql":
            c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": UPGRADE_LOCK})
        return _apply(c)


def create_tables() -> None:
    upgrade(engine)
