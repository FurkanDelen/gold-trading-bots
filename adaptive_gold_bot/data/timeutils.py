"""Broker-time conversions with daylight-saving handling.

XM MT5 server time = New York local time + 7h all year (verified in Phase 1: the daily
break sits at server 00:00-01:00, i.e. NY 17:00-18:00). So:
  NY local  = server - 7h
  UTC       = NY local + 5h (US standard time) or + 4h (US daylight time)
  London    = UTC converted with the Europe/London rules (zoneinfo)
US DST: from the 2nd Sunday of March 02:00 to the 1st Sunday of November 02:00 (NY local).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SERVER_MINUS_NY = pd.Timedelta(hours=7)


def _nth_sunday(year: np.ndarray, month: int, n: int) -> np.ndarray:
    first = pd.to_datetime(pd.DataFrame({"year": year, "month": month, "day": 1}))
    offset = (6 - first.dt.dayofweek) % 7
    return (first + pd.to_timedelta(offset + 7 * (n - 1), unit="D")).to_numpy()


def us_dst(ny_local: pd.Series) -> np.ndarray:
    """True where US daylight saving time is in effect (NY local timestamps)."""
    ny_local = pd.to_datetime(pd.Series(ny_local)).reset_index(drop=True)
    y = ny_local.dt.year.to_numpy()
    start = _nth_sunday(y, 3, 2) + np.timedelta64(2, "h")
    end = _nth_sunday(y, 11, 1) + np.timedelta64(2, "h")
    v = ny_local.to_numpy()
    return (v >= start) & (v < end)


def server_to_ny(server: pd.Series) -> pd.Series:
    return pd.to_datetime(pd.Series(server)).reset_index(drop=True) - SERVER_MINUS_NY


def server_to_utc(server: pd.Series) -> pd.Series:
    ny = server_to_ny(server)
    return ny + pd.to_timedelta(np.where(us_dst(ny), 4, 5), unit="h")


def server_to_london(server: pd.Series) -> pd.Series:
    utc = server_to_utc(server)
    return utc.dt.tz_localize("UTC").dt.tz_convert("Europe/London").dt.tz_localize(None)


def minute_of_day(ts: pd.Series) -> np.ndarray:
    ts = pd.to_datetime(pd.Series(ts))
    return (ts.dt.hour * 60 + ts.dt.minute).to_numpy()
