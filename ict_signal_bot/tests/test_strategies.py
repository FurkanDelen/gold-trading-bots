import numpy as np
import pandas as pd
import pytest

from ict_signal_bot import strategies as S


def _d1(rows, start="2020-01-06"):   # Monday
    t = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame([dict(time=t[k], open=o, high=h, low=l, close=c, spread=0.3)
                         for k, (o, h, l, c) in enumerate(rows)])


def _rules(n, entry_at=None, exit_at=None, stop_atr=2.0):
    le = np.zeros(n, bool); lx = np.zeros(n, bool)
    if entry_at is not None:
        le[entry_at] = True
    if exit_at is not None:
        lx[exit_at] = True
    return S.Rules(le, lx, np.zeros(n, bool), np.zeros(n, bool), stop_atr)


def test_entry_next_open_exit_next_open_with_costs():
    rows = [(100, 101, 99, 100)] * 25 + [(100, 101, 99, 100.5), (101, 103, 100.5, 102.5),
                                         (102.5, 104, 102, 103.5), (104, 105, 103.5, 104.5)]
    df = _d1(rows)
    tr = S.simulate_positions(df, _rules(len(df), entry_at=25, exit_at=27), allow_short=False, swap=False)
    assert len(tr) == 1
    t = tr[0]
    assert t["entry"] == 101 and t["exit"] == 104 and t["why"] == "exit"
    risk = 2.0 * S._atr(df.high.values, df.low.values, df.close.values, 20)[25]
    assert t["r"] == pytest.approx((104 - 101 - 0.3) / risk)


def test_gap_through_stop_fills_at_open():
    rows = [(100, 101, 99, 100)] * 25 + [(100, 101, 99, 100), (100, 100.5, 99.5, 100), (90, 91, 89, 90)]
    df = _d1(rows)
    tr = S.simulate_positions(df, _rules(len(df), entry_at=25), allow_short=False, swap=False)
    assert tr[0]["why"] == "stop" and tr[0]["exit"] == 90          # worse than the stop: gap


def test_swap_counts_wednesday_triple():
    rows = [(100, 100.2, 99.8, 100)] * 30
    df = _d1(rows)                                  # entry Tue bar 26? compute from dates below
    tr = S.simulate_positions(df, _rules(len(df), entry_at=20, exit_at=25), allow_short=False, swap=True)
    t = tr[0]
    held = pd.to_datetime(df.time[21:26])          # bars 21..25 held overnight
    nights = sum(3 if d.dayofweek == 2 else 1 for d in held)
    risk = 2.0 * S._atr(df.high.values, df.low.values, df.close.values, 20)[20]
    assert t["swap_r"] == pytest.approx(S.SWAP_LONG * 100 * nights / risk)


def test_no_reentry_on_stop_bar():
    # entry signal at 24 -> long from bar 25 open; bar 26 hits the stop.
    # A fresh signal at 25 would enter at bar 26's open, which happened BEFORE that stop: must be skipped.
    rows = [(100, 101, 99, 100)] * 25 + [(100, 101, 99, 100), (100, 100.2, 90, 91), (91, 92, 90.5, 91)]
    df = _d1(rows)
    le = np.zeros(len(df), bool); le[24] = le[25] = True
    tr = S.simulate_positions(df, S.Rules(le, np.zeros(len(df), bool), np.zeros(len(df), bool),
                                          np.zeros(len(df), bool), 2.0), allow_short=False, swap=False)
    assert len(tr) == 1 and tr[0]["why"] == "stop"


def test_donchian_has_no_lookahead():
    path = S.config.DATA_DIR / "GOLD_D1.csv"
    if not path.exists():
        pytest.skip("no D1 data")
    df = S.load_d1().iloc[:3000].reset_index(drop=True)
    full = S.simulate_positions(df, S.donchian(df, 55, 20), True)
    part = S.simulate_positions(df.iloc[:2000].reset_index(drop=True),
                                S.donchian(df.iloc[:2000].reset_index(drop=True), 55, 20), True)
    closed_full = [x["time"] for x in full if pd.Timestamp(x["time"]) < df.time[1900]]
    closed_part = [x["time"] for x in part if pd.Timestamp(x["time"]) < df.time[1900]]
    assert closed_full == closed_part
