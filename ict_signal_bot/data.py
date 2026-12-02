"""MT5 data access (read-only) and time helpers."""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from . import config


def _us_dst(ny_naive: datetime) -> bool:
    """True if US daylight saving time is active at this NY wall-clock time."""
    y = ny_naive.year
    march = datetime(y, 3, 8)
    start = march + timedelta(days=(6 - march.weekday()) % 7)      # 2nd Sunday of March
    nov = datetime(y, 11, 1)
    end = nov + timedelta(days=(6 - nov.weekday()) % 7)             # 1st Sunday of November
    return start + timedelta(hours=2) <= ny_naive < end + timedelta(hours=2)


def server_to_ny(ts: datetime) -> datetime:
    return ts - timedelta(hours=config.SERVER_MINUS_NY_HOURS)


def server_to_tr(ts: datetime) -> datetime:
    """Turkey is UTC+3 all year; NY is UTC-5 (winter) or UTC-4 (summer)."""
    ny = server_to_ny(ts)
    return ny + timedelta(hours=7 if _us_dst(ny) else 8)


def connect(symbol: str = config.SYMBOL):
    import MetaTrader5 as mt5
    if not mt5.initialize(path=config.MT5_PATH, timeout=60000):
        raise RuntimeError(f"MT5 baglantisi kurulamadi: {mt5.last_error()}")
    mt5.symbol_select(symbol, True)
    return mt5


def fetch_m5(count: int = 99000, mt5=None, symbol: str = config.SYMBOL) -> pd.DataFrame:
    """Return the latest `count` M5 bars (bid prices, server time). Last row may be the open bar."""
    own = mt5 is None
    if own:
        mt5 = connect(symbol)
    try:
        mt5.symbol_select(symbol, True)
        rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M5, 0, count)
        if rates is None or len(rates) == 0:
            raise RuntimeError(f"MT5 veri gelmedi: {mt5.last_error()}")
        point = mt5.symbol_info(symbol).point
    finally:
        if own:
            mt5.shutdown()
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df["spread"] = df["spread"].astype(float) * point
    return df[["time", "open", "high", "low", "close", "spread"]].reset_index(drop=True)


def fetch_rates(timeframe: str, count: int, symbol: str = config.SYMBOL, mt5=None) -> pd.DataFrame:
    """timeframe: 'M5', 'M15', 'H1', 'H4', 'D1'. Returns bid bars in server time."""
    own = mt5 is None
    if own:
        mt5 = connect(symbol)
    try:
        mt5.symbol_select(symbol, True)
        rates = mt5.copy_rates_from_pos(symbol, getattr(mt5, f"TIMEFRAME_{timeframe}"), 0, count)
        if rates is None or len(rates) == 0:
            raise RuntimeError(f"MT5 veri gelmedi: {mt5.last_error()}")
        point = mt5.symbol_info(symbol).point
    finally:
        if own:
            mt5.shutdown()
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df["spread"] = df["spread"].astype(float) * point
    return df[["time", "open", "high", "low", "close", "spread"]].reset_index(drop=True)


def load_h1(refresh: bool = False, symbol: str = config.SYMBOL) -> pd.DataFrame:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = config.DATA_DIR / f"{symbol}_H1.csv"
    if refresh or not path.exists():
        fetch_rates("H1", 99000, symbol).iloc[:-1].to_csv(path, index=False)
    return pd.read_csv(path, parse_dates=["time"])


def load_history(refresh: bool = False, symbol: str = config.SYMBOL) -> pd.DataFrame:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = config.DATA_DIR / f"{symbol}_M5.csv"
    if refresh or not path.exists():
        df = fetch_m5(symbol=symbol)
        df = df.iloc[:-1]  # drop the still-forming bar
        df.to_csv(path, index=False)
    df = pd.read_csv(path, parse_dates=["time"])
    return df
