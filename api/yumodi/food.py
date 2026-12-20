"""Recipes, AI suggestions, photo, chat, week plan, shopping and reminders."""
import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import activity, ai
from .account import current, has_pass, marks_of, me_out, pantry_of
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
    prefs, marks = me_out(u)["prefs"], marks_of(u, s)
    return {"prefs": prefs, "marks": marks, "have": [i.food for i in pantry_of(u, s)],
            "stars": marks["stars"], "avoid": prefs["avoid"], "people": prefs["people"]}


@router.get("/home")
def home(mood: str | None = None, u: User = Depends(current), s: Session = Depends(session)):
    p = person(u, s)
    common = {"have": p["have"], "avoid": p["avoid"], "stars": p["stars"], "people": p["people"]}
    mood = mood if mood in ai.MOODS else (p["prefs"]["moods"] or ["comfort"])[0]
    picks = ai.recommend(mood=mood, limit=7, **common)
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == week_of(activity.today())))
    return {"mood": mood, "picks": suggest(picks), "plan": plan_out(plan, p["people"]) if plan else None,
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


# ---- Week plan ------------------------------------------------------------------------------------
def week_of(d: date) -> str:
    return (d - timedelta(days=d.weekday())).isoformat()


def check_week(week: str) -> str:
    try:
        return week_of(date.fromisoformat(week))
    except ValueError:
        raise HTTPException(422, "Bad date.")


def plan_out(plan: Plan, people: int) -> dict:
    days = [{**card(d["recipe"]), "mood": d["mood"], "cost": ai.recipe_cost(d["recipe"], people),
             "rwf": ai.recipe_cost(d["recipe"], people)["rwf"]}
            if d and d["recipe"] in ai.RECIPES else None for d in plan.days]
    return {"week": plan.week, "days": days, "total": sum(d["rwf"] for d in days if d)}


class PlanIn(BaseModel):
    shuffle: int = Field(0, ge=0, le=1000)


class SwapIn(BaseModel):
    day: int = Field(ge=0, le=6)
    recipe: str | None = None


@router.get("/plan/{week}")
def get_plan(week: str, u: User = Depends(current), s: Session = Depends(session)):
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == check_week(week)))
    return plan_out(plan, me_out(u)["prefs"]["people"]) if plan else None


@router.post("/plan/{week}")
def make_plan(week: str, body: PlanIn, u: User = Depends(current), s: Session = Depends(session)):
    week, p = check_week(week), person(u, s)
    days = ai.plan_week(moods=p["prefs"]["moods"], people=p["people"], budget=p["prefs"]["budget"], have=p["have"],
                        avoid=p["avoid"], stars=p["stars"], shuffle=body.shuffle)
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == week))
    if plan:
        plan.days = days
    else:
        plan = Plan(user_id=u.id, week=week, days=days)
        s.add(plan)
    s.commit()
    return plan_out(plan, p["people"])


@router.get("/plan/{week}/swap/{day}")
def swap_ideas(week: str, day: int, u: User = Depends(current), s: Session = Depends(session)):
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == check_week(week)))
    p = person(u, s)
    used = {d["recipe"] for d in (plan.days if plan else []) if d}
    mood = plan.days[day]["mood"] if plan and 0 <= day < 7 and plan.days[day] else None
    return suggest(ai.recommend(mood=mood, have=p["have"], avoid=p["avoid"], stars=p["stars"], people=p["people"],
                                skip=used, limit=4))


@router.put("/plan/{week}")
def swap(week: str, body: SwapIn, u: User = Depends(current), s: Session = Depends(session)):
    week, p = check_week(week), person(u, s)
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == week))
    if not plan:
        plan = Plan(user_id=u.id, week=week, days=[None] * 7)
        s.add(plan)
    if body.recipe and body.recipe not in ai.RECIPES:
        raise HTTPException(404, "Recipe not found.")
    days = list(plan.days)
    days[body.day] = body.recipe and {"recipe": body.recipe, "mood": (p["prefs"]["moods"] or ["comfort"])[0],
                                      "rwf": ai.recipe_cost(body.recipe, p["people"])["rwf"]}
    plan.days = days
    s.commit()
    return plan_out(plan, p["people"])


@router.get("/plan/{week}/shopping")
def shopping(week: str, u: User = Depends(current), s: Session = Depends(session)):
    """Adds up the week's ingredients, takes away what is at home, and prices the rest at each market."""
    plan = s.scalar(select(Plan).where(Plan.user_id == u.id, Plan.week == check_week(week)))
    p = person(u, s)
    need: dict[str, dict] = {}
    for d in (plan.days if plan else []):
        if not d or d["recipe"] not in ai.RECIPES:
            continue
        r = ai.RECIPES[d["recipe"]]
        for i in r["ingredients"]:
            if i["food"] in ai.BASIC or i["food"] in p["have"]:
                continue
            n = need.setdefault(i["food"], {"food": i["food"], "grams": 0.0, "recipes": []})
            n["grams"] += (i["grams"] or 0) * p["people"] / (r["serves"] or 4)
            if d["recipe"] not in n["recipes"]:
                n["recipes"].append(d["recipe"])
    items = []
    for f, n in need.items():
        pr = ai.PRICE.get(f)
        items.append({**n, "grams": round(n["grams"]), "unit": pr["unit"] if pr else None,
                      "price": pr["now"] if pr else None, "next": pr["next"] if pr else None,
                      "rwf": round(n["grams"] / 1000 * pr["now"]) if pr and n["grams"] else None})
    items.sort(key=lambda i: -(i["rwf"] or 0))
    priced = [i for i in items if i["rwf"]]
    names = {ai.FOODS[i["food"]]["price"]: i for i in priced}
    markets = []
    for m in ai.PRICES["markets"]:
        rows = {r["food"]: r["price"] for r in ai.PRICES["prices"] if r["market_id"] == m["id"] and r["food"] in names}
        if len(rows) < len(names) or not names:
            continue  # only fair comparisons: the market must price the whole list
        markets.append({**m, "rwf": round(sum(names[f]["grams"] / 1000 * v for f, v in rows.items()))})
    markets.sort(key=lambda m: m["rwf"])
    return {"items": items, "total": sum(i["rwf"] for i in priced), "priced": len(priced), "markets": markets,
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
    today = plan.days[activity.today().weekday()] if plan else None
    out.insert(0, {"kind": "cook_today", "recipe": today["recipe"]} if today else {"kind": "make_plan"})
    for c in ai.COOKS["cooks"]:
        if c["id"] in p["marks"]["follow"]:
            out.append({"kind": "following", "cook": c["id"], "name": c["name"]})
    return out
