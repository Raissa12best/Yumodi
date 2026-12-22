"""Admin pages for the marketplace and the community: seller checks, markets, reference prices, orders, complaints,
recipe moderation, settings, the audit log, and the Marketplace PDF report. Every route depends on `admin`."""
import csv
import hashlib
import io
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import activity, ai, pdf, sms
from . import prices as price_book
from .activity import KIGALI, Range, date_range, mask, stamp, within
from .config import DEMO_DB
from .db import (Audit, Feedback, Listing, Market, Order, OtpSend, Post, PriceImport, PriceSeen, Product, RefPrice, ReportLog,
                 Seller, Setting, User, Variant, maps_link, now, session)
from .market import (LOW_STOCK, NAMES, OPEN_ORDER, SELLABLE, audit, give_back, line_key, market_out, next_number, order_out,
                     ratings, seller_out, settings, stale, stuck, unit_of)
from .reports import PRIVATE, admin, fill, logged, pdf_file, period_text

router = APIRouter(tags=["admin"])
OUTLIER = 0.4  # a seller price 40% above or below the market's reference price is flagged for a look


def name(food: str) -> str:
    return ai.FOODS.get(food, {"en": [food]})["en"][0].capitalize()


# ---- Overview ----------------------------------------------------------------------------------------------------
def overview(s: Session, r: Range, market_id: int | None = None) -> dict:
    """Marketplace numbers for a date range. The dashboard and the PDF report both use this, so they always agree."""
    q = select(Order).where(*within(Order.at, r))
    if market_id:
        q = q.join(Seller, Seller.id == Order.seller_id).where(Seller.market_id == market_id)
    orders = s.scalars(q).all()
    done = [o for o in orders if o.status == "delivered"]
    # Money counts only orders whose payment the seller confirmed. A refund recorded later turns "paid" into
    # "refunded", so refunded orders drop out of the paid figures and are shown on their own.
    paid = [o for o in orders if o.pay_status == "paid"]
    back = [o for o in orders if o.pay_status == "refunded"]
    status, products, sellers, markets, days = {}, {}, {}, {}, {}
    mk = {x.id: (x, s.get(Market, x.market_id)) for x in s.scalars(select(Seller))}
    for o in orders:
        status[o.status] = status.get(o.status, 0) + 1
        k = str((o.at + timedelta(hours=2)).date())
        days[k] = days.get(k, 0) + 1
    for o in paid:
        x, m = mk.get(o.seller_id, (None, None))
        sellers[o.seller_name] = sellers.get(o.seller_name, 0) + o.total
        if m:
            markets[m.name] = markets.get(m.name, 0) + o.total
        for ln in o.lines:
            products[line_key(ln)] = products.get(line_key(ln), 0) + ln["total"]
    roles = dict(s.execute(select(User.role, func.count()).where(User.role != "deleted").group_by(User.role)).all())
    feedback = dict(s.execute(select(Feedback.status, func.count()).group_by(Feedback.status)).all())
    st = dict(s.execute(select(Seller.status, func.count()).group_by(Seller.status)).all())
    real = [o for o in paid if not o.test]
    return {
        "range": {"period": r.period, "from": r.first and r.first.isoformat(), "to": r.last and r.last.isoformat()},
        "cards": [
            {"key": "orders", "label": "Orders placed", "value": len(orders), "note": "Orders started in the range."},
            {"key": "delivered", "label": "Orders delivered", "value": len(done), "note": "Of those, delivered by now."},
            {"key": "gmv", "label": "Paid value (test mode)", "value": sum(o.total for o in paid if o.test), "unit": "RWF",
             "note": "Test mode: no money moved. Never revenue."},
            {"key": "gmv_real", "label": "Paid value (real)", "value": sum(o.total for o in real), "unit": "RWF",
             "note": "Payments confirmed by the sellers, outside test mode. Refunded and unpaid orders are not included."},
            {"key": "refunded", "label": "Refunded (real)", "value": sum(o.total for o in back if not o.test), "unit": "RWF",
             "note": "Refunds the sellers recorded, outside test mode."},
            {"key": "buyers", "label": "Buyers", "value": len({o.user_id for o in orders}), "note": "Different people who ordered."},
            {"key": "sellers", "label": "Verified sellers", "value": st.get("verified", 0),
             "note": f"Waiting for a check: {st.get('pending', 0)}. Suspended: {st.get('suspended', 0)}."},
            {"key": "open", "label": "Open complaints", "value": feedback.get("new", 0) + feedback.get("review", 0),
             "note": f"New: {feedback.get('new', 0)}. In review: {feedback.get('review', 0)}. Any date."},
            {"key": "people", "label": "Accounts", "value": sum(roles.values()),
             "note": ", ".join(f"{k}: {v}" for k, v in sorted(roles.items()))},
        ],
        "roles": roles, "status": status,
        "days": [{"day": k, "orders": days.get(k, 0)} for k in fill(r, days.keys())],
        "products": [{"key": f, "name": name(f), "rwf": v} for f, v in sorted(products.items(), key=lambda i: -i[1])[:8]],
        "sellers": [{"name": k, "rwf": v} for k, v in sorted(sellers.items(), key=lambda i: -i[1])[:8]],
        "markets": [{"name": k, "rwf": v} for k, v in sorted(markets.items(), key=lambda i: -i[1])],
        "demo": any(o.demo for o in orders) or any(x.demo for x, _ in mk.values()),
    }


def market_filter(market: int | None = Query(None, ge=1)) -> int | None:
    return market


@router.get("/admin/market/summary")
def summary(response: Response, r: Range = Depends(date_range), market: int | None = Depends(market_filter),
            _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    return overview(s, r, market)


# ---- Sellers ------------------------------------------------------------------------------------------------------
@router.get("/admin/sellers")
def sellers(response: Response, status: str | None = Query(None, pattern="^(pending|verified|suspended)$"),
            _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    q = select(Seller, Market, User).join(Market, Market.id == Seller.market_id).join(User, User.id == Seller.user_id)
    rows = s.execute(q.where(Seller.status == status) if status else q).all()
    rate = ratings(s, {x.id for x, *_ in rows})
    count = dict(s.execute(select(Listing.seller_id, func.count()).group_by(Listing.seller_id)).all())
    return [{**seller_out(x, m, rate.get(x.id), private=True), "owner": u.name, "phone": mask(u.phone), "account": u.status,
             "listings": count.get(x.id, 0)} for x, m, u in sorted(rows, key=lambda t: (t[0].status != "pending", t[0].business))]


class StatusIn(BaseModel):
    status: str = Field(pattern="^(pending|verified|suspended)$")
    reason: str = Field("", max_length=200)


@router.post("/admin/sellers/{sid}")
def set_seller(sid: int, body: StatusIn, u: User = Depends(admin), s: Session = Depends(session)):
    x = s.get(Seller, sid)
    if not x:
        raise HTTPException(404, "Seller not found.")
    audit(s, u.id, f"seller_{body.status}", f"seller {x.id}", f"{x.business}: {x.status} to {body.status}. {body.reason}".strip())
    x.status = body.status
    s.commit()
    return seller_out(x, s.get(Market, x.market_id), private=True)


# ---- Markets -------------------------------------------------------------------------------------------------------
class MarketIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    area: str = Field("", max_length=60)
    about: str = Field("", max_length=300)
    hours: str = Field("", max_length=60)
    maps: str = Field("", max_length=300, pattern=r"^(https://[^\s<>\"']*)?$")


@router.post("/admin/markets")
def add_market(body: MarketIn, u: User = Depends(admin), s: Session = Depends(session)):
    if s.scalar(select(Market.id).where(func.lower(Market.name) == body.name.strip().lower())):
        raise HTTPException(422, "This market is already listed.")
    m = Market(**{**body.model_dump(), "maps": body.maps or maps_link(body.name, body.area)})
    s.add(m)
    s.flush()
    audit(s, u.id, "market_added", f"market {m.id}", m.name)
    s.commit()
    return market_out(m)


@router.put("/admin/markets/{mid}")
def edit_market(mid: int, body: MarketIn, u: User = Depends(admin), s: Session = Depends(session)):
    m = s.get(Market, mid)
    if not m:
        raise HTTPException(404, "Market not found.")
    for k, v in body.model_dump().items():
        setattr(m, k, v or (maps_link(body.name, body.area) if k == "maps" else v))
    audit(s, u.id, "market_changed", f"market {m.id}", m.name)
    s.commit()
    return market_out(m)


# ---- Reference prices and outliers ----------------------------------------------------------------------------------
@router.get("/admin/prices")
def prices(response: Response, _: User = Depends(admin), s: Session = Depends(session)):
    """Per food: each market's reference price, the cheapest and dearest seller, and seller prices far from the reference."""
    response.headers.update(PRIVATE)
    days = settings(s)["stale_days"]
    ref = {(r.market_id, r.food): r for r in s.scalars(select(RefPrice))}
    rows = s.execute(select(Listing, Seller).join(Seller, Seller.id == Listing.seller_id).where(Seller.status == "verified")).all()
    foods: dict[str, dict] = {}
    for f in sorted({li.food for li, _ in rows} | {f for _, f in ref}):
        foods[f] = {"food": f, "name": name(f), "unit": unit_of(f), "refs": {}, "low": None, "high": None, "sellers": 0}
    for (mid, f), r in ref.items():
        foods[f]["refs"][mid] = {"rwf": r.rwf, "unit": r.unit, "demo": r.demo, "stale": stale(r.updated, days)}
    outliers = []
    for li, x in rows:
        d = foods[li.food]
        d["sellers"] += 1
        d["low"] = min(d["low"] or li.rwf, li.rwf)
        d["high"] = max(d["high"] or li.rwf, li.rwf)
        r = ref.get((x.market_id, li.food))
        if r and r.unit == li.unit and r.rwf and abs(li.rwf - r.rwf) / r.rwf > OUTLIER:
            outliers.append({"food": li.food, "name": name(li.food), "seller": x.business, "seller_id": x.id, "rwf": li.rwf,
                             "ref": r.rwf, "unit": li.unit, "diff": round(100 * (li.rwf - r.rwf) / r.rwf)})
    return {"foods": list(foods.values()), "outliers": sorted(outliers, key=lambda o: -abs(o["diff"])),
            "markets": [market_out(m) for m in s.scalars(select(Market).order_by(Market.name))],
            "catalog": [{"food": f, "name": name(f), "unit": unit_of(f)} for f in SELLABLE], "stale_days": days}


class RefIn(BaseModel):
    market_id: int
    food: str = Field(max_length=30)
    rwf: int = Field(ge=10, le=500_000)
    unit: str = Field(pattern="^(kg|g|piece|bunch|litre)$")


def set_ref(s: Session, body: RefIn) -> RefPrice:
    if body.food not in ai.FOODS or not s.get(Market, body.market_id):
        raise HTTPException(404, f"Unknown market or food: {body.food}")
    r = s.scalar(select(RefPrice).where(RefPrice.market_id == body.market_id, RefPrice.food == body.food))
    if not r:
        r = RefPrice(market_id=body.market_id, food=body.food, rwf=body.rwf, unit=body.unit)
        s.add(r)
    r.rwf, r.unit, r.updated, r.demo = body.rwf, body.unit, now(), False
    # The reference price is the latest one; the history keeps every price ever entered (see PriceSeen).
    m = s.get(Market, body.market_id)
    s.add(PriceSeen(food=body.food, item=name(body.food), market=m.name, rwf=body.rwf, unit=body.unit, kind="manual",
                    observed=str(activity.today()), source="Entered by a Yumodi admin", verified="verified"))
    return r


@router.put("/admin/prices")
def put_ref(body: RefIn, u: User = Depends(admin), s: Session = Depends(session)):
    set_ref(s, body)
    audit(s, u.id, "reference_price", f"market {body.market_id}", f"{body.food}: {body.rwf} RWF per {body.unit}")
    s.commit()
    return {"ok": True}


class CsvIn(BaseModel):
    csv: str = Field(max_length=200_000)


@router.post("/admin/prices/import")
def import_refs(body: CsvIn, u: User = Depends(admin), s: Session = Depends(session)):
    """Reference prices from a CSV with the columns market,food,rwf,unit (market by name, food by its id or English
    name). All lines are checked first; if any is wrong, nothing is saved and the wrong lines are listed."""
    mk = {m.name.lower(): m.id for m in s.scalars(select(Market))}
    by_name = {w: fid for fid, f in ai.FOODS.items() for w in f["en"]}
    good, bad = [], []
    for n, row in enumerate(csv.DictReader(io.StringIO(body.csv.lstrip("﻿"))), start=2):
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        food = row.get("food", "").lower()
        food = food if food in ai.FOODS else by_name.get(food, "")
        try:
            good.append(RefIn(market_id=mk.get(row.get("market", "").lower(), 0), food=food, rwf=int(row.get("rwf", "")),
                              unit=row.get("unit", "").lower()))
            if not good[-1].market_id or not food:
                raise ValueError
        except ValueError:
            bad.append(n)
    if bad or not good:
        raise HTTPException(422, f"Nothing was saved. Please check line(s) {', '.join(map(str, bad[:20]))}." if bad
                            else "The file has no prices. Use the columns market,food,rwf,unit.")
    for g in good:
        set_ref(s, g)
    audit(s, u.id, "reference_price_csv", "", f"{len(good)} prices imported")
    s.commit()
    return {"saved": len(good)}


# ---- Orders ------------------------------------------------------------------------------------------------------
@router.get("/admin/orders")
def orders(response: Response, r: Range = Depends(date_range), state: str | None = Query(None, alias="state", max_length=10),
           market: int | None = Depends(market_filter), _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    q = select(Order).where(*within(Order.at, r))
    if state:
        q = q.where(Order.status.in_(OPEN_ORDER) if state == "open" else Order.status == state)
    if market:
        q = q.join(Seller, Seller.id == Order.seller_id).where(Seller.market_id == market)
    out = []
    for o in s.scalars(q.order_by(Order.at.desc()).limit(300)):
        out.append(admin_order(o, s))
    return out


def admin_order(o: Order, s: Session) -> dict:
    d = order_out(o, s, as_seller=True)
    d["buyer"]["phone"] = mask(d["buyer"]["phone"])  # an admin list does not need the whole number
    d["stuck"] = stuck(o, s)
    return d


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)
    refunded: bool = False  # for a paid order: the admin confirms the buyer has their money back


@router.post("/admin/orders/{ref}/cancel")
def admin_cancel(ref: str, body: CancelIn, u: User = Depends(admin), s: Session = Depends(session)):
    """Cancels an order the seller can no longer move because their account is suspended (or their stall is gone).
    Only then: otherwise the seller acts on their own orders. A paid order needs the admin to confirm the refund was
    made outside Yumodi; it is recorded as refunded, never as a payment. The order and its steps are kept."""
    o = s.scalar(select(Order).where(Order.ref == ref))
    if not o:
        raise HTTPException(404, "Order not found.")
    if not stuck(o, s):
        raise HTTPException(422, "The seller can still act on this order. Only orders stuck by a suspended account can be cancelled here.")
    paid = o.pay_status == "paid"
    if paid and not body.refunded:
        raise HTTPException(422, "This order is paid. Confirm that the buyer has their money back, then cancel it.")
    steps = [*o.steps, ["cancelled", stamp(now()), "admin", body.reason.strip()]]
    if o.stock_taken:
        give_back(s, o, u.id)
    moved = s.execute(update(Order).where(Order.id == o.id, Order.status == o.status, Order.pay_status == o.pay_status)
                      .values(status="cancelled", steps=steps, stock_taken=False,
                              **({"pay_status": "refunded"} if paid else {}))).rowcount
    if not moved:
        s.rollback()
        raise HTTPException(409, "This order was just changed. Please look again.")
    audit(s, u.id, "order_cancelled_by_admin", o.ref, f"{o.status} to cancelled. {body.reason.strip()}"
          + (" Refund made outside Yumodi, confirmed by the admin." if paid else ""))
    s.commit()
    s.refresh(o)
    activity.record(s, u.id, "order_step", ref=o.ref, status="cancelled", key=f"step:{o.ref}:cancelled")
    return admin_order(o, s)


# ---- Payments on orders ------------------------------------------------------------------------------------------
@router.get("/admin/payments")
def payments(response: Response, r: Range = Depends(date_range), state: str | None = Query(None, pattern="^(unpaid|pending|paid|failed|refunded)$"),
             _: User = Depends(admin), s: Session = Depends(session)):
    """Every order's payment, with totals per payment state. Buyers pay sellers directly, so "paid" and "refunded"
    are what the seller recorded; no payment company has confirmed them. Test-mode money is counted apart."""
    response.headers.update(PRIVATE)
    rows = s.scalars(select(Order).where(*within(Order.at, r)).order_by(Order.at.desc())).all()
    totals: dict[str, dict] = {}
    for o in rows:
        t = totals.setdefault(o.pay_status, {"orders": 0, "rwf": 0, "test_rwf": 0})
        t["orders"] += 1
        t["test_rwf" if o.test else "rwf"] += o.total
    shown = [o for o in rows if not state or o.pay_status == state][:300]
    return {"totals": totals, "checked_by": "seller",
            "rows": [{"ref": o.ref, "at": stamp(o.at), "seller": o.seller_name, "total": o.total, "pay_mode": o.pay_mode,
                      "pay_status": o.pay_status, "pay_ref": o.pay_ref, "receipt": o.receipt_no, "order_status": o.status,
                      "test": o.test, "demo": o.demo} for o in shown]}


# ---- Shop: products, stock, deliveries, demo status --------------------------------------------------------------
DELIVERING = ("confirmed", "preparing", "assigned", "picked", "out")


@router.get("/admin/shop")
def shop_overview(response: Response, _: User = Depends(admin), s: Session = Depends(session)):
    """The catalogue and its orders at a glance. Simulated and test-mode money is shown apart and is never revenue."""
    from .shop import CATEGORIES  # shop imports market, which manage also uses: imported here to keep the order simple
    response.headers.update(PRIVATE)
    rows = s.execute(select(Product, Seller).join(Seller, Seller.id == Product.seller_id)).all()
    vs: dict[int, list] = {}
    for v in s.scalars(select(Variant)):
        vs.setdefault(v.product_id, []).append(v)
    orders = s.scalars(select(Order)).all()
    paid = [o for o in orders if o.pay_status == "paid"]
    low = [(p, x, v) for p, x in rows for v in vs.get(p.id, []) if p.status == "active" and v.stock <= LOW_STOCK]
    st = dict(s.execute(select(Seller.status, func.count()).group_by(Seller.status)).all())
    cards = [
        {"key": "products", "label": "Products on sale", "value": sum(p.status == "active" for p, _ in rows),
         "note": f"{len(rows)} in all, {sum(len(v) for v in vs.values())} variants."},
        {"key": "sellers", "label": "Active sellers", "value": st.get("verified", 0), "note": f"Waiting for a check: {st.get('pending', 0)}."},
        {"key": "orders", "label": "Orders", "value": len(orders), "note": "Every order, any date."},
        {"key": "pending", "label": "Waiting for the seller", "value": sum(o.status == "new" for o in orders), "note": "New orders not confirmed yet."},
        {"key": "done", "label": "Completed", "value": sum(o.status == "delivered" for o in orders), "note": "Delivered or collected."},
        {"key": "deliveries", "label": "Deliveries under way", "value": sum(o.status in DELIVERING and o.method == "delivery" for o in orders),
         "note": "Confirmed delivery orders not delivered yet."},
        {"key": "simulated", "label": "Simulated payments", "value": sum(o.total for o in paid if o.pay_source == "simulated"), "unit": "RWF",
         "note": "Test-mode payment screen. No money moved. Never revenue."},
        {"key": "test", "label": "Paid value (test mode)", "value": sum(o.total for o in paid if o.test), "unit": "RWF",
         "note": "Every test-mode order marked paid, simulated or seller confirmed. Never revenue."},
        {"key": "real", "label": "Paid value (real)", "value": sum(o.total for o in paid if not o.test), "unit": "RWF",
         "note": "Payments sellers confirmed outside test mode."},
        {"key": "low", "label": "Low stock", "value": len(low), "note": f"Variants with {LOW_STOCK} or fewer left."},
    ]
    count: dict[str, int] = {}
    for p, _ in rows:
        count[p.category] = count.get(p.category, 0) + 1
    going = [o for o in orders if o.method == "delivery" and (o.status in DELIVERING or o.delivery)]
    return {
        "cards": cards, "demo": {"database": DEMO_DB, "sellers": sum(x.demo for x in s.scalars(select(Seller))),
                                 "products": sum(p.demo for p, _ in rows), "orders": sum(o.demo for o in orders)},
        "categories": [{"key": k, "name": c[0], "kind": c[3], "count": count.get(k, 0)} for k, c in CATEGORIES.items()],
        "products": [{"id": p.id, "name": p.name, "seller": x.business, "category": CATEGORIES[p.category][0], "status": p.status,
                      "variants": len(vs.get(p.id, [])), "stock": sum(v.stock for v in vs.get(p.id, [])),
                      "low": any(v.stock <= LOW_STOCK for v in vs.get(p.id, [])), "from": min((v.rwf for v in vs.get(p.id, [])), default=0),
                      "to": max((v.rwf for v in vs.get(p.id, [])), default=0), "demo": p.demo}
                     for p, x in sorted(rows, key=lambda r: (r[0].category, r[0].name))],
        "low": [{"product": p.name, "variant": v.label, "seller": x.business, "stock": v.stock} for p, x, v in sorted(low, key=lambda r: r[2].stock)],
        "deliveries": [{"ref": o.ref, "at": stamp(o.at), "seller": o.seller_name, "status": o.status, "district": o.district,
                        "delivery": o.delivery or {}, "test": o.test, "demo": o.demo}
                       for o in sorted(going, key=lambda o: o.at, reverse=True)[:100]],
    }


# ---- Price history: every observation, append-only ----------------------------------------------------------------
KINDS = {k: v for k, v in price_book.KINDS.items() if k != "seller"}  # sellers' prices live in their own price history
ENTERED = ("manual", "reported", "estimate")  # what an admin may add by hand or by CSV
UNIT_PATTERN = "^(" + "|".join(price_book.UNITS) + ")$"


def seen_out(x: PriceSeen) -> dict:
    return {"id": x.id, "food": x.food, "item": x.item, "market": x.market, "rwf": x.rwf, "unit": x.unit,
            "unit_text": price_book.UNITS.get(x.unit, x.unit), "observed": x.observed, "kind": x.kind, "label": KINDS.get(x.kind, x.kind),
            "source": x.source, "url": x.url, "verified": x.verified, "notes": x.notes, "at": stamp(x.at)}


@router.get("/admin/observations")
def observations(response: Response, food: str = Query("", max_length=30),
                 kind: str = Query("", pattern="^(|" + "|".join(KINDS) + ")$"), market: str = Query("", max_length=60),
                 _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    q = select(PriceSeen)
    if food:
        q = q.where(PriceSeen.food == food)
    if kind:
        q = q.where(PriceSeen.kind == kind)
    if market:
        q = q.where(PriceSeen.market == market)
    count = dict(s.execute(select(PriceSeen.kind, func.count()).group_by(PriceSeen.kind)).all())
    return {"counts": {k: count.get(k, 0) for k in KINDS}, "kinds": KINDS, "units": price_book.UNITS,
            "rows": [seen_out(x) for x in s.scalars(q.order_by(PriceSeen.observed.desc(), PriceSeen.id.desc()).limit(300))],
            "imports": [{"source": i.source, "at": stamp(i.at), "read": i.read, "added": i.added, "skipped": i.skipped, "errors": i.errors}
                        for i in s.scalars(select(PriceImport).order_by(PriceImport.at.desc()).limit(10))]}


class SeenIn(BaseModel):
    food: str = Field(max_length=30)
    market: str = Field(min_length=2, max_length=60)
    rwf: int = Field(ge=10, le=5_000_000)
    unit: str = Field(pattern=UNIT_PATTERN)
    observed: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    source: str = Field(min_length=2, max_length=80)
    verified: str = Field("unverified", pattern="^(verified|unverified)$")
    kind: str = Field("manual", pattern="^(manual|reported|estimate)$")
    url: str = Field("", max_length=300, pattern=r"^(https?://[^\s<>\"']*)?$")
    notes: str = Field("", max_length=300)


def checked(body: SeenIn) -> PriceSeen:
    """A new observation from an admin's form or a CSV line, after the checks every source gets."""
    if body.food not in ai.FOODS:
        raise HTTPException(404, f"Unknown food: {body.food}")
    try:
        day = datetime.strptime(body.observed, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(422, "Please give a real date.") from None
    if day > activity.today():
        raise HTTPException(422, "The date cannot be in the future.")
    key = "obs:" + hashlib.sha1("|".join(map(str, (body.food, body.market.strip().lower(), body.unit, body.observed,
                                                    body.source.strip().lower(), body.rwf))).encode()).hexdigest()
    return PriceSeen(food=body.food, item=name(body.food), market=body.market.strip(), rwf=body.rwf, unit=body.unit, observed=body.observed,
                     kind=body.kind, source=body.source.strip(), verified=body.verified, notes=body.notes.strip(), url=body.url, key=key)


@router.post("/admin/observations")
def add_observation(body: SeenIn, u: User = Depends(admin), s: Session = Depends(session)):
    """A price an admin saw or was told, with where, when and from whom. Added to the history; nothing is replaced.
    The same food, market, unit, date, source and price twice is refused as a duplicate."""
    x = checked(body)
    if s.scalar(select(PriceSeen.id).where(PriceSeen.key == x.key)):
        raise HTTPException(422, "This price is already in the history.")
    s.add(x)
    s.flush()
    audit(s, u.id, "price_observed", f"price {x.id}", f"{body.food}: {body.rwf} RWF {price_book.UNITS[body.unit]} at {x.market} on "
          f"{body.observed} ({body.kind}, {body.verified})")
    s.commit()
    return {"id": x.id}


class SeenCsv(BaseModel):
    csv: str = Field(max_length=500_000)


@router.post("/admin/observations/import")
def import_observations(body: SeenCsv, u: User = Depends(admin), s: Session = Depends(session)):
    """Observations from a CSV with the columns food,market,rwf,unit,observed,source and optionally verified,kind,url,
    notes. Every line is checked (food, unit, whole positive price, real date not in the future). If any line is wrong,
    nothing is saved and the wrong lines are listed. Lines already in the history, or twice in the file, are skipped."""
    by_name = {w: fid for fid, f in ai.FOODS.items() for w in f["en"]}
    good, bad = [], []
    for n, row in enumerate(csv.DictReader(io.StringIO(body.csv.lstrip("﻿"))), start=2):
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        f = row.get("food", "").lower()
        try:
            good.append(checked(SeenIn(food=f if f in ai.FOODS else by_name.get(f, f), market=row.get("market", ""), rwf=int(row.get("rwf", "")),
                                       unit=row.get("unit", "").lower(), observed=row.get("observed", ""), source=row.get("source", ""),
                                       verified=row.get("verified", "") or "unverified", kind=row.get("kind", "") or "manual",
                                       url=row.get("url", ""), notes=row.get("notes", ""))))
        except (ValueError, HTTPException):  # pydantic's ValidationError is a ValueError
            bad.append(n)
    if bad or not good:
        raise HTTPException(422, f"Nothing was saved. Please check line(s) {', '.join(map(str, bad[:20]))}." if bad
                            else "The file has no prices. Use the columns food,market,rwf,unit,observed,source.")
    have = set(s.scalars(select(PriceSeen.key).where(PriceSeen.key.in_([g.key for g in good]))))
    run = PriceImport(source="csv", read=len(good), added=0, skipped=0, errors=[])
    for g in good:
        if g.key in have:
            run.skipped += 1
            continue
        have.add(g.key)
        s.add(g)
        run.added += 1
    s.add(run)
    audit(s, u.id, "price_import", "csv", f"read {run.read}, added {run.added}, skipped {run.skipped} duplicates")
    s.commit()
    return {"read": run.read, "added": run.added, "skipped": run.skipped}


@router.get("/admin/observations/coverage")
def coverage(response: Response, _: User = Depends(admin), s: Session = Depends(session)):
    """For every food sellers can list: the price meals are costed at, its kind and age, and whether it is missing
    (no usable price), only historical, or outdated (older than price_book.STALE_DAYS)."""
    response.headers.update(PRIVATE)
    known = price_book.candidates(s, SELLABLE)
    out = []
    for f in SELLABLE:
        b = price_book.best(known.get(f, []))
        state = "missing" if not b else "historical" if b["kind"] == "historical" else "outdated" if b["stale"] else "ok"
        out.append({"food": f, "name": name(f), "state": state, "best": b,
                    "kinds": sorted({p["kind"] for p in known.get(f, [])}, key=price_book.RANK.get)})
    order = {"missing": 0, "historical": 1, "outdated": 2, "ok": 3}
    out.sort(key=lambda x: (order[x["state"]], x["name"]))
    return {"foods": out, "counts": {k: sum(x["state"] == k for x in out) for k in order}, "stale_days": price_book.STALE_DAYS}


@router.post("/admin/observations/reference")
def reference(u: User = Depends(admin), s: Session = Depends(session)):
    """Adds the published prices shipped with Yumodi (data/reference_prices.json) as "Published report" rows."""
    run = price_book.import_reference(s)
    audit(s, u.id, "price_import", "reference", f"read {run.read}, added {run.added}, skipped {run.skipped}")
    s.commit()
    return {"read": run.read, "added": run.added, "skipped": run.skipped}


def import_wfp(s: Session) -> PriceImport:
    """Adds the World Food Programme's monthly retail prices (HDX, CC BY-IGO) from the copy shipped with Yumodi
    (data/prices.json, made offline by ai/download.py) as historical observations. Rows already imported are skipped,
    so running it again adds nothing. It never goes online and never calls the data current."""
    have = set(s.scalars(select(PriceSeen.key).where(PriceSeen.key.like("wfp:%"))))
    mk = {m["id"]: m for m in ai.PRICES["markets"]}
    food_of = {f["price"]: fid for fid, f in ai.FOODS.items() if f.get("price")}
    run = PriceImport(source="wfp_hdx", read=0, added=0, skipped=0, errors=[])
    month = f"{activity.today():%Y-%m}"
    for p in ai.PRICES["prices"]:
        m = mk.get(p["market_id"])
        for observed, rwf in p.get("history", []):
            run.read += 1
            key = f"wfp:{p['market_id']}:{p['food_id']}:{observed}"
            if key in have:
                run.skipped += 1
                continue
            if not m or not isinstance(rwf, (int, float)) or rwf <= 0 or len(observed) != 7 or observed > month:
                run.skipped += 1
                if len(run.errors) < 20:
                    run.errors.append(f"{p['food']} {observed}: not a valid price, market or month")
                continue
            s.add(PriceSeen(food=food_of.get(p["food"], ""), item=p["food"][:80], market=f"{m['name']} ({m['district']})", rwf=round(rwf),
                            unit=p["unit"].lower()[:16], observed=observed, kind="historical", source=ai.PRICES["source"][:80],
                            verified="verified", key=key))
            have.add(key)
            run.added += 1
    s.add(run)
    return run


@router.post("/admin/observations/wfp")
def wfp(u: User = Depends(admin), s: Session = Depends(session)):
    run = import_wfp(s)
    audit(s, u.id, "price_import", "wfp_hdx", f"read {run.read}, added {run.added}, skipped {run.skipped}")
    s.commit()
    return {"read": run.read, "added": run.added, "skipped": run.skipped, "errors": run.errors}


# ---- Customers ----------------------------------------------------------------------------------------------------
@router.get("/admin/customers")
def customers(response: Response, q: str = Query("", max_length=40), status: str | None = Query(None, pattern="^(active|suspended)$"),
              _: User = Depends(admin), s: Session = Depends(session)):
    """Accounts, newest first, with masked numbers. Never codes or tokens."""
    response.headers.update(PRIVATE)
    query = select(User).where(User.role != "deleted")
    if (who := activity.people(q)) is not None:
        query = query.where(User.id.in_(who))
    if status:
        query = query.where(User.status == status)
    return [{"id": x.id, "name": x.name, "phone": mask(x.phone), "role": x.role, "status": x.status, "joined": stamp(x.created)}
            for x in s.scalars(query.order_by(User.created.desc()).limit(300))]


class AccountIn(BaseModel):
    status: str = Field(pattern="^(active|suspended)$")
    reason: str = Field(min_length=3, max_length=200)


@router.post("/admin/customers/{uid}")
def set_customer(uid: int, body: AccountIn, u: User = Depends(admin), s: Session = Depends(session)):
    """Suspends or reactivates an account, with a reason kept in the audit log. Admins are managed with grant.py."""
    x = s.get(User, uid)
    if not x or x.role == "deleted":
        raise HTTPException(404, "Account not found.")
    if x.role == "admin":
        raise HTTPException(422, "Admin accounts cannot be suspended here. Use grant.py to remove the admin role first.")
    moved = s.execute(update(User).where(User.id == uid, User.status != body.status).values(status=body.status)).rowcount
    if not moved:
        s.rollback()
        raise HTTPException(422, f"This account is already {body.status}.")
    audit(s, u.id, f"account_{body.status}", f"user {uid}", body.reason.strip())
    s.commit()
    return {"id": x.id, "status": body.status}


# ---- Complaints and feedback ------------------------------------------------------------------------------------------
@router.get("/admin/feedback")
def inbox(response: Response, status: str | None = Query(None, pattern="^(new|review|resolved)$"),
          category: str | None = Query(None, max_length=12), q: str = Query("", max_length=40),
          _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    query = select(Feedback, User).join(User, User.id == Feedback.user_id)
    if status:
        query = query.where(Feedback.status == status)
    if category:
        query = query.where(Feedback.category == category)
    if q.strip():
        query = query.where(Feedback.message.icontains(q.strip(), autoescape=True) | Feedback.order_ref.icontains(q.strip(), autoescape=True))
    rows = s.execute(query.order_by(Feedback.at.desc()).limit(300)).all()
    counts = dict(s.execute(select(Feedback.status, func.count()).group_by(Feedback.status)).all())
    return {"counts": {k: counts.get(k, 0) for k in ("new", "review", "resolved")},
            "rows": [{"id": f.id, "at": stamp(f.at), "user": u.name or "No name", "phone": mask(u.phone), "role": f.role,
                      "category": f.category, "message": f.message, "order_ref": f.order_ref, "status": f.status,
                      "priority": f.priority, "note": f.note, "demo": f.demo} for f, u in rows]}


class FeedbackEdit(BaseModel):
    status: str = Field(pattern="^(new|review|resolved)$")
    priority: str = Field(pattern="^(low|normal|high)$")
    note: str = Field("", max_length=1000)


@router.patch("/admin/feedback/{fid}")
def edit_feedback(fid: int, body: FeedbackEdit, u: User = Depends(admin), s: Session = Depends(session)):
    f = s.get(Feedback, fid)
    if not f:
        raise HTTPException(404, "Message not found.")
    if f.status != body.status:
        audit(s, u.id, "complaint_status", f"feedback {f.id}", f"{f.status} to {body.status}")
    f.status, f.priority, f.note = body.status, body.priority, body.note.strip()
    s.commit()
    return {"ok": True}


# ---- Recipes posted by cooks ---------------------------------------------------------------------------------------------
@router.get("/admin/posts")
def all_posts(response: Response, _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    rows = s.execute(select(Post, User).join(User, User.id == Post.user_id).order_by(Post.at.desc()).limit(300)).all()
    return [{"id": p.id, "title": p.title, "cook": u.name or "No name", "status": p.status, "views": p.views,
             "at": stamp(p.at), "demo": p.demo} for p, u in rows]


class PostStatus(BaseModel):
    status: str = Field(pattern="^(published|removed)$")
    reason: str = Field("", max_length=200)


@router.post("/admin/posts/{pid}")
def moderate(pid: int, body: PostStatus, u: User = Depends(admin), s: Session = Depends(session)):
    p = s.get(Post, pid)
    if not p:
        raise HTTPException(404, "Recipe not found.")
    audit(s, u.id, "content_removed" if body.status == "removed" else "content_restored", f"post {p.id}",
          f"{p.title}. {body.reason}".strip())
    p.status = body.status
    s.commit()
    return {"ok": True}


# ---- Settings, audit log, report history --------------------------------------------------------------------------------
class Signer(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=1, max_length=80)


class SettingsIn(BaseModel):
    org: str = Field(min_length=2, max_length=80)
    stale_days: int = Field(ge=1, le=60)
    signers: list[Signer] = Field(min_length=1, max_length=3)
    report_lang: str = Field("en", pattern="^(en)$")  # reports are in English for now


@router.get("/admin/otp")
def otp_status(response: Response, _: User = Depends(admin), s: Session = Depends(session)):
    """How login codes are delivered, and how many were asked for in the last 24 hours. Never a key, a number or a
    code: otp_sends keeps only a hash of each number."""
    response.headers.update(PRIVATE)
    since = now() - timedelta(hours=24)
    count = dict(s.execute(select(OtpSend.ok, func.count()).where(OtpSend.at >= since).group_by(OtpSend.ok)).all())
    return {**sms.status(), "sent_24h": count.get(True, 0), "failed_24h": count.get(False, 0)}


@router.get("/admin/settings")
def get_settings(_: User = Depends(admin), s: Session = Depends(session)):
    return {**settings(s), "logos": pdf.logos()}


@router.put("/admin/settings")
def put_settings(body: SettingsIn, u: User = Depends(admin), s: Session = Depends(session)):
    s.merge(Setting(key="main", value=body.model_dump()))
    audit(s, u.id, "settings_changed", "", ", ".join(f"{x.name} ({x.title})" for x in body.signers))
    s.commit()
    return get_settings(u, s)


@router.get("/admin/audit")
def audit_log(response: Response, r: Range = Depends(date_range), _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    rows = s.execute(select(Audit, User).join(User, User.id == Audit.user_id).where(*within(Audit.at, r))
                     .order_by(Audit.at.desc()).limit(500)).all()
    return [{"at": stamp(a.at), "who": u.name or mask(u.phone), "role": u.role, "action": a.action, "target": a.target,
             "detail": a.detail} for a, u in rows]


@router.get("/admin/report-history")
def report_history(response: Response, _: User = Depends(admin), s: Session = Depends(session)):
    """Admin reports only: a person's own reports ("personal") are theirs alone (GET /me/report-history)."""
    response.headers.update(PRIVATE)
    rows = s.execute(select(ReportLog, User).join(User, User.id == ReportLog.user_id).where(ReportLog.kind != "personal")
                     .order_by(ReportLog.at.desc(), ReportLog.id.desc()).limit(100)).all()
    return [{"at": stamp(x.at), "who": u.name or mask(u.phone), "kind": x.kind, "ref": x.ref, "filters": x.filters,
             "format": x.fmt, "records": x.records, "status": x.status} for x, u in rows]


# ---- The Marketplace report (PDF) ------------------------------------------------------------------------------------
@router.get("/admin/market/report")
def market_report(r: Range = Depends(date_range), market: int | None = Depends(market_filter), u: User = Depends(admin),
                  s: Session = Depends(session)):
    made = datetime.now(KIGALI).replace(tzinfo=None)
    ref = f"YUM-RPT-{made:%Y}-{next_number(s, 'report'):05d}"
    o = overview(s, r, market)
    m = s.get(Market, market) if market else None
    q = select(Order).where(*within(Order.at, r))
    if market:
        q = q.join(Seller, Seller.id == Order.seller_id).where(Seller.market_id == market)
    rows = s.scalars(q.order_by(Order.at)).all()
    if len(rows) > 3000:
        raise HTTPException(413, "This report has more than 3,000 orders. Please choose a shorter period.")
    cfg = settings(s)
    count = lambda st: o["status"].get(st, 0)  # noqa: E731
    cards = {c["key"]: c for c in o["cards"]}
    best = o["products"][0]["name"] if o["products"] else None
    summary_lines = [
        f"{len(rows):,} orders were placed in this period, and {count('delivered'):,} of them have been delivered.",
        f"{count('cancelled') + count('declined'):,} orders were cancelled or declined; {sum(count(x) for x in OPEN_ORDER):,} are still open.",
        f"The best-selling food by paid value was {best}." if best else "No payment was confirmed in this period.",
        f"{cards['sellers']['value']:,} sellers are verified. {cards['open']['value']:,} complaints are still open.",
    ]
    data = {
        "ref": ref, "made": made, "period": period_text(r), "org": cfg["org"], "signers": cfg["signers"],
        "scope": f"{m.name} market" if m else "All markets", "summary": summary_lines,
        "cards": [(c["label"], f"{c['value']:,}" + (" RWF" if c.get("unit") else ""), c["note"]) for c in o["cards"]],
        "days": [(d["day"], d["orders"]) for d in o["days"]],
        "status": [(activity.STEPS.get(k, k), v) for k, v in sorted(o["status"].items(), key=lambda i: -i[1])],
        "markets": [(x["name"], x["rwf"]) for x in o["markets"]], "products": [(x["name"], x["rwf"]) for x in o["products"]],
        "sellers": [(x["name"], x["rwf"]) for x in o["sellers"]],
        "rows": [[f"{o.at + timedelta(hours=2):%d %b %Y}", o.ref, o.seller_name, activity.STEPS.get(o.status, o.status),
                  NAMES[o.pay_mode], NAMES[o.pay_status], f"{o.total:,}"] for o in rows],
        "notes": [("Sales values add up orders whose payment the seller confirmed; unpaid and refunded orders are not "
                   "included. Yumodi does not handle the money: buyers pay sellers directly. Orders made in test mode moved "
                   "no money and are never revenue."),
                  "Seller prices are set by the sellers themselves. Reference prices are entered by Yumodi admins.",
                  "Buyers' phone numbers are not shown in this report."]
                 + (["This database holds demo data made by the demo script (sellers, orders and prices marked Demo). "
                     "It is not real trading."] if o["demo"] else []),
    }
    try:
        out = pdf_file(pdf.marketplace, data, f"Yumodi_Marketplace_Report_{made:%Y-%m-%d}.pdf")
    except HTTPException:
        s.rollback()
        raise
    logged(s, u, "marketplace", ref, {"period": r.period, "from": str(r.first or ""), "to": str(r.last or ""),
                                      "market": m.name if m else "All"}, "pdf", len(rows))
    return out
