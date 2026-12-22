"""Tests of filtered reports: My activity and the admin Reports page. What the page counts and lists, the PDF and the
CSV must be the same records for the same filters, every one of them, never one page or a silently dropped filter."""
import csv
import io
import re
import uuid
from datetime import datetime, timedelta

import pytest
from pypdf import PdfReader

from test_market import admin_of, order, person, stall, step
from test_shop import buy, shop
from yumodi import activity, ai, exports
from yumodi.db import Event, Order, Payment, ReportLog, SessionLocal

RID = "isombe"


def words() -> str:
    """A unique word with no digits: digits in a person search also match phone numbers, on purpose."""
    return "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:8])


def text_of(r) -> str:
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and "content-disposition" not in r.headers
    return re.sub(r"\s+", " ", " ".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages))


def rows_of(r) -> list[list[str]]:
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv") and r.text.startswith("﻿")
    return list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))


def add(user_id: int, kind: str, at: datetime, **k):
    with SessionLocal() as s:
        s.add(Event(user_id=user_id, kind=kind, at=at, **k))
        s.commit()


def real_order(x, buyer_id: int, total: int, pay: str = "paid", status: str = "delivered", at: datetime | None = None,
               test: bool = False, source: str = "") -> str:
    """Stands in for an order outside test mode (the test server only makes test-mode orders), as the existing tests
    stand in for real Mobile Money payments."""
    ref = "YT-" + uuid.uuid4().hex[:8].upper()
    with SessionLocal() as s:
        s.add(Order(ref=ref, user_id=buyer_id, seller_id=x.sid, seller_name="Test stall", lines=[{"food": "tomato", "qty": 1,
                    "unit": "kg", "rwf": total, "total": total}], subtotal=total, total=total, method="pickup",
                    pay_mode="cash_pickup", pay_status=pay, pay_source=source, status=status, test=test, **({"at": at} if at else {})))
        s.commit()
    return ref


@pytest.fixture
def boss(api):
    return admin_of(api)


# ---- My activity: filters, search, sort, every export the same ---------------------------------------------------
def my_rows(user, query: str) -> tuple[dict, list[list[str]], str]:
    listed = user.get(f"/me/activity?{query}&size=100").json()
    return listed, rows_of(user.get(f"/me/activity.csv?{query}"))[1:], text_of(user.get(f"/me/activity/report?{query}"))


def test_my_csv_pdf_and_screen_hold_the_same_records(user):
    user.post(f"/unlock/{RID}")
    user.post("/chat", json={"text": "how much are beans"})
    for query in ("period=all", "period=all&kind=unlock", "period=all&group=ai", "period=all&q=isombe", "period=7d&sort=old",
                  "period=all&group=recipes&q=cassava&sort=type"):
        listed, rows, text = my_rows(user, query)
        assert len(rows) == listed["total"] and f"{listed['total']} matching activities" in text, query
        assert [r[2] for r in rows] == [r["text"] for r in listed["rows"]], query  # same rows, same order
        for r in rows:
            assert re.sub(r"\s+", " ", r[2]) in text


def test_my_filters_narrow_by_type_group_status_and_words(user):
    user.post(f"/unlock/{RID}")
    p = user.post("/payments", json={"bundle": "starter"}).json()
    user.post(f"/payments/{p['id']}/confirm")
    kinds = lambda q: [r["kind"] for r in user.get(f"/me/activity?period=all&{q}").json()["rows"]]  # noqa: E731
    assert kinds("kind=login") == ["login"]
    assert sorted(kinds("group=money")) == ["pay_done", "pay_start"]
    assert kinds("status=paid") == ["pay_done"] and kinds("status=waiting") == ["pay_start"]
    assert kinds("q=isombe") == ["unlock"] and kinds("q=ISOMBE") == ["unlock"]  # in the words the screen shows
    assert kinds("group=money&status=paid") == ["pay_done"]  # filters are applied together
    assert kinds("group=money&q=isombe") == [] and kinds("q=nothing-like-this") == []


def test_my_sort_orders_the_screen_and_the_files_alike(user):
    for n in range(3):
        add(user.me["id"], "login", datetime(2026, 5, 1, 6) + timedelta(hours=n))
    q = "period=custom&from=2026-05-01&to=2026-05-01"
    new, old = (user.get(f"/me/activity?{q}&sort={s}").json()["rows"] for s in ("new", "old"))
    assert [r["at"] for r in new] == [r["at"] for r in old][::-1]
    assert [r[0] for r in rows_of(user.get(f"/me/activity.csv?{q}&sort=old"))[1:]] == ["2026-05-01 08:00", "2026-05-01 09:00", "2026-05-01 10:00"]
    assert "oldest first" in text_of(user.get(f"/me/activity/report?{q}&sort=old"))


def test_my_exports_hold_records_beyond_the_page_shown(user):
    for n in range(30):
        add(user.me["id"], "login", datetime(2026, 6, 2, 6) + timedelta(minutes=n))
    q = "period=custom&from=2026-06-02&to=2026-06-02"
    page = user.get(f"/me/activity?{q}&size=5").json()
    assert (page["total"], len(page["rows"]), page["pages"]) == (30, 5, 6)
    assert len(rows_of(user.get(f"/me/activity.csv?{q}"))) == 31
    assert text_of(user.get(f"/me/activity/report?{q}")).count("Logged in with a phone code") == 30


def test_my_custom_dates_follow_rwanda_days(user):
    add(user.me["id"], "login", datetime(2026, 7, 9, 21, 59))  # 23:59 in Kigali, 9 July
    add(user.me["id"], "login", datetime(2026, 7, 9, 22, 0))  # 00:00 in Kigali, 10 July
    one = rows_of(user.get("/me/activity.csv?period=custom&from=2026-07-09&to=2026-07-09"))[1:]
    two = rows_of(user.get("/me/activity.csv?period=custom&from=2026-07-10&to=2026-07-10"))[1:]
    assert [r[0] for r in one] == ["2026-07-09 23:59"] and [r[0] for r in two] == ["2026-07-10 00:00"]
    assert "Custom dates: 09 Jul 2026" in text_of(user.get("/me/activity/report?period=custom&from=2026-07-09&to=2026-07-09"))


def test_cleared_filters_show_everything_again(user):
    user.post(f"/unlock/{RID}")
    narrow = user.get("/me/activity?period=all&kind=login").json()["total"]
    cleared = user.get("/me/activity?period=all").json()["total"]
    assert (narrow, cleared) == (1, 3) and len(rows_of(user.get("/me/activity.csv?period=all"))) == 4
    text = text_of(user.get("/me/activity/report?period=all"))
    assert "Recipes and credits" in text and "Activity all types" in text and "Status any" in text


def test_a_filtered_personal_pdf_says_what_it_left_out(user):
    user.post(f"/unlock/{RID}")
    text = text_of(user.get("/me/activity/report?period=all&kind=login"))
    assert "Left out because a type, status or search filter is on" in text and "Payment history" not in text
    assert re.search(r"Recipes unlocked 0 ", text) and re.search(r"Matching activities 1 ", text)  # from the matching rows


def test_my_empty_report_says_nothing_matches(user):
    q = "period=custom&from=2021-01-01&to=2021-01-31&q=nothing"
    assert rows_of(user.get(f"/me/activity.csv?{q}")) == [["Time (Rwanda, UTC+2)", "Activity", "Description", "Status",
                                                           "Credits used", "Payment mode", "Reference"]]
    assert "No activity matches these filters" in text_of(user.get(f"/me/activity/report?{q}"))


def test_my_csv_needs_a_login_and_never_holds_someone_else(api, user):
    assert api.get("/me/activity.csv").status_code == 401
    stranger = person(api, "Stranger " + words())
    stranger.post("/unlock/githeri")
    body = user.get(f"/me/activity.csv?period=all&user_id={stranger.me['id']}&q=githeri").text
    assert "Githeri" not in body and "Stranger" not in body and stranger.me["phone"][4:] not in body


def test_my_report_history_is_mine_alone(api, user, boss):
    user.get("/me/activity.csv?period=all&kind=login")
    user.get("/me/activity/report?period=7d")
    mine = user.get("/me/report-history").json()
    assert [(h["format"], h["status"]) for h in mine] == [("pdf", "made"), ("csv", "made")]
    assert mine[1]["filters"]["kind"] == "login" and mine[1]["records"] == 1 and re.fullmatch(r"YMD-P-\d{8}-[0-9A-F]{6}", mine[1]["ref"])
    assert person(api).get("/me/report-history").json() == []  # another person sees none of them
    assert all(h["kind"] != "personal" for h in boss.get("/admin/report-history").json())  # nor do admins


def test_deleting_my_account_deletes_my_report_history(api, user):
    user.get("/me/activity.csv?period=all")
    uid = user.me["id"]
    gone = api.request("DELETE", "/me", json={"confirm": "DELETE"}, headers={"Authorization": "Bearer " + user.token})
    assert gone.status_code == 200, gone.text
    with SessionLocal() as s:
        assert s.query(ReportLog).filter(ReportLog.kind == "personal", ReportLog.user_id == uid).count() == 0


def test_new_periods_are_rwanda_dates(user, monkeypatch):
    monkeypatch.setattr(activity, "today", lambda: datetime(2026, 12, 22).date())
    r = user.get("/me/activity?period=30d").json()["range"]
    assert (r["from"], r["to"]) == ("2026-11-23", "2026-12-22")
    r = user.get("/me/activity?period=year").json()["range"]
    assert (r["from"], r["to"]) == ("2026-01-01", "2026-12-22")
    assert activity.span("30d").start == datetime(2026, 11, 22, 22, 0)  # midnight in Kigali is 22:00 UTC the day before


# ---- Admin Activity: the CSV is no longer cut, and it is in the history ---------------------------------------------
def test_platform_csv_is_refused_when_too_big_never_cut(boss, monkeypatch):
    from yumodi import reports
    monkeypatch.setattr(reports, "CSV_LIMIT", 1)
    r = boss.get("/admin/activity.csv?period=all")
    assert r.status_code == 413 and "more than the 1 one CSV can hold" in r.json()["detail"]
    last = boss.get("/admin/report-history").json()[0]
    assert (last["kind"], last["format"], last["status"]) == ("platform", "csv", "too_big") and last["records"] > 1


def test_platform_exports_are_in_the_history_with_their_counts(boss, user):
    name = "Hist " + words()
    user.patch("/me", json={"name": name})
    rows = rows_of(boss.get(f"/admin/activity.csv?period=all&q={name}&group=security"))[1:]
    h = boss.get("/admin/report-history").json()[0]
    assert (h["kind"], h["format"], h["records"], h["filters"]["group"]) == ("platform", "csv", len(rows), "security") and len(rows) == 1
    text_of(boss.get(f"/admin/activity/report?period=all&q={name}"))
    assert boss.get("/admin/report-history").json()[0]["format"] == "pdf"


# ---- Admin reports: one list for the page, the PDF and the CSV --------------------------------------------------------
def view(boss, kind: str, query: str = "", **k) -> dict:
    r = boss.get(f"/admin/reports/{kind}?{query}", **k)
    assert r.status_code == 200, r.text
    return r.json()


def export(boss, kind: str, query: str, fmt: str):
    return boss.get(f"/admin/reports/{kind}/export?format={fmt}&{query}")


def same_everywhere(boss, kind: str, query: str, key: int = 1) -> tuple[dict, list[list[str]], str]:
    """The page's count, the CSV's rows and the PDF's rows agree; the column `key` is looked for in the PDF."""
    page = view(boss, kind, query + "&size=100")
    rows = rows_of(export(boss, kind, query, "csv"))
    text = text_of(export(boss, kind, query, "pdf"))
    assert rows[0] == page["heads"] and len(rows) - 1 == page["total"], query
    assert f"{page['total']:,} matching records" in text, query
    flat = text.replace(" ", "")  # a long reference wraps onto two lines in the PDF's table
    for r in rows[1:]:
        assert r[key].replace(" ", "") in flat, (query, r[key])
    return page, rows[1:], text


def test_every_admin_report_needs_an_admin(api, user):
    for path in ["/admin/reports", *(f"/admin/reports/{k}" for k in exports.REPORTS),
                 *(f"/admin/reports/{k}/export?format=pdf" for k in exports.REPORTS)]:
        assert api.get(path).status_code == 401, path
        assert user.get(path).status_code == 403, path


def test_every_admin_report_opens_and_exports(boss):
    spec = boss.get("/admin/reports").json()
    assert {r["key"] for r in spec["reports"]} == set(exports.REPORTS) and "Platform performance" in spec["missing"][0]
    for k in exports.REPORTS:
        page = view(boss, k, "period=all")
        assert page["total"] == len(rows_of(export(boss, k, "period=all", "csv"))) - 1, k
        assert "C. Detailed records" in text_of(export(boss, k, "period=all", "pdf")), k


def test_orders_report_applies_seller_status_and_payment_together(api, boss):
    x, buyer = stall(api, boss), person(api, "Buyer " + words())
    paid = real_order(x, buyer.me["id"], 5000)
    real_order(x, buyer.me["id"], 7000, pay="unpaid", status="new")
    real_order(x, buyer.me["id"], 9000, pay="refunded", status="cancelled")
    q = f"period=all&seller={x.sid}"
    assert view(boss, "orders", q)["total"] == 3
    page, rows, _ = same_everywhere(boss, "orders", q + "&status=delivered&pay=paid")
    assert [r[1] for r in rows] == [paid] and page["total"] == 1
    assert view(boss, "orders", q + "&status=open")["total"] == 1
    assert view(boss, "orders", q + "&status=delivered&pay=unpaid")["total"] == 0  # never one filter only
    cards = {c["label"]: c["value"] for c in view(boss, "orders", q)["summary"]}
    assert (cards["Paid value, real"], cards["Refunded, real"], cards["Matching orders"]) == (5000, 9000, 3)


def test_orders_report_finds_a_customer_and_lists_every_page(api, boss):
    x, name = stall(api, boss), "Many " + words()
    buyer = person(api, name)
    for n in range(12):
        real_order(x, buyer.me["id"], 1000 + n)
    q = f"period=all&customer={name}"
    small = view(boss, "orders", q + "&size=5&page=3")
    assert (small["total"], small["pages"], len(small["rows"])) == (12, 3, 2)
    _, rows, text = same_everywhere(boss, "orders", q, key=1)
    assert len(rows) == 12 and buyer.me["phone"] not in text and buyer.me["phone"][:6] + "***" in rows[0][3]


def test_payments_report_keeps_simulated_and_test_money_out_of_revenue(api, boss, user):
    tag = words()
    user.patch("/me", json={"name": "Pay " + tag})
    x = stall(api, boss)
    sim = order(user, x, pay="mtn").json()[0]["ref"]
    assert user.post(f"/orders/{sim}/simulate", json={"result": "paid"}).json()["pay_source"] == "simulated"
    real_order(x, user.me["id"], 4000)
    real_order(x, user.me["id"], 1500, pay="refunded", status="cancelled")
    real_order(x, user.me["id"], 2000, pay="failed", status="new")
    with SessionLocal() as s:
        s.add_all([Payment(id=str(uuid.uuid4()), user_id=user.me["id"], bundle="family", rwf=2500, status="paid", test=False),
                   Payment(id=str(uuid.uuid4()), user_id=user.me["id"], bundle="family", rwf=2500, status="paid", test=True),
                   Payment(id=str(uuid.uuid4()), user_id=user.me["id"], bundle="week", rwf=2500, status="waiting", test=False)])
        s.commit()
    q = f"period=all&customer=Pay {tag}"
    page, rows, text = same_everywhere(boss, "payments", q, key=2)
    cards = {c["label"]: c["value"] for c in page["summary"]}
    assert (cards["Yumodi revenue"], cards["Seller sales confirmed"], cards["Refunds"]) == (2500, 4000, 1500)
    assert (cards["Gross successful, real"], cards["Net after refunds"]) == (8000, 6500)
    assert cards["Test mode and simulated"] == 2500 + 1600  # tomato 800 x 2: simulated; the test-mode credits
    assert (cards["Failed"], cards["Not paid yet"]) == (1, 1)
    counted = {r[2]: (r[7], r[8]) for r in rows}
    assert counted[sim] == ("Simulated in test mode", "Not counted")
    assert "Seller sales" in text and "Confirmed by the seller" in text
    only = view(boss, "payments", q + "&source=orders&pay=paid&mode=real")
    assert only["total"] == 1 and only["rows"][0][-1] == "4,000"


def test_payments_dates_and_statuses_combine(api, boss, user):
    tag = words()
    user.patch("/me", json={"name": "Days " + tag})
    x = stall(api, boss)
    real_order(x, user.me["id"], 3000, at=datetime(2026, 3, 1, 21, 30))  # 23:30 in Kigali on 1 March
    real_order(x, user.me["id"], 4000, at=datetime(2026, 3, 1, 22, 30))  # 00:30 in Kigali on 2 March
    q = f"customer=Days {tag}&pay=paid&period=custom"
    assert [r[-1] for r in view(boss, "payments", q + "&from=2026-03-01&to=2026-03-01")["rows"]] == ["3,000"]
    assert [r[-1] for r in view(boss, "payments", q + "&from=2026-03-02&to=2026-03-02")["rows"]] == ["4,000"]
    _, rows, text = same_everywhere(boss, "payments", q + "&from=2026-03-01&to=2026-03-02", key=2)
    assert [r[0] for r in rows] == ["2026-03-02 00:30", "2026-03-01 23:30"]
    assert "Custom dates: 01 Mar 2026 to 02 Mar 2026" in text


def test_customer_report_filters_by_person_role_and_status(api, boss):
    name = "Cust " + words()
    a, b = person(api, name), person(api, name)
    assert boss.post(f"/admin/customers/{b.me['id']}", json={"status": "suspended", "reason": "Test only"}).status_code == 200
    q = f"period=all&q={name}"
    assert view(boss, "customers", q)["total"] == 2
    page, rows, _ = same_everywhere(boss, "customers", q + "&status=suspended&role=user", key=0)
    assert page["total"] == 1 and rows[0][3] == "Suspended" and a.me["phone"] not in str(rows)
    assert view(boss, "customers", q + "&status=suspended&role=admin")["total"] == 0
    assert view(boss, "customers", q + "&type=active")["total"] == 2  # both joined and logged in today
    assert view(boss, "customers", "period=custom&from=2021-01-01&to=2021-01-02&type=active&q=" + name)["total"] == 0


def test_seller_and_stock_reports_follow_their_filters(api, boss, user):
    x, _, v = shop(api, boss)
    q = f"period=all&seller={x.sid}"
    first = view(boss, "stock", q)
    assert first["total"] >= 1 and all(r[6] == "Set by the seller" for r in first["rows"])
    ref = buy(user, x, v["3 litres"], qty=2).json()[0]["ref"]
    assert step(x, ref, "confirmed").status_code == 200  # confirming takes the stock
    page, rows, _ = same_everywhere(boss, "stock", q + "&type=order", key=1)
    assert page["total"] == 1 and rows[0][5] == "-2" and rows[0][7] == ref  # a plain negative number, not text
    cards = {c["label"]: c["value"] for c in page["summary"]}
    assert cards["Units taken by orders"] == 2
    assert view(boss, "stock", q + "&category=produce")["total"] == 0
    s = view(boss, "sellers", "period=all&q=Test stall&status=verified")
    assert s["total"] >= 1 and all(r[3] == "Verified" for r in s["rows"])


def test_recipe_and_ai_reports_count_what_was_recorded(boss, user):
    tag = words()
    user.patch("/me", json={"name": "Chef " + tag})
    user.post(f"/unlock/{RID}")
    user.post("/marks", json={"kind": "save", "item": RID})
    user.post("/chat", json={"text": "how much are beans"})
    rec = view(boss, "recipes", "period=today&q=isombe")  # other tests may have opened other isombe dishes today
    row = next(r for r in rec["rows"] if r[0] == ai.RECIPES[RID]["name"])
    assert row[2] != "0" and row[3] != "0" and all("isombe" in r[0].lower() for r in rec["rows"])
    chats = view(boss, "ai", f"period=today&q=Chef {tag}&lang=en")
    assert chats["total"] == 1 and chats["rows"][0][3] == "English"
    assert view(boss, "ai", f"period=today&q=Chef {tag}&lang=fr")["total"] == 0


def test_security_report_lists_accounts_logins_and_admin_actions(api, boss):
    name = "Sec " + words()
    x = person(api, name)
    page, rows, _ = same_everywhere(boss, "security", f"period=today&q={name}", key=4)
    assert sorted(r[4] for r in rows) == ["Account created", "Logged in"]
    assert view(boss, "security", f"period=today&q={name}&type=login")["total"] == 1
    boss.post(f"/admin/customers/{x.me['id']}", json={"status": "suspended", "reason": "Security test"})
    acts = view(boss, "security", "period=today&type=admin")["rows"]
    assert any("account suspended" in r[4] and "Security test" in r[5] for r in acts)


def test_admin_report_filters_are_checked_never_dropped(boss):
    for q, why in [("seller=1", "cannot be filtered by seller"), ("hack=1", "cannot be filtered by hack"),
                   ("status=lost", "Order status: please choose"), ("seller=999999", "Seller: please choose"),
                   ("period=7d&from=2026-01-01", "only with Custom dates"), ("period=custom&from=2026-02-30&to=2026-03-01", "Dates look like"),
                   ("q=" + "x" * 41, "at most 40"), ("sort=phone", "Choose an order"), ("status=new&status=paid", "only once")]:
        kind = "customers" if q == "seller=1" else "orders"
        r = boss.get(f"/admin/reports/{kind}?{q}")
        assert r.status_code == 422 and why in r.json()["detail"], (q, r.text)
    assert boss.get("/admin/reports/nothing").status_code == 404
    assert boss.get("/admin/reports/orders/export").status_code == 422  # a format must be chosen


def test_empty_admin_reports_still_make_both_files(boss):
    q = "period=custom&from=2021-01-01&to=2021-01-02&q=nobody-like-this"
    assert rows_of(export(boss, "orders", q, "csv"))[1:] == []
    text = text_of(export(boss, "orders", q, "pdf"))
    assert "No records match these filters" in text and "0 matching records" in text and "A. Filters used" in text


def test_admin_pdf_shows_the_filters_summary_and_footer(api, boss):
    x = stall(api, boss)
    real_order(x, person(api).me["id"], 2500)
    r = export(boss, "orders", f"period=all&seller={x.sid}&pay=paid&sort=total", "pdf")
    text = text_of(r)
    for part in ("Marketplace Sales & Orders Report", "A. Filters used", "Seller Test stall", "Payment status Paid",
                 "Order biggest total first", "B. Summary", "Paid value, real 2,500 RWF", "C. Detailed records",
                 "D. Notes on the data", "Signing officials", "Page 1 of", "Confidential", "Africa/Kigali"):
        assert part in text, part
    assert re.fullmatch(r"Yumodi_Marketplace_Sales_Orders_Report_\d{4}-\d{2}-\d{2}\.pdf", r.headers["x-report-filename"])
    assert re.search(r"Ref YMD-ORD-\d{8}-[0-9A-F]{6}", text)
    h = boss.get("/admin/report-history").json()[0]
    assert (h["kind"], h["format"], h["records"], h["filters"]["seller"], h["filters"]["pay"]) == ("orders", "pdf", 1, str(x.sid), "paid")


def test_admin_csv_keeps_numbers_and_blocks_formulas(api, boss):
    x = stall(api, boss)
    buyer = person(api, '=HYPERLINK("http://x","' + words() + '")')
    ref = real_order(x, buyer.me["id"], 1234567)
    rows = rows_of(export(boss, "orders", f"period=all&q={ref}", "csv"))
    head, row = rows[0], rows[1]
    assert row[head.index("Total (RWF)")] == "1234567" and row[head.index("Buyer")].startswith("'=")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", row[0])


def test_a_too_big_admin_report_is_refused_and_recorded(boss, monkeypatch):
    monkeypatch.setattr(exports, "PDF_LIMIT", 0)
    r = export(boss, "security", "period=all", "pdf")
    assert r.status_code == 413 and "one PDF can hold" in r.json()["detail"]
    assert boss.get("/admin/report-history").json()[0]["status"] == "too_big"


def test_a_step_of_the_order_shows_in_the_reports_at_once(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    assert step(x, ref, "confirmed").status_code == 200
    rows = view(boss, "orders", f"period=today&q={ref}&status=confirmed")["rows"]
    assert len(rows) == 1 and rows[0][7] == "Confirmed" and rows[0][10].startswith("Test mode")  # never data from before
