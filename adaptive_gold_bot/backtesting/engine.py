"""Deterministic event-driven backtester on the strategy's primary timeframe.

Per bar (in this order):
  1. pending order: fill (limit/stop/market) or expire
  2. open position: forced exits decided at the previous close (dynamic exit, max hold,
     session flat) happen at this bar's open; then stop/target inside the bar
  3. at the bar close: risk locks update; a new signal is accepted only if flat, no order is
     pending, and the risk manager allows trading (max 1 position, no duplicates)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from backtesting import execution_model as X
from backtesting.execution_model import CostModel
from risk.risk_manager import DrawdownLock, RiskManager, SymbolSpec, position_size
from strategies.base_strategy import Signal


@dataclass
class BacktestConfig:
    initial_equity: float = 10_000.0
    risk_pct: float = 0.5
    cost: CostModel = field(default_factory=CostModel)
    spec: SymbolSpec = field(default_factory=SymbolSpec)
    risk_locks: bool = True
    max_dd_pct: float | None = None     # Phase 5: lock new entries after this drawdown from the peak


def run(df: pd.DataFrame, signals: list[Signal], cfg: BacktestConfig,
        exit_long: np.ndarray | None = None, exit_short: np.ndarray | None = None,
        start: pd.Timestamp | None = None, end: pd.Timestamp | None = None) -> dict:
    """df = prepared primary-timeframe frame. Signals before `start` or at/after `end` are ignored;
    a trade opened before `end` is still managed to its exit with the bars available."""
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    spr = df["spread"].to_numpy(float) if "spread" in df else np.zeros(len(df))
    t = pd.to_datetime(df["time"]).to_numpy()
    nymin, nydate, tday = df["ny_min"].to_numpy(), df["ny_date"].to_numpy(), df["trade_day"].to_numpy()
    n = len(df)
    ex_l = exit_long if exit_long is not None else np.zeros(n, bool)
    ex_s = exit_short if exit_short is not None else np.zeros(n, bool)
    by_idx: dict[int, Signal] = {}
    for s in signals:
        ts = pd.Timestamp(s.time)
        if (start is None or ts >= start) and (end is None or ts < end):
            by_idx.setdefault(s.idx, s)          # first signal on a bar wins
    cm, rm = cfg.cost, RiskManager(enabled=cfg.risk_locks)
    equity = cfg.initial_equity
    trades, pending, pos = [], None, None
    skipped = {"size_below_min": 0, "risk_locked": 0, "invalid_fill": 0, "busy": 0, "expired": 0, "dd_locked": 0}
    ddl = DrawdownLock(cfg.max_dd_pct) if cfg.max_dd_pct else None

    def close_pos(i: int, price: float, why: str) -> None:
        nonlocal pos, equity
        d, lots = pos["dir"], pos["lots"]
        gross = (price - pos["entry"]) * d * cm.contract_size * lots
        nights = X.swap_nights(pos["entry_time"], t[i], cm)
        sw = X.swap_cost(d, lots, nights, cm)
        comm = cm.commission_per_lot * lots * 2
        pnl = gross + sw - comm
        equity += pnl
        rm.on_close(pnl)
        trades.append({"strategy": pos["sig"].strategy, "signal_time": str(pos["sig"].time),
                       "entry_time": str(pos["entry_time"]), "exit_time": str(pd.Timestamp(t[i])),
                       "direction": d, "entry": pos["entry"], "exit": price, "stop": pos["stop"], "tp": pos["tp"],
                       "lots": lots, "exit_reason": why, "swap": sw, "commission": comm, "pnl": pnl,
                       "r": pnl / pos["risk_usd"], "risk_usd": pos["risk_usd"], "bars": i - pos["i"],
                       "equity_after": equity, "reason": pos["sig"].reason})
        pos = None

    def open_pos(i: int, sig: Signal, fill: float) -> None:
        nonlocal pos
        if (fill - sig.stop) * sig.direction <= 0:
            skipped["invalid_fill"] += 1
            return
        lots = position_size(equity, cfg.risk_pct, fill, sig.stop, cfg.spec)
        if lots <= 0:
            skipped["size_below_min"] += 1
            return
        tp = sig.tp if sig.tp is not None else (fill + sig.direction * sig.rr * abs(fill - sig.stop) if sig.rr else None)
        pos = {"dir": sig.direction, "entry": fill, "stop": sig.stop, "tp": tp, "lots": lots, "i": i,
               "entry_time": pd.Timestamp(t[i]), "sig": sig, "force_next": None,
               "risk_usd": abs(fill - sig.stop) * cm.contract_size * lots}

    i0 = int(np.searchsorted(t, np.datetime64(start))) if start is not None else 0
    end64 = np.datetime64(end) if end is not None else None
    for i in range(i0, n):
        if end64 is not None and t[i] >= end64 and pos is None and pending is None:
            break                                    # window over and nothing left to manage
        rm.new_bar(tday[i], equity)
        # 1. pending order
        if pending is not None and pos is None:
            sig, placed = pending
            if sig.order == "market":
                pending = None
                open_pos(i, sig, X.market_fill(sig.direction, o[i], spr[i], cm))
            elif i - placed > max(sig.expiry_bars, 1):
                pending = None
                skipped["expired"] += 1
            else:
                fn = X.limit_fill if sig.order == "limit" else X.stop_entry_fill
                f = fn(sig.direction, sig.price, o[i], h[i], l[i], spr[i], cm)
                if f is not None:
                    pending = None
                    open_pos(i, sig, f)
        # 2. open position
        if pos is not None:
            sig = pos["sig"]
            if pos["force_next"] and i > pos["i"]:
                close_pos(i, X.market_exit(pos["dir"], o[i], spr[i], cm), pos["force_next"])
            elif (sig.flat_ny_minute is not None and i > pos["i"]
                  and (nydate[i] != nydate[pos["i"]] or nymin[i] >= sig.flat_ny_minute)):
                close_pos(i, X.market_exit(pos["dir"], o[i], spr[i], cm), "session_flat")
            else:
                hit = X.check_exit(pos["dir"], pos["stop"], pos["tp"], o[i], h[i], l[i], spr[i], cm,
                                   allow_tp=i > pos["i"])      # no target on the fill bar (unknown order)
                if hit:
                    close_pos(i, hit[1], hit[0])
        # 3. bar close: schedule forced exits, accept a new signal
        if pos is not None:
            sig = pos["sig"]
            if (pos["dir"] == 1 and ex_l[i]) or (pos["dir"] == -1 and ex_s[i]):
                pos["force_next"] = "signal_exit"
            elif sig.max_hold_bars and i - pos["i"] >= sig.max_hold_bars:
                pos["force_next"] = "time_exit"
        s = by_idx.get(i)
        if s is not None:
            if pos is not None or pending is not None:
                skipped["busy"] += 1
            elif not rm.can_trade():
                skipped["risk_locked"] += 1
            elif ddl is not None and ddl.update(equity):
                skipped["dd_locked"] += 1
            elif i + 1 < n:
                pending = (s, i)
    if pos is not None:                                  # data ended: mark to the last close
        close_pos(n - 1, c[n - 1], "end_of_data")
    return {"trades": trades, "skipped": skipped, "final_equity": equity, "locks": rm.locks}
