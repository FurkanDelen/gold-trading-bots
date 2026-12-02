"""Selective bot: pick only the 'best' Asia-breakout setups across 19 markets.

Rules (fixed before running):
  * candidates = Asia breakout (F2) in 19 markets, rr in {1, 2}
  * quality score = linear model of R on setup features, fitted on 2014-2020 ONLY
  * take a setup only if its score is in the top 20% of 2014-2020 scores
  * one position at a time (next one only after the open one closes), max 5 per week
  * evaluated on 2021-2026 (never seen by the model)
Run: python -m ict_signal_bot.selective
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config
from . import strategies as S
from .asia_improve import MARKETS, _data

FEATURES = ["range_atr", "prev_move_atr", "trend_dist_atr", "aligned", "bars_to_break",
            "asia_close_pos", "entry_hour", "is_long", "mon", "fri"]


def candidates(rr: float) -> pd.DataFrame:
    rows = []
    for s in MARKETS:
        df, floor, slip = _data(s)
        d = df[df.time >= "2013-12-01"].reset_index(drop=True)
        for t in S.asia_breakout(d, rr, "opp", "none", min_spread=floor, filters={"min_prev_move_atr": -3.0}):
            if t["time"] < "2014-01-01":
                continue
            t["sym"] = s
            t["r"] = t["r"] - slip / t["risk"]
            rows.append(t)
    c = pd.DataFrame(rows)
    c["time"] = pd.to_datetime(c["time"])
    c["is_long"] = (c["direction"] == "LONG").astype(float)
    c["aligned"] = c["aligned"].astype(float)
    c["mon"] = (c["dow"] == 0).astype(float)
    c["fri"] = (c["dow"] == 4).astype(float)
    return c.sort_values("time").reset_index(drop=True)


def fit(train: pd.DataFrame):
    X = train[FEATURES].to_numpy(float)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    beta, *_ = np.linalg.lstsq(Z, train["r"].to_numpy(float), rcond=None)
    return lambda df: np.column_stack([np.ones(len(df)), (df[FEATURES].to_numpy(float) - mu) / sd]) @ beta, beta


MODEL_FILE = config.RESULTS_DIR / "selective_model.json"


def add_features(c: pd.DataFrame) -> pd.DataFrame:
    c = c.copy()
    c["is_long"] = (c["direction"] == "LONG").astype(float)
    c["aligned"] = c["aligned"].astype(float)
    c["mon"] = (c["dow"] == 0).astype(float)
    c["fri"] = (c["dow"] == 4).astype(float)
    return c


def freeze_model(rr: float = 2.0, top_frac: float = 0.10) -> dict:
    """Fit on 2014-2020 only and save coefficients + threshold (top `top_frac` of 2014-2020 scores).
    top_frac 0.20 was the original pre-registered value; 0.10 was chosen by the user on 2026-12-02
    after comparing levels on 2021+ data (so its 2021+ result is optimistic)."""
    c = candidates(rr)
    is_ = c[c.time < "2021-01-01"]
    X = is_[FEATURES].to_numpy(float)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    score, beta = fit(is_)
    thr = float(np.quantile(score(is_), 1 - top_frac))
    m = {"rr": rr, "features": FEATURES, "mu": mu.tolist(), "sd": sd.tolist(), "beta": beta.tolist(),
         "threshold": thr, "top_frac": top_frac, "trained_on": "2014-01-01..2020-12-31", "max_open": 5}
    MODEL_FILE.write_text(json.dumps(m, indent=2), encoding="utf-8")
    return m


def load_model() -> dict:
    return json.loads(MODEL_FILE.read_text(encoding="utf-8"))


def score_with(model: dict, df: pd.DataFrame) -> np.ndarray:
    X = df[model["features"]].to_numpy(float)
    Z = np.column_stack([np.ones(len(X)), (X - np.array(model["mu"])) / np.array(model["sd"])])
    return Z @ np.array(model["beta"])


def select(c: pd.DataFrame, score, threshold: float, max_per_week: int = 5) -> pd.DataFrame:
    c = c.assign(score=score(c))
    taken, busy_until, week_count = [], pd.Timestamp.min, {}
    for _, t in c.iterrows():
        if t["score"] < threshold or t["time"] <= busy_until:
            continue
        wk = t["time"].to_period("W")
        if week_count.get(wk, 0) >= max_per_week:
            continue
        week_count[wk] = week_count.get(wk, 0) + 1
        taken.append(t)
        # intraday trade: closed at the latest by NY 12:00 the same day
        busy_until = t["time"].normalize() + pd.Timedelta(hours=12 + config.SERVER_MINUS_NY_HOURS)
    return pd.DataFrame(taken)


def select_concurrent(c: pd.DataFrame, score, threshold: float, max_open: int = 5) -> pd.DataFrame:
    """At most `max_open` positions open at once; a slot frees up when a trade closes."""
    c = c.assign(score=score(c))
    c = c.sort_values(["time", "score"], ascending=[True, False])
    taken, open_exits = [], []
    for _, t in c.iterrows():
        if t["score"] < threshold:
            continue
        open_exits = [x for x in open_exits if x > t["time"]]
        if len(open_exits) >= max_open:
            continue
        open_exits.append(pd.Timestamp(t["exit_time"]))
        taken.append(t)
    return pd.DataFrame(taken)


def main_concurrent():
    out = {}
    for rr in (1.0, 2.0):
        c = candidates(rr)
        is_, oos = c[c.time < "2021-01-01"], c[c.time >= "2021-01-01"]
        score, _ = fit(is_)
        thr = float(np.quantile(score(is_), 0.8))
        base = lambda df: np.zeros(len(df))
        res = {}
        for name, sc, th in (("unfiltered", base, 0.0), ("filtered", score, thr)):
            res[name] = {}
            for per, part in (("IS_2014_2020", is_), ("OOS_2021_2026", oos)):
                tr = select_concurrent(part, sc, th)
                rep = report(tr)
                rep["max_open_seen"] = _max_open(tr)
                res[name][per] = rep
        out[f"rr{rr:g}"] = res
        print(f"\n=== hedef 1:{rr:g}, en fazla 5 acik islem")
        for name in ("unfiltered", "filtered"):
            for k, v in res[name].items():
                print(f"  {name:10s} {k}: {v}")
    (config.RESULTS_DIR / "selective_max5.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")


def _max_open(tr: pd.DataFrame) -> int:
    ev = [(t, 1) for t in tr["time"]] + [(pd.Timestamp(x), -1) for x in tr["exit_time"]]
    cur = best = 0
    for _, d in sorted(ev, key=lambda e: (e[0], e[1])):
        cur += d
        best = max(best, cur)
    return best


def report(tr: pd.DataFrame, start_cash=200.0, risk=0.01) -> dict:
    r = tr["r"].to_numpy(float)
    eq, low, pk, dd = start_cash, start_cash, start_cash, 0.0
    for x in r:
        eq *= 1 + risk * x
        pk, low = max(pk, eq), min(low, eq)
        dd = max(dd, 1 - eq / pk)
    weeks = max(1, (tr["time"].iloc[-1] - tr["time"].iloc[0]).days / 7)
    m = tr.groupby(tr["time"].dt.to_period("M"))["r"].sum()
    return {"trades": len(r), "per_week": round(len(r) / weeks, 2), "win_pct": round(float((r > 0).mean() * 100), 1),
            "exp_r": round(float(r.mean()), 3),
            "t": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2) if len(r) > 2 else 0,
            "months_pos_pct": round(float((m > 0).mean() * 100), 1),
            "200usd_at_1pct_risk": round(eq), "lowest": round(low), "max_dd_pct": round(dd * 100, 1)}


def main():
    out = {}
    for rr in (1.0, 2.0):
        c = candidates(rr)
        is_, oos = c[c.time < "2021-01-01"], c[c.time >= "2021-01-01"]
        score, beta = fit(is_)
        thr = float(np.quantile(score(is_), 0.8))
        base = lambda df: np.zeros(len(df))           # no filter, same one-at-a-time rule
        res = {"coef": dict(zip(["const"] + FEATURES, np.round(beta, 4).tolist()))}
        for name, sc, th in (("filtered", score, thr), ("unfiltered", base, 0.0)):
            res[name] = {"IS_2014_2020": report(select(is_, sc, th)), "OOS_2021_2026": report(select(oos, sc, th))}
        out[f"rr{rr:g}"] = res
        print(f"\n=== hedef 1:{rr:g}")
        for name in ("unfiltered", "filtered"):
            for k, v in res[name].items():
                print(f"  {name:10s} {k}: {v}")
    (config.RESULTS_DIR / "selective.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
