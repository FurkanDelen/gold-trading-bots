"""Execution and cost model for OHLC (bid) bars.

MT5 bars are BID prices. ask = bid + bar spread (floored at `min_spread`, because old bars
often store 0). Without tick data the order of high/low inside a bar is unknown, so:
  * if a stop and a target are both inside one bar, the STOP is assumed first
  * on the bar a position is opened only the stop is checked (no same-bar target)
Slippage is adverse and applied to market fills and stop exits; limit and target fills
get their price (or a better open if the market gapped through them).
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class CostModel:
    min_spread: float = 0.30          # USD per oz; Phase 1: median 0.29-0.40
    slippage: float = 0.10            # USD per oz per market/stop fill
    commission_per_lot: float = 0.0   # XM standard account: no commission
    swap_long_points: float = -69.5   # per lot per night, from MT5 symbol spec
    swap_short_points: float = 15.07
    point: float = 0.01
    contract_size: float = 100.0      # oz per lot
    triple_swap_weekday: int = 2      # Wednesday (server time)

    def stressed(self, spread_mult: float = 1.0, slip_mult: float = 1.0) -> "CostModel":
        return CostModel(self.min_spread * spread_mult, self.slippage * slip_mult, self.commission_per_lot,
                         self.swap_long_points, self.swap_short_points, self.point, self.contract_size,
                         self.triple_swap_weekday)


def ask(bid: float, spread: float, cm: CostModel) -> float:
    return bid + max(spread, cm.min_spread)


def market_fill(direction: int, open_bid: float, spread: float, cm: CostModel) -> float:
    return ask(open_bid, spread, cm) + cm.slippage if direction == 1 else open_bid - cm.slippage


def limit_fill(direction: int, price: float, o: float, h: float, l: float, spread: float, cm: CostModel) -> float | None:
    """Buy limit fills when the ask trades down to the price; sell limit when the bid trades up."""
    if direction == 1:
        a_open, a_low = ask(o, spread, cm), ask(l, spread, cm)
        if a_low <= price:
            return min(a_open, price)
    else:
        if h >= price:
            return max(o, price)
    return None


def stop_entry_fill(direction: int, price: float, o: float, h: float, l: float, spread: float,
                    cm: CostModel) -> float | None:
    if direction == 1:
        a_open, a_high = ask(o, spread, cm), ask(h, spread, cm)
        if a_high >= price:
            return max(a_open, price) + cm.slippage
    else:
        if l <= price:
            return min(o, price) - cm.slippage
    return None


def check_exit(direction: int, stop: float, tp: float | None, o: float, h: float, l: float, spread: float,
               cm: CostModel, allow_tp: bool) -> tuple[str, float] | None:
    """Stop/target check inside one bar. Longs exit on the bid, shorts on the ask."""
    if direction == 1:
        if l <= stop:
            return "stop", min(o, stop) - cm.slippage
        if allow_tp and tp is not None and h >= tp:
            return "tp", max(o, tp)
    else:
        a_o, a_h, a_l = ask(o, spread, cm), ask(h, spread, cm), ask(l, spread, cm)
        if a_h >= stop:
            return "stop", max(a_o, stop) + cm.slippage
        if allow_tp and tp is not None and a_l <= tp:
            return "tp", min(a_o, tp)
    return None


def market_exit(direction: int, open_bid: float, spread: float, cm: CostModel) -> float:
    return open_bid - cm.slippage if direction == 1 else ask(open_bid, spread, cm) + cm.slippage


def swap_nights(entry_time: pd.Timestamp, exit_time: pd.Timestamp, cm: CostModel) -> int:
    """Number of swap charges: one per server-midnight rollover crossed, triple on Wednesday."""
    d0, d1 = pd.Timestamp(entry_time).normalize(), pd.Timestamp(exit_time).normalize()
    if d1 <= d0:
        return 0
    days = pd.date_range(d0, d1 - pd.Timedelta(days=1), freq="D")   # rollover at the end of each day
    return int(sum(3 if d.dayofweek == cm.triple_swap_weekday else (0 if d.dayofweek >= 5 else 1) for d in days))


def swap_cost(direction: int, lots: float, nights: int, cm: CostModel) -> float:
    pts = cm.swap_long_points if direction == 1 else cm.swap_short_points
    return pts * cm.point * cm.contract_size * lots * nights      # USD, negative = cost
