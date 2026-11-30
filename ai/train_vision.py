"""Food photo model: names the fresh food in a phone photo.

Transfer learning: a small public network (MobileNetV4, ONNX) turns a photo into
a list of numbers; we train our own classifier on top, using real phone photos
from the Grocery Store Dataset (Klasson et al., WACV 2019) and its official
train / validation / test split.
"""
import csv
from collections import Counter

import numpy as np
import onnxruntime as ort
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common import MODELS, RAW, SEED, save_report

BASE = RAW / "grocery" / "dataset"
MEAN, STD = np.array([0.485, 0.456, 0.406]), np.array([0.229, 0.224, 0.225])
# Cartons of juice, milk etc. are dropped: Yumodi looks for fresh food.
SKIP = {"Juice", "Oatghurt", "Oat-Milk", "Sour-Cream", "Sour-Milk", "Soyghurt", "Soy-Milk", "Yoghurt", "Milk"}


def prepare(image: Image.Image, flip: bool = False) -> np.ndarray:
    image = image.convert("RGB")
    w, h = image.size
    side = min(w, h)
    image = image.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2)).resize((256, 256), 3)
    x = (np.asarray(image) / 255.0 - MEAN) / STD
    if flip:
        x = x[:, ::-1]
    return x.transpose(2, 0, 1)


def embed(session: ort.InferenceSession, images: list) -> np.ndarray:
    kind = np.float16 if "16" in session.get_inputs()[0].type else np.float32
    out = []
    for i in range(0, len(images), 16):
        batch = np.stack(images[i:i + 16]).astype(kind)
        out.append(session.run(None, {session.get_inputs()[0].name: batch})[0].astype(np.float32))
    return np.concatenate(out)


def load_split(name: str, classes: dict) -> tuple[list, list]:
    paths, labels = [], []
    for line in (BASE / f"{name}.txt").read_text().splitlines():
        if line.strip():
            path, _, coarse = [p.strip() for p in line.split(",")]
            if classes[int(coarse)] not in SKIP:
                paths.append(BASE / path)
                labels.append(classes[int(coarse)])
    return paths, labels


def main() -> None:
    with open(BASE / "classes.csv", encoding="utf8") as f:
        classes = {int(r["Coarse Class ID (int)"]): r["Coarse Class Name (str)"] for r in csv.DictReader(f)}
    session = ort.InferenceSession(str(RAW / "backbone.onnx"))
    data = {}
    for split in ("train", "val", "test"):
        paths, labels = load_split(split, classes)
        views = (False, True) if split == "train" else (False,)  # mirrored copies double the training photos
        parts = []
        for flip in views:
            for i in range(0, len(paths), 64):  # small groups keep memory low
                parts.append(embed(session, [prepare(Image.open(p), flip) for p in paths[i:i + 64]]))
        data[split] = (np.concatenate(parts), np.array(labels * len(views)))
        print(split, data[split][0].shape, flush=True)

    best = None
    for c in (0.001, 0.003, 0.01, 0.03, 0.1):  # strength chosen on the validation photos
        m = make_pipeline(StandardScaler(), LogisticRegression(C=c, max_iter=400, random_state=SEED))
        m.fit(*data["train"])
        score = accuracy_score(data["val"][1], m.predict(data["val"][0]))
        print("C", c, "validation", round(score, 4), flush=True)
        if best is None or score > best[0]:
            best = (score, c, m)
    model = best[2]
    x, y = data["test"]
    proba, pred = model.predict_proba(x), model.predict(x)
    top3 = np.mean([t in model.classes_[np.argsort(-p)[:3]] for t, p in zip(y, proba)])
    most_common = Counter(data["train"][1]).most_common(1)[0][0]
    sure = proba.max(1) >= 0.6
    save_report("vision", {
        "task": "Name the fresh food in a phone photo",
        "source": "Grocery Store Dataset (Klasson et al. 2019), official split; public backbone MobileNetV4 (timm)",
        "foods": len(model.classes_), "train_photos": len(data["train"][1]) // 2,
        "validation_photos": len(data["val"][1]), "test_photos": len(y),
        "results": {
            "accuracy": round(accuracy_score(y, pred), 4), "right_answer_in_top_3": round(float(top3), 4),
            "macro_f1": round(f1_score(y, pred, average="macro"), 4),
            "accuracy_when_sure": round(accuracy_score(y[sure], pred[sure]), 4),
            "share_of_photos_sure": round(float(sure.mean()), 4),
            "guess_most_common": round(float(np.mean(y == most_common)), 4)},
        "chosen_on_validation": {"C": best[1], "validation_accuracy": round(best[0], 4)},
        "limits": "Knows common fresh fruit and vegetables only. It was not trained on cassava leaves, plantain, "
                  "beans, rice, meat or cooked dishes; people add those by hand.",
    })
    scaler, clf = model[0], model[1]
    # Saved as plain arrays: fast to load, no training library needed to predict.
    np.savez_compressed(MODELS / "vision.npz", mean=scaler.mean_.astype(np.float32),
                        scale=scaler.scale_.astype(np.float32), coef=clf.coef_.astype(np.float32),
                        bias=clf.intercept_.astype(np.float32), classes=np.array(clf.classes_.tolist()))
    (MODELS / "vision_backbone.onnx").write_bytes((RAW / "backbone.onnx").read_bytes())


if __name__ == "__main__":
    main()
