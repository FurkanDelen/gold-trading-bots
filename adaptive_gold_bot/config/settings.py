"""Central settings. Secrets come from environment variables (.env), never from code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:  # python-dotenv is optional
    pass

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "historical_data"
REPORTS_DIR = ROOT / "reports"
LOG_DIR = ROOT / "logs"

# Safety: real-money execution is impossible unless this is changed by hand AND approved by the user.
LIVE_TRADING: bool = False

MT5_PATH: str = os.environ.get("MT5_PATH", r"C:\Program Files\XM Global MT5\terminal64.exe")
SYMBOL_CANDIDATES: tuple[str, ...] = ("XAUUSD", "GOLD", "XAUUSD.", "XAUUSDm", "GOLDm")
TIMEFRAMES: tuple[str, ...] = ("M5", "M15", "H1", "H4", "D1")
MAX_BARS_REQUEST: int = 99_000          # terminal "Max bars in chart" is 100000 on this machine


@dataclass(frozen=True)
class RiskDefaults:
    """Initial research defaults from the project brief - not guaranteed optimal."""
    risk_per_trade_pct: float = 0.5
    daily_max_loss_pct: float = 2.0
    max_consecutive_losses: int = 3
    max_open_positions: int = 1
    min_rr: float = 2.0
    martingale: bool = False
    grid: bool = False
    averaging_down: bool = False


RISK = RiskDefaults()
