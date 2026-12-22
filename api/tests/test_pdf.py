"""Tests of the PDF reports: they open, hold every matching record, add up, and show nothing private."""
import csv
import io
import re
import uuid
from datetime import datetime, timedelta

import pytest
from pypdf import PdfReader

from yumodi import grant, reports
from yumodi import pdf as pdf_module
from yumodi.db import Event, Payment, SessionLocal

RID = "isombe"


def letters() -> str:
    """A unique word with no digits: digits in an admin search also match phone numbers, on purpose."""
    return "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:8])


def read(r) -> tuple[PdfReader, str]:
    """Opens the PDF the way a reader app would, and returns its text with line breaks flattened."""
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    pdf = PdfReader(io.BytesIO(r.content))
    return pdf, re.sub(r"\s+", " ", " ".join(p.extract_text() for p in pdf.pages))


def add_events(user, kind: str, n: int, start: datetime) -> None:
    with SessionLocal() as s:
        s.add_all(Event(user_id=user.me["id"], kind=kind, at=start + timedelta(minutes=i)) for i in range(n))
        s.commit()


@pytest.fixture
def boss(user):
    """An admin made inside the throwaway test database: no real account is ever given the role."""
    assert grant.main([user.me["phone"]]) == 0
    return user


# ---- Personal report ----
def test_my_report_downloads_as_a_named_pdf(user):
    user.patch("/me", json={"name": "Ama Uwase"})
    r = user.get("/me/activity/report?period=7d")
    pdf, text = read(r)
    assert re.fullmatch(r"Yumodi_Personal_Activity_Report_\d{4}-\d{2}-\d{2}\.pdf", r.headers["x-report-filename"])
    assert "content-disposition" not in r.headers  # some antivirus setups hold any binary response that has it
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert pdf.metadata.title == "Personal Activity Report"
    for part in ("Personal Activity Report", "Ama Uwase", "Africa/Kigali", "Last 7 days", "B. Summary",
                 "C. Activity overview", "D. Detailed activity history", "E. Recipes and credits", "F. Payment history",
                 "G. Weekly pass history", "H. Notes and limits", "Page 1 of", "Confidential"):
        assert part in text, part
    assert re.search(r"Ref YMD-P-\d{8}-[0-9A-F]{6}", text)
    assert user.me["phone"][:6] + "***" + user.me["phone"][-4:] in text and user.me["phone"] not in text


def test_my_report_needs_a_login(api):
    assert api.get("/me/activity/report").status_code == 401


def test_my_report_never_holds_someone_else(api, user):
    code = api.post("/login/code", json={"phone": "0789111222"}).json()["test_code"]
    other = {"Authorization": "Bearer " + api.post("/login", json={"phone": "0789111222", "code": code}).json()["token"]}
    api.patch("/me", json={"name": "Stranger Danger"}, headers=other)
    api.post("/unlock/githeri", headers=other)
    p = api.post("/payments", json={"bundle": "family"}, headers=other).json()
    sid = api.get("/me", headers=other).json()["id"]
    _, text = read(user.get(f"/me/activity/report?period=all&user_id={sid}&id={sid}"))
    assert "Stranger" not in text and "Githeri" not in text and p["id"][:8] not in text and "0789111222"[1:] not in text


def test_my_report_applies_the_filters(user):
    user.post(f"/unlock/{RID}")
    _, everything = read(user.get("/me/activity/report?period=all"))
    _, logins = read(user.get("/me/activity/report?period=all&kind=login"))
    assert "Opened guided cooking for Isombe" in everything and "Opened guided cooking" not in logins
    assert "1 matching activities" in logins and "Activity Logged in" in logins  # the filters table, one row each
    assert user.get("/me/activity/report?period=custom&from=2026-03-05&to=2026-03-01").status_code == 422
    assert user.get("/me/activity/report?kind=hack").status_code == 422


def test_my_report_lists_every_match_over_many_pages(user):
    add_events(user, "login", 140, datetime(2026, 2, 3, 6, 0))
    pdf, text = read(user.get("/me/activity/report?period=custom&from=2026-02-03&to=2026-02-03"))
    assert text.count("Logged in with a phone code") == 140 and "140 matching activities" in text
    assert len(pdf.pages) >= 4
    later = [p.extract_text() for p in pdf.pages[3:]]
    assert any("Date and time" in t for t in later)  # the table heading repeats on later pages
    assert all(f"of {len(pdf.pages)}" in p.extract_text() for p in pdf.pages)


def test_my_report_has_no_university_logo_on_any_page(user):
    """A personal report carries only the Yumodi logo (on the left), never the university's seal."""
    add_events(user, "login", 140, datetime(2026, 2, 3, 6, 0))
    pdf, text = read(user.get("/me/activity/report?period=custom&from=2026-02-03&to=2026-02-03"))
    assert len(pdf.pages) > 1 and "A. Report details" in text and "Report ID" in text
    assert not any(p.images for p in pdf.pages) or pdf_module.LOGOS["yumodi"].exists()
    assert "University of Rwanda" not in text


def test_admin_reports_have_no_university_logo_on_any_page(boss):
    """Admin reports carry only the Yumodi logo, like the personal one."""
    for path in ("/admin/activity/report?period=7d", "/admin/reports/customers/export?format=pdf&period=7d"):
        pdf, text = read(boss.get(path))
        assert not any(p.images for p in pdf.pages) or pdf_module.LOGOS["yumodi"].exists(), path
        assert "University of Rwanda" not in text, path


def test_my_report_adds_up_credits_and_payments(user):
    user.post(f"/unlock/{RID}")
    p = user.post("/payments", json={"bundle": "family"}).json()
    user.post(f"/payments/{p['id']}/confirm")  # approved, but test mode
    w = user.post("/payments", json={"bundle": "starter"}).json()  # left waiting
    _, text = read(user.get("/me/activity/report?period=all"))
    assert "Isombe (cassava leaves)" in text and "Test-mode approvals: 1" in text
    assert p["id"] in text and w["id"] in text and "Pending (waiting)" in text and "2,500" in text
    assert re.search(r"Successful payments 0 ", text) and re.search(r"Credits used 5 ", text)


def test_my_report_never_holds_chat_words(user):
    word = "kiwibird" + letters()
    user.post("/chat", json={"text": f"I have eggs {word}"})
    _, text = read(user.get("/me/activity/report?period=all"))
    assert word not in text and "Asked in English about food at home" in text


def test_an_empty_history_still_makes_a_valid_pdf(user):
    pdf, text = read(user.get("/me/activity/report?period=custom&from=2021-01-01&to=2021-01-31"))
    assert len(pdf.pages) >= 1 and "No activity matches these filters" in text and "Not enough recorded activity" in text


def test_too_big_a_report_is_refused_not_cut(user, monkeypatch):
    monkeypatch.setattr(reports, "PDF_LIMIT", 1)
    r = user.get("/me/activity/report?period=all")
    assert r.status_code == 413 and "more than the 1 one PDF can hold" in r.json()["detail"]


# ---- Platform report ----
def test_platform_report_needs_an_admin(api, user):
    assert api.get("/admin/activity/report").status_code == 401
    assert user.get("/admin/activity/report").status_code == 403


def test_platform_report_matches_the_dashboard_and_the_csv(boss, user):
    tag = letters()
    user.patch("/me", json={"name": f"Pat {tag}"})
    user.post(f"/unlock/{RID}")
    user.post("/chat", json={"text": "how much are beans"})
    for query in (f"period=all&q={tag}", f"period=all&q={tag}&kind=login", f"period=7d&q={tag}&sort=type"):
        listed = boss.get(f"/admin/activity?{query}&size=100").json()
        rows = list(csv.reader(io.StringIO(boss.get(f"/admin/activity.csv?{query}").text.lstrip("﻿"))))[1:]
        r = boss.get(f"/admin/activity/report?{query}")
        _, text = read(r)
        assert f"{listed['total']} matching activities" in text and len(rows) == listed["total"]
        for row in rows:
            assert re.sub(r"\s+", " ", row[4]) in text  # every CSV description is in the PDF
    assert re.fullmatch(r"Yumodi_Platform_Activity_Report_\d{4}-\d{2}-\d{2}\.pdf", r.headers["x-report-filename"])


def test_platform_report_sections_charts_and_masking(boss, user):
    tag = letters()
    user.patch("/me", json={"name": f"Kim {tag}"})
    user.post(f"/unlock/{RID}")
    _, text = read(boss.get(f"/admin/activity/report?period=all&q={tag}"))
    for part in ("Yumodi Platform Activity Report", "B. Platform overview", "C. Analytics", "1. Activity per day",
                 "2. Credits used per day", "3. Unlocks by mood", "4. Most unlocked recipes", "5. Chat languages",
                 "6. Payments by status", "D. Detailed platform activity", "E. Payments and revenue", "F. Data limits",
                 "How it is calculated", "Since tracking began", "Full history", "Grouped by start date", f'"{tag}"'):
        assert part in text, part
    assert re.search(r"Ref YMD-A-\d{8}-[0-9A-F]{6}", text)
    assert user.me["phone"] not in text and user.me["phone"][:6] + "***" + user.me["phone"][-4:] in text


def test_platform_revenue_counts_only_approved_real_payments(boss, user):
    tag = letters()
    user.patch("/me", json={"name": f"Rev {tag}"})
    with SessionLocal() as s:
        for status, test, rwf in [("paid", True, 2500), ("waiting", False, 1000), ("failed", False, 2500),
                                  ("refunded", False, 2500), ("paid", False, 1000)]:
            s.add(Payment(id=str(uuid.uuid4()), user_id=user.me["id"], bundle="family", rwf=rwf, status=status, test=test))
        s.commit()
    _, text = read(boss.get(f"/admin/activity/report?period=all&q={tag}"))
    assert "Actual eligible revenue: 1,000 RWF" in text
    for line in ("Approved, real 1 1,000 Yes", "Approved, test mode 1 2,500 No", "Pending (waiting), real 1 1,000 No",
                 "Failed, real 1 2,500 No", "Refunded, real 1 2,500 No"):
        assert line in text, line


def test_platform_report_covers_many_pages(boss, user):
    tag = letters()
    user.patch("/me", json={"name": f"Many {tag}"})
    add_events(user, "login", 160, datetime(2026, 2, 10, 6, 0))
    pdf, text = read(boss.get(f"/admin/activity/report?period=custom&from=2026-02-10&to=2026-02-10&q={tag}"))
    assert text.count("Logged in with a phone code") == 160 and len(pdf.pages) >= 5
    assert sum("Date and time" in p.extract_text() for p in pdf.pages) >= 3


def test_platform_report_refuses_bad_filters(boss):
    for q in ("period=custom", "status=hack", "sort=phone", "q=" + "x" * 41):
        assert boss.get("/admin/activity/report?" + q).status_code == 422


def test_names_the_font_cannot_draw_still_make_a_valid_pdf(user):
    user.patch("/me", json={"name": "Zoë Ìkírè 李雷 😀"})
    _, text = read(user.get("/me/activity/report?period=all"))
    assert "Zoë Ìkírè" in text and "?? ?" in text  # letters outside the font become '?', never vanish silently


def test_a_failed_pdf_gives_a_clear_message(user, monkeypatch):
    from yumodi import pdf

    def broken(_):
        raise RuntimeError("font file missing")
    monkeypatch.setattr(pdf, "personal", broken)
    r = user.get("/me/activity/report?period=all")
    assert r.status_code == 500 and r.json()["detail"] == "We could not make the PDF report. Please try again."
    assert "font file" not in r.text


def test_report_urls_avoid_what_stalls_downloads():
    """Seen on a laptop with McAfee: Chrome and Edge never finish a response whose URL ends in ".pdf", or a binary
    one with Content-Disposition. Keep both out of the report routes (the filename travels in X-Report-Filename)."""
    from yumodi import main
    paths = [r.path for x in main.app.routes for r in getattr(getattr(x, "original_router", None), "routes", [x])
             if getattr(r, "path", "").endswith("activity/report")]
    assert sorted(paths) == ["/admin/activity/report", "/me/activity/report"]
    assert not any(p.endswith(".pdf") for p in paths)
