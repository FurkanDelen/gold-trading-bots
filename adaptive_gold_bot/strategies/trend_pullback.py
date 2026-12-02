"""Strategy C - Multi-timeframe trend pullback (entries on M5).

Trend: H4 EMA50 vs EMA200 and H1 close vs H1 EMA50 must agree (last CLOSED bars only).
Pullback: M15 RSI(14) was below `m15_rsi_pullback` (long) within the last
`m15_lookback_bars` closed M15 bars (above 100 - that for shorts).
Confirmation: M5 close crosses back above EMA20 (below for shorts).
Not extended: |M5 close - H1 EMA50| <= max_extension_atr_h1 x H1 ATR.
Stop: lowest low of the last `swing_lookback_m15` closed M15 bars - buffer x M15 ATR.
Market entry next M5 open, target rr x risk. Cool-down of 12 M5 bars per direction.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy, align


class TrendPullback(Strategy):
    name = "C_trend_pullback"
    primary_tf = "M5"
    required_tfs = ("M5", "M15", "H1", "H4")

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        p = self.p
        m5, m15, h1, h4 = data["M5"], data["M15"], data["H1"], data["H4"]
        h4_tr = np.sign(I.ema(h4.close, p["h4_ema_fast"]) - I.ema(h4.close, p["h4_ema_slow"]))
        h1_ema = I.ema(h1.close, p["h1_ema"])
        h1_tr = np.sign(h1.close - h1_ema)
        r15 = I.rsi(m15.close, p["m15_rsi"])
        k = p["m15_lookback_bars"]
        a15 = I.atr(m15, 14)
        t4 = align(h4, h4_tr, m5)
        t1 = align(h1, h1_tr, m5)
        e1 = align(h1, h1_ema, m5)
        atr1 = align(h1, I.atr(h1, 14), m5)
        rmin = align(m15, r15.rolling(k).min(), m5)
        rmax = align(m15, r15.rolling(k).max(), m5)
        swl = align(m15, m15.low.rolling(p["swing_lookback_m15"]).min(), m5)
        swh = align(m15, m15.high.rolling(p["swing_lookback_m15"]).max(), m5)
        at15 = align(m15, a15, m5)
        e5 = I.ema(m5.close, p["m5_ema"]).to_numpy()
        c = m5.close.to_numpy()
        out, last = [], {1: -10**9, -1: -10**9}
        for i in range(1, len(m5)):
            if np.isnan(e5[i - 1]) or np.isnan(atr1[i]) or np.isnan(at15[i]):
                continue
            for d in (1, -1):
                if i - last[d] < 12 or t4[i] != d or t1[i] != d:
                    continue
                cross = (c[i] - e5[i]) * d > 0 and (c[i - 1] - e5[i - 1]) * d <= 0
                pulled = rmin[i] < p["m15_rsi_pullback"] if d == 1 else rmax[i] > 100 - p["m15_rsi_pullback"]
                extended = abs(c[i] - e1[i]) > p["max_extension_atr_h1"] * atr1[i]
                if not (cross and pulled and not extended):
                    continue
                stop = (swl[i] - p["stop_buffer_atr_m15"] * at15[i]) if d == 1 else (swh[i] + p["stop_buffer_atr_m15"] * at15[i])
                if (c[i] - stop) * d <= 0:
                    continue
                last[d] = i
                out.append(self._sig(m5, i, d, "market", stop, rr=p["rr"], max_hold_bars=p["max_hold_bars"],
                                     reason=f"H4+H1 trend {'up' if d == 1 else 'down'}, M15 RSI pullback, "
                                            f"M5 close back {'above' if d == 1 else 'below'} EMA{p['m5_ema']}"))
        return out
