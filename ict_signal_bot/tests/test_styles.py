import json

import numpy as np
import pandas as pd
import pytest

from ict_signal_bot import styles as St


@pytest.fixture(autouse=True)
def fake_meta(monkeypatch):
    monkeypatch.setattr(St, "META", {"TEST": {"usd_per_price_move_001lot": 1.0, "spread_pts": 0, "point": 0.01}})


def _df(rows, start="2020-01-06 07:00"):   # server 07:00 = NY 00:00
    t0 = pd.Timestamp(start)
    return pd.DataFrame([dict(time=t0 + pd.Timedelta(hours=k), open=o, high=h, low=l, close=c, spread=0.1)
                         for k, (o, h, l, c) in enumerate(rows)])


def test_run_long_stop_at_stop_price_and_costs():
    df = _df([(100, 101, 99, 100)] * 30 + [(100, 100.2, 95, 96)] * 2)
    sig = np.zeros(len(df), int); sig[29] = 1
    tr = St._run("TEST", df, "2020-01-01", sig, lambda k, d: False, lambda i: 2.0, lambda i, d, e: None,
                 lambda e: True, lambda k: False)
    t = tr[0]
    entry = 100 + 0.1
    assert t["r"] == pytest.approx(((entry - 2.0) - entry - 0.05) / 2.0)   # -1R minus half-spread slippage


def test_run_exit_signal_fills_next_open():
    df = _df([(100, 101, 99, 100)] * 30 + [(100, 102, 99.9, 101.5), (101.8, 102, 101, 101.5)])
    sig = np.zeros(len(df), int); sig[28] = 1
    tr = St._run("TEST", df, "2020-01-01", sig, lambda k, d: k == 30, lambda i: 5.0, lambda i, d, e: None,
                 lambda e: True, lambda k: False)
    assert len(tr) == 1
    assert tr[0]["usd"] == pytest.approx(101.8 - 100.1 - 0.05)


def test_run_gap_through_short_stop():
    df = _df([(100, 101, 99, 100)] * 30 + [(100, 100.5, 99.5, 100), (106, 107, 105, 106)])
    sig = np.zeros(len(df), int); sig[29] = -1
    tr = St._run("TEST", df, "2020-01-01", sig, lambda k, d: False, lambda i: 2.0, lambda i, d, e: None,
                 lambda e: True, lambda k: False)
    assert tr[0]["r"] < -2.5          # filled at the gapped open (106.1), worse than the stop
