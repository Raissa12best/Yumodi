"""Recipes, AI suggestions, photo, chat, week plan, shopping and reminders."""
import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import activity, ai, meals
from . import prices as price_book
from .account import current, has_pass, marks_of, me_out, pantry_of
from .market import offers
from .config import BASE
from .db import Plan, PriceReport, User, now, session

router = APIRouter(tags=["food"])
PUBLIC = "public, max-age=300, stale-while-revalidate=86400"  # a CDN can answer these for everyone


# ---- Open to everyone (cached) ------------------------------------------------------------------
def card(rid: str) -> dict:
    r = ai.RECIPES[rid]
    mins, guess = ai.minutes(rid)
    return {"id": rid, "name": r["name"], "origin": r["origin"], "photo": r["photo"], "minutes": mins,
            "minutes_ai": guess, "waits": ai.waits(rid), "flags": r["flags"], "moods": ai.SCORES[rid]["moods"] if ai.READY else {}, "cost": ai.recipe_cost(rid, 4),
            "about": r["about"], "foods": [i["food"] for i in r["ingredients"] if i["food"] not in ai.BASIC]}


_CATALOG = json.dumps({"recipes": [card(r) for r in ai.RECIPES], "foods": list(ai.FOODS.values()), "cooks": ai.COOKS,
                       "photos": ai.PHOTOS, "moods": ai.MOODS if ai.READY else []}, ensure_ascii=False, separators=(",", ":")).encode()
_PRICES = json.dumps(ai.PRICES, ensure_ascii=False, separators=(",", ":")).encode()
_REPORT = json.dumps({p.stem: json.loads(p.read_text(encoding="utf8"))
                      for p in sorted((BASE / "reports").glob("*.json"))}).encode()


def ready(data: bytes) -> Response:
    """Sends an answer prepared at start-up: no database, no work per request."""
    return Response(data, media_type="application/json", headers={"Cache-Control": PUBLIC})


@router.get("/catalog")
async def catalog():
    return ready(_CATALOG)


@router.get("/prices")
async def prices():
    return ready(_PRICES)


@router.get("/ai/report")
async def ai_report():
    """How well each model did in testing, including its limits."""
    return ready(_REPORT)


class MatchIn(BaseModel):
    mood: str | None = None
    have: list[str] = Field([], max_length=40)
    avoid: list[str] = Field([], max_length=8)
    budget: int | None = Field(None, ge=100)
    minutes: int | None = Field(None, ge=1)
    people: int = Field(4, ge=1, le=20)


@router.post("/try/match")
def try_match(body: MatchIn):
    """The landing page demo: no account needed."""
    return suggest(ai.recommend(mood=body.mood, have=body.have, avoid=body.avoid, budget=body.budget,
                                max_minutes=body.minutes, people=body.people, limit=6))


async def read_photo(photo: UploadFile) -> bytes:
    data = await photo.read(8_000_001)
    if len(data) > 8_000_000:
        raise HTTPException(413, "This photo is too big. Please use one under 8 MB.")
    return data


@router.post("/snap")
async def snap(photo: UploadFile):
    from starlette.concurrency import run_in_threadpool
    data = await read_photo(photo)
    try:
        return {"foods": await run_in_threadpool(ai.see, data)}  # the photo is never saved
    except (OSError, ValueError, SyntaxError):
        raise HTTPException(422, "We could not open this photo. Please try another one.")


def suggest(picks: list[dict]) -> list[dict]:
    return [{**card(p["id"]), **p} for p in picks]


# ---- For one person -----------------------------------------------------------------------------
def person(u: User, s: Session) -> dict:
    prefs, marks, pantry = me_out(u)["prefs"], marks_of(u, s), pantry_of(u, s)
    return {"prefs": prefs, "marks": marks, "have": [i.food for i in pantry], "stock": meals.pantry_stock(pantry),
            "stars": marks["stars"], "avoid": prefs["avoid"], "people": prefs["people"],
            "day_budget": prefs.get("day_budget") or round(prefs["budget"] / 7)}


@router.get("/home")
def home(mood: str | None = None, u: User = Depends(current), s: Session = Depends(session)):
    p = person(u, s)
    common = {"have": p["have"], "avoid": p["avoid"], "stars": p["stars"], "people": p["people"]}
    mood = mood if mood in ai.MOODS else (p["prefs"]["moods"] or ["comfort"])[0]
    picks = ai.recommend(mood=mood, limit=7, **common)
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == week_of(activity.today())))
    return {"mood": mood, "picks": suggest(picks), "plan": plan_out(plan, p, s) if plan else None,
            "use_soon": use_soon(u, s)}


@router.post("/match")
def match(body: MatchIn, u: User = Depends(current), s: Session = Depends(session)):
    p = person(u, s)
    return suggest(ai.recommend(mood=body.mood, have=body.have or p["have"], avoid=sorted({*p["avoid"], *body.avoid}),
                                stars=p["stars"], budget=body.budget, max_minutes=body.minutes, people=p["people"],
                                limit=12))


@router.get("/recipes/{rid}")
def recipe(rid: str, people: int | None = None, u: User = Depends(current), s: Session = Depends(session)):
    r = ai.RECIPES.get(rid)
    if not r:
        raise HTTPException(404, "Recipe not found.")
    p = person(u, s)
    people = min(max(people or p["people"], 1), 20)
    open_ = has_pass(u) or rid in p["marks"]["unlock"]
    have = set(p["have"])
    return {**card(rid), "people": people, "serves": r["serves"], "cost": ai.recipe_cost(rid, people),
            "ingredients": [{**i, "have": i["food"] in have} for i in r["ingredients"]],
            "steps": r["steps"] if open_ else r["steps"][:1], "step_count": len(r["steps"]), "open": open_,
            "tips": r["tips"] if open_ else [], "credit": r["credit"], "saved": rid in p["marks"]["save"],
            "stars": p["stars"].get(rid, 0), "warning": ai.blocked(rid, p["avoid"])}


# ---- Chat ---------------------------------------------------------------------------------------
class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


@router.post("/chat")
def chat(body: ChatIn, u: User = Depends(current), s: Session = Depends(session)):
    out = answer(body, person(u, s))
    # Only the language and the topic are kept, never the message itself.
    activity.record(s, u.id, "chat", ref=out["understood"]["intent"][:60], tag=out["understood"]["lang"])
    return out


def answer(body: ChatIn, p: dict) -> dict:
    """Understands the message with the trained chat model, then answers with facts from the other models.

    The reply is sent as a key plus facts; the app writes the sentence in the person's language.
    """
    q = ai.understand(body.text)
    common = {"avoid": p["avoid"], "stars": p["stars"], "people": p["people"]}
    intent, foods = q["intent"], q["foods"]
    # A model that is unsure says so, unless the message itself gives clear facts.
    if q["sure"] < 0.35 and not foods and not q["budget"] and not q["minutes"]:
        return {"reply": "unsure", "understood": q, "recipes": []}
    if intent == "price" and foods:
        rows = [{"food": f, **ai.PRICE[f]} for f in foods if f in ai.PRICE]
        if rows:
            cheap = cheapest(next(iter(rows))["food"])
            return {"reply": "price", "understood": q, "prices": rows, "cheapest": cheap, "recipes": []}
        return {"reply": "no_price", "understood": q, "recipes": []}
    if intent in ("hello", "help") and not foods and not q["budget"]:
        return {"reply": intent, "understood": q, "recipes": []}
    if intent == "plan" and not foods:
        return {"reply": "plan", "understood": q, "recipes": []}
    mood = intent if intent in ai.MOODS else None
    picks = ai.recommend(mood=mood, have=foods or p["have"], budget=q["budget"], max_minutes=q["minutes"], limit=3, **common)
    if foods:
        picks = [x for x in picks if x["have"]]
    return {"reply": "recipes" if picks else "none", "understood": q, "recipes": suggest(picks)}


def cheapest(food: str) -> dict | None:
    name = ai.FOODS[food]["price"]
    rows = [p for p in ai.PRICES["prices"] if p["food"] == name]
    if not rows:
        return None
    best = min(rows, key=lambda r: r["price"])
    market = next(m for m in ai.PRICES["markets"] if m["id"] == best["market_id"])
    return {"market": market["name"], "district": market["district"], "price": best["price"], "unit": best["unit"]}


# ---- Week plan: breakfast, lunch and dinner every day -----------------------------------------------
def week_of(d: date) -> str:
    return (d - timedelta(days=d.weekday())).isoformat()


def check_week(week: str) -> str:
    try:
        return week_of(date.fromisoformat(week))
    except ValueError:
        raise HTTPException(422, "Bad date.")


def meal_out(m: dict, slot: str, p: dict, book: dict, stock: dict) -> dict:
    """One planned meal: its card, its costs ingredient by ingredient, and the recipe's own swap tips."""
    rid = m["recipe"]
    return {**card(rid), "slot": slot, "mood": m.get("mood"), "people": p["people"], "serves": ai.RECIPES[rid]["serves"],
            "cost": meals.cost(rid, p["people"], book, stock), "swaps": meals.swaps(rid)}


def plan_out(plan: Plan, p: dict, s: Session) -> dict:
    """The week with every meal costed now, from the newest prices (prices.book), using up the food at home in order:
    Monday breakfast first. Day totals add up the three meals; the week adds up the days."""
    book, stock = price_book.book(s), dict(p["stock"])
    days = []
    for n, raw in enumerate(plan.days):
        d = meals.norm(raw)
        ms = {slot: meal_out(d[slot], slot, p, book, stock) if d.get(slot) else None for slot in meals.SLOTS}
        got = [m for m in ms.values() if m]
        value, buy = sum(m["cost"]["value"] for m in got), sum(m["cost"]["to_buy"] for m in got)
        days.append({"day": n, **ms, "value": value, "to_buy": buy, "budget": p["day_budget"], "left": p["day_budget"] - buy,
                     "complete": all(m["cost"]["complete"] for m in got) and len(got) == 3})
    value, buy = sum(d["value"] for d in days), sum(d["to_buy"] for d in days)
    return {"week": plan.week, "days": days, "value": value, "to_buy": buy, "total": buy, "budget": p["prefs"]["budget"],
            "day_budget": p["day_budget"], "left": p["prefs"]["budget"] - buy, "people": p["people"],
            "complete": all(d["complete"] for d in days)}


def make_days(p: dict, s: Session, shuffle: int = 0, old=None, only_day: int | None = None, only=meals.SLOTS) -> list:
    """New meals for the week, or only for one day (and only some of its meals), keeping everything else."""
    book, stock = price_book.book(s), dict(p["stock"])
    days = [meals.norm(d) for d in (old or [None] * 7)]
    used = {slot: {d[slot]["recipe"] for n, d in enumerate(days) if d.get(slot) and n != only_day} for slot in meals.SLOTS}
    for n in range(7):
        if only_day is None or n == only_day:
            days[n] = meals.plan_day(p=p, book=book, stock=stock, used=used, day=n, shuffle=shuffle, only=only,
                                     keep=days[n] if only_day is not None else None)
        else:  # a day that stays still uses up the food at home before the later days
            for slot in meals.SLOTS:
                if days[n].get(slot):
                    meals.cost(days[n][slot]["recipe"], p["people"], book, stock)
    return days


def plan_of(u: User, s: Session, week: str) -> Plan | None:
    return s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == week))


class PlanIn(BaseModel):
    shuffle: int = Field(0, ge=0, le=1000)


class SwapIn(BaseModel):
    day: int = Field(ge=0, le=6)
    meal: str = Field("dinner", pattern="^(breakfast|lunch|dinner)$")
    recipe: str | None = None


@router.get("/plan/{week}")
def get_plan(week: str, u: User = Depends(current), s: Session = Depends(session)):
    plan = plan_of(u, s, check_week(week))
    return plan_out(plan, person(u, s), s) if plan else None


@router.post("/plan/{week}")
def make_plan(week: str, body: PlanIn, u: User = Depends(current), s: Session = Depends(session)):
    """A new week: breakfast, lunch and dinner for seven days."""
    week, p = check_week(week), person(u, s)
    days = make_days(p, s, body.shuffle)
    plan = plan_of(u, s, week)
    if plan:
        plan.days = days
    else:
        plan = Plan(user_id=u.id, week=week, days=days)
        s.add(plan)
    s.commit()
    return plan_out(plan, p, s)


@router.post("/plan/{week}/day/{day}")
def make_day(week: str, day: int, body: PlanIn, u: User = Depends(current), s: Session = Depends(session)):
    """A new breakfast, lunch and dinner for one day; the other days stay as they are."""
    if not 0 <= day <= 6:
        raise HTTPException(422, "Bad day.")
    week, p = check_week(week), person(u, s)
    plan = plan_of(u, s, week)
    if not plan:
        plan = Plan(user_id=u.id, week=week, days=[None] * 7)
        s.add(plan)
    plan.days = make_days(p, s, body.shuffle, old=plan.days, only_day=day)
    s.commit()
    return plan_out(plan, p, s)


@router.get("/plan/{week}/swap/{day}")
def swap_ideas(week: str, day: int, meal: str = Query("dinner", pattern="^(breakfast|lunch|dinner)$"),
               u: User = Depends(current), s: Session = Depends(session)):
    """Other dishes for one meal: right for that meal, not already in the week, never one the person must avoid."""
    plan, p = plan_of(u, s, check_week(week)), person(u, s)
    days = [meals.norm(d) for d in (plan.days if plan else [])]
    used = {d[meal]["recipe"] for d in days if d.get(meal)} | ({v["recipe"] for v in days[day].values()} if 0 <= day < len(days) else set())
    mood = days[day][meal]["mood"] if 0 <= day < len(days) and days[day].get(meal) else None
    pool = set(meals.BREAKFAST if meal == "breakfast" else meals.MAINS)
    picks = [x for x in ai.recommend(mood=mood, have=p["have"], avoid=p["avoid"], stars=p["stars"], people=p["people"],
                                     skip=used, limit=len(ai.RECIPES)) if x["id"] in pool][:4]
    book = price_book.book(s)
    return [{**x, "plan_cost": meals.cost(x["id"], p["people"], book, dict(p["stock"]))} for x in suggest(picks)]


@router.put("/plan/{week}")
def swap(week: str, body: SwapIn, u: User = Depends(current), s: Session = Depends(session)):
    """Replaces one meal of one day (or removes it, with no recipe). The other meals and days stay."""
    week, p = check_week(week), person(u, s)
    if body.recipe and body.recipe not in ai.RECIPES:
        raise HTTPException(404, "Recipe not found.")
    plan = plan_of(u, s, week)
    if not plan:
        plan = Plan(user_id=u.id, week=week, days=[None] * 7)
        s.add(plan)
    days = [meals.norm(d) for d in plan.days]
    days[body.day] = {**days[body.day], body.meal: body.recipe and {"recipe": body.recipe, "mood": (p["prefs"]["moods"] or ["comfort"])[0]}}
    plan.days = days
    s.commit()
    return plan_out(plan, p, s)


@router.get("/plan/{week}/shopping")
def shopping(week: str, day: int | None = Query(None, ge=0, le=6), u: User = Depends(current), s: Session = Depends(session)):
    """Everything the week's meals (or one day's) need, added up per food, after what is at home, with the price each
    is costed at and where sellers sell it. Food at home is used up in plan order, so it is never counted twice."""
    plan, p = plan_of(u, s, check_week(week)), person(u, s)
    out = plan_out(plan, p, s) if plan else {"days": []}
    need: dict[str, dict] = {}
    home: dict[str, dict] = {}
    unlinked: list[dict] = []
    for d in out["days"]:
        if day is not None and d["day"] != day:
            continue
        for slot in meals.SLOTS:
            m = d[slot]
            for ln in (m["cost"]["lines"] if m else []):
                where = {"day": d["day"], "slot": slot, "recipe": m["id"], "name": m["name"]}
                if not ln["food"]:
                    unlinked.append({"text": ln["text"], **where})
                    continue
                if ln["buy"] == 0:
                    home.setdefault(ln["food"], {"food": ln["food"], "meals": []})["meals"].append(where)
                    continue
                n = need.setdefault(ln["food"], {"food": ln["food"], "grams": 0, "known": True, "rwf": 0, "price": ln["price"], "meals": []})
                n["grams"] += ln["buy"] or 0
                n["known"] = n["known"] and ln["buy"] is not None
                n["rwf"] = None if n["rwf"] is None or ln["buy_rwf"] is None else n["rwf"] + ln["buy_rwf"]
                n["meals"].append(where)
    sold = offers(s, list(need))
    items = []
    for f, n in need.items():
        o = [x for x in sold[f] if x["available"]]
        items.append({**n, "missing": "" if n["rwf"] is not None else "No quantity in a recipe" if not n["known"] else "No price yet",
                      "sellers": len(o), "cheapest": o[0] if o else None})
    items.sort(key=lambda i: -(i["rwf"] or 0))
    priced = [i for i in items if i["rwf"] is not None]
    # The World Food Programme comparison of whole lists per surveyed market (historical, outside Kigali).
    names = {ai.FOODS[i["food"]]["price"]: i for i in priced if ai.FOODS[i["food"]]["price"]}
    markets = []
    for m in ai.PRICES["markets"]:
        rows = {r["food"]: r["price"] for r in ai.PRICES["prices"] if r["market_id"] == m["id"] and r["food"] in names}
        if len(rows) < len(names) or not names:
            continue  # only fair comparisons: the market must price the whole list
        markets.append({**m, "rwf": round(sum(names[f]["grams"] / 1000 * v for f, v in rows.items()))})
    markets.sort(key=lambda m: m["rwf"])
    return {"items": items, "at_home": list(home.values()), "unlinked": unlinked, "total": sum(i["rwf"] for i in priced),
            "priced": len(priced), "complete": len(priced) == len(items), "day": day, "markets": markets,
            "surveyed": ai.PRICES["latest"], "source": ai.PRICES["source"]}


class ReportIn(BaseModel):
    market_id: int
    food: str
    rwf: int = Field(ge=10, le=100_000)


@router.post("/prices/report")
def report_price(body: ReportIn, u: User = Depends(current), s: Session = Depends(session)):
    if body.food not in ai.FOODS or body.market_id not in {m["id"] for m in ai.PRICES["markets"]}:
        raise HTTPException(404, "Not found.")
    s.add(PriceReport(user_id=u.id, market_id=body.market_id, food=body.food, rwf=body.rwf))
    s.commit()
    return {"ok": True}


# ---- Reminders --------------------------------------------------------------------------------------
def use_soon(u: User, s: Session) -> list[dict]:
    return [{"food": i.food, "days": d} for i in pantry_of(u, s) if (d := (i.use_by.date() - now().date()).days) <= 3]


@router.get("/news")
def news(u: User = Depends(current), s: Session = Depends(session)):
    """Reminders made only from real facts: this person's food, plan and pass, and price forecasts."""
    p, out = person(u, s), []
    for x in use_soon(u, s):
        out.append({"kind": "use_soon", **x})
    changes = sorted(((f, v["next"] / v["now"] - 1, v) for f, v in ai.PRICE.items() if v["now"]), key=lambda t: t[1])
    for f, c, v in [c for c in changes[:2] if c[1] < -0.01] + [c for c in changes[-2:] if c[1] > 0.01]:
        out.append({"kind": "price_down" if c < 0 else "price_up", "food": f, "percent": round(abs(c) * 100, 1), **v})
    if u.pass_until:
        left = (u.pass_until - now()).days
        if 0 <= left <= 2:
            out.append({"kind": "pass_ending", "days": left})
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == week_of(activity.today())))
    today = meals.norm(plan.days[activity.today().weekday()]) if plan else {}
    first = next((today[m]["recipe"] for m in ("dinner", "lunch", "breakfast") if today.get(m)), None)
    out.insert(0, {"kind": "cook_today", "recipe": first, "meals": {m: v["recipe"] for m, v in today.items()}} if first
               else {"kind": "make_plan"})
    for c in ai.COOKS["cooks"]:
        if c["id"] in p["marks"]["follow"]:
            out.append({"kind": "following", "cook": c["id"], "name": c["name"]})
    return out
