"""PHASE 3: run all eight strategies under identical assumptions on TRAIN and VALIDATION.

The TEST period (last 30% of each strategy's data) is sealed: every input frame is cut at the
test start before signals are generated, so no test-period price is ever read here.
Run: python -m research.strategy_comparison
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict

import pandas as pd

from backtesting.engine import BacktestConfig, run
from backtesting.performance_metrics import metrics
from config import settings
from config.loader import strategy_params
from research.storage import save_run
from strategies.base_strategy import prepare
from strategies.registry import build_all

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("phase3")

TFS = ("M5", "M15", "H1", "H4", "D1")
TRUE_START = {"M5": None, "M15": None, "H1": "2013-06-01", "H4": "2013-06-01", "D1": None}
SPLIT = (0.5, 0.7)          # train | validation | test boundaries as fractions of the time span


def load_raw() -> dict[str, pd.DataFrame]:
    out = {}
    for tf in TFS:
        df = pd.read_csv(settings.DATA_DIR / f"GOLD_{tf}.csv", parse_dates=["time"])
        if TRUE_START[tf]:
            df = df[df.time >= TRUE_START[tf]]
        out[tf] = df.reset_index(drop=True)
    p = settings.DATA_DIR / "USDX-DEC26_D1.csv"
    if p.exists():
        out["DXY_D1"] = pd.read_csv(p, parse_dates=["time"])
    return out


def boundaries(times: pd.Series) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    t0, t1 = pd.Timestamp(times.iloc[0]), pd.Timestamp(times.iloc[-1])
    span = t1 - t0
    return t0, (t0 + span * SPLIT[0]).normalize(), (t0 + span * SPLIT[1]).normalize(), t1


def sealed(raw: dict[str, pd.DataFrame], test_start: pd.Timestamp) -> dict[str, pd.DataFrame]:
    out = {}
    for k, df in raw.items():
        cut = df[df.time < test_start]
        out[k] = cut.reset_index(drop=True) if k == "DXY_D1" else prepare(cut, k)
    return out


def main() -> dict:
    raw = load_raw()
    cfg = BacktestConfig()
    params = strategy_params()
    summary = {}
    for name, st in build_all().items():
        t0, v0, test0, t1 = boundaries(raw[st.primary_tf].time)
        data = sealed(raw, test0)
        sigs = st.generate(data)
        ex_l, ex_s = st.exit_flags(data)
        prim = data[st.primary_tf]
        summary[name] = {"timeframe": st.primary_tf,
                         "periods": {"train": [str(t0.date()), str(v0.date())],
                                     "validation": [str(v0.date()), str(test0.date())],
                                     "test_sealed": [str(test0.date()), str(t1.date())]}}
        for split, a, b in (("train", t0, v0), ("validation", v0, test0)):
            for locks in (True, False):
                res = run(prim, sigs, BacktestConfig(risk_locks=locks), ex_l, ex_s, start=a, end=b)
                m = metrics(res["trades"], cfg.initial_equity, a, b)
                key = f"{split}{'' if locks else '_nolocks'}"
                summary[name][key] = {k: v for k, v in m.items() if k != "monthly_pnl"}
                summary[name][key]["monthly_pnl"] = m.get("monthly_pnl", {})
                summary[name][key]["skipped"] = res["skipped"]
                save_run("phase3", name, split, a, b, locks, params.get(name, {}), asdict(cfg.cost), m,
                         res["skipped"], res["trades"])
            mm = summary[name][split]
            log.info("%s %s: trades=%s ret=%.1f%% PF=%s win=%s%% DD=%s%% avgR=%s", name, split, mm["trades"],
                     mm.get("total_return_pct", 0), mm.get("profit_factor"), mm.get("win_rate_pct"),
                     mm.get("max_drawdown_pct"), mm.get("avg_r"))
    (settings.REPORTS_DIR / "phase3_comparison.json").write_text(json.dumps(summary, indent=2, default=str),
                                                                 encoding="utf-8")
    return summary


if __name__ == "__main__":
    main()
