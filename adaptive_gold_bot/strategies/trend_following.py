"""Strategy A - Trend following (H1).

Long when: EMA50 > EMA200, EMA200 rising (vs 10 bars ago), ADX > adx_min with +DI > -DI,
and the close breaks above the previous `breakout_lookback`-bar high (first close above it).
Short is the mirror. Market entry at the next open, stop = stop_atr x ATR, target = rr x risk.
Dynamic exit: the EMA50/EMA200 trend flips against the position. ADX filter avoids ranges.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy


class TrendFollowing(Strategy):
    name = "A_trend_following"
    primary_tf = "H1"
    required_tfs = ("H1",)

    def _ind(self, d: pd.DataFrame) -> dict:
        p = self.p
        e_f, e_s = I.ema(d.close, p["ema_fast"]), I.ema(d.close, p["ema_slow"])
        ax = I.adx(d, p["adx_period"])
        hh = d.high.rolling(p["breakout_lookback"]).max().shift(1)
        ll = d.low.rolling(p["breakout_lookback"]).min().shift(1)
        return {"ef": e_f, "es": e_s, "ax": ax, "atr": I.atr(d, p["atr_period"]), "hh": hh, "ll": ll}

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        d, p = data["H1"], self.p
        x = self._ind(d)
        ef, es, ax, a, hh, ll = x["ef"], x["es"], x["ax"], x["atr"], x["hh"], x["ll"]
        up = (ef > es) & (es > es.shift(10)) & (ax.adx > p["adx_min"]) & (ax.pdi > ax.mdi)
        dn = (ef < es) & (es < es.shift(10)) & (ax.adx > p["adx_min"]) & (ax.mdi > ax.pdi)
        brk_up = (d.close > hh) & (d.close.shift(1) <= hh.shift(1))
        brk_dn = (d.close < ll) & (d.close.shift(1) >= ll.shift(1))
        out = []
        for i in np.flatnonzero((up & brk_up).to_numpy()):
            out.append(self._sig(d, i, 1, "market", d.close.iat[i] - p["stop_atr"] * a.iat[i], rr=p["rr"],
                                 max_hold_bars=p["max_hold_bars"],
                                 reason=f"EMA{p['ema_fast']}>EMA{p['ema_slow']}, ADX {ax.adx.iat[i]:.0f}, "
                                        f"close above {p['breakout_lookback']}-bar high"))
        for i in np.flatnonzero((dn & brk_dn).to_numpy()):
            out.append(self._sig(d, i, -1, "market", d.close.iat[i] + p["stop_atr"] * a.iat[i], rr=p["rr"],
                                 max_hold_bars=p["max_hold_bars"],
                                 reason=f"EMA{p['ema_fast']}<EMA{p['ema_slow']}, ADX {ax.adx.iat[i]:.0f}, "
                                        f"close below {p['breakout_lookback']}-bar low"))
        return sorted(out, key=lambda s: s.idx)

    def exit_flags(self, data):
        x = self._ind(data["H1"])
        return (x["ef"] < x["es"]).to_numpy(), (x["ef"] > x["es"]).to_numpy()
