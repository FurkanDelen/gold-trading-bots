"""Strategy H - Macro filter on top of a technical entry (default: Strategy A).

Inputs available on XM MT5:
  * DXY proxy: the USDX futures CFD (USDX-DEC26, D1). Roll handling of this series is unknown -
    documented limitation.
  * US 10-year yield: NOT available -> disabled.
  * Economic calendar: NOT available -> disabled.
Rule (only information from days that had CLOSED before the signal bar closed):
  corr = rolling `corr_window_days` correlation of daily gold and DXY returns.
  If corr < corr_threshold (inverse regime): longs need DXY below its EMA20 (dollar weak),
  shorts need DXY above it. Otherwise (no clear inverse relation) the signal passes unchanged.
If DXY data is missing, the filter is disabled and every base signal passes (flagged in meta).
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy, align

log = logging.getLogger(__name__)


class MacroFilter(Strategy):
    name = "H_macro_filter"
    primary_tf = "H1"
    required_tfs = ("H1", "D1")

    def __init__(self, params: dict | None = None, base: Strategy | None = None):
        super().__init__(params)
        self.base = base

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        p = self.p
        base_sigs = self.base.generate(data)
        dxy = data.get("DXY_D1")
        h1, d1 = data["H1"], data["D1"]
        if dxy is None or len(dxy) < p["corr_window_days"] + 5:
            log.warning("H_macro_filter: DXY data unavailable - filter disabled, base signals pass")
            return [self._wrap(s, "DXY unavailable - filter disabled") for s in base_sigs]
        g = d1.set_index("time")["close"]
        x = dxy.set_index("time")["close"]
        both = pd.concat([g.pct_change(), x.pct_change()], axis=1, keys=["g", "x"], sort=True).dropna()
        corr = both["g"].rolling(p["corr_window_days"]).corr(both["x"])
        trend = np.sign(x - I.ema(x, p["dxy_ema"]))
        daily = pd.DataFrame({"time": corr.index, "corr": corr.values,
                              "trend": trend.reindex(corr.index).values})
        daily["close_time"] = pd.to_datetime(daily["time"]) + pd.Timedelta(days=1)
        c_al = align(daily, daily["corr"], h1)
        t_al = align(daily, daily["trend"], h1)
        out = []
        for s in base_sigs:
            c, t = c_al[s.idx], t_al[s.idx]
            if np.isnan(c) or c >= p["corr_threshold"]:
                out.append(self._wrap(s, f"no inverse regime (corr {c:.2f}) - passed"))
            elif t == -s.direction:
                out.append(self._wrap(s, f"inverse regime (corr {c:.2f}), DXY trend agrees"))
            # else: filtered out
        return out

    def exit_flags(self, data):
        return self.base.exit_flags(data)

    def _wrap(self, s: Signal, why: str) -> Signal:
        return Signal(**{**s.__dict__, "strategy": self.name, "reason": f"{s.reason} | macro: {why}",
                         "meta": {**s.meta, "us10y": "disabled", "calendar": "disabled"}})
