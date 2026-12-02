"""Diversified time-series momentum (trend following) across 19 markets, D1 from H1.

Rules (from the literature, not tuned):
  V12    : position = sign(past 252-day return)
  VBLEND : position = mean(sign 21d, sign 63d, sign 252d)   (Hurst, Ooi, Pedersen style)
  Rebalance at the last trading day of each month, executed from the next day.
  Size: each market scaled to 10% annual vol (60-day EWMA of daily returns), divided by
  the number of markets; one portfolio leverage factor set so 2014-2020 realised vol = 10%
  (the same factor is used for 2021+, so no out-of-sample information is used).
Costs: (spread + half-spread slippage) x turnover; overnight swap at today's XM rates
applied to every calendar day held (historical swap rates differed: approximation).
Run: python -m ict_signal_bot.tsmom
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config
from .new_markets import NEW, SEEN
from .styles import meta

MARKETS = SEEN + NEW
TARGET_VOL = 0.10
IS_END = "2021-01-01"


def daily(sym: str) -> pd.DataFrame:
    h = pd.read_csv(config.DATA_DIR / f"{sym}_H1.csv", parse_dates=["time"])
    h["d"] = h.time.dt.floor("D")
    d = h.groupby("d").agg(open=("open", "first"), close=("close", "last"), spread=("spread", "median"))
    return d


def swap_frac(sym: str) -> tuple[float, float]:
    """Per-night swap as a fraction of notional for (long, short); positive = credit."""
    m = meta(sym)
    px = m["bid"]
    if m["swap_mode"] == 1:          # points
        conv = m["point"] / px
    elif m["swap_mode"] == 3:        # money per lot (margin currency ~ USD)
        conv = 1.0 / (px * m["contract"])
    else:
        return 0.0, 0.0
    return m["swap_long"] * conv, m["swap_short"] * conv


def build(variant: str, with_swap: bool = True) -> tuple[pd.Series, dict]:
    rets, weights, costs = {}, {}, {}
    for s in MARKETS:
        d = daily(s)
        c = d["close"]
        r = c.pct_change()
        vol = r.ewm(com=60, min_periods=60).std() * np.sqrt(261)
        if variant == "V12":
            sig = np.sign(c / c.shift(252) - 1)
        else:
            sig = (np.sign(c / c.shift(21) - 1) + np.sign(c / c.shift(63) - 1) + np.sign(c / c.shift(252) - 1)) / 3
        month_end = d.index.to_series().dt.month != d.index.to_series().shift(-1).dt.month
        raw = (sig * TARGET_VOL / vol).where(month_end).ffill()
        w = raw.shift(1).fillna(0.0)                 # decided at close t, held from t+1
        spr = d["spread"].where(d["spread"] > 0).median() if (d["spread"] > 0).any() else meta(s)["spread_pts"] * meta(s)["point"]
        cost_frac = 1.5 * spr / c                    # spread + half-spread slippage
        turn = w.diff().abs().fillna(w.abs())
        days = d.index.to_series().diff().dt.days.fillna(1)
        sl, ss = swap_frac(s) if with_swap else (0.0, 0.0)
        swap = np.where(w > 0, w * sl, -w * ss) * days   # short: |w| * swap_short
        rets[s] = w * r.fillna(0.0)
        costs[s] = turn * cost_frac + (-swap)
        weights[s] = w
    R = pd.DataFrame(rets).fillna(0.0)
    C = pd.DataFrame(costs).fillna(0.0)
    W = pd.DataFrame(weights).fillna(0.0)
    n_active = (W != 0).sum(axis=1).clip(lower=1)
    port = (R - C).sum(axis=1) / n_active
    port = port[port.index >= "2014-07-01"]
    lev = TARGET_VOL / (port[port.index < IS_END].std() * np.sqrt(261))
    info = {"leverage": float(lev), "avg_abs_weight": (W.abs().div(n_active, axis=0) * lev).mean().to_dict()}
    return port * lev, info


def stats(p: pd.Series) -> dict:
    eq = (1 + p).cumprod()
    yrs = (p.index[-1] - p.index[0]).days / 365.25
    m = (1 + p).groupby(p.index.to_period("M")).prod() - 1
    y = (1 + p).groupby(p.index.year).prod() - 1
    return {"cagr_pct": round(float(eq.iloc[-1] ** (1 / yrs) - 1) * 100, 2),
            "vol_pct": round(float(p.std() * np.sqrt(261) * 100), 1),
            "sharpe": round(float(p.mean() / p.std() * np.sqrt(261)), 2),
            "max_dd_pct": round(float((1 - eq / eq.cummax()).max() * 100), 1),
            "months_pos_pct": round(float((m > 0).mean() * 100), 1),
            "years_pos": f"{int((y > 0).sum())}/{len(y)}",
            "years": {int(k): round(float(v) * 100, 1) for k, v in y.items()},
            "x1000": round(float(eq.iloc[-1] * 1000))}


def main():
    out = {}
    for v in ("V12", "VBLEND"):
        for sw in (True, False):
            p, info = build(v, sw)
            key = f"{v}|{'swap' if sw else 'no_swap'}"
            out[key] = {"IS_2014_2020": stats(p[p.index < IS_END]), "OOS_2021_2026": stats(p[p.index >= IS_END]),
                        "leverage": round(info["leverage"], 2)}
            print(key, "lev", round(info["leverage"], 2))
            for k in ("IS_2014_2020", "OOS_2021_2026"):
                st = dict(out[key][k]); yrs = st.pop("years")
                print("   ", k, st, yrs)
            if sw:
                out[key]["avg_abs_weight"] = {s: round(x, 4) for s, x in info["avg_abs_weight"].items()}
    (config.RESULTS_DIR / "tsmom.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
