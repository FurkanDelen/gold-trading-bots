import numpy as np
import pandas as pd

from market_regime.detector import HIGH_VOL, RANGING, TRENDING, UNCERTAIN, detect


def _df(close, noise=0.3, seed=0):
    rng = np.random.default_rng(seed)
    c = np.asarray(close, float)
    o = np.concatenate([[c[0]], c[:-1]])
    w = np.abs(rng.normal(noise, noise / 3, len(c)))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + w, "low": np.minimum(o, c) - w, "close": c})


def test_warmup_is_uncertain():
    r = detect(_df(np.full(300, 100.0)))
    assert (r == UNCERTAIN).all()


def test_trend_range_and_volatility_are_recognised():
    rng = np.random.default_rng(1)
    # bar sizes are similar in the range and the trend, so the trend is not "high volatility"
    flat = 100 + rng.normal(0, 1.0, 700)
    trend = flat[-1] + np.cumsum(np.full(150, 0.8) + rng.normal(0, 0.1, 150))
    spike = trend[-1] + np.cumsum(rng.normal(0, 8.0, 60))
    r = detect(_df(np.concatenate([flat, trend, spike])))
    assert (r.iloc[550:690] == RANGING).mean() > 0.5
    assert (r.iloc[780:850] == TRENDING).mean() > 0.5
    assert (r.iloc[-30:] == HIGH_VOL).mean() > 0.5


def test_regime_does_not_look_ahead():
    rng = np.random.default_rng(2)
    df = _df(100 + np.cumsum(rng.normal(0, 1, 1500)))
    full, part = detect(df), detect(df.iloc[:1000])
    assert (full.iloc[:1000].values == part.values).all()
