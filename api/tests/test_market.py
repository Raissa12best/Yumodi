"""Tests of the marketplace, cooks' recipes, feedback and the admin pages that run them."""
import io
import re
from itertools import count

import pytest
from pypdf import PdfReader

from yumodi import grant
from yumodi.db import Audit, Order, PriceChange, ReportLog, SessionLocal

_n = count(1)


def person(api, name: str = ""):
    """Another logged-in person, for tests that need a buyer, a seller and an admin at once."""
    phone = f"079{next(_n):07d}"
    code = api.post("/login/code", json={"phone": phone}).json()["test_code"]
    r = api.post("/login", json={"phone": phone, "code": code}).json()
    h = {"Authorization": f"Bearer {r['token']}"}

    class P:
        me = r["me"]

        def __getattr__(self, verb):
            return lambda url, **k: getattr(api, verb)(url, headers=h, **k)
    p = P()
    if name:
        p.patch("/me", json={"name": name})
    return p


def admin_of(api):
    a = person(api, "Test admin")
    assert grant.main([a.me["phone"]]) == 0
    return a


def market_id(api) -> int:
    return next(m["id"] for m in api.get("/market/markets").json() if m["name"] == "Kimironko")


def stall(api, boss, delivers=True, prices=(("tomato", 800, "kg"), ("onion", 1000, "kg")), verify=True):
    """A seller with a stall and prices, verified by the admin unless asked not to."""
    x = person(api, "Test seller")
    r = x.post("/seller", json={"business": "Test stall", "market_id": market_id(api), "whatsapp": x.me["phone"],
                                "delivers": delivers, "fee": 500})
    assert r.status_code == 200, r.text
    x.sid = r.json()["id"]
    assert x.put("/seller/listings", json={"items": [{"food": f, "rwf": p, "unit": u} for f, p, u in prices]}).status_code == 200
    if verify:
        assert boss.post(f"/admin/sellers/{x.sid}", json={"status": "verified"}).status_code == 200
    return x


def order(buyer, x, method="pickup", lines=(("tomato", 2),), pay="cash_pickup", **kw):
    return buyer.post("/orders", json={"lines": [{"food": f, "qty": q, "seller_id": x.sid} for f, q in lines], "method": method,
                                       "pay_mode": pay, **kw})


def step(who, ref, status, reason=""):
    return who.post(f"/orders/{ref}/status", json={"status": status, "reason": reason})


@pytest.fixture
def boss(api):
    return admin_of(api)


# ---- Sellers and prices ----------------------------------------------------------------------------------------
def test_the_three_kigali_markets_are_there(api):
    names = {m["name"] for m in api.get("/market/markets").json()}
    assert {"Kimironko", "Nyabugogo", "Nyarugenge"} <= names
    assert all(m["maps"].startswith("https://www.google.com/maps/") for m in api.get("/market/markets").json())


def test_a_new_seller_is_hidden_until_an_admin_verifies_them(api, boss):
    x = stall(api, boss, prices=(("ginger", 4321, "kg"),), verify=False)
    assert x.get("/seller/me").json()["status"] == "pending"
    assert all(o["seller"]["id"] != x.sid for o in api.get("/market/food/ginger").json()["offers"])
    assert x.get("/seller/orders").status_code == 200  # a pending seller can still set up the stall
    boss.post(f"/admin/sellers/{x.sid}", json={"status": "verified"})
    assert any(o["seller"]["id"] == x.sid and o["rwf"] == 4321 for o in api.get("/market/food/ginger").json()["offers"])
    boss.post(f"/admin/sellers/{x.sid}", json={"status": "suspended"})
    assert all(o["seller"]["id"] != x.sid for o in api.get("/market/food/ginger").json()["offers"])


def test_only_admins_can_verify_sellers(api, boss, user):
    x = stall(api, boss, verify=False)
    assert user.post(f"/admin/sellers/{x.sid}", json={"status": "verified"}).status_code == 403
    assert x.post(f"/admin/sellers/{x.sid}", json={"status": "verified"}).status_code == 403
    assert x.get("/seller/me").json()["status"] == "pending"


def test_seller_pages_need_a_stall(user):
    for path in ("/seller/listings", "/seller/orders", "/seller/dashboard"):
        assert user.get(path).status_code == 403


def test_every_price_change_is_kept_in_the_history(api, boss):
    x = stall(api, boss, prices=(("carrot", 700, "kg"),))
    x.put("/seller/listings", json={"items": [{"food": "carrot", "rwf": 700, "unit": "kg"}]})  # same price: no new row
    x.put("/seller/listings", json={"items": [{"food": "carrot", "rwf": 750, "unit": "kg"}]})
    x.put("/seller/listings", json={"items": [{"food": "carrot", "rwf": 750, "unit": "kg", "available": False}]})
    with SessionLocal() as s:
        rows = s.query(PriceChange).filter_by(seller_id=x.sid, food="carrot").order_by(PriceChange.id).all()
    assert [r.rwf for r in rows] == [700, 750]
    assert x.get("/seller/listings").json()[0]["available"] is False


def test_prices_must_be_whole_rwf_in_a_known_unit(api, boss):
    x = stall(api, boss)
    for bad in ({"food": "tomato", "rwf": 12.5, "unit": "kg"}, {"food": "tomato", "rwf": 500, "unit": "sack"},
                {"food": "tomato", "rwf": 0, "unit": "kg"}, {"food": "plutonium", "rwf": 500, "unit": "kg"}):
        assert x.put("/seller/listings", json={"items": [bad]}).status_code == 422, bad


# ---- Orders ----------------------------------------------------------------------------------------------------
def test_orders_are_priced_by_the_server_and_split_per_seller(api, boss, user):
    a, b = stall(api, boss), stall(api, boss, prices=(("tomato", 900, "kg"),))
    r = user.post("/orders", json={"lines": [{"food": "tomato", "qty": 2, "seller_id": a.sid, "rwf": 1},
                                             {"food": "onion", "qty": 1, "seller_id": a.sid},
                                             {"food": "tomato", "qty": 3, "seller_id": b.sid}],
                                   "method": "pickup", "pay_mode": "cash_pickup"})
    assert r.status_code == 200, r.text
    one, two = sorted(r.json(), key=lambda o: o["total"])
    assert one["total"] == 2 * 800 + 1000 and one["fee"] == 0  # a price sent by the browser is ignored
    assert two["total"] == 3 * 900
    assert {o["status"] for o in r.json()} == {"new"} and all(re.fullmatch(r"YO-[A-Z2-9]{6}", o["ref"]) for o in r.json())
    assert all(o["seller"]["whatsapp"].startswith("+250") for o in r.json())  # for the click-to-chat link


def test_delivery_adds_the_fee_and_needs_a_seller_who_delivers(api, boss, user):
    walk = stall(api, boss, delivers=False)
    assert order(user, walk, "delivery", address="KG 11 Ave").status_code == 422
    ride = stall(api, boss)
    assert order(user, ride, "delivery", address="").status_code == 422
    o = order(user, ride, "delivery", address="KG 11 Ave", pay="cash_delivery").json()[0]
    assert (o["subtotal"], o["fee"], o["total"]) == (1600, 500, 2100)


def test_cannot_order_from_a_pending_seller_or_food_they_do_not_sell(api, boss, user):
    assert order(user, stall(api, boss, verify=False)).status_code == 404
    assert order(user, stall(api, boss), lines=(("mango", 1),)).status_code == 422


def test_order_lifecycle_and_who_may_move_it(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    assert step(user, ref, "confirmed").status_code == 422  # only the seller confirms
    assert step(x, ref, "delivered").status_code == 422  # no skipping steps
    assert step(x, ref, "confirmed").json()["status"] == "confirmed"
    assert step(x, ref, "confirmed").status_code == 422  # a second tap changes nothing
    assert step(x, ref, "out").status_code == 422  # a pickup order is never "out for delivery"
    assert step(x, ref, "preparing").status_code == 200
    assert step(x, ref, "ready").status_code == 200
    done = step(user, ref, "delivered").json()  # the buyer confirms it arrived
    assert [s["status"] for s in done["steps"]] == ["new", "confirmed", "preparing", "ready", "delivered"]
    assert [s["by"] for s in done["steps"]] == ["buyer", "seller", "seller", "seller", "buyer"]
    assert step(x, ref, "cancelled", "late").status_code == 422  # finished orders stay finished


def test_buyer_can_cancel_only_a_new_or_confirmed_order(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    assert step(user, ref, "cancelled").json()["status"] == "cancelled"
    ref = order(user, x).json()[0]["ref"]
    step(x, ref, "confirmed")
    step(x, ref, "preparing")
    assert step(user, ref, "cancelled").status_code == 422
    assert step(x, ref, "cancelled").status_code == 422  # the seller must give a reason
    assert step(x, ref, "cancelled", "Out of tomatoes").json()["steps"][-1]["reason"] == "Out of tomatoes"


def test_orders_are_private_to_their_buyer_seller_and_admins(api, boss, user):
    x, other = stall(api, boss), stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    stranger = person(api)
    for who in (stranger, other):
        assert who.get(f"/orders/{ref}").status_code == 404
        assert step(who, ref, "confirmed").status_code == 404
        assert who.get(f"/orders/{ref}/invoice").status_code == 404
    assert ref not in {o["ref"] for o in other.get("/seller/orders").json()}
    assert x.get(f"/orders/{ref}").json()["buyer"]["phone"] == user.me["phone"]  # the seller may call the buyer
    assert "buyer" not in user.get(f"/orders/{ref}").json()
    assert boss.get(f"/orders/{ref}").json()["as"] == "admin"
    listed = next(o for o in boss.get("/admin/orders?period=all").json() if o["ref"] == ref)
    assert "***" in listed["buyer"]["phone"]  # admin lists mask the number


def test_invoice_and_receipt_use_the_report_letterhead(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    step(x, ref, "confirmed")
    x.post(f"/orders/{ref}/payment", json={"status": "paid"})
    for kind in ("invoice", "receipt"):
        page = PdfReader(io.BytesIO(user.get(f"/orders/{ref}/{kind}").content)).pages[0]
        assert len(page.images) >= 1 and kind.upper() in page.extract_text()  # the university seal, then the title


def test_invoice_and_receipt_numbers_are_sequential_and_totals_add_up(api, boss, user):
    x = stall(api, boss)
    refs = [order(user, x, lines=(("tomato", 3), ("onion", 2))).json()[0]["ref"] for _ in range(2)]
    assert user.get(f"/orders/{refs[0]}/invoice").status_code == 404  # made when the seller confirms
    numbers = [step(x, r, "confirmed").json()["invoice"] for r in refs]
    a, b = (int(n.split("-")[-1]) for n in numbers)
    assert numbers[0].startswith("YUM-INV-") and b == a + 1
    assert user.post(f"/orders/{refs[0]}/pay", json={"reference": "MP240101.1234.A"}).json()["pay_status"] == "pending"
    assert user.post(f"/orders/{refs[0]}/payment", json={"status": "paid"}).status_code == 422  # only the seller records it
    paid = x.post(f"/orders/{refs[0]}/payment", json={"status": "paid"}).json()
    assert paid["pay_status"] == "paid" and paid["receipt"].startswith("YUM-RCT-")
    assert x.post(f"/orders/{refs[0]}/payment", json={"status": "paid"}).status_code == 422  # never twice
    for kind, number in (("invoice", numbers[0]), ("receipt", paid["receipt"])):
        r = user.get(f"/orders/{refs[0]}/{kind}")
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
        text = re.sub(r"\s+", " ", " ".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages))
        assert number in text and refs[0] in text and "4,400 RWF" in text  # 3 x 800 + 2 x 1,000
        assert "not an RRA EBM tax receipt" in text and "TEST MODE" in text
    assert "PAID" in re.sub(r"\s+", " ", PdfReader(io.BytesIO(user.get(f"/orders/{refs[0]}/receipt").content)).pages[0].extract_text())
    with SessionLocal() as s:
        assert s.query(Audit).filter_by(action="payment_paid", target=refs[0]).count() == 1


def test_where_to_buy_compares_markets(api, boss, user):
    stall(api, boss, prices=(("leek", 300, "bunch"), ("okra", 900, "kg")))
    r = user.post("/market/quote", json={"items": [{"food": "leek", "qty": 2}, {"food": "okra", "qty": 1}]}).json()
    kim = next(m for m in r["markets"] if m["name"] == "Kimironko")
    assert kim["complete"] and kim["have"] == 2 and kim["rwf"] <= 2 * 300 + 900
    assert r["cheapest"] is not None
    assert user.post("/market/quote", json={"items": [{"food": "unobtainium", "qty": 1}]}).status_code == 422


def test_rating_a_seller_needs_a_delivered_order(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    assert user.post(f"/orders/{ref}/rate", json={"stars": 5}).status_code == 422
    for st in ("confirmed", "preparing", "ready", "delivered"):
        step(x, ref, st)
    assert user.post(f"/orders/{ref}/rate", json={"stars": 4}).json()["stars"] == 4
    assert x.get("/seller/dashboard").json()["stars"] == 4.0


# ---- Admin: reference prices, outliers, complaints, settings, reports ---------------------------------------------
def test_reference_prices_flag_outlier_sellers(api, boss):
    x = stall(api, boss, prices=(("pumpkin", 3000, "piece"),))
    assert boss.put("/admin/prices", json={"market_id": market_id(api), "food": "pumpkin", "rwf": 1500, "unit": "piece"}).status_code == 200
    out = boss.get("/admin/prices").json()["outliers"]
    assert any(o["seller_id"] == x.sid and o["diff"] == 100 for o in out)


def test_reference_price_csv_saves_all_or_nothing(api, boss, user):
    good = "market,food,rwf,unit\nKimironko,tomato,800,kg\nNyabugogo,Potatoes,600,kg\n"
    assert user.post("/admin/prices/import", json={"csv": good}).status_code == 403
    assert boss.post("/admin/prices/import", json={"csv": good}).json()["saved"] == 2
    bad = "market,food,rwf,unit\nKimironko,tomato,900,kg\nMars,tomato,1,kg\n"
    r = boss.post("/admin/prices/import", json={"csv": bad})
    assert r.status_code == 422 and "3" in r.json()["detail"]
    kim = next(f for f in boss.get("/admin/prices").json()["foods"] if f["food"] == "tomato")["refs"][str(market_id(api))]
    assert kim["rwf"] == 800  # the good line of the bad file was not saved either


def test_feedback_reaches_the_admin_inbox_without_internal_notes(api, boss, user):
    f = user.post("/feedback", json={"category": "problem", "message": "The camera did not open."}).json()
    row = next(r for r in boss.get("/admin/feedback?status=new").json()["rows"] if r["id"] == f["id"])
    assert row["message"] == "The camera did not open." and "***" in row["phone"]
    assert boss.patch(f"/admin/feedback/{f['id']}", json={"status": "resolved", "priority": "high", "note": "Fixed in 1.1"}).status_code == 200
    mine = user.get("/feedback").json()[0]
    assert mine["status"] == "resolved" and "note" not in mine
    assert user.patch(f"/admin/feedback/{f['id']}", json={"status": "new", "priority": "low"}).status_code == 403
    assert user.post("/feedback", json={"category": "order", "message": "Where is it?", "order_ref": "YO-NOTMINE"}).status_code == 404
    with SessionLocal() as s:
        assert s.query(Audit).filter_by(action="complaint_status", target=f"feedback {f['id']}").count() == 1


@pytest.mark.parametrize("path", ["/admin/market/summary", "/admin/sellers", "/admin/prices", "/admin/orders", "/admin/feedback",
                                  "/admin/posts", "/admin/audit", "/admin/settings", "/admin/report-history", "/admin/market/report"])
def test_admin_marketplace_pages_need_an_admin(api, user, path):
    assert api.get(path).status_code == 401
    assert user.get(path).status_code == 403


def test_signatories_are_set_in_settings_and_printed_at_the_end(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    step(x, ref, "confirmed")
    body = {"org": "Yumodi", "stale_days": 3, "report_lang": "en",
            "signers": [{"name": "Ada Uwase", "title": "Project lead"}, {"name": "Eric Mugisha", "title": "Supervisor"}]}
    assert boss.put("/admin/settings", json=body).status_code == 200
    assert boss.put("/admin/settings", json={**body, "signers": []}).status_code == 422
    r = boss.get("/admin/market/report?period=all")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    pdf = PdfReader(io.BytesIO(r.content))
    text = re.sub(r"\s+", " ", " ".join(p.extract_text() for p in pdf.pages))
    for words in ("Marketplace Sales & Orders Report", "Generated on", "Period covered", "Report ID", "Executive summary",
                  "Signing officials", "Ada Uwase", "Project lead", "Eric Mugisha", "Confidential - Yumodi",
                  f"Page 1 of {len(pdf.pages)}", ref):
        assert words in text, words
    assert text.index("Signing officials") > text.index(ref)  # after all the content
    assert user.me["phone"] not in text
    with SessionLocal() as s:
        logged = s.query(ReportLog).filter_by(kind="marketplace").order_by(ReportLog.id.desc()).first()
        assert logged and logged.filters["period"] == "all"
    assert boss.get("/admin/report-history").json()[0]["kind"] == "marketplace"


def test_marketplace_report_follows_the_date_range(api, boss, user):
    x = stall(api, boss)
    ref = order(user, x).json()[0]["ref"]
    with SessionLocal() as s:
        o = s.query(Order).filter_by(ref=ref).one()
        o.at = o.at.replace(year=2021)
        s.commit()
    inside = boss.get("/admin/market/summary?period=custom&from=2021-01-01&to=2021-12-31").json()
    outside = boss.get("/admin/market/summary?period=custom&from=2022-01-01&to=2022-01-31").json()
    assert next(c for c in inside["cards"] if c["key"] == "orders")["value"] >= 1
    assert next(c for c in outside["cards"] if c["key"] == "orders")["value"] == 0
    assert boss.get("/admin/market/summary?period=custom&from=2022-02-01&to=2022-01-01").status_code == 422


# ---- Cooks and reviews ------------------------------------------------------------------------------------------
RECIPE = {"title": "Test isombe", "ingredients": ["1 kg cassava leaves", "2 onions"], "steps": ["Pound.", "Simmer 1 hour."],
          "foods": ["cassava_leaves", "onion"], "minutes": 70, "publish": True}


def test_only_cooks_post_recipes_and_nobody_reviews_their_own(api, user):
    assert user.post("/cook/posts", json=RECIPE).status_code == 403
    assert user.post("/me/cook").json()["role"] == "cook"
    p = user.post("/cook/posts", json=RECIPE).json()
    assert p["status"] == "published"
    assert user.post(f"/posts/{p['id']}/review", json={"stars": 5}).status_code == 422
    fan = person(api, "Fan")
    fan.post(f"/posts/{p['id']}/review", json={"stars": 4, "text": "Good"})
    fan.post(f"/posts/{p['id']}/review", json={"stars": 2, "text": "Changed my mind"})  # one review each, changed
    d = user.get("/cook/dashboard").json()
    assert (d["review_count"], d["average"], d["reviews"][0]["text"]) == (1, 2.0, "Changed my mind")
    rid = d["reviews"][0]["id"]
    assert fan.post(f"/cook/reviews/{rid}/reply", json={"text": "hi"}).status_code == 403
    assert user.post(f"/cook/reviews/{rid}/reply", json={"text": "Thank you"}).json()["reply"] == "Thank you"


def test_admin_can_remove_a_recipe_and_it_disappears(api, boss, user):
    user.post("/me/cook")
    p = user.post("/cook/posts", json=RECIPE).json()
    other = person(api)
    assert other.get(f"/posts/{p['id']}").status_code == 200
    assert other.post(f"/admin/posts/{p['id']}", json={"status": "removed"}).status_code == 403
    assert boss.post(f"/admin/posts/{p['id']}", json={"status": "removed", "reason": "Copied"}).status_code == 200
    assert other.get(f"/posts/{p['id']}").status_code == 404
    assert p["id"] not in {x["id"] for x in other.get("/posts").json()}
    user.put(f"/cook/posts/{p['id']}", json=RECIPE)  # the cook cannot publish it again
    assert other.get(f"/posts/{p['id']}").status_code == 404


def test_sellers_and_admins_cannot_become_cooks(api, boss):
    x = stall(api, boss)
    assert x.post("/me/cook").status_code == 422
    assert boss.post("/me/cook").status_code == 422
    assert boss.post("/seller", json={"business": "Boss stall", "market_id": market_id(api), "whatsapp": boss.me["phone"]}).status_code == 422
