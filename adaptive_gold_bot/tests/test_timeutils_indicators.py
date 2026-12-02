import numpy as np
import pandas as pd
import pytest

from data import timeutils as T
from strategies import indicators as I


def test_server_to_utc_handles_us_dst():
    s = pd.Series(pd.to_datetime(["2026-01-15 10:00", "2026-07-15 10:00"]))
    utc = T.server_to_utc(s)
    assert list(utc) == [pd.Timestamp("2026-01-15 08:00"), pd.Timestamp("2026-07-15 07:00")]


def test_london_open_moves_in_the_us_uk_dst_gap():
    # 2026: US DST starts Mar 8, UK BST starts Mar 29. London 08:00 is NY 03:00 normally,
    # but NY 04:00 between Mar 8 and Mar 29.
    s = pd.Series(pd.to_datetime(["2026-03-02 10:00", "2026-03-16 11:00", "2026-04-06 10:00"]))
    lon = T.server_to_london(s)
    assert [x.hour for x in lon] == [8, 8, 8]
    assert [x.hour for x in T.server_to_ny(s)] == [3, 4, 3]


def test_dst_boundaries():
    ny = pd.Series(pd.to_datetime(["2026-03-08 01:59", "2026-03-08 02:00", "2026-11-01 01:59", "2026-11-01 02:00"]))
    assert list(T.us_dst(ny)) == [False, True, True, False]


def _df(n=300, seed=1):
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(0, 1, n))
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c + rng.normal(0, .3, n),
                         "tick_volume": 100})


def test_indicators_do_not_look_ahead():
    df = _df()
    full = {"ema": I.ema(df.close, 20), "atr": I.atr(df), "adx": I.adx(df).adx, "rsi": I.rsi(df.close),
            "bbw": I.bollinger(df.close).width, "kc": I.keltner(df).upper}
    part = df.iloc[:200]
    cut = {"ema": I.ema(part.close, 20), "atr": I.atr(part), "adx": I.adx(part).adx, "rsi": I.rsi(part.close),
           "bbw": I.bollinger(part.close).width, "kc": I.keltner(part).upper}
    for k in full:
        assert np.allclose(full[k].iloc[:200].values, cut[k].values, equal_nan=True), k


def test_rsi_extremes():
    up = pd.Series(np.arange(1, 60, dtype=float))
    assert I.rsi(up).iloc[-1] > 99


def test_adx_strong_trend_high():
    t = np.arange(300, dtype=float)
    df = pd.DataFrame({"open": t, "high": t + 0.5, "low": t - 0.5, "close": t + 0.4})
    a = I.adx(df)
    assert a.adx.iloc[-1] > 50 and a.pdi.iloc[-1] > a.mdi.iloc[-1]


def test_swing_points():
    df = pd.DataFrame({"high": [1, 2, 5, 2, 1, 1, 1], "low": [0, 1, 4, 1, 0, -2, 0]})
    sh, sl = I.swing_points(df, 2, 1)
    assert sh[2] and not sh[3] and sl[5]
