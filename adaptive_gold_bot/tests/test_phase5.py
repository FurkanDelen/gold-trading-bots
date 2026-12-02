"""Phase 5: adaptive engine, extra risk controls, Telegram formatting, paper loop replay."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

import main as paper
from adaptive.engine import AdaptiveEngine, load_config
from backtesting.engine import BacktestConfig, run
from notifications import telegram_bot as tg
from risk.risk_manager import DrawdownLock, entry_block_reason
from strategies.base_strategy import Signal
from tests.test_strategies import _real


# ---------------------------------------------------------------- risk controls
def test_drawdown_lock():
    d = DrawdownLock(10.0)
    assert not d.update(10_000) and not d.update(11_000) and not d.update(10_000)
    assert d.update(9_900) and d.update(12_000)          # stays locked (manual reset only)


def test_entry_filters(tmp_path):
    f = {"max_spread_usd": 1.0, "blocked_ny_minutes": [[990, 1110]], "emergency_stop_file": "EMERGENCY_STOP"}
    assert entry_block_reason(0.4, 600, f, tmp_path) is None
    assert entry_block_reason(1.5, 600, f, tmp_path) == "spread"
    assert entry_block_reason(0.4, 1000, f, tmp_path) == "session"
    (tmp_path / "EMERGENCY_STOP").write_text("x")
    assert entry_block_reason(0.4, 600, f, tmp_path) == "emergency_stop"


def test_backtest_drawdown_lock_blocks_entries():
    from tests.test_engine import _df, _sig
    rows = []
    for _ in range(30):
        rows += [(100, 100.5, 99.5, 100), (100, 100.5, 99.8, 100), (100, 100.2, 94, 95)]
    df = _df(rows)
    sigs = [_sig(df=df, idx=k * 3) for k in range(30)]
    res = run(df, sigs, BacktestConfig(risk_locks=False, max_dd_pct=3.0))
    assert len(res["trades"]) < 30 and res["skipped"]["dd_locked"] > 0


# ---------------------------------------------------------------- adaptive engine
@pytest.fixture(scope="module")
def real():
    return _real()


def test_only_enabled_strategies_run():
    eng = AdaptiveEngine()
    assert list(eng.strategies) == ["C_trend_pullback"] and eng.primary_tf == "M5"


def test_engine_tags_regime_and_respects_allowed_regimes(real, tmp_path):
    cfg = load_config()
    eng = AdaptiveEngine(cfg, root=tmp_path)
    sigs = eng.generate(real)
    assert sigs and all(s.meta["regime"] for s in sigs)
    only_trend = copy.deepcopy(cfg)
    only_trend["strategies"]["C_trend_pullback"]["regimes"] = ["TRENDING"]
    eng2 = AdaptiveEngine(only_trend, root=tmp_path)
    s2 = eng2.generate(real)
    assert all(s.meta["regime"] == "TRENDING" for s in s2) and len(s2) < len(sigs) and eng2.stats["regime"] > 0


def test_emergency_stop_blocks_all_signals(real, tmp_path):
    (tmp_path / "EMERGENCY_STOP").write_text("stop")
    eng = AdaptiveEngine(root=tmp_path)
    assert eng.generate(real) == [] and eng.stats["emergency_stop"] > 0


def test_conflicting_signals_are_dropped(tmp_path):
    eng = AdaptiveEngine(root=tmp_path)

    class Fake:
        primary_tf = "M5"

        def __init__(self, d):
            self.d = d

        def generate(self, data):
            m5 = data["M5"]
            return [Signal("X", 50, m5.time.iat[50], self.d, "market", 0.0 if self.d == 1 else 1e6)]

    eng.strategies = {"C_trend_pullback": Fake(1), "A_trend_following": Fake(-1)}
    eng.cfg["strategies"]["A_trend_following"]["enabled"] = True
    eng.cfg["strategies"]["A_trend_following"]["regimes"] = eng.cfg["strategies"]["C_trend_pullback"]["regimes"]
    t = pd.date_range("2026-01-05 01:00", periods=2000, freq="5min")
    c = 100 + np.cumsum(np.random.default_rng(0).normal(0, .1, len(t)))
    from strategies.base_strategy import prepare
    m5 = prepare(pd.DataFrame({"time": t, "open": c, "high": c + .2, "low": c - .2, "close": c, "spread": .3}), "M5")
    h1 = prepare(pd.DataFrame({"time": t[::12], "open": c[::12], "high": c[::12] + 1, "low": c[::12] - 1,
                               "close": c[::12], "spread": .3}), "H1")
    out = eng.generate({"M5": m5, "H1": h1})
    assert out == [] and eng.stats["conflict"] == 2


# ---------------------------------------------------------------- telegram
def test_telegram_without_credentials_returns_false(monkeypatch):
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JARVIS_TELEGRAM_BOT_TOKEN", "JARVIS_TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    assert tg.send("hi") is False


def test_signal_message_has_levels():
    s = Signal("C_trend_pullback", 0, pd.Timestamp("2026-01-05 10:00"), 1, "market", 95.0, rr=2.0,
               reason="why", meta={"regime": "TRENDING"})
    m = tg.fmt_signal(s, 0.1, 100.0, 50.0, "2026-01-05 11:00")
    assert "ALIŞ" in m and "95.00" in m and "110.00" in m and "TRENDING" in m


# ---------------------------------------------------------------- paper loop replay
def test_paper_loop_replay_matches_backtest(real, tmp_path, monkeypatch):
    """Feed history bar-by-bar windows: the paper loop must open/close exactly like the backtest."""
    eng = AdaptiveEngine(root=tmp_path)
    full_sigs = eng.generate(real)
    m5 = real["M5"]
    sig = next(s for s in full_sigs if s.idx > len(m5) // 2)
    bt = run(m5, [sig], BacktestConfig(risk_locks=False), *eng.exit_flags(real), start=sig.time)["trades"][0]
    st = {"seen": [], "open": None, "closed": [], "equity": 10_000.0, "peak": 10_000.0, "regime": None,
          "regime_bar": None, "daily_reported": None, "locked_day": None}
    msgs = []

    def window(end_time):
        return {k: (v[v.close_time <= end_time].reset_index(drop=True) if "close_time" in v else v)
                for k, v in real.items()}

    t_sig = sig.time + pd.Timedelta(minutes=5)
    paper.step(window(t_sig), st, eng, msgs.append, {"risk_pct": 0.5})
    assert st["open"] is not None and any("SİNYAL" in m for m in msgs)
    exit_t = pd.Timestamp(bt["exit_time"]) + pd.Timedelta(minutes=5)
    paper.step(window(exit_t), st, eng, msgs.append, {"risk_pct": 0.5})
    assert st["open"] is None and st["closed"][-1]["exit_reason"] == bt["exit_reason"]
    assert st["closed"][-1]["r"] == pytest.approx(bt["r"], rel=1e-6)
