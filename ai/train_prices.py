"""Price model: predicts next month's retail price from real WFP market surveys.

Tested on the most recent 12 months, which the model never sees in training,
against the simplest possible rule: "next month costs the same as this month".
"""
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error

from common import DATA, MODELS, RAW, SEED, save_report

FEATURES = ["lag1", "lag2", "lag3", "lag6", "lag12", "mean3", "mean6", "season",
            "country1", "country_change", "gap_to_country", "month", "commodity_id", "market_id"]


def load() -> pd.DataFrame:
    df = pd.read_csv(RAW / "wfp_food_prices_rwa.csv", parse_dates=["date"])
    df = df[(df.pricetype == "Retail") & (df.currency == "RWF") & df.unit.isin(["KG", "L"])]
    df["period"] = df.date.dt.to_period("M")
    return df


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """One row per market + food + month. Every feature uses past months only."""
    monthly = df.groupby(["market_id", "commodity_id", "period"]).price.median().reset_index()
    rows = []
    country = monthly.groupby(["commodity_id", "period"]).price.median()
    for (market, food), g in monthly.groupby(["market_id", "commodity_id"]):
        s = g.set_index("period").price.sort_index()
        # One extra month is added at the end: that is the month to forecast.
        s = s.reindex(pd.period_range(s.index.min(), s.index.max() + 1, freq="M"))
        c = country[food].reindex(s.index)
        past = s.shift(1)
        f = pd.DataFrame({
            "lag1": past, "lag2": s.shift(2), "lag3": s.shift(3), "lag6": s.shift(6), "lag12": s.shift(12),
            "mean3": past.rolling(3, min_periods=1).mean(), "mean6": past.rolling(6, min_periods=1).mean(),
            "season": s.shift(12) / s.shift(13), "country1": c.shift(1),
            "country_change": c.shift(1) / c.shift(2), "price": s,
        })
        f["gap_to_country"] = f.lag1 / f.country1
        f["month"] = s.index.month
        f["period"], f["market_id"], f["commodity_id"] = s.index, market, food
        rows.append(f[f.lag1.notna()])
    return pd.concat(rows, ignore_index=True)


# Settings below were chosen on a validation year (the 12 months before the test
# year), comparing 24 setups. The test year was not used to choose them.
TRAIN_FROM = "2013-01"
SHRINK = 0.7  # predicted changes are softened; most months move only a little


def fit(train: pd.DataFrame) -> HistGradientBoostingRegressor:
    # The model learns the *change* from last month (log ratio), so cheap and
    # expensive foods are treated the same way.
    train = train[train.period >= TRAIN_FROM]
    model = HistGradientBoostingRegressor(
        max_iter=300, learning_rate=0.03, max_leaf_nodes=31, min_samples_leaf=30, l2_regularization=5,
        loss="squared_error", random_state=SEED)
    return model.fit(train[FEATURES], np.log(train.price / train.lag1))


def forecast(model: HistGradientBoostingRegressor, rows: pd.DataFrame) -> pd.Series:
    return rows.lag1 * np.exp(SHRINK * model.predict(rows[FEATURES]))


def main() -> None:
    raw = load()
    feats = build_features(raw)
    known = feats[feats.price.notna() & (feats.price > 0)]
    cutoff = known.period.max() - 12
    train, test = known[known.period <= cutoff], known[known.period > cutoff]

    model = fit(train)
    pred = forecast(model, test)
    rows = {"model": pred, "same_as_last_month": test.lag1, "three_month_average": test.mean3}
    report = {
        "task": "Predict next month's price (RWF) for each food in each market",
        "source": "WFP food prices for Rwanda (HDX, CC BY-IGO)",
        "train_rows": int((train.period >= TRAIN_FROM).sum()), "test_rows": len(test),
        "test_months": f"{test.period.min()} to {test.period.max()}",
        "results": {k: {"average_error_rwf": round(mean_absolute_error(test.price, p), 1),
                        "average_error_percent": round(100 * mean_absolute_percentage_error(test.price, p), 2)}
                    for k, p in rows.items()},
    }
    report["note"] = ("Test year scored twice. The first setup (all years, absolute error, no softening) tied with the "
                      "simple rule at 8.14%. This setup was then chosen on the validation year and scored once. "
                      "The 80% band is measured on the test year itself.")
    base = report["results"]["same_as_last_month"]["average_error_percent"]
    mine = report["results"]["model"]["average_error_percent"]
    report["improvement_percent"] = round(100 * (base - mine) / base, 1)
    # Uncertainty band: the middle 80% of errors seen in testing.
    ratio = (test.price / pred).to_numpy()
    band = [float(np.quantile(ratio, 0.1)), float(np.quantile(ratio, 0.9))]
    report["band_80_percent"] = [round(b, 3) for b in band]
    save_report("prices", report)

    final = fit(known)
    joblib.dump(final, MODELS / "prices.joblib", compress=3)

    # Pre-compute the forecasts so the API answers from memory.
    names = raw.drop_duplicates("commodity_id").set_index("commodity_id")
    markets = raw.drop_duplicates("market_id").set_index("market_id")
    last = known.period.max()
    live = known[known.period > last - 6]
    out = []
    # "Now" is each series' latest survey; the forecast is the month after it.
    nxt = feats.sort_values("period").groupby(["market_id", "commodity_id"]).tail(1)
    nxt = nxt[nxt.set_index(["market_id", "commodity_id"]).index.isin(
        live.set_index(["market_id", "commodity_id"]).index)]
    nxt = nxt.assign(forecast=forecast(final, nxt))
    for r in nxt.itertuples():
        hist = known[(known.market_id == r.market_id) & (known.commodity_id == r.commodity_id)].tail(12)
        out.append({"market_id": int(r.market_id), "food_id": int(r.commodity_id),
                    "food": names.commodity[r.commodity_id], "unit": names.unit[r.commodity_id],
                    "price": round(float(r.lag1)), "surveyed": str(r.period - 1),
                    "forecast": round(float(r.forecast)), "forecast_month": str(r.period),
                    "low": round(float(r.forecast * band[0])), "high": round(float(r.forecast * band[1])),
                    "history": [[str(h.period), round(float(h.price))] for h in hist.itertuples()]})
    ids = sorted({o["market_id"] for o in out})
    mk = [{"id": i, "name": markets.market[i], "district": markets.admin2[i], "province": markets.admin1[i],
           "lat": float(markets.latitude[i]), "lon": float(markets.longitude[i])} for i in ids]
    (DATA / "prices.json").write_text(json.dumps(
        {"source": "World Food Programme (WFP) via HDX, CC BY-IGO", "latest": str(last), "markets": mk, "prices": out},
        separators=(",", ":")), encoding="utf8")
    print(len(mk), "markets", len(out), "price series")


if __name__ == "__main__":
    main()
