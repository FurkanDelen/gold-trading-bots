"""Round 3 of Asia breakout improvements, judged across ALL 19 markets.

Pre-registered grid (16): narrow {off, range<=1.7 ATR} x trend {none, d1_ema}
x buffer {0, 10% of range} x rr {2, 3}. F2 filter always on.
Rank by pooled R/trade on 2014-2020 (all markets equal), validate once on 2021+.
Gate: pooled OOS exp >= +0.03R with t >= 2 and >= 60% of markets positive.
Run: python -m ict_signal_bot.asia_improve
"""
from __future__ import annotations

import itertools
import json

import numpy as np
import pandas as pd

from . import config
from . import strategies as S
from .new_markets import NEW, SEEN
from .styles import meta

MARKETS = SEEN + NEW
GRID = list(itertools.product([None, 1.7], ["none", "d1_ema"], [0.0, 0.1], [2.0, 3.0]))
_CACHE: dict = {}


def _data(sym):
    if sym not in _CACHE:
        df = pd.read_csv(config.DATA_DIR / f"{sym}_H1.csv", parse_dates=["time"])
        spr = df["spread"].to_numpy(float)
        typical = float(np.median(spr[spr > 0])) if (spr > 0).any() else meta(sym)["spread_pts"] * meta(sym)["point"]
        _CACHE[sym] = (df, 0.30 if sym == "GOLD" else typical, 0.30 if sym == "GOLD" else typical * 0.5)
    return _CACHE[sym]


def run(sym, narrow, trend, buf, rr, start, end):
    df, floor, slip = _data(sym)
    d = df[(df.time >= pd.Timestamp(start) - pd.Timedelta(days=40)) & (df.time < end)].reset_index(drop=True)
    f = {"min_prev_move_atr": -3.0, "entry_buffer_frac": buf}
    if narrow:
        f["max_range_atr"] = narrow
    out = []
    for t in S.asia_breakout(d, rr, "opp", trend, min_spread=floor, filters=f):
        if t["time"] >= start:
            out.append(t["r"] - slip / t["risk"])
    return out


def pooled(per_market: dict) -> dict:
    allr = np.concatenate([np.array(v) for v in per_market.values() if v])
    pos = sum(1 for v in per_market.values() if len(v) >= 20 and np.mean(v) > 0)
    cnt = sum(1 for v in per_market.values() if len(v) >= 20)
    return {"n": int(len(allr)), "exp_r": round(float(allr.mean()), 4),
            "t": round(float(allr.mean() / (allr.std(ddof=1) / np.sqrt(len(allr)))), 2),
            "markets_pos": f"{pos}/{cnt}", "markets_pos_share": pos / max(cnt, 1)}


def main():
    rows = []
    for combo in GRID:
        pm = {s: run(s, *combo, "2014-01-01", "2021-01-01") for s in MARKETS}
        res = pooled(pm)
        rows.append((combo, res))
        print("IS", dict(zip(("narrow", "trend", "buffer", "rr"), combo)), res, flush=True)
    best, best_is = max(rows, key=lambda x: x[1]["exp_r"])
    pm = {s: run(s, *best, "2021-01-01", "2100-01-01") for s in MARKETS}
    oos = pooled(pm)
    per = {s: round(float(np.mean(v)), 3) if v else None for s, v in pm.items()}
    gate = {"exp": oos["exp_r"] >= 0.03, "t": oos["t"] >= 2.0, "markets": oos["markets_pos_share"] >= 0.6}
    print("\nBEST", best, "\nIS ", best_is, "\nOOS", oos, "\nper market OOS", per, "\nGATE", gate, "PASSED", all(gate.values()))
    (config.RESULTS_DIR / "asia_improve.json").write_text(json.dumps(
        {"best": best, "is": best_is, "oos": oos, "per_market_oos": per, "gate": gate,
         "passed": all(gate.values()), "grid_is": [[list(c), r] for c, r in rows]}, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
