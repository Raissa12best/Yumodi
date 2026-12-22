"""Tests of the activity log, the admin dashboard and My activity: right counts, right people, nothing leaked."""
import csv
import threading
import io
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError

from conftest import new_code
from yumodi import activity, db, grant
from yumodi.db import Event, Payment, SessionLocal

RID = "isombe"


def letters() -> str:
    """A unique search word with no digits: digits in a search also match phone numbers, on purpose."""
    return "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:8])


def kinds(user) -> list[str]:
    with SessionLocal() as s:
        return [e.kind for e in s.scalars(select(Event).where(Event.user_id == user.me["id"]).order_by(Event.id))]


def named(user, name: str):
    assert user.patch("/me", json={"name": name}).status_code == 200
    return user


@pytest.fixture
def boss(user):
    assert grant.main([user.me["phone"]]) == 0
    return user


def add_event(user, kind: str, at: datetime, **k):
    with SessionLocal() as s:
        s.add(Event(user_id=user.me["id"], kind=kind, at=at, **k))
        s.commit()


# ---- Tracking ----
def test_joining_and_logging_in_are_recorded(user):
    assert kinds(user) == ["join", "login"]


def test_a_wrong_code_records_no_login(api, user):
    code = new_code(api, user.me["phone"])["test_code"]
    wrong = "000000" if code != "000000" else "111111"
    assert api.post("/login", json={"phone": user.me["phone"], "code": wrong}).status_code == 401
    assert kinds(user) == ["join", "login"]


def test_unlock_is_recorded_once_with_its_credits(user):
    user.post(f"/unlock/{RID}")
    user.post(f"/unlock/{RID}")  # already open: nothing new happens
    with SessionLocal() as s:
        ev = s.scalars(select(Event).where(Event.user_id == user.me["id"], Event.kind == "unlock")).all()
    assert [(e.ref, e.credits) for e in ev] == [(RID, 5)]


def test_a_refused_unlock_records_nothing(user):
    for rid in ("isombe", "githeri"):
        user.post(f"/unlock/{rid}")
    assert user.post("/unlock/chapati").status_code == 402  # 10 credits spent, nothing left
    assert kinds(user).count("unlock") == 2


def test_payment_events_are_never_doubled(user):
    p = user.post("/payments", json={"bundle": "family"}).json()
    for _ in range(3):  # the Mobile Money answer may arrive more than once
        user.post(f"/payments/{p['id']}/confirm")
    assert kinds(user)[2:] == ["pay_start", "pay_done"]


def test_weekly_pass_start_and_renewal(user):
    for _ in range(2):
        p = user.post("/payments", json={"bundle": "week"}).json()
        user.post(f"/payments/{p['id']}/confirm")
    assert [k for k in kinds(user) if k.startswith("pass")] == ["pass_start", "pass_renew"]


def test_a_pass_unlock_uses_no_credits(user):
    p = user.post("/payments", json={"bundle": "week"}).json()
    user.post(f"/payments/{p['id']}/confirm")
    user.post(f"/unlock/{RID}")
    with SessionLocal() as s:
        assert s.scalar(select(Event.credits).where(Event.user_id == user.me["id"], Event.kind == "unlock")) == 0


def test_chat_keeps_language_and_topic_but_never_the_words(user):
    user.post("/chat", json={"text": "Mfite ibishyimbo n'ibirayi"})
    with SessionLocal() as s:
        e = s.scalar(select(Event).where(Event.user_id == user.me["id"], Event.kind == "chat"))
    assert e.tag == "rw" and "ibishyimbo" not in f"{e.ref}{e.tag}{e.status}{e.key}"


def test_tracking_failure_never_breaks_the_action(user, monkeypatch):
    def broken(**_):
        raise RuntimeError("database full")
    monkeypatch.setattr(activity, "Event", broken)
    r = user.post(f"/unlock/{RID}")
    assert r.status_code == 200 and r.json()["credits"] == 5
    assert user.get(f"/recipes/{RID}").json()["open"]


# ---- Admin access ----
ADMIN = ["/admin/summary", "/admin/activity", "/admin/activity.csv"]


@pytest.mark.parametrize("path", ADMIN)
def test_admin_reports_need_an_admin(api, user, path):
    assert api.get(path).status_code == 401
    assert user.get(path).status_code == 403


@pytest.mark.parametrize("path", ADMIN)
def test_admins_can_open_the_reports(boss, path):
    assert boss.get(path).status_code == 200


def test_removing_the_role_closes_the_reports_at_once(boss):
    assert grant.main([boss.me["phone"], "--remove"]) == 0
    assert boss.get("/admin/summary").status_code == 403


def other(api):
    """A second person, separate from the `user` fixture."""
    phone = f"0789{uuid.uuid4().int % 10**6:06d}"
    code = api.post("/login/code", json={"phone": phone}).json()["test_code"]
    return {"Authorization": "Bearer " + api.post("/login", json={"phone": phone, "code": code}).json()["token"]}


def test_the_app_knows_who_is_an_admin(api, boss):
    assert boss.get("/me").json()["admin"] and not api.get("/me", headers=other(api)).json()["admin"]


@pytest.mark.parametrize("query", ["period=custom", "period=custom&from=2026-03-05&to=2026-03-01", "period=decade",
                                   "kind=hack", "status=hack", "group=hack", "size=1000", "page=0", "sort=phone",
                                   "q=" + "x" * 41, "period=custom&from=1900-01-01&to=2026-01-01"])
def test_bad_filters_are_refused(boss, query):
    assert boss.get("/admin/activity?" + query).status_code == 422


# ---- Filters, search, paging ----
def test_dates_follow_rwanda_time(boss, user):
    q = named(user, f"Dates {letters()}").get("/me").json()["name"]
    add_event(user, "login", datetime(2026, 3, 1, 21, 30))  # 23:30 in Kigali: still 1 March
    add_event(user, "login", datetime(2026, 3, 1, 22, 30))  # 00:30 in Kigali: already 2 March
    one = boss.get(f"/admin/activity?period=custom&from=2026-03-01&to=2026-03-01&q={q}").json()
    two = boss.get(f"/admin/activity?period=custom&from=2026-03-02&to=2026-03-02&q={q}").json()
    assert (one["total"], two["total"]) == (1, 1)
    assert two["rows"][0]["at"] == "2026-03-01T22:30:00Z"


def test_today_includes_what_just_happened(boss, user):
    q = named(user, f"Today {letters()}").get("/me").json()["name"]
    assert boss.get(f"/admin/activity?period=today&q={q}").json()["total"] == 2  # join and login


def test_kind_status_and_search_filters(boss, user):
    q = named(user, f"Filter {letters()}").get("/me").json()["name"]
    p = user.post("/payments", json={"bundle": "starter"}).json()
    user.post(f"/payments/{p['id']}/confirm")
    get = lambda extra: boss.get(f"/admin/activity?period=all&q={q}&{extra}").json()  # noqa: E731
    assert [r["kind"] for r in get("kind=login")["rows"]] == ["login"]
    assert [r["kind"] for r in get("status=waiting")["rows"]] == ["pay_start"]
    assert [r["kind"] for r in get("status=paid")["rows"]] == ["pay_done"]
    local = "0" + user.me["phone"][4:]  # typed the Rwandan way: 078...
    assert get("")["total"] == boss.get(f"/admin/activity?period=all&q={local}").json()["total"] == 4
    assert boss.get("/admin/activity?period=all&q=nobody-has-this-name").json()["total"] == 0


def test_rows_mask_the_phone_and_explain_the_event(boss, user):
    q = named(user, f"Mask {letters()}").get("/me").json()["name"]
    row = boss.get(f"/admin/activity?period=all&q={q}&kind=join").json()["rows"][0]
    assert row["user"]["phone"] == user.me["phone"][:6] + "***" + user.me["phone"][-4:]
    assert user.me["phone"] not in str(row) and row["text"] == "Joined Yumodi with a phone number"


def test_paging_and_sorting(boss, user):
    q = named(user, f"Pages {letters()}").get("/me").json()["name"]
    for n in range(12):
        add_event(user, "login", datetime(2026, 2, 1) + timedelta(hours=n))
    url = f"/admin/activity?period=custom&from=2026-02-01&to=2026-02-01&q={q}&size=5"
    first, last = boss.get(url + "&page=1").json(), boss.get(url + "&page=3").json()
    assert (first["total"], first["pages"], len(first["rows"]), len(last["rows"])) == (12, 3, 5, 2)
    newest, oldest = first["rows"][0]["at"], boss.get(url + "&sort=old").json()["rows"][0]["at"]
    assert newest == "2026-02-01T11:00:00Z" and oldest == "2026-02-01T00:00:00Z"


# ---- Summary ----
def card(summary, key):
    return next(c["value"] for c in summary["cards"] if c["key"] == key)


def test_test_mode_and_waiting_payments_are_never_revenue(boss, user):
    q = named(user, f"Money {letters()}").get("/me").json()["name"]
    p = user.post("/payments", json={"bundle": "family"}).json()
    user.post(f"/payments/{p['id']}/confirm")  # approved, but test mode
    s = boss.get(f"/admin/summary?period=all&q={q}").json()
    assert (card(s, "paid"), card(s, "revenue")) == (0, 0)
    with SessionLocal() as db_:  # stands in for real Mobile Money records
        db_.add_all([Payment(id=str(uuid.uuid4()), user_id=user.me["id"], bundle="family", rwf=2500, status="paid", test=False),
                     Payment(id=str(uuid.uuid4()), user_id=user.me["id"], bundle="week", rwf=2500, status="waiting", test=False)])
        db_.commit()
    s = boss.get(f"/admin/summary?period=all&q={q}").json()
    assert (card(s, "paid"), card(s, "revenue")) == (1, 2500)
    assert {"key": "paid (test)", "count": 1} in s["charts"]["payments"]


def test_summary_counts_one_person(boss, user):
    q = named(user, f"Count {letters()}").get("/me").json()["name"]
    user.post(f"/unlock/{RID}")
    user.post("/chat", json={"text": "how much are beans"})
    s = boss.get(f"/admin/summary?period=7d&q={q}").json()
    assert [card(s, k) for k in ("users", "new", "active", "unlocks", "credits")] == [1, 1, 1, 1, 5]
    assert {"key": "en", "name": "English", "count": 1} in s["charts"]["languages"]
    assert len(s["charts"]["activity"]) == 7 and sum(d["events"] for d in s["charts"]["activity"]) == 4
    assert s["charts"]["recipes"][0]["key"] == RID and s["tracking_since"]


def test_charts_stay_empty_rather_than_invent_data(boss):
    s = boss.get("/admin/summary?period=custom&from=2021-01-01&to=2021-01-03&q=nobody-has-this-name").json()
    assert all(c["value"] == 0 for c in s["cards"]) and s["charts"]["moods"] == s["charts"]["recipes"] == []
    assert [d["events"] for d in s["charts"]["activity"]] == [0, 0, 0]


# ---- CSV ----
def test_csv_follows_the_filters_masks_phones_and_blocks_formulas(boss, user):
    tag = letters()
    named(user, f"=HYPERLINK(\"http://x\",\"{tag}\")")
    r = boss.get(f"/admin/activity.csv?period=all&q={tag}&kind=join")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="yumodi-activity-all-time.csv"'
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert len(rows) == 2 and rows[1][3] == "Account created"
    assert rows[1][1].startswith("'=") and rows[1][2].startswith("'+250") and user.me["phone"] not in r.text


# ---- Database upgrade ----
def test_upgrade_keeps_old_data(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:  # the tables as they were before activity tracking
        c.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, phone VARCHAR(16) UNIQUE NOT NULL, name VARCHAR(60) "
                       "NOT NULL, prefs JSON NOT NULL, credits INTEGER NOT NULL, pass_until DATETIME, created DATETIME NOT NULL)"))
        c.execute(text("CREATE TABLE payments (id VARCHAR(36) PRIMARY KEY, user_id INTEGER NOT NULL, bundle VARCHAR(10) "
                       "NOT NULL, rwf INTEGER NOT NULL, status VARCHAR(10) NOT NULL, at DATETIME NOT NULL)"))
        c.execute(text("INSERT INTO users VALUES (1, '+250781234567', 'Ama', '{}', 7, NULL, '2026-01-01 10:00:00')"))
        c.execute(text("INSERT INTO payments VALUES ('p1', 1, 'family', 2500, 'paid', '2026-01-02 10:00:00')"))
    assert sorted(db.upgrade(eng)) == ["payments.test", "users.role", "users.status"]
    assert db.upgrade(eng) == []  # running it again changes nothing
    with eng.connect() as c:
        assert c.execute(text("SELECT phone, name, credits, role, status FROM users")).one() == ("+250781234567", "Ama", 7, "user", "active")
        assert c.execute(text("SELECT status, rwf, test FROM payments")).one() == ("paid", 2500, 1)
        assert c.execute(text("SELECT count(*) FROM events")).scalar() == 0


def test_upgrade_keeps_sellers_whatsapp_numbers_but_hides_them(tmp_path):
    """Sellers who registered before the switch keep their number, but it stays private until they turn it on."""
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    db.upgrade(eng)
    with eng.begin() as c:  # the sellers table as it was before the switch
        c.execute(text("DROP TABLE sellers"))
        c.execute(text("CREATE TABLE sellers (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE, business VARCHAR(60) NOT NULL, "
                       "market_id INTEGER NOT NULL, stall VARCHAR(60) NOT NULL, whatsapp VARCHAR(16) NOT NULL, hours VARCHAR(60) NOT NULL, "
                       "delivers BOOLEAN NOT NULL, fee INTEGER NOT NULL, areas VARCHAR(120) NOT NULL, status VARCHAR(10) NOT NULL, "
                       "demo BOOLEAN NOT NULL, created DATETIME NOT NULL)"))
        c.execute(text("INSERT INTO sellers VALUES (1, 1, 'Old stall', 1, '', '+250781234567', '', 0, 0, '', 'verified', 0, "
                       "'2026-01-01 10:00:00')"))
    # the storefront columns came later and are added in the same way
    assert db.upgrade(eng) == [f"sellers.{c}" for c in ("whatsapp_public", "about", "city", "district", "sector", "pickup")]
    with eng.connect() as c:
        assert c.execute(text("SELECT whatsapp, whatsapp_public, pickup FROM sellers")).one() == ("+250781234567", 0, 1)


# ---- My activity ----
def test_my_activity_shows_my_own_history(user):
    user.post(f"/unlock/{RID}")
    d = user.get("/me/activity?period=all").json()
    assert [r["kind"] for r in d["rows"]] == ["unlock", "login", "join"] and d["kinds"]["unlock"] == "Recipe unlocked"
    assert d["rows"][0]["text"].endswith(": 5 credits") and d["joined"] and d["tracking_since"]


def test_my_activity_never_shows_someone_else(api, user):
    stranger = other(api)
    api.post(f"/unlock/{RID}", headers=stranger)
    sid = api.get("/me", headers=stranger).json()["id"]
    for extra in ("", f"&user_id={sid}", f"&id={sid}", f"&user={sid}"):  # trying to point at the stranger
        rows = user.get("/me/activity?period=all" + extra).json()["rows"]
        assert [r["kind"] for r in rows] == ["login", "join"]
    for q in ("0789", "Isombe", "unlocked", sid):  # a search only ever looks through the person's own rows
        assert user.get(f"/me/activity?period=all&q={q}").json()["rows"] == []
    assert user.get(f"/me/activity/{sid}").status_code == 404  # no route takes a person's id


def test_my_activity_needs_a_login(api):
    assert api.get("/me/activity").status_code == 401


def test_my_activity_has_no_admin_numbers_or_phone_numbers(user):
    d = user.get("/me/activity?period=all").json()
    assert not {"cards", "charts"} & d.keys() and all("user" not in r for r in d["rows"])
    assert user.me["phone"] not in str(d)


def test_my_activity_filters_and_pages(user):
    for n in range(7):
        add_event(user, "login", datetime(2026, 4, 1) + timedelta(hours=n))
    base = "/me/activity?period=custom&from=2026-04-01&to=2026-04-01"
    first = user.get(base + "&size=5").json()
    assert (first["total"], first["pages"], len(first["rows"])) == (7, 2, 5)
    assert len(user.get(base + "&size=5&page=2").json()["rows"]) == 2
    assert user.get("/me/activity?period=all&kind=join").json()["total"] == 1
    assert user.get("/me/activity?period=all&status=paid").json()["total"] == 0
    assert user.get("/me/activity?period=custom&from=2026-04-02&to=2026-04-01").status_code == 422


def test_an_empty_history_is_fine(user):
    d = user.get("/me/activity?period=custom&from=2021-01-01&to=2021-01-31").json()
    assert (d["total"], d["rows"], d["pages"]) == (0, [], 1)


# ---- Several servers starting at once ----
@pytest.fixture
def blank_db(tmp_path):
    """An empty database of the kind the tests run on: a file for SQLite, a new database for PostgreSQL."""
    if db.engine.dialect.name == "sqlite":
        yield f"sqlite:///{tmp_path / 'start.db'}"
        return
    name = "start_" + uuid.uuid4().hex[:8]
    with db.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql(f"CREATE DATABASE {name}")
    yield db.engine.url.set(database=name).render_as_string(hide_password=False)
    with db.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql(f"DROP DATABASE {name} WITH (FORCE)")


def start_together(url: str, servers: int = 6) -> tuple[list, list]:
    errors, added, ready = [], [], threading.Barrier(servers)

    def start():
        eng = create_engine(url, connect_args={"timeout": 30} if url.startswith("sqlite") else {})
        ready.wait()
        try:
            added.append(db.upgrade(eng))
        except Exception as e:  # noqa: BLE001 - collected and checked below
            errors.append(repr(e))
        finally:
            eng.dispose()
    threads = [threading.Thread(target=start) for _ in range(servers)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return errors, added


def old_release(url: str) -> None:
    """A database as the release before activity tracking left it: no events table, no role or test column."""
    eng = create_engine(url)
    db.Base.metadata.create_all(eng)
    with eng.begin() as c:
        c.exec_driver_sql("DROP TABLE events")
        c.exec_driver_sql("ALTER TABLE users DROP COLUMN role")
        c.exec_driver_sql("ALTER TABLE payments DROP COLUMN test")
        c.exec_driver_sql("INSERT INTO users (phone, name, prefs, credits, created) VALUES ('+250781234567', 'Ama', '{}', 7, '2026-01-01 10:00:00')")
    eng.dispose()


def test_servers_starting_together_on_an_empty_database(blank_db):
    errors, added = start_together(blank_db)
    assert errors == [] and len(added) == 6
    eng = create_engine(blank_db)
    assert {"users", "payments", "events"} <= set(inspect(eng).get_table_names())
    eng.dispose()


def test_servers_starting_together_on_an_old_database(blank_db):
    old_release(blank_db)
    errors, added = start_together(blank_db)
    assert errors == []
    assert sorted(x for a in added for x in a) == ["payments.test", "users.role"]  # each column added exactly once
    eng = create_engine(blank_db)
    with eng.connect() as c:
        assert c.execute(text("SELECT phone, credits, role FROM users")).one() == ("+250781234567", 7, "user")
    eng.dispose()


def test_a_failed_upgrade_changes_nothing(blank_db, monkeypatch):
    old_release(blank_db)
    monkeypatch.setitem(db.ADDED, "payments", {"test": "BOOLEAN NOT NULL DEFAULT TRUE", "broken": "NOT A TYPE ((("})
    eng = create_engine(blank_db)
    with pytest.raises(DBAPIError):  # the broken column type is refused by the database
        db.upgrade(eng)
    have = inspect(eng)
    assert "events" not in have.get_table_names()  # the table made before the failure was undone too
    assert "role" not in {c["name"] for c in have.get_columns("users")}
    monkeypatch.undo()
    assert sorted(db.upgrade(eng)) == ["payments.test", "users.role"]
    eng.dispose()


# ---- Sorting and payment dates ----
def test_sorting_by_activity_follows_the_names_people_see(boss, user):
    q = named(user, f"Sort {letters()}").get("/me").json()["name"]
    user.post(f"/unlock/{RID}")
    user.post("/chat", json={"text": "how much are beans"})
    p = user.post("/payments", json={"bundle": "week"}).json()
    user.post(f"/payments/{p['id']}/confirm")
    url = f"/admin/activity?period=all&q={q}&sort=type"
    shown = [r["type"] for r in boss.get(url).json()["rows"]]
    assert shown == sorted(shown) and shown[0] == "Account created" and shown[-1] == "Weekly pass started"
    # by code it would start "chat", "join"…: Asked Yumodi before Account created
    assert [r["kind"] for r in boss.get(url).json()["rows"]] != sorted(r["kind"] for r in boss.get(url).json()["rows"])
    csv_types = [r[3] for r in csv.reader(io.StringIO(boss.get(url.replace("/activity?", "/activity.csv?")).text.lstrip("\ufeff")))][1:]
    assert csv_types == shown
    paged = [r["type"] for n in (1, 2) for r in boss.get(url + f"&size=5&page={n}").json()["rows"]]
    assert paged == shown  # pages continue the same order


def test_payment_numbers_say_they_are_dated_by_start(boss):
    s = boss.get("/admin/summary?period=all").json()
    assert s["payments_dated_by"] == "started"
    notes = {c["key"]: c["note"] for c in s["cards"]}
    assert "started" in notes["paid"] and "started" in notes["revenue"]
