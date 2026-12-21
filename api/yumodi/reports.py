"""Reports made from the activity log: the admin dashboard (everyone) and My activity (one person)."""
import csv
import io
import logging
import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from . import ai, pdf
from .account import current, has_pass
from .activity import (KIGALI, KINDS, LANGS, Range, date_range, day, describe, events, mask, page_of, people, row_out,
                       stamp, test_payments, today, within)
from .db import Event, Mark, Payment, ReportLog, User, now, session
from .market import audit, settings

router = APIRouter(tags=["reports"])
log = logging.getLogger("yumodi.reports")
PRIVATE = {"Cache-Control": "no-store"}  # reports about people are never kept by browsers or caches
SORTS = "^(new|old|type)$"


def admin(u: User = Depends(current)) -> User:
    """Every admin route depends on this: the role is read from the database on each request."""
    if u.role != "admin":
        raise HTTPException(403, "Only Yumodi admins can open this.")
    return u


def search(q: str = Query("", max_length=40)) -> str:
    return q


def where(*conds) -> list:
    return [c for c in conds if c is not None]


# ---- Admin: summary cards and charts -----------------------------------------------------------------
@router.get("/admin/summary")
def summary(response: Response, r: Range = Depends(date_range), q: str = Depends(search), _: User = Depends(admin),
            s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    return platform(s, r, q)


def platform(s: Session, r: Range, q: str) -> dict:
    """The dashboard's cards and charts. The PDF report uses this same function, so the two always agree."""
    who = people(q)
    mine = (lambda col: col.in_(who)) if who is not None else (lambda col: None)
    count = lambda stmt: s.scalar(stmt) or 0  # noqa: E731
    since = s.scalar(select(func.min(Event.at)))

    person = User.role != "deleted"  # the placeholder that keeps deleted accounts' orders is not a person
    users_total = count(select(func.count(User.id)).where(person, *where(mine(User.id), User.created < r.end if r.end else None)))
    new_users = count(select(func.count(User.id)).where(person, *where(mine(User.id)), *within(User.created, r)))
    active = count(select(func.count(distinct(Event.user_id))).where(*where(mine(Event.user_id)), *within(Event.at, r)))
    unlocks = count(select(func.count(Mark.id)).where(Mark.kind == "unlock", *where(mine(Mark.user_id)), *within(Mark.at, r)))
    credits = count(select(func.sum(Event.credits)).where(Event.kind == "unlock", *where(mine(Event.user_id)), *within(Event.at, r)))
    passes = count(select(func.count(User.id)).where(User.pass_until > now(), *where(mine(User.id))))
    pay = s.execute(select(Payment.status, Payment.test, func.count(), func.sum(Payment.rwf))
                    .where(*where(mine(Payment.user_id)), *within(Payment.at, r))
                    .group_by(Payment.status, Payment.test)).all()
    paid_real = [(n, rwf) for st, test, n, rwf in pay if st == "paid" and not test]
    paid_test = [(n, rwf) for st, test, n, rwf in pay if st == "paid" and test]

    cards = [
        card("users", "Registered people", users_total, "records",
             "Accounts that existed at the end of the range." if r.end else "All accounts."),
        card("new", "New accounts", new_users, "records", "Accounts created in the range."),
        card("active", "Active people", active, "tracked", "Different people with at least one recorded activity."),
        card("unlocks", "Recipes unlocked", unlocks, "records", "Guided recipes opened, with credits or a pass."),
        card("credits", "Credits used", credits, "tracked", "Credits spent on unlocking recipes. A pass unlock uses none."),
        card("paid", "Successful payments", sum(n for n, _ in paid_real), "records",
             f"Approved real payments, by the day they were started. Test-mode approvals: {sum(n for n, _ in paid_test)}, not counted."),
        card("revenue", "Revenue", sum(rwf or 0 for _, rwf in paid_real), "records",
             "RWF from approved real payments started in the range. Test-mode, waiting and failed payments are never revenue.", unit="RWF"),
        card("passes", "Active weekly passes", passes, "now", "Passes valid right now, whatever range is chosen."),
    ]
    return {"range": range_out(r, q), "tracking_since": stamp(since) if since else None, "cards": cards,
            "charts": charts(s, r, mine), "kinds": KINDS,
            # A payment's only date for all of history is when it was started; approval times exist only since tracking.
            "payments_dated_by": "started",
            "payment_groups": [{"status": st, "test": bool(test), "count": n, "rwf": int(rwf or 0)}
                               for st, test, n, rwf in sorted(pay, key=lambda x: (x[0], bool(x[1])))]}


def card(key, label, value, source, note, unit=None) -> dict:
    return {"key": key, "label": label, "value": int(value), "unit": unit, "source": source, "note": note}


def range_out(r: Range, q: str = "") -> dict:
    return {"period": r.period, "from": r.first and r.first.isoformat(), "to": r.last and r.last.isoformat(),
            "kind": r.kind, "status": r.status, "q": q}


def charts(s: Session, r: Range, mine) -> dict:
    ev = where(mine(Event.user_id)) + within(Event.at, r)
    d = day(Event.at)
    act = select(d, func.count(), func.count(distinct(Event.user_id))).where(
        *ev, *where(Event.kind == r.kind if r.kind else None, Event.status == r.status if r.status else None))
    activity = {str(k): (n, u) for k, n, u in s.execute(act.group_by(d)).all()}
    spent = {str(k): n for k, n in s.execute(select(d, func.sum(Event.credits)).where(*ev, Event.kind == "unlock").group_by(d)).all()}
    days = fill(r, activity.keys() | spent.keys())

    opened = s.execute(select(Mark.item, func.count()).where(Mark.kind == "unlock", *where(mine(Mark.user_id)),
                                                            *within(Mark.at, r)).group_by(Mark.item)).all()
    moods: dict[str, int] = {}
    for rid, n in opened:  # each unlock counts for the mood its recipe fits best
        m = ai.SCORES.get(rid, {}).get("moods")
        if m:
            top = max(m, key=m.get)
            moods[top] = moods.get(top, 0) + n
    langs = dict(s.execute(select(Event.tag, func.count()).where(*ev, Event.kind == "chat").group_by(Event.tag)).all())
    pays = s.execute(select(Payment.status, Payment.test, func.count()).where(*where(mine(Payment.user_id)), *within(Payment.at, r))
                     .group_by(Payment.status, Payment.test)).all()
    return {
        "activity": [{"day": k, "events": activity.get(k, (0, 0))[0], "people": activity.get(k, (0, 0))[1]} for k in days],
        "credits": [{"day": k, "credits": int(spent.get(k) or 0)} for k in days],
        "moods": sorted(({"key": m, "count": n} for m, n in moods.items()), key=lambda x: -x["count"]),
        "recipes": [{"key": rid, "name": ai.RECIPES.get(rid, {}).get("name", rid), "count": n}
                    for rid, n in sorted(opened, key=lambda x: -x[1])[:5]],
        "languages": [{"key": k, "name": v, "count": langs.get(k, 0)} for k, v in LANGS.items()],
        "payments": [{"key": f"{st}{' (test)' if test else ''}", "count": n} for st, test, n in sorted(pays)],
    }


def fill(r: Range, seen) -> list[str]:
    """Every day of the range, so quiet days show as zero instead of disappearing."""
    if r.first:
        first, last = r.first, r.last
    elif seen:
        first, last = date.fromisoformat(min(map(str, seen))), today()
    else:
        return []
    first = max(first, last - timedelta(days=365))  # a year of bars at most
    return [(first + timedelta(days=n)).isoformat() for n in range((last - first).days + 1)]


# ---- Admin: activity table and CSV ---------------------------------------------------------------------
@router.get("/admin/activity")
def admin_activity(response: Response, r: Range = Depends(date_range), q: str = Depends(search),
                   page: int = Query(1, ge=1, le=100_000), size: int = Query(25, ge=5, le=100),
                   sort: str = Query("new", pattern=SORTS), _: User = Depends(admin), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    p = page_of(s, events(r, who=people(q), sort=sort), page, size)
    tests = test_payments(s, p["rows"])
    return {**{k: p[k] for k in ("total", "page", "size", "pages")}, "range": range_out(r, q),
            "rows": [{**row_out(e, tests.get(e.ref)), "user": {"name": name, "phone": mask(phone)}} for e, name, phone in p["rows"]]}


CSV_LIMIT = 20_000


def cell(v) -> str:
    """Stops a spreadsheet from running a cell as a formula (CSV injection)."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


@router.get("/admin/activity.csv")
def admin_csv(r: Range = Depends(date_range), q: str = Depends(search), sort: str = Query("new", pattern=SORTS),
              _: User = Depends(admin), s: Session = Depends(session)):
    rows = s.execute(events(r, who=people(q), sort=sort).limit(CSV_LIMIT)).all()
    tests = test_payments(s, rows)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Time (Rwanda, UTC+2)", "Name", "Phone (masked)", "Activity", "Description", "Status", "Reference"])
    for e, name, phone in rows:
        local = (e.at + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
        w.writerow([cell(x) for x in (local, name, mask(phone), KINDS.get(e.kind, e.kind), describe(e, tests.get(e.ref)),
                                      e.status, e.ref if e.kind != "chat" else "")])
    span = f"{r.first}_to_{r.last}" if r.first else "all-time"
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",  # the mark lets Excel read UTF-8
                    headers={**PRIVATE, "Content-Disposition": f'attachment; filename="yumodi-activity-{span}.csv"'})


# ---- My activity: one person, from their own login -----------------------------------------------------------
@router.get("/me/activity")
def my_activity(response: Response, r: Range = Depends(date_range), page: int = Query(1, ge=1, le=100_000),
                size: int = Query(20, ge=5, le=100), u: User = Depends(current), s: Session = Depends(session)):
    """Only the person in the login token: the request has no user id that could be changed."""
    response.headers.update(PRIVATE)
    p = page_of(s, events(r, user_id=u.id), page, size)
    tests = test_payments(s, p["rows"])
    since = s.scalar(select(func.min(Event.at)))
    return {**{k: p[k] for k in ("total", "page", "size", "pages")}, "range": range_out(r), "kinds": KINDS,
            "tracking_since": stamp(since) if since else None, "joined": stamp(u.created),
            "rows": [row_out(e, tests.get(e.ref)) for e, *_ in p["rows"]]}


# ---- PDF reports: made on request from the same queries, never stored -----------------------------------------
PDF_LIMIT = 5_000  # activities in one PDF; a bigger report is refused with a message, never cut short
PERIODS = {"today": "Today", "7d": "Last 7 days", "month": "This month", "all": "All time", "custom": "Custom dates"}
ORDERS = {"new": "newest first", "old": "oldest first", "type": "by activity type"}
PAY_NAMES = {"paid": "Approved", "waiting": "Pending (waiting)", "failed": "Failed", "refunded": "Refunded"}


def local(at: datetime) -> datetime:
    return at + timedelta(hours=2)


def period_text(r: Range) -> str:
    if r.first is None:
        return "All time"
    days = f"{r.first:%d %b %Y}" + ("" if r.first == r.last else f" to {r.last:%d %b %Y}")
    return f"{PERIODS[r.period]}: {days}"


def filters_text(r: Range, q: str = "", sort: str | None = None) -> str:
    parts = [f"Activity: {KINDS[r.kind] if r.kind else 'all types'}", f"Payment status: {r.status or 'any'}"]
    if q:
        parts.append(f'Search: "{q}"')
    if sort:
        parts.append(f"Order: {ORDERS[sort]}")
    return ";  ".join(parts)


def every_row(s: Session, q) -> list:
    """Every matching row, not one page: read in batches. Too many for one PDF is refused, never cut short."""
    total = s.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    if total > PDF_LIMIT:
        raise HTTPException(413, f"This report has {total:,} activities, more than the {PDF_LIMIT:,} one PDF can hold. "
                                 "Choose a shorter period or a filter, or use Export CSV.")
    return list(s.execute(q.execution_options(yield_per=500)))


def reference(kind: str, made: datetime) -> str:
    return f"YMD-{kind}-{made:%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def pdf_file(build, data: dict, name: str) -> Response:
    try:
        body = build(data)
    except Exception:  # noqa: BLE001 - the person gets a clear message; the details go to the server log
        log.exception("Could not make %s", name)
        raise HTTPException(500, "We could not make the PDF report. Please try again.") from None
    # The page saves the file itself, under this name. On some computers (seen with McAfee installed) Chrome and
    # Edge hold a response forever if its URL ends in ".pdf" or if a binary response has a Content-Disposition
    # header, so the download never finished. The routes therefore end in "/report" and send neither.
    return Response(body, media_type="application/pdf",
                    headers={**PRIVATE, "X-Report-Filename": name, "Access-Control-Expose-Headers": "X-Report-Filename"})


def tracking_notes(since, sources: bool = True) -> list[str]:
    start = f"on {local(since):%d %b %Y}" if since else "when this feature was added (nothing has been recorded yet)"
    return [f"Activity tracking began {start}. Logins, chats and credit use from before then were never recorded and "
            "are not in this report.",
            *(["Accounts, recipe unlocks and payments were always kept, so those come from the full history."] if sources else []),
            "Payments are dated by the day they were started; their status is shown as it is now.",
            "Chat messages are never stored: only the language and the topic of each question are recorded.",
            "This report shows the records that existed when it was generated. Generate a new one for later changes."]


@router.get("/me/activity/report")
def my_activity_pdf(r: Range = Depends(date_range), u: User = Depends(current), s: Session = Depends(session)):
    """The signed-in person's own report. The owner comes from the login token; the request names no one."""
    rows = every_row(s, events(r, user_id=u.id, sort="old"))
    tests = test_payments(s, rows)
    ev = [Event.user_id == u.id, *within(Event.at, r)]
    by_kind = dict(s.execute(select(Event.kind, func.count()).where(*ev).group_by(Event.kind)).all())
    d = day(Event.at)
    daily = {str(k): n for k, n in s.execute(select(d, func.count()).where(*ev).group_by(d)).all()}
    credits = s.scalar(select(func.sum(Event.credits)).where(*ev, Event.kind == "unlock")) or 0
    spent = dict(s.execute(select(Event.ref, Event.credits).where(Event.user_id == u.id, Event.kind == "unlock")).all())
    opened = s.execute(select(Mark.item, Mark.at).where(Mark.user_id == u.id, Mark.kind == "unlock", *within(Mark.at, r))
                       .order_by(Mark.at)).all()
    pays = s.scalars(select(Payment).where(Payment.user_id == u.id, *within(Payment.at, r)).order_by(Payment.at)).all()
    passes = s.scalars(select(Event).where(*ev, Event.kind.in_(("pass_start", "pass_renew"))).order_by(Event.at)).all()
    since = s.scalar(select(func.min(Event.at)))
    made = datetime.now(KIGALI).replace(tzinfo=None)

    def credit_text(rid: str) -> str:
        if rid not in spent:
            return "Not recorded (before tracking)"
        return f"{spent[rid]}" if spent[rid] else "0 (weekly pass)"
    data = {
        "ref": reference("P", made), "made": made, "period": period_text(r), "filters": filters_text(r),
        "owner": u.name or "(no name given)", "phone": mask(u.phone), "joined": f"{local(u.created):%d %b %Y}",
        "totals": {"events": sum(by_kind.values()), "logins": by_kind.get("login", 0),
                   "unlocks": len(opened), "credits": int(credits),
                   "paid": sum(1 for p in pays if p.status == "paid" and not p.test),
                   "paid_test": sum(1 for p in pays if p.status == "paid" and p.test),
                   "pass": f"active until {local(u.pass_until):%d %b %Y, %H:%M}" if has_pass(u) else "no active weekly pass"},
        "daily": [(k, daily.get(k, 0)) for k in fill(r, daily.keys())],
        "by_type": [(name, by_kind[k]) for k, name in KINDS.items() if by_kind.get(k)],
        "rows": [[pdf.when(local(e.at)), KINDS.get(e.kind, e.kind), describe(e, tests.get(e.ref)), e.status or "–",
                  pdf.short(e.ref if e.kind != "chat" else None)] for e, *_ in rows],
        "unlocks": [[ai.RECIPES.get(rid, {}).get("name", rid), pdf.when(local(at)), credit_text(rid), "Open"] for rid, at in opened],
        "payments": [[p.id, pdf.when(local(p.at)), f"{p.rwf:,}", "RWF", PAY_NAMES.get(p.status, p.status.title()),
                      "Test" if p.test else "Real", "Yes" if p.status == "paid" and not p.test else "No"] for p in pays],
        "passes": [[pdf.when(local(e.at)), KINDS[e.kind], pdf.short(e.ref)] for e in passes],
        "notes": tracking_notes(since),
    }
    return pdf_file(pdf.personal, data, f"Yumodi_Personal_Activity_Report_{made:%Y-%m-%d}.pdf")


@router.get("/admin/activity/report")
def admin_pdf(r: Range = Depends(date_range), q: str = Depends(search), sort: str = Query("new", pattern=SORTS),
              u: User = Depends(admin), s: Session = Depends(session)):
    """The dashboard as a document: the same summary function and the same rows as the list and the CSV."""
    rows = every_row(s, events(r, who=people(q), sort=sort))
    tests = test_payments(s, rows)
    sm = platform(s, r, q)
    made = datetime.now(KIGALI).replace(tzinfo=None)
    groups = sm["payment_groups"]
    money = [[f"{PAY_NAMES.get(g['status'], g['status'].title())}, {'test mode' if g['test'] else 'real'}", f"{g['count']:,}",
              f"{g['rwf']:,}", "Yes" if g["status"] == "paid" and not g["test"] else "No"] for g in groups]
    data = {
        "ref": reference("A", made), "made": made, "period": period_text(r), "filters": filters_text(r, q, sort),
        "scope": f'Accounts whose name or phone number contains "{q}"' if q else "All Yumodi accounts",
        "cards": sm["cards"], "charts": sm["charts"], "filtered": bool(r.kind or r.status), "order": ORDERS[sort],
        "rows": [[f"{local(e.at):%d %b %Y}\n{local(e.at):%H:%M}", f"{name or 'No name'}\n{mask(phone)}", KINDS.get(e.kind, e.kind),
                  describe(e, tests.get(e.ref)), e.status or "–", pdf.short(e.ref if e.kind != "chat" else None)]
                 for e, name, phone in rows],
        "payments": money or [["No payments were started in this period", "0", "0", "–"]],
        "revenue": sum(g["rwf"] for g in groups if g["status"] == "paid" and not g["test"]),
        "notes": ["Full history (always kept): registered people, new accounts, recipes unlocked, payments, revenue, "
                  "unlocks by mood and most unlocked recipes.",
                  "Since tracking began: active people, credits used, activity per day, credits per day and chat languages.",
                  "Active weekly passes are counted right now, whatever period is chosen.",
                  *tracking_notes(s.scalar(select(func.min(Event.at))), sources=False),  # the first note says it in full
                  "Phone numbers are partly hidden. Names are shown as people entered them."],
        "signers": settings(s)["signers"],
    }
    out = pdf_file(pdf.platform, data, f"Yumodi_Platform_Activity_Report_{made:%Y-%m-%d}.pdf")
    s.add(ReportLog(user_id=u.id, kind="platform", ref=data["ref"], filters={**range_out(r, q), "sort": sort}))
    audit(s, u.id, "report_generated", data["ref"], "platform")
    s.commit()
    return out
