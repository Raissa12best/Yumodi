"""Turns open Wikibooks recipes (CC BY-SA 4.0) into Yumodi's recipe catalogue.

Nothing is invented: ingredients, amounts and steps come from the source page, and
every recipe keeps its link and its writers. Facts the source does not give (time, moods)
are left empty here and filled by the trained models in train_taste.py, marked as AI estimates.
"""
import html
import json
import re
import unicodedata

from common import DATA, RAW
from foods import foods

# Wikibooks page | plain name people understand | origin | photo (only if it shows this dish)
PICK = """
Isombe (Rwandan Cassava Leaves with Eggplant) | Isombe (cassava leaves) | Rwanda | isombe
Isombe na Kariyo (Cassava Leaves with Pumpkin) | Isombe with pumpkin | Rwanda | isombe_plate
Rwandan Goat Brochette | Goat brochettes | Rwanda | brochette
Ugali (Rwandan Cornmeal Porridge) | Ugali (kawunga) | Rwanda | ugali
Ibihaza (Rwandan Beans) | Slow-cooked beans | Rwanda | beans
Ibisuba (Rwandan Bean Salad) | Fresh bean salad | Rwanda |
Ibihaza n'Ubwoko (Rwandan Beans with Mushroom) | Beans with mushrooms | Rwanda |
Ibijumba n'Ubwoko (Rwandan Sweet Potato and Mushroom Dish) | Sweet potatoes with mushrooms | Rwanda |
Ikijumba (Rwandan Sweet Potato Stew) | Sweet potato stew | Rwanda |
Ibirayi n'Ibishyimbo (Rwandan Bean Soup with Fish) | Bean soup with fish | Rwanda |
Ibirayi n'Ibinyomoro (Rwandan Bean Soup with Smoked Beef) | Bean soup with beef | Rwanda |
Ikinyomoro n'Ibishyimbo (Rwandan Smoked Fish with Beans) | Smoked fish with beans | Rwanda |
Ikijumba n'Umutsima (Rwandan Sweet Potato Stew with Corn and Bean Dish) | Sweet potato, corn and beans | Rwanda |
Ifisashi n'Ubwoko (Rwandan Peanut Spinach Stew with Mushroom) | Spinach in peanut sauce | Rwanda |
Ifumbe (Rwandan Cassava Fritters) | Cassava fritters | Rwanda |
Akarange (Rwandan Tomato Sauce) | Tomato sauce | Rwanda |
Akarubi (Rwandan Grilled Banana) | Grilled banana | Rwanda |
Akabenz (Rwandan Fried Chicken) | Fried chicken | Rwanda |
Inyama y'Isugi (Rwandan Grilled Pork) | Grilled pork | Rwanda |
Beef Muchomo (Ugandan Beef Skewers) | Beef skewers | Uganda | brochette_grill
Entula (Ugandan Eggplant Stew) | Eggplant stew | Uganda |
Gonja (Ugandan Fried Plantains) | Fried plantains | Uganda | gonja
Kabalagala (Ugandan Pancakes) | Banana pancakes | Uganda |
Katogo (Ugandan Mixed Breakfast Vegetables) | Plantain and beans (katogo) | Uganda | katogo
Matoke and Beef Stew | Plantain and beef stew | East Africa | matoke
Muceere (Ugandan Pumpkin Stew) | Pumpkin stew | Uganda |
Posho and Beans | Posho and beans | Uganda |
Rolex (Ugandan Flatbread-Rolled Omelet) | Rolex (egg chapati roll) | Uganda | rolex
Luwombo (Ugandan Steamed Meat and Vegetables) | Steamed meat and vegetables | Uganda |
Githeri | Githeri (maize and beans) | Kenya | githeri
Irio (Kenyan Mashed Potatoes with Veggies) | Mashed potatoes with peas | Kenya |
Kuku Paka | Chicken in coconut sauce | Kenya |
Scribbled Eggs | Scrambled eggs | Kenya |
Sukuma Wiki (East African Greens) | Sukuma wiki (greens) | East Africa | sukuma
Kachumbari | Kachumbari (tomato salad) | East Africa | kachumbari
Chapati Za Maji (Tanzanian Pancakes) | Soft pancakes | Tanzania |
Nyama Choma (Tanzanian Barbecue) | Nyama choma (grilled meat) | Tanzania | nyama_choma
Chipsi mayai | Chips and eggs | Tanzania |
Mishkaki (East African Meat Skewers) | Spiced meat skewers | East Africa |
East African Beef Pilaf | Beef pilau | East Africa | pilau
Mandazi (East African Doughnuts) | Mandazi | East Africa | mandazi
Chapati | Chapati | East Africa | chapati
African Cabbage Stew | Cabbage stew | Africa |
M'batata (Sweet Potato And Peanut Soup) | Sweet potato peanut soup | Africa |
Maffé (West African Peanut Stew) I | Peanut stew | West Africa | peanut_stew
Kanda (Peanut Stew) | Meatballs in peanut sauce | Central Africa |
Dek Ngoo (Pigeon Peas with Peanut Butter) | Peas in peanut sauce | Uganda |
Mtori (Tanzanian stew) | Plantain and meat soup | Tanzania |
Ivorian Grilled Chicken | Grilled chicken | West Africa |
"""
# Accounts that only tidy page formatting; the recipe writers are credited instead.
TIDIERS = {"Kittycataclysm", "MathXplore", "SHB", "Koavf", "Xania", "MarcGarver", "Atcovi"}

FRAC = {"½": .5, "¼": .25, "¾": .75, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": .125}
UNIT_GRAMS = {"kg": 1000, "kilogram": 1000, "g": 1, "gram": 1, "pound": 454, "lb": 454, "ounce": 28, "oz": 28,
              "tablespoon": 14, "tbsp": 14, "teaspoon": 5, "tsp": 5, "ml": 1, "liter": 1000, "litre": 1000, "l": 1000,
              "pinch": 1, "bunch": 300, "clove": 5, "cup": None}
# Weight of one cup differs by food; these are standard kitchen weights.
CUP = {"beans": 185, "rice": 190, "maize": 165, "maize_flour": 125, "cassava_flour": 125, "wheat_flour": 125,
       "sorghum": 125, "cabbage": 90, "cassava_leaves": 60, "oil": 218, "sugar": 200, "potato": 150, "cassava": 200,
       "plantain": 150, "beef": 225, "dried_fish": 100, "salt": 270}
UNIT = re.compile(r"[\d½¼¾⅓⅔⅛]\s*(?:large |heaped |level )?(kilograms?|kg|grams?|g|pounds?|lbs?|ounces?|oz|"
                  r"tablespoons?|tbsp|teaspoons?|tsp|ml|lit(?:er|re)s?|l|cups?|pinch|bunch(?:es)?|cloves?)\b", re.I)
AMOUNT = re.compile(r"\s*(?:about |juice of )?(\d+(?:\.\d+)?)(?:\s+(\d)/(\d))?(?:/(\d+))?\s*(?:[–-]\s*(\d+(?:\.\d+)?))?", re.I)

FOODS = foods()
BY_ID = {f["id"]: f for f in FOODS}
PHRASES = sorted(((w, f["id"]) for f in FOODS for w in f["en"]), key=lambda p: -len(p[0]))


def clean(t: str) -> str:
    t = re.sub(r"<ref.*?(</ref>|/>)", "", t, flags=re.S)
    t = re.sub(r"\[\[(?:File|Image|Category):[^\]]*\]\]", "", t)
    t = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[\[(?:[^\]:]*:)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\{\{[^}]*\}\}", "", t)
    t = re.sub(r"'{2,}|<[^>]+>", "", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def section(text: str, names: str) -> str:
    m = re.search(rf"==+\s*(?:{names})\s*==+\s*\n(.*?)(?=\n==[^=]|\[\[Category|\Z)", text, re.S | re.I)
    return m[1] if m else ""


def find_food(line: str) -> str | None:
    low = " " + re.sub(r"[^a-z' -]", " ", line.lower()) + " "
    for word, food in PHRASES:
        if re.search(rf"\b{re.escape(word)}\b", low):
            return food
    return None


def line_flags(line: str) -> set[str]:
    """Warnings for every food a line names ("butter or oil" names two). Long names are read first,
    and removed, so "peanut butter" does not also count as butter."""
    low, flags = " " + re.sub(r"[^a-z' -]", " ", line.lower()) + " ", set()
    for word, food in PHRASES:
        low, n = re.subn(rf"\b{re.escape(word)}\b", " ", low)
        if n:
            flags |= set(BY_ID[food]["flags"])
    return flags


def amount(line: str) -> float | None:
    for k, v in FRAC.items():
        line = re.sub(rf"(\d+)\s*{k}", lambda m: str(int(m[1]) + v), line).replace(k, str(v))
    m = AMOUNT.match(line)
    if not m:
        return None
    n = float(m[1])
    if m[2]:
        n += int(m[2]) / int(m[3])
    elif m[4]:
        n /= int(m[4])
    elif m[5]:
        n = (n + float(m[5])) / 2  # "2-3 tomatoes" counts as 2.5
    return n


def grams(line: str, food: str | None) -> float | None:
    n = amount(line)
    if n is None or food is None:
        return None
    m = UNIT.search(line)
    if m:
        u = m[1].lower()
        u = "bunch" if u == "bunches" else u if u in UNIT_GRAMS else u.rstrip("s")
        return round(n * (UNIT_GRAMS.get(u) or CUP.get(food, 150)), 1)
    return round(n * BY_ID[food]["grams"], 1) if BY_ID[food]["grams"] else None


def field(text: str, key: str) -> str | None:
    m = re.search(rf"\|\s*{key}\s*=\s*([^|}}\n]+)", text, re.I)
    return clean(m[1]) if m else None


def minutes(text: str) -> int | None:
    raw = field(text, "time")
    if not raw:
        return None
    total = re.search(r"Total:\s*(\d+)", raw)
    if total:
        return int(total[1])
    h = re.search(r"(\d+)(?:\s*[–-]\s*(\d+))?\s*h", raw)
    m = re.search(r"(\d+)(?:\s*[–-]\s*(\d+))?\s*min", raw)
    return (int(h[2] or h[1]) * 60 if h else 0) + (int(m[2] or m[1]) if m else 0) or None


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s.split("(")[0]).strip("-")


def main() -> None:
    pages = json.loads((RAW / "wikibooks.json").read_text(encoding="utf8"))
    out, skipped = [], []
    for row in PICK.strip().splitlines():
        page, name, origin, photo = [c.strip() for c in row.split("|")]
        p = pages.get("Cookbook:" + page)
        if not p:
            skipped.append(page)
            continue
        text = p["text"]
        ing = [clean(x.lstrip("*: ")) for x in section(text, "Ingredients").splitlines() if x.strip().startswith("*")]
        steps = [clean(x.lstrip("#*: "))
                 for x in section(text, "Procedures?|Method|Preparation|Directions|Instructions").splitlines()
                 if re.match(r"\s*[#*]", x)]
        tips = [clean(x.lstrip("* ")) for x in section(text, r"Notes[^=]*").splitlines() if x.strip().startswith("*")]
        ing, steps = [i for i in ing if i], [s for s in steps if len(s) > 4]
        if len(ing) < 2 or len(steps) < 3:
            skipped.append(page)
            continue
        head = re.split(r"\n==", text)[0]
        intro = [clean(x) for x in head.splitlines() if len(clean(x)) > 60 and not x.startswith(("|", "{", "}"))]
        serves = re.search(r"\d+", field(text, "servings") or "")
        items = [{"text": x, "food": find_food(x), "grams": grams(x, find_food(x))} for x in ing]
        flags = sorted({f for x in ing for f in line_flags(x)} - {"basic"})
        writers = [c for c in p["contributors"] if c not in TIDIERS][:4] or p["contributors"][:2]
        out.append({"id": slug(name), "name": name, "origin": origin, "photo": photo or None,
                    "about": intro[0] if intro else "", "serves": int(serves[0]) if serves else None,
                    "minutes": minutes(text), "ingredients": items, "steps": steps, "tips": tips[:3], "flags": flags,
                    "credit": {"title": page, "url": p["url"], "license": "CC BY-SA 4.0", "writers": writers}})
    (DATA / "recipes.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf8")
    (DATA / "foods.json").write_text(json.dumps(FOODS, ensure_ascii=False, indent=1), encoding="utf8")
    lines = [i for r in out for i in r["ingredients"]]
    print(len(out), "recipes; skipped:", skipped)
    print("ingredient lines:", len(lines), "| food known:", sum(bool(i["food"]) for i in lines),
          "| weight known:", sum(i["grams"] is not None for i in lines))
    print("unknown:", [i["text"] for i in lines if not i["food"]])
    print("ids unique:", len({r["id"] for r in out}) == len(out), "| minutes known:",
          sum(bool(r["minutes"]) for r in out), "| serves known:", sum(bool(r["serves"]) for r in out))


if __name__ == "__main__":
    main()
