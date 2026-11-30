"""Downloads the public training data. Safe to stop and start again: it continues where it left off."""
import sys
import time
import urllib.request

from common import RAW

HDX = "https://data.humdata.org/dataset/a4a84c1c-81d1-491b-9fbe-1955ae736508/resource"
SOURCES = {
    "wfp_food_prices_rwa.csv": f"{HDX}/8c22eeb5-cc2e-46bc-8a0d-08b7486b2486/download/wfp_food_prices_rwa.csv",
    "interactions.parquet": "https://huggingface.co/datasets/peterpeeterspeter/recipe-interactions/resolve/main/data/train-00000-of-00001.parquet",
    "backbone.onnx": "https://huggingface.co/onnx-community/mobilenetv4_conv_medium.e500_r256_in1k/resolve/main/onnx/model_fp16.onnx",
    "raw_recipes.zip": "https://www.kaggle.com/api/v1/datasets/download/shuyangli94/food-com-recipes-and-user-interactions/RAW_recipes.csv",
}
PIECE = 512 * 1024


def fetch(name: str, url: str) -> None:
    path = RAW / name
    if path.exists():
        return
    part = RAW / (name + ".part")
    part.touch()
    total = None
    while total is None or part.stat().st_size < total:
        have = part.stat().st_size
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={have}-{have + PIECE - 1}"})
            with urllib.request.urlopen(req, timeout=90) as r:
                if r.status != 206:
                    raise OSError("server did not send the requested piece")
                total = int(r.headers["Content-Range"].split("/")[1])
                data = r.read()
            with open(part, "ab") as f:
                f.write(data)
            print(f"{name} {part.stat().st_size / 1e6:.1f} of {total / 1e6:.1f} MB", flush=True)
        except OSError as e:
            print("waiting:", e, flush=True)
            time.sleep(8)
    part.rename(path)


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    for n, u in SOURCES.items():
        if len(sys.argv) < 2 or n in sys.argv[1:]:
            fetch(n, u)
