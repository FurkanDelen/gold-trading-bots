"""PHASE 5 check: the adaptive engine (C only + Phase 5 filters and drawdown lock) on
train+validation, compared with plain Strategy C. Test period stays sealed.
Run: python -m research.adaptive_backtest
"""
from __future__ import annotations

import json
import logging

from adaptive.engine import AdaptiveEngine
from backtesting.engine import BacktestConfig, run
from backtesting.performance_metrics import metrics
from config import settings
from research.strategy_comparison import boundaries, load_raw, sealed
from strategies.registry import build

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("phase5")


def main() -> dict:
    raw = load_raw()
    eng = AdaptiveEngine()
    t0, v0, test0, _ = boundaries(raw["M5"].time)
    data = sealed(raw, test0)
    m5 = data["M5"]
    out = {}
    plain = build("C_trend_pullback")
    for label, sigs, ex, cfg in (
        ("C_plain", plain.generate(data), plain.exit_flags(data), BacktestConfig()),
        ("adaptive", eng.generate(data), eng.exit_flags(data),
         BacktestConfig(max_dd_pct=eng.cfg["filters"]["max_drawdown_pct"]))):
        for split, a, b in (("train", t0, v0), ("validation", v0, test0), ("train+validation", t0, test0)):
            res = run(m5, sigs, cfg, *ex, start=a, end=b)
            m = metrics(res["trades"], cfg.initial_equity, a, b)
            out[f"{label}|{split}"] = {k: v for k, v in m.items() if k != "monthly_pnl"} | {"skipped": res["skipped"]}
            log.info("%s %s trades=%s ret=%s%% PF=%s avgR=%s DD=%s%%", label, split, m["trades"],
                     m.get("total_return_pct"), m.get("profit_factor"), m.get("avg_r"), m.get("max_drawdown_pct"))
    out["adaptive_filter_drops"] = eng.stats
    (settings.REPORTS_DIR / "phase5_adaptive.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    return out


if __name__ == "__main__":
    main()
