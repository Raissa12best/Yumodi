"""Downloads the openly licensed dish photos (Wikimedia Commons) and records the credit for each."""
import html
import io
import json
import re
import time
import urllib.parse
import urllib.request

from PIL import Image

from common import DATA, ROOT

# Photo key -> Commons file. A photo is only used for the dish it really shows.
PHOTOS = {
    "isombe": "Sombe sauce with meat and ovacado 01.jpg", "isombe_plate": "ISOMBE AND RICE.jpg",
    "brochette": "Rwanda Brochettes.jpg", "brochette_grill": "Brochettes.jpg", "sambaza": "Rwanda sambaza.jpg",
    "ugali": "Ugali Posho.jpg", "ugali_cabbage": "Ugali and cabbage.jpg", "sukuma": "Ugali na Sukumawiki.JPG",
    "matoke": "Matoke and Chicken.jpg",
    "katogo": "Katogo of matooke and French beans with an avocado.jpg", "chapati": "Chapati 2025.jpg",
    "rolex": "Fried eggs for making a rolex.jpg", "mandazi": "Andazi.jpg", "nyama_choma": "Nyama choma barbeque.jpg",
    "gonja": "African Fried Rice with Fried Plantain and Beef.jpg", "githeri": "Githeri with avocado.jpg",
    "kachumbari": "Kachumbari.jpg", "pilau": "PILAU.jpg", "peanut_stew": "Peanut stew.jpg",
    "market": "Kimironko Maket.jpg", "beans": "Ibishyimbo bitogosheje.jpg", "pumpkin": "Igihaza.jpg",
    "local_food": "Local Food Dish.jpg",
}
OUT = ROOT / "api" / "static" / "photos"
AGENT = {"User-Agent": "recipe-photo-fetch/1.0"}


def get(url: str) -> bytes:
    for wait in (3, 10, 20, 40):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60).read()
        except OSError:
            time.sleep(wait)
    raise RuntimeError(f"Could not download {url}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = DATA / "photos.json"
    credits = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    for key, name in PHOTOS.items():
        if key in credits and (OUT / f"{key}.jpg").exists():
            continue
        q = urllib.parse.urlencode({"action": "query", "titles": f"File:{name}", "prop": "imageinfo", "format": "json",
                                    "iiprop": "url|extmetadata", "iiurlwidth": 960})
        page = next(iter(json.loads(get(f"https://commons.wikimedia.org/w/api.php?{q}"))["query"]["pages"].values()))
        info = page["imageinfo"][0]
        meta = info["extmetadata"]
        image = Image.open(io.BytesIO(get(info.get("thumburl") or info["url"]))).convert("RGB")
        image.thumbnail((900, 900))
        image.save(OUT / f"{key}.jpg", quality=78, optimize=True, progressive=True)
        artist = html.unescape(re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", ""))).strip()
        credits[key] = {"author": artist[:80] or "See source", "license": meta["LicenseShortName"]["value"],
                        "source": info["descriptionurl"]}
        path.write_text(json.dumps(credits, indent=1, ensure_ascii=False), encoding="utf8")
        print(key, credits[key]["author"], flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
