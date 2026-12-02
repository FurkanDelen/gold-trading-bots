"""PHASE 4 orchestrator: walk-forward, sensitivity, Monte Carlo, cost stress and regime tests
for all eight strategies on TRAIN+VALIDATION. The sealed TEST period is opened only for strategies
that pass the pre-registered gate in config/robustness.yaml.
Run: python -m research.robustness
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from backtesting.engine import BacktestConfig, run
from backtesting.execution_model import CostModel
from backtesting.performance_metrics import metrics
from config import settings
from config.loader import strategy_params
from market_regime.detector import REGIMES, detect
from research import walk_forward as W
from research.monte_carlo import bootstrap
from research.strategy_comparison import boundaries, load_raw, sealed
from strategies.base_strategy import prepare
from strategies.registry import build, build_all

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("phase4")
CFG = yaml.safe_load((Path(settings.ROOT) / "config" / "robustness.yaml").read_text(encoding="utf-8"))


def regime_breakdown(trades: list[dict], h1: pd.DataFrame) -> dict:
    lab = detect(h1).to_numpy()
    close_t = pd.to_datetime(h1["close_time"]).to_numpy()
    out = {g: [] for g in REGIMES}
    for t in trades:
        k = np.searchsorted(close_t, np.datetime64(pd.Timestamp(t["entry_time"])), side="right") - 1
        out[lab[k] if k >= 0 else "UNCERTAIN"].append(t["r"])
    return {g: {"trades": len(v), "avg_r": round(float(np.mean(v)), 3) if v else None} for g, v in out.items()}


def gate(wf: dict) -> dict:
    g, o, s = CFG["gate"], wf["oos"], wf["oos_stress"]
    checks = {"oos_trades": o["trades"] >= g["min_oos_trades"],
              "oos_avg_r": (o["avg_r"] or -9) >= g["min_oos_avg_r"],
              "oos_profit_factor": (o["profit_factor"] or 0) >= g["min_oos_profit_factor"],
              "stress_avg_r_positive": (s["avg_r"] or -9) > 0}
    return {"checks": checks, "passed": all(checks.values())}


def main() -> dict:
    raw = load_raw()
    base_cost = CostModel()
    stress_gate_cost = base_cost.stressed(spread_mult=CFG["gate"]["stress_spread_mult"])
    report = {}
    for name, st in build_all().items():
        t0, _, test0, t1 = boundaries(raw[st.primary_tf].time)
        data = sealed(raw, test0)
        edges = W.unit_edges(t0, test0, CFG["walk_forward"]["units"])
        grid = CFG["grids"][name]
        default = {k: strategy_params(name)[k] for k in grid}
        evals = W.evaluate_grid(name, data, st.primary_tf, grid, edges, base_cost)
        wf = W.walk_forward(name, data, st.primary_tf, evals, edges, CFG["walk_forward"], default, stress_gate_cost)
        sens = W.sensitivity(evals)
        # default-parameter run over the whole train+validation span
        de = next(e for e in evals if e["params"] == default)
        prim = data[st.primary_tf]
        full = run(prim, de["sigs"], BacktestConfig(), *de["exits"], start=t0, end=test0)["trades"]
        mc = bootstrap([t["r"] for t in full], sims=CFG["monte_carlo"]["simulations"], seed=CFG["monte_carlo"]["seed"])
        stress = []
        for s in CFG["stress"]:
            cm = base_cost.stressed(s["spread"], s["slippage"])
            tr = run(prim, de["sigs"], BacktestConfig(cost=cm), *de["exits"], start=t0, end=test0)["trades"]
            stress.append({**s, **W._summ(tr)})
        reg = regime_breakdown(full, data["H1"])
        g = gate(wf)
        entry = {"timeframe": st.primary_tf, "train_val": [str(t0.date()), str(test0.date())],
                 "walk_forward": wf, "gate": g, "sensitivity": sens, "monte_carlo": mc, "stress": stress,
                 "regimes": reg, "default_full": W._summ(full)}
        if g["passed"]:
            # open the sealed test exactly once with the parameters chosen on the last IS window
            full_data = {k: (v.reset_index(drop=True) if k == "DXY_D1" else prepare(v, k)) for k, v in raw.items()}
            st2 = build(name, wf["final_params"])
            res = run(full_data[st.primary_tf], st2.generate(full_data), BacktestConfig(), *st2.exit_flags(full_data),
                      start=test0, end=t1 + pd.Timedelta(days=1))
            m = metrics(res["trades"], 10_000, test0, t1)
            entry["test"] = {k: v for k, v in m.items() if k != "monthly_pnl"} | {"period": [str(test0.date()), str(t1.date())]}
        report[name] = entry
        log.info("%s WF-OOS trades=%s avgR=%s PF=%s stress=%s gate=%s sens+=%s MC P(loss)=%s",
                 name, wf["oos"]["trades"], wf["oos"]["avg_r"], wf["oos"]["profit_factor"], wf["oos_stress"]["avg_r"],
                 g["passed"], sens["share_positive"], mc.get("prob_loss_pct"))
    out = settings.REPORTS_DIR / "phase4_robustness.json"
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


if __name__ == "__main__":
    main()
