"""Walk-forward analysis and parameter sensitivity inside train+validation (test stays sealed)."""
from __future__ import annotations

import itertools
import logging

import numpy as np
import pandas as pd

from backtesting.engine import BacktestConfig, run
from backtesting.execution_model import CostModel
from strategies.registry import build

log = logging.getLogger(__name__)


def unit_edges(t0: pd.Timestamp, t1: pd.Timestamp, units: int) -> list[pd.Timestamp]:
    return [t0 + (t1 - t0) * k / units for k in range(units + 1)]


def combos(grid: dict) -> list[dict]:
    keys = list(grid)
    return [dict(zip(keys, v)) for v in itertools.product(*(grid[k] for k in keys))]


def _summ(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0, "avg_r": None, "profit_factor": None, "win_rate_pct": None, "t_stat": None}
    r = np.array([x["r"] for x in trades])
    pnl = np.array([x["pnl"] for x in trades])
    loss = -pnl[pnl < 0].sum()
    return {"trades": len(r), "avg_r": round(float(r.mean()), 4),
            "profit_factor": round(float(pnl[pnl > 0].sum() / loss), 3) if loss > 0 else None,
            "win_rate_pct": round(float((pnl > 0).mean() * 100), 1),
            "t_stat": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2)
            if len(r) > 2 and r.std(ddof=1) > 0 else None}


def evaluate_grid(name: str, data: dict, primary_tf: str, grid: dict, edges: list[pd.Timestamp],
                  cost: CostModel) -> list[dict]:
    """For every parameter combo: trades per time unit (signals generated once on sealed data)."""
    prim = data[primary_tf]
    out = []
    for p in combos(grid):
        st = build(name, p)
        sigs = st.generate(data)
        ex_l, ex_s = st.exit_flags(data)
        per_unit = []
        for a, b in zip(edges[:-1], edges[1:]):
            res = run(prim, sigs, BacktestConfig(cost=cost), ex_l, ex_s, start=a, end=b)
            per_unit.append(res["trades"])
        out.append({"params": p, "units": per_unit, "sigs": sigs, "exits": (ex_l, ex_s)})
    return out


def walk_forward(name: str, data: dict, primary_tf: str, evals: list[dict], edges: list[pd.Timestamp], wf: dict,
                 default: dict, stress_cost: CostModel) -> dict:
    prim = data[primary_tf]
    folds, oos, oos_stress = [], [], []
    for k in range(wf["is_units"], len(edges) - 1):
        best, best_r = None, -np.inf
        for e in evals:
            is_tr = [t for u in e["units"][k - wf["is_units"]:k] for t in u]
            if len(is_tr) >= wf["min_is_trades"]:
                r = float(np.mean([t["r"] for t in is_tr]))
                if r > best_r:
                    best, best_r = e, r
        if best is None:
            best = next(e for e in evals if e["params"] == default)
            best_r = None
        oos_tr = best["units"][k]
        st_res = run(prim, best["sigs"], BacktestConfig(cost=stress_cost), *best["exits"], start=edges[k], end=edges[k + 1])
        oos += oos_tr
        oos_stress += st_res["trades"]
        folds.append({"oos": [str(edges[k].date()), str(edges[k + 1].date())], "params": best["params"],
                      "is_avg_r": None if best_r is None else round(best_r, 4), **_summ(oos_tr)})
    is_rs = [f["is_avg_r"] for f in folds if f["is_avg_r"] is not None]
    summary = _summ(oos)
    eff = (summary["avg_r"] / np.mean(is_rs)) if is_rs and summary["avg_r"] is not None and np.mean(is_rs) > 0 else None
    last_params = folds[-1]["params"] if folds else default
    return {"folds": folds, "oos": summary, "oos_stress": _summ(oos_stress),
            "wf_efficiency": None if eff is None else round(float(eff), 3), "final_params": last_params}


def sensitivity(evals: list[dict]) -> dict:
    rows = []
    for e in evals:
        rows.append({"params": e["params"], **_summ([t for u in e["units"] for t in u])})
    vals = [r["avg_r"] for r in rows if r["avg_r"] is not None]
    return {"grid": rows, "share_positive": round(float(np.mean([v > 0 for v in vals])), 2) if vals else None,
            "avg_r_range": [min(vals), max(vals)] if vals else None}
