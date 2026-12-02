"""Static settings. Strategy parameters live in StrategyParams."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent
JARVIS_ROOT = BOT_DIR.parent
DATA_DIR = BOT_DIR / "data"
STATE_DIR = BOT_DIR / "state"
RESULTS_DIR = BOT_DIR / "results"

SYMBOL = "GOLD"
MT5_PATH = r"C:\Program Files\XM Global MT5\terminal64.exe"

# XM server time is aligned to the New York close: server = NY + 7h all year.
SERVER_MINUS_NY_HOURS = 7

# Contract: 1.00 lot GOLD = 100 oz -> 1$ price move = 100$ per lot, 1$ per 0.01 lot.
USD_PER_DOLLAR_MOVE_PER_MICRO_LOT = 1.0


@dataclass(frozen=True)
class StrategyParams:
    # Killzones in NY minutes-of-day: (name, start, end)
    killzones: tuple = (("Londra", 120, 300), ("NY AM", 420, 600))
    sweep_lead_min: int = 30          # sweep may happen this many minutes before a killzone
    levels: str = "session"           # "session" or "session+swing"
    bias: str = "none"                # "none", "h1_ema", "pd_range"
    mss_window: int = 18              # bars after sweep to get MSS (18 x 5m = 90m)
    disp_atr_mult: float = 0.5       # leg must contain a candle body >= this x ATR
    fvg_min_atr: float = 0.15         # FVG size >= this x ATR
    entry: str = "top"                # "top" (FVG edge) or "ce" (FVG 50%)
    sl_buffer_atr: float = 0.10       # stop beyond sweep extreme by this x ATR
    min_risk_atr: float = 0.5
    max_risk_atr: float = 4.0
    rr: float = 2.0
    expiry_bars: int = 12             # limit order valid for 12 x 5m = 1h
    max_hold_bars: int = 96           # hard time stop (8h)
    swing_lookback: int = 48
    # Trade management (0 = off)
    be_at_r: float = 0.0              # move stop to entry once price reaches +X R
    partial_at_r: float = 0.0         # close `partial_frac` of the position at +X R, stop to entry
    partial_frac: float = 0.5
    flat_ny_close: bool = True        # intraday model closes by NY 16:00; swing models don't

    def as_dict(self) -> dict:
        return asdict(self)


DEFAULT_PARAMS = StrategyParams()
