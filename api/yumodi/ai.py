"""Runs the trained models. Everything is loaded once into memory, so answers take milliseconds.

Training and testing live in /ai. This file only uses the results: it needs numpy and onnxruntime.
"""
import io
import json
import re
from functools import lru_cache

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from .config import BASE

DATA, MODELS = BASE / "data", BASE / "models"


def _json(name: str):
    return json.loads((DATA / name).read_text(encoding="utf8"))


RECIPES = {r["id"]: r for r in _json("recipes.json")}
# Made by train_taste.py. Until that model is trained, moods, taste and estimated times are simply switched off.
SCORES = _json("scores.json") if (DATA / "scores.json").exists() else {}
FOODS = {f["id"]: f for f in _json("foods.json")}
PRICES = _json("prices.json")
PHOTOS = _json("photos.json")
COOKS = _json("cooks.json")
MOODS = ["comfort", "quick", "budget", "fresh", "strong", "family", "festive"]
BASIC = {f for f, v in FOODS.items() if "basic" in v["flags"]}
AVOID = {"peanuts": {"nuts"}, "dairy": {"milk"}, "gluten": {"gluten"}, "fish": {"fish"}, "eggs": {"egg"},
         "halal": {"pork", "alcohol"}, "vegetarian": {"meat", "fish"}, "pescatarian": {"meat"}}
PHOTO_FOOD = {"Tomato": "tomato", "Onion": "onion", "Garlic": "garlic", "Ginger": "ginger", "Pepper": "bell_pepper",
              "Carrots": "carrot", "Cabbage": "cabbage", "Aubergine": "eggplant", "Potato": "potato", "Leek": "leek",
              "Mushroom": "mushroom", "Cucumber": "cucumber", "Zucchini": "zucchini", "Red-Beet": "beetroot",
              "Avocado": "avocado", "Banana": "banana", "Lemon": "lemon", "Lime": "lemon", "Orange": "orange",
              "Mango": "mango", "Pineapple": "pineapple", "Papaya": "papaya", "Apple": "apple", "Satsumas": "orange"}


# ---- Prices ------------------------------------------------------------------------------------
def _middle_prices() -> dict[str, dict]:
    """Country-wide middle price per food, now and next month, across every surveyed market."""
    out = {}
    for fid, f in FOODS.items():
        rows = [p for p in PRICES["prices"] if f["price"] and p["food"] == f["price"]]
        if rows:
            out[fid] = {"now": round(float(np.median([r["price"] for r in rows]))),
                        "next": round(float(np.median([r["forecast"] for r in rows]))), "unit": rows[0]["unit"],
                        "markets": len(rows), "surveyed": max(r["surveyed"] for r in rows)}
    return out


PRICE = _middle_prices()


@lru_cache(maxsize=4096)
def recipe_cost(rid: str, people: int) -> dict:
    """Lowest possible cost: adds only ingredients with a surveyed price, and says how many that is.

    "main" is False when the meat or fish has no price: the sum would then be misleading.
    """
    r = RECIPES[rid]
    scale = people / (r["serves"] or 4)
    total, known, count, main = 0.0, 0, 0, True
    for i in r["ingredients"]:
        if i["food"] in BASIC:
            continue
        count += 1
        if i["food"] in PRICE and i["grams"]:
            total += i["grams"] * scale / 1000 * PRICE[i["food"]]["now"]
            known += 1
        elif i["food"] and {"meat", "fish"} & set(FOODS[i["food"]]["flags"]) and "optional" not in i["text"] \
                and i["food"] != "broth":
            main = False
    return {"rwf": int(round(total, -1)), "priced": known, "of": count, "main": main and known > 0}


# ---- Photo model -------------------------------------------------------------------------------
_V = {k: v for k, v in np.load(MODELS / "vision.npz").items()}
_OPTIONS = ort.SessionOptions()
_OPTIONS.intra_op_num_threads = 2
_NET = ort.InferenceSession(str(MODELS / "vision_backbone.onnx"), _OPTIONS)
_KIND = np.float16 if "16" in _NET.get_inputs()[0].type else np.float32
_MEAN, _STD = np.array([0.485, 0.456, 0.406]), np.array([0.229, 0.224, 0.225])


def _square(im: Image.Image) -> np.ndarray:
    w, h = im.size
    s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2)).resize((256, 256), 3)
    return ((np.asarray(im) / 255.0 - _MEAN) / _STD).transpose(2, 0, 1)


def classify(images: list[Image.Image]) -> np.ndarray:
    x = np.stack([_square(i) for i in images]).astype(_KIND)
    f = _NET.run(None, {_NET.get_inputs()[0].name: x})[0].astype(np.float32)
    s = ((f - _V["mean"]) / _V["scale"]) @ _V["coef"].T + _V["bias"]
    e = np.exp(s - s.max(1, keepdims=True))
    return e / e.sum(1, keepdims=True)


def see(data: bytes) -> list[dict]:
    """The three best guesses for the whole photo: exactly the way the model was tested."""
    try:
        im = Image.open(io.BytesIO(data))
    except Image.DecompressionBombError:  # Pillow refuses the very largest sizes itself
        raise ValueError("photo too large") from None
    if im.width * im.height > 60_000_000:
        raise ValueError("photo too large")
    im.draft("RGB", (1200, 1200))
    im = ImageOps.exif_transpose(im).convert("RGB")
    row = classify([im])[0]
    found: dict[str, float] = {}
    for k in np.argsort(-row)[:3]:
        food = PHOTO_FOOD.get(str(_V["classes"][k]))
        if food and row[k] >= 0.02:
            found.setdefault(food, float(row[k]))
    return [{"food": f, "sure": round(p, 2)} for f, p in found.items()]


# ---- Chat model --------------------------------------------------------------------------------
_WORD = {w: fid for fid, f in FOODS.items() for k in ("en", "rw", "fr") for w in f[k]}
_FOOD = re.compile(r"\b(" + "|".join(sorted((re.escape(w) for w in _WORD), key=len, reverse=True)) + r")\b")


class _Classifier:
    """Same maths as the trained scikit-learn pipeline, in a few lines of numpy."""

    def __init__(self, name: str):
        z = np.load(MODELS / f"chat_{name}.npz")
        self.col = {str(g): i for i, g in enumerate(z["grams"])}
        self.idf, self.coef, self.bias, self.classes = z["idf"], z["coef"], z["bias"], z["classes"]

    @staticmethod
    def _grams(text: str):
        for w in text.lower().split():
            w = f" {w} "
            for n in (2, 3, 4):
                yield w[:n]
                if len(w) <= n:
                    break
                for k in range(1, len(w) - n + 1):
                    yield w[k:k + n]

    def predict(self, text: str) -> tuple[str, float]:
        x = np.zeros(len(self.idf), np.float32)
        for g in self._grams(text):
            i = self.col.get(g)
            if i is not None:
                x[i] += 1
        seen = x > 0
        x[seen] = (1 + np.log(x[seen])) * self.idf[seen]
        x /= max(float(np.linalg.norm(x)), 1e-9)
        s = self.coef @ x + self.bias
        p = np.exp(s - s.max())
        p /= p.sum()
        k = int(p.argmax())
        return str(self.classes[k]), float(p[k])


_INTENT, _LANG = _Classifier("intent"), _Classifier("language")


def find_foods(text: str) -> list[str]:
    seen = dict.fromkeys(_WORD[m[1]] for m in _FOOD.finditer(text.lower().replace("’", "'")))
    return [f for f in seen if f not in BASIC]


def understand(text: str) -> dict:
    low = text.lower().replace("’", "'")[:300]
    intent, sure = _INTENT.predict(re.sub(r"\d+", "qqnumber", _FOOD.sub("qqfood", low)))
    lang, _ = _LANG.predict(low)
    money = re.search(r"(\d[\d ,.]*)\s*(?:rwf|frw|francs?|amafaranga)|(?:rwf|frw|amafaranga)\s*(\d[\d ,.]*)", low)
    time = re.search(r"(\d+)\s*(?:min|iminota)|iminota\s*(\d+)", low)
    number = lambda m: int(re.sub(r"\D", "", m[1] or m[2])) if m else None
    return {"intent": intent, "sure": round(sure, 2), "lang": lang, "foods": find_foods(low),
            "budget": number(money), "minutes": number(time)}


# ---- Recommendations ---------------------------------------------------------------------------
_IDS = list(RECIPES)
_ROW = {r: n for n, r in enumerate(_IDS)}
READY = all(i in SCORES for i in _IDS)
_TASTE = np.array([SCORES[i]["taste"] for i in _IDS], np.float32) if READY else None
_MOOD = np.array([[SCORES[i]["moods"][m] for m in MOODS] for i in _IDS], np.float32) if READY else None
_NEED = [{i["food"] for i in RECIPES[r]["ingredients"] if i["food"] not in BASIC and "optional" not in i["text"]}
         for r in _IDS]
WEIGHT = {"mood": 0.4, "pantry": 0.4, "taste": 0.2}


def blocked(rid: str, avoid: list[str]) -> bool:
    """A safety rule, not a model: a recipe with a flagged ingredient is never suggested."""
    flags = set(RECIPES[rid]["flags"])
    return any(flags & AVOID.get(a, set()) for a in avoid)


_LONG = re.compile(r"(\d+)(?:\s*(?:[–-]|to)\s*(\d+))?\s*(hour|min)")
_WAITING = re.compile(r"soak|marinat|overnight|refrigerat|chill|rest\b|rise|set aside|store")


def _step_times(rid: str) -> tuple[int, bool]:
    """Minutes of cooking written in the steps, and whether there is also soaking or resting time."""
    cooking, wait = 0, False
    for sentence in re.split(r"[.;!]\s", ". ".join(RECIPES[rid]["steps"]).lower()):
        mins = sum(int(b or a) * (60 if u == "hour" else 1) for a, b, u in _LONG.findall(sentence))
        if _WAITING.search(sentence):
            wait = wait or mins >= 30 or "overnight" in sentence
        else:
            cooking += mins
    return cooking, wait


_STEP_TIMES = {r: _step_times(r) for r in RECIPES}


def waits(rid: str) -> bool:
    return _STEP_TIMES[rid][1]


def minutes(rid: str) -> tuple[int | None, bool]:
    """Cooking time, and whether it is an AI estimate. An estimate is never shorter than the written steps."""
    m = RECIPES[rid]["minutes"]
    if m or not READY:
        return m, False
    return max(SCORES[rid]["minutes_estimate"], _STEP_TIMES[rid][0]), True


def taste_of(stars: dict[str, int]) -> np.ndarray | None:
    """What this person likes, learned from their own stars: liked dishes pull, disliked dishes push."""
    if not READY:
        return None
    v = np.zeros(_TASTE.shape[1])
    for rid, s in stars.items():
        if rid in _ROW:
            v += (s - 3) / 2 * _TASTE[_ROW[rid]]
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else None


def recommend(*, mood: str | None = None, have=(), avoid=(), stars: dict | None = None, budget: int | None = None,
              max_minutes: int | None = None, people: int = 4, skip=frozenset(), limit: int = 10) -> list[dict]:
    taste, own = taste_of(stars or {}), set(have)
    out = []
    for n, rid in enumerate(_IDS):
        if rid in skip or blocked(rid, avoid):
            continue
        cost = recipe_cost(rid, people)
        if (max_minutes or mood == "quick") and waits(rid):
            continue  # overnight soaking is not a quick meal
        if max_minutes and (minutes(rid)[0] or 999) > max_minutes or budget and (cost["rwf"] > budget or not cost["main"]):
            continue
        need = _NEED[n]
        why = {}
        if READY and mood in MOODS:
            why["mood"] = float(_MOOD[n, MOODS.index(mood)])
        if own:
            why["pantry"] = len(need & own) / max(len(need), 1)
        if taste is not None:
            why["taste"] = (float(_TASTE[n] @ taste) + 1) / 2
        score = sum(WEIGHT[k] * v for k, v in why.items()) / sum(WEIGHT[k] for k in why) if why else float(_MOOD[n].max()) if READY else float(RECIPES[rid]["photo"] is not None)
        out.append({"id": rid, "score": round(score, 4), "why": {k: round(v, 2) for k, v in why.items()},
                    "have": sorted(need & own), "missing": sorted(need - own) if own else [], "cost": cost})
    out.sort(key=lambda r: -r["score"])
    return out[:limit]


def plan_week(*, moods, people: int, budget: int, have=(), avoid=(), stars: dict | None = None,
              shuffle: int = 0) -> list[dict | None]:
    """Seven different dinners inside the weekly budget, turning through the person's moods."""
    moods = [m for m in moods if m in MOODS] or ["comfort", "quick", "budget"]
    days, used, left = [], set(), budget
    common = {"have": have, "avoid": avoid, "stars": stars, "people": people}
    for d in range(7):
        mood = moods[d % len(moods)]
        fair = min(left, int(left / (7 - d) * 1.3))
        picks = recommend(mood=mood, budget=max(fair, 1), skip=used, limit=4, **common)
        if not picks and left > 0:  # nothing at a fair share: take what still fits the week
            picks = recommend(mood=mood, budget=left, skip=used, limit=4, **common)
        if not picks:
            days.append(None)
            continue
        pick = picks[(shuffle + d) % min(len(picks), 3) if shuffle else 0]
        used.add(pick["id"])
        left -= pick["cost"]["rwf"]
        days.append({"recipe": pick["id"], "mood": mood, "rwf": pick["cost"]["rwf"]})
    return days
