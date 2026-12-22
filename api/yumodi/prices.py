"""Which price an ingredient is costed at: the newest one Yumodi has, of any kind, always with its kind, source,
market and date, so every estimate can say where each number comes from.

Kinds, newest first wins (ties: the order of KINDS): a seller's price in the marketplace, a price an admin checked at
a market, a price published in a report, a reference estimate, a demo sample price, and the World Food Programme's
historical survey (shipped with Yumodi, never called current). No live price feed exists. A food with no usable
price stays without one: costs then say they are incomplete instead of guessing.
"""
import json
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import activity, ai
from .config import BASE
from .db import Listing, Market, PriceImport, PriceSeen, Seller, User

KINDS = {"seller": "Seller price", "manual": "Checked at the market", "reported": "Published report",
         "estimate": "Reference estimate", "demo": "Demo sample price", "historical": "Historical survey"}
RANK = {k: n for n, k in enumerate(KINDS)}
# Units a price can be given in, as people say them. Each turns into grams for costing (see grams_in).
UNITS = {"kg": "per kg", "g": "per g", "litre": "per litre", "piece": "each", "bunch": "per bunch", "dozen": "per dozen",
         "tray_30": "per tray of 30", "bag_25kg": "per 25 kg bag", "jerrycan_20l": "per 20-litre container"}
WFP_UNITS = {"KG": "kg", "L": "litre"}  # how the World Food Programme writes its units
DENSITY = {"oil": 920, "milk": 1030}  # grams in one litre; anything else is counted as water (1,000 g)
STALE_DAYS = 90  # older than this, a price is shown as "may be outdated"
FRESH_DAYS = 14  # a seller's or checked price this recent counts as current
REFERENCE = json.loads((BASE / "data" / "reference_prices.json").read_text(encoding="utf8"))


def grams_in(food: str, unit: str) -> float | None:
    """How many grams one unit holds, or None when Yumodi cannot know (a bunch of a food with no usual weight)."""
    litre, each = DENSITY.get(food, 1000), (ai.FOODS.get(food) or {}).get("grams")
    return {"kg": 1000, "g": 1, "bag_25kg": 25000, "litre": litre, "jerrycan_20l": 20 * litre, "piece": each, "bunch": each,
            "dozen": 12 * each if each else None, "tray_30": 30 * ai.FOODS["egg"]["grams"] if food == "egg" else None}.get(unit)


def day_of(observed: str) -> date:
    """A date from "2026-08-14" or a monthly source's "2026-08" (counted from the middle of the month)."""
    return date.fromisoformat(observed if len(observed) == 10 else observed + "-15")


def entry(food: str, rwf: int, unit: str, kind: str, source: str, observed: str, market: str, url: str = "",
          demo: bool = False, verified: str = "", notes: str = "") -> dict:
    g, age = grams_in(food, unit), (activity.today() - day_of(observed)).days
    return {"food": food, "rwf": rwf, "currency": "RWF", "unit": unit, "unit_text": UNITS.get(unit, unit),
            "per_kg": round(rwf * 1000 / g) if g else None, "kind": kind, "label": KINDS[kind], "source": source,
            "observed": observed, "market": market, "url": url, "demo": demo or kind == "demo", "verified": verified,
            "notes": notes, "age_days": age, "stale": age > STALE_DAYS, "current": kind in ("seller", "manual") and age <= FRESH_DAYS}


def candidates(s: Session, foods=None) -> dict[str, list[dict]]:
    """Every price Yumodi knows for these foods (all foods when None), of every kind."""
    out: dict[str, list[dict]] = {}
    want = set(foods) if foods is not None else None
    q = (select(Listing, Seller, Market).join(Seller, Seller.id == Listing.seller_id).join(Market, Market.id == Seller.market_id)
         .join(User, User.id == Seller.user_id).where(Seller.status == "verified", User.status == "active", Listing.available))
    for li, x, m in s.execute(q.where(Listing.food.in_(want)) if want is not None else q):
        out.setdefault(li.food, []).append(entry(li.food, li.rwf, li.unit, "seller", x.business, str(li.updated.date()), m.name, demo=x.demo))
    q = select(PriceSeen).where(PriceSeen.kind != "historical", PriceSeen.food != "")
    for o in s.scalars(q.where(PriceSeen.food.in_(want)) if want is not None else q):
        if o.kind in KINDS:
            out.setdefault(o.food, []).append(entry(o.food, o.rwf, o.unit, o.kind, o.source, o.observed, o.market, o.url,
                                                    verified=o.verified, notes=o.notes))
    for f, p in ai.PRICE.items():
        if want is None or f in want:
            out.setdefault(f, []).append(entry(f, p["now"], WFP_UNITS.get(p["unit"], p["unit"].lower()), "historical", ai.PRICES["source"], p["surveyed"],
                                               f"Middle of {p['markets']} surveyed markets outside Kigali", verified="verified"))
    return out


def best(prices: list[dict], market: str | None = None) -> dict | None:
    """The price to cost with: one that can be turned into grams, at the chosen market if there is one, newest first,
    then the more direct kind, then the cheaper."""
    usable = [p for p in prices if p["per_kg"]]
    return min(usable, key=lambda p: (bool(market) and p["market"] != market, p["age_days"], RANK[p["kind"]], p["per_kg"]), default=None)


def book(s: Session, foods=None, market: str | None = None) -> dict[str, dict]:
    return {f: b for f, ps in candidates(s, foods).items() if (b := best(ps, market))}


def import_reference(s: Session) -> PriceImport:
    """Adds the published prices in data/reference_prices.json as "reported" observations. Each row has a key, so a
    second import adds nothing. They are never marked verified: Yumodi did not check them at a market."""
    have = set(s.scalars(select(PriceSeen.key).where(PriceSeen.key.like("ref:%"))))
    run = PriceImport(source="reference", read=0, added=0, skipped=0, errors=[])
    for r in REFERENCE["prices"]:
        run.read += 1
        key = f"ref:{r['food']}:{r['market']}:{r['unit']}:{r['observed']}"[:120]
        if key in have or r["food"] not in ai.FOODS or r["unit"] not in UNITS:
            run.skipped += 1
            continue
        s.add(PriceSeen(food=r["food"], item=r["item"][:80], market=r["market"][:60], rwf=r["rwf"], unit=r["unit"], observed=r["observed"],
                        kind="reported", source=r["source"][:80], verified="unverified", notes=r["notes"][:300], url=r["url"][:300], key=key))
        have.add(key)
        run.added += 1
    s.add(run)
    return run
