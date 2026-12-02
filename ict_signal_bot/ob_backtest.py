"""Order block model validation on GOLD H1, 2014 -> today.

Fixed before running:
  in-sample 2014-2020 (grid ranking only), out-of-sample 2021-today (top 5, once).
  Gate = round-1 gate + at least 60% of out-of-sample years profitable.
Run: python -m ict_signal_bot.ob_backtest
"""
from __future__ import annotations

import itertools
import json
from dataclasses import replace

import pandas as pd

from . import config
from .backtest import GATE, metrics, simulate_one
from .data import load_h1
from .ob_engine import OBParams, find_ob_signals

IS_START, OOS_START = "2014-01-01", "2021-01-01"
GRID = {"entry": ["top", "mt"], "rr": [2.0, 3.0], "bias": ["none", "d1_ema"],
        "require_fvg": [False, True]}
MIN_IS_TRADES = 40
MIN_YEAR_SHARE = 0.6


def run_ob(df: pd.DataFrame, p: OBParams) -> list[dict]:
    sigs, a = find_ob_signals(df, p)
    sp = p.sim_params()
    trades, busy = [], -1
    for s in sigs:
        if s.idx <= busy:
            continue
        res = simulate_one(s, a, sp)
        if res["exit_idx"] is None:
            continue
        busy = res["exit_idx"]
        if res["status"] != "cancelled":
            trades.append({**s.as_dict(), **res})
    return trades


def yearly(trades: list[dict]) -> dict:
    if not trades:
        return {}
    t = pd.DataFrame(trades)
    t["y"] = pd.to_datetime(t["time"]).dt.year
    return {int(y): round(float(g.r.sum()), 2) for y, g in t.groupby("y")}


def _months(df):
    return (df.time.iloc[-1] - df.time.iloc[0]).days / 30.44


def main():
    df = load_h1()
    df = df[df.time >= IS_START].reset_index(drop=True)
    df_is = df[df.time < OOS_START].reset_index(drop=True)
    df_oos = df[df.time >= OOS_START].reset_index(drop=True)
    m_is, m_oos = _months(df_is), _months(df_oos)
    print(f"IS {df_is.time.iloc[0]} -> {df_is.time.iloc[-1]} ({len(df_is)} bars)")
    print(f"OOS {df_oos.time.iloc[0]} -> {df_oos.time.iloc[-1]} ({len(df_oos)} bars)")

    rows = []
    for vals in itertools.product(*GRID.values()):
        combo = dict(zip(GRID, vals))
        mi = metrics(run_ob(df_is, replace(OBParams(), **combo)), m_is)
        rows.append((combo, mi))
        print("IS", combo, mi)

    ranked = sorted([x for x in rows if x[1]["trades"] >= MIN_IS_TRADES],
                    key=lambda x: (x[1]["expectancy_r"], x[1]["total_r"]), reverse=True)[:5]
    out = []
    print("\n--- OUT OF SAMPLE 2021+ (top 5 by in-sample) ---")
    for combo, mi in ranked:
        tr = run_ob(df_oos, replace(OBParams(), **combo))
        mo = metrics(tr, m_oos)
        yrs = yearly(tr)
        out.append({"combo": combo, "is": mi, "oos": mo, "oos_years": yrs})
        print(combo, "\n   IS ", mi, "\n   OOS", mo, "\n   years", yrs)

    if not out:
        print("no eligible combos")
        return
    best = out[0]
    yrs = best["oos_years"]
    year_share = sum(1 for v in yrs.values() if v > 0) / max(len(yrs), 1)
    robust = sum(1 for x in out if x["oos"]["expectancy_r"] > 0) / len(out)
    checks = {
        "oos_trades": best["oos"]["trades"] >= GATE["min_trades"],
        "oos_pf": best["oos"]["profit_factor"] >= GATE["min_pf"],
        "oos_expectancy": best["oos"]["expectancy_r"] >= GATE["min_expectancy_r"],
        "oos_dd": best["oos"]["max_dd_r"] <= GATE["max_dd_r"],
        "is_positive": best["is"]["expectancy_r"] > 0,
        "robustness": robust >= GATE["min_robust_share"],
        "years_positive": year_share >= MIN_YEAR_SHARE,
    }
    res = {"passed": all(checks.values()), "checks": checks, "robust_share": robust,
           "year_share": year_share, "best": best, "top5": out,
           "all_is": [{"combo": c, "is": m} for c, m in rows]}
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "ob_validation.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print("\nPASSED:", res["passed"], checks, "robust", robust, "years+", round(year_share, 2))


if __name__ == "__main__":
    main()
