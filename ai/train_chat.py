"""Chat model: understands what a person wants (intent) and which language they wrote in.

Two small character-based classifiers. They work on pieces of words, so they cope with
spelling mistakes and with Kinyarwanda prefixes. Training phrases are team-written
(data/chat_phrases.txt), so the test shows how well the model handles *unseen phrases of
the same kind*; it does not measure real user messages.
"""
import re
from collections import Counter

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

from common import MODELS, ROOT, SEED, save_report
from foods import foods


def load() -> tuple[list[str], np.ndarray, np.ndarray]:
    text, intent, lang = [], [], []
    for line in (ROOT / "ai" / "data" / "chat_phrases.txt").read_text(encoding="utf8").splitlines():
        if line.strip() and not line.startswith("#"):
            i, l, phrases = [p.strip() for p in line.split("|")]
            for p in phrases.split(";"):
                text.append(p.strip())
                intent.append(i)
                lang.append(l)
    return text, np.array(intent), np.array(lang)


FOOD = re.compile(r"\b(" + "|".join(sorted({re.escape(w) for f in foods() for k in ("en", "rw", "fr") for w in f[k]},
                                          key=len, reverse=True)) + r")\b")


def mark(t: str) -> str:
    """Replaces food names and numbers by markers: "price of beans" and "price of rice" mean the same thing."""
    return re.sub(r"\d+", "qqnumber", FOOD.sub("qqfood", t.lower().replace("’", "'")))


def build():
    return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True, dtype=np.float32),
                         LogisticRegression(C=20, max_iter=2000, random_state=SEED))


def main() -> None:
    text, intent, lang = load()
    folds = StratifiedKFold(5, shuffle=True, random_state=SEED)
    strata = np.char.add(intent, lang)
    splits = list(folds.split(text, strata))
    marked = [mark(t) for t in text]
    pi = cross_val_predict(build(), marked, intent, cv=splits)
    pl = cross_val_predict(build(), text, lang, cv=splits)
    save_report("chat", {
        "task": "Understand what the person wants and which language they use",
        "source": "Team-written phrases in English, Kinyarwanda and French (not user data)",
        "phrases": len(text), "intents": len(set(intent)), "test": "5-fold cross-validation",
        "results": {"intent_accuracy": round(accuracy_score(intent, pi), 3),
                    "intent_accuracy_by_language": {l: round(accuracy_score(intent[lang == l], pi[lang == l]), 3)
                                                    for l in ("en", "rw", "fr")},
                    "intent_guess_most_common": round(Counter(intent).most_common(1)[0][1] / len(intent), 3),
                    "language_accuracy": round(accuracy_score(lang, pl), 3), "language_guess": 0.333},
        "limits": "Small, team-written data. Kinyarwanda phrases need review by a native speaker. "
                  "Accuracy on real user messages is not yet measured."})
    for name, t, y in (("intent", marked, intent), ("language", text, lang)):
        m = build().fit(t, y)
        v, c = m[0], m[1]
        np.savez_compressed(MODELS / f"chat_{name}.npz", grams=v.get_feature_names_out().astype(str),
                            idf=v.idf_.astype(np.float32), coef=c.coef_.astype(np.float32),
                            bias=c.intercept_.astype(np.float32), classes=c.classes_.astype(str))


if __name__ == "__main__":
    main()
