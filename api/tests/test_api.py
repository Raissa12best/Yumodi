"""Tests of what must never break: safety, money, login, privacy, and the AI answers."""
import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import jwt
import pytest
from PIL import Image

from conftest import new_code
from yumodi import ai, main
from yumodi.config import SECRET
from yumodi.db import now

WEEK = date.today().isoformat()  # the database, client and `user` fixture are in conftest.py


# ---- Login ----
@pytest.mark.parametrize("bad", ["123", "+1 415 555 0100", "0681234567", "", "07812345678"])
def test_only_rwandan_mobile_numbers(api, bad):
    assert api.post("/login/code", json={"phone": bad}).status_code == 422


@pytest.mark.parametrize("good", ["0781230001", "+250 781 230 002", "781230003"])
def test_phone_formats(api, good):
    assert api.post("/login/code", json={"phone": good}).json()["phone"].startswith("+25078123000")


def test_code_cannot_be_guessed(api):
    code = api.post("/login/code", json={"phone": "0799000001"}).json()["test_code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert api.post("/login", json={"phone": "0799000001", "code": wrong}).status_code == 401
    locked = api.post("/login", json={"phone": "0799000001", "code": code})
    assert locked.status_code == 401 and "Too many" in locked.json()["detail"]


def test_code_works_once(api):
    body = {"phone": "0799000002", "code": api.post("/login/code", json={"phone": "0799000002"}).json()["test_code"]}
    assert api.post("/login", json=body).status_code == 200
    assert api.post("/login", json=body).status_code == 401


@pytest.mark.parametrize("path", ["/me", "/home", "/pantry", "/marks", "/payments", "/news", f"/plan/{WEEK}"])
def test_private_pages_need_login(api, path):
    assert api.get(path).status_code == 401
    assert api.get(path, headers={"Authorization": "Bearer fake"}).status_code == 401


# ---- Safety ----
FLAGS = [("peanuts", "nuts"), ("dairy", "milk"), ("gluten", "gluten"), ("fish", "fish"), ("eggs", "egg"),
         ("halal", "pork"), ("vegetarian", "meat"), ("pescatarian", "meat")]


@pytest.mark.parametrize("avoid,flag", FLAGS)
def test_never_suggests_what_a_person_must_avoid(user, avoid, flag):
    user.patch("/me", json={"avoid": [avoid]})
    bad = {r for r, v in ai.RECIPES.items() if flag in v["flags"]}
    assert bad, "the catalogue has recipes with this flag, so the test means something"
    for mood in ai.MOODS:
        assert not bad & {p["id"] for p in user.get(f"/home?mood={mood}").json()["picks"]}
    plan = user.post(f"/plan/{WEEK}", json={}).json()
    assert not bad & {m["id"] for d in plan["days"] for m in (d["breakfast"], d["lunch"], d["dinner"]) if m}
    for text in ("peanut stew", "milk and eggs", "fish and beef", "chapati", "pork"):
        assert not bad & {r["id"] for r in user.post("/chat", json={"text": text}).json()["recipes"]}
    for meal in ("breakfast", "lunch", "dinner"):
        assert not bad & {r["id"] for r in user.get(f"/plan/{WEEK}/swap/0?meal={meal}").json()}
    assert not bad & {r["id"] for r in user.post("/match", json={}).json()}


WORDS = {"nuts": ["peanut", "groundnut"], "fish": ["fish", "crayfish", "shrimp", "sardine"], "egg": ["eggs", "1 egg"],
         "pork": ["pork", "bacon"], "milk": ["milk", "butter", "cream", "cheese"], "gluten": ["wheat", "all-purpose flour", "bread", "chapati"],
         "meat": ["beef", "chicken", "goat", "pork", "lamb"]}


@pytest.mark.parametrize("flag", WORDS)
def test_every_risky_ingredient_is_flagged(flag):
    safe = ("coconut milk", "peanut butter", "groundnut butter", "coconut cream", "nut butter")
    for rid, r in ai.RECIPES.items():
        for i in r["ingredients"]:
            t = i["text"].lower()
            if flag == "milk":
                for s in safe:
                    t = t.replace(s, "")
            if any(w in t for w in WORDS[flag]):
                assert flag in r["flags"], f"{rid}: '{i['text']}' should be flagged {flag}"


# ---- Money ----
def test_unlock_costs_credits_once(user):
    ids = list(ai.RECIPES)
    assert user.me["credits"] == 10
    assert user.post(f"/unlock/{ids[0]}").json()["credits"] == 5
    assert user.post(f"/unlock/{ids[0]}").json()["credits"] == 5
    assert user.post(f"/unlock/{ids[1]}").json()["credits"] == 0
    assert user.post(f"/unlock/{ids[2]}").status_code == 402
    assert user.get("/me").json()["credits"] == 0


def test_many_taps_cannot_spend_twice(user):
    rid = list(ai.RECIPES)[0]
    with ThreadPoolExecutor(8) as pool:
        codes = [r.status_code for r in pool.map(lambda _: user.post(f"/unlock/{rid}"), range(8))]
    assert set(codes) == {200}
    assert user.get("/me").json()["credits"] == 5


def test_credits_never_go_below_zero(user):
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda r: user.post(f"/unlock/{r}"), list(ai.RECIPES)[:8]))
    assert user.get("/me").json()["credits"] == 0
    assert len(user.get("/marks").json()["unlock"]) == 2


def test_payment_counts_once(user):
    pid = user.post("/payments", json={"bundle": "starter"}).json()["id"]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda _: user.post(f"/payments/{pid}/confirm"), range(6)))
    assert user.get("/me").json()["credits"] == 20


def test_cannot_confirm_another_persons_payment(api, user):
    pid = user.post("/payments", json={"bundle": "starter"}).json()["id"]
    code = api.post("/login/code", json={"phone": "0799000003"}).json()["test_code"]
    t = api.post("/login", json={"phone": "0799000003", "code": code}).json()["token"]
    assert api.post(f"/payments/{pid}/confirm", headers={"Authorization": f"Bearer {t}"}).status_code == 404


def test_weekly_pass_opens_everything_free(user):
    rid = list(ai.RECIPES)[3]
    user.post(f"/payments/{user.post('/payments', json={'bundle': 'week'}).json()['id']}/confirm")
    assert user.get(f"/recipes/{rid}").json()["open"]
    assert user.get("/me").json()["credits"] == 10


def test_locked_recipe_does_not_leak_steps(user):
    r = user.get(f"/recipes/{list(ai.RECIPES)[4]}").json()
    assert not r["open"] and len(r["steps"]) == 1 and r["step_count"] > 1 and r["tips"] == []


# ---- AI ----
def test_plan_fits_budget_and_never_repeats(user):
    """Three meals a day never repeat a dish in the week; a budget the known prices allow is kept, and a tight one
    is reported as over (never hidden)."""
    for budget in (8000, 20000, 60000):
        user.patch("/me", json={"budget": budget, "people": 4, "moods": ["comfort", "quick"]})
        p = user.post(f"/plan/{WEEK}", json={}).json()
        for slot in ("breakfast", "lunch", "dinner"):
            ids = [d[slot]["id"] for d in p["days"] if d[slot]]
            assert len(ids) == len(set(ids)) == 7, slot
        assert p["left"] == budget - p["to_buy"] and (p["to_buy"] <= budget or budget < 20000)


def test_plan_costs_follow_the_number_of_people(user):
    user.patch("/me", json={"people": 7})
    p = user.post(f"/plan/{WEEK}", json={}).json()
    assert p["total"] == p["to_buy"] == sum(d["to_buy"] for d in p["days"])
    for d in p["days"]:
        for m in (d["breakfast"], d["lunch"], d["dinner"]):
            k = 7 / (ai.RECIPES[m["id"]]["serves"] or 4)
            want = [round(i["grams"] * k) for i in ai.RECIPES[m["id"]]["ingredients"] if i["food"] not in ai.BASIC and i["grams"]]
            assert [ln["grams"] for ln in m["cost"]["lines"] if ln["grams"] is not None] == want


@pytest.mark.parametrize("path", ["/", "/app", "/static/app.js", "/static/style.css", "/static/font.woff2"])
def test_pages_open(api, path):
    assert api.get(path).status_code == 200


def test_shopping_list_skips_food_at_home(user):
    user.post(f"/plan/{WEEK}", json={})
    first = user.get(f"/plan/{WEEK}/shopping").json()
    food = first["items"][0]["food"]
    user.post("/pantry", json={"foods": [food]})
    assert food not in {i["food"] for i in user.get(f"/plan/{WEEK}/shopping").json()["items"]}
    assert first["total"] == sum(i["rwf"] or 0 for i in first["items"])


@pytest.mark.skipif(not ai.READY, reason="taste model not trained yet")
def test_stars_change_taste(user):
    before = [r["id"] for r in user.post("/match", json={}).json()]
    user.post("/marks", json={"kind": "stars", "item": before[-1], "value": 5})
    user.post("/marks", json={"kind": "stars", "item": before[0], "value": 1})
    after = [r["id"] for r in user.post("/match", json={}).json()]
    assert after.index(before[-1]) < (after.index(before[0]) if before[0] in after else 99)


@pytest.mark.parametrize("text,foods", [
    ("i have eggs and tomatoes", {"egg", "tomato"}), ("mfite amagi n'inyanya", {"egg", "tomato"}),
    ("j'ai des oeufs et des tomates", {"egg", "tomato"}), ("ibishyimbo n'ibirayi", {"beans", "potato"})])
def test_chat_finds_foods_in_three_languages(user, text, foods):
    r = user.post("/chat", json={"text": text}).json()
    assert set(r["understood"]["foods"]) == foods
    assert r["reply"] == "recipes" and all(set(x["have"]) & foods for x in r["recipes"])


def test_chat_respects_budget_and_time(user):
    r = user.post("/chat", json={"text": "cheap meal under 3000 rwf in 45 minutes"}).json()
    assert r["understood"]["budget"] == 3000 and r["understood"]["minutes"] == 45
    assert all(x["cost"]["rwf"] <= 3000 and x["minutes"] <= 45 for x in r["recipes"])


@pytest.mark.skipif(not ai.READY, reason="models not trained yet")
def test_times_never_contradict_the_steps():
    for rid in ai.RECIPES:
        mins, guess = ai.minutes(rid)
        assert not guess or mins >= ai._STEP_TIMES[rid][0], rid
    assert ai.minutes("isombe")[0] >= 60  # its steps say to simmer for one hour
    assert all(ai.waits(r) for r in ("slow-cooked-beans", "goat-brochettes", "githeri"))  # soaked or marinated
    assert not ai.waits("kachumbari")


@pytest.mark.skipif(not ai.READY, reason="models not trained yet")
def test_quick_meals_need_no_overnight_soaking(user):
    assert not any(ai.waits(p["id"]) for p in user.get("/home?mood=quick").json()["picks"])
    assert not any(ai.waits(p["id"]) for p in user.post("/match", json={"minutes": 30}).json())


@pytest.mark.skipif(not ai.READY, reason="models not trained yet")
def test_mood_changes_the_suggestions(user):
    tops = {m: user.get(f"/home?mood={m}").json()["picks"][0]["id"] for m in ai.MOODS}
    assert len(set(tops.values())) >= 4


def test_chat_says_when_it_does_not_understand(user):
    assert user.post("/chat", json={"text": "zxqv wkjh"}).json()["reply"] == "unsure"


def test_chat_model_matches_training_library():
    """The small numpy version must give the same answers as scikit-learn."""
    sk = pytest.importorskip("sklearn.feature_extraction.text")
    import numpy as np
    z = np.load(ai.MODELS / "chat_intent.npz")
    v = sk.TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True, vocabulary=[str(g) for g in z["grams"]])
    v.idf_ = z["idf"].astype(float)
    for t in ("price of qqfood", "ndashaka ikintu gishyushye", "quick dinner", "a", "je veux une salade"):
        s = v.transform([t]) @ z["coef"].T + z["bias"]
        assert ai._INTENT.predict(t)[0] == str(z["classes"][int(s.argmax())])


def test_photo_rejects_files_that_are_not_photos(api):
    assert api.post("/snap", files={"photo": ("a.jpg", b"not a photo")}).status_code == 422
    assert api.post("/snap", files={"photo": ("a.jpg", b"0" * 8_000_010)}).status_code == 413
    huge = io.BytesIO()
    Image.new("1", (20_000, 10_000)).save(huge, "PNG")  # small file, but Pillow refuses its size
    assert api.post("/snap", files={"photo": ("a.png", huge.getvalue())}).status_code == 422


def test_budget_never_counts_a_dish_whose_main_item_has_no_price(user):
    assert not ai.recipe_cost("goat-brochettes", 4)["main"]  # goat meat has no surveyed price
    picks = user.post("/match", json={"budget": 5000}).json()
    assert picks and all(p["cost"]["main"] and p["cost"]["rwf"] <= 5000 for p in picks)


def test_photo_answers(api):
    b = io.BytesIO()
    Image.new("RGB", (400, 300), (200, 40, 30)).save(b, "JPEG")
    r = api.post("/snap", files={"photo": ("a.jpg", b.getvalue())}).json()
    assert all(f["food"] in ai.FOODS and 0 <= f["sure"] <= 1 for f in r["foods"])


# ---- Data honesty ----
def test_every_recipe_credits_its_source():
    assert all(r["credit"]["url"].startswith("https://en.wikibooks.org/") and r["credit"]["writers"] for r in ai.RECIPES.values())


def test_every_cook_has_a_source():
    assert all(c["source"].startswith("https://") and c["source_name"] for c in ai.COOKS["cooks"])


def test_every_dish_picture_exists_and_is_marked_as_ai():
    for rid, r in ai.RECIPES.items():
        assert r["photo"] == f"ai-{rid}" and ai.PHOTOS[r["photo"]]["ai"], rid
        assert (ai.BASE / "static" / "photos" / f"{r['photo']}.jpg").stat().st_size > 5000


def test_every_photo_has_a_licence():
    used = {r["photo"] for r in ai.RECIPES.values() if r["photo"]}
    assert used <= set(ai.PHOTOS)
    assert all(p["license"] and p["source"] for p in ai.PHOTOS.values())


def test_public_pages_can_be_cached(api):
    for path in ("/catalog", "/prices", "/ai/report"):
        r = api.get(path)
        assert r.status_code == 200 and "public" in r.headers["cache-control"]


@pytest.mark.parametrize("path", ["/", "/app", "/admin", "/catalog"])
def test_pages_cannot_be_framed_by_other_sites(api, path):
    assert api.get(path).headers["x-frame-options"] == "DENY"


def delete_account(api, token, body={"confirm": "DELETE"}):
    """DELETE with a body: the test client's delete() cannot send one."""
    return api.request("DELETE", "/me", json=body, headers={"Authorization": "Bearer " + token} if token else {})


def fill_every_table(api, user) -> str:
    """Gives the person at least one row in every table that can hold their data. Returns their order's reference."""
    rid = next(iter(ai.RECIPES))
    assert user.post("/pantry", json={"foods": ["tomato"]}).status_code == 200
    assert user.post(f"/plan/{WEEK}", json={}).status_code == 200
    assert user.post("/marks", json={"kind": "save", "item": rid}).status_code == 200
    assert user.post(f"/unlock/{rid}").status_code == 200
    assert user.post("/chat", json={"text": "beans"}).status_code == 200
    pay = user.post("/payments", json={"bundle": "starter"}).json()["id"]
    assert user.post(f"/payments/{pay}/confirm").status_code == 200
    report = {"market_id": ai.PRICES["markets"][0]["id"], "food": "tomato", "rwf": 500}
    assert user.post("/prices/report", json=report).status_code == 200
    assert "test_code" in new_code(api, user.me["phone"])  # a code still waiting
    assert user.post("/feedback", json={"category": "idea", "message": "More recipes please"}).status_code == 200
    # One person cannot be buyer, seller, cook and admin at once, so the rest is written directly.
    from yumodi.db import (Audit, Listing, Market, Order, OrderKey, Post, PriceChange, Product, ReportLog, Review, Seller,
                           SessionLocal, StockMove, Variant)
    ref = "YO-T" + uuid.uuid4().hex[:8].upper()  # kept orders outlive the account, so each test needs its own
    with SessionLocal() as s:
        uid = user.me["id"]
        x = Seller(user_id=uid, business="Stall", market_id=s.query(Market).first().id, whatsapp=user.me["phone"])
        p = Post(user_id=uid, title="Mine", status="published")
        s.add_all([x, p])
        s.flush()
        s.add_all([Listing(user_id=uid, seller_id=x.id, food="tomato", rwf=800, unit="kg"),
                   PriceChange(user_id=uid, seller_id=x.id, food="tomato", rwf=800, unit="kg"),
                   Order(ref=ref, user_id=uid, seller_id=x.id, seller_name="Stall", lines=[], subtotal=0, total=0,
                         method="delivery", address="KG 11 Ave, house 4", notes="Call me", pay_mode="cash_pickup",
                         contact="Me, +250780000999"),
                   OrderKey(key=f"{uid}:{ref}", user_id=uid, refs=[ref]),
                   Review(user_id=uid, post_id=p.id, stars=5), Audit(user_id=uid, action="test"),
                   ReportLog(user_id=uid, kind="test", ref="T")])
        g = Product(user_id=uid, seller_id=x.id, name="Pot", category="pots")
        s.add(g)
        s.flush()
        v = Variant(user_id=uid, product_id=g.id, label="5 litres", rwf=17000, stock=3)
        s.add(v)
        s.flush()
        s.add(StockMove(user_id=uid, variant_id=v.id, change=3, why="seller"))
        s.commit()
    return ref


def rows_of(user) -> dict[str, int]:
    """How many rows each table holds for this person: by user_id, by id for the account, by phone for login codes."""
    from sqlalchemy import func, select

    from yumodi.db import Base, SessionLocal
    owner = {"users": "id", "codes": "phone"}
    with SessionLocal() as s:
        return {name: s.scalar(select(func.count()).select_from(t).where(
                    t.c[owner.get(name, "user_id")] == (user.me["phone"] if name == "codes" else user.me["id"])))
                for name, t in Base.metadata.tables.items() if name in owner or "user_id" in t.c}


def test_delete_account_removes_everything(api, user):
    fill_every_table(api, user)
    before = rows_of(user)
    # A new table must be added here on purpose, so its deletion is tested too.
    assert set(before) == {"users", "codes", "pantry", "marks", "plans", "payments", "events", "price_reports", "sellers",
                           "listings", "price_history", "orders", "posts", "reviews", "feedback", "audit", "report_history",
                           "order_keys", "products", "variants", "stock_moves"}
    assert all(before.values()), before  # every table really held this person's data, so "0 after" means something
    assert delete_account(api, user.token).json()["ok"]
    assert user.get("/me").status_code == 401
    assert not any(rows_of(user).values()), rows_of(user)


def test_deleting_an_account_keeps_orders_and_audit_lines_without_the_person(api, user):
    """Sellers keep their orders and invoice numbers, admins keep the audit trail; the person's details go."""
    from sqlalchemy import select

    from yumodi.db import Audit, Order, SessionLocal, User
    ref = fill_every_table(api, user)
    assert delete_account(api, user.token).json()["ok"]
    with SessionLocal() as s:
        o = s.scalar(select(Order).where(Order.ref == ref))
        gone = s.get(User, o.user_id)
        assert (gone.phone, gone.name, o.address, o.notes, o.contact, o.seller_id) == ("deleted", "Deleted account", "", "", "", None)
        assert s.scalar(select(Audit).where(Audit.user_id == gone.id, Audit.action == "test"))
    # The placeholder is not a person: it cannot log in and is not counted as an account.
    assert api.post("/login/code", json={"phone": "deleted"}).status_code == 422


def test_two_deleted_accounts_share_one_placeholder(api, user):
    from sqlalchemy import func, select

    from yumodi.db import SessionLocal, User
    code = api.post("/login/code", json={"phone": "0788800021"}).json()["test_code"]
    other = api.post("/login", json={"phone": "0788800021", "code": code}).json()["token"]
    assert delete_account(api, user.token).status_code == delete_account(api, other).status_code == 200
    with SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(User).where(User.phone == "deleted")) == 1


def test_a_failed_deletion_keeps_the_whole_account(api, user, monkeypatch):
    from sqlalchemy.orm import Session
    fill_every_table(api, user)
    before = rows_of(user)

    def broken(self):
        raise RuntimeError("disk full")
    monkeypatch.setattr(Session, "commit", broken)
    with pytest.raises(RuntimeError):
        delete_account(api, user.token)
    monkeypatch.undo()
    assert rows_of(user) == before
    assert user.get("/me").status_code == 200


def test_deletion_does_not_depend_on_database_cascades(api, user):
    from sqlalchemy import event

    from yumodi import db
    if not db.SQLITE:
        pytest.skip("only SQLite can switch foreign keys off")
    fill_every_table(api, user)

    def no_foreign_keys(conn, _):
        conn.execute("PRAGMA foreign_keys=OFF")
    event.remove(db.engine, "connect", db._speed_up)
    event.listen(db.engine, "connect", no_foreign_keys)
    db.engine.dispose()  # every new connection now has foreign keys off, as in an old or badly set-up database
    try:
        assert delete_account(api, user.token).json()["ok"]
        assert not any(rows_of(user).values()), rows_of(user)
    finally:
        event.remove(db.engine, "connect", no_foreign_keys)
        event.listen(db.engine, "connect", db._speed_up)
        db.engine.dispose()


def test_the_app_database_enforces_foreign_keys():
    from sqlalchemy import text

    from yumodi.db import SQLITE, SessionLocal
    if not SQLITE:
        pytest.skip("PostgreSQL always enforces them")
    with SessionLocal() as s:
        assert s.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_expired_tokens_are_refused(api, user):
    from yumodi.account import stamp
    old = jwt.encode({"sub": str(user.me["id"]), "iat": stamp(now()), "exp": now() - timedelta(seconds=1)}, SECRET, "HS256")
    assert api.get("/me", headers={"Authorization": "Bearer " + old}).status_code == 401
    assert delete_account(api, old).status_code == 401
    assert user.get("/me").status_code == 200


def test_a_deleted_accounts_token_never_opens_the_next_new_account(api):
    def join(phone):
        code = api.post("/login/code", json={"phone": phone}).json()["test_code"]
        return api.post("/login", json={"phone": phone, "code": code}).json()
    old = join("0788800001")  # the newest account, so SQLite hands its number to the next one
    gone = {"Authorization": "Bearer " + old["token"]}
    assert delete_account(api, old["token"]).status_code == 200
    new = join("0788800002")
    assert api.get("/me", headers=gone).status_code == 401
    assert api.get("/me", headers={"Authorization": "Bearer " + new["token"]}).json()["phone"] == "+250788800002"


@pytest.mark.parametrize("body", [{"confirm": "delete"}, {"confirm": " DELETE "}, {"confirm": ""}, {"confirm": "DELET"}, {}, None])
def test_deleting_an_account_needs_the_word_delete(api, user, body):
    assert delete_account(api, user.token, body).status_code == 422
    assert user.get("/me").status_code == 200


def test_deleting_an_account_needs_a_code_entered_in_the_last_ten_minutes(api, user):
    from yumodi.account import stamp
    from yumodi.db import SessionLocal, User
    with SessionLocal() as s:  # the account is a day old, and its token was made 20 minutes ago
        s.get(User, user.me["id"]).created = now() - timedelta(days=1)
        s.commit()
    old = jwt.encode({"sub": str(user.me["id"]), "iat": stamp(now() - timedelta(minutes=20)),
                      "exp": now() + timedelta(days=1)}, SECRET, "HS256")
    r = delete_account(api, old)
    assert r.status_code == 403 and "new code" in r.json()["detail"]
    assert user.get("/me").status_code == 200
    code = new_code(api, user.me["phone"])["test_code"]
    fresh = api.post("/login", json={"phone": user.me["phone"], "code": code}).json()["token"]
    assert delete_account(api, fresh).status_code == 200


def test_deleting_removes_only_the_account_in_the_token(api, user):
    code = api.post("/login/code", json={"phone": "0788800009"}).json()["test_code"]
    other = api.post("/login", json={"phone": "0788800009", "code": code}).json()
    sent = {"confirm": "DELETE", "id": other["me"]["id"], "sub": str(other["me"]["id"]), "phone": other["me"]["phone"]}
    assert delete_account(api, user.token, sent).status_code == 200
    assert user.get("/me").status_code == 401
    assert api.get("/me", headers={"Authorization": "Bearer " + other["token"]}).json()["id"] == other["me"]["id"]


def test_deleting_twice_or_without_login_is_refused(api, user):
    assert delete_account(api, None).status_code == 401
    assert delete_account(api, user.token).status_code == 200
    assert delete_account(api, user.token).status_code == 401


def test_tokens_without_an_issue_time_are_refused(api, user):
    old = jwt.encode({"sub": str(user.me["id"]), "exp": now() + timedelta(days=1)}, SECRET, "HS256")
    assert user.get("/me").status_code == 200
    assert api.get("/me", headers={"Authorization": "Bearer " + old}).status_code == 401


def test_request_limit(api):
    main.LIMITS["/try/match"] = 3
    try:
        codes = [api.post("/try/match", json={}).status_code for _ in range(5)]
        assert codes == [200, 200, 200, 429, 429]
    finally:
        main.LIMITS.clear()
        main._hits.clear()
