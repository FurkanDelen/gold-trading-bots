"""Common strategy interface, signal object and multi-timeframe helpers.

Conventions
  * Bar `time` is the MT5 bar OPEN time (server time). A bar is known at time + timeframe.
  * A signal created at bar i only uses information known at the close of bar i.
  * order="market"  -> filled at the next bar's open (ask for buys, bid for sells)
    order="limit"/"stop" -> pending at `price`, valid for `expiry_bars` bars
  * Stop is a price. Target: explicit `tp` price, or `rr` x (fill - stop) computed at fill.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from data import timeutils as T

TF_MIN = {"M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}


@dataclass
class Signal:
    strategy: str
    idx: int                    # index in the strategy's primary timeframe frame
    time: pd.Timestamp          # open time of the signal bar (server)
    direction: int              # +1 long, -1 short
    order: str                  # "market" | "limit" | "stop"
    stop: float
    price: float | None = None  # for limit/stop orders
    rr: float | None = 2.0
    tp: float | None = None
    expiry_bars: int = 0
    max_hold_bars: int = 0      # 0 = no time limit
    flat_ny_minute: int | None = None   # force exit at this NY minute-of-day (intraday strategies)
    reason: str = ""
    meta: dict = field(default_factory=dict)


def prepare(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Add close_time and NY/London clocks to a bar frame (copy)."""
    d = df.copy().reset_index(drop=True)
    d["time"] = pd.to_datetime(d["time"])
    d["close_time"] = d["time"] + pd.Timedelta(minutes=TF_MIN[tf])
    ny = T.server_to_ny(d["time"])
    d["ny_time"] = ny.to_numpy()
    d["ny_min"] = T.minute_of_day(ny)
    d["ny_date"] = ny.dt.normalize().to_numpy()
    d["london_min"] = T.minute_of_day(T.server_to_london(d["time"]))
    # trading day starts at NY 18:00 (broker daily break)
    d["trade_day"] = (ny + pd.Timedelta(hours=6)).dt.normalize().to_numpy()
    return d


def align(htf: pd.DataFrame, values: pd.Series | np.ndarray, ltf: pd.DataFrame) -> np.ndarray:
    """For every LTF bar, the value of the latest HTF bar that had CLOSED by the LTF bar's close."""
    htf_close = pd.to_datetime(htf["close_time"]).to_numpy()
    ltf_close = pd.to_datetime(ltf["close_time"]).to_numpy()
    pos = np.searchsorted(htf_close, ltf_close, side="right") - 1
    vals = np.asarray(values, dtype=float)
    out = np.full(len(ltf), np.nan)
    ok = pos >= 0
    out[ok] = vals[pos[ok]]
    return out


class Strategy(ABC):
    name: str = "base"
    primary_tf: str = "H1"
    required_tfs: tuple[str, ...] = ("H1",)

    def __init__(self, params: dict | None = None):
        self.p = dict(params or {})

    @abstractmethod
    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        """data: timeframe -> frame produced by `prepare`. Returns signals in time order."""

    def exit_flags(self, data: dict[str, pd.DataFrame]) -> tuple[np.ndarray, np.ndarray]:
        """Optional dynamic exits on the primary timeframe, evaluated at bar close:
        (exit_long[i], exit_short[i]). Default: none."""
        n = len(data[self.primary_tf])
        return np.zeros(n, bool), np.zeros(n, bool)

    def _sig(self, d: pd.DataFrame, i: int, direction: int, order: str, stop: float, **kw) -> Signal:
        return Signal(strategy=self.name, idx=int(i), time=pd.Timestamp(d["time"].iat[i]),
                      direction=direction, order=order, stop=float(stop), **kw)
