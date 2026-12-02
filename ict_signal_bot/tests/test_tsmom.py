import numpy as np
import pandas as pd

from ict_signal_bot import tsmom as T


def _setup(monkeypatch, prices):
    idx = pd.bdate_range("2012-01-02", periods=len(prices))
    df = pd.DataFrame({"open": prices, "close": prices, "spread": 0.01}, index=idx)
    monkeypatch.setattr(T, "MARKETS", ["A"])
    monkeypatch.setattr(T, "daily", lambda s: df.copy())
    monkeypatch.setattr(T, "meta", lambda s: {"bid": 100.0, "swap_mode": 1, "point": 0.01,
                                              "swap_long": -1.0, "swap_short": 0.5, "spread_pts": 1})
    monkeypatch.setattr(T, "IS_END", "2016-01-01")
    return idx


def test_no_lookahead(monkeypatch):
    rng = np.random.default_rng(0)
    base = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, 2500)))
    idx = _setup(monkeypatch, base)
    p1, _ = T.build("VBLEND", True)
    changed = base.copy()
    changed[2000:] *= 1.5                      # rewrite the future
    _setup(monkeypatch, changed)
    p2, _ = T.build("VBLEND", True)
    cut = idx[1999]
    assert np.allclose(p1[p1.index <= cut].values, p2[p2.index <= cut].values)


def test_uptrend_is_long_and_profitable(monkeypatch):
    prices = 100 * np.exp(np.arange(2500) * 0.0005)
    _setup(monkeypatch, prices)
    p, info = T.build("V12", False)
    assert p[p.index >= "2013-06-01"].sum() > 0
