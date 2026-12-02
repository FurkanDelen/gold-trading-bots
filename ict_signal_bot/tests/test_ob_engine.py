import pandas as pd
import pytest

from ict_signal_bot.ob_engine import OBParams, find_ob_signals
from ict_signal_bot.ob_backtest import run_ob

P = OBParams(min_spread=0.0)


def _df(rows, start="2020-01-06 02:00"):
    t0 = pd.Timestamp(start)
    return pd.DataFrame([dict(time=t0 + pd.Timedelta(hours=k), open=o, high=h, low=l, close=c, spread=0.0)
                         for k, (o, h, l, c) in enumerate(rows)])


def _bull_ob_rows():
    rows = [(100, 100.5, 99.5, 100)] * 20
    rows += [(100, 102, 99.8, 101.5),    # swing high 102 (index 20)
             (101.5, 101.6, 100.5, 100.8),
             (100.8, 101, 99.9, 100.2),
             (100.2, 100.4, 99.0, 99.3),  # last bearish candle = order block (index 23)
             (99.3, 100.8, 99.2, 100.7),
             (100.7, 102.6, 100.6, 102.5)]  # strong close above 102 -> BOS (index 25)
    rows += [(102.5, 103, 102.2, 102.8)] * 10
    return rows


def test_bullish_order_block_signal():
    sigs, _ = find_ob_signals(_df(_bull_ob_rows()), P)
    assert len(sigs) == 1
    s = sigs[0]
    assert s.direction == "LONG" and s.idx == 25 and s.meta["ob_idx"] == 23
    assert s.entry == pytest.approx(100.4)            # OB high
    assert s.sl < 99.0 and s.tp == pytest.approx(s.entry + P.rr * s.risk)


def test_bearish_is_mirror():
    m = [(200 - o, 200 - l, 200 - h, 200 - c) for o, h, l, c in _bull_ob_rows()]
    long_s = find_ob_signals(_df(_bull_ob_rows()), P)[0][0]
    short_s = find_ob_signals(_df(m), P)[0][0]
    assert short_s.direction == "SHORT" and short_s.idx == long_s.idx
    assert short_s.entry == pytest.approx(200 - long_s.entry)
    assert short_s.sl == pytest.approx(200 - long_s.sl)


def test_mitigated_ob_is_skipped():
    rows = _bull_ob_rows()
    rows.insert(25, (100.7, 100.9, 100.3, 100.6))   # back into the OB top after closing above it
    sigs, _ = find_ob_signals(_df(rows), P)
    assert all(s.meta["ob_idx"] != 23 for s in sigs)


def test_trade_runs_without_intraday_flat():
    rows = _bull_ob_rows()[:26]
    rows += [(102.5, 102.6, 100.3, 100.6),    # fills at OB top 100.4
             (100.6, 101.0, 100.5, 100.9)]
    rows += [(100.9, 101.2, 100.6, 101.0)] * 30   # drifts, through several NY closes
    rows += [(101.0, 104.5, 100.9, 104.2)]        # target
    tr = run_ob(_df(rows), P)
    assert len(tr) == 1 and tr[0]["status"] == "win"


def test_no_lookahead_h1():
    from ict_signal_bot import config
    path = config.DATA_DIR / "GOLD_H1.csv"
    if not path.exists():
        pytest.skip("no cached H1 data")
    df = pd.read_csv(path, parse_dates=["time"])
    df = df[df.time >= "2020-01-01"].iloc[:8000].reset_index(drop=True)
    full = find_ob_signals(df, OBParams())[0]
    for cut in (3000, 6000):
        part = find_ob_signals(df.iloc[:cut].reset_index(drop=True), OBParams())[0]
        assert [(s.idx, s.direction) for s in part] == [(s.idx, s.direction) for s in full if s.idx < cut]
