"""Database tables. SQLite on a laptop, PostgreSQL in production: only DATABASE_URL changes."""
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint, create_engine, event, false, inspect, text, true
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
    # "user", "cook" (chosen in the app), "seller" (after registering a stall) or "admin" (given by grant.py)
    role: Mapped[str] = mapped_column(String(10), default="user", server_default="user")
    # "active" or "suspended" (by an admin, with the reason in the audit log). A suspended account cannot log in.
    status: Mapped[str] = mapped_column(String(10), default="active", server_default="active")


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
    grams: Mapped[int | None]  # how much is at home, when the person says; None means "some, amount not given"


class OtpSend(Base):
    """One login code asked for, so the per-phone limits hold across computers and restarts. The phone is kept only
    as a keyed hash, never the number; rows older than a day are removed when new codes are asked for."""
    __tablename__ = "otp_sends"
    __table_args__ = (Index("ix_otp_sends_phone_at", "phone", "at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(64))  # HMAC of the number, see account.phone_key
    mode: Mapped[str] = mapped_column(String(10))  # "screen" or the SMS company's name
    ok: Mapped[bool] = mapped_column(default=True)  # False when the company did not accept the message
    at: Mapped[datetime] = mapped_column(default=now)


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


# ---- Marketplace: markets, sellers and their prices, orders, invoices -------------------------------------
class Market(Base):
    """A real market. Opening hours and a description are left empty until an admin checks them."""
    __tablename__ = "markets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    area: Mapped[str] = mapped_column(String(60), default="")
    about: Mapped[str] = mapped_column(String(300), default="")
    hours: Mapped[str] = mapped_column(String(60), default="")
    maps: Mapped[str] = mapped_column(String(300), default="")


class Seller(Base):
    """A market seller. Only sellers an admin has verified are shown to buyers."""
    __tablename__ = "sellers"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner(unique=True)
    business: Mapped[str] = mapped_column(String(60))
    market_id: Mapped[int] = mapped_column(ForeignKey("markets.id"), index=True)
    stall: Mapped[str] = mapped_column(String(60), default="")
    whatsapp: Mapped[str] = mapped_column(String(16))
    hours: Mapped[str] = mapped_column(String(60), default="")
    delivers: Mapped[bool] = mapped_column(default=False)
    fee: Mapped[int] = mapped_column(default=0)  # delivery fee, RWF
    areas: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending, verified, suspended
    # The seller's own choice. Off until they turn it on, so a number given before this switch existed stays private.
    whatsapp_public: Mapped[bool] = mapped_column(default=False, server_default=false())
    demo: Mapped[bool] = mapped_column(default=False)  # made by the demo script, always shown as "Demo"
    created: Mapped[datetime] = mapped_column(default=now)
    # The storefront: what the business is, where it is, and whether buyers may collect there.
    about: Mapped[str] = mapped_column(String(300), default="", server_default="")
    city: Mapped[str] = mapped_column(String(40), default="", server_default="")
    district: Mapped[str] = mapped_column(String(40), default="", server_default="")
    sector: Mapped[str] = mapped_column(String(40), default="", server_default="")
    pickup: Mapped[bool] = mapped_column(default=True, server_default=true())


class Listing(Base):
    """One food a seller sells, at the seller's price per unit. user_id is the seller's account."""
    __tablename__ = "listings"
    __table_args__ = (UniqueConstraint("seller_id", "food"), Index("ix_listings_food", "food"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    seller_id: Mapped[int] = mapped_column(ForeignKey("sellers.id", ondelete="CASCADE"))
    food: Mapped[str] = mapped_column(String(30))
    rwf: Mapped[int]
    unit: Mapped[str] = mapped_column(String(10))
    available: Mapped[bool] = mapped_column(default=True)
    updated: Mapped[datetime] = mapped_column(default=now)


class PriceChange(Base):
    """Every price a seller set, so trends can be drawn. user_id is the seller's account."""
    __tablename__ = "price_history"
    __table_args__ = (Index("ix_price_history_food_at", "food", "at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    seller_id: Mapped[int] = mapped_column(ForeignKey("sellers.id", ondelete="CASCADE"))
    food: Mapped[str] = mapped_column(String(30))
    rwf: Mapped[int]
    unit: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(default=now)


class RefPrice(Base):
    """A market's reference price, entered by an admin. Kept apart from seller prices and from the WFP survey."""
    __tablename__ = "ref_prices"
    __table_args__ = (UniqueConstraint("market_id", "food"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    market_id: Mapped[int] = mapped_column(ForeignKey("markets.id", ondelete="CASCADE"))
    food: Mapped[str] = mapped_column(String(30))
    rwf: Mapped[int]
    unit: Mapped[str] = mapped_column(String(10))
    demo: Mapped[bool] = mapped_column(default=False)
    updated: Mapped[datetime] = mapped_column(default=now)


class Order(Base):
    """One order from one buyer (user_id) to one seller. Its lines and status steps are kept with it, as JSON.

    Money is whole RWF. Test-mode orders (no real money) are never counted as sales revenue.
    """
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_user_at", "user_id", "at"), Index("ix_orders_seller_at", "seller_id", "at"))
    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str] = mapped_column(String(16), unique=True)
    user_id: Mapped[int] = owner()
    seller_id: Mapped[int | None] = mapped_column(ForeignKey("sellers.id", ondelete="SET NULL"))
    seller_name: Mapped[str] = mapped_column(String(60))  # kept for the documents if the seller leaves
    lines: Mapped[list] = mapped_column(JSON)  # [{food, qty, unit, rwf, total}]
    subtotal: Mapped[int]
    fee: Mapped[int] = mapped_column(default=0)
    total: Mapped[int]
    method: Mapped[str] = mapped_column(String(10))  # delivery, pickup, courier
    address: Mapped[str] = mapped_column(String(160), default="")
    notes: Mapped[str] = mapped_column(String(300), default="")
    recipe: Mapped[str] = mapped_column(String(80), default="")
    lang: Mapped[str] = mapped_column(String(2), default="en")
    status: Mapped[str] = mapped_column(String(10), default="new")
    steps: Mapped[list] = mapped_column(JSON, default=list)  # [status, UTC time, who, reason]
    pay_mode: Mapped[str] = mapped_column(String(14))
    pay_status: Mapped[str] = mapped_column(String(10), default="unpaid")
    pay_ref: Mapped[str] = mapped_column(String(40), default="")
    invoice_no: Mapped[str | None] = mapped_column(String(20), unique=True)
    receipt_no: Mapped[str | None] = mapped_column(String(20), unique=True)
    stars: Mapped[int] = mapped_column(default=0)  # the buyer's rating of the seller
    test: Mapped[bool] = mapped_column(default=True)
    demo: Mapped[bool] = mapped_column(default=False)
    at: Mapped[datetime] = mapped_column(default=now, index=True)
    # Who receives it (name and number, as typed at checkout) and the district, for the seller once they may see it.
    contact: Mapped[str] = mapped_column(String(80), default="", server_default="")
    district: Mapped[str] = mapped_column(String(40), default="", server_default="")
    # The delivery once the seller hands it to a rider: {partner, rider, ref, eta, simulated}.
    delivery: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    # "simulated" when the buyer used the test-mode payment screen; "" when the seller recorded it (or nobody yet).
    pay_source: Mapped[str] = mapped_column(String(10), default="", server_default="")
    # True once the seller confirmed and the products' stock was taken, so a cancel gives back exactly that once.
    stock_taken: Mapped[bool] = mapped_column(default=False, server_default=false())


# ---- Product catalogue: food and kitchen goods with variants and stock -----------------------------------
class Product(Base):
    """Something a seller sells beyond the 66 AI foods' price list: a pot, a knife set, a 5 kg bag of rice. Its
    prices and stock live on its variants (sizes, colours, packs); every product has at least one. user_id is the
    seller's account."""
    __tablename__ = "products"
    __table_args__ = (Index("ix_products_seller", "seller_id"), Index("ix_products_category", "category"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    seller_id: Mapped[int] = mapped_column(ForeignKey("sellers.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    about: Mapped[str] = mapped_column(String(500), default="")
    category: Mapped[str] = mapped_column(String(20))  # a key of shop.CATEGORIES
    sub: Mapped[str] = mapped_column(String(40), default="")  # subcategory, as the seller writes it
    unit: Mapped[str] = mapped_column(String(10), default="piece")
    min_qty: Mapped[int] = mapped_column(default=1)
    specs: Mapped[dict] = mapped_column(JSON, default=dict)  # {"Material": "Aluminium", ...}
    food: Mapped[str] = mapped_column(String(30), default="")  # the AI food it is, if any (rice, beans…)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active, hidden (by the seller)
    demo: Mapped[bool] = mapped_column(default=False)
    created: Mapped[datetime] = mapped_column(default=now)
    updated: Mapped[datetime] = mapped_column(default=now)


class Variant(Base):
    """One size, colour or pack of a product, with its own price and stock. user_id is the seller's account."""
    __tablename__ = "variants"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(40))
    rwf: Mapped[int]
    stock: Mapped[int] = mapped_column(default=0)
    updated: Mapped[datetime] = mapped_column(default=now)


class StockMove(Base):
    """Every change to a variant's stock: set by the seller, taken by a confirmed order, given back by a cancel."""
    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id", ondelete="CASCADE"), index=True)
    change: Mapped[int]
    why: Mapped[str] = mapped_column(String(10))  # seller, order, cancel
    ref: Mapped[str] = mapped_column(String(16), default="")  # the order, when an order moved it
    at: Mapped[datetime] = mapped_column(default=now)


# ---- Market price history (append-only) ------------------------------------------------------------------
class PriceSeen(Base):
    """One price observed somewhere, never changed or removed: a WFP survey month (historical), a price an admin
    checked at a market (manual), or a sample price (demo). The kind is always shown with it."""
    __tablename__ = "price_observations"
    __table_args__ = (Index("ix_price_observations_food", "food", "observed"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    food: Mapped[str] = mapped_column(String(30))  # catalogue id, or "" when the source's item has none
    item: Mapped[str] = mapped_column(String(80))  # the item as the source names it
    market: Mapped[str] = mapped_column(String(60))
    rwf: Mapped[int]
    unit: Mapped[str] = mapped_column(String(16))
    observed: Mapped[str] = mapped_column(String(10))  # "2026-08" (monthly source) or "2026-12-21"
    kind: Mapped[str] = mapped_column(String(12))  # historical, manual, reported, estimate, demo (see prices.KINDS)
    source: Mapped[str] = mapped_column(String(80))
    verified: Mapped[str] = mapped_column(String(12), default="unverified")  # verified, unverified
    notes: Mapped[str] = mapped_column(String(300), default="")
    key: Mapped[str | None] = mapped_column(String(120), unique=True)  # an imported row's identity: no duplicates
    at: Mapped[datetime] = mapped_column(default=now)
    url: Mapped[str] = mapped_column(String(300), default="", server_default="")  # where the source can be read


class PriceImport(Base):
    """One import run of a price source: what it read, added and skipped, and any errors."""
    __tablename__ = "price_imports"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40))
    read: Mapped[int] = mapped_column(default=0)
    added: Mapped[int] = mapped_column(default=0)
    skipped: Mapped[int] = mapped_column(default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    at: Mapped[datetime] = mapped_column(default=now)


class OrderKey(Base):
    """The key the app sends with a checkout, so a double tap or a network retry returns the first orders instead of
    making new ones. The key is "<user id>:<app key>", so one person's key can never find another's orders."""
    __tablename__ = "order_keys"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    user_id: Mapped[int] = owner(index=True)
    refs: Mapped[list] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(default=now)


class Counter(Base):
    """Sequential document numbers (invoices, receipts, reports), each taken with one atomic UPDATE."""
    __tablename__ = "counters"
    name: Mapped[str] = mapped_column(String(20), primary_key=True)
    value: Mapped[int] = mapped_column(default=0)


# ---- Cooks, reviews, feedback, admin records ------------------------------------------------------------
class Post(Base):
    """A recipe written by a cook on Yumodi. Kept apart from the Wikibooks recipes the AI was built on."""
    __tablename__ = "posts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner(index=True)
    title: Mapped[str] = mapped_column(String(80))
    about: Mapped[str] = mapped_column(String(400), default="")
    foods: Mapped[list] = mapped_column(JSON, default=list)  # catalogue ids, so the marketplace can price them
    ingredients: Mapped[list] = mapped_column(JSON, default=list)  # lines as the cook wrote them
    steps: Mapped[list] = mapped_column(JSON, default=list)
    minutes: Mapped[int] = mapped_column(default=0)
    serves: Mapped[int] = mapped_column(default=4)
    lang: Mapped[str] = mapped_column(String(2), default="en")
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft, published, removed (by an admin)
    views: Mapped[int] = mapped_column(default=0)
    demo: Mapped[bool] = mapped_column(default=False)
    at: Mapped[datetime] = mapped_column(default=now)


class Review(Base):
    """Stars and a comment on a cook's recipe. The cook may reply."""
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("user_id", "post_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    stars: Mapped[int]
    text: Mapped[str] = mapped_column(String(500), default="")
    reply: Mapped[str] = mapped_column(String(500), default="")
    demo: Mapped[bool] = mapped_column(default=False)
    at: Mapped[datetime] = mapped_column(default=now)


class Feedback(Base):
    """A complaint, problem or idea sent to the Yumodi team."""
    __tablename__ = "feedback"
    __table_args__ = (Index("ix_feedback_status_at", "status", "at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    role: Mapped[str] = mapped_column(String(10))
    category: Mapped[str] = mapped_column(String(12))
    message: Mapped[str] = mapped_column(String(1000))
    order_ref: Mapped[str] = mapped_column(String(16), default="")
    status: Mapped[str] = mapped_column(String(10), default="new")  # new, review, resolved
    priority: Mapped[str] = mapped_column(String(6), default="normal")  # low, normal, high
    note: Mapped[str] = mapped_column(String(1000), default="")  # the team's own notes, never shown to the sender
    demo: Mapped[bool] = mapped_column(default=False)
    at: Mapped[datetime] = mapped_column(default=now)


class Audit(Base):
    """A sensitive action by an admin or a seller: who (user_id), what, and to which record."""
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    action: Mapped[str] = mapped_column(String(30))
    target: Mapped[str] = mapped_column(String(40), default="")
    detail: Mapped[str] = mapped_column(String(300), default="")
    at: Mapped[datetime] = mapped_column(default=now, index=True)


class ReportLog(Base):
    """Every report someone made (an admin's, or a person's own "personal" one): its kind, filters and number, so it
    can be made again. Never its contents."""
    __tablename__ = "report_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    kind: Mapped[str] = mapped_column(String(20))
    ref: Mapped[str] = mapped_column(String(40))
    filters: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(default=now, index=True)
    fmt: Mapped[str] = mapped_column(String(4), default="pdf", server_default="pdf")  # pdf or csv
    records: Mapped[int] = mapped_column(default=0, server_default="0")  # how many rows matched the filters
    status: Mapped[str] = mapped_column(String(10), default="made", server_default="made")  # made, too_big, failed


class Setting(Base):
    """Admin settings, such as the report signatories. One JSON value per key."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(30), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)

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
ADDED = {"users": {"role": "VARCHAR(10) NOT NULL DEFAULT 'user'", "status": "VARCHAR(10) NOT NULL DEFAULT 'active'"},
         "payments": {"test": "BOOLEAN NOT NULL DEFAULT TRUE"},
         "sellers": {"whatsapp_public": "BOOLEAN NOT NULL DEFAULT FALSE", "about": "VARCHAR(300) NOT NULL DEFAULT ''",
                     "city": "VARCHAR(40) NOT NULL DEFAULT ''", "district": "VARCHAR(40) NOT NULL DEFAULT ''",
                     "sector": "VARCHAR(40) NOT NULL DEFAULT ''", "pickup": "BOOLEAN NOT NULL DEFAULT TRUE"},
         "pantry": {"grams": "INTEGER"},
         "price_observations": {"url": "VARCHAR(300) NOT NULL DEFAULT ''"},
         "orders": {"contact": "VARCHAR(80) NOT NULL DEFAULT ''", "district": "VARCHAR(40) NOT NULL DEFAULT ''",
                    "delivery": "JSON NOT NULL DEFAULT '{}'", "pay_source": "VARCHAR(10) NOT NULL DEFAULT ''",
                    "stock_taken": "BOOLEAN NOT NULL DEFAULT FALSE"},
         "report_history": {"fmt": "VARCHAR(4) NOT NULL DEFAULT 'pdf'", "records": "INTEGER NOT NULL DEFAULT 0",
                            "status": "VARCHAR(10) NOT NULL DEFAULT 'made'"}}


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


# The Kigali markets the marketplace starts with. They are real places, so every database gets them; hours and a
# description are left for an admin to fill in rather than guessed.
MARKETS = [("Kimironko", "Gasabo"), ("Nyabugogo", "Nyarugenge"), ("Nyarugenge", "Nyarugenge")]


def maps_link(name: str, area: str) -> str:
    """A plain Google Maps search link: no API key needed."""
    return "https://www.google.com/maps/search/?api=1&query=" + f"{name} market {area} Kigali".replace(" ", "+")


def create_tables() -> None:
    upgrade(engine)
    with engine.begin() as c:
        if not c.scalar(text("SELECT COUNT(*) FROM markets")):
            c.execute(Market.__table__.insert(), [{"name": n, "area": a, "maps": maps_link(n, a)} for n, a in MARKETS])
