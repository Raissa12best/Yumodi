"""Daily meals: breakfast, lunch and dinner from the recipe catalogue, costed ingredient by ingredient from the price
Yumodi has for each food (prices.book), after taking away what is at home.

Nothing is invented: an ingredient with no price, or a recipe line with no quantity, is listed as such and the meal is
marked incomplete. Salt, water and pepper (ai.BASIC) are taken to be at home and are not priced.
"""
import json

from . import ai
from .config import BASE

SLOTS = ("breakfast", "lunch", "dinner")
_M = json.loads((BASE / "data" / "meals.json").read_text(encoding="utf8"))
BREAKFAST = [r for r in _M["breakfast"] if r in ai.RECIPES]
SIDES = {r for r in _M["sides"] if r in ai.RECIPES}
MAINS = [r for r in ai.RECIPES if r not in BREAKFAST and r not in SIDES]
SHARE = {"breakfast": 0.25, "lunch": 0.35, "dinner": 0.40}  # how a day's budget is first shared out
FULL = float("inf")  # "at home, amount not given": counted as enough
REUSE = 0.15  # a dinner that uses what lunch already bought scores this much more per shared food (at most 2)
# A meal whose ingredients have no price looks free, so it would always "fit" the budget. It loses this much score for
# its share of unpriced ingredients instead: no price is ever made up for them.
UNPRICED = 0.5
_SWAP = ("instead", "substitut", "replace", "alternative", "can use", "or use")


def pantry_stock(items) -> dict[str, float]:
    """What is at home, in grams. An item with no amount counts as enough of it."""
    return {i.food: FULL if i.grams is None else float(i.grams) for i in items}


def cost(rid: str, people: int, book: dict, stock: dict) -> dict:
    """The meal's ingredients for this many people, each with its price, what is at home and what to buy. Uses up
    `stock` as it goes, so the next meal of the day does not count the same food at home twice."""
    r = ai.RECIPES[rid]
    k = people / (r["serves"] or 4)
    lines = []
    for i in r["ingredients"]:
        f = i["food"]
        if f in ai.BASIC:
            continue
        g = i["grams"] * k if i["grams"] else None
        at_home = stock.get(f, 0)
        have = min(at_home, g) if g is not None else (FULL if at_home else 0)
        if g is not None and f in stock:
            stock[f] = at_home - have
        # What to buy: the rest after what is at home; 0 when it is at home but the recipe gives no quantity.
        buy = max(0.0, g - have) if g is not None else (0.0 if have else None)
        p = book.get(f) if f else None
        rwf = round(g * p["per_kg"] / 1000) if g is not None and p else None
        why = ("Not in the food list" if not f else "No quantity in the recipe" if g is None else "No price yet" if not p else "")
        lines.append({"food": f, "text": i["text"], "grams": round(g) if g is not None else None,
                      "have": None if have == FULL else round(have), "buy": round(buy) if buy is not None else None,
                      "rwf": rwf, "buy_rwf": 0 if buy == 0 else round(buy * p["per_kg"] / 1000) if buy is not None and p else None,
                      "price": p, "missing": why})
    priced = [ln for ln in lines if ln["rwf"] is not None]
    value = sum(ln["rwf"] for ln in priced)
    return {"value": value, "to_buy": sum(ln["buy_rwf"] or 0 for ln in lines), "per_serving": round(value / people) if people else 0,
            "priced": len(priced), "of": len(lines), "complete": len(priced) == len(lines),
            "buy_complete": all(ln["buy_rwf"] is not None for ln in lines),
            "missing": [ln["text"] for ln in lines if ln["missing"]], "lines": lines}


def swaps(rid: str) -> list[str]:
    """The recipe's own tips about replacing an ingredient."""
    return [t for t in ai.RECIPES[rid]["tips"] if any(w in t.lower() for w in _SWAP)]


def norm(day) -> dict:
    """A stored day as {slot: {"recipe", "mood"}}. Plans made before breakfast and lunch existed held one dinner."""
    if not day:
        return {}
    if "recipe" in day:
        return {"dinner": {"recipe": day["recipe"], "mood": day.get("mood")}}
    return {k: v for k, v in day.items() if k in SLOTS and v and v.get("recipe") in ai.RECIPES}


def plan_day(*, p: dict, book: dict, stock: dict, used: dict[str, set], day: int = 0, shuffle: int = 0, only=SLOTS,
             keep: dict | None = None) -> dict:
    """Breakfast, lunch and dinner for one day, inside the day's budget where the prices allow.

    Each slot picks from its own recipes (breakfast dishes, or main dishes for lunch and dinner), never one the person
    must avoid (ai.recommend applies the allergy rule), not one used earlier in the week while others are left, and not
    the same dish twice in a day. Among those whose shopping fits what is left of the day's budget, the person's usual
    scores decide (mood, food at home, taste), less for ingredients with no price (UNPRICED); a dinner gets a little
    more for using what lunch already needs. If none
    fits, the cheapest are taken and the day shows it is over budget. `only` remakes some meals and keeps the rest.
    """
    moods = [m for m in p["prefs"]["moods"] if m in ai.MOODS] or ["comfort", "quick", "budget"]
    mood = moods[day % len(moods)]
    score = {x["id"]: x["score"] for x in ai.recommend(mood=mood, have=p["have"], avoid=p["avoid"], stars=p["stars"],
                                                       people=p["people"], limit=len(ai.RECIPES))}
    out, left = dict(keep or {}), float(p["day_budget"])
    for slot in SLOTS:  # meals that stay use their share of the budget and of the food at home first
        if slot not in only and out.get(slot):
            left -= cost(out[slot]["recipe"], p["people"], book, stock)["to_buy"]
    for n, slot in enumerate(SLOTS):
        if slot not in only:
            continue
        today = {v["recipe"] for v in out.values() if v}
        pool = [r for r in (BREAKFAST if slot == "breakfast" else MAINS) if r in score and r not in today]
        fresh = [r for r in pool if r not in used[slot]] or pool
        if not fresh:
            out[slot] = None
            continue
        rest = sum(SHARE[x] for x in SLOTS[n:] if x in only)
        allow = max(left, 0) * SHARE[slot] / rest
        lunch = set() if slot != "dinner" or not out.get("lunch") else {i["food"] for i in ai.RECIPES[out["lunch"]["recipe"]]["ingredients"]} - ai.BASIC
        priced = []
        for r in fresh:
            c = cost(r, p["people"], book, dict(stock))
            shared = len(lunch & {i["food"] for i in ai.RECIPES[r]["ingredients"]})
            priced.append((r, c, score[r] + REUSE * min(shared, 2) - UNPRICED * (1 - c["priced"] / max(c["of"], 1))))
        fit = [x for x in priced if x[1]["to_buy"] <= allow]
        ranked = sorted(fit or sorted(priced, key=lambda x: x[1]["to_buy"])[:3], key=lambda x: -x[2])
        r = ranked[(shuffle + day) % min(3, len(ranked)) if shuffle else 0][0]
        left -= cost(r, p["people"], book, stock)["to_buy"]  # uses up the food at home for real
        used[slot].add(r)
        out[slot] = {"recipe": r, "mood": mood}
    return out
