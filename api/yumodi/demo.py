"""Fills a separate demo database for the presentation: four demo accounts, demo sellers with sample prices, orders
in every status, recipes by a demo cook, feedback and months of activity, so the dashboards and reports have data.

Everything it makes is marked Demo (sellers, orders, prices, recipes, reviews, feedback) and every person is called
"Demo …". It never touches the real demo database (api/yumodi.db): it only runs when DATABASE_URL names a database
with "demo" in its name. From the api folder:

    set DATABASE_URL=sqlite:///demo-market.db
    ..\\ai\\.venv\\Scripts\\python -m yumodi.demo
"""
import os
import random
import sys
from datetime import timedelta

from sqlalchemy import select

from . import ai
from .config import BASE
from .db import (Event, Feedback, Listing, Market, Order, Post, PriceChange, RefPrice, Review, Seller, SessionLocal, User,
                 create_tables, now)
from .market import next_number, unit_of

ACCOUNTS = {"buyer": ("+250780000001", "Demo Buyer", "user"), "cook": ("+250780000002", "Demo Cook", "cook"),
            "seller": ("+250780000003", "Demo Seller", "seller"), "admin": ("+250780000004", "Demo Admin", "admin")}
# Sample prices in RWF per selling unit, for the demo only. Not survey data: shown with a "Demo" mark everywhere.
SAMPLE = {"tomato": 800, "onion": 900, "potato": 500, "carrot": 700, "cabbage": 400, "beans": 1200, "rice": 1600,
          "maize_flour": 900, "cassava": 400, "sweet_potato": 450, "plantain": 3000, "banana": 1500, "avocado": 200,
          "egg": 150, "milk": 700, "oil": 3000, "greens": 300, "spinach": 300, "cassava_leaves": 500, "garlic": 3000,
          "ginger": 2500, "bell_pepper": 1500, "eggplant": 800, "pineapple": 1000, "mango": 300, "beef": 5500,
          "chicken": 7000, "fish": 4000, "dried_fish": 6000, "peanut": 2500, "sugar": 1600, "leek": 300}
STALLS = [("Kimironko", "Demo Kimironko Fresh Stall", "Row B, stall 14", True), ("Kimironko", "Demo Umutoni Vegetables", "Row D, stall 3", False),
          ("Nyabugogo", "Demo Nyabugogo Grains", "Hall 2, stall 40", True), ("Nyabugogo", "Demo Gakiriro Fruits", "Hall 1, stall 9", False),
          ("Nyarugenge", "Demo City Market Greens", "Ground floor, stall 22", True), ("Nyarugenge", "Demo Mama Meat & Fish", "Upper floor, stall 5", True)]
POSTS = [("Isombe with peanut sauce (demo)", ["1 kg cassava leaves", "2 onions", "200 g peanut paste", "1 eggplant"],
          ["Pound the cassava leaves.", "Boil them for 1 hour.", "Add onion, eggplant and peanut paste; simmer 20 minutes."], ["cassava_leaves", "onion", "peanut", "eggplant"], 90),
         ("Ibirayi n'inyama (demo)", ["1 kg potatoes", "500 g beef", "3 tomatoes", "1 onion"],
          ["Brown the beef with onion.", "Add tomatoes and potatoes with water.", "Cook 40 minutes."], ["potato", "beef", "tomato", "onion"], 60),
         ("Quick bean stew (demo)", ["500 g cooked beans", "2 tomatoes", "1 onion", "oil"],
          ["Fry the onion.", "Add tomatoes, then beans.", "Simmer 15 minutes."], ["beans", "tomato", "onion", "oil"], 25),
         ("Fried plantain and avocado (demo)", ["4 plantains", "2 avocados", "oil", "salt"],
          ["Slice and fry the plantain.", "Serve with sliced avocado."], ["plantain", "avocado", "oil"], 20)]
COMMENTS = ["Very good, my family liked it.", "Easy to follow.", "I added more onion.", "Too salty for me.", "Perfect for a weekday."]
COMPLAINTS = [("problem", "The camera did not open on my phone."), ("order", "My order came late."), ("price", "Tomato price is higher at the stall."),
              ("seller", "The seller did not answer on WhatsApp."), ("idea", "Please add more Rwandan breakfast recipes."),
              ("recipe", "One step is missing in a recipe."), ("other", "Can I pay with Airtel Money?"), ("order", "One item was missing.")]


def safe_url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url or "demo" not in url.rsplit("/", 1)[-1].lower() or url.endswith(str(BASE / "yumodi.db")):
        sys.exit("Refusing to run: set DATABASE_URL to a separate database with 'demo' in its name, for example\n"
                 "  set DATABASE_URL=sqlite:///demo-market.db")
    return url


def main() -> int:
    safe_url()
    create_tables()
    rnd, t0 = random.Random(2026), now()
    with SessionLocal() as s:
        if s.scalar(select(User).where(User.phone == ACCOUNTS["buyer"][0])):
            print("This demo database is already filled. To start again, stop the server and delete the demo database file.")
            return 0
        made = {k: User(phone=p, name=n, role=r, credits=10, prefs={"lang": "en"}, created=t0 - timedelta(days=120))
                for k, (p, n, r) in ACCOUNTS.items()}
        buyers = [User(phone=f"+2507800001{i:02d}", name=f"Demo Buyer {i}", credits=10, prefs={"lang": rnd.choice(["en", "rw", "fr"])},
                       created=t0 - timedelta(days=rnd.randint(5, 110))) for i in range(2, 16)]
        owners = [User(phone=f"+2507800002{i:02d}", name=f"Demo Seller {i}", role="seller", created=t0 - timedelta(days=100)) for i in range(2, 8)]
        s.add_all([*made.values(), *buyers, *owners])
        s.flush()
        mk = {m.name: m for m in s.scalars(select(Market))}
        for m in mk.values():
            m.hours = m.hours or "Demo hours: Mon-Sun 6:00-19:00"

        # Sellers: the demo seller account owns the first stall; one more waits for an admin check. The sample stalls
        # show their (made-up) WhatsApp numbers, so the WhatsApp step of the demo works; real sellers choose this.
        sellers = []
        for n, (market, business, stall, delivers) in enumerate(STALLS):
            u = made["seller"] if n == 0 else owners[n - 1]
            sellers.append(Seller(user_id=u.id, business=business, market_id=mk[market].id, stall=stall, whatsapp=u.phone,
                                  hours="Mon-Sat 7:00-19:00", delivers=delivers, fee=1000 if delivers else 0,
                                  areas="Remera, Kimironko, Kacyiru" if delivers else "", status="verified", demo=True, whatsapp_public=True,
                                  created=t0 - timedelta(days=95)))
        sellers.append(Seller(user_id=owners[-1].id, business="Demo New Stall (waiting)", market_id=mk["Kimironko"].id,
                              stall="Row A, stall 1", whatsapp=owners[-1].phone, status="pending", demo=True))
        s.add_all(sellers)
        s.flush()

        # Prices: each verified seller sells most foods; 60 days of price history around the sample price.
        for x in sellers[:6]:
            for f in rnd.sample(list(SAMPLE), 24):
                base, unit = SAMPLE[f], unit_of(f)
                price = base
                for d in range(60, -1, -rnd.choice([7, 10, 14])):
                    price = max(50, round(base * rnd.uniform(0.85, 1.2) / 50) * 50)
                    s.add(PriceChange(user_id=x.user_id, seller_id=x.id, food=f, rwf=price, unit=unit, at=t0 - timedelta(days=d, hours=rnd.randint(0, 10))))
                s.add(Listing(user_id=x.user_id, seller_id=x.id, food=f, rwf=price, unit=unit, available=rnd.random() > 0.08,
                              updated=t0 - timedelta(days=rnd.choice([0, 0, 1, 2, 5]))))
        # One price far above the reference, so the outlier check has something to show.
        s.flush()
        odd = s.scalar(select(Listing).where(Listing.seller_id == sellers[1].id, Listing.food == "ginger"))
        if odd:
            odd.rwf, odd.unit = 6000, "kg"
        else:
            s.add(Listing(user_id=sellers[1].user_id, seller_id=sellers[1].id, food="ginger", rwf=6000, unit="kg"))
        for m in mk.values():
            for f, base in SAMPLE.items():
                s.add(RefPrice(market_id=m.id, food=f, rwf=round(base * rnd.uniform(0.9, 1.1) / 50) * 50, unit=unit_of(f), demo=True,
                               updated=t0 - timedelta(days=rnd.choice([1, 2, 4]))))
        s.flush()

        # Orders in every status over three months, numbered like real ones.
        listings = {}
        for li in s.scalars(select(Listing)):
            listings.setdefault(li.seller_id, []).append(li)
        before = {"new": [], "confirmed": ["confirmed"], "preparing": ["confirmed", "preparing"], "out": ["confirmed", "preparing", "out"],
                  "ready": ["confirmed", "preparing", "ready"], "cancelled": ["cancelled"], "declined": ["declined"]}
        plan = ["new"] * 3 + ["confirmed"] * 2 + ["preparing"] * 2 + ["out", "ready"] * 2 + ["delivered"] * 30 + ["cancelled"] * 3 + ["declined"] * 2
        for n, status in enumerate(plan):
            who = made["buyer"] if n % 4 == 0 else rnd.choice(buyers)
            x = rnd.choice([y for y in sellers[:6] if y.delivers] if status == "out" else sellers[:6])
            method = "delivery" if status == "out" or x.delivers and status != "ready" and rnd.random() < 0.6 else "pickup"
            flows_ = ["new", *(before[status] if status != "delivered" else
                               ["confirmed", "preparing", "out" if method == "delivery" else "ready", "delivered"])]
            at = t0 - timedelta(days=rnd.uniform(0, 3) if status in ("new", "confirmed", "preparing", "out", "ready") else rnd.uniform(1, 90))
            lines = [{"food": li.food, "qty": q, "unit": li.unit, "rwf": li.rwf, "total": li.rwf * q}
                     for li, q in ((li, rnd.randint(1, 3)) for li in rnd.sample(listings[x.id], rnd.randint(2, 5)))]
            sub = sum(ln["total"] for ln in lines)
            fee = x.fee if method == "delivery" else 0
            pay = rnd.choice(["mtn", "airtel", "cash_delivery"] if method == "delivery" else ["mtn", "cash_pickup", "bank"])
            steps = [[st, (at + timedelta(hours=i * 2)).isoformat() + "Z", "buyer" if st in ("new",) or (st == "delivered" and i % 2) else "seller",
                      "Out of stock today" if st in ("cancelled", "declined") else ""] for i, st in enumerate(flows_)]
            paid = status == "delivered" and rnd.random() < 0.85
            o = Order(ref=f"YO-D{n + 1:05d}", user_id=who.id, seller_id=x.id, seller_name=x.business, lines=lines, subtotal=sub, fee=fee,
                      total=sub + fee, method=method, address="Demo address, KG 11 Ave" if method == "delivery" else "",
                      recipe=rnd.choice(["", "Isombe", "Ibirayi n'inyama", "Bean stew"]), lang=(who.prefs or {}).get("lang", "en"),
                      status=status, steps=steps, pay_mode=pay, pay_status="paid" if paid else "pending" if pay in ("mtn", "airtel") and status != "new" else "unpaid",
                      pay_ref="DEMO" + str(rnd.randint(100000, 999999)) if paid and pay in ("mtn", "airtel", "bank") else "",
                      stars=rnd.choice([0, 4, 5, 5, 3]) if status == "delivered" else 0, test=True, demo=True, at=at)
            if "confirmed" in flows_:
                o.invoice_no = f"YUM-INV-{next_number(s, 'invoice'):06d}"
            if paid:
                o.receipt_no = f"YUM-RCT-{next_number(s, 'receipt'):06d}"
            s.add(o)
            s.add(Event(user_id=who.id, kind="order", ref=o.ref, status="new", at=at))

        # A demo cook's recipes, and reviews from demo buyers.
        for title, ingredients, steps, foods, minutes in POSTS:
            p = Post(user_id=made["cook"].id, title=title, about="A demo recipe written for the presentation.", foods=foods,
                     ingredients=ingredients, steps=steps, minutes=minutes, serves=4, status="published",
                     views=rnd.randint(20, 300), demo=True, at=t0 - timedelta(days=rnd.randint(20, 80)))
            s.add(p)
            s.flush()
            for b in rnd.sample(buyers, 4):
                s.add(Review(user_id=b.id, post_id=p.id, stars=rnd.choice([3, 4, 4, 5, 5]), text=rnd.choice(COMMENTS), demo=True,
                             reply=rnd.choice(["", "Thank you!"]), at=t0 - timedelta(days=rnd.randint(1, 19))))

        for n, (cat, msg) in enumerate(COMPLAINTS):
            s.add(Feedback(user_id=rnd.choice(buyers).id, role="user", category=cat, message=msg + " (demo)",
                           status=["new", "new", "review", "resolved"][n % 4], priority="high" if cat in ("order", "seller") else "normal",
                           demo=True, at=t0 - timedelta(days=rnd.randint(0, 40))))

        # Months of activity for the charts: logins, chats and unlocks spread over 120 days.
        rids = list(ai.RECIPES)
        for b in [made["buyer"], *buyers]:
            for _ in range(rnd.randint(10, 40)):
                at = t0 - timedelta(days=rnd.uniform(0, 120))
                kind = rnd.choice(["login", "login", "chat", "chat", "unlock"])
                s.add(Event(user_id=b.id, kind=kind, at=at, ref=rnd.choice(["have", "price", "budget", "quick"]) if kind == "chat" else rnd.choice(rids) if kind == "unlock" else None,
                            tag=rnd.choice(["en", "rw", "fr"]) if kind == "chat" else None, credits=5 if kind == "unlock" else 0))
        s.commit()
    print("Demo database filled. Demo logins (the code is shown on screen in test mode):")
    for k, (p, n, _) in ACCOUNTS.items():
        print(f"  {k:7} 0{p[4:]}  {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
