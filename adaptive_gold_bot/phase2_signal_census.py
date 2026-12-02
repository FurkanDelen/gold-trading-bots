"""PHASE 2 check: how many explainable signals each strategy produces on the full data
(no trade simulation yet - that is Phase 3). Writes reports/phase2_signal_census.json.
Run: python phase2_signal_census.py
"""
from __future__ import annotations

import json
import logging
import time

import pandas as pd

from config import settings
from strategies.base_strategy import prepare
from strategies.registry import build_all

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("phase2")

# intraday H1/H4 history is only real from 2013 (Phase 1)
START = {"M5": None, "M15": None, "H1": "2013-06-01", "H4": "2013-06-01", "D1": None}


def load_all() -> dict[str, pd.DataFrame]:
    data = {}
    for tf in ("M5", "M15", "H1", "H4", "D1"):
        df = pd.read_csv(settings.DATA_DIR / f"GOLD_{tf}.csv", parse_dates=["time"])
        if START[tf]:
            df = df[df.time >= START[tf]]
        data[tf] = prepare(df, tf)
    dxy = settings.DATA_DIR / "USDX-DEC26_D1.csv"
    if dxy.exists():
        data["DXY_D1"] = pd.read_csv(dxy, parse_dates=["time"])
    return data


def main():
    data = load_all()
    out = {}
    for name, st in build_all().items():
        t0 = time.time()
        sigs = st.generate(data)
        prim = data[st.primary_tf]
        years = (prim.time.iloc[-1] - prim.time.iloc[0]).days / 365.25
        out[name] = {"timeframe": st.primary_tf, "period": f"{prim.time.iloc[0].date()}..{prim.time.iloc[-1].date()}",
                     "signals": len(sigs), "per_year": round(len(sigs) / years, 1),
                     "long_pct": round(100 * sum(s.direction == 1 for s in sigs) / max(len(sigs), 1), 1),
                     "orders": pd.Series([s.order for s in sigs]).value_counts().to_dict(),
                     "examples": [f"{s.time} {'LONG' if s.direction == 1 else 'SHORT'}: {s.reason}" for s in sigs[-3:]],
                     "seconds": round(time.time() - t0, 1)}
        log.info("%s: %s signals (%s/yr) in %.1fs", name, len(sigs), out[name]["per_year"], out[name]["seconds"])
    (settings.REPORTS_DIR / "phase2_signal_census.json").write_text(json.dumps(out, indent=2, default=str),
                                                                    encoding="utf-8")


if __name__ == "__main__":
    main()
