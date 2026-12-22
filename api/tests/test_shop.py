"""Tests of the product catalogue (food and kitchen goods, variants, stock), storefronts, checkout with products,
simulated payments, delivery steps, the price history, and the demo database's safety."""
import os
import sqlite3
import subprocess
import sys
import uuid
from contextlib import closing
from pathlib import Path

import pytest

from test_market import admin_of, order, person, stall, step
from yumodi import demo, market
from yumodi.db import PriceSeen, SessionLocal, StockMove, Variant

POT = {"name": "Cooking pot", "category": "pots", "unit": "piece", "about": "Aluminium pot with a lid.",
       "specs": {"Material": "Aluminium"}, "variants": [{"label": "3 litres", "rwf": 12000, "stock": 5},
                                                        {"label": "5 litres", "rwf": 17000, "stock": 2}]}


@pytest.fixture
def boss(api):
    return admin_of(api)


def shop(api, boss, product=POT, **kw):
    """A verified seller with one product. Returns the seller, the product id and its variants by label."""
    x = stall(api, boss, **kw)
    r = x.post("/seller/products", json=product)
    assert r.status_code == 200, r.text
    p = next(p for p in r.json()["products"] if p["id"] == r.json()["id"])
    return x, p["id"], {v["label"]: v["id"] for v in p["variants"]}


def buy(buyer, x, vid, qty=1, method="pickup", pay="cash_pickup", extra=(), **kw):
    lines = [{"variant_id": vid, "qty": qty, "seller_id": x.sid}, *extra]
    return buyer.post("/orders", json={"lines": lines, "method": method, "pay_mode": pay, "key": str(uuid.uuid4()), **kw})


def stock(vid) -> int:
    with SessionLocal() as s:
        return s.get(Variant, vid).stock


# ---- Catalogue and storefronts -----------------------------------------------------------------------------------
def test_a_verified_sellers_product_is_on_sale_with_its_variants(api, boss):
    x, pid, v = shop(api, boss)
    p = api.get(f"/shop/products/{pid}").json()
    assert (p["name"], p["kind"], p["from"], p["to"], p["stock"]) == ("Cooking pot", "kitchen", 12000, 17000, 7)
    assert [(a["label"], a["rwf"], a["stock"]) for a in p["variants"]] == [("3 litres", 12000, 5), ("5 litres", 17000, 2)]
    assert p["seller"]["id"] == x.sid and p["specs"] == {"Material": "Aluminium"}
    found = api.get("/shop/products?q=cooking pot&category=pots").json()
    assert pid in [f["id"] for f in found]
    assert pid not in [f["id"] for f in api.get("/shop/products?high=11000").json()]  # every variant costs more
    assert pid in [f["id"] for f in api.get("/shop/products?low=16000&high=18000").json()]
    counts = {c["key"]: c["count"] for c in api.get("/shop/info").json()["categories"]}
    assert counts["pots"] >= 1


def test_an_unchecked_stall_can_list_products_but_buyers_cannot_see_them(api, boss):
    x, pid, v = shop(api, boss, verify=False)
    assert api.get(f"/shop/products/{pid}").status_code == 404
    assert pid not in [p["id"] for p in api.get("/shop/products").json()]
    assert api.get(f"/shop/sellers/{x.sid}").status_code == 404
    assert len(x.get("/seller/products").json()["products"]) == 1  # the seller still sees their own


def test_a_storefront_shows_the_business_and_its_products(api, boss):
    x, pid, _ = shop(api, boss)
    x.patch("/seller", json={"business": "Test kitchen shop", "market_id": x.get("/seller/me").json()["market_id"],
                             "whatsapp": x.me["phone"], "about": "Pots and pans.", "city": "Kigali", "district": "Gasabo",
                             "sector": "Remera", "hours": "Mon-Sat 8-18", "delivers": True, "fee": 1000})
    d = api.get(f"/shop/sellers/{x.sid}").json()
    assert (d["business"], d["about"], d["district"], d["sector"], d["hours"]) == ("Test kitchen shop", "Pots and pans.", "Gasabo", "Remera", "Mon-Sat 8-18")
    assert [p["id"] for p in d["products"]] == [pid] and d["categories"][0]["key"] == "pots"
    assert d["whatsapp"] == ""  # not shown: the seller did not turn it on in this edit (whatsapp_public defaults off)


def test_similar_products_at_other_sellers_are_offered_for_comparison(api, boss):
    _, pid, _ = shop(api, boss)
    _, other, _ = shop(api, boss, product={**POT, "name": "Big cooking pot", "variants": [{"label": "10 litres", "rwf": 30000, "stock": 1}]})
    assert other in [p["id"] for p in api.get(f"/shop/products/{pid}").json()["similar"]]


def test_only_the_owner_can_change_a_product_or_its_stock(api, boss):
    x, pid, v = shop(api, boss)
    y = stall(api, boss)
    assert y.put(f"/seller/products/{pid}", json=POT).status_code == 404
    assert y.post(f"/seller/variants/{v['3 litres']}/stock", json={"stock": 99}).status_code == 404
    assert person(api).post("/seller/products", json=POT).status_code == 403  # not a seller at all
    assert x.post(f"/seller/variants/{v['3 litres']}/stock", json={"stock": 9}).json() == {"id": v["3 litres"], "stock": 9, "low": False}
    with SessionLocal() as s:
        assert [m.change for m in s.query(StockMove).filter(StockMove.variant_id == v["3 litres"]).order_by(StockMove.id)] == [5, 4]


def test_a_product_with_a_wrong_category_unit_or_duplicate_variant_is_refused(api, boss):
    x = stall(api, boss)
    for bad in ({**POT, "category": "toys"}, {**POT, "unit": "boat"}, {**POT, "variants": [POT["variants"][0]] * 2}, {**POT, "variants": []}):
        assert x.post("/seller/products", json=bad).status_code == 422


def test_editing_a_product_changes_adds_and_removes_variants(api, boss):
    x, pid, v = shop(api, boss)
    body = {**POT, "variants": [{"id": v["3 litres"], "label": "3 litres", "rwf": 12500, "stock": 5}, {"label": "8 litres", "rwf": 24000, "stock": 1}]}
    r = x.put(f"/seller/products/{pid}", json=body).json()
    p = next(p for p in r["products"] if p["id"] == pid)
    assert [(a["label"], a["rwf"]) for a in p["variants"]] == [("3 litres", 12500), ("8 litres", 24000)]


# ---- Basket, checkout and stock ------------------------------------------------------------------------------------
def test_the_basket_quote_says_what_cannot_be_bought(api, boss, user):
    x, pid, v = shop(api, boss)
    q = user.post("/shop/quote", json={"items": [{"variant_id": v["5 litres"], "qty": 3}, {"variant_id": v["3 litres"], "qty": 1},
                                                 {"variant_id": 999999, "qty": 1}]}).json()["items"]
    assert [i["problem"] for i in q] == ["Only 2 left.", "", "No longer on sale."]


def test_one_checkout_with_a_kitchen_product_and_a_food_makes_one_order_per_seller(api, boss, user):
    kitchen, _, v = shop(api, boss)
    grocer = stall(api, boss)
    r = buy(user, kitchen, v["5 litres"], 1, method="pickup", extra=[{"food": "tomato", "qty": 2, "seller_id": grocer.sid}],
            name="Ama", phone="0788123456")
    assert r.status_code == 200, r.text
    made = {o["seller"]["id"]: o for o in r.json()}
    assert set(made) == {kitchen.sid, grocer.sid}
    pot = made[kitchen.sid]["lines"][0]
    assert (pot["name"], pot["rwf"], pot["total"], pot["variant"]) == ("Cooking pot (5 litres)", 17000, 17000, v["5 litres"])
    assert made[grocer.sid]["lines"][0]["food"] == "tomato" and made[kitchen.sid]["contact"] == "Ama, +250788123456"


def test_buying_more_than_the_stock_is_refused(api, boss, user):
    x, _, v = shop(api, boss)
    r = buy(user, x, v["5 litres"], 3)
    assert r.status_code == 422 and "only 2 left" in r.json()["detail"]
    assert x.post(f"/seller/variants/{v['5 litres']}/stock", json={"stock": 0}).status_code == 200
    assert "out of stock" in buy(user, x, v["5 litres"], 1).json()["detail"]


def test_a_product_below_its_smallest_order_or_from_another_seller_is_refused(api, boss, user):
    x, _, v = shop(api, boss, product={**POT, "min_qty": 2})
    assert "smallest order is 2" in buy(user, x, v["3 litres"], 1).json()["detail"]
    y = stall(api, boss)
    assert buy(user, y, v["3 litres"], 2).status_code == 422  # the variant is not this seller's


def test_stock_is_taken_when_the_seller_confirms_and_given_back_on_cancel(api, boss, user):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"], 2).json()[0]["ref"]
    assert stock(v["3 litres"]) == 5  # placing does not take stock
    assert step(x, ref, "confirmed").json()["stock_taken"] is True
    assert stock(v["3 litres"]) == 3
    assert step(user, ref, "cancelled").status_code == 200
    assert stock(v["3 litres"]) == 5
    assert step(user, ref, "cancelled").status_code == 422  # a second cancel cannot give it back twice
    assert stock(v["3 litres"]) == 5


def test_the_last_items_cannot_be_sold_twice(api, boss, user):
    x, _, v = shop(api, boss)
    first, second = (buy(user, x, v["5 litres"], 2).json()[0]["ref"] for _ in range(2))  # both fit the stock when placed
    assert step(x, first, "confirmed").status_code == 200
    r = step(x, second, "confirmed")
    assert r.status_code == 409 and "Not enough stock" in r.json()["detail"]
    assert stock(v["5 litres"]) == 0
    assert user.get(f"/orders/{second}").json()["status"] == "new"  # nothing of the refused confirm was kept


def test_the_same_checkout_twice_makes_the_orders_once(api, boss, user):
    x, _, v = shop(api, boss)
    body = {"lines": [{"variant_id": v["3 litres"], "qty": 1, "seller_id": x.sid}], "method": "pickup", "pay_mode": "cash_pickup", "key": "same-key-123"}
    assert user.post("/orders", json=body).json()[0]["ref"] == user.post("/orders", json=body).json()[0]["ref"]


def test_a_suspended_stalls_products_cannot_be_ordered(api, boss, user):
    x, pid, v = shop(api, boss)
    assert boss.post(f"/admin/sellers/{x.sid}", json={"status": "suspended"}).status_code == 200
    assert api.get(f"/shop/products/{pid}").status_code == 404
    assert buy(user, x, v["3 litres"]).status_code == 404


def test_a_line_must_be_a_food_or_a_product_not_both(api, boss, user):
    x, _, v = shop(api, boss)
    assert buy(user, x, v["3 litres"], extra=[{"food": "tomato", "variant_id": v["3 litres"], "qty": 1, "seller_id": x.sid}]).status_code == 422
    assert user.post("/orders", json={"lines": [{"qty": 1, "seller_id": x.sid}], "method": "pickup", "pay_mode": "cash_pickup",
                                      "key": str(uuid.uuid4())}).status_code == 422


def test_checkout_checks_the_district_and_the_contact_number(api, boss, user):
    x, _, v = shop(api, boss)
    assert buy(user, x, v["3 litres"], district="Atlantis").status_code == 422
    assert buy(user, x, v["3 litres"], phone="12345").status_code == 422
    assert buy(user, x, v["3 litres"], district="Huye").json()[0]["district"] == "Huye"


# ---- Simulated payments ----------------------------------------------------------------------------------------
def test_a_simulated_mobile_money_payment_marks_the_order_paid_and_says_so(api, boss, user):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"], pay="mtn").json()[0]["ref"]
    cards = lambda: {c["key"]: c["value"] for c in boss.get("/admin/shop").json()["cards"]}  # noqa: E731
    before = cards()
    o = user.post(f"/orders/{ref}/simulate", json={"result": "paid"}).json()
    assert (o["pay_status"], o["pay_source"], o["receipt"] is not None, o["pay_ref"].startswith("SIM-")) == ("paid", "simulated", True, True)
    assert o["steps"][-1]["by"] == "simulation" and "No money moved" in o["steps"][-1]["reason"]
    assert user.post(f"/orders/{ref}/simulate", json={"result": "paid"}).status_code == 422  # once only
    after = cards()
    assert after["simulated"] - before["simulated"] == 12000 and after["real"] == before["real"]  # test mode: never revenue


def test_a_failed_simulated_payment_can_be_tried_again(api, boss, user):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"], pay="airtel").json()[0]["ref"]
    assert user.post(f"/orders/{ref}/simulate", json={"result": "failed"}).json()["pay_status"] == "failed"
    assert user.post(f"/orders/{ref}/simulate", json={"result": "paid"}).json()["pay_status"] == "paid"


def test_only_the_buyer_can_simulate_and_only_for_mobile_money(api, boss, user):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"], pay="mtn").json()[0]["ref"]
    assert x.post(f"/orders/{ref}/simulate", json={"result": "paid"}).status_code == 422
    assert person(api).post(f"/orders/{ref}/simulate", json={"result": "paid"}).status_code == 404
    cash = buy(user, x, v["3 litres"]).json()[0]["ref"]
    assert user.post(f"/orders/{cash}/simulate", json={"result": "paid"}).status_code == 422


def test_simulated_payments_are_refused_outside_test_mode(api, boss, user, monkeypatch):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"], pay="mtn").json()[0]["ref"]
    monkeypatch.setattr(market, "DEV", False)
    assert user.post(f"/orders/{ref}/simulate", json={"result": "paid"}).status_code == 403
    assert user.get(f"/orders/{ref}").json()["pay_status"] == "unpaid"


# ---- Delivery --------------------------------------------------------------------------------------------------
def test_a_delivery_goes_through_the_rider_steps_to_delivered(api, boss, user):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"], method="delivery", pay="mtn", address="KG 11 Ave", district="Gasabo").json()[0]["ref"]
    for st in ("confirmed", "preparing"):
        assert step(x, ref, st).status_code == 200
    assert x.post(f"/orders/{ref}/status", json={"status": "assigned"}).status_code == 422  # a rider is needed
    o = x.post(f"/orders/{ref}/status", json={"status": "assigned", "partner": "Moto Co", "rider": "Eric", "minutes": 30}).json()
    assert (o["delivery"]["partner"], o["delivery"]["rider"], o["delivery"]["ref"][:3], o["delivery"]["simulated"]) == ("Moto Co", "Eric", "DL-", True)
    assert step(user, ref, "picked").status_code == 422  # the buyer cannot move the rider steps
    for st in ("picked", "out"):
        assert step(x, ref, st).status_code == 200
    assert step(user, ref, "delivered").json()["status"] == "delivered"
    shown = [d for d in boss.get("/admin/shop").json()["deliveries"] if d["ref"] == ref][0]
    assert shown["delivery"]["rider"] == "Eric" and shown["status"] == "delivered"


def test_a_pickup_order_cannot_be_given_to_a_rider(api, boss, user):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"]).json()[0]["ref"]
    step(x, ref, "confirmed"), step(x, ref, "preparing")
    assert x.post(f"/orders/{ref}/status", json={"status": "assigned", "rider": "Eric"}).status_code == 422
    assert step(x, ref, "ready").status_code == 200


def test_an_admin_cannot_move_orders_outside_a_demo_database(api, boss, user):
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"]).json()[0]["ref"]
    assert step(boss, ref, "confirmed").status_code == 422


def test_an_admin_may_move_a_demo_order_on_a_demo_server(api, boss, user, monkeypatch):
    from yumodi.db import Order
    x, _, v = shop(api, boss)
    ref = buy(user, x, v["3 litres"]).json()[0]["ref"]
    with SessionLocal() as s:
        s.query(Order).filter(Order.ref == ref).update({"demo": True})
        s.commit()
    monkeypatch.setattr(market, "DEMO_DB", True)
    r = step(boss, ref, "confirmed")
    assert r.status_code == 200 and r.json()["steps"][-1]["by"] == "admin (demo)"
    assert any(a["action"] == "demo_order_step" and a["target"] == ref for a in boss.get("/admin/audit?period=all").json())


def test_old_food_orders_still_work_with_the_new_steps(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x, method="delivery", address="KG 1").json()[0]["ref"]
    for st in ("confirmed", "preparing", "out"):  # straight to "out", as before riders existed
        assert step(x, ref, st).status_code == 200


# ---- Price history ---------------------------------------------------------------------------------------------
def test_reference_prices_keep_every_change_in_the_history(api, boss):
    mid = next(m["id"] for m in api.get("/market/markets").json() if m["name"] == "Kimironko")
    for rwf in (800, 900):
        assert boss.put("/admin/prices", json={"market_id": mid, "food": "carrot", "rwf": rwf, "unit": "kg"}).status_code == 200
    rows = boss.get("/admin/observations?food=carrot").json()["rows"]
    assert [r["rwf"] for r in rows if r["kind"] == "manual"][:2] == [900, 800]


def test_an_admin_adds_a_checked_market_price_with_its_source(api, boss):
    body = {"food": "beans", "market": "Kimironko", "rwf": 1300, "unit": "kg", "observed": "2026-12-01", "source": "Visited the market",
            "verified": "verified", "notes": "Red beans"}
    assert boss.post("/admin/observations", json=body).status_code == 200
    row = boss.get("/admin/observations?food=beans&kind=manual").json()["rows"][0]
    assert (row["rwf"], row["source"], row["verified"], row["observed"]) == (1300, "Visited the market", "verified", "2026-12-01")
    assert boss.post("/admin/observations", json={**body, "observed": "2999-01-01"}).status_code == 422
    assert boss.post("/admin/observations", json={**body, "food": "unicorn"}).status_code == 404
    assert person(api).post("/admin/observations", json=body).status_code == 403


def test_the_wfp_import_adds_historical_months_once(api, boss):
    first = boss.post("/admin/observations/wfp").json()
    again = boss.post("/admin/observations/wfp").json()
    assert again["added"] == 0 and again["skipped"] == again["read"] == first["read"]
    with SessionLocal() as s:
        row = s.query(PriceSeen).filter(PriceSeen.kind == "historical").first()
        assert row.source.startswith("World Food Programme") and len(row.observed) == 7


# ---- Demo database safety ----------------------------------------------------------------------------------------
def test_the_demo_tool_refuses_the_real_database_and_names_without_demo():
    real = demo.BASE / "yumodi.db"
    for url in (f"sqlite:///{real}", f"sqlite:///{demo.BASE / 'demo-x' / '..' / 'yumodi.db'}", "sqlite:///market.db",
                "postgresql://u:p@h/demo", ""):
        assert demo.demo_file(url) is None, url
    assert demo.demo_file(f"sqlite:///{demo.BASE / 'demo-market.db'}") == (demo.BASE / "demo-market.db").resolve()


def test_the_demo_tool_stops_when_the_database_is_not_a_demo_one(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["DATABASE_URL"])  # the tests' own temporary file: no "demo" in its name
    with pytest.raises(SystemExit):
        demo.main(["--reset"])


def test_the_demo_seed_fills_a_separate_file_once_and_reset_makes_it_again(tmp_path):
    db = tmp_path / "shop-demo.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}", "YUMODI_ENV": "dev"}
    env.pop("YUMODI_OTP", None)
    run = lambda *a: subprocess.run([sys.executable, "-m", "yumodi.demo", *a], cwd=Path(demo.BASE), env=env, capture_output=True, text=True, timeout=300)  # noqa: E731
    first = run()
    assert first.returncode == 0, first.stderr
    with closing(sqlite3.connect(db)) as c:
        products, sellers, kitchen = c.execute("SELECT COUNT(*), COUNT(DISTINCT seller_id), SUM(category IN ('pots','knives','appliances','utensils')) FROM products").fetchone()
        assert 60 <= products <= 100 and sellers >= 6 and kitchen >= 15
        assert c.execute("SELECT COUNT(*) FROM products WHERE demo = 0").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM sellers WHERE demo = 0").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM orders WHERE demo = 0 OR test = 0").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM orders WHERE pay_source = 'simulated'").fetchone()[0] > 0
        assert c.execute("SELECT COUNT(*) FROM orders WHERE json_extract(delivery, '$.rider') IS NOT NULL").fetchone()[0] > 0
        assert c.execute("SELECT COUNT(*) FROM users WHERE phone NOT LIKE '+2507800%'").fetchone()[0] == 0
        before = c.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    assert "already filled" in run().stdout
    with closing(sqlite3.connect(db)) as c:
        assert c.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == before
    assert run("--reset").returncode == 0
    with closing(sqlite3.connect(db)) as c:
        assert c.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == before
