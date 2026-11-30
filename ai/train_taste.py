"""Mood model, time model and taste model, trained on real Food.com data.

1. Mood  - reads a recipe's ingredients and steps and says which moods it fits
           (comfort, quick, budget, fresh, strong, family, festive). Labels are the
           tags that real people gave 231,637 recipes.
2. Time  - estimates cooking minutes for recipes whose source does not say.
3. Taste - learns which foods the same people enjoy, from about 700,000 real ratings, so
           Yumodi can suggest dishes it has never seen rated.

All three are tested on recipes the models never saw, against simple rules.
"""
import ast
import json
import re

import numpy as np
import pandas as pd
import scipy.sparse as sp
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge, SGDClassifier
from sklearn.metrics import average_precision_score, median_absolute_error, roc_auc_score

from common import DATA, MODELS, RAW, SEED, save_report

# Mood -> the Food.com tags that mean it. "strong" = high protein ("High Goal" in the design).
MOODS = {
    "comfort": ["comfort-food"],
    "quick": ["15-minutes-or-less", "30-minutes-or-less"],
    "budget": ["inexpensive"],
    "fresh": ["healthy", "salads"],
    "strong": ["high-protein"],
    "family": ["kid-friendly", "for-large-groups"],
    "festive": ["holiday-event", "dinner-party", "barbecue"],
}
# Words that give the cooking time away are removed, or the model would just read the answer.
TIME_WORDS = re.compile(r"\b\d+\s*(?:-|to)?\s*\d*\s*(?:minutes?|mins?|hours?|hrs?)\b")


def text_of(name: str, ingredients: list[str], steps: list[str]) -> str:
    joined = " ".join([name, name] + ingredients + ingredients + steps).lower()
    return re.sub(r"[^a-z ]+", " ", TIME_WORDS.sub(" ", joined))


def train_moods(df: pd.DataFrame, train: np.ndarray, test: np.ndarray, x, words) -> dict:
    report, coefs, bias, cuts, rates = {}, [], [], [], []
    for mood in MOODS:
        y = df[mood].to_numpy()
        m = SGDClassifier(loss="log_loss", alpha=1e-6, max_iter=12, random_state=SEED, class_weight="balanced")
        m.fit(x[train], y[train])
        p = m.predict_proba(x[test])[:, 1]
        report[mood] = {"auc": round(roc_auc_score(y[test], p), 3), "guess_auc": 0.5,
                        "average_precision": round(average_precision_score(y[test], p), 3),
                        "guess_average_precision": round(float(y[test].mean()), 3)}
        print(mood, report[mood], flush=True)
        coefs.append(m.coef_[0])
        bias.append(m.intercept_[0])
        # Scores are shown as a rank among 10,000 training recipes: 0.9 = "more comforting than 90% of recipes".
        s = np.sort(m.decision_function(x[train[:10000]]))
        cuts.append(np.quantile(s, np.linspace(0, 1, 101)))
        rates.append(float(y[train].mean()))
    np.savez_compressed(MODELS / "moods.npz", moods=np.array(list(MOODS)), words=words.get_feature_names_out().astype(str),
                        idf=words.idf_.astype(np.float32), coef=np.array(coefs, np.float32),
                        bias=np.array(bias, np.float32), ranks=np.array(cuts, np.float32))
    return report


def train_time(df, train, test, x) -> tuple[Ridge, dict]:
    ok = lambda i: i[(df.minutes.to_numpy()[i] >= 3) & (df.minutes.to_numpy()[i] <= 300)]
    tr, te = ok(train), ok(test)
    m = Ridge(alpha=3.0, solver="sag", max_iter=60, tol=1e-3, random_state=SEED).fit(x[tr], np.log(df.minutes.to_numpy()[tr]))
    pred, real = np.exp(m.predict(x[te])), df.minutes.to_numpy()[te]
    guess = np.full(len(te), np.median(df.minutes.to_numpy()[tr]))
    return m, {"typical_error_minutes": round(float(median_absolute_error(real, pred)), 1),
               "always_guess_the_median_error": round(float(median_absolute_error(real, guess)), 1), "test_recipes": len(te)}


def train_taste(df, train, test, x) -> dict:
    """Learns taste directions from ratings, then predicts them from a recipe's text.

    The test is the hard case Yumodi faces: recipes nobody has rated yet. For each person we hide
    one liked recipe from the unseen set among 99 other unseen recipes and check if it ranks in the top 10.
    """
    liked = pd.read_parquet(RAW / "interactions.parquet")
    liked = liked[liked.rating >= 4]
    row = pd.Series(np.arange(len(df)), index=df.id)
    liked = liked[liked.recipe_id.isin(row.index)].assign(r=lambda d: row.loc[d.recipe_id].to_numpy())
    is_test = np.zeros(len(df), bool)
    is_test[test] = True
    seen, unseen = liked[~is_test[liked.r]], liked[is_test[liked.r]]
    users = pd.factorize(seen.user_id)
    m = sp.csr_matrix((np.ones(len(seen), np.float32), (users[0], seen.r)), shape=(len(users[1]), len(df)))
    # Very active people and very popular recipes are toned down so they do not drown the rest.
    u = 1 / np.sqrt(np.maximum(m.sum(1).A1, 1))
    i = 1 / np.sqrt(np.maximum(m.sum(0).A1, 1))
    norm = (sp.diags(u) @ m @ sp.diags(i)).tocsr()
    svd = TruncatedSVD(48, random_state=SEED).fit(norm)
    rated = np.where(m.sum(0).A1 >= 2)[0]
    target = svd.components_.T[rated]
    target = target / np.maximum(np.linalg.norm(target, axis=1, keepdims=True), 1e-9)
    lsa = TruncatedSVD(128, random_state=SEED).fit(x[train[:60000]])  # compress text to 128 numbers first
    z = lsa.transform(x)
    z /= np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1e-9)
    ridge = Ridge(alpha=1.0).fit(z[rated], target)
    taste = ridge.predict(z)
    taste /= np.maximum(np.linalg.norm(taste, axis=1, keepdims=True), 1e-9)

    rng = np.random.default_rng(SEED)
    hist = seen.groupby("user_id").r.apply(np.array)
    people = unseen[unseen.user_id.isin(hist.index)].groupby("user_id").r.apply(np.array)
    people = people[[len(hist[p]) >= 5 for p in people.index]]
    people = people.sample(min(4000, len(people)), random_state=SEED)
    pop_word = np.asarray(x[rated].multiply(m.sum(0).A1[rated][:, None]).sum(0)).ravel()
    hits = {"text_similarity": [], "learned_taste": [], "both_together": [], "popular_ingredients": []}
    for person, liked_unseen in people.items():
        target_r = rng.choice(liked_unseen)
        others = rng.choice(test, 99, replace=False)
        cand = np.concatenate([[target_r], others])
        past = hist[person]
        a = z[cand] @ z[past].mean(0)
        b = taste[cand] @ taste[past].mean(0)
        rank = lambda s: int((s[1:] >= s[0]).sum()) < 10
        za, zb = (a - a.mean()) / (a.std() + 1e-9), (b - b.mean()) / (b.std() + 1e-9)
        hits["text_similarity"].append(rank(a))
        hits["learned_taste"].append(rank(b))
        hits["both_together"].append(rank(za + zb))
        hits["popular_ingredients"].append(rank(np.asarray(x[cand] @ pop_word).ravel()))
    report = {"people_tested": len(people), "ratings_used": len(seen),
              "hit_rate_top_10_of_100": {"random_guess": 0.1, **{k: round(float(np.mean(v)), 3) for k, v in hits.items()}}}
    np.savez_compressed(MODELS / "taste.npz", lsa=lsa.components_.astype(np.float32),
                        coef=ridge.coef_.astype(np.float32), bias=ridge.intercept_.astype(np.float32))
    return report


def load_recipes() -> tuple[pd.DataFrame, list[str]]:
    """Reads the file in pieces and keeps only what training needs, so it fits in little memory."""
    parts, text = [], []
    for c in pd.read_csv(RAW / "raw_recipes.zip", chunksize=10000,
                         usecols=["id", "name", "minutes", "tags", "steps", "ingredients"]):
        c = c[c.name.notna()]
        text += [text_of(n, ast.literal_eval(i), ast.literal_eval(s)) for n, i, s in zip(c.name, c.ingredients, c.steps)]
        tags = [set(ast.literal_eval(t)) for t in c.tags]
        keep = c[["id", "minutes"]].copy()
        for mood, names in MOODS.items():
            keep[mood] = [not t.isdisjoint(names) for t in tags]
        parts.append(keep)
    return pd.concat(parts, ignore_index=True), text


def main() -> None:
    df, text = load_recipes()
    order = np.random.default_rng(SEED).permutation(len(df))
    test, train = order[: len(df) // 5], order[len(df) // 5:]
    words = TfidfVectorizer(max_features=12000, min_df=20, sublinear_tf=True, dtype=np.float32)
    words.fit(text[i] for i in train)  # the dictionary is learned from training recipes only
    x = words.transform(text)
    del text
    print("recipes", len(df), "words", x.shape[1], flush=True)

    moods = train_moods(df, train, test, x, words)
    time_model, time_report = train_time(df, train, test, x)
    print(time_report, flush=True)
    taste_report = train_taste(df, train, test, x)
    save_report("taste", {"source": "Food.com recipes and ratings (Li et al., 2019)", "train_recipes": len(train),
                          "test_recipes": len(test), "moods": moods, "cooking_time": time_report, "taste": taste_report,
                          "limits": "Food.com users are mostly North American. The models were tested on Food.com "
                                    "recipes, not on Rwandan users: accuracy for Rwanda is not yet measured."})
    np.savez_compressed(MODELS / "time.npz", coef=time_model.coef_.astype(np.float32),
                        bias=np.float32(time_model.intercept_))

    # Run the models on Yumodi's own catalogue once; the API just reads the answers.
    recipes = json.loads((DATA / "recipes.json").read_text(encoding="utf8"))
    xr = words.transform([text_of(r["name"], [i["text"] for i in r["ingredients"]], r["steps"]) for r in recipes])
    mm = np.load(MODELS / "moods.npz")
    raw = xr @ mm["coef"].T + mm["bias"]
    tt = np.load(MODELS / "taste.npz")
    z = xr @ tt["lsa"].T
    z /= np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1e-9)
    v = z @ tt["coef"].T + tt["bias"]
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    est = np.exp(time_model.predict(xr))
    scores = {r["id"]: {"moods": {m: round(float(np.searchsorted(mm["ranks"][k], raw[n, k])) / 101, 2)
                                  for k, m in enumerate(MOODS)},
                        "minutes_estimate": int(5 * round(est[n] / 5)) or 5,
                        "taste": [round(float(t), 4) for t in np.concatenate([z[n], v[n]])]}
              for n, r in enumerate(recipes)}
    (DATA / "scores.json").write_text(json.dumps(scores, separators=(",", ":")), encoding="utf8")
    print("scored", len(scores), "recipes")


if __name__ == "__main__":
    main()
