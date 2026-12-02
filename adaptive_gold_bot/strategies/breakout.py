"""Strategy B - Previous-day high/low breakout (H1).

Levels: previous trading day's high/low (trading day = NY 18:00 to 18:00, from H1 bars).
Long when the first H1 close of the day above PDH clears it by >= min_close_beyond_atr x ATR,
and the breakout candle's range is between min/max_bar_range_atr x ATR (false-break and
news-spike filter). Entry: next open (market) or, with retest=true, a limit at PDH valid for
retest_expiry_bars. Stop: PDH - stop_atr x ATR. Target rr x risk. Short is the mirror.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy


def previous_day_levels(d: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    day = pd.Series(d["trade_day"].to_numpy())
    hi = d.high.groupby(day.to_numpy()).max()
    lo = d.low.groupby(day.to_numpy()).min()
    prev_hi, prev_lo = hi.shift(1), lo.shift(1)
    return day.map(prev_hi).to_numpy(float), day.map(prev_lo).to_numpy(float)


class Breakout(Strategy):
    name = "B_breakout"
    primary_tf = "H1"
    required_tfs = ("H1",)

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        d, p = data["H1"], self.p
        a = I.atr(d, p["atr_period"]).to_numpy()
        pdh, pdl = previous_day_levels(d)
        c, h, l = d.close.to_numpy(), d.high.to_numpy(), d.low.to_numpy()
        day = d["trade_day"].to_numpy()
        rng = h - l
        out, done = [], set()
        for i in range(1, len(d)):
            if np.isnan(pdh[i]) or np.isnan(a[i]):
                continue
            ok_range = p["min_bar_range_atr"] * a[i] <= rng[i] <= p["max_bar_range_atr"] * a[i]
            for direction, level in ((1, pdh[i]), (-1, pdl[i])):
                key = (day[i], direction)
                if key in done:
                    continue
                beyond = (c[i] - level) * direction
                first = (c[i - 1] - level) * direction <= 0 or day[i - 1] != day[i]
                if beyond > 0:
                    done.add(key)                 # first close beyond the level today
                    if not (first and ok_range and beyond >= p["min_close_beyond_atr"] * a[i]):
                        continue
                    stop = level - direction * p["stop_atr"] * a[i]
                    why = f"H1 close {'above PDH' if direction == 1 else 'below PDL'} {level:.2f} by {beyond / a[i]:.2f} ATR"
                    if p.get("retest"):
                        out.append(self._sig(d, i, direction, "limit", stop, price=float(level), rr=p["rr"],
                                             expiry_bars=p["retest_expiry_bars"], max_hold_bars=p["max_hold_bars"],
                                             reason=why + ", waiting for retest"))
                    else:
                        out.append(self._sig(d, i, direction, "market", stop, rr=p["rr"],
                                             max_hold_bars=p["max_hold_bars"], reason=why))
        return out
