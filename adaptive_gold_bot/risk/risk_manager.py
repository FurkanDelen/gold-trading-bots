"""Position sizing and account-level risk locks (shared by backtests and later live code)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from config.settings import RISK, RiskDefaults


@dataclass(frozen=True)
class SymbolSpec:
    contract_size: float = 100.0
    volume_min: float = 0.01
    volume_step: float = 0.001
    volume_max: float = 50.0


def position_size(equity: float, risk_pct: float, entry: float, stop: float, spec: SymbolSpec) -> float:
    """Lots so that hitting the stop loses `risk_pct`% of equity. Rounded DOWN to the volume step.
    Returns 0.0 when even the minimum lot would risk more than allowed (trade must be skipped)."""
    dist = abs(entry - stop)
    if dist <= 0 or equity <= 0:
        return 0.0
    raw = equity * risk_pct / 100 / (dist * spec.contract_size)
    lots = math.floor(raw / spec.volume_step + 1e-9) * spec.volume_step
    lots = min(round(lots, 6), spec.volume_max)
    return lots if lots >= spec.volume_min else 0.0


@dataclass
class DrawdownLock:
    """Blocks new entries once equity falls `max_dd_pct` below its peak. Manual reset only."""
    max_dd_pct: float = 10.0
    peak: float = 0.0
    locked: bool = False

    def update(self, equity: float) -> bool:
        self.peak = max(self.peak, equity)
        if self.peak > 0 and (self.peak - equity) / self.peak * 100 >= self.max_dd_pct:
            self.locked = True
        return self.locked


def entry_block_reason(spread: float, ny_minute: int, filters: dict, root) -> str | None:
    """Pre-entry filters shared by backtests and live code. Returns why entry is blocked, or None."""
    if (root / filters.get("emergency_stop_file", "EMERGENCY_STOP")).exists():
        return "emergency_stop"
    if spread > filters.get("max_spread_usd", float("inf")):
        return "spread"
    for a, b in filters.get("blocked_ny_minutes", []):
        if a <= ny_minute < b:
            return "session"
    return None


@dataclass
class RiskManager:
    """Daily loss lock and consecutive-loss lock. One state per backtest / live session."""
    cfg: RiskDefaults = RISK
    enabled: bool = True
    _day: object = None
    _day_start_equity: float = 0.0
    _day_pnl: float = 0.0
    _streak: int = 0
    _locked_day: object = None
    locks: list = field(default_factory=list)

    def new_bar(self, trade_day, equity: float) -> None:
        if trade_day != self._day:
            self._day, self._day_start_equity, self._day_pnl = trade_day, equity, 0.0
            if self._locked_day is not None and self._locked_day != trade_day:
                self._locked_day = None
                self._streak = 0

    def can_trade(self) -> bool:
        return not self.enabled or self._locked_day is None

    def on_close(self, pnl: float) -> None:
        self._day_pnl += pnl
        self._streak = self._streak + 1 if pnl < 0 else 0
        if not self.enabled or self._locked_day is not None:
            return
        if self._day_start_equity > 0 and -self._day_pnl >= self.cfg.daily_max_loss_pct / 100 * self._day_start_equity:
            self._locked_day = self._day
            self.locks.append((str(self._day), "daily_loss"))
        elif self._streak >= self.cfg.max_consecutive_losses:
            self._locked_day = self._day
            self.locks.append((str(self._day), "loss_streak"))
