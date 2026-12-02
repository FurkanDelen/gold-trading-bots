"""Data-quality checks for OHLC bars. Reports problems; never edits or fabricates data."""
from __future__ import annotations

import numpy as np
import pandas as pd

TF_MINUTES = {"M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}


def _classify_gap(prev: pd.Timestamp, nxt: pd.Timestamp, tf_min: int) -> str:
    """weekend / daily_break / holiday / unexplained (server time is NY+7: daily break ~00:00)."""
    if prev.dayofweek >= 4 and nxt.dayofweek in (6, 0) and (nxt - prev) <= pd.Timedelta(days=3, hours=6):
        return "weekend"
    if (nxt - prev) <= pd.Timedelta(hours=2) and (prev.hour >= 22 or nxt.hour <= 2):
        return "daily_break"
    if (nxt - prev) <= pd.Timedelta(days=4):
        return "holiday_or_short_session"
    return "unexplained"


def validate(df: pd.DataFrame, timeframe: str) -> dict:
    """Return a JSON-serialisable quality report for one symbol/timeframe."""
    tf_min = TF_MINUTES[timeframe]
    t = pd.to_datetime(df["time"])
    o, h, l, c = (df[k].astype(float) for k in ("open", "high", "low", "close"))
    rep: dict = {"timeframe": timeframe, "rows": int(len(df))}
    if len(df) == 0:
        return rep | {"ok": False, "error": "empty"}
    rep["start"], rep["end"] = str(t.iloc[0]), str(t.iloc[-1])
    rep["duplicates"] = int(t.duplicated().sum())
    rep["non_monotonic"] = int((t.diff().dt.total_seconds() <= 0).sum())
    bad = (h < l) | (o > h) | (o < l) | (c > h) | (c < l) | (o <= 0) | (h <= 0) | (l <= 0) | (c <= 0) | o.isna() | c.isna()
    rep["invalid_ohlc"] = int(bad.sum())
    if "spread" in df:
        s = df["spread"].astype(float)
        rep["spread_zero_pct"] = round(float((s <= 0).mean() * 100), 2)
        pos = s[s > 0]
        rep["spread_median"] = float(pos.median()) if len(pos) else None
        rep["spread_p95"] = float(pos.quantile(0.95)) if len(pos) else None
        rep["spread_max"] = float(pos.max()) if len(pos) else None
    if "tick_volume" in df:
        rep["zero_tick_volume_pct"] = round(float((df["tick_volume"] <= 0).mean() * 100), 3)

    # bar spacing: detects series whose early part is really a coarser timeframe
    dt = t.diff().dt.total_seconds().div(60)
    year_med = dt.groupby(t.dt.year).median()
    true_tf_years = [int(y) for y, m in year_med.items() if m == tf_min]
    rep["first_year_with_true_spacing"] = min(true_tf_years) if true_tf_years else None
    coarse = [int(y) for y, m in year_med.items() if pd.notna(m) and m > tf_min * 1.5]
    rep["years_with_coarser_spacing"] = coarse

    # gaps (only within the part that has the true spacing, else everything looks like a gap)
    start_year = rep["first_year_with_true_spacing"]
    mask = t.dt.year >= start_year if start_year else pd.Series(True, index=t.index)
    tt = t[mask].reset_index(drop=True)
    gaps = tt.diff() > pd.Timedelta(minutes=tf_min) * (1.5 if tf_min < 1440 else 3.5)
    counts = {"weekend": 0, "daily_break": 0, "holiday_or_short_session": 0, "unexplained": 0}
    unexplained = []
    for i in np.flatnonzero(gaps.to_numpy()):
        kind = _classify_gap(tt[i - 1], tt[i], tf_min)
        counts[kind] += 1
        if kind == "unexplained" and len(unexplained) < 20:
            unexplained.append([str(tt[i - 1]), str(tt[i])])
    rep["gaps"] = counts
    rep["unexplained_gap_examples"] = unexplained

    # daily-break hour (server time) -> timezone sanity check for intraday data
    if tf_min < 1440:
        first_bar_hour = tt[tt.dt.date != tt.shift(1).dt.date].dt.hour
        rep["most_common_first_hour_of_day"] = int(first_bar_hour.mode().iloc[0]) if len(first_bar_hour) else None

    # abnormal moves: |log return| > 10x the rolling median absolute log return (and > 1%)
    lr = np.log(c[mask].reset_index(drop=True)).diff().abs()
    med = lr.rolling(500, min_periods=50).median()
    spikes = (lr > 10 * med) & (lr > 0.01)
    rep["abnormal_moves"] = int(spikes.sum())
    rep["abnormal_move_examples"] = [[str(tt[i]), round(float(lr[i]) * 100, 2)]
                                     for i in np.flatnonzero(spikes.to_numpy())[:10]]
    rep["ok"] = rep["duplicates"] == 0 and rep["non_monotonic"] == 0 and rep["invalid_ohlc"] == 0
    return rep
