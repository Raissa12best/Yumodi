"""Tests of what must never break: safety, money, login, privacy, and the AI answers."""
import io
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pytest

os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.mkdtemp()) / 'test.db'}"
os.environ["YUMODI_ENV"] = "dev"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from yumodi import ai, main  # noqa: E402

main.LIMITS.clear()  # request limits are checked on their own below
WEEK = date.today().isoformat()
_n = iter(range(1, 9999))


@pytest.fixture(scope="session")
def api():
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def user(api):
    phone = f"078{next(_n):07d}"
    code = api.post("/login/code", json={"phone": phone}).json()["test_code"]
    r = api.post("/login", json={"phone": phone, "code": code}).json()
    api_headers = {"Authorization": f"Bearer {r['token']}"}

    class U:
        me = r["me"]

        def __getattr__(self, verb):
            return lambda url, **k: getattr(api, verb)(url, headers=api_headers, **k)
    return U()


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
    assert not bad & {d["id"] for d in plan["days"] if d}
    for text in ("peanut stew", "milk and eggs", "fish and beef", "chapati", "pork"):
        assert not bad & {r["id"] for r in user.post("/chat", json={"text": text}).json()["recipes"]}
    assert not bad & {r["id"] for r in user.get(f"/plan/{WEEK}/swap/0").json()}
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
    for budget in (8000, 20000, 60000):
        user.patch("/me", json={"budget": budget, "people": 4, "moods": ["comfort", "quick"]})
        p = user.post(f"/plan/{WEEK}", json={}).json()
        ids = [d["id"] for d in p["days"] if d]
        assert p["total"] <= budget and len(ids) == len(set(ids))


def test_plan_costs_follow_the_number_of_people(user):
    user.patch("/me", json={"people": 7})
    p = user.post(f"/plan/{WEEK}", json={}).json()
    assert p["total"] == sum(d["cost"]["rwf"] for d in p["days"] if d)
    assert all(d["cost"]["rwf"] == ai.recipe_cost(d["id"], 7)["rwf"] for d in p["days"] if d)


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


def test_delete_account_removes_everything(user):
    user.post("/pantry", json={"foods": ["tomato"]})
    user.post(f"/plan/{WEEK}", json={})
    assert user.delete("/me").json()["ok"]
    assert user.get("/me").status_code == 401


def test_request_limit(api):
    main.LIMITS["/try/match"] = 3
    try:
        codes = [api.post("/try/match", json={}).status_code for _ in range(5)]
        assert codes == [200, 200, 200, 429, 429]
    finally:
        main.LIMITS.clear()
        main._hits.clear()
