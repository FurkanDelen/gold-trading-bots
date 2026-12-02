from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from ict_signal_bot import config
from ict_signal_bot.backtest import simulate_one
from ict_signal_bot.engine import Signal, find_signals, prepare

P = config.DEFAULT_PARAMS


def _flat_day_bars(start_server: pd.Timestamp, n: int) -> list[dict]:
    return [dict(time=start_server + pd.Timedelta(minutes=5 * k), open=100.0, high=100.5,
                 low=99.5, close=100.0, spread=0.0) for k in range(n)]


def _long_setup_df() -> pd.DataFrame:
    # Day 1 starts NY 18:00 = server 01:00. Two flat trading days, then a London setup.
    t0 = pd.Timestamp("2026-01-05 01:00")
    bars = _flat_day_bars(t0, 288)                       # full previous trading day
    day2 = t0 + pd.Timedelta(days=1)
    bars += _flat_day_bars(day2, 102)                    # up to NY 02:30
    t = bars[-1]["time"]

    def add(o, h, l, c):
        nonlocal t
        t = t + pd.Timedelta(minutes=5)
        bars.append(dict(time=t, open=o, high=h, low=l, close=c, spread=0.0))

    add(100.0, 101.0, 99.9, 100.2)    # swing high 101
    add(100.2, 100.4, 99.8, 100.0)
    add(100.0, 100.2, 99.6, 99.7)
    add(99.7, 99.8, 99.0, 99.3)       # sweep of PDL / Asia low (99.5)
    add(99.3, 99.9, 99.25, 99.85)
    add(99.85, 101.6, 99.95, 101.5)   # displacement, closes above 101 -> MSS
    for _ in range(30):
        add(101.5, 101.9, 101.4, 101.6)
    return pd.DataFrame(bars)


def _mirror(df: pd.DataFrame) -> pd.DataFrame:
    m = df.copy()
    m["open"], m["close"] = 200 - df["open"], 200 - df["close"]
    m["high"], m["low"] = 200 - df["low"], 200 - df["high"]
    return m


def test_long_setup_detected():
    sigs = find_signals(_long_setup_df(), P)
    assert len(sigs) == 1
    s = sigs[0]
    assert s.direction == "LONG" and s.killzone == "Londra"
    assert s.sl < 99.0 < s.entry < 101.5
    assert s.tp == pytest.approx(s.entry + P.rr * (s.entry - s.sl))


def test_short_is_exact_mirror():
    long_sig = find_signals(_long_setup_df(), P)[0]
    short_sig = find_signals(_mirror(_long_setup_df()), P)[0]
    assert short_sig.direction == "SHORT" and short_sig.idx == long_sig.idx
    assert short_sig.entry == pytest.approx(200 - long_sig.entry)
    assert short_sig.sl == pytest.approx(200 - long_sig.sl)
    assert short_sig.tp == pytest.approx(200 - long_sig.tp)


def test_no_signal_outside_killzone():
    df = _long_setup_df()
    df["time"] = df["time"] + pd.Timedelta(hours=8) * (df.index >= 390)  # push setup to NY ~10:30+
    df = df.sort_values("time").reset_index(drop=True)
    assert all(s.killzone in ("Londra", "NY AM") for s in find_signals(df, P))


def test_no_lookahead_on_real_data():
    path = config.DATA_DIR / "GOLD_M5.csv"
    if not path.exists():
        pytest.skip("no cached MT5 data")
    df = pd.read_csv(path, parse_dates=["time"]).iloc[:30000]
    p = replace(P, levels="session+swing")
    full = [s for s in find_signals(df, p)]
    for cut in (12000, 20000, 27000):
        part = find_signals(df.iloc[:cut].reset_index(drop=True), p)
        expect = [s for s in full if s.idx < cut]
        assert [(s.idx, s.direction, round(s.entry, 6)) for s in part] == \
               [(s.idx, s.direction, round(s.entry, 6)) for s in expect]


def _sim_df(rows):
    base = pd.Timestamp("2026-01-06 15:00")   # NY 08:00
    return pd.DataFrame([dict(time=base + pd.Timedelta(minutes=5 * k), open=o, high=h, low=l,
                              close=c, spread=s) for k, (o, h, l, c, s) in enumerate(rows)])


def _sig(direction="LONG", entry=100.0, sl=99.0, tp=102.0):
    return Signal(idx=0, time=pd.Timestamp("2026-01-06"), direction=direction, entry=entry, sl=sl,
                  tp=tp, risk=abs(entry - sl), killzone="NY AM", level="x", sweep_price=sl,
                  fvg_low=entry, fvg_high=entry)


@pytest.mark.parametrize("rows,status,r", [
    ([(101, 101, 101, 101, 0), (101, 101, 99.9, 100.5, 0), (100.5, 102.1, 100.4, 102, 0)], "win", 2.0),
    ([(101, 101, 101, 101, 0), (101, 101, 99.9, 100.5, 0), (100.5, 100.6, 98.9, 99, 0)], "loss", -1.0),
    ([(101, 101, 101, 101, 0), (101, 101, 98.5, 99, 0)], "loss", -1.0),                 # fill+stop same bar
    ([(101, 101, 101, 101, 0), (101, 101, 99.9, 100.5, 0), (100.5, 102.5, 98.5, 100, 0)], "loss", -1.0),
    ([(101, 101, 101, 101, 0), (101, 102.2, 100.5, 102, 0)], "cancelled", 0.0),         # target before fill
    ([(101, 101, 101, 101, 0), (101, 101, 99.95, 100.5, 0.1)], "pending", 0.0),          # ask 100.05 > entry
])
def test_simulate_long(rows, status, r):
    res = simulate_one(_sig(), prepare(_sim_df(rows)), P)
    assert res["status"] == status and res["r"] == pytest.approx(r)


def test_simulate_short_uses_ask_for_stop():
    rows = [(99, 99, 99, 99, 0), (99, 100.1, 99, 99.5, 0), (99.5, 100.95, 99.4, 100.5, 0.1)]
    res = simulate_one(_sig("SHORT", entry=100.0, sl=101.0, tp=98.0), prepare(_sim_df(rows)), P)
    assert res["status"] == "loss"


def test_breakeven_after_1r():
    p = replace(P, be_at_r=1.0)
    rows = [(101, 101, 101, 101, 0), (101, 101, 99.9, 100.5, 0), (100.5, 101.2, 100.4, 101, 0),
            (101, 101.1, 99.9, 100, 0)]
    res = simulate_one(_sig(), prepare(_sim_df(rows)), p)
    assert res["status"] == "be" and res["r"] == pytest.approx(0.0)


def test_partial_then_target():
    p = replace(P, partial_at_r=1.0, partial_frac=0.5)
    rows = [(101, 101, 101, 101, 0), (101, 101, 99.9, 100.5, 0), (100.5, 101.2, 100.4, 101, 0),
            (101, 102.5, 100.8, 102.3, 0)]
    res = simulate_one(_sig(), prepare(_sim_df(rows)), p)
    assert res["status"] == "win" and res["r"] == pytest.approx(0.5 * 1.0 + 0.5 * 2.0)


def test_partial_then_breakeven():
    p = replace(P, partial_at_r=1.0, partial_frac=0.5)
    rows = [(101, 101, 101, 101, 0), (101, 101, 99.9, 100.5, 0), (100.5, 101.2, 100.4, 101, 0),
            (101, 101.1, 99.5, 99.8, 0)]
    res = simulate_one(_sig(), prepare(_sim_df(rows)), p)
    assert res["status"] == "partial" and res["r"] == pytest.approx(0.5)


def test_expiry_cancels():
    rows = [(101, 101.5, 100.5, 101, 0)] * (P.expiry_bars + 3)
    res = simulate_one(_sig(), prepare(_sim_df(rows)), P)
    assert res["status"] == "cancelled"
