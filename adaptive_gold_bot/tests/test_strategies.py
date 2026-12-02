"""Strategy tests: entry rules on synthetic data, signal sanity and no look-ahead on real data."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from config import settings
from config.loader import strategy_params
from strategies.base_strategy import Signal, align, prepare
from strategies.breakout import Breakout
from strategies.macro_filter import MacroFilter
from strategies.mean_reversion import MeanReversion
from strategies.registry import build_all
from strategies.session_breakout import SessionBreakout
from strategies.trend_following import TrendFollowing
from strategies.volatility_squeeze import VolatilitySqueeze

TFS = ("M5", "M15", "H1", "H4", "D1")


# ---------------------------------------------------------------- helpers
def _frame(close, start="2024-01-08 01:00", freq="1h", spread=0.3, rng=0.5):
    close = np.asarray(close, float)
    t = pd.date_range(start, periods=len(close), freq=freq)
    o = np.concatenate([[close[0]], close[:-1]])
    return pd.DataFrame({"time": t, "open": o, "high": np.maximum(o, close) + rng, "low": np.minimum(o, close) - rng,
                         "close": close, "tick_volume": 100, "spread": spread})


def _real(start="2025-08-01", end="2026-01-01") -> dict[str, pd.DataFrame]:
    out = {}
    for tf in TFS:
        p = settings.DATA_DIR / f"GOLD_{tf}.csv"
        if not p.exists():
            pytest.skip("historical data not downloaded (run phase1_data_check.py)")
        df = pd.read_csv(p, parse_dates=["time"])
        warm = pd.Timestamp(start) - pd.Timedelta(days=120 if tf != "D1" else 400)
        out[tf] = prepare(df[(df.time >= warm) & (df.time < end)], tf)
    dxy = settings.DATA_DIR / "USDX-DEC26_D1.csv"
    if dxy.exists():
        out["DXY_D1"] = pd.read_csv(dxy, parse_dates=["time"])
    return out


def _key(s: Signal):
    return (str(s.time), s.direction, s.order, round(s.stop, 4), None if s.price is None else round(s.price, 4))


# ---------------------------------------------------------------- multi-timeframe alignment
def test_align_uses_only_closed_higher_timeframe_bars():
    h1 = prepare(_frame(np.arange(10.0), freq="1h"), "H1")
    m5 = prepare(_frame(np.arange(120.0), freq="5min"), "M5")
    v = align(h1, h1.close, m5)
    # the M5 bar closing at 01:55 must not see the H1 bar 01:00-02:00; the one closing at 02:00 does
    t = m5.close_time
    assert np.isnan(v[t == pd.Timestamp("2024-01-08 01:55")]).all()
    assert v[t == pd.Timestamp("2024-01-08 02:00")][0] == h1.close.iat[0]


# ---------------------------------------------------------------- synthetic entry rules
def test_A_trend_following_long_on_breakout_in_uptrend():
    rng = np.random.default_rng(0)
    c = 100 + np.cumsum(np.full(400, 0.3) + rng.normal(0, 0.05, 400))
    c[300:310] -= np.linspace(0, 3, 10)          # small dip, then new high
    d = {"H1": prepare(_frame(c), "H1")}
    sigs = TrendFollowing(strategy_params("A_trend_following")).generate(d)
    assert sigs and all(s.direction == 1 for s in sigs)
    s = sigs[-1]
    assert s.order == "market" and s.stop < d["H1"].close.iat[s.idx] and s.rr == 2.0 and "ADX" in s.reason


def test_A_exit_when_trend_flips():
    c = np.concatenate([np.linspace(100, 200, 400), np.linspace(200, 120, 300)])
    d = {"H1": prepare(_frame(c), "H1")}
    ex_long, ex_short = TrendFollowing(strategy_params("A_trend_following")).exit_flags(d)
    assert not ex_long[350] and ex_long[-1] and ex_short[350]


def test_B_breakout_first_close_above_previous_day_high():
    day1 = [100.0] * 24                           # flat day, PDH = 100.5
    day2 = [100.0] * 10 + [101.5] + [101.6] * 13  # first close above PDH at index 34
    df = _frame(day1 + day2, start="2024-01-07 18:00")   # server 18:00 Sunday? keeps days aligned
    d = {"H1": prepare(df, "H1")}
    p = strategy_params("B_breakout") | {"min_bar_range_atr": 0.0, "min_close_beyond_atr": 0.0}
    sigs = Breakout(p).generate(d)
    longs = [s for s in sigs if s.direction == 1]
    assert len(longs) == 1 and "PDH" in longs[0].reason
    assert longs[0].stop < 100.5


def test_D_mean_reversion_long_after_close_back_inside_band():
    rng = np.random.default_rng(3)
    c = 100 + rng.normal(0, 0.05, 200)            # quiet range
    c[150] = 98.0                                 # stretched below the band
    c[151] = 99.3                                 # closes back inside, below the middle band
    df = _frame(c, freq="15min", rng=0.05)
    d = {"M15": prepare(df, "M15")}
    p = strategy_params("D_mean_reversion") | {"vwap_dev_atr": 0.0, "adx_max": 101, "adx_disable": 101,
                                               "min_rr": 0.0}
    sigs = MeanReversion(p).generate(d)
    s = [x for x in sigs if x.idx == 151]
    assert s and s[0].direction == 1 and s[0].tp > 99.3 and s[0].stop < 98.0
    # with the default min_rr the same setup is rejected (reward too small vs risk)
    assert not [x for x in MeanReversion(p | {"min_rr": 1.0}).generate(d) if x.idx == 151]


def test_E_london_range_uses_london_clock_during_dst_gap():
    # 2026-03-16: US on DST, UK not yet -> London 08:00 = NY 04:00 = server 11:00
    t = pd.date_range("2026-03-16 01:00", "2026-03-16 22:00", freq="15min")
    c = np.full(len(t), 100.0)
    df = pd.DataFrame({"time": t, "open": c, "high": c + 0.2, "low": c - 0.2, "close": c, "tick_volume": 1, "spread": .3})
    rng_end = df.index[df.time == pd.Timestamp("2026-03-16 12:00")][0]   # London 09:00
    df.loc[rng_end + 1, ["close", "high"]] = [101.0, 101.1]              # breakout bar after the range
    d = {"M15": prepare(df, "M15")}
    p = strategy_params("E_session_breakout") | {"min_range_atr": 0.0, "max_range_atr": 99}
    sigs = SessionBreakout(p).generate(d)
    lon = [s for s in sigs if "london" in s.reason]
    assert lon and lon[0].idx == rng_end + 1 and lon[0].direction == 1
    assert lon[0].stop == pytest.approx(99.8) and lon[0].flat_ny_minute == 720


def test_G_squeeze_release_long():
    rng = np.random.default_rng(5)
    c = np.concatenate([100 + rng.normal(0, 1.0, 100), 100 + rng.normal(0, 0.05, 40), [101, 103, 106, 110]])
    df = _frame(c, rng=0.1)
    d = {"H1": prepare(df, "H1")}
    sigs = VolatilitySqueeze(strategy_params("G_volatility_squeeze")).generate(d)
    assert any(s.direction == 1 and s.idx >= 140 for s in sigs)


def test_H_filter_disabled_without_dxy_passes_base_signals():
    rng = np.random.default_rng(0)
    c = 100 + np.cumsum(np.full(400, 0.3) + rng.normal(0, 0.05, 400))
    h1 = prepare(_frame(c), "H1")
    d1 = prepare(_frame(c[::24], freq="1D"), "D1")
    base = TrendFollowing(strategy_params("A_trend_following"))
    h = MacroFilter(strategy_params("H_macro_filter"), base=base)
    a = base.generate({"H1": h1, "D1": d1})
    b = h.generate({"H1": h1, "D1": d1})
    assert len(a) == len(b) and all("filter disabled" in s.reason for s in b)


# ---------------------------------------------------------------- real data: sanity + no look-ahead
@pytest.fixture(scope="module")
def real():
    return _real()


@pytest.fixture(scope="module")
def strategies():
    return build_all()


def test_all_eight_strategies_registered(strategies):
    assert len(strategies) == 8


@pytest.mark.parametrize("name", ["A_trend_following", "B_breakout", "C_trend_pullback", "D_mean_reversion",
                                  "E_session_breakout", "F_liquidity_sweep", "G_volatility_squeeze",
                                  "H_macro_filter"])
def test_real_data_signals_are_sane_and_do_not_look_ahead(name, strategies, real):
    st = strategies[name]
    sigs = st.generate(real)
    assert len(sigs) > 0, f"{name} produced zero signals in 5 months"
    prim = real[st.primary_tf]
    for s in sigs:
        assert s.direction in (1, -1) and s.reason
        ref = prim.close.iat[s.idx] if s.order == "market" else s.price
        assert (ref - s.stop) * s.direction > 0, f"{name}: stop on the wrong side"
    # truncate every timeframe at a cut-off and compare earlier signals
    cut = pd.Timestamp("2025-11-01")
    trunc = {k: (v[v.time < cut].reset_index(drop=True) if "close_time" in v else v[v.time < cut])
             for k, v in real.items()}
    early_full = [_key(s) for s in sigs if s.time < cut - pd.Timedelta(hours=6)]
    early_trunc = [_key(s) for s in st.generate(trunc) if s.time < cut - pd.Timedelta(hours=6)]
    assert early_full == early_trunc, f"{name}: signals changed when future data was removed"


def test_liquidity_sweep_is_symmetric(strategies, real):
    m = {k: v.copy() for k, v in real.items() if k == "M15"}
    d = m["M15"]
    flipped = d.copy()
    flipped["open"], flipped["close"] = 10000 - d.open, 10000 - d.close
    flipped["high"], flipped["low"] = 10000 - d.low, 10000 - d.high
    a = strategies["F_liquidity_sweep"].generate({"M15": d})
    b = strategies["F_liquidity_sweep"].generate({"M15": flipped})
    assert [(s.time, s.direction) for s in a] == [(s.time, -s.direction) for s in b]
