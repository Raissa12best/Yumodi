"""Reports made from the activity log: the admin dashboard (everyone) and My activity (one person)."""
import csv
import io
import logging
import uuid
from collections import Counter
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from . import ai, pdf
from .account import current, has_pass
from .activity import (GROUPS, KIGALI, KINDS, LANGS, PERIODS, STEPS, Range, date_range, day, describe, events, found, mask,
                       page_of, people, row_out, stamp, test_payments, today, within)
from .db import Event, Mark, Payment, ReportLog, User, now, session
from .market import audit, settings

router = APIRouter(tags=["reports"])
log = logging.getLogger("yumodi.reports")
PRIVATE = {"Cache-Control": "no-store"}  # reports about people are never kept by browsers or caches
SORTS = "^(new|old|type)$"


def count_of(s: Session, q) -> int:
    return s.scalar(select(func.count()).select_from(q.order_by(None).subquery()))


def too_many(total: int, limit: int, what: str = "activities", fmt: str = "PDF") -> HTTPException:
    """A report bigger than one file can hold is refused with this message, never cut short."""
    other = "use Export CSV" if fmt == "PDF" else "choose fewer records"
    return HTTPException(413, f"This report has {total:,} {what}, more than the {limit:,} one {fmt} can hold. "
                              f"Choose a shorter period or a filter, or {other}.")


def logged(s: Session, u: User, kind: str, ref: str, filters: dict, fmt: str = "pdf", records: int = 0,
           status: str = "made") -> None:
    """Report history: what was asked for and how it went, never the report itself. A person's own report
    ("personal") is theirs alone and is not an admin action, so it is not in the audit log."""
    s.add(ReportLog(user_id=u.id, kind=kind, ref=ref, filters=filters, fmt=fmt, records=records, status=status))
    if kind != "personal" and status == "made":
        audit(s, u.id, "report_generated", ref, f"{kind} {fmt}")
    s.commit()


def csv_file(head: list[str], rows, name: str, ref: str = "") -> Response:
    """A CSV that Excel opens as UTF-8, with the file name in both headers the pages read."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(head)
    w.writerows(rows)
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",  # the mark lets Excel read UTF-8
                    headers={**PRIVATE, "Content-Disposition": f'attachment; filename="{name}"', "X-Report-Filename": name,
                             "X-Report-Ref": ref, "Access-Control-Expose-Headers": "X-Report-Filename, X-Report-Ref"})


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
            "charts": charts(s, r, mine), "kinds": KINDS, "groups": {k: name for k, (name, _) in GROUPS.items()},
            "statuses": {"waiting": "Waiting", **STEPS}, "filters": [list(x) for x in filter_rows(r, q)],
            # A payment's only date for all of history is when it was started; approval times exist only since tracking.
            "payments_dated_by": "started",
            "payment_groups": [{"status": st, "test": bool(test), "count": n, "rwf": int(rwf or 0)}
                               for st, test, n, rwf in sorted(pay, key=lambda x: (x[0], bool(x[1])))]}


def card(key, label, value, source, note, unit=None) -> dict:
    return {"key": key, "label": label, "value": int(value), "unit": unit, "source": source, "note": note}


def range_out(r: Range, q: str = "") -> dict:
    return {"period": r.period, "from": r.first and r.first.isoformat(), "to": r.last and r.last.isoformat(),
            "kind": r.kind, "group": r.group, "status": r.status, "q": q}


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


CSV_LIMIT = 50_000  # rows in one CSV; a bigger one is refused with a message, never cut short


def cell(v) -> str:
    """Stops a spreadsheet from running a cell as a formula (CSV injection)."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def csv_time(at: datetime) -> str:
    return local(at).strftime("%Y-%m-%d %H:%M")


def span_name(r: Range) -> str:
    return f"{r.first}_to_{r.last}" if r.first else "all-time"


@router.get("/admin/activity.csv")
def admin_csv(r: Range = Depends(date_range), q: str = Depends(search), sort: str = Query("new", pattern=SORTS),
              u: User = Depends(admin), s: Session = Depends(session)):
    """The same rows as the list and the PDF: every match, in the list's order, never only one page."""
    stmt = events(r, who=people(q), sort=sort)
    ref, filters = reference("A", datetime.now(KIGALI)), {**range_out(r, q), "sort": sort}
    if (total := count_of(s, stmt)) > CSV_LIMIT:
        logged(s, u, "platform", ref, filters, "csv", total, "too_big")
        raise too_many(total, CSV_LIMIT, fmt="CSV")
    rows = s.execute(stmt.execution_options(yield_per=1000)).all()
    tests = test_payments(s, rows)
    body = [[cell(x) for x in (csv_time(e.at), name, mask(phone), KINDS.get(e.kind, e.kind), describe(e, tests.get(e.ref)),
                               e.status, e.ref if e.kind != "chat" else "")] for e, name, phone in rows]
    logged(s, u, "platform", ref, filters, "csv", len(body))
    return csv_file(["Time (Rwanda, UTC+2)", "Name", "Phone (masked)", "Activity", "Description", "Status", "Reference"],
                    body, f"yumodi-activity-{span_name(r)}.csv", ref)


# ---- My activity: one person, from their own login -----------------------------------------------------------
MY_LIMIT = 20_000  # one person's activities in one period; more is refused, never cut short


def words(q: str = Query("", max_length=40)) -> str:
    return q.strip()


def mine(s: Session, r: Range, u: User, q: str, sort: str) -> list[tuple[Event, bool | None]]:
    """Every activity of the person in the token that matches the filters, in the chosen order. The screen's pages,
    its count, the PDF and the CSV all come from this one list, so they can never disagree. The search reads the
    words the screen shows, so it runs here rather than in the database; one person's history is small."""
    stmt = events(r, user_id=u.id, sort=sort)
    if (total := count_of(s, stmt)) > MY_LIMIT:
        raise HTTPException(413, f"You have {total:,} activities in this period, more than one report can hold. "
                                 "Choose a shorter period.")
    rows = s.execute(stmt).all()
    tests = test_payments(s, rows)
    return [(e, tests.get(e.ref)) for e, *_ in rows if not q or found(e, tests.get(e.ref), q)]


def my_filters(r: Range, q: str, sort: str) -> dict:
    return {**range_out(r, q), "sort": sort}


@router.get("/me/activity")
def my_activity(response: Response, r: Range = Depends(date_range), q: str = Depends(words),
                sort: str = Query("new", pattern=SORTS), page: int = Query(1, ge=1, le=100_000),
                size: int = Query(20, ge=5, le=100), u: User = Depends(current), s: Session = Depends(session)):
    """Only the person in the login token: the request has no user id that could be changed."""
    response.headers.update(PRIVATE)
    rows = mine(s, r, u, q, sort)
    since = s.scalar(select(func.min(Event.at)))
    return {"total": len(rows), "page": page, "size": size, "pages": max(1, -(-len(rows) // size)),
            "range": {**range_out(r, q), "sort": sort}, "kinds": KINDS,
            "groups": {k: name for k, (name, _) in GROUPS.items()}, "statuses": {"waiting": "Waiting", **STEPS},
            "filters": [list(x) for x in filter_rows(r, q, sort)],
            "tracking_since": stamp(since) if since else None, "joined": stamp(u.created),
            "rows": [row_out(e, t) for e, t in rows[(page - 1) * size:page * size]]}


@router.get("/me/activity.csv")
def my_csv(r: Range = Depends(date_range), q: str = Depends(words), sort: str = Query("new", pattern=SORTS),
           u: User = Depends(current), s: Session = Depends(session)):
    """The person's own activities as a spreadsheet: exactly the rows of My activity with these filters."""
    rows = mine(s, r, u, q, sort)
    ref = reference("P", datetime.now(KIGALI))
    body = [[cell(x) for x in (csv_time(e.at), KINDS.get(e.kind, e.kind), describe(e, t), e.status, e.credits,
                               "Test mode" if t else "Real" if t is False else "", e.ref if e.kind != "chat" else "")]
            for e, t in rows]
    logged(s, u, "personal", ref, my_filters(r, q, sort), "csv", len(body))
    return csv_file(["Time (Rwanda, UTC+2)", "Activity", "Description", "Status", "Credits used", "Payment mode",
                     "Reference"], body, f"Yumodi_My_Activity_{span_name(r)}.csv", ref)


@router.get("/me/report-history")
def my_reports(response: Response, u: User = Depends(current), s: Session = Depends(session)):
    """The reports this person made of their own activity: only theirs, from the token."""
    response.headers.update(PRIVATE)
    rows = s.scalars(select(ReportLog).where(ReportLog.user_id == u.id, ReportLog.kind == "personal")
                     .order_by(ReportLog.at.desc(), ReportLog.id.desc()).limit(20))
    return [{"at": stamp(x.at), "ref": x.ref, "format": x.fmt, "records": x.records, "status": x.status,
             "filters": x.filters} for x in rows]


# ---- PDF reports: made on request from the same queries, never stored -----------------------------------------
PDF_LIMIT = 5_000  # activities in one PDF; a bigger report is refused with a message, never cut short
ORDERS = {"new": "newest first", "old": "oldest first", "type": "by activity type"}
PAY_NAMES = {"paid": "Approved", "waiting": "Pending (waiting)", "failed": "Failed", "refunded": "Refunded"}


def local(at: datetime) -> datetime:
    return at + timedelta(hours=2)


def period_text(r: Range) -> str:
    if r.first is None:
        return "All time"
    days = f"{r.first:%d %b %Y}" + ("" if r.first == r.last else f" to {r.last:%d %b %Y}")
    return f"{PERIODS[r.period]}: {days}"


def filter_rows(r: Range, q: str = "", sort: str | None = None) -> list[tuple[str, str]]:
    """The filters as they were applied, in words: the screen, the PDF and the history all show these."""
    what = KINDS[r.kind] if r.kind else GROUPS[r.group][0] if r.group else "all types"
    rows = [("Period", period_text(r)), ("Activity", what), ("Status", STEPS.get(r.status, r.status) if r.status else "any")]
    if q:
        rows.append(("Search", f'"{q}"'))
    if sort:
        rows.append(("Order", ORDERS[sort]))
    return rows


def filters_text(r: Range, q: str = "", sort: str | None = None) -> str:
    return ";  ".join(f"{k}: {v}" for k, v in filter_rows(r, q, sort)[1:])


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
def my_activity_pdf(r: Range = Depends(date_range), q: str = Depends(words), sort: str = Query("new", pattern=SORTS),
                    u: User = Depends(current), s: Session = Depends(session)):
    """The signed-in person's own report. The owner comes from the login token; the request names no one.
    The summary is worked out from the very rows listed in it, which are the rows My activity shows."""
    made = datetime.now(KIGALI).replace(tzinfo=None)
    ref, filters = reference("P", made), my_filters(r, q, sort)
    rows = mine(s, r, u, q, sort)
    if len(rows) > PDF_LIMIT:
        logged(s, u, "personal", ref, filters, "pdf", len(rows), "too_big")
        raise too_many(len(rows), PDF_LIMIT)
    by_kind = Counter(e.kind for e, _ in rows)
    daily = Counter(str(local(e.at).date()) for e, _ in rows)
    # Recipes, payments and passes come from their own records, which the type, status and search filters cannot
    # narrow; so they are shown only when no such filter is on, and the report says so otherwise.
    whole = not (r.kind or r.group or r.status or q)
    spent = dict(s.execute(select(Event.ref, Event.credits).where(Event.user_id == u.id, Event.kind == "unlock")).all())
    opened = s.execute(select(Mark.item, Mark.at).where(Mark.user_id == u.id, Mark.kind == "unlock", *within(Mark.at, r))
                       .order_by(Mark.at)).all() if whole else []
    pays = s.scalars(select(Payment).where(Payment.user_id == u.id, *within(Payment.at, r)).order_by(Payment.at)).all() if whole else []
    passes = [e for e, _ in sorted(rows, key=lambda x: x[0].at) if e.kind in ("pass_start", "pass_renew")]
    since = s.scalar(select(func.min(Event.at)))

    def credit_text(rid: str) -> str:
        if rid not in spent:
            return "Not recorded (before tracking)"
        return f"{spent[rid]}" if spent[rid] else "0 (weekly pass)"
    data = {
        "ref": ref, "made": made, "period": period_text(r), "filters": filter_rows(r, q, sort)[1:], "whole": whole,
        "order": ORDERS[sort], "owner": u.name or "(no name given)", "phone": mask(u.phone),
        "joined": f"{local(u.created):%d %b %Y}",
        "totals": {"events": len(rows), "logins": by_kind["login"], "unlocks": by_kind["unlock"],
                   "credits": sum(e.credits for e, _ in rows if e.kind == "unlock"),
                   "paid": sum(1 for e, t in rows if e.kind == "pay_done" and t is False),
                   "paid_test": sum(1 for e, t in rows if e.kind == "pay_done" and t),
                   "orders": by_kind["order"],
                   "pass": f"active until {local(u.pass_until):%d %b %Y, %H:%M}" if has_pass(u) else "no active weekly pass"},
        "daily": [(k, daily.get(k, 0)) for k in fill(r, daily.keys())],
        "by_type": [(name, by_kind[k]) for k, name in KINDS.items() if by_kind.get(k)],
        "rows": [[pdf.when(local(e.at)), KINDS.get(e.kind, e.kind), describe(e, t), e.status or "–",
                  pdf.short(e.ref if e.kind != "chat" else None)] for e, t in rows],
        "unlocks": [[ai.RECIPES.get(rid, {}).get("name", rid), pdf.when(local(at)), credit_text(rid), "Open"] for rid, at in opened],
        "payments": [[p.id, pdf.when(local(p.at)), f"{p.rwf:,}", "RWF", PAY_NAMES.get(p.status, p.status.title()),
                      "Test" if p.test else "Real", "Yes" if p.status == "paid" and not p.test else "No"] for p in pays],
        "passes": [[pdf.when(local(e.at)), KINDS[e.kind], pdf.short(e.ref)] for e in passes],
        "notes": tracking_notes(since),
    }
    try:
        out = pdf_file(pdf.personal, data, f"Yumodi_Personal_Activity_Report_{made:%Y-%m-%d}.pdf")
    except HTTPException:
        logged(s, u, "personal", ref, filters, "pdf", len(rows), "failed")
        raise
    logged(s, u, "personal", ref, filters, "pdf", len(rows))
    return out


@router.get("/admin/activity/report")
def admin_pdf(r: Range = Depends(date_range), q: str = Depends(search), sort: str = Query("new", pattern=SORTS),
              u: User = Depends(admin), s: Session = Depends(session)):
    """The dashboard as a document: the same summary function and the same rows as the list and the CSV."""
    made = datetime.now(KIGALI).replace(tzinfo=None)
    ref, filters = reference("A", made), {**range_out(r, q), "sort": sort}
    stmt = events(r, who=people(q), sort=sort)
    if (total := count_of(s, stmt)) > PDF_LIMIT:
        logged(s, u, "platform", ref, filters, "pdf", total, "too_big")
    rows = every_row(s, stmt)
    tests = test_payments(s, rows)
    sm = platform(s, r, q)
    groups = sm["payment_groups"]
    money = [[f"{PAY_NAMES.get(g['status'], g['status'].title())}, {'test mode' if g['test'] else 'real'}", f"{g['count']:,}",
              f"{g['rwf']:,}", "Yes" if g["status"] == "paid" and not g["test"] else "No"] for g in groups]
    data = {
        "ref": ref, "made": made, "period": period_text(r), "filters": filters_text(r, q, sort),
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
    try:
        out = pdf_file(pdf.platform, data, f"Yumodi_Platform_Activity_Report_{made:%Y-%m-%d}.pdf")
    except HTTPException:
        logged(s, u, "platform", ref, filters, "pdf", len(rows), "failed")
        raise
    logged(s, u, "platform", ref, filters, "pdf", len(rows))
    return out
