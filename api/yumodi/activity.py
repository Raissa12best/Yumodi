"""Activity history: one log shared by the admin dashboard and each person's own history.

Times are stored in UTC like the rest of the database and shown in Rwanda time (UTC+2 all year, no summer time).
"""
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import ai
from .config import BUNDLES
from .db import SQLITE, Event, Payment, User, now

log = logging.getLogger("yumodi.activity")
KIGALI = timezone(timedelta(hours=2), "CAT")
KINDS = {"join": "Account created", "login": "Logged in", "unlock": "Recipe unlocked", "chat": "Asked Yumodi",
         "pay_start": "Payment started", "pay_done": "Payment approved", "pass_start": "Weekly pass started",
         "pass_renew": "Weekly pass extended", "order": "Order placed", "order_step": "Order status changed",
         "order_pay": "Order payment recorded", "document": "Invoice or receipt downloaded", "seller": "Stall registered",
         "post": "Recipe posted", "review": "Review posted", "feedback": "Feedback sent"}
STEPS = {"new": "New", "confirmed": "Confirmed", "preparing": "Preparing", "assigned": "Rider assigned",
         "picked": "Picked up by the rider", "out": "Out for delivery",
         "ready": "Ready for pickup", "delivered": "Delivered", "cancelled": "Cancelled", "declined": "Declined",
         "paid": "Paid", "failed": "Failed", "refunded": "Refunded", "pending": "Pending"}
LANGS = {"en": "English", "rw": "Kinyarwanda", "fr": "French"}
TOPICS = {"have": "food at home", "price": "food prices", "budget": "a low-cost meal", "plan": "planning the week",
          "hello": "a greeting", "help": "what Yumodi can do", "comfort": "comfort food", "quick": "a quick meal",
          "fresh": "something fresh", "strong": "a high-protein meal", "family": "a family meal", "festive": "a party meal"}
BUNDLE_NAMES = {k: f"{b['credits']} credits" if b["credits"] else f"Weekly pass ({b['days']} days)" for k, b in BUNDLES.items()}
# Kinds of activity grouped the way people think of them, for the "Activity" filter.
GROUPS = {"account": ("Account", ("join", "seller")), "security": ("Logins", ("login",)),
          "ai": ("Questions to Yumodi", ("chat",)), "recipes": ("Recipes and cooking", ("unlock", "post", "review")),
          "money": ("Credits, passes and payments", ("pay_start", "pay_done", "pass_start", "pass_renew")),
          "orders": ("Marketplace orders", ("order", "order_step", "order_pay", "document")),
          "feedback": ("Feedback", ("feedback",))}
STATUSES = ("waiting", *STEPS)  # every status an activity can carry (a review's status is its stars, not filtered)
PERIODS = {"today": "Today", "7d": "Last 7 days", "30d": "Last 30 days", "month": "This month", "year": "This year",
           "all": "All time", "custom": "Custom dates"}


# ---- Writing ------------------------------------------------------------------------------------------
def record(s: Session, user_id: int, kind: str, *, ref: str | None = None, tag: str | None = None,
           status: str | None = None, credits: int = 0, key: str | None = None) -> None:
    """Writes one event. Call it only after the action itself is committed.

    If writing fails, the action still stands and only the event is skipped. A key that was already used
    (a retried request) is skipped quietly, so one action is never counted twice.
    """
    try:
        s.add(Event(user_id=user_id, kind=kind, ref=ref, tag=tag, status=status, credits=credits, key=key, at=now()))
        s.commit()
    except IntegrityError:
        s.rollback()
    except Exception:  # noqa: BLE001 - tracking must never break the action it describes
        s.rollback()
        log.exception("Could not record %s event", kind)


# ---- Filters --------------------------------------------------------------------------------------------
@dataclass
class Range:
    period: str
    first: date | None  # Rwanda dates, both included
    last: date | None
    start: datetime | None  # the same range in UTC, end not included
    end: datetime | None
    kind: str | None
    status: str | None
    group: str | None = None


def utc(d: date) -> datetime:
    return datetime.combine(d, time()) - timedelta(hours=2)


def today() -> date:
    return datetime.now(KIGALI).date()


def span(period: str, start: date | None = None, end: date | None = None, kind: str | None = None,
         status: str | None = None, group: str | None = None) -> Range:
    """Turns a period into Rwanda dates and the UTC times the database is asked for. Every report and every
    export goes through here, so "today" and "last 7 days" always mean the same days in Kigali."""
    t = today()
    if period == "custom":
        if not start or not end:
            raise HTTPException(422, "Choose a start and an end date.")
        if start > end:
            raise HTTPException(422, "The start date is after the end date.")
        if start.year < 2020 or end.year > 2100:
            raise HTTPException(422, "Choose dates between 2020 and 2100.")
        first, last = start, end
    elif period == "all":
        return Range(period, None, None, None, None, kind, status, group)
    elif period in PERIODS:
        first, last = {"today": t, "7d": t - timedelta(days=6), "30d": t - timedelta(days=29), "month": t.replace(day=1),
                       "year": t.replace(month=1, day=1)}[period], t
    else:
        raise HTTPException(422, "Choose a period from the list.")
    return Range(period, first, last, utc(first), utc(last + timedelta(days=1)), kind, status, group)


def date_range(period: str = Query("7d", pattern="^(" + "|".join(PERIODS) + ")$"),
               start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
               kind: str | None = Query(None, pattern="^(" + "|".join(KINDS) + ")$"),
               status: str | None = Query(None, pattern="^(" + "|".join(STATUSES) + ")$"),
               group: str | None = Query(None, pattern="^(" + "|".join(GROUPS) + ")$")) -> Range:
    """The filters the activity reports share, checked here so the pages cannot ask for anything odd."""
    return span(period, start, end, kind, status, group)


def within(col, r: Range) -> list:
    return [c for c in (r.start is not None and col >= r.start, r.end is not None and col < r.end) if c is not False]


def people(q: str):
    """The people whose name or phone number contains q, as a subquery. None when there is no search."""
    q = q.strip()
    if not q:
        return None
    found = [User.name.icontains(q, autoescape=True)]
    digits = re.sub(r"\D", "", q)
    if len(digits) >= 3:  # "0781…" is typed the Rwandan way; numbers are kept as "+250781…"
        found.append(User.phone.contains(digits[1:] if digits.startswith("0") else digits, autoescape=True))
    return select(User.id).where(or_(*found))


def day(col):
    """The Rwanda date of a UTC time, worked out by the database."""
    return func.date(col, "+2 hours") if SQLITE else func.date(col + timedelta(hours=2))


# ---- Reading ---------------------------------------------------------------------------------------------
def events(r: Range, *, user_id: int | None = None, who=None, sort: str = "new"):
    """The events that match the filters, with the person they belong to."""
    q = select(Event, User.name, User.phone).join(User, User.id == Event.user_id)
    conds = within(Event.at, r)
    if user_id is not None:
        conds.append(Event.user_id == user_id)
    if who is not None:
        conds.append(Event.user_id.in_(who))
    if r.kind:
        conds.append(Event.kind == r.kind)
    if r.group:
        conds.append(Event.kind.in_(GROUPS[r.group][1]))
    if r.status:
        conds.append(Event.status == r.status)
    shown = case(KINDS, value=Event.kind, else_=Event.kind)  # sort by the name people see, not the stored code
    order = {"new": (Event.at.desc(), Event.id.desc()), "old": (Event.at, Event.id),
             "type": (shown, Event.at.desc(), Event.id.desc())}[sort]
    return q.where(*conds).order_by(*order)


def page_of(s: Session, q, page: int, size: int) -> dict:
    total = s.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    rows = s.execute(q.limit(size).offset((page - 1) * size)).all()
    return {"rows": rows, "total": total, "page": page, "size": size, "pages": max(1, -(-total // size))}


def test_payments(s: Session, rows) -> dict[str, bool]:
    """Which payments in these rows were test mode, in one query."""
    ids = {e.ref for e, *_ in rows if e.kind.startswith(("pay_", "pass_")) and e.ref}
    return dict(s.execute(select(Payment.id, Payment.test).where(Payment.id.in_(ids))).all()) if ids else {}


def describe(e: Event, test: bool | None) -> str:
    recipe = ai.RECIPES.get(e.ref or "", {}).get("name", e.ref)
    mode = " (test mode, no money moved)" if test else ""
    return {"join": "Joined Yumodi with a phone number",
            "login": "Logged in with a phone code",
            "unlock": f"Opened guided cooking for {recipe}: " + (f"{e.credits} credits" if e.credits else "free with the weekly pass"),
            "chat": f"Asked in {LANGS.get(e.tag, e.tag)} about {TOPICS.get(e.ref, 'something else')}",
            "pay_start": f"Started buying {BUNDLE_NAMES.get(e.tag, e.tag)}{mode}",
            "pay_done": f"Paid for {BUNDLE_NAMES.get(e.tag, e.tag)}{mode}",
            "pass_start": f"Weekly pass started{mode}",
            "pass_renew": f"Weekly pass extended{mode}",
            "order": f"Placed order {e.ref}",
            "order_step": f"Order {e.ref}: {STEPS.get(e.status, e.status)}",
            "order_pay": f"Order {e.ref}: payment {STEPS.get(e.status, str(e.status)).lower()}",
            "document": f"Downloaded the {e.tag} of order {e.ref}",
            "seller": "Registered a market stall",
            "post": f"Posted a recipe ({e.ref})",
            "review": f"Reviewed a cook's recipe: {e.status} stars",
            "feedback": f"Sent feedback about {e.tag}"}.get(e.kind, KINDS.get(e.kind, e.kind))


def mask(phone: str) -> str:
    """+250781234567 -> +25078***4567: enough to tell people apart, not enough to call them."""
    return phone[:6] + "***" + phone[-4:] if len(phone) > 10 else "***"


def stamp(at: datetime) -> str:
    return at.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def found(e: Event, test: bool | None, words: str) -> bool:
    """Whether a search matches an activity, read in the words the person sees on the screen (its type, its
    description, its status and reference), so a search never finds something that is not shown."""
    seen = f"{KINDS.get(e.kind, e.kind)} {describe(e, test)} {e.status or ''} {e.ref if e.kind != 'chat' else ''}"
    return words.strip().lower() in seen.lower()


def row_out(e: Event, test: bool | None) -> dict:
    return {"id": e.id, "at": stamp(e.at), "kind": e.kind, "type": KINDS.get(e.kind, e.kind),
            "text": describe(e, test), "status": e.status, "credits": e.credits, "test": test,
            "ref": e.ref if e.kind != "chat" else None}
