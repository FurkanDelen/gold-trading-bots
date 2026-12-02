import pandas as pd

from data.data_validator import validate


def _bars(n=300, start="2024-01-08 01:00", freq="5min"):
    t = pd.date_range(start, periods=n, freq=freq)
    return pd.DataFrame({"time": t, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
                         "tick_volume": 10, "spread": 0.2})


def test_clean_data_is_ok():
    r = validate(_bars(), "M5")
    assert r["ok"] and r["duplicates"] == 0 and r["invalid_ohlc"] == 0
    assert r["gaps"]["unexplained"] == 0
    assert r["first_year_with_true_spacing"] == 2024


def test_detects_duplicates_and_invalid_bars():
    df = _bars()
    df = pd.concat([df, df.iloc[[10]]]).sort_values("time").reset_index(drop=True)
    df.loc[50, "high"] = 98.0                     # high below low
    r = validate(df, "M5")
    assert not r["ok"] and r["duplicates"] == 1 and r["invalid_ohlc"] >= 1


def test_classifies_weekend_and_unexplained_gaps():
    a = _bars(50, "2024-01-12 18:00")             # Friday evening
    b = _bars(50, "2024-01-14 23:00")             # Sunday night -> weekend gap
    c = _bars(50, "2024-01-24 10:00")             # 9-day hole -> unexplained
    r = validate(pd.concat([a, b, c], ignore_index=True), "M5")
    assert r["gaps"]["weekend"] == 1 and r["gaps"]["unexplained"] == 1


def test_detects_coarser_history():
    daily = _bars(300, "2010-01-04", "1D")       # 'H1' file whose early years are daily bars
    hourly = _bars(300, "2014-01-06", "1h")
    r = validate(pd.concat([daily, hourly], ignore_index=True), "H1")
    assert r["first_year_with_true_spacing"] == 2014
    assert 2010 in r["years_with_coarser_spacing"]
