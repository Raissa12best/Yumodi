"""Admin reports made from one filtered list of records: marketplace orders, payments and revenue, customers, sellers,
products and stock, recipes, questions to Yumodi, and account security.

For each report, `matching()` reads every record that meets all the chosen filters together. The Reports page (its
count, summary and pages), the PDF and the CSV are all made from that one list, so they can never disagree, and no
export is ever cut to one page. Filters are checked here: an unknown filter, an unknown value or a filter the report
does not have is refused (422), never quietly dropped.

Platform activity keeps its own page and routes (reports.py). There is no "platform performance" report: response
times and errors are not recorded, so such a report could only be made up.
"""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from . import ai, pdf
from .activity import KIGALI, LANGS, PERIODS, STEPS, TOPICS, Range, mask, people, span, within
from .config import DEMO_DB
from .db import Audit, Event, Mark, Market, Order, Payment, Product, Seller, StockMove, User, Variant, session
from .market import DISTRICTS, NAMES, OPEN_ORDER, settings
from .reports import (CSV_LIMIT, PDF_LIMIT, PRIVATE, admin, cell, csv_file, csv_time, local, logged, pdf_file, period_text,
                      reference, too_many)
from .shop import CATEGORIES

router = APIRouter(tags=["admin reports"])
LIMIT = 20_000  # records one report may gather; more is refused with a message, never cut short


@dataclass
class Filter:
    label: str
    options: Callable[[Session], dict[str, str]] | dict[str, str] | None = None  # None: free text, at most 40 letters
    note: str = ""


@dataclass
class Col:
    head: str
    get: Callable[[dict], object]
    width: float = 1  # share of the PDF page width
    kind: str = "text"  # text, int, signed, rwf, time
    pdf: bool = True  # False: in the CSV and on the page, left out of the narrower PDF table


@dataclass
class Kind:
    key: str
    title: str
    about: str
    code: str  # in the report number: YMD-<code>-...
    filters: dict[str, Filter]
    sorts: dict[str, tuple[str, Callable[[dict], object], bool]]  # key: (words, sort key, newest/biggest first)
    cols: list[Col]
    rows: Callable[[Session, "Ask"], list[dict]]
    summary: Callable[[list[dict]], list[dict]]
    notes: list[str]


@dataclass
class Ask:
    r: Range
    f: dict[str, str]  # the filters that were set, already checked
    sort: str
    words: list[tuple[str, str]]  # the same filters as people read them


def S(label: str, value: int, note: str, rwf: bool = False) -> dict:  # noqa: N802 - one summary measure
    return {"label": label, "value": int(value or 0), "unit": "RWF" if rwf else None, "note": note}


def sellers(s: Session) -> dict[str, str]:
    return {str(i): b for i, b in s.execute(select(Seller.id, Seller.business).order_by(Seller.business))}


def markets(s: Session) -> dict[str, str]:
    return {str(i): n for i, n in s.execute(select(Market.id, Market.name).order_by(Market.name))}


NEWEST = {"new": ("newest first", lambda x: (x["at"], x["id"]), True), "old": ("oldest first", lambda x: (x["at"], x["id"]), False)}
REAL = {"real": "Real", "test": "Test mode"}
ROLES = {"user": "Person", "cook": "Cook", "seller": "Seller", "admin": "Admin"}
PAY = {"waiting": "Waiting", "unpaid": "Unpaid", "pending": "Pending confirmation", "paid": "Paid", "failed": "Failed",
       "refunded": "Refunded"}
ORDER_STATES = {"open": "Open (any step before delivery)", **{k: STEPS[k] for k in ("new", "confirmed", "preparing",
                "assigned", "picked", "out", "ready", "delivered", "cancelled", "declined")}}
COMMON_NOTES = ["Times are in Rwanda time (Africa/Kigali, UTC+2): a day runs from midnight to midnight in Kigali.",
                "Phone numbers are partly hidden. Names are shown as people entered them.",
                "This report shows the records as they were when it was generated. Generate a new one for later changes."]


def has(text: str, *cols):
    return or_(*(c.icontains(text, autoescape=True) for c in cols))


def real_paid(col_status, col_test):
    return and_(col_status == "paid", col_test.is_(False))


# ---- Marketplace orders ------------------------------------------------------------------------------------------
def order_rows(s: Session, a: Ask) -> list[dict]:
    f = a.f
    q = select(Order, User.name, User.phone).join(User, User.id == Order.user_id).where(*within(Order.at, a.r))
    if "seller" in f:
        q = q.where(Order.seller_id == int(f["seller"]))
    if "market" in f:
        q = q.where(Order.seller_id.in_(select(Seller.id).where(Seller.market_id == int(f["market"]))))
    if "status" in f:
        q = q.where(Order.status.in_(OPEN_ORDER) if f["status"] == "open" else Order.status == f["status"])
    if "pay" in f:
        q = q.where(Order.pay_status == f["pay"])
    if "mode" in f:
        q = q.where(Order.test.is_(f["mode"] == "test"))
    if "district" in f:
        q = q.where(Order.district == f["district"])
    if "customer" in f:
        q = q.where(Order.user_id.in_(people(f["customer"])))
    if "q" in f:
        q = q.where(has(f["q"], Order.ref, Order.seller_name))
    return [{"id": o.id, "at": o.at, "ref": o.ref, "uid": o.user_id, "buyer": name or "No name", "phone": mask(phone),
             "seller": o.seller_name, "district": o.district, "items": len(o.lines), "state": o.status,
             "status": STEPS.get(o.status, o.status), "method": NAMES.get(o.pay_mode, o.pay_mode), "pay_key": o.pay_status,
             "pay": "Paid (simulated)" if o.pay_source == "simulated" else NAMES.get(o.pay_status, o.pay_status),
             "test": o.test, "mode": ("Test mode" if o.test else "Real") + (", Demo" if o.demo else ""), "amount": o.total}
            for o, name, phone in s.execute(q.limit(LIMIT + 1))]


def order_sum(rows: list[dict]) -> list[dict]:
    real = [x for x in rows if not x["test"]]
    return [S("Matching orders", len(rows), "Orders placed in the period that match every filter."),
            S("Delivered", sum(x["state"] == "delivered" for x in rows), "Of those, delivered by now."),
            S("Still open", sum(x["state"] in OPEN_ORDER for x in rows), "New, confirmed, being prepared or on the way."),
            S("Cancelled or declined", sum(x["state"] in ("cancelled", "declined") for x in rows), "Stopped by the buyer, the seller or an admin."),
            S("Paid value, real", sum(x["amount"] for x in real if x["pay_key"] == "paid"), "Orders whose payment the seller "
              "confirmed, outside test mode. Refunded and unpaid orders are not included.", True),
            S("Refunded, real", sum(x["amount"] for x in real if x["pay_key"] == "refunded"), "Refunds the sellers recorded, "
              "outside test mode.", True),
            S("Test mode and simulated", sum(x["amount"] for x in rows if x["test"] and x["pay_key"] == "paid"),
              "Paid orders made in test mode, simulated payments included. No money moved: never revenue.", True),
            S("Buyers", len({x["uid"] for x in rows}), "Different people among these orders.")]


# ---- Payments, refunds and revenue -------------------------------------------------------------------------------
def classify(source: str, status: str, test: bool, simulated: bool = False) -> tuple[str, str]:
    """How a payment was confirmed and what it counts as. Test-mode and simulated money is never counted; an order's
    "paid" is the seller's own confirmation (buyers pay sellers directly), never a payment company's."""
    if test:
        return ("Simulated in test mode" if simulated else "Test mode, no money moved"), "Not counted"
    if status == "paid":
        return ("Approved payment", "Yumodi revenue") if source == "credits" else ("Confirmed by the seller", "Seller sales")
    return {"refunded": ("Refunded", "Refund"), "failed": ("Failed", "Not counted")}.get(status, ("Not paid", "Not counted"))


def pay_rows(s: Session, a: Ask) -> list[dict]:
    f, out = a.f, []
    who = people(f["customer"]) if "customer" in f else None
    if f.get("source", "credits") == "credits" and "seller" not in f and f.get("pay") not in ("unpaid", "pending"):
        q = select(Payment, User.name, User.phone).join(User, User.id == Payment.user_id).where(*within(Payment.at, a.r))
        if "pay" in f:
            q = q.where(Payment.status == f["pay"])
        if "mode" in f:
            q = q.where(Payment.test.is_(f["mode"] == "test"))
        if who is not None:
            q = q.where(Payment.user_id.in_(who))
        if "q" in f:
            q = q.where(has(f["q"], Payment.id))
        for p, name, phone in s.execute(q.limit(LIMIT + 1)):
            how, counts = classify("credits", p.status, p.test)
            out.append({"id": 0, "at": p.at, "source": "Credits and passes", "ref": p.id, "uid": p.user_id, "person": name or "No name",
                        "phone": mask(phone), "seller": "Yumodi", "amount": p.rwf, "key": p.status, "status": PAY.get(p.status, p.status),
                        "how": how, "counts": counts, "test": p.test, "mode": "Test mode" if p.test else "Real"})
    if f.get("source", "orders") == "orders" and f.get("pay") != "waiting":
        q = select(Order, User.name, User.phone).join(User, User.id == Order.user_id).where(*within(Order.at, a.r))
        if "pay" in f:
            q = q.where(Order.pay_status == f["pay"])
        if "mode" in f:
            q = q.where(Order.test.is_(f["mode"] == "test"))
        if "seller" in f:
            q = q.where(Order.seller_id == int(f["seller"]))
        if who is not None:
            q = q.where(Order.user_id.in_(who))
        if "q" in f:
            q = q.where(has(f["q"], Order.ref, Order.pay_ref, Order.receipt_no))
        for o, name, phone in s.execute(q.limit(LIMIT + 1)):
            how, counts = classify("orders", o.pay_status, o.test, o.pay_source == "simulated")
            out.append({"id": o.id, "at": o.at, "source": "Marketplace order", "ref": o.ref, "uid": o.user_id, "person": name or "No name",
                        "phone": mask(phone), "seller": o.seller_name, "amount": o.total, "key": o.pay_status,
                        "status": PAY.get(o.pay_status, o.pay_status), "how": how, "counts": counts, "test": o.test,
                        "mode": ("Test mode" if o.test else "Real") + (", Demo" if o.demo else "")})
    return out


def pay_sum(rows: list[dict]) -> list[dict]:
    total = lambda counts: sum(x["amount"] for x in rows if x["counts"] == counts)  # noqa: E731
    revenue, sales, back = total("Yumodi revenue"), total("Seller sales"), total("Refund")
    return [S("Matching payments", len(rows), "Credit purchases and order payments that match every filter."),
            S("Yumodi revenue", revenue, "Approved real payments for credits and weekly passes. Only these are Yumodi's "
              "income.", True),
            S("Seller sales confirmed", sales, "Real orders whose payment the seller confirmed (after refunds). Buyers pay "
              "sellers directly: this is the sellers' money, not checked by any payment company.", True),
            S("Refunds", back, "Real payments that were refunded.", True),
            S("Gross successful, real", revenue + sales + back, "Revenue, seller sales and refunds: every real payment "
              "that succeeded, before refunds.", True),
            S("Net after refunds", revenue + sales, "Gross successful minus refunds.", True),
            S("Test mode and simulated", sum(x["amount"] for x in rows if x["test"] and x["key"] == "paid"),
              "Approved in test mode or simulated. No money moved: never counted.", True),
            S("Failed", sum(x["key"] == "failed" for x in rows), "Payments that failed. Never counted."),
            S("Not paid yet", sum(x["key"] in ("waiting", "unpaid", "pending") for x in rows),
              "Waiting, unpaid or pending confirmation. Opening a payment page never counts as paying.")]


# ---- Customers -----------------------------------------------------------------------------------------------------
def customer_rows(s: Session, a: Ask) -> list[dict]:
    f = a.f
    q = select(User).where(User.role != "deleted")
    if "q" in f:
        q = q.where(User.id.in_(people(f["q"])))
    if "role" in f:
        q = q.where(User.role == f["role"])
    if "status" in f:
        q = q.where(User.status == f["status"])
    if f.get("type") == "new":
        q = q.where(*within(User.created, a.r))
    seen = {u: (n, last) for u, n, last in s.execute(select(Event.user_id, func.count(), func.max(Event.at))
                                                      .where(*within(Event.at, a.r)).group_by(Event.user_id))}
    bought = {u: (n, paid) for u, n, paid in s.execute(
        select(Order.user_id, func.count(), func.sum(case((real_paid(Order.pay_status, Order.test), Order.total), else_=0)))
        .where(*within(Order.at, a.r)).group_by(Order.user_id))}
    out = []
    for x in s.scalars(q):
        n, last = seen.get(x.id, (0, None))
        if (f.get("type") == "active" and not n) or (f.get("type") == "quiet" and n):
            continue
        orders, paid = bought.get(x.id, (0, 0))
        new = (a.r.start is None or x.created >= a.r.start) and (a.r.end is None or x.created < a.r.end)
        out.append({"id": x.id, "at": x.created, "name": x.name or "No name", "phone": mask(x.phone), "role": ROLES.get(x.role, x.role),
                    "state": x.status, "status": x.status.capitalize(), "new": new, "events": n, "last": last,
                    "orders": orders, "paid": int(paid or 0)})
    return out


def customer_sum(rows: list[dict]) -> list[dict]:
    return [S("Accounts", len(rows), "Accounts that match every filter. The deleted-accounts placeholder is never counted."),
            S("New in the period", sum(x["new"] for x in rows), "Of those, accounts created in the period."),
            S("Active in the period", sum(x["events"] > 0 for x in rows), "With at least one recorded activity in the period."),
            S("Suspended", sum(x["state"] == "suspended" for x in rows), "Accounts suspended by an admin."),
            S("Orders placed", sum(x["orders"] for x in rows), "Marketplace orders they placed in the period."),
            S("Paid order value, real", sum(x["paid"] for x in rows), "Their orders in the period whose payment the seller "
              "confirmed, outside test mode.", True)]


# ---- Sellers -------------------------------------------------------------------------------------------------------
def seller_rows(s: Session, a: Ask) -> list[dict]:
    f = a.f
    q = select(Seller, Market.name).join(Market, Market.id == Seller.market_id)
    if "q" in f:
        q = q.where(has(f["q"], Seller.business, Seller.stall))
    if "status" in f:
        q = q.where(Seller.status == f["status"])
    if "market" in f:
        q = q.where(Seller.market_id == int(f["market"]))
    if "district" in f:
        q = q.where(Seller.district == f["district"])
    sold = {k: v for k, *v in s.execute(
        select(Order.seller_id, func.count(), func.sum(case((Order.status == "delivered", 1), else_=0)),
               func.sum(case((real_paid(Order.pay_status, Order.test), Order.total), else_=0)),
               func.sum(case((and_(Order.pay_status == "paid", Order.test.is_(True)), Order.total), else_=0)))
        .where(*within(Order.at, a.r)).group_by(Order.seller_id))}
    goods = dict(s.execute(select(Product.seller_id, func.count()).where(Product.status == "active").group_by(Product.seller_id)).all())
    out = []
    for x, market in s.execute(q):
        n, done, paid, test = sold.get(x.id, (0, 0, 0, 0))
        out.append({"id": x.id, "at": x.created, "name": x.business + (" (Demo)" if x.demo else ""), "market": market,
                    "district": x.district, "state": x.status, "status": STALLS[x.status], "products": goods.get(x.id, 0),
                    "orders": n, "delivered": int(done or 0), "paid": int(paid or 0), "test": int(test or 0)})
    return out


STALLS = {"pending": "Waiting for a check", "verified": "Verified", "suspended": "Suspended"}


def seller_sum(rows: list[dict]) -> list[dict]:
    return [S("Sellers", len(rows), "Stalls that match every filter."),
            S("Verified", sum(x["state"] == "verified" for x in rows), "Checked by an admin and shown to buyers."),
            S("Waiting for a check", sum(x["state"] == "pending" for x in rows), "Hidden from buyers until an admin checks them."),
            S("Suspended", sum(x["state"] == "suspended" for x in rows), "Stalls an admin suspended."),
            S("Orders in the period", sum(x["orders"] for x in rows), "Orders these stalls received in the period."),
            S("Paid value, real", sum(x["paid"] for x in rows), "Orders whose payment the seller confirmed, outside test "
              "mode. Test-mode value is listed apart and never counted.", True)]


# ---- Products and stock --------------------------------------------------------------------------------------------
WHY = {"seller": "Set by the seller", "order": "Taken by an order", "cancel": "Given back (order stopped)"}


def stock_rows(s: Session, a: Ask) -> list[dict]:
    f = a.f
    q = (select(StockMove, Variant.label, Variant.stock, Product.id, Product.name, Product.category, Product.demo, Seller.business)
         .join(Variant, Variant.id == StockMove.variant_id).join(Product, Product.id == Variant.product_id)
         .join(Seller, Seller.id == Product.seller_id).where(*within(StockMove.at, a.r)))
    if "seller" in f:
        q = q.where(Product.seller_id == int(f["seller"]))
    if "category" in f:
        q = q.where(Product.category == f["category"])
    if "type" in f:
        q = q.where(StockMove.why == f["type"])
    if "q" in f:
        q = q.where(has(f["q"], Product.name, StockMove.ref))
    return [{"id": m.id, "at": m.at, "pid": pid, "product": name + (" (Demo)" if demo else ""), "variant": label, "seller": seller,
             "category": CATEGORIES.get(cat, (cat,))[0], "change": m.change, "why": m.why, "reason": WHY.get(m.why, m.why),
             "ref": m.ref, "stock": stock}
            for m, label, stock, pid, name, cat, demo, seller in s.execute(q.limit(LIMIT + 1))]


def stock_sum(rows: list[dict]) -> list[dict]:
    moved = lambda why: sum(x["change"] for x in rows if x["why"] == why)  # noqa: E731
    return [S("Stock changes", len(rows), "Every recorded change that matches the filters."),
            S("Units taken by orders", -moved("order"), "Taken when a seller confirmed an order."),
            S("Units given back", moved("cancel"), "Returned when a confirmed order was cancelled or declined."),
            S("Net change by sellers", moved("seller"), "Stock the sellers set themselves, added minus removed."),
            S("Products", len({x["pid"] for x in rows}), "Different products among these changes.")]


# ---- Recipes -------------------------------------------------------------------------------------------------------
def best_mood(rid: str) -> str:
    m = ai.SCORES.get(rid, {}).get("moods")
    return max(m, key=m.get) if m else ""


def recipe_rows(s: Session, a: Ask) -> list[dict]:
    f, got = a.f, {}
    marks = s.execute(select(Mark.kind, Mark.item, func.count(), func.avg(Mark.value))
                      .where(Mark.kind.in_(("unlock", "save", "stars")), *within(Mark.at, a.r)).group_by(Mark.kind, Mark.item))
    for kind, rid, n, avg in marks:
        if rid in ai.RECIPES:
            got.setdefault(rid, {})[kind] = (n, avg)
    out = []
    for n, (rid, k) in enumerate(sorted(got.items())):
        name, mood = ai.RECIPES[rid]["name"], best_mood(rid)
        if ("q" in f and f["q"].lower() not in name.lower()) or ("mood" in f and mood != f["mood"]):
            continue
        rated, avg = k.get("stars", (0, None))
        out.append({"id": n, "name": name, "mood": pdf.MOODS.get(mood, ""), "unlocks": k.get("unlock", (0,))[0],
                    "saves": k.get("save", (0,))[0], "ratings": rated, "stars": f"{avg:.1f}" if rated else ""})
    return out


def recipe_sum(rows: list[dict]) -> list[dict]:
    return [S("Recipes", len(rows), "Recipes with at least one unlock, save or rating in the period."),
            S("Unlocks", sum(x["unlocks"] for x in rows), "Guided recipes opened, with credits or a weekly pass."),
            S("Saves", sum(x["saves"] for x in rows), "Recipes saved in the period and still saved now."),
            S("Ratings", sum(x["ratings"] for x in rows), "Star ratings given in the period, as they are now.")]


# ---- Questions to Yumodi (the chat model) --------------------------------------------------------------------------
def chat_rows(s: Session, a: Ask) -> list[dict]:
    f = a.f
    q = select(Event, User.name, User.phone).join(User, User.id == Event.user_id).where(Event.kind == "chat", *within(Event.at, a.r))
    if "lang" in f:
        q = q.where(Event.tag == f["lang"])
    if "type" in f:
        q = q.where(or_(Event.ref.is_(None), Event.ref.not_in(TOPICS)) if f["type"] == "other" else Event.ref == f["type"])
    if "q" in f:
        q = q.where(Event.user_id.in_(people(f["q"])))
    return [{"id": e.id, "at": e.at, "uid": e.user_id, "person": name or "No name", "phone": mask(phone),
             "lang": e.tag, "language": LANGS.get(e.tag, e.tag or "Unknown"), "topic": TOPICS.get(e.ref, "something else")}
            for e, name, phone in s.execute(q.limit(LIMIT + 1))]


def chat_sum(rows: list[dict]) -> list[dict]:
    return [S("Questions", len(rows), "Questions asked in the chat that match the filters."),
            S("People asking", len({x["uid"] for x in rows}), "Different people among them."),
            *[S(f"In {name}", sum(x["lang"] == k for x in rows), "Language the chat model found.") for k, name in LANGS.items()]]


# ---- Account and security ------------------------------------------------------------------------------------------
def security_rows(s: Session, a: Ask) -> list[dict]:
    f, out = a.f, []
    who = people(f["q"]) if "q" in f else None
    if f.get("type") != "admin":
        q = (select(Event, User.name, User.phone, User.role).join(User, User.id == Event.user_id)
             .where(Event.kind.in_([f["type"]] if "type" in f else ["join", "login"]), *within(Event.at, a.r)))
        if who is not None:
            q = q.where(Event.user_id.in_(who))
        out += [{"id": e.id, "at": e.at, "uid": e.user_id, "kind": e.kind, "person": name or "No name", "phone": mask(phone),
                 "role": ROLES.get(role, role), "event": {"join": "Account created", "login": "Logged in"}[e.kind],
                 "detail": "With a phone code" if e.kind == "login" else ""}
                for e, name, phone, role in s.execute(q.limit(LIMIT + 1))]
    if f.get("type", "admin") == "admin":
        q = select(Audit, User.name, User.phone, User.role).join(User, User.id == Audit.user_id).where(*within(Audit.at, a.r))
        if who is not None:
            q = q.where(Audit.user_id.in_(who))
        out += [{"id": x.id, "at": x.at, "uid": x.user_id, "kind": "admin", "person": name or "No name", "phone": mask(phone),
                 "role": ROLES.get(role, role), "event": "Admin: " + x.action.replace("_", " "),
                 "detail": ": ".join(p for p in (x.target, x.detail) if p)}
                for x, name, phone, role in s.execute(q.limit(LIMIT + 1))]
    return out


def security_sum(rows: list[dict]) -> list[dict]:
    return [S("Records", len(rows), "Account, login and admin records that match the filters."),
            S("Accounts created", sum(x["kind"] == "join" for x in rows), "New accounts, by their first login."),
            S("Logins", sum(x["kind"] == "login" for x in rows), "Logins with a correct phone code."),
            S("Admin actions", sum(x["kind"] == "admin" for x in rows), "Sensitive actions from the audit log."),
            S("People", len({x["uid"] for x in rows}), "Different accounts among these records.")]


# ---- The reports ---------------------------------------------------------------------------------------------------
PERSON = "Customer (name or phone)"
REPORTS = {k.key: k for k in [
    Kind("orders", "Marketplace Sales & Orders", "Every order between buyers and sellers, with its status and payment.", "ORD",
         {"q": Filter("Search (order number or seller)"), "customer": Filter(PERSON), "seller": Filter("Seller", sellers),
          "market": Filter("Market", markets), "district": Filter("Delivery district", dict(zip(DISTRICTS, DISTRICTS, strict=True))),
          "status": Filter("Order status", ORDER_STATES),
          "pay": Filter("Payment status", {k: PAY[k] for k in ("unpaid", "pending", "paid", "failed", "refunded")}),
          "mode": Filter("Real or test mode", REAL)},
         {**NEWEST, "total": ("biggest total first", lambda x: (x["amount"], x["at"]), True)},
         [Col("Placed", lambda x: x["at"], 22, "time"), Col("Order", lambda x: x["ref"], 18), Col("Buyer", lambda x: x["buyer"], 20),
          Col("Buyer phone (masked)", lambda x: x["phone"], pdf=False), Col("Seller", lambda x: x["seller"], 22),
          Col("Delivery district", lambda x: x["district"], pdf=False), Col("Items", lambda x: x["items"], kind="int", pdf=False),
          Col("Status", lambda x: x["status"], 16), Col("Payment method", lambda x: x["method"], pdf=False),
          Col("Payment", lambda x: x["pay"], 24), Col("Mode", lambda x: x["mode"], 12), Col("Total (RWF)", lambda x: x["amount"], 14, "rwf")],
         order_rows, order_sum,
         ["Paid value counts orders whose payment the seller confirmed. Yumodi does not handle the money: buyers pay sellers "
          "directly, and no payment company has confirmed it.", "Orders made in test mode, simulated payments included, "
          "moved no money and are never revenue."]),
    Kind("payments", "Payments & Revenue", "Credit and weekly-pass purchases (Yumodi's revenue) and marketplace order "
         "payments (sellers' sales), with refunds apart.", "PAY",
         {"q": Filter("Search (payment or order reference)"), "customer": Filter(PERSON),
          "source": Filter("Source", {"credits": "Credits and passes", "orders": "Marketplace orders"}),
          "seller": Filter("Seller", sellers, "Marketplace orders only: credit purchases have no seller."),
          "pay": Filter("Payment status", PAY), "mode": Filter("Real or test mode", REAL)},
         {**NEWEST, "total": ("biggest amount first", lambda x: (x["amount"], x["at"]), True)},
         [Col("Date", lambda x: x["at"], 20, "time"), Col("Source", lambda x: x["source"], 18), Col("Reference", lambda x: x["ref"], 30),
          Col("Person", lambda x: x["person"], 18), Col("Phone (masked)", lambda x: x["phone"], pdf=False),
          Col("Paid to", lambda x: x["seller"], 18), Col("Status", lambda x: x["status"], 14), Col("How it was confirmed", lambda x: x["how"], 22),
          Col("Counts as", lambda x: x["counts"], 16), Col("Mode", lambda x: x["mode"], pdf=False), Col("Amount (RWF)", lambda x: x["amount"], 14, "rwf")],
         pay_rows, pay_sum,
         ["Credit purchases are dated by the day they were started; marketplace payments by the day the order was placed.",
          "No payment company is connected: an order's \"paid\" is the seller's own confirmation, shown apart from Yumodi's "
          "revenue. Test-mode and simulated payments moved no money and are never counted.",
          "A refunded payment succeeded first, so it is in the gross figure and taken off in the net one."]),
    Kind("customers", "Customer Activity", "Accounts with what they did in the period: activities, orders and payments.", "CUS",
         {"q": Filter(PERSON), "role": Filter("Role", ROLES), "status": Filter("Account status", {"active": "Active", "suspended": "Suspended"}),
          "type": Filter("Activity in the period", {"new": "Joined in the period", "active": "Active in the period",
                                                    "quiet": "No activity in the period"})},
         {"new": ("newest accounts first", lambda x: (x["at"], x["id"]), True), "old": ("oldest accounts first", lambda x: (x["at"], x["id"]), False),
          "active": ("most active first", lambda x: (x["events"], x["at"]), True), "name": ("by name", lambda x: (x["name"].lower(), x["id"]), False)},
         [Col("Name", lambda x: x["name"], 24), Col("Phone (masked)", lambda x: x["phone"], 20), Col("Role", lambda x: x["role"], 10),
          Col("Account", lambda x: x["status"], 12), Col("Joined", lambda x: x["at"], 20, "time"),
          Col("Activities", lambda x: x["events"], 12, "int"), Col("Orders", lambda x: x["orders"], 10, "int"),
          Col("Paid orders, real (RWF)", lambda x: x["paid"], 16, "rwf"), Col("Last activity", lambda x: x["last"], 20, "time")],
         customer_rows, customer_sum,
         ["Activities, orders and payments are counted in the period; the other columns describe the account now.",
          "Activity has been recorded only since tracking began, so older activity is not counted."]),
    Kind("sellers", "Seller Activity", "Market stalls, their check status, products and orders in the period.", "SEL",
         {"q": Filter("Search (stall name)"), "status": Filter("Stall status", STALLS), "market": Filter("Market", markets),
          "district": Filter("District", dict(zip(DISTRICTS, DISTRICTS, strict=True)))},
         {"new": ("newest stalls first", lambda x: (x["at"], x["id"]), True), "old": ("oldest stalls first", lambda x: (x["at"], x["id"]), False),
          "sales": ("most paid value first", lambda x: (x["paid"], x["orders"]), True), "name": ("by name", lambda x: (x["name"].lower(), x["id"]), False)},
         [Col("Stall", lambda x: x["name"], 26), Col("Market", lambda x: x["market"], 16), Col("District", lambda x: x["district"], 14),
          Col("Status", lambda x: x["status"], 16), Col("Registered", lambda x: x["at"], 20, "time"),
          Col("Products on sale", lambda x: x["products"], 12, "int"), Col("Orders", lambda x: x["orders"], 10, "int"),
          Col("Delivered", lambda x: x["delivered"], 10, "int"), Col("Paid value, real (RWF)", lambda x: x["paid"], 16, "rwf"),
          Col("Test-mode value (RWF)", lambda x: x["test"], 14, "rwf")],
         seller_rows, seller_sum,
         ["Orders and money are counted in the period; status and products describe the stall now.",
          "Paid value is what the sellers confirmed themselves. Test-mode value moved no money."]),
    Kind("stock", "Products & Stock", "Every change to product stock: set by sellers, taken by orders, given back.", "STK",
         {"q": Filter("Search (product or order number)"), "seller": Filter("Seller", sellers),
          "category": Filter("Category", lambda s: {k: v[0] for k, v in CATEGORIES.items()}), "type": Filter("Reason", WHY)},
         NEWEST,
         [Col("When", lambda x: x["at"], 22, "time"), Col("Product", lambda x: x["product"], 28), Col("Variant", lambda x: x["variant"], 16),
          Col("Seller", lambda x: x["seller"], 20), Col("Category", lambda x: x["category"], 18), Col("Change", lambda x: x["change"], 10, "signed"),
          Col("Reason", lambda x: x["reason"], 18), Col("Order", lambda x: x["ref"], 14), Col("Stock now", lambda x: x["stock"], 10, "int")],
         stock_rows, stock_sum,
         ["A change set by the seller is the difference from the stock before it.", "\"Stock now\" is the variant's stock "
          "when this report was made, not after each change."]),
    Kind("recipes", "Recipe Analytics", "Which recipes people unlocked, saved and rated in the period.", "REC",
         {"q": Filter("Search (recipe name)"), "mood": Filter("Mood", {k: pdf.MOODS[k] for k in ai.MOODS})},
         {"unlocks": ("most unlocked first", lambda x: (x["unlocks"], x["saves"], -x["id"]), True),
          "saves": ("most saved first", lambda x: (x["saves"], x["unlocks"], -x["id"]), True),
          "name": ("by name", lambda x: (x["name"].lower(), x["id"]), False)},
         [Col("Recipe", lambda x: x["name"], 40), Col("Best mood", lambda x: x["mood"], 18), Col("Unlocks", lambda x: x["unlocks"], 12, "int"),
          Col("Saves", lambda x: x["saves"], 12, "int"), Col("Ratings", lambda x: x["ratings"], 12, "int"),
          Col("Average stars", lambda x: x["stars"], 14)],
         recipe_rows, recipe_sum,
         ["Unlocks are always kept. Saves and ratings are the ones that exist now: removing a save removes it, a new "
          "rating replaces the old one.", "Each recipe's best mood is the one its score fits best, as on the dashboard.",
          "Recipes posted by cooks are under Recipes in the admin."]),
    Kind("ai", "AI Chat Usage", "Questions asked to Yumodi: language and topic only.", "AI",
         {"q": Filter(PERSON), "lang": Filter("Language", LANGS), "type": Filter("Topic", {**TOPICS, "other": "something else"})},
         NEWEST,
         [Col("When", lambda x: x["at"], 24, "time"), Col("Person", lambda x: x["person"], 30), Col("Phone (masked)", lambda x: x["phone"], 24),
          Col("Language", lambda x: x["language"], 20), Col("Topic", lambda x: x["topic"], 34)],
         chat_rows, chat_sum,
         ["The words people type are never stored: only the language and the topic the chat model found.",
          "Photo recognition is not recorded, and whether an answer helped is not known, so there are no success or "
          "failure counts."]),
    Kind("security", "Account & Security", "Accounts created, logins with a phone code, and admins' sensitive actions.", "SEC",
         {"q": Filter("Person (name or phone)"), "type": Filter("Record", {"join": "Account created", "login": "Logged in",
                                                                         "admin": "Admin action"})},
         NEWEST,
         [Col("When", lambda x: x["at"], 22, "time"), Col("Person", lambda x: x["person"], 24), Col("Phone (masked)", lambda x: x["phone"], 20),
          Col("Role", lambda x: x["role"], 12), Col("Record", lambda x: x["event"], 28), Col("Details", lambda x: x["detail"], 46)],
         security_rows, security_sum,
         ["Wrong codes and refused logins are not recorded. Login codes are kept only as a keyed hash and never appear "
          "in a report.", "Admin actions come from the audit log; the person is the admin who acted."]),
]}


# ---- Reading the filters -------------------------------------------------------------------------------------------
def day_of(v: str | None) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        raise HTTPException(422, "Dates look like 2026-12-01.") from None


def ask(kind: str, request: Request, s: Session, extra: tuple[str, ...] = ()) -> tuple[Kind, Ask]:
    """Reads and checks the filters. Anything the report cannot apply is refused, so nothing is quietly dropped."""
    k = REPORTS.get(kind)
    if not k:
        raise HTTPException(404, "There is no such report.")
    p = request.query_params
    odd = sorted(set(p) - {"period", "from", "to", "sort", *k.filters, *extra})
    if odd:
        raise HTTPException(422, f"The {k.title} report cannot be filtered by {', '.join(odd)}.")
    if any(len(p.getlist(x)) > 1 for x in p):
        raise HTTPException(422, "Give each filter only once.")
    period = p.get("period") or "30d"
    if period != "custom" and (p.get("from") or p.get("to")):
        raise HTTPException(422, "Start and end dates are used only with Custom dates.")
    r = span(period, day_of(p.get("from")), day_of(p.get("to")))
    f, words = {}, [("Period", period_text(r))]
    for name, flt in k.filters.items():
        v = (p.get(name) or "").strip()
        if not v:
            continue
        if flt.options is None:
            if len(v) > 40:
                raise HTTPException(422, f"{flt.label}: please use at most 40 letters.")
            words.append((flt.label, f'"{v}"'))
        else:
            opts = flt.options(s) if callable(flt.options) else flt.options
            if v not in opts:
                raise HTTPException(422, f"{flt.label}: please choose from the list.")
            words.append((flt.label, opts[v]))
        f[name] = v
    sort = p.get("sort") or next(iter(k.sorts))
    if sort not in k.sorts:
        raise HTTPException(422, "Choose an order from the list.")
    return k, Ask(r, f, sort, [*words, ("Order", k.sorts[sort][0])])


def matching(s: Session, k: Kind, a: Ask) -> list[dict]:
    """Every record that matches all the filters, in the chosen order: the one list the page, PDF and CSV share."""
    rows = k.rows(s, a)
    if len(rows) > LIMIT:
        raise HTTPException(413, f"More than {LIMIT:,} records match. Choose a shorter period or more filters.")
    _, key, newest = k.sorts[a.sort]
    return sorted(rows, key=key, reverse=newest)


def shown(c: Col, x: dict) -> str:
    v = c.get(x)
    if v is None or v == "":
        return "–"
    return {"time": lambda: pdf.when(local(v)), "int": lambda: f"{v:,}", "rwf": lambda: f"{v:,}",
            "signed": lambda: f"{v:+,}"}.get(c.kind, lambda: str(v))()


def written(c: Col, x: dict):
    """A CSV value: numbers stay numbers (in whole RWF), times in Rwanda time, text made safe for spreadsheets."""
    v = c.get(x)
    if c.kind == "time":
        return csv_time(v) if v else ""
    if c.kind in ("int", "rwf", "signed"):
        return "" if v is None else int(v)
    return cell(v)


def saved(a: Ask) -> dict:
    """The filters as kept in the report history: what was asked for, never the records."""
    return {"period": a.r.period, "from": str(a.r.first or ""), "to": str(a.r.last or ""), **a.f, "sort": a.sort}


# ---- Routes --------------------------------------------------------------------------------------------------------
@router.get("/admin/reports")
def report_list(response: Response, _: User = Depends(admin), s: Session = Depends(session)):
    """The reports and the filters each one has, with their choices, so the page shows only filters that apply."""
    response.headers.update(PRIVATE)
    return {"periods": [[k, v] for k, v in PERIODS.items()],
            "reports": [{"key": k.key, "title": k.title, "about": k.about,
                         "filters": [{"key": n, "label": f.label, "note": f.note,
                                      "options": None if f.options is None else
                                      [[v, t] for v, t in (f.options(s) if callable(f.options) else f.options).items()]}
                                     for n, f in k.filters.items()],
                         "sorts": [[n, w] for n, (w, *_) in k.sorts.items()]} for k in REPORTS.values()],
            "missing": ["Platform performance: response times and errors are not recorded, so there is no such report."]}


@router.get("/admin/reports/{kind}")
def report_view(kind: str, request: Request, response: Response, page: int = Query(1, ge=1, le=100_000),
                size: int = Query(25, ge=5, le=100), _: User = Depends(admin), s: Session = Depends(session)):
    """One page of the matching records, with the summary of all of them and the filters in words."""
    response.headers.update(PRIVATE)
    k, a = ask(kind, request, s, ("page", "size"))
    rows = matching(s, k, a)
    return {"title": k.title, "total": len(rows), "page": page, "size": size, "pages": max(1, -(-len(rows) // size)),
            "period": period_text(a.r), "filters": [list(w) for w in a.words], "summary": k.summary(rows),
            "heads": [c.head for c in k.cols], "numeric": [c.kind in ("int", "rwf", "signed") for c in k.cols],
            "rows": [[shown(c, x) for c in k.cols] for x in rows[(page - 1) * size:page * size]], "notes": k.notes}


@router.get("/admin/reports/{kind}/export")
def report_export(kind: str, request: Request, fmt: str = Query(alias="format", pattern="^(pdf|csv)$"),
                  u: User = Depends(admin), s: Session = Depends(session)):
    """The PDF or CSV of exactly the records the page shows for these filters: all of them, never only one page.
    The route does not end in ".pdf" and the PDF has no Content-Disposition (see reports.pdf_file)."""
    k, a = ask(kind, request, s, ("format",))
    made = datetime.now(KIGALI).replace(tzinfo=None)
    ref = reference(k.code, made)
    try:
        rows = matching(s, k, a)
    except HTTPException as e:
        logged(s, u, k.key, ref, saved(a), fmt, LIMIT + 1, "too_big")
        raise e
    limit = PDF_LIMIT if fmt == "pdf" else CSV_LIMIT
    if len(rows) > limit:
        logged(s, u, k.key, ref, saved(a), fmt, len(rows), "too_big")
        raise too_many(len(rows), limit, "records", fmt.upper())
    name = f"Yumodi_{k.title.replace(' & ', '_').replace(' ', '_')}_Report_{made:%Y-%m-%d}.{fmt}"
    if fmt == "csv":
        out = csv_file([c.head for c in k.cols], [[written(c, x) for c in k.cols] for x in rows], name, ref)
    else:
        cols, cfg = [c for c in k.cols if c.pdf], settings(s)
        data = {"title": k.title, "ref": ref, "made": made, "period": period_text(a.r), "org": cfg["org"],
                "signers": cfg["signers"], "demo": DEMO_DB, "filters": a.words,"order": k.sorts[a.sort][0],
                "summary": k.summary(rows), "heads": [c.head for c in cols], "widths": [c.width for c in cols],
                "align": ["RIGHT" if c.kind in ("int", "rwf", "signed") else "LEFT" for c in cols],
                "rows": [[shown(c, x) for c in cols] for x in rows],
                "notes": [*k.notes, *COMMON_NOTES] + (["This database holds demo data made by the demo script, all marked "
                                                       "Demo. It is not real trading."] if DEMO_DB else [])}
        try:
            out = pdf_file(pdf.dataset, data, name)
        except HTTPException:
            logged(s, u, k.key, ref, saved(a), fmt, len(rows), "failed")
            raise
    logged(s, u, k.key, ref, saved(a), fmt, len(rows))
    return out
