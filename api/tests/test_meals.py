"""Tests of the daily meals (breakfast, lunch and dinner), their costs from labelled prices, the pantry, the shopping
list, and the admin's price history tools (CSV, coverage, published prices)."""
from datetime import date, timedelta

import pytest

from test_market import admin_of, person, stall
from yumodi import ai, meals, prices
from yumodi.db import Plan, SessionLocal

WEEK = (date.today() - timedelta(days=date.today().weekday())).isoformat()
SLOTS = ("breakfast", "lunch", "dinner")
TODAY = str(date.today() - timedelta(days=1))  # a date that is never in the future in Kigali either


@pytest.fixture
def boss(api):
    return admin_of(api)


def seen(boss, food, rwf, unit="kg", market="Kimironko", observed=TODAY, source="Test visit", **kw):
    r = boss.post("/admin/observations", json={"food": food, "market": market, "rwf": rwf, "unit": unit, "observed": observed,
                                               "source": source, **kw})
    # Tests share one database: the same price from an earlier test is already there (duplicates are refused).
    assert r.status_code == 200 or r.json()["detail"] == "This price is already in the history.", r.text


def put(user, day, meal, recipe):
    r = user.put(f"/plan/{WEEK}", json={"day": day, "meal": meal, "recipe": recipe})
    assert r.status_code == 200, r.text
    return r.json()


def line(meal, food):
    return next(ln for ln in meal["cost"]["lines"] if ln["food"] == food)


# ---- Three meals a day -------------------------------------------------------------------------------------------
def test_every_day_has_a_breakfast_a_lunch_and_a_dinner(user):
    p = user.post(f"/plan/{WEEK}", json={}).json()
    assert len(p["days"]) == 7
    for d in p["days"]:
        assert all(d[slot] and d[slot]["slot"] == slot for slot in SLOTS)
        assert d["breakfast"]["id"] in meals.BREAKFAST and {d["lunch"]["id"], d["dinner"]["id"]} <= set(meals.MAINS)
        assert len({d[s]["id"] for s in SLOTS}) == 3  # three different dishes in one day


def test_a_meal_shows_what_people_need_to_decide(user):
    m = user.post(f"/plan/{WEEK}", json={}).json()["days"][0]["lunch"]
    for k in ("name", "minutes", "people", "swaps", "cost"):
        assert k in m
    assert {"value", "to_buy", "per_serving", "priced", "of", "complete", "missing", "lines"} <= set(m["cost"])
    assert all({"text", "grams", "have", "buy", "rwf", "price", "missing"} <= set(ln) for ln in m["cost"]["lines"])


def test_day_and_week_totals_add_up_the_meals(user):
    p = user.post(f"/plan/{WEEK}", json={}).json()
    for d in p["days"]:
        assert d["value"] == sum(d[s]["cost"]["value"] for s in SLOTS)
        assert d["to_buy"] == sum(d[s]["cost"]["to_buy"] for s in SLOTS)
        assert d["left"] == d["budget"] - d["to_buy"]
    assert p["value"] == sum(d["value"] for d in p["days"]) and p["to_buy"] == sum(d["to_buy"] for d in p["days"])


def test_the_daily_budget_is_the_persons_own_or_a_seventh_of_the_week(user):
    user.patch("/me", json={"budget": 21000})
    assert user.post(f"/plan/{WEEK}", json={}).json()["day_budget"] == 3000
    user.patch("/me", json={"day_budget": 4500})
    assert user.get(f"/plan/{WEEK}").json()["days"][0]["budget"] == 4500


def test_a_plan_made_before_breakfast_and_lunch_existed_still_opens(user):
    with SessionLocal() as s:
        s.add(Plan(user_id=user.me["id"], week=WEEK, days=[{"recipe": "isombe", "mood": "comfort", "rwf": 0}] + [None] * 6))
        s.commit()
    d = user.get(f"/plan/{WEEK}").json()["days"]
    assert d[0]["dinner"]["id"] == "isombe" and d[0]["breakfast"] is None and d[1]["dinner"] is None


# ---- Costs from labelled prices ----------------------------------------------------------------------------------
def test_ingredient_and_meal_costs_follow_the_price_and_the_quantity(api, boss, user):
    seen(boss, "eggplant", 2000)
    seen(boss, "cassava_leaves", 1000)
    user.patch("/me", json={"people": 4})
    m = put(user, 0, "dinner", "isombe")["days"][0]["dinner"]  # isombe: 600 g cassava leaves, 300 g eggplant, for 4
    eg = line(m, "eggplant")
    assert (eg["grams"], eg["rwf"], eg["price"]["kind"], eg["price"]["per_kg"]) == (300, 600, "manual", 2000)
    assert line(m, "cassava_leaves")["rwf"] == 600
    assert m["cost"]["value"] == sum(ln["rwf"] or 0 for ln in m["cost"]["lines"])
    assert m["cost"]["per_serving"] == round(m["cost"]["value"] / 4)
    user.patch("/me", json={"people": 8})
    assert line(user.get(f"/plan/{WEEK}").json()["days"][0]["dinner"], "eggplant")["rwf"] == 1200  # twice the people


def test_food_at_home_lowers_what_to_buy_but_not_what_the_meal_is_worth(api, boss, user):
    seen(boss, "eggplant", 2000)
    put(user, 0, "dinner", "isombe")
    user.post("/pantry", json={"foods": ["eggplant"]})
    assert user.patch("/pantry/eggplant", json={"grams": 100}).status_code == 200
    eg = line(user.get(f"/plan/{WEEK}").json()["days"][0]["dinner"], "eggplant")
    assert (eg["rwf"], eg["have"], eg["buy"], eg["buy_rwf"]) == (600, 100, 200, 400)
    user.patch("/pantry/eggplant", json={"grams": None})  # "some, amount not given": counted as enough
    eg = line(user.get(f"/plan/{WEEK}").json()["days"][0]["dinner"], "eggplant")
    assert (eg["buy"], eg["buy_rwf"], eg["rwf"]) == (0, 0, 600)


def test_food_at_home_is_not_counted_twice_across_meals(api, boss, user):
    seen(boss, "eggplant", 2000)
    put(user, 0, "lunch", "isombe")
    put(user, 0, "dinner", "eggplant-stew")
    user.post("/pantry", json={"foods": ["eggplant"]})
    user.patch("/pantry/eggplant", json={"grams": 300})
    d = user.get(f"/plan/{WEEK}").json()["days"][0]
    assert line(d["lunch"], "eggplant")["buy"] == 0  # lunch comes first and uses the 300 g at home
    stew = line(d["dinner"], "eggplant")
    assert stew["have"] == 0 and stew["buy"] == stew["grams"]


def test_an_ingredient_without_a_price_is_shown_as_missing_not_free(user):
    no_price = next(r for r in meals.MAINS if any(i["food"] and i["food"] not in ai.BASIC and i["grams"] and i["food"] not in ai.PRICE
                                                     for i in ai.RECIPES[r]["ingredients"]))
    m = put(user, 0, "dinner", no_price)["days"][0]["dinner"]
    gaps = [ln for ln in m["cost"]["lines"] if ln["missing"] == "No price yet"]
    assert gaps and all(ln["rwf"] is None and ln["price"] is None for ln in gaps)
    assert m["cost"]["complete"] is False and m["cost"]["priced"] < m["cost"]["of"]


def test_historical_survey_prices_are_never_called_current(user):
    rice = prices.entry("rice", ai.PRICE["rice"]["now"], "kg", "historical", "WFP", ai.PRICE["rice"]["surveyed"], "survey")
    assert (rice["label"], rice["current"]) == ("Historical survey", False)
    with SessionLocal() as s:
        b = prices.book(s, ["sorghum"])  # no seller or admin price in a fresh database: only the survey
    assert b["sorghum"]["kind"] == "historical" and not b["sorghum"]["current"]


def test_seller_prices_and_reference_prices_stay_apart(api, boss):
    seen(boss, "garlic", 5000)
    stall(api, boss, prices=(("garlic", 4000, "kg"),))
    d = api.get("/market/food/garlic").json()
    assert any(o["rwf"] == 4000 for o in d["offers"])
    assert {r["kind"] for r in d["references"]} <= set(prices.KINDS) - {"seller"}
    assert any(r["kind"] == "manual" and r["rwf"] == 5000 for r in d["references"])
    assert d["estimate"]["kind"] in ("seller", "manual") and d["estimate"]["label"] == prices.KINDS[d["estimate"]["kind"]]


def test_each_market_keeps_its_own_price(api, boss):
    seen(boss, "leek", 600, market="Kimironko", source="Market test")
    seen(boss, "leek", 900, market="Nyabugogo", source="Market test")
    assert {r["rwf"] for r in boss.get("/admin/observations?food=leek&market=Nyabugogo").json()["rows"]} == {900}
    with SessionLocal() as s:  # only this test's prices: other tests may sell leek too
        known = [k for k in prices.candidates(s, ["leek"])["leek"] if k["source"] == "Market test"]
    assert prices.best(known, "Nyabugogo")["rwf"] == 900 and prices.best(known, "Kimironko")["rwf"] == 600


def test_units_turn_into_grams_for_costing():
    assert prices.grams_in("rice", "bag_25kg") == 25000 and prices.grams_in("oil", "jerrycan_20l") == 18400
    assert prices.grams_in("egg", "tray_30") == 30 * ai.FOODS["egg"]["grams"]
    assert prices.grams_in("rice", "bunch") is None  # no usual weight: the price is shown but not used for costing
    assert prices.entry("oil", 55000, "jerrycan_20l", "reported", "x", "2026-04-14", "Kigali")["per_kg"] == round(55000 * 1000 / 18400)


# ---- Replacing meals and days ---------------------------------------------------------------------------------------
def test_replacing_one_meal_keeps_the_other_two(user):
    p = user.post(f"/plan/{WEEK}", json={}).json()
    before = {s: p["days"][3][s]["id"] for s in SLOTS}
    new = next(r for r in meals.MAINS if r not in before.values())
    after = put(user, 3, "lunch", new)["days"][3]
    assert (after["breakfast"]["id"], after["lunch"]["id"], after["dinner"]["id"]) == (before["breakfast"], new, before["dinner"])


def test_a_new_plan_for_one_day_leaves_the_other_days_alone(user):
    p = user.post(f"/plan/{WEEK}", json={}).json()
    keep = [[d[s]["id"] for s in SLOTS] for n, d in enumerate(p["days"]) if n != 2]
    q = user.post(f"/plan/{WEEK}/day/2", json={"shuffle": 1}).json()
    assert [[d[s]["id"] for s in SLOTS] for n, d in enumerate(q["days"]) if n != 2] == keep
    assert all(q["days"][2][s] for s in SLOTS)
    assert user.post(f"/plan/{WEEK}/day/9", json={}).status_code == 422


def test_swap_ideas_fit_the_meal_and_are_not_already_planned(user):
    p = user.post(f"/plan/{WEEK}", json={}).json()
    planned = {d["breakfast"]["id"] for d in p["days"]}
    ideas = user.get(f"/plan/{WEEK}/swap/0?meal=breakfast").json()
    assert all(i["id"] in meals.BREAKFAST and i["id"] not in planned and "plan_cost" in i for i in ideas)
    assert all(i["id"] in meals.MAINS for i in user.get(f"/plan/{WEEK}/swap/0?meal=dinner").json())


# ---- Shopping list ----------------------------------------------------------------------------------------------
def test_the_shopping_list_adds_up_a_food_used_in_several_meals(api, boss, user):
    seen(boss, "eggplant", 2000)
    put(user, 0, "lunch", "isombe")
    put(user, 0, "dinner", "eggplant-stew")
    d = user.get(f"/plan/{WEEK}").json()["days"][0]
    want = line(d["lunch"], "eggplant")["buy"] + line(d["dinner"], "eggplant")["buy"]
    items = {i["food"]: i for i in user.get(f"/plan/{WEEK}/shopping?day=0").json()["items"]}
    assert items["eggplant"]["grams"] == want and len(items["eggplant"]["meals"]) == 2
    assert items["eggplant"]["rwf"] == line(d["lunch"], "eggplant")["buy_rwf"] + line(d["dinner"], "eggplant")["buy_rwf"]


def test_the_shopping_list_skips_food_at_home_and_lists_it_apart(user):
    put(user, 0, "dinner", "isombe")
    user.post("/pantry", json={"foods": ["eggplant"]})
    s = user.get(f"/plan/{WEEK}/shopping?day=0").json()
    assert "eggplant" not in {i["food"] for i in s["items"]} and "eggplant" in {i["food"] for i in s["at_home"]}
    assert s["total"] == sum(i["rwf"] for i in s["items"] if i["rwf"] is not None)


def test_the_shopping_list_shows_sellers_for_each_food(api, boss, user):
    stall(api, boss, prices=(("eggplant", 700, "kg"),))
    put(user, 0, "dinner", "isombe")
    item = next(i for i in user.get(f"/plan/{WEEK}/shopping?day=0").json()["items"] if i["food"] == "eggplant")
    assert item["sellers"] >= 1 and item["cheapest"]["rwf"] <= 700


# ---- Admin price tools ----------------------------------------------------------------------------------------------
def test_a_csv_of_prices_is_checked_line_by_line_and_saves_nothing_if_one_is_wrong(api, boss):
    head = "food,market,rwf,unit,observed,source\n"
    for bad in ("okra,Kimironko,500,boat,2026-12-01,Visit", "okra,Kimironko,-5,kg,2026-12-01,Visit", "okra,Kimironko,500,kg,2026-13-40,Visit",
                "okra,Kimironko,500,kg,2999-01-01,Visit", "unicorn,Kimironko,500,kg,2026-12-01,Visit", "okra,,500,kg,2026-12-01,Visit"):
        r = boss.post("/admin/observations/import", json={"csv": head + "okra,Kimironko,500,kg,2026-12-01,Visit\n" + bad})
        assert r.status_code == 422 and "line(s) 3" in r.json()["detail"], bad
    assert not boss.get("/admin/observations?food=okra").json()["rows"]


def test_a_csv_import_skips_duplicates_in_the_file_and_already_saved(api, boss):
    body = "food,market,rwf,unit,observed,source,verified,kind\nzucchini,Kimironko,900,kg,2026-12-01,Visit,verified,manual\n" \
           "zucchini,Kimironko,900,kg,2026-12-01,Visit,verified,manual\nzucchini,Nyabugogo,950,kg,2026-12-01,Visit,,\n"
    assert boss.post("/admin/observations/import", json={"csv": body}).json() == {"read": 3, "added": 2, "skipped": 1}
    assert boss.post("/admin/observations/import", json={"csv": body}).json() == {"read": 3, "added": 0, "skipped": 3}
    assert person(api).post("/admin/observations/import", json={"csv": body}).status_code == 403


def test_the_same_observation_twice_is_refused_and_nothing_is_overwritten(api, boss):
    seen(boss, "beetroot", 800)
    r = boss.post("/admin/observations", json={"food": "beetroot", "market": "Kimironko", "rwf": 800, "unit": "kg", "observed": TODAY, "source": "Test visit"})
    assert r.status_code == 422
    seen(boss, "beetroot", 850)
    assert sorted(x["rwf"] for x in boss.get("/admin/observations?food=beetroot").json()["rows"]) == [800, 850]


def test_published_prices_come_in_once_and_are_never_marked_verified(api, boss):
    first = boss.post("/admin/observations/reference").json()
    assert first["added"] + first["skipped"] == first["read"] == len(prices.REFERENCE["prices"])
    assert boss.post("/admin/observations/reference").json()["added"] == 0
    rows = boss.get("/admin/observations?kind=reported").json()["rows"]
    assert rows and all(r["verified"] == "unverified" and r["url"].startswith("https://") and r["label"] == "Published report" for r in rows)


def test_coverage_names_foods_with_missing_or_only_historical_prices(api, boss):
    c = boss.get("/admin/observations/coverage").json()
    states = {f["food"]: f["state"] for f in c["foods"]}
    assert states["mushroom"] == "missing" and states["sorghum"] in ("historical", "ok", "outdated")
    seen(boss, "mushroom", 4000)
    assert {f["food"]: f["state"] for f in boss.get("/admin/observations/coverage").json()["foods"]}["mushroom"] == "ok"
    assert person(api).get("/admin/observations/coverage").status_code == 403


def test_a_pantry_amount_is_only_for_food_in_the_pantry(user):
    assert user.patch("/pantry/rice", json={"grams": 500}).status_code == 404
    user.post("/pantry", json={"foods": ["rice"]})
    assert user.patch("/pantry/rice", json={"grams": -1}).status_code == 422
    assert next(i for i in user.patch("/pantry/rice", json={"grams": 500}).json() if i["food"] == "rice")["grams"] == 500
