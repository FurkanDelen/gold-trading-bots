"""Replays a historical day through the live bot and checks it matches the backtest."""
import pandas as pd
import pytest

from ict_signal_bot import asia_live as L
from ict_signal_bot import config
from ict_signal_bot import strategies as S
from ict_signal_bot.selective import add_features, load_model, score_with


def _find_case(sym="EURUSD"):
    df = pd.read_csv(config.DATA_DIR / f"{sym}_H1.csv", parse_dates=["time"])
    df = df[(df.time >= "2024-01-01") & (df.time < "2024-07-01")].reset_index(drop=True)
    model = load_model()
    _, floor, _ = L._data(sym)
    for t in S.asia_breakout(df, 2.0, "opp", "none", min_spread=floor, filters=L.F2):
        if t["exit_reason"] in ("tp", "stop") and score_with(model, add_features(pd.DataFrame([t])))[0] >= model["threshold"]:
            return df, t, model
    pytest.skip("no qualifying historical setup")


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "LOG_FILE", tmp_path / "log.txt")
    monkeypatch.setattr(L, "MARKETS", ["EURUSD"])
    if not (config.RESULTS_DIR / "selective_model.json").exists():
        pytest.skip("model not frozen")


def test_live_replay_matches_backtest(env):
    df, t, model = _find_case()
    b = df.index[df.time == pd.Timestamp(t["time"])][0]
    st = {"seen": [], "active": {}, "results": [], "reminded": []}
    cfg = {"account_usd": 200, "max_risk_pct_warn": 6}
    msgs = []
    # 1) data up to the breakout bar (as if it were still forming)
    part = df.iloc[:b + 1].reset_index(drop=True)
    L.step(lambda s: part, pd.Timestamp(t["time"]) + pd.Timedelta(minutes=20), st, model, msgs.append, cfg)
    assert len(msgs) == 1 and "SİNYAL" in msgs[0]
    assert len(st["active"]) == 1
    # 2) same data again: no duplicate
    L.step(lambda s: part, pd.Timestamp(t["time"]) + pd.Timedelta(minutes=50), st, model, msgs.append, cfg)
    assert len(msgs) == 1
    # 3) the rest of the day: result equals the backtest
    end = df.index[df.time == pd.Timestamp(t["exit_time"]) - pd.Timedelta(hours=1)][0]
    full = df.iloc[:end + 1].reset_index(drop=True)
    L.step(lambda s: full, pd.Timestamp(t["exit_time"]), st, model, msgs.append, cfg)
    assert len(msgs) == 2 and "SONUÇ" in msgs[1]
    assert st["results"][0]["exit_reason"] == t["exit_reason"]
    assert st["results"][0]["r"] == pytest.approx(t["r"])
    assert st["active"] == {}


def test_stale_setup_not_sent(env):
    df, t, model = _find_case()
    b = df.index[df.time == pd.Timestamp(t["time"])][0]
    st = {"seen": [], "active": {}, "results": [], "reminded": []}
    msgs = []
    part = df.iloc[:b + 1].reset_index(drop=True)
    L.step(lambda s: part, pd.Timestamp(t["time"]) + pd.Timedelta(hours=5), st, model, msgs.append,
           {"account_usd": 200, "max_risk_pct_warn": 6})
    assert msgs == []


def test_max_five_open(env, monkeypatch):
    df, t, model = _find_case()
    b = df.index[df.time == pd.Timestamp(t["time"])][0]
    st = {"seen": [], "active": {f"X|{k}": {"sym": "EURUSD", "time": t["time"], "direction": "LONG"} for k in range(5)},
          "results": [], "reminded": []}
    msgs = []
    part = df.iloc[:b + 1].reset_index(drop=True)
    L.step(lambda s: part, pd.Timestamp(t["time"]) + pd.Timedelta(minutes=20), st, model, msgs.append,
           {"account_usd": 200, "max_risk_pct_warn": 6})
    assert not any("SİNYAL" in m for m in msgs) and len(st["active"]) == 5
