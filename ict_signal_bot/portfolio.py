"""Portfolio test of the Asia breakout (F2 filter) at a fixed 0.01 lot.

Pre-registered: portfolios P1/P2/P3, optional drawdown brake, $30 risk cap per trade,
slippage per trade. Pick by % profitable months in 2014-2020, confirm in 2021-2026.
Run: python -m ict_signal_bot.portfolio
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config
from . import strategies as S

F2 = {"min_prev_move_atr": -3.0}
RISK_CAP_USD = 30.0
MARKETS = {  # min spread floor, slippage (price units), USD P&L of 0.01 lot per 1.0 price move
    "GOLD": (0.30, 0.30, lambda px: 1.0),
    "USDJPY": (0.0, 0.02, lambda px: 1000.0 / px),
    "GBPUSD": (0.0, 0.0001, lambda px: 1000.0),
    "EURUSD": (0.0, 0.0001, lambda px: 1000.0),
}
PORTFOLIOS = {"P1_gold_jpy": ["GOLD", "USDJPY"], "P2_+gbp": ["GOLD", "USDJPY", "GBPUSD"],
              "P3_all4": ["GOLD", "USDJPY", "GBPUSD", "EURUSD"]}
BRAKE_USD = 150.0


def market_trades(sym: str, start: str, end: str) -> list[dict]:
    msp, slip, k = MARKETS[sym]
    df = S._slice(pd.read_csv(config.DATA_DIR / f"{sym}_H1.csv", parse_dates=["time"]),
                  str(pd.Timestamp(start) - pd.Timedelta(days=40)), end)
    out = []
    for t in S.asia_breakout(df, 2.0, "opp", "none", min_spread=msp, filters=F2):
        if t["time"] < start:
            continue
        kk = k(t["entry"])
        t["sym"], t["risk_usd"] = sym, t["risk"] * kk
        t["usd"] = (t["r"] * t["risk"] - slip) * kk
        if t["risk_usd"] <= RISK_CAP_USD:
            out.append(t)
    return out


def equity(trades: list[dict], brake: bool) -> dict:
    bal, pk, dd, low = 1000.0, 1000.0, 0.0, 1000.0
    brake_ref = bal                     # reference for the brake (reset after resuming)
    paused, taken = False, []
    for t in sorted(trades, key=lambda x: x["time"]):
        if paused:
            if t["usd"] > 0:            # resume after a winning trade on paper
                paused = False
                brake_ref = bal
            continue
        bal += t["usd"]
        taken.append(t)
        pk, low, brake_ref = max(pk, bal), min(low, bal), max(brake_ref, bal)
        dd = max(dd, pk - bal)          # true drawdown from the all-time peak
        if brake and brake_ref - bal >= BRAKE_USD:
            paused = True
    m = pd.Series([t["usd"] for t in taken], index=pd.to_datetime([t["time"] for t in taken]).to_period("M"))
    m = m.groupby(level=0).sum()
    r3 = m.rolling(3).sum().dropna()
    return {"trades": len(taken), "end": round(bal), "max_dd": round(dd), "low": round(low),
            "months_pos_pct": round(float((m > 0).mean() * 100), 1),
            "q_pos_pct": round(float((r3 > 0).mean() * 100), 1),
            "worst_month": round(float(m.min())), "best_month": round(float(m.max())),
            "per_day": round(len(taken) / max(1, (m.index[-1] - m.index[0]).n + 1) / 21, 2)}


def main():
    res = {}
    for per, a, b in (("2014-2020", "2014-01-01", "2021-01-01"), ("2021-2026", "2021-01-01", "2100-01-01")):
        cache = {s: market_trades(s, a, b) for s in MARKETS}
        for name, syms in PORTFOLIOS.items():
            tr = [t for s in syms for t in cache[s]]
            for brake in (False, True):
                key = f"{per}|{name}|{'brake' if brake else 'no_brake'}"
                res[key] = equity(tr, brake)
                print(f"{per} {name:12s} {'FREN' if brake else '    '} {res[key]}")
        print()
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "portfolio.json").write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
