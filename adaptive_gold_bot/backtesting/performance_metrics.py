"""Performance metrics from a trade list (closed-trade equity)."""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_RELIABLE_TRADES = 100


def metrics(trades: list[dict], initial_equity: float, start: pd.Timestamp, end: pd.Timestamp) -> dict:
    years = max((pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25, 1e-9)
    base = {"trades": len(trades), "trades_per_year": round(len(trades) / years, 1),
            "reliable": len(trades) >= MIN_RELIABLE_TRADES}
    if not trades:
        return base | {"total_return_pct": 0.0, "net_profit": 0.0}
    t = pd.DataFrame(trades)
    pnl, r = t["pnl"].to_numpy(float), t["r"].to_numpy(float)
    gains, losses = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    eq = initial_equity + np.cumsum(pnl)
    peak = np.maximum.accumulate(np.concatenate([[initial_equity], eq]))[1:]
    dd = float(((peak - eq) / peak).max() * 100)
    # daily equity (closed trades) for Sharpe / Sortino
    ex = pd.DatetimeIndex(pd.to_datetime(t["exit_time"]))
    daily = pd.Series(pnl, index=ex).groupby(ex.normalize()).sum()
    days = pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize(), freq="B")
    daily = daily.reindex(days, fill_value=0.0)
    eq_d = initial_equity + daily.cumsum()
    ret = eq_d.pct_change().fillna(daily.iloc[0] / initial_equity)
    sd, dsd = ret.std(), ret[ret < 0].std()
    monthly = pd.Series(pnl, index=ex).groupby(ex.to_period("M")).sum()
    dur_h = (pd.to_datetime(t["exit_time"]) - pd.to_datetime(t["entry_time"])).dt.total_seconds() / 3600
    return base | {
        "total_return_pct": round(float((eq[-1] / initial_equity - 1) * 100), 2),
        "net_profit": round(float(pnl.sum()), 2),
        "profit_factor": round(float(gains / losses), 3) if losses > 0 else None,
        "win_rate_pct": round(float((pnl > 0).mean() * 100), 1),
        "max_drawdown_pct": round(dd, 2),
        "sharpe": round(float(ret.mean() / sd * np.sqrt(252)), 2) if sd > 0 else None,
        "sortino": round(float(ret.mean() / dsd * np.sqrt(252)), 2) if dsd and dsd > 0 else None,
        "avg_r": round(float(r.mean()), 3),
        "expectancy_usd": round(float(pnl.mean()), 2),
        "t_stat_r": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2) if len(r) > 2 else None,
        "avg_duration_h": round(float(dur_h.mean()), 1),
        "swap_total": round(float(t["swap"].sum()), 2),
        "months_positive_pct": round(float((monthly > 0).mean() * 100), 1),
        "monthly_pnl": {str(k): round(float(v), 2) for k, v in monthly.items()},
        "exit_reasons": t["exit_reason"].value_counts().to_dict(),
    }
