import math

import numpy as np
import pandas as pd
import pytest

from backtesting import engine as E
from backtesting import execution_model as X
from backtesting.execution_model import CostModel
from backtesting.performance_metrics import metrics
from risk.risk_manager import SymbolSpec, position_size
from strategies.base_strategy import Signal, prepare

CM = CostModel()


def _df(rows, start="2026-01-05 10:00", freq="1h", spread=0.3):
    t = pd.date_range(start, periods=len(rows), freq=freq)
    d = pd.DataFrame([dict(time=t[k], open=o, high=h, low=l, close=c, tick_volume=1, spread=spread)
                      for k, (o, h, l, c) in enumerate(rows)])
    return prepare(d, "H1")


def _sig(direction=1, stop=95.0, order="market", price=None, rr=2.0, idx=0, df=None, **kw):
    return Signal(strategy="T", idx=idx, time=df.time.iat[idx], direction=direction, order=order, stop=stop,
                  price=price, rr=rr, **kw)


def _run(df, sigs, **kw):
    return E.run(df, sigs, E.BacktestConfig(**kw))


def test_market_long_fills_at_ask_and_hits_target():
    df = _df([(100, 100.5, 99.5, 100), (100, 101, 99.8, 100.8), (100.8, 102, 100.5, 101.5), (101.5, 120, 101, 119)])
    res = _run(df, [_sig(df=df)])
    t = res["trades"][0]
    fill = 100 + 0.3 + 0.1
    assert t["entry"] == pytest.approx(fill)
    assert t["exit_reason"] == "tp" and t["exit"] == pytest.approx(fill + 2 * (fill - 95))
    lots = math.floor(10_000 * 0.005 / ((fill - 95) * 100) / 0.001) * 0.001
    assert t["lots"] == pytest.approx(lots) and t["r"] == pytest.approx(2.0, rel=1e-6)


def test_stop_wins_when_stop_and_target_in_same_bar():
    df = _df([(100, 100.5, 99.5, 100), (100, 100.5, 99.8, 100), (100, 130, 90, 100)])
    t = _run(df, [_sig(df=df)])["trades"][0]
    assert t["exit_reason"] == "stop" and t["exit"] == pytest.approx(95 - 0.1)


def test_gap_through_stop_fills_at_open():
    df = _df([(100, 100.5, 99.5, 100), (100, 100.5, 99.8, 100), (90, 91, 89, 90)])
    t = _run(df, [_sig(df=df)])["trades"][0]
    assert t["exit"] == pytest.approx(90 - 0.1) and t["r"] < -1.5


def test_short_exits_on_the_ask():
    df = _df([(100, 100.5, 99.5, 100), (100, 100.5, 99.8, 100), (100, 104.8, 99, 104)])
    t = _run(df, [_sig(direction=-1, stop=105.0, df=df)])["trades"][0]
    assert t["exit_reason"] == "stop" and t["exit"] == pytest.approx(105 + 0.1)   # ask high 105.1 >= stop
    assert t["entry"] == pytest.approx(100 - 0.1)


def test_no_target_on_fill_bar():
    df = _df([(100, 100.5, 99.5, 100), (100, 130, 99.8, 129), (129, 129, 128, 128)])
    t = _run(df, [_sig(df=df)])["trades"][0]
    assert t["exit_reason"] == "tp" and pd.Timestamp(t["exit_time"]) == df.time.iat[2]


def test_limit_order_fill_and_expiry():
    rows = [(100, 100.5, 99.5, 100)] + [(100, 100.5, 99.9, 100)] * 5 + [(100, 100.5, 98.0, 99)]
    df = _df(rows)
    res = _run(df, [_sig(order="limit", price=99.0, stop=97.0, expiry_bars=3, df=df)])
    assert res["trades"] == [] and res["skipped"]["expired"] == 1
    res = _run(df, [_sig(order="limit", price=99.0, stop=97.0, expiry_bars=10, df=df)])
    assert res["trades"][0]["entry"] == pytest.approx(99.0)


def test_position_size_rounding_and_min_lot():
    spec = SymbolSpec()
    assert position_size(10_000, 0.5, 100, 95, spec) == pytest.approx(0.1)
    assert position_size(200, 0.5, 100, 90, spec) == 0.0        # 0.01 lot would risk 10$ > 1$
    df = _df([(100, 100.5, 99.5, 100), (100, 101, 99.8, 100.8)])
    res = _run(df, [_sig(df=df, stop=90)], initial_equity=200)
    assert res["trades"] == [] and res["skipped"]["size_below_min"] == 1


def test_swap_nights_triple_wednesday():
    assert X.swap_nights(pd.Timestamp("2026-01-05 10:00"), pd.Timestamp("2026-01-08 10:00"), CM) == 5
    assert X.swap_nights(pd.Timestamp("2026-01-05 10:00"), pd.Timestamp("2026-01-05 22:00"), CM) == 0
    assert X.swap_cost(1, 0.1, 5, CM) == pytest.approx(-69.5 * 0.01 * 100 * 0.1 * 5)


def test_daily_loss_and_streak_lock():
    rows = []
    for _ in range(4):
        rows += [(100, 100.5, 99.5, 100), (100, 100.5, 99.8, 100), (100, 100.2, 94, 95)]
    df = _df(rows, start="2026-01-05 02:00")
    sigs = [_sig(df=df, idx=k * 3) for k in range(4)]
    res = _run(df, sigs)
    assert len(res["trades"]) == 3 and res["skipped"]["risk_locked"] == 1
    assert _run(df, sigs, risk_locks=False)["skipped"]["risk_locked"] == 0


def test_session_flat_and_signal_exit():
    df = _df([(100, 100.5, 99.5, 100)] * 8, start="2026-01-05 14:00")    # NY 07:00 ...
    t = _run(df, [_sig(df=df, flat_ny_minute=600)])["trades"][0]         # flat at NY 10:00 = server 17:00
    assert t["exit_reason"] == "session_flat" and pd.Timestamp(t["exit_time"]).hour == 17
    ex = np.zeros(len(df), bool); ex[3] = True
    t = E.run(df, [_sig(df=df)], E.BacktestConfig(), exit_long=ex)["trades"][0]
    assert t["exit_reason"] == "signal_exit" and pd.Timestamp(t["exit_time"]) == df.time.iat[4]


def test_busy_signals_are_not_duplicated():
    df = _df([(100, 100.5, 99.5, 100)] * 6)
    res = _run(df, [_sig(df=df, idx=0), _sig(df=df, idx=2)])
    assert len(res["trades"]) == 1 and res["skipped"]["busy"] == 1


def test_metrics_values():
    tr = [{"pnl": 100.0, "r": 2.0, "exit_time": "2026-01-06", "entry_time": "2026-01-05", "swap": 0, "exit_reason": "tp"},
          {"pnl": -50.0, "r": -1.0, "exit_time": "2026-01-08", "entry_time": "2026-01-07", "swap": 0, "exit_reason": "stop"},
          {"pnl": -50.0, "r": -1.0, "exit_time": "2026-01-09", "entry_time": "2026-01-08", "swap": 0, "exit_reason": "stop"}]
    m = metrics(tr, 10_000, pd.Timestamp("2026-01-01"), pd.Timestamp("2026-02-01"))
    assert m["net_profit"] == 0 and m["profit_factor"] == pytest.approx(1.0) and m["win_rate_pct"] == pytest.approx(33.3)
    assert m["max_drawdown_pct"] == pytest.approx(100 / 10_100 * 100, rel=1e-3) and not m["reliable"]
    assert m["monthly_pnl"] == {"2026-01": 0.0} and m["months_positive_pct"] == 0.0
    assert m["sharpe"] is not None and m["sortino"] is not None
