"""Silver Bullet validation on 10 markets (M5, ~17 months each).

Pre-registered: grid entry {top, ce} x rr {2, 3} x need_sweep {no, yes} (8 combos).
Select on the first 60% of each market (pooled R/trade), validate once on the last 40%.
Gate: pooled out-of-sample >= +0.05R/trade, >= 60% of markets positive, in-sample > 0.
Costs: bar spread + slippage of half the median spread.
Run: python -m ict_signal_bot.sb_backtest
"""
from __future__ import annotations

import itertools
import json
from dataclasses import replace

import numpy as np
import pandas as pd

from . import config
from .backtest import simulate_one
from .config import StrategyParams
from .sb_engine import SBParams, find_sb_signals

MARKETS = ["GOLD", "EURUSD", "GBPUSD", "USDJPY", "US100Cash", "US500Cash", "US30Cash", "GER40Cash",
           "AUDUSD", "USDCAD"]
GRID = list(itertools.product(["top", "ce"], [2.0, 3.0], [False, True]))


def load_m5(sym: str) -> pd.DataFrame:
    df = pd.read_csv(config.DATA_DIR / f"{sym}_M5.csv", parse_dates=["time"])
    med = df.loc[df.spread > 0, "spread"].median()
    df["spread"] = df["spread"].where(df["spread"] > 0, med)
    return df


def run_sb(df: pd.DataFrame, p: SBParams, slip: float) -> list[dict]:
    sigs, a = find_sb_signals(df, p)
    trades, busy = [], -1
    for s in sigs:
        if s.idx <= busy:
            continue
        sp = replace(StrategyParams(), rr=p.rr, expiry_bars=s.meta["expiry_bars"], max_hold_bars=96,
                     flat_ny_close=True)
        res = simulate_one(s, a, sp)
        if res["exit_idx"] is None:
            continue
        busy = res["exit_idx"]
        if res["status"] == "cancelled":
            continue
        trades.append({"time": str(s.time), "window": s.killzone, "dir": s.direction,
                       "r": res["r"] - slip / s.risk, "status": res["status"]})
    return trades


def split(df):
    cut = int(len(df) * 0.6)
    return df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)


def pooled(per: dict) -> dict:
    allr = np.array([t["r"] for v in per.values() for t in v])
    if len(allr) < 3:
        return {"n": len(allr)}
    cnt = sum(1 for v in per.values() if len(v) >= 10)
    pos = sum(1 for v in per.values() if len(v) >= 10 and np.mean([t["r"] for t in v]) > 0)
    return {"n": int(len(allr)), "win": round(float((allr > 0).mean() * 100), 1),
            "exp_r": round(float(allr.mean()), 3),
            "t": round(float(allr.mean() / (allr.std(ddof=1) / np.sqrt(len(allr)))), 2),
            "markets_pos": f"{pos}/{cnt}", "share": pos / max(cnt, 1)}


def main():
    data = {}
    for s in MARKETS:
        df = load_m5(s)
        data[s] = (split(df), 0.5 * float(df["spread"].median()))
    rows = []
    for entry, rr, sweep in GRID:
        p = SBParams(entry=entry, rr=rr, need_sweep=sweep)
        per = {s: run_sb(data[s][0][0], p, data[s][1]) for s in MARKETS}
        rows.append(((entry, rr, sweep), pooled(per)))
        print("IS", (entry, rr, sweep), rows[-1][1], flush=True)
    best, best_is = max(rows, key=lambda x: x[1].get("exp_r", -9))
    p = SBParams(entry=best[0], rr=best[1], need_sweep=best[2])
    per = {s: run_sb(data[s][0][1], p, data[s][1]) for s in MARKETS}
    oos = pooled(per)
    by_win = {w: pooled({s: [t for t in v if t["window"] == w] for s, v in per.items()})
              for w in ("SB Londra", "SB NY AM", "SB NY PM")}
    by_mkt = {s: (len(v), round(float(np.mean([t["r"] for t in v])), 3) if v else None) for s, v in per.items()}
    gate = {"exp": oos.get("exp_r", -9) >= 0.05, "markets": oos.get("share", 0) >= 0.6,
            "is_pos": best_is.get("exp_r", -9) > 0}
    print("\nBEST", best, "\nIS ", best_is, "\nOOS", oos, "\nby window", by_win, "\nby market", by_mkt,
          "\nGATE", gate, "PASSED", all(gate.values()))
    allt = sorted([t for v in per.values() for t in v], key=lambda t: t["time"])
    eq, low, pk, dd = 200.0, 200.0, 200.0, 0.0
    for t in allt:
        eq *= 1 + 0.01 * t["r"]; low = min(low, eq); pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
    weeks = (pd.Timestamp(allt[-1]["time"]) - pd.Timestamp(allt[0]["time"])).days / 7
    money = {"200usd_1pct": round(eq), "lowest": round(low), "max_dd_pct": round(dd * 100, 1),
             "per_week": round(len(allt) / weeks, 1), "period": f"{allt[0]['time'][:10]}..{allt[-1]['time'][:10]}"}
    print("money (OOS, all markets, 1% risk):", money)
    (config.RESULTS_DIR / "silver_bullet.json").write_text(json.dumps(
        {"best": best, "is": best_is, "oos": oos, "by_window": by_win, "by_market": by_mkt, "gate": gate,
         "passed": all(gate.values()), "money": money, "grid": [[list(c), r] for c, r in rows]},
        indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
