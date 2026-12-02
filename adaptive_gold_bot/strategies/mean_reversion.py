"""Strategy D - Mean reversion in ranges (M15).

Only when ADX(14) < adx_max (and never above adx_disable).
Long: bar i-1 closed below the lower Bollinger band with RSI < rsi_low and at least
vwap_dev_atr x ATR below the session VWAP; bar i closes back inside the band (reversal
confirmation). Stop: lowest low of bars i-1, i minus stop_buffer_atr x ATR.
Target: the middle band at bar i. Trades whose reward/risk at the signal close is below
min_rr are skipped. Market entry next open. Short is the mirror.
VWAP uses tick volume (MT5 CFDs have no real volume).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy


class MeanReversion(Strategy):
    name = "D_mean_reversion"
    primary_tf = "M15"
    required_tfs = ("M15",)

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        d, p = data["M15"], self.p
        bb = I.bollinger(d.close, p["bb_period"], p["bb_k"])
        r = I.rsi(d.close, p["rsi_period"]).to_numpy()
        ax = I.adx(d, 14).adx.to_numpy()
        a = I.atr(d, 14).to_numpy()
        vw = I.session_vwap(d, d["trade_day"]).to_numpy()
        c, h, l = d.close.to_numpy(), d.high.to_numpy(), d.low.to_numpy()
        lo, up, mid = bb.lower.to_numpy(), bb.upper.to_numpy(), bb.mid.to_numpy()
        out = []
        for i in range(1, len(d)):
            if np.isnan(ax[i]) or np.isnan(mid[i]) or ax[i] >= min(p["adx_max"], p["adx_disable"]):
                continue
            j = i - 1
            if c[j] < lo[j] and r[j] < p["rsi_low"] and c[j] < vw[j] - p["vwap_dev_atr"] * a[j] and c[i] > lo[i]:
                stop, tp, d_ = min(l[j], l[i]) - p["stop_buffer_atr"] * a[i], mid[i], 1
            elif c[j] > up[j] and r[j] > p["rsi_high"] and c[j] > vw[j] + p["vwap_dev_atr"] * a[j] and c[i] < up[i]:
                stop, tp, d_ = max(h[j], h[i]) + p["stop_buffer_atr"] * a[i], mid[i], -1
            else:
                continue
            risk, reward = (c[i] - stop) * d_, (tp - c[i]) * d_
            if risk <= 0 or reward / risk < p["min_rr"]:
                continue
            out.append(self._sig(d, i, d_, "market", stop, tp=float(tp), rr=None, max_hold_bars=p["max_hold_bars"],
                                 reason=f"range (ADX {ax[i]:.0f}), close back inside Bollinger after "
                                        f"RSI {r[j]:.0f}, {abs(c[j] - vw[j]) / a[j]:.1f} ATR from VWAP"))
        return out
