"""Market regime detection on H1 (only closed bars; independent of any strategy).

Labels, checked in this order:
  HIGH_VOLATILITY : ATR(14) percentile over the last 500 bars >= 0.80
  TRENDING        : ADX(14) >= 25 and |EMA50 slope over 10 bars| >= 0.5 ATR
  RANGING         : ADX(14) <= 20
  LOW_VOLATILITY  : ATR percentile <= 0.20 and Bollinger-width percentile <= 0.20
  UNCERTAIN       : everything else (and the warm-up period)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies import indicators as I

TRENDING, RANGING, HIGH_VOL, LOW_VOL, UNCERTAIN = "TRENDING", "RANGING", "HIGH_VOLATILITY", "LOW_VOLATILITY", "UNCERTAIN"
REGIMES = (TRENDING, RANGING, HIGH_VOL, LOW_VOL, UNCERTAIN)


def detect(df: pd.DataFrame, pct_window: int = 500) -> pd.Series:
    a = I.atr(df, 14)
    ax = I.adx(df, 14).adx
    e = I.ema(df.close, 50)
    slope = (e - e.shift(10)).abs() / a
    atr_pct = I.rolling_percentile(a, pct_window)
    bbw_pct = I.rolling_percentile(I.bollinger(df.close).width, pct_window)
    lab = np.full(len(df), UNCERTAIN, dtype=object)
    ready = (atr_pct.notna() & ax.notna() & slope.notna() & bbw_pct.notna()).to_numpy()
    hv = (atr_pct >= 0.8).to_numpy()
    tr = ((ax >= 25) & (slope >= 0.5)).to_numpy()
    rg = (ax <= 20).to_numpy()
    lv = ((atr_pct <= 0.2) & (bbw_pct <= 0.2)).to_numpy()
    for mask, name in ((lv, LOW_VOL), (rg, RANGING), (tr, TRENDING), (hv, HIGH_VOL)):   # later wins
        lab[ready & mask] = name
    return pd.Series(lab, index=df.index, name="regime")
