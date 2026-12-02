"""Trade simulation, metrics and the in-sample / out-of-sample validation run.

Prices in MT5 bars are BID. Long: filled when ask (low+spread) <= entry, stopped
when bid <= SL, target when bid >= TP. Short: filled when bid >= entry, stopped
when ask >= SL, target when ask <= TP. If SL and TP fall in the same bar it is
counted as a loss. Only one order/position at a time.
"""
from __future__ import annotations

import itertools
import json
from dataclasses import replace

import numpy as np
import pandas as pd

from . import config
from .config import StrategyParams
from .engine import Signal, find_signals, prepare


def simulate_one(sig: Signal, a: dict, p: StrategyParams, end: int | None = None) -> dict:
    """Return {'status': pending|open|cancelled|win|loss|timeout, 'r', 'fill_idx', 'exit_idx'}."""
    h, l, c, spr, nymin = a["h"], a["l"], a["c"], a["spread"], a["nymin"]
    n = len(h) if end is None else min(end, len(h))
    long = sig.direction == "LONG"
    fill = None
    sl, banked, left, partial_done = sig.sl, 0.0, 1.0, False
    for b in range(sig.idx + 1, n):
        if fill is None:
            if b - sig.idx > p.expiry_bars:
                return {"status": "cancelled", "r": 0.0, "fill_idx": None, "exit_idx": b}
            touched = (l[b] + spr[b] <= sig.entry) if long else (h[b] >= sig.entry)
            if touched:
                fill = b
                stop_now = (l[b] <= sig.sl) if long else (h[b] + spr[b] >= sig.sl)
                if stop_now:
                    return {"status": "loss", "r": -1.0, "fill_idx": b, "exit_idx": b}
                continue
            target_first = (h[b] >= sig.tp) if long else (l[b] + spr[b] <= sig.tp)
            if target_first:
                return {"status": "cancelled", "r": 0.0, "fill_idx": None, "exit_idx": b}
            continue
        stop = (l[b] <= sl) if long else (h[b] + spr[b] >= sl)
        target = (h[b] >= sig.tp) if long else (l[b] + spr[b] <= sig.tp)
        if stop:   # stop checked first: conservative when both are inside one bar
            r = banked + left * (-1.0 if sl == sig.sl else 0.0)
            return {"status": "loss" if r < 0 else ("be" if r == 0 else "partial"),
                    "r": float(r), "fill_idx": fill, "exit_idx": b}
        if target:
            return {"status": "win", "r": float(banked + left * p.rr), "fill_idx": fill, "exit_idx": b}
        if b - fill >= p.max_hold_bars or (p.flat_ny_close and 960 <= nymin[b] < 1080):
            px = c[b] if long else c[b] + spr[b]
            r = banked + left * ((px - sig.entry) if long else (sig.entry - px)) / sig.risk
            return {"status": "timeout", "r": float(r), "fill_idx": fill, "exit_idx": b}
        # management, applied after this bar's stop/target checks (takes effect next bar)
        fav = ((h[b] - sig.entry) if long else (sig.entry - l[b] - spr[b])) / sig.risk
        if p.partial_at_r and not partial_done and fav >= p.partial_at_r:
            partial_done = True
            banked += p.partial_frac * p.partial_at_r
            left -= p.partial_frac
            sl = sig.entry
        if p.be_at_r and fav >= p.be_at_r:
            sl = sig.entry
    return {"status": "open" if fill is not None else "pending", "r": 0.0,
            "fill_idx": fill, "exit_idx": None}


def run(df: pd.DataFrame, p: StrategyParams) -> list[dict]:
    a = prepare(df)
    trades, busy_until = [], -1
    for s in find_signals(df, p):
        if s.idx <= busy_until:
            continue
        res = simulate_one(s, a, p)
        if res["exit_idx"] is None:
            continue
        busy_until = res["exit_idx"]
        if res["status"] == "cancelled":
            continue
        trades.append({**s.as_dict(), **res})
    return trades


def metrics(trades: list[dict], months: float) -> dict:
    r = np.array([t["r"] for t in trades], float)
    if len(r) == 0:
        return {"trades": 0, "win_rate": 0.0, "expectancy_r": 0.0, "total_r": 0.0,
                "profit_factor": 0.0, "max_dd_r": 0.0, "per_month": 0.0}
    gains, losses = r[r > 0].sum(), -r[r < 0].sum()
    eq = np.cumsum(r)
    dd = float((np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max())
    return {
        "trades": int(len(r)),
        "win_rate": round(float((r > 0).mean()) * 100, 1),
        "expectancy_r": round(float(r.mean()), 3),
        "total_r": round(float(r.sum()), 2),
        "profit_factor": round(float(gains / losses), 2) if losses > 0 else float("inf"),
        "max_dd_r": round(dd, 2),
        "per_month": round(len(r) / months, 1),
    }


# Acceptance gate, fixed before looking at out-of-sample data.
GATE = {"min_trades": 30, "min_pf": 1.25, "min_expectancy_r": 0.15, "max_dd_r": 10.0,
        "min_robust_share": 0.6}

GRID = {
    "bias": ["none", "h1_ema", "pd_range"],
    "rr": [2.0, 3.0],
    "entry": ["top", "ce"],
    "levels": ["session", "session+swing"],
    "killzones": [(("Londra", 120, 300), ("NY AM", 420, 600)), (("NY AM", 420, 600),)],
}


def _months(df: pd.DataFrame) -> float:
    return (df["time"].iloc[-1] - df["time"].iloc[0]).days / 30.44


def validate(df: pd.DataFrame, is_share: float = 0.6, top_k: int = 5) -> dict:
    cut = int(len(df) * is_share)
    df_is, df_oos = df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)
    m_is, m_oos = _months(df_is), _months(df_oos)

    rows = []
    keys = list(GRID)
    for combo in itertools.product(*(GRID[k] for k in keys)):
        p = replace(config.DEFAULT_PARAMS, **dict(zip(keys, combo)))
        rows.append((p, metrics(run(df_is, p), m_is)))

    eligible = [x for x in rows if x[1]["trades"] >= 40]
    eligible.sort(key=lambda x: (x[1]["expectancy_r"], x[1]["total_r"]), reverse=True)
    top = eligible[:top_k]
    if not top:
        return {"passed": False, "reason": "In-sample'da yeterli islem yok", "grid": len(rows)}

    oos = [(p, mi, metrics(run(df_oos, p), m_oos)) for p, mi in top]
    best_p, best_is, best_oos = oos[0]
    robust = sum(1 for _, _, mo in oos if mo["expectancy_r"] > 0) / len(oos)

    checks = {
        "oos_trades": best_oos["trades"] >= GATE["min_trades"],
        "oos_pf": best_oos["profit_factor"] >= GATE["min_pf"],
        "oos_expectancy": best_oos["expectancy_r"] >= GATE["min_expectancy_r"],
        "oos_dd": best_oos["max_dd_r"] <= GATE["max_dd_r"],
        "is_positive": best_is["expectancy_r"] > 0,
        "robustness": robust >= GATE["min_robust_share"],
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "gate": GATE,
        "params": best_p.as_dict(),
        "in_sample": {"from": str(df_is.time.iloc[0]), "to": str(df_is.time.iloc[-1]), **best_is},
        "out_of_sample": {"from": str(df_oos.time.iloc[0]), "to": str(df_oos.time.iloc[-1]), **best_oos},
        "robust_share": robust,
        "top_k": [{"params": {k: getattr(p, k) for k in keys}, "is": mi, "oos": mo} for p, mi, mo in oos],
        "grid_size": len(rows),
    }


def main():
    from .data import load_history
    df = load_history(refresh=True)
    res = validate(df)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "validation.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({k: res.get(k) for k in ("passed", "checks", "in_sample", "out_of_sample",
                                             "robust_share", "params")},
                     indent=2, ensure_ascii=False, default=str))
    for row in res.get("top_k", []):
        print(row["params"], "IS", row["is"]["expectancy_r"], row["is"]["trades"],
              "OOS", row["oos"]["expectancy_r"], row["oos"]["trades"], row["oos"]["profit_factor"])


if __name__ == "__main__":
    main()
