"""Round 2: candidate rules derived from the in-sample diagnostics (analysis.py).

The grid below was fixed BEFORE running it. Ranking is in-sample only; the top 5
are then evaluated once out-of-sample with the same gate as round 1.
Run: python -m ict_signal_bot.candidates
"""
from __future__ import annotations

import itertools
import json
from dataclasses import replace

from . import config
from .backtest import GATE, _months, metrics, run
from .data import load_history

BASE = replace(config.DEFAULT_PARAMS, killzones=(("NY AM", 420, 600),), levels="session+swing",
               entry="ce", rr=3.0)
GRID = {
    "disp_atr_mult": [0.5, 1.5],
    "bias": ["none", "h1_ema"],
    "sl_buffer_atr": [0.1, 0.5],
    "mgmt": ["none", "be1.5", "partial1"],
}
MGMT = {"none": {}, "be1.5": {"be_at_r": 1.5}, "partial1": {"partial_at_r": 1.0, "partial_frac": 0.5}}
MIN_IS_TRADES = 25


def params_for(combo: dict):
    kw = {k: v for k, v in combo.items() if k != "mgmt"}
    return replace(BASE, **kw, **MGMT[combo["mgmt"]])


def main():
    df = load_history()
    cut = int(len(df) * 0.6)
    df_is, df_oos = df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)
    m_is, m_oos = _months(df_is), _months(df_oos)

    rows = []
    for vals in itertools.product(*GRID.values()):
        combo = dict(zip(GRID, vals))
        rows.append((combo, metrics(run(df_is, params_for(combo)), m_is)))
    for combo, mi in sorted(rows, key=lambda x: x[1]["expectancy_r"], reverse=True):
        print("IS", combo, mi)

    ranked = sorted([x for x in rows if x[1]["trades"] >= MIN_IS_TRADES],
                    key=lambda x: (x[1]["expectancy_r"], x[1]["total_r"]), reverse=True)[:5]
    out = []
    print("\n--- OUT OF SAMPLE (top 5 by in-sample) ---")
    for combo, mi in ranked:
        mo = metrics(run(df_oos, params_for(combo)), m_oos)
        out.append({"combo": combo, "is": mi, "oos": mo})
        print(combo, "\n   IS ", mi, "\n   OOS", mo)

    best = out[0]
    robust = sum(1 for x in out if x["oos"]["expectancy_r"] > 0) / len(out)
    checks = {
        "oos_trades": best["oos"]["trades"] >= GATE["min_trades"],
        "oos_pf": best["oos"]["profit_factor"] >= GATE["min_pf"],
        "oos_expectancy": best["oos"]["expectancy_r"] >= GATE["min_expectancy_r"],
        "oos_dd": best["oos"]["max_dd_r"] <= GATE["max_dd_r"],
        "is_positive": best["is"]["expectancy_r"] > 0,
        "robustness": robust >= GATE["min_robust_share"],
    }
    res = {"passed": all(checks.values()), "checks": checks, "robust_share": robust,
           "best_params": params_for(best["combo"]).as_dict(), "top5": out,
           "all_is": [{"combo": c, "is": m} for c, m in rows]}
    (config.RESULTS_DIR / "candidates_round2.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print("\nPASSED:", res["passed"], checks, "robust", robust)


if __name__ == "__main__":
    main()
