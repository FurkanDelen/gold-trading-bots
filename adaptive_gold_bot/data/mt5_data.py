"""Read-only MT5 data access: connection, symbol discovery, specifications, historical bars.

Never sends orders. Execution lives in execution/mt5_executor.py (later phase).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import pandas as pd

from config import settings

log = logging.getLogger(__name__)

_TF = {"M1": "TIMEFRAME_M1", "M5": "TIMEFRAME_M5", "M15": "TIMEFRAME_M15", "H1": "TIMEFRAME_H1",
       "H4": "TIMEFRAME_H4", "D1": "TIMEFRAME_D1"}


def connect(path: str | None = None):
    """Initialise the MT5 terminal (uses the terminal's saved login). Returns the mt5 module."""
    import MetaTrader5 as mt5
    if not mt5.initialize(path=path or settings.MT5_PATH, timeout=60_000):
        raise ConnectionError(f"MT5 initialize failed: {mt5.last_error()}")
    log.info("MT5 connected, build %s", mt5.version())
    return mt5


def account_summary(mt5) -> dict:
    """Non-sensitive account facts (no login number, no balance figures)."""
    a = mt5.account_info()
    if a is None:
        raise ConnectionError(f"account_info failed: {mt5.last_error()}")
    return {"trade_mode": {0: "DEMO", 1: "CONTEST", 2: "REAL"}.get(a.trade_mode, str(a.trade_mode)),
            "currency": a.currency, "leverage": a.leverage,
            "margin_call_pct": a.margin_so_call, "stop_out_pct": a.margin_so_so,
            "trade_allowed": bool(a.trade_allowed)}


def find_gold_symbol(mt5, candidates: tuple[str, ...] = settings.SYMBOL_CANDIDATES) -> str:
    """Return the broker's spot-gold-vs-USD symbol. Does not assume it is called XAUUSD."""
    names = {s.name for s in mt5.symbols_get()}
    for c in candidates:
        if c in names:
            info = mt5.symbol_info(c)
            if info is not None and info.currency_profit == "USD":
                return c
    raise LookupError(f"no USD gold symbol among {candidates}")


def symbol_spec(mt5, symbol: str) -> dict:
    mt5.symbol_select(symbol, True)
    i = mt5.symbol_info(symbol)
    if i is None:
        raise LookupError(f"symbol_info({symbol}) failed: {mt5.last_error()}")
    keys = ["description", "path", "currency_base", "currency_profit", "currency_margin", "digits", "point",
            "trade_tick_size", "trade_tick_value", "trade_contract_size", "volume_min", "volume_step",
            "volume_max", "trade_stops_level", "trade_freeze_level", "trade_mode", "trade_exemode",
            "filling_mode", "swap_mode", "swap_long", "swap_short", "swap_rollover3days", "spread",
            "spread_float", "trade_calc_mode"]
    spec = {k: getattr(i, k) for k in keys}
    tick = mt5.symbol_info_tick(symbol)
    spec["bid"], spec["ask"] = tick.bid, tick.ask
    spec["margin_0_01_lot"] = mt5.order_calc_margin(mt5.ORDER_TYPE_BUY, symbol, 0.01, tick.ask)
    spec["usd_per_1_0_move_0_01_lot"] = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, symbol, 0.01, tick.ask, tick.ask + 1.0)
    return spec


def server_utc_offset_hours(mt5, symbol: str) -> int:
    """Broker server time minus UTC, from the latest tick (valid while the market is open)."""
    tick = mt5.symbol_info_tick(symbol)
    server = datetime.fromtimestamp(tick.time, tz=timezone.utc).replace(tzinfo=None)
    return round((server - datetime.now(timezone.utc).replace(tzinfo=None)).total_seconds() / 3600)


def fetch_bars(mt5, symbol: str, timeframe: str, max_bars: int = settings.MAX_BARS_REQUEST) -> pd.DataFrame:
    """Latest `max_bars` closed bars in broker server time. Columns: time, open, high, low, close,
    tick_volume, spread (in price units), real_volume. The still-forming bar is dropped."""
    tf = getattr(mt5, _TF[timeframe])
    mt5.symbol_select(symbol, True)
    n, rates = max_bars, None
    while True:                              # retry with fewer bars if the terminal refuses the count
        rates = mt5.copy_rates_from_pos(symbol, tf, 0, n)
        if (rates is not None and len(rates)) or n < 2000:
            break
        n //= 2
    if rates is None or not len(rates):
        raise RuntimeError(f"no {timeframe} bars for {symbol}: {mt5.last_error()}")
    point = mt5.symbol_info(symbol).point
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df["spread"] = df["spread"].astype(float) * point
    df = df[["time", "open", "high", "low", "close", "tick_volume", "spread", "real_volume"]]
    return df.iloc[:-1].reset_index(drop=True)


def save(df: pd.DataFrame, symbol: str, timeframe: str) -> str:
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = settings.DATA_DIR / f"{symbol}_{timeframe}.csv"
    df.to_csv(path, index=False)
    return str(path)


def load(symbol: str, timeframe: str) -> pd.DataFrame:
    return pd.read_csv(settings.DATA_DIR / f"{symbol}_{timeframe}.csv", parse_dates=["time"])
