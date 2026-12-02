"""Build all eight strategies from config/strategies.yaml."""
from __future__ import annotations

from config.loader import strategy_params
from strategies.base_strategy import Strategy
from strategies.breakout import Breakout
from strategies.liquidity_sweep import LiquiditySweep
from strategies.macro_filter import MacroFilter
from strategies.mean_reversion import MeanReversion
from strategies.session_breakout import SessionBreakout
from strategies.trend_following import TrendFollowing
from strategies.trend_pullback import TrendPullback
from strategies.volatility_squeeze import VolatilitySqueeze

CLASSES = {c.name: c for c in (TrendFollowing, Breakout, TrendPullback, MeanReversion, SessionBreakout,
                               LiquiditySweep, VolatilitySqueeze)}


def build(name: str, overrides: dict | None = None) -> Strategy:
    """One strategy with parameter overrides (used by walk-forward / sensitivity)."""
    cfg = strategy_params()
    p = {**cfg[name], **(overrides or {})}
    if name == "D_mean_reversion":
        p["adx_disable"] = max(p["adx_disable"], p["adx_max"])
    if name == "H_macro_filter":
        return MacroFilter(p, base=CLASSES[p["base_strategy"]](cfg[p["base_strategy"]]))
    return CLASSES[name](p)


def build_all() -> dict[str, Strategy]:
    cfg = strategy_params()
    out: dict[str, Strategy] = {name: cls(cfg[name]) for name, cls in CLASSES.items()}
    h = cfg["H_macro_filter"]
    out["H_macro_filter"] = MacroFilter(h, base=out[h["base_strategy"]])
    return dict(sorted(out.items()))
