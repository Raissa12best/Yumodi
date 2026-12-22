"""Marketplace: real Kigali markets, verified sellers and their prices, baskets priced across sellers, orders sent
to a seller by WhatsApp, payments recorded by hand, invoices and receipts.

Prices come from sellers (and admins, for market reference prices), never from the buyer's browser.
Money is whole RWF. Test-mode orders move no money and are never counted as sales revenue.
"""
import secrets
from datetime import datetime, timedelta
from typing import Protocol

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import activity, ai, pdf, prices
from .account import DELETED, clean_phone, current
from .config import DEMO_DB, DEV
from .db import (Audit, Counter, Listing, Market, Order, OrderKey, PriceChange, Product, RefPrice, Seller, Setting, StockMove,
                 User, Variant, now, session)

router = APIRouter(tags=["market"])
PRIVATE = {"Cache-Control": "no-store"}
UNITS = ["kg", "g", "piece", "bunch", "litre"]
# The usual selling unit of a food at a Kigali stall. Anything not listed is sold by the kg.
USUAL = {**dict.fromkeys(["egg", "avocado", "pineapple", "mango", "papaya", "coconut", "lemon", "orange", "apple",
                          "pumpkin", "cabbage", "bread", "cucumber", "chicken"], "piece"),
         **dict.fromkeys(["greens", "spinach", "cassava_leaves", "coriander", "leek", "plantain", "banana"], "bunch"),
         **dict.fromkeys(["milk", "oil", "vinegar", "soy_sauce", "broth"], "litre")}
SELLABLE = [f for f in ai.FOODS if f not in ai.BASIC]
PAY_MODES = ["cash_delivery", "cash_pickup", "mtn", "airtel", "bank"]
LOW_STOCK = 5  # a variant with this many or fewer left is shown to its seller as low
METHODS = ["delivery", "pickup", "courier"]
# Who may move an order from one status to the next. "buyer" may also cancel a new order and confirm it arrived.
# A delivery may go through a rider: "assigned" (rider named), "picked" (the rider has it), then "out" (in transit).
FLOW = {"new": {"confirmed": "seller", "declined": "seller", "cancelled": "both"},
        "confirmed": {"preparing": "seller", "cancelled": "both"},
        "preparing": {"out": "seller", "ready": "seller", "assigned": "seller", "cancelled": "seller"},
        "assigned": {"picked": "seller", "cancelled": "seller"}, "picked": {"out": "seller"},
        "out": {"delivered": "both"}, "ready": {"delivered": "both"}}
OPEN_ORDER = {"new", "confirmed", "preparing", "assigned", "picked", "out", "ready"}
# Orders a seller has already accepted. A suspended or unchecked seller may still finish these (so no buyer is left
# waiting) and keeps the buyer's number for them, but cannot accept new orders or see who placed them.
UNDER_WAY = {"confirmed", "preparing", "assigned", "picked", "out", "ready"}
# Rwanda's 30 districts, for the delivery address.
DISTRICTS = ["Gasabo", "Kicukiro", "Nyarugenge", "Burera", "Gakenke", "Gicumbi", "Musanze", "Rulindo", "Gisagara", "Huye",
             "Kamonyi", "Muhanga", "Nyamagabe", "Nyanza", "Nyaruguru", "Ruhango", "Bugesera", "Gatsibo", "Kayonza", "Kirehe",
             "Ngoma", "Nyagatare", "Rwamagana", "Karongi", "Ngororero", "Nyabihu", "Nyamasheke", "Rubavu", "Rusizi", "Rutsiro"]


def unit_of(food: str) -> str:
    return USUAL.get(food, "kg")


def line_name(ln: dict) -> str:
    """An order line's name: the product and its variant, or the food's English name."""
    return ln.get("name") or ai.FOODS.get(ln["food"], {"en": [ln["food"]]})["en"][0].capitalize()


def line_key(ln: dict) -> str:
    """What a line counts towards in rankings: the food id, or the product's name for kitchen goods."""
    return ln["food"] or ln.get("name", "")


# ---- Settings shared with the admin pages -----------------------------------------------------------------
DEFAULTS = {"org": "Yumodi", "stale_days": 3, "signers": [{"name": "[SIGNATORY NAME]", "title": "[TITLE]"}],
            "report_lang": "en"}


def settings(s: Session) -> dict:
    row = s.get(Setting, "main")
    return {**DEFAULTS, **(row.value if row else {})}


def audit(s: Session, user_id: int, action: str, target: str = "", detail: str = "") -> None:
    """Adds an audit line to the current transaction, so the action and its record are committed together."""
    s.add(Audit(user_id=user_id, action=action, target=target, detail=detail[:300], at=now()))


def next_number(s: Session, name: str) -> int:
    """The next number of a document series, inside the caller's transaction. One UPDATE takes it, so two
    requests at once can never get the same number (the database holds the row until the transaction ends)."""
    if not s.execute(update(Counter).where(Counter.name == name).values(value=Counter.value + 1)).rowcount:
        try:
            with s.begin_nested():
                s.execute(insert(Counter).values(name=name, value=1))
        except IntegrityError:  # another request made the row first
            s.execute(update(Counter).where(Counter.name == name).values(value=Counter.value + 1))
    return s.scalar(select(Counter.value).where(Counter.name == name))


# ---- Payment providers ------------------------------------------------------------------------------------
class Provider(Protocol):
    """Where a real Mobile Money company plugs in: it checks a buyer's transaction reference."""
    name: str

    def check(self, order: Order, reference: str) -> str: ...  # "paid", "failed" or "pending"


class Simulated:
    """Test mode: never asks anyone. The seller confirms by hand that the money arrived."""
    name = "simulated"

    def check(self, order: Order, reference: str) -> str:
        return "pending"


PROVIDERS: dict[str, Provider] = {"mtn": Simulated(), "airtel": Simulated()}


# ---- Reading markets, sellers and prices --------------------------------------------------------------------
def market_out(m: Market) -> dict:
    return {"id": m.id, "name": m.name, "area": m.area, "about": m.about, "hours": m.hours, "maps": m.maps}


def ratings(s: Session, ids) -> dict[int, tuple[float, int]]:
    """Each seller's average stars from buyers, and how many buyers rated."""
    q = (select(Order.seller_id, func.avg(Order.stars), func.count()).where(Order.stars > 0, Order.seller_id.in_(ids))
         .group_by(Order.seller_id))
    return {sid: (round(float(a), 1), n) for sid, a, n in s.execute(q)} if ids else {}


def seller_out(x: Seller, m: Market | None, rate: tuple[float, int] | None = None, private: bool = False) -> dict:
    """A seller as buyers see them. The WhatsApp number is "" unless the seller chose to show it; private=True (the
    seller themselves, or an admin) always gets it, with the choice."""
    d = {"id": x.id, "business": x.business, "market": m.name if m else "", "market_id": x.market_id,
         "stall": x.stall, "hours": x.hours, "delivers": x.delivers, "fee": x.fee, "areas": x.areas, "demo": x.demo,
         "stars": rate[0] if rate else None, "ratings": rate[1] if rate else 0,
         "whatsapp": x.whatsapp if x.whatsapp_public or private else "", "about": x.about, "city": x.city,
         "district": x.district, "sector": x.sector, "pickup": x.pickup}
    if private:
        d.update(status=x.status, created=activity.stamp(x.created), whatsapp_public=x.whatsapp_public)
    return d


def stale(at: datetime, days: int) -> bool:
    return now() - at > timedelta(days=days)


def offers(s: Session, foods: list[str]) -> dict[str, list[dict]]:
    """Every verified seller's price for these foods, cheapest first. A stall whose owner's account is suspended is
    left out too, without changing the stall's own status (see open_to_buyers)."""
    q = (select(Listing, Seller, Market).join(Seller, Seller.id == Listing.seller_id).join(Market, Market.id == Seller.market_id)
         .join(User, User.id == Seller.user_id)
         .where(Listing.food.in_(foods), Seller.status == "verified", User.status == "active").order_by(Listing.rwf))
    rows, days = s.execute(q).all(), settings(s)["stale_days"]
    rate = ratings(s, {x.id for _, x, _ in rows})
    out: dict[str, list[dict]] = {f: [] for f in foods}
    for li, x, m in rows:
        out[li.food].append({"seller": seller_out(x, m, rate.get(x.id)), "rwf": li.rwf, "unit": li.unit,
                             "available": li.available, "updated": activity.stamp(li.updated), "stale": stale(li.updated, days)})
    return out


def refs(s: Session, foods: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {f: [] for f in foods}
    for r, m in s.execute(select(RefPrice, Market).join(Market, Market.id == RefPrice.market_id).where(RefPrice.food.in_(foods))):
        out[r.food].append({"market": m.name, "market_id": m.id, "rwf": r.rwf, "unit": r.unit, "demo": r.demo,
                            "updated": activity.stamp(r.updated), "stale": stale(r.updated, settings(s)["stale_days"])})
    return out


def survey(food: str) -> dict | None:
    """The World Food Programme survey price (other districts, per kg), when there is one."""
    p = ai.PRICE.get(food)
    return {"rwf": p["now"], "unit": p["unit"].lower(), "surveyed": p["surveyed"], "source": ai.PRICES["source"]} if p else None


def trend(s: Session, food: str, days: int = 30) -> list[list]:
    """The cheapest price per kg-or-unit seen each day, from sellers' price history: a sparkline, oldest first."""
    d = activity.day(PriceChange.at)
    q = select(d, func.min(PriceChange.rwf)).where(PriceChange.food == food, PriceChange.at >= now() - timedelta(days=days))
    return [[str(k), int(v)] for k, v in s.execute(q.group_by(d).order_by(d))]


def wanted(s: Session, days: int, limit: int = 10) -> list[dict]:
    """Most wanted foods: how many orders asked for each in the last days. Counted in Python from the order lines,
    which are JSON; the number of orders in a month is small."""
    count: dict[str, int] = {}
    for (lines,) in s.execute(select(Order.lines).where(Order.at >= now() - timedelta(days=days))):
        for ln in lines:
            if ln["food"]:  # foods only: kitchen goods have their own catalogue
                count[ln["food"]] = count.get(ln["food"], 0) + 1
    top = sorted(count.items(), key=lambda x: -x[1])[:limit]
    best = offers(s, [f for f, _ in top])
    return [{"food": f, "orders": n, "best": next((o for o in best[f] if o["available"]), None)} for f, n in top]


@router.get("/market/markets")
def markets(s: Session = Depends(session)):
    return [market_out(m) for m in s.scalars(select(Market).order_by(Market.name))]


@router.get("/market/today")
def today(s: Session = Depends(session)):
    """Prices today: the cheapest seller for the foods people want most, or for common foods when there are no orders."""
    top = wanted(s, 30, 8)
    if len(top) < 4:
        common = [f for f in ["tomato", "potato", "onion", "beans", "rice", "cabbage", "carrot", "banana"] if f not in {t["food"] for t in top}]
        best = offers(s, common)
        top += [{"food": f, "orders": 0, "best": next((o for o in best[f] if o["available"]), None)} for f in common]
    return {"items": [t for t in top if t["best"]][:8]}


@router.get("/market/wanted")
def most_wanted(days: int = Query(7, ge=1, le=90), s: Session = Depends(session)):
    return wanted(s, days)


@router.get("/market/food/{food}")
def food_prices(food: str, s: Session = Depends(session)):
    """Everything known about one food's price: sellers, market reference prices, the WFP survey and a trend."""
    if food not in ai.FOODS:
        raise HTTPException(404, "We do not know this food.")
    known = prices.candidates(s, [food]).get(food, [])
    # Reference prices of every kind except sellers' (shown above as offers), newest first, each with its label.
    others = sorted((p for p in known if p["kind"] != "seller"), key=lambda p: p["age_days"])
    return {"food": food, "unit": unit_of(food), "offers": offers(s, [food])[food], "refs": refs(s, [food])[food],
            "survey": survey(food), "trend": trend(s, food), "stale_days": settings(s)["stale_days"],
            "references": others[:12], "estimate": prices.best(known), "kinds": prices.KINDS}


class Want(BaseModel):
    food: str = Field(max_length=30)
    qty: int = Field(1, ge=1, le=100)


class BasketIn(BaseModel):
    items: list[Want] = Field(min_length=1, max_length=30)


@router.post("/market/quote")
def quote(body: BasketIn, _: User = Depends(current), s: Session = Depends(session)):
    """Prices a basket: every seller's offer per item, and "Where should I buy?" — each market's total for the items
    its sellers have, cheapest seller per item, with how complete the market is."""
    items = {w.food: w.qty for w in body.items}
    if set(items) - set(ai.FOODS):
        raise HTTPException(422, "Unknown food.")
    found, mk = offers(s, list(items)), {m.id: m for m in s.scalars(select(Market))}
    per: dict[int, dict] = {}
    for f, qty in items.items():
        seen: set[int] = set()
        for o in found[f]:
            mid = o["seller"]["market_id"]
            if not o["available"] or mid in seen:
                continue  # the cheapest available offer in each market only (offers are cheapest first)
            seen.add(mid)
            m = per.setdefault(mid, {**market_out(mk[mid]), "rwf": 0, "have": 0, "items": []})
            m["rwf"] += o["rwf"] * qty
            m["have"] += 1
            m["items"].append(f)
    where = sorted(per.values(), key=lambda m: (-m["have"], m["rwf"]))
    for m in where:
        m["complete"] = m["have"] == len(items)
    cheap = min((m for m in where if m["complete"]), key=lambda m: m["rwf"], default=None)
    return {"items": [{"food": f, "qty": q, "unit": unit_of(f), "offers": found[f], "survey": survey(f)} for f, q in items.items()],
            "markets": where, "cheapest": cheap and cheap["id"], "most_complete": where[0]["id"] if where else None}


# ---- Sellers: registering and managing a stall -------------------------------------------------------------------
class SellerIn(BaseModel):
    business: str = Field(min_length=2, max_length=60)
    market_id: int
    stall: str = Field("", max_length=60)
    whatsapp: str = Field(max_length=20)
    hours: str = Field("", max_length=60)
    delivers: bool = False
    fee: int = Field(0, ge=0, le=20_000)
    areas: str = Field("", max_length=120)
    whatsapp_public: bool = False  # buyers see the number only when the seller turns this on
    about: str = Field("", max_length=300)
    city: str = Field("", max_length=40)
    district: str = Field("", max_length=40)
    sector: str = Field("", max_length=40)
    pickup: bool = True


def my_stall(u: User, s: Session) -> Seller | None:
    return s.scalar(select(Seller).where(Seller.user_id == u.id))


def stall(u: User = Depends(current), s: Session = Depends(session)) -> Seller:
    """Every seller route depends on this: the stall is the one owned by the account in the login token."""
    x = my_stall(u, s)
    if not x:
        raise HTTPException(403, "Only sellers can open this. Register your stall first.")
    return x


def open_to_buyers(x: Seller | None, s: Session) -> bool:
    """A stall buyers may see and order from: verified by an admin, and its owner's account not suspended. The two
    switches stay separate, so reactivating an account never reopens a stall that was suspended on its own."""
    owner = s.get(User, x.user_id) if x else None
    return bool(x and owner) and x.status == "verified" and owner.status == "active"


def stuck(o: Order, s: Session) -> bool:
    """An open order nobody on the seller's side can move: the stall is gone, or its owner's account is suspended
    (a suspended account cannot log in). An admin may then cancel it (manage.admin_cancel)."""
    x = s.get(Seller, o.seller_id) if o.seller_id else None
    owner = s.get(User, x.user_id) if x else None
    return o.status in OPEN_ORDER and (not owner or owner.status == "suspended")


def not_active(x: Seller | None) -> str:
    """Why this stall may not take new orders, or "" when it may."""
    return ("" if x and x.status == "verified" else "Your stall is waiting for a Yumodi admin to check it."
            if x and x.status == "pending" else "Your stall is suspended. Please contact Yumodi.")


@router.get("/seller/me")
def seller_me(u: User = Depends(current), s: Session = Depends(session)):
    x = my_stall(u, s)
    return seller_out(x, s.get(Market, x.market_id), private=True) if x else None


@router.post("/seller")
def register(body: SellerIn, u: User = Depends(current), s: Session = Depends(session)):
    """Registers the logged-in person's stall. It stays pending, and hidden from buyers, until an admin verifies it."""
    if u.role == "admin":
        raise HTTPException(422, "Admin accounts cannot sell. Please use another number for your stall.")
    if my_stall(u, s):
        raise HTTPException(422, "You already have a stall.")
    if not s.get(Market, body.market_id):
        raise HTTPException(404, "Market not found.")
    x = Seller(user_id=u.id, **{**body.model_dump(), "whatsapp": clean_phone(body.whatsapp)}, status="pending", demo=DEMO_DB)
    s.add(x)
    u.role = "seller"
    try:
        s.commit()
    except IntegrityError:  # a second tap
        s.rollback()
        raise HTTPException(422, "You already have a stall.")
    activity.record(s, u.id, "seller", ref=str(x.id), status="pending", key=f"seller:{x.id}")
    return seller_out(x, s.get(Market, x.market_id), private=True)


@router.patch("/seller")
def edit_stall(body: SellerIn, x: Seller = Depends(stall), s: Session = Depends(session)):
    if not s.get(Market, body.market_id):
        raise HTTPException(404, "Market not found.")
    for k, v in {**body.model_dump(), "whatsapp": clean_phone(body.whatsapp)}.items():
        setattr(x, k, v)
    s.commit()
    return seller_out(x, s.get(Market, x.market_id), private=True)


def listing_out(li: Listing, days: int) -> dict:
    return {"food": li.food, "rwf": li.rwf, "unit": li.unit, "available": li.available,
            "updated": activity.stamp(li.updated), "stale": stale(li.updated, days)}


@router.get("/seller/listings")
def my_listings(x: Seller = Depends(stall), s: Session = Depends(session)):
    days = settings(s)["stale_days"]
    return [listing_out(li, days) for li in s.scalars(select(Listing).where(Listing.seller_id == x.id).order_by(Listing.food))]


class PriceIn(BaseModel):
    food: str = Field(max_length=30)
    rwf: int = Field(ge=10, le=500_000)
    unit: str = Field(pattern="^(kg|g|piece|bunch|litre)$")
    available: bool = True


class PricesIn(BaseModel):
    items: list[PriceIn] = Field(min_length=1, max_length=80)


@router.put("/seller/listings")
def set_prices(body: PricesIn, x: Seller = Depends(stall), s: Session = Depends(session)):
    """Today's prices, many at once. Every new price or unit is kept in the price history."""
    if {i.food for i in body.items} - set(SELLABLE):
        raise HTTPException(422, "Unknown food.")
    old = {li.food: li for li in s.scalars(select(Listing).where(Listing.seller_id == x.id))}
    t = now()
    for i in {i.food: i for i in body.items}.values():
        li = old.get(i.food)
        if not li:
            li = Listing(user_id=x.user_id, seller_id=x.id, food=i.food, rwf=i.rwf, unit=i.unit, updated=t)
            s.add(li)
        elif (li.rwf, li.unit, li.available) == (i.rwf, i.unit, i.available):
            li.updated = t  # the same price checked again today: still fresh
            continue
        if not old.get(i.food) or (li.rwf, li.unit) != (i.rwf, i.unit):
            s.add(PriceChange(user_id=x.user_id, seller_id=x.id, food=i.food, rwf=i.rwf, unit=i.unit, at=t))
        li.rwf, li.unit, li.available, li.updated = i.rwf, i.unit, i.available, t
    s.commit()
    return my_listings(x, s)


@router.delete("/seller/listings/{food}")
def drop_listing(food: str, x: Seller = Depends(stall), s: Session = Depends(session)):
    li = s.scalar(select(Listing).where(Listing.seller_id == x.id, Listing.food == food))
    if li:
        s.delete(li)
        s.commit()
    return my_listings(x, s)


@router.get("/seller/orders")
def seller_orders(response: Response, status: str | None = Query(None, pattern="^(open|new|confirmed|preparing|out|ready|delivered|cancelled|declined)$"),
                  x: Seller = Depends(stall), s: Session = Depends(session)):
    """Only this seller's orders, with each buyer's name and number: they placed an order with this seller."""
    response.headers.update(PRIVATE)
    q = select(Order).where(Order.seller_id == x.id)
    if status:
        q = q.where(Order.status.in_(OPEN_ORDER) if status == "open" else Order.status == status)
    rows = s.scalars(q.order_by(Order.at.desc()).limit(200)).all()
    return [order_out(o, s, as_seller=True, contact=may_contact(o, x)) for o in rows]


@router.get("/seller/dashboard")
def seller_dashboard(response: Response, x: Seller = Depends(stall), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    rows = s.scalars(select(Order).where(Order.seller_id == x.id)).all()
    sold: dict[str, int] = {}
    for o in rows:
        if o.pay_status == "paid":  # best sellers by money the seller confirmed, not by orders still unpaid
            for ln in o.lines:
                sold[line_key(ln)] = sold.get(line_key(ln), 0) + ln["total"]
    by = {}
    for o in rows:
        by[o.status] = by.get(o.status, 0) + 1
    rate = ratings(s, {x.id}).get(x.id)
    # How each price compares with the market's reference price, where an admin entered one.
    ref = {r.food: r.rwf for r in s.scalars(select(RefPrice).where(RefPrice.market_id == x.market_id))}
    compare = [{"food": li.food, "rwf": li.rwf, "ref": ref[li.food], "diff": round(100 * (li.rwf - ref[li.food]) / ref[li.food])}
               for li in s.scalars(select(Listing).where(Listing.seller_id == x.id)) if li.food in ref and ref[li.food]]
    low = s.scalar(select(func.count()).select_from(Variant).join(Product, Product.id == Variant.product_id)
                   .where(Product.seller_id == x.id, Product.status == "active", Variant.stock <= LOW_STOCK))
    return {"orders": len(rows), "by_status": by, "low_stock": low, "delivered_rwf": sum(o.total for o in rows if o.status == "delivered"),
            "paid_rwf": sum(o.total for o in rows if o.pay_status == "paid"), "test": any(o.test for o in rows),
            "best": [{"food": f, "rwf": v} for f, v in sorted(sold.items(), key=lambda i: -i[1])[:5]],
            "stars": rate[0] if rate else None, "ratings": rate[1] if rate else 0, "compare": compare}


# ---- Orders ----------------------------------------------------------------------------------------------------
class LineIn(BaseModel):
    """One basket line: a food from the seller's price list, or a product variant (kitchen goods, packs)."""
    food: str = Field("", max_length=30)
    variant_id: int | None = None
    qty: int = Field(ge=1, le=100)
    seller_id: int


class OrderIn(BaseModel):
    lines: list[LineIn] = Field(min_length=1, max_length=30)
    method: str = Field(pattern="^(delivery|pickup|courier)$")
    address: str = Field("", max_length=160)
    notes: str = Field("", max_length=300)
    recipe: str = Field("", max_length=80)
    pay_mode: str = Field(pattern="^(cash_delivery|cash_pickup|mtn|airtel|bank)$")
    # Made by the app once per checkout and sent again on every retry of it.
    key: str = Field(min_length=8, max_length=40, pattern=r"^[A-Za-z0-9\-]+$")
    name: str = Field("", max_length=60)  # who receives it, if not the account's own name
    phone: str = Field("", max_length=20)  # a number to call about it, if not the account's own
    district: str = Field("", max_length=40)


def new_ref() -> str:
    return "YO-" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))


def may_contact(o: Order, x: Seller | None) -> bool:
    """Whether this order's seller may see the buyer's name and number (see UNDER_WAY)."""
    return bool(x) and (x.status == "verified" or o.status in UNDER_WAY)


def order_out(o: Order, s: Session, as_seller: bool = False, contact: bool = True) -> dict:
    x = s.get(Seller, o.seller_id) if o.seller_id else None
    m = s.get(Market, x.market_id) if x else None
    d = {"ref": o.ref, "at": activity.stamp(o.at), "status": o.status, "seller": seller_out(x, m) if x else {"business": o.seller_name},
         "lines": o.lines, "subtotal": o.subtotal, "fee": o.fee, "total": o.total, "method": o.method, "address": o.address,
         "notes": o.notes, "recipe": o.recipe, "lang": o.lang, "pay_mode": o.pay_mode, "pay_status": o.pay_status,
         "pay_ref": o.pay_ref, "invoice": o.invoice_no, "receipt": o.receipt_no, "stars": o.stars, "test": o.test, "demo": o.demo,
         "steps": [{"status": st, "at": at, "by": by, "reason": why} for st, at, by, why in o.steps],
         "contact": o.contact if contact else "", "district": o.district, "delivery": o.delivery or {},
         "pay_source": o.pay_source, "stock_taken": o.stock_taken}
    if as_seller:  # the buyer chose to order from this seller, so the seller may contact them
        b = s.get(User, o.user_id) if contact else None
        d["buyer"] = {"name": b.name if b else "", "phone": b.phone if b and b.phone != DELETED else ""}
    return d


@router.post("/orders")
def place(body: OrderIn, u: User = Depends(current), s: Session = Depends(session)):
    """Splits the basket into one order per seller, priced from the sellers' own lists right now.

    The same key twice (a double tap, a retry after a lost answer) returns the orders the first one made."""
    key = f"{u.id}:{body.key}"
    if done := earlier(s, key):
        return done
    if {ln.food for ln in body.lines if ln.food} - set(ai.FOODS) or any(bool(ln.food) == bool(ln.variant_id) for ln in body.lines):
        raise HTTPException(422, "Unknown food.")
    if body.method == "delivery" and len(body.address.strip()) < 3:
        raise HTTPException(422, "Please write the delivery address.")
    if body.district and body.district not in DISTRICTS:
        raise HTTPException(422, "Please choose a district from the list.")
    contact = ", ".join(x for x in (body.name.strip(), clean_phone(body.phone) if body.phone.strip() else "") if x)
    groups: dict[int, list[LineIn]] = {}
    for ln in body.lines:
        groups.setdefault(ln.seller_id, []).append(ln)
    made, t, lang = [], now(), (u.prefs or {}).get("lang", "en")
    for sid, lines in groups.items():
        x = s.get(Seller, sid)
        if not open_to_buyers(x, s):
            raise HTTPException(404, "This seller is not available.")
        if x.user_id == u.id:
            raise HTTPException(422, "You cannot order from your own stall.")
        if body.method == "delivery" and not x.delivers:
            raise HTTPException(422, f"{x.business} does not deliver. Please choose pickup.")
        have = {li.food: li for li in s.scalars(select(Listing).where(Listing.seller_id == sid, Listing.food.in_([ln.food for ln in lines])))}
        goods = {v.id: (v, p) for v, p in s.execute(select(Variant, Product).join(Product, Product.id == Variant.product_id).where(
            Variant.id.in_([ln.variant_id for ln in lines if ln.variant_id]), Product.seller_id == sid, Product.status == "active"))}
        out = []
        for ln in {ln.food or f"v{ln.variant_id}": ln for ln in lines}.values():
            if ln.variant_id:  # a product: priced and checked against the seller's stock right now
                v, p = goods.get(ln.variant_id, (None, None))
                if not v:
                    raise HTTPException(422, f"{x.business} does not sell this product any more.")
                if ln.qty < p.min_qty:
                    raise HTTPException(422, f"{p.name}: the smallest order is {p.min_qty}.")
                if ln.qty > v.stock:
                    raise HTTPException(422, f"{p.name} ({v.label}): only {v.stock} left at {x.business}." if v.stock
                                        else f"{p.name} ({v.label}) is out of stock at {x.business}.")
                out.append({"food": p.food, "product": p.id, "variant": v.id, "name": f"{p.name} ({v.label})", "qty": ln.qty,
                            "unit": p.unit, "rwf": v.rwf, "total": v.rwf * ln.qty})
                continue
            li = have.get(ln.food)
            if not li or not li.available:
                raise HTTPException(422, f"{x.business} has no {ai.FOODS[ln.food]['en'][0]} today.")
            out.append({"food": ln.food, "qty": ln.qty, "unit": li.unit, "rwf": li.rwf, "total": li.rwf * ln.qty})
        sub = sum(ln["total"] for ln in out)
        fee = x.fee if body.method == "delivery" else 0
        o = Order(ref=new_ref(), user_id=u.id, seller_id=sid, seller_name=x.business, lines=out, subtotal=sub, fee=fee,
                  total=sub + fee, method=body.method, address=body.address.strip(), notes=body.notes.strip(),
                  recipe=body.recipe.strip(), lang=lang, status="new", steps=[["new", activity.stamp(t), "buyer", ""]],
                  pay_mode=body.pay_mode, test=DEV, demo=DEMO_DB, contact=contact, district=body.district, at=t)
        s.add(o)
        made.append(o)
    s.add(OrderKey(key=key, user_id=u.id, refs=[o.ref for o in made]))
    try:
        s.commit()
    except IntegrityError:  # the same key arrived twice at once and the other request won: nothing of this one is kept
        s.rollback()
        if done := earlier(s, key):
            return done
        raise
    for o in made:
        activity.record(s, u.id, "order", ref=o.ref, status="new", key=f"order:{o.ref}")
    return [order_out(o, s) for o in made]


def earlier(s: Session, key: str) -> list[dict] | None:
    k = s.get(OrderKey, key)
    return [order_out(o, s) for o in s.scalars(select(Order).where(Order.ref.in_(k.refs)).order_by(Order.id))] if k else None


@router.get("/orders")
def my_orders(response: Response, u: User = Depends(current), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    return [order_out(o, s) for o in s.scalars(select(Order).where(Order.user_id == u.id).order_by(Order.at.desc()).limit(100))]


def contact_of(o: Order, who: str, u: User, s: Session) -> bool:
    return who != "seller" or may_contact(o, my_stall(u, s))


def find(ref: str, u: User, s: Session) -> tuple[Order, str]:
    """The order and how this person may see it: as its buyer, its seller or an admin. Anyone else gets 404."""
    o = s.scalar(select(Order).where(Order.ref == ref))
    if o:
        if o.user_id == u.id:
            return o, "buyer"
        x = my_stall(u, s)
        if x and o.seller_id == x.id:
            return o, "seller"
        if u.role == "admin":
            return o, "admin"
    raise HTTPException(404, "Order not found.")


@router.get("/orders/{ref}")
def one_order(ref: str, response: Response, u: User = Depends(current), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    o, who = find(ref, u, s)
    return {**order_out(o, s, as_seller=who != "buyer", contact=contact_of(o, who, u, s)), "as": who,
            "documents": who != "seller" or not not_active(my_stall(u, s))}


class StepIn(BaseModel):
    status: str = Field(pattern="^(confirmed|declined|cancelled|preparing|assigned|picked|out|ready|delivered)$")
    reason: str = Field("", max_length=200)
    # Only for "assigned": who carries it, as the seller types it (in test mode, made-up riders and companies).
    partner: str = Field("", max_length=60)
    rider: str = Field("", max_length=60)
    minutes: int = Field(45, ge=5, le=600)  # the time the seller expects it to take


def acting(o: Order, who: str) -> str:
    """Who this person acts as. In a demo database an admin may move a demo order as its seller would, so one
    presenter can show the whole delivery; everywhere else admins never move orders."""
    return "seller" if who == "admin" and DEMO_DB and o.demo else who


def take_stock(s: Session, o: Order, user_id: int) -> None:
    """Takes the order's products out of stock, each with one conditional UPDATE (stock >= qty), so two orders can
    never sell the last pot twice. If any line is short, the caller's transaction is rolled back."""
    for ln in o.lines:
        if ln.get("variant"):
            if not s.execute(update(Variant).where(Variant.id == ln["variant"], Variant.stock >= ln["qty"])
                             .values(stock=Variant.stock - ln["qty"], updated=now())).rowcount:
                s.rollback()
                raise HTTPException(409, f"Not enough stock of {line_name(ln)}. Update your stock or decline the order.")
            s.add(StockMove(user_id=user_id, variant_id=ln["variant"], change=-ln["qty"], why="order", ref=o.ref))


def give_back(s: Session, o: Order, user_id: int) -> None:
    """Returns a cancelled order's products to stock, once (the caller's UPDATE turns stock_taken off)."""
    for ln in o.lines:
        if ln.get("variant") and s.get(Variant, ln["variant"]):
            s.execute(update(Variant).where(Variant.id == ln["variant"]).values(stock=Variant.stock + ln["qty"], updated=now()))
            s.add(StockMove(user_id=user_id, variant_id=ln["variant"], change=ln["qty"], why="cancel", ref=o.ref))


@router.post("/orders/{ref}/status")
def step(ref: str, body: StepIn, u: User = Depends(current), s: Session = Depends(session)):
    """Moves an order one step. The step and the old status are checked in one UPDATE, so two taps (or the buyer
    cancelling while the seller confirms) can never both win."""
    o, seen = find(ref, u, s)
    who = acting(o, seen)
    allowed = FLOW.get(o.status, {}).get(body.status)
    if who == "admin" or not allowed or (allowed != "both" and allowed != who):
        raise HTTPException(422, "This order cannot move to that step now.")
    if body.status in ("cancelled", "declined") and not body.reason.strip() and who == "seller":
        raise HTTPException(422, "Please give a reason.")
    if (body.status == "out" and o.method == "pickup" or body.status == "ready" and o.method == "delivery"
            or body.status == "assigned" and o.method != "delivery"):
        raise HTTPException(422, "This order cannot move to that step now.")
    if seen == "seller" and body.status == "confirmed" and (why := not_active(my_stall(u, s))):
        raise HTTPException(403, why)
    if body.status == "assigned" and not body.rider.strip():
        raise HTTPException(422, "Please write the rider's name.")
    stop = body.status in ("cancelled", "declined")
    if stop and o.pay_status == "paid":
        raise HTTPException(422, "This order is paid. Please record the refund before cancelling it." if who == "seller"
                            else "This order is paid. Please ask the seller for a refund first.")
    extra: dict = {}
    keeper = s.get(Seller, o.seller_id).user_id if o.seller_id and s.get(Seller, o.seller_id) else u.id  # stock moves go to the seller
    if body.status == "confirmed":
        extra["invoice_no"] = f"YUM-INV-{next_number(s, 'invoice'):06d}"
        if any(ln.get("variant") for ln in o.lines):
            take_stock(s, o, keeper)
            extra["stock_taken"] = True
    if stop and o.stock_taken:
        give_back(s, o, keeper)
        extra["stock_taken"] = False
    if body.status == "assigned":
        extra["delivery"] = {"partner": body.partner.strip() or "The seller's own rider", "rider": body.rider.strip(),
                             "ref": "DL-" + new_ref()[3:], "eta": activity.stamp(now() + timedelta(minutes=body.minutes)),
                             "simulated": o.test}
    steps = [*o.steps, [body.status, activity.stamp(now()), "admin (demo)" if seen == "admin" else who, body.reason.strip()]]
    # A cancel checks the payment in the same UPDATE, so a payment recorded at the same moment cannot slip past.
    paid = [Order.pay_status != "paid"] if stop else []
    moved = s.execute(update(Order).where(Order.id == o.id, Order.status == o.status, *paid)
                      .values(status=body.status, steps=steps, **extra)).rowcount
    if not moved:
        s.rollback()
        raise HTTPException(409, "This order was just changed. Please look again.")
    if seen == "admin":
        audit(s, u.id, "demo_order_step", o.ref, f"{o.status} to {body.status} (demo order, moved by an admin)")
    s.commit()
    s.refresh(o)
    activity.record(s, u.id, "order_step", ref=o.ref, status=body.status, key=f"step:{o.ref}:{body.status}")
    return {**order_out(o, s, as_seller=seen != "buyer", contact=contact_of(o, seen, u, s)), "as": seen}


class PayIn(BaseModel):
    reference: str = Field(min_length=4, max_length=40, pattern=r"^[A-Za-z0-9\-./ ]+$")


@router.post("/orders/{ref}/pay")
def buyer_paid(ref: str, body: PayIn, u: User = Depends(current), s: Session = Depends(session)):
    """The buyer says they sent the money and gives the transaction reference. The seller still confirms it."""
    o, who = find(ref, u, s)
    if who != "buyer" or o.status in ("cancelled", "declined"):
        raise HTTPException(422, "You cannot pay for this order now.")
    result = PROVIDERS[o.pay_mode].check(o, body.reference) if o.pay_mode in PROVIDERS else "pending"
    extra = {"receipt_no": f"YUM-RCT-{next_number(s, 'receipt'):06d}"} if result == "paid" and not o.receipt_no else {}
    moved = s.execute(update(Order).where(Order.id == o.id, Order.pay_status.in_(("unpaid", "failed")))
                      .values(pay_status="paid" if result == "paid" else "pending", pay_ref=body.reference.strip(), **extra)).rowcount
    if not moved:
        s.rollback()
        raise HTTPException(422, "This payment is already recorded.")
    s.commit()
    s.refresh(o)
    return {**order_out(o, s), "as": who}


class SimIn(BaseModel):
    result: str = Field(pattern="^(paid|failed)$")


@router.post("/orders/{ref}/simulate")
def simulate(ref: str, body: SimIn, u: User = Depends(current), s: Session = Depends(session)):
    """The test-mode payment screen: the buyer chooses what the (pretend) Mobile Money company answers. Only for
    test-mode orders on a test-mode server, so a real order can never become paid this way. No money moves, nothing
    is sent anywhere, and it is labelled "simulated" everywhere; test-mode orders are never revenue."""
    o, who = find(ref, u, s)
    if not (DEV and o.test):
        raise HTTPException(403, "Simulated payments exist only in test mode.")
    if who != "buyer" or o.pay_mode not in PROVIDERS or o.status in ("cancelled", "declined"):
        raise HTTPException(422, "You cannot pay for this order now.")
    paid = body.result == "paid"
    extra = {"receipt_no": f"YUM-RCT-{next_number(s, 'receipt'):06d}"} if paid and not o.receipt_no else {}
    sim = "SIM-" + new_ref()[3:]
    note = f"Simulated {NAMES[o.pay_mode]} payment, ref {sim}. No money moved."
    steps = [*o.steps, ["paid" if paid else "failed", activity.stamp(now()), "simulation", note]]
    moved = s.execute(update(Order).where(Order.id == o.id, Order.pay_status.in_(("unpaid", "pending", "failed")))
                      .values(pay_status=body.result, pay_ref=sim, pay_source="simulated", steps=steps, **extra)).rowcount
    if not moved:
        s.rollback()
        raise HTTPException(422, "This payment is already recorded.")
    audit(s, u.id, f"payment_simulated_{body.result}", o.ref, f"{o.total} RWF, {o.pay_mode}, test mode: no money moved")
    s.commit()
    s.refresh(o)
    activity.record(s, u.id, "order_pay", ref=o.ref, status=body.result, key=f"sim:{o.ref}:{sim}")
    return {**order_out(o, s), "as": who}


class PaidIn(BaseModel):
    status: str = Field(pattern="^(paid|failed|refunded)$")


@router.post("/orders/{ref}/payment")
def record_payment(ref: str, body: PaidIn, u: User = Depends(current), s: Session = Depends(session)):
    """The seller records that the money arrived (or did not). A receipt number is given the first time it is paid.

    The buyer pays the seller directly, so "paid" means "confirmed by the seller", never by a payment company; the
    app and the documents say so. In test mode no money moves and it is never counted as revenue.
    """
    o, seen = find(ref, u, s)
    who = acting(o, seen)
    if who != "seller" or o.status in ("cancelled", "declined") and body.status == "paid":
        raise HTTPException(422, "You cannot record this payment.")
    if seen == "seller" and o.status == "new" and (why := not_active(my_stall(u, s))):  # only orders under way, as in step()
        raise HTTPException(403, why)
    before = {"paid": ("unpaid", "pending", "failed"), "failed": ("unpaid", "pending"), "refunded": ("paid",)}[body.status]
    extra = {"receipt_no": f"YUM-RCT-{next_number(s, 'receipt'):06d}"} if body.status == "paid" and not o.receipt_no else {}
    moved = s.execute(update(Order).where(Order.id == o.id, Order.pay_status.in_(before))
                      .values(pay_status=body.status, **extra, **({"pay_source": ""} if body.status == "paid" else {}))).rowcount
    if not moved:
        s.rollback()
        raise HTTPException(422, "This payment is already recorded.")
    audit(s, u.id, f"payment_{body.status}", o.ref,
          f"{o.total} RWF, {o.pay_mode}, recorded by the seller" + (" (test mode)" if o.test else ""))
    s.commit()
    s.refresh(o)
    activity.record(s, u.id, "order_pay", ref=o.ref, status=body.status, key=f"pay:{o.ref}:{body.status}")
    return {**order_out(o, s, as_seller=True, contact=contact_of(o, seen, u, s)), "as": seen}


class StarsIn(BaseModel):
    stars: int = Field(ge=1, le=5)


@router.post("/orders/{ref}/rate")
def rate_seller(ref: str, body: StarsIn, u: User = Depends(current), s: Session = Depends(session)):
    o, who = find(ref, u, s)
    if who != "buyer" or o.status != "delivered":
        raise HTTPException(422, "You can rate the seller once the order has arrived.")
    o.stars = body.stars
    s.commit()
    return {**order_out(o, s), "as": who}


# ---- Invoices and receipts ------------------------------------------------------------------------------------
NAMES = {"cash_delivery": "Cash on delivery", "cash_pickup": "Cash at pickup", "mtn": "MTN Mobile Money",
         "airtel": "Airtel Money", "bank": "Bank transfer", "delivery": "Delivery by the seller",
         "pickup": "Pickup at the market", "courier": "Courier arranged by the buyer",
         "unpaid": "Unpaid", "pending": "Pending confirmation", "paid": "Paid (confirmed by the seller)", "refunded": "Refunded", "failed": "Failed",
         "simulated": "Paid (simulated in test mode: no money moved)"}


def document(o: Order, s: Session, kind: str) -> bytes:
    x = s.get(Seller, o.seller_id) if o.seller_id else None
    m = s.get(Market, x.market_id) if x else None
    b = s.get(User, o.user_id)
    when = datetime.fromisoformat(next((at for st, at, *_ in o.steps if st == "confirmed"), activity.stamp(o.at)).replace("Z", ""))
    return pdf.invoice({
        "kind": kind, "number": o.invoice_no if kind == "invoice" else o.receipt_no, "order": o.ref,
        "date": f"{when + timedelta(hours=2):%d %b %Y}", "made": datetime.now(activity.KIGALI).replace(tzinfo=None),
        "seller": [o.seller_name, *([f"{m.name} market" + (f", stall {x.stall}" if x.stall else "")] if x else []),
                   *([f"WhatsApp {x.whatsapp}"] if x and x.whatsapp_public else [])],  # the number only by the seller's choice
        "buyer": [b.name or "Buyer" if b else "Buyer", activity.mask(b.phone) if b else "", o.address if o.method != "pickup" else ""],
        "lines": [[line_name(ln), str(ln["qty"]), ln["unit"], f"{ln['rwf']:,}", f"{ln['total']:,}"] for ln in o.lines],
        "subtotal": o.subtotal, "fee": o.fee, "discount": 0, "total": o.total, "method": NAMES[o.method],
        "pay_mode": NAMES[o.pay_mode], "pay_status": NAMES["simulated" if o.pay_status == "paid" and o.pay_source == "simulated" else o.pay_status], "pay_ref": o.pay_ref, "notes": o.notes,
        "test": o.test, "demo": o.demo})


def doc_route(kind: str):
    def get(ref: str, u: User = Depends(current), s: Session = Depends(session)):
        o, who = find(ref, u, s)
        # Both documents show the buyer's name, number and address, so a stall that is not active cannot open them.
        # The buyer and admins still can.
        if who == "seller" and (why := not_active(my_stall(u, s))):
            raise HTTPException(403, f"{why} Invoices and receipts open again once your stall is active.")
        number = o.invoice_no if kind == "invoice" else o.receipt_no
        if not number:
            raise HTTPException(404, "The invoice is made when the seller confirms the order." if kind == "invoice"
                                else "The receipt is made when the seller records the payment.")
        activity.record(s, u.id, "document", ref=o.ref, tag=kind)
        return pdf_response(document(o, s, kind), f"Yumodi_{kind.capitalize()}_{number}.pdf")
    get.__name__ = f"order_{kind}"
    return get


def pdf_response(body: bytes, name: str) -> Response:
    """Same download shape as the activity reports (see reports.pdf_file): no ".pdf" in the address, no attachment header."""
    return Response(body, media_type="application/pdf",
                    headers={**PRIVATE, "X-Report-Filename": name, "Access-Control-Expose-Headers": "X-Report-Filename"})


router.get("/orders/{ref}/invoice")(doc_route("invoice"))
router.get("/orders/{ref}/receipt")(doc_route("receipt"))
