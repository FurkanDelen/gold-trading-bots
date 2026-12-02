import pandas as pd

from ict_signal_bot import config, live
from ict_signal_bot.engine import find_signals
from ict_signal_bot.tests.test_engine import _long_setup_df

P = config.DEFAULT_PARAMS


def _state():
    return {"sent": [], "active": [], "results": []}


def _run(df, state):
    msgs = []
    live.step(df.reset_index(drop=True), state, P, msgs.append)
    return msgs


def test_signal_sent_once_then_resolved_as_win(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "LOG_FILE", tmp_path / "live.log")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    full = _long_setup_df()
    sig = find_signals(full, P)[0]
    state = _state()

    assert _run(full.iloc[:sig.idx], state) == []            # nothing before the MSS bar closes
    msgs = _run(full.iloc[:sig.idx + 1], state)
    assert len(msgs) == 1 and "ICT KURULUMU" in msgs[0] and "ALIŞ" in msgs[0]
    assert "Kontrol listesi" in msgs[0]
    assert len(state["active"]) == 1
    assert _run(full.iloc[:sig.idx + 1], state) == []        # no duplicate on the same bar

    # price retraces into the entry, then runs to the target
    t = full["time"].iloc[sig.idx]
    extra = pd.DataFrame([
        dict(time=t + pd.Timedelta(minutes=5), open=101.0, high=101.0, low=sig.entry - 0.01,
             close=sig.entry + 0.1, spread=0.0),
        dict(time=t + pd.Timedelta(minutes=10), open=sig.entry, high=sig.tp + 0.5,
             low=sig.entry + 0.05, close=sig.tp, spread=0.0),
    ])
    df = pd.concat([full.iloc[:sig.idx + 1], extra], ignore_index=True)
    msgs = _run(df, state)
    assert len(msgs) == 1 and "HEDEF" in msgs[0] and "+2.00R" in msgs[0]
    assert state["active"] == [] and state["results"][0]["status"] == "win"


def test_setup_sent_as_chart_photo(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "LOG_FILE", tmp_path / "live.log")
    monkeypatch.setattr(live, "CHART_DIR", tmp_path / "charts")
    full = _long_setup_df()
    sig = find_signals(full, P)[0]
    photos, texts = [], []
    live.step(full.iloc[:sig.idx + 1].reset_index(drop=True), _state(), P, texts.append,
              lambda path, cap: photos.append((path, cap)) or True)
    assert texts == [] and len(photos) == 1
    path, cap = photos[0]
    assert path.endswith(".png") and open(path, "rb").read(4) == b"\x89PNG"
    assert "ICT KURULUMU" in cap


def test_untouched_order_is_cancelled(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "LOG_FILE", tmp_path / "live.log")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    full = _long_setup_df()
    sig = find_signals(full, P)[0]
    state = _state()
    _run(full.iloc[:sig.idx + 1], state)
    msgs = _run(full, state)                                  # 30 bars hovering above entry
    assert len(msgs) == 1 and "İPTAL" in msgs[0]
    assert state["results"][0]["status"] == "cancelled"
