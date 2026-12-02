import pandas as pd
import pytest

from ict_signal_bot.sb_engine import SBParams, find_sb_signals

P = SBParams()


def _rows(start="2026-01-05 01:00", setup_at_server="17:00"):
    t0 = pd.Timestamp(start)
    rows, t = [], t0
    while t < pd.Timestamp(f"2026-01-05 {setup_at_server}"):
        rows.append(dict(time=t, open=100.0, high=100.5, low=99.5, close=100.0, spread=0.0))
        t += pd.Timedelta(minutes=5)
    for o, h, l, c in [(100.0, 100.5, 99.6, 100.1),    # k-2  (NY 10:00)
                       (100.1, 102.2, 100.0, 102.1),   # k-1  displacement
                       (102.1, 102.4, 100.8, 102.2)]:  # k    low 100.8 > 100.5 -> FVG
        rows.append(dict(time=t, open=o, high=h, low=l, close=c, spread=0.0))
        t += pd.Timedelta(minutes=5)
    for _ in range(30):
        rows.append(dict(time=t, open=102.2, high=102.5, low=101.9, close=102.2, spread=0.0))
        t += pd.Timedelta(minutes=5)
    return pd.DataFrame(rows)


def test_long_silver_bullet_detected():
    sigs, _ = find_sb_signals(_rows(), P)
    assert len(sigs) == 1
    s = sigs[0]
    assert s.direction == "LONG" and s.killzone == "SB NY AM"
    assert s.entry == pytest.approx(100.8)
    assert s.sl < 99.6 and s.tp == pytest.approx(s.entry + 2 * s.risk)
    assert s.meta["expiry_bars"] == 9          # 10:15 .. 10:55 NY remain in the window


def test_short_mirror():
    df = _rows()
    m = df.copy()
    m["open"], m["close"] = 200 - df["open"], 200 - df["close"]
    m["high"], m["low"] = 200 - df["low"], 200 - df["high"]
    s = find_sb_signals(m, P)[0][0]
    assert s.direction == "SHORT" and s.entry == pytest.approx(99.2)


def test_outside_window_ignored():
    sigs, _ = find_sb_signals(_rows(setup_at_server="15:00"), P)   # NY 08:00
    assert sigs == []
