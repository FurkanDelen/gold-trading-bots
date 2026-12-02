"""Strategy G - Volatility squeeze (H1).

Squeeze = Bollinger(20, 2) fully inside Keltner(20, 1.5 ATR). After at least
min_squeeze_bars consecutive squeeze bars, the first bar that is no longer in a squeeze
is the release. Direction must be confirmed: close above the upper Bollinger band (long)
or below the lower band (short) on the release bar, and momentum (close vs close
`momentum_lookback` bars ago) agrees. Market entry next open, stop = stop_atr x ATR, rr target.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy


class VolatilitySqueeze(Strategy):
    name = "G_volatility_squeeze"
    primary_tf = "H1"
    required_tfs = ("H1",)

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        d, p = data["H1"], self.p
        bb = I.bollinger(d.close, p["bb_period"], p["bb_k"])
        kc = I.keltner(d, p["kc_period"], p["kc_k"])
        a = I.atr(d, 14).to_numpy()
        sq = ((bb.upper < kc.upper) & (bb.lower > kc.lower)).to_numpy()
        run = np.zeros(len(d), int)
        for i in range(1, len(d)):
            run[i] = run[i - 1] + 1 if sq[i] else 0
        mom = (d.close - d.close.shift(p["momentum_lookback"])).to_numpy()
        c, up, lo = d.close.to_numpy(), bb.upper.to_numpy(), bb.lower.to_numpy()
        out = []
        for i in range(1, len(d)):
            if sq[i] or run[i - 1] < p["min_squeeze_bars"] or np.isnan(a[i]):
                continue
            if c[i] > up[i] and mom[i] > 0:
                direction = 1
            elif c[i] < lo[i] and mom[i] < 0:
                direction = -1
            else:
                continue
            out.append(self._sig(d, i, direction, "market", c[i] - direction * p["stop_atr"] * a[i], rr=p["rr"],
                                 max_hold_bars=p["max_hold_bars"],
                                 reason=f"squeeze for {run[i - 1]} bars released, close "
                                        f"{'above upper' if direction == 1 else 'below lower'} Bollinger band"))
        return out
