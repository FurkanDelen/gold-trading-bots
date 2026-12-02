"""Pandas indicators. Every value at bar i uses only bars <= i (no look-ahead, no repainting).
Swing points are the exception by nature: a fractal at bar k is only *known* at bar k+right,
so `swing_highs/lows` return the confirmation index too."""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return _wilder(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    """Wilder ADX with +DI / -DI."""
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    tr = _wilder(true_range(df), n)
    pdi = 100 * _wilder(plus_dm, n) / tr
    mdi = 100 * _wilder(minus_dm, n) / tr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return pd.DataFrame({"adx": _wilder(dx, n), "pdi": pdi, "mdi": mdi})


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = _wilder(d.clip(lower=0), n)
    dn = _wilder(-d.clip(upper=0), n)
    out = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    out = out.mask((dn == 0) & (up > 0), 100.0)        # only gains -> 100
    return out.mask((dn == 0) & (up == 0), 50.0)       # flat -> neutral


def bollinger(s: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(s, n)
    sd = s.rolling(n, min_periods=n).std(ddof=0)
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd,
                         "width": (2 * k * sd) / mid})


def keltner(df: pd.DataFrame, n: int = 20, k: float = 1.5) -> pd.DataFrame:
    mid = ema(df["close"], n)
    a = atr(df, n)
    return pd.DataFrame({"mid": mid, "upper": mid + k * a, "lower": mid - k * a})


def session_vwap(df: pd.DataFrame, session_key: pd.Series) -> pd.Series:
    """VWAP anchored at each session start, weighted by tick volume (MT5 has no real volume
    for CFDs - a documented approximation)."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    v = df["tick_volume"].astype(float).clip(lower=1)
    g = pd.Series(session_key.to_numpy(), index=df.index)
    return (tp * v).groupby(g).cumsum() / v.groupby(g).cumsum()


def rolling_percentile(s: pd.Series, n: int) -> pd.Series:
    """Percentile rank (0-1) of the current value within the last n values (inclusive)."""
    return s.rolling(n, min_periods=n).apply(lambda w: (w[:-1] < w[-1]).mean(), raw=True)


def swing_points(df: pd.DataFrame, left: int = 2, right: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Boolean arrays: is_swing_high[k], is_swing_low[k] (fractals). Known only at k + right."""
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    n = len(h)
    sh, sl = np.zeros(n, bool), np.zeros(n, bool)
    for k in range(left, n - right):
        win_h = h[k - left:k + right + 1]
        win_l = l[k - left:k + right + 1]
        sh[k] = h[k] == win_h.max() and (win_h == h[k]).sum() == 1
        sl[k] = l[k] == win_l.min() and (win_l == l[k]).sum() == 1
    return sh, sl
