"""Makes the dish pictures with open AI image models (FLUX.1 schnell and Stable Diffusion).

The app marks them as AI pictures. No people are drawn. Safe to stop and start again: finished pictures are
kept. To redo one, delete its file or name it: python make_pictures.py isombe
"""
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from common import DATA, ROOT

API = "https://aihorde.net/api/v2"
OUT = ROOT / "api" / "static" / "photos"
STYLE = (", close-up editorial food photograph, rustic dark wooden table, warm golden late afternoon light, "
         "appetizing rich colors, shallow depth of field, cookbook cover, no people, no text")
AVOID = "person, people, hands, face, text, watermark, logo, cartoon, drawing, blurry, plastic, deformed, ugly"
MODELS = ["ICBINP - I Can't Believe It's Not Photography", "AbsoluteReality", "Deliberate"]
DISHES = """
isombe | thick smooth dark green puree of pounded cassava leaves, like creamed spinach, with small pieces of soft eggplant, in a clay bowl, slice of avocado on the side
isombe-with-pumpkin | thick dark green puree of pounded cassava leaves like creamed spinach in a clay bowl, with cubes of soft orange pumpkin on top
goat-brochettes | grilled goat meat cubes on wooden skewers with charred onion, lemon wedge and fried plantain slices on a dark plate
ugali | one smooth firm white dome of cooked maize flour dough, like plain mashed potato shaped in a dome, matte surface, on a plain plate, side of green vegetables
slow-cooked-beans | stewed red kidney beans in thick gravy with onion and fresh coriander in a clay pot
fresh-bean-salad | colorful salad of red beans, diced tomato, cucumber, green pepper, grated carrot and coriander in a ceramic bowl
beans-with-mushrooms | red beans stewed with sliced brown mushrooms, tomato and coriander in a clay bowl
sweet-potatoes-with-mushrooms | golden sauteed sweet potato cubes with brown mushrooms and herbs in a cast iron pan
sweet-potato-stew | orange sweet potato cube stew with carrot, green pepper and tomato in a clay bowl
bean-soup-with-fish | red bean soup with pieces of white fish, potato, carrot and tomato in a deep bowl
bean-soup-with-beef | rich red bean soup with tender beef pieces and tomato in a deep clay bowl
smoked-fish-with-beans | red beans in tomato sauce topped with flakes of golden smoked fish on a plate
sweet-potato-corn-and-beans | stewed sweet potato cubes, yellow corn kernels and red beans in a clay bowl
spinach-in-peanut-sauce | cooked spinach and mushrooms in creamy light brown peanut sauce in a bowl
cassava-fritters | pile of golden crispy round cassava fritters on a plate with banana leaf
tomato-sauce | thick red cooked tomato sauce with onion and bell pepper in a small black pan
grilled-banana | grilled caramelized halved bananas with char marks and sugar glaze on a plate
fried-chicken | golden crispy fried chicken pieces on a plate with lemon
grilled-pork | grilled glazed pork pieces with char marks, coriander and lemon on a wooden board
beef-skewers | well done brown grilled beef kebab skewers, fully cooked, charred edges, with onion pieces on a plate
eggplant-stew | stew of soft eggplant, tomato, zucchini, carrot and potato in a clay bowl
fried-plantains | golden caramelized fried ripe plantain slices on a plate
banana-pancakes | stack of small round golden banana pancakes on a plate with banana slices
plantain-and-beans | soft yellow green-banana plantains stewed with red beans and tomato in a clay bowl
plantain-and-beef-stew | green plantain pieces stewed with tender beef in rich tomato sauce in a clay pot
pumpkin-stew | creamy orange pumpkin coconut stew with red pepper and coriander in a bowl
posho-and-beans | one smooth white dome of cooked dough like mashed potato on a plate, beside a portion of red kidney beans in brown sauce
rolex | egg burrito, rolled flatbread wrap filled with yellow omelet, tomato and cabbage, two wraps cut in half stacked on a plate
steamed-meat-and-vegetables | steamed chicken in peanut sauce with sweet potato, plantain and eggplant, served on an open green banana leaf
githeri | hominy white corn kernels mixed with red kidney beans and diced carrot, stew in a bowl
mashed-potatoes-with-peas | creamy mashed potatoes mixed with green peas and yellow corn kernels in a bowl
chicken-in-coconut-sauce | grilled chicken pieces in creamy yellow coconut sauce with coriander in a pan
scrambled-eggs | soft scrambled eggs with diced tomato and onion in a small black pan
sukuma-wiki | sauteed chopped green collard leaves with onion and tomato on a plate
kachumbari | fresh salad of diced tomato, thin red onion, cucumber, chili and coriander in a ceramic bowl
soft-pancakes | stack of thin soft golden crepe style pancakes on a plate
nyama-choma | grilled charred chicken pieces on a wooden board with kachumbari tomato salad
chips-and-eggs | potato chips omelet, golden fried egg omelet with french fries inside, on a plate with tomato
spiced-meat-skewers | spiced red marinated beef skewers with char marks on a dark plate with lemon
beef-pilau | brown spiced pilau rice with tender beef pieces and whole spices in a bowl
mandazi | pile of round puffy golden brown doughnut balls without hole, fried dough buns, in a basket
chapati | stack of soft round layered flatbread chapati with brown spots on a plate
cabbage-stew | cabbage stew with potato, carrot and onion in a light golden sauce in a clay bowl
sweet-potato-peanut-soup | creamy orange sweet potato soup with a swirl of peanut sauce and coriander in a bowl
peanut-stew | chicken stew in thick brown peanut sauce with carrot, potato and okra in a clay bowl
meatballs-in-peanut-sauce | meatballs in thick red brown peanut tomato sauce in a clay bowl
peas-in-peanut-sauce | cooked pigeon peas in creamy brown peanut sauce in a clay bowl
plantain-and-meat-soup | thick creamy yellow plantain soup with tender beef pieces and herbs in a bowl
grilled-chicken | grilled whole chicken pieces with char marks and chili on a wooden board
market | colorful pile of fresh vegetables at an outdoor african market, tomatoes, eggplants, green peppers, onions, plantains and pineapples in woven baskets
"""


def call(path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None,
                                 headers={"apikey": "0000000000", "Client-Agent": "pictures:1.0:anonymous", "User-Agent": "pictures/1.0",
                                          "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def draw(prompt: str, seed: int) -> Image.Image:
    """Asks the AI Horde, a free volunteer network that allows anonymous use, and waits for the picture."""
    job = call("/generate/async", {
        "prompt": "(" + prompt + ":1.25)" + STYLE + "###" + AVOID, "models": MODELS, "nsfw": False, "censor_nsfw": True,
        "r2": True, "shared": False, "params": {"width": 640, "height": 512, "steps": 26, "n": 1, "seed": str(seed),
                                                "sampler_name": "k_dpmpp_2m", "karras": True, "cfg_scale": 7}})["id"]
    for _ in range(60):
        time.sleep(8)
        state = call(f"/generate/check/{job}")
        if state.get("faulted") or not state.get("is_possible", True):
            break
        if state["done"]:
            done = call(f"/generate/status/{job}")["generations"][0]
            if done.get("censored"):
                break
            return Image.open(io.BytesIO(urllib.request.urlopen(done["img"], timeout=120).read())).convert("RGB")
    raise OSError("no picture came back")


def make(name: str, prompt: str, seed: int) -> bool:
    for attempt in range(3):
        try:
            im = draw(prompt, seed + attempt)
            im.save(OUT / f"ai-{name}.jpg", quality=84, optimize=True, progressive=True)
            print("ok", name, flush=True)
            return True
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):  # refused: respect it and stop
                print("refused", e.read()[:200], flush=True)
                os._exit(1)
            print("retry", name, e.code, e.read()[:160], flush=True)
            time.sleep(20 * (attempt + 1))
        except (OSError, KeyError, IndexError, ValueError) as e:
            print("retry", name, str(e)[:160], flush=True)
            time.sleep(10 * (attempt + 1))
    return False


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [[c.strip() for c in r.split("|")] for r in DISHES.strip().splitlines()]
    redo = {a.split("=")[0]: int(a.split("=")[1]) if "=" in a else 11 for a in sys.argv[1:]}
    todo = [r for r in rows if (r[0] in redo if redo else not (OUT / f"ai-{r[0]}.jpg").exists())]
    with ThreadPoolExecutor(3) as pool:  # a few at a time, to be fair to the volunteers
        ok = list(pool.map(lambda r: make(r[0], r[1], redo.get(r[0], 7)), todo))
    failed = [r[0] for r, fine in zip(todo, ok) if not fine]
    have = sorted(p.stem for p in OUT.glob("ai-*.jpg"))
    (DATA / "photos.json").write_text(json.dumps(
        {k: {"author": "AI picture, made with open models", "license": "FLUX.1 schnell, Stable Diffusion", "ai": True,
             "source": "https://aihorde.net"} for k in have}, indent=1), encoding="utf8")
    print(len(have), "of", len(rows), "pictures; failed:", failed)


if __name__ == "__main__":
    main()
