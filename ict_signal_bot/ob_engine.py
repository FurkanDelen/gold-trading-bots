"""ICT order block model on H1 (long; short is the exact mirror).

At bar i (closed):
  1. Break of structure: close[i] is the first close above the last confirmed swing high.
  2. The leg low is the lowest low between that swing high and i. The order block is the
     last bearish candle (close < open) from 3 bars before the leg low up to i-1.
  3. The move away from the OB must contain a displacement candle (body >= disp x ATR),
     optionally leave a bullish FVG, and the OB must not have been revisited yet.
  4. Signal = BUY LIMIT at the OB top (or its mean threshold), stop below the OB / leg low,
     fixed-RR target. Optional daily trend filter (last completed D1 close vs EMA50).
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from .config import StrategyParams, SERVER_MINUS_NY_HOURS
from .engine import Signal, _swings


@dataclass(frozen=True)
class OBParams:
    entry: str = "top"          # "top" (OB high/low edge) or "mt" (mean threshold, 50% of body)
    rr: float = 2.0
    bias: str = "none"          # "none" or "d1_ema"
    require_fvg: bool = False
    disp_atr_mult: float = 1.0
    sl_buffer_atr: float = 0.2
    min_risk_atr: float = 0.3
    max_risk_atr: float = 5.0
    expiry_bars: int = 24       # limit valid 24 H1 bars
    max_hold_bars: int = 120    # 5 trading days
    min_spread: float = 0.25

    def sim_params(self) -> StrategyParams:
        """Trade-simulation settings shared with backtest.simulate_one."""
        return replace(StrategyParams(), rr=self.rr, expiry_bars=self.expiry_bars,
                       max_hold_bars=self.max_hold_bars, flat_ny_close=False)


def prepare_h1(df: pd.DataFrame, p: OBParams) -> dict:
    t = pd.to_datetime(df["time"])
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    prev_c = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    ny = t - pd.Timedelta(hours=SERVER_MINUS_NY_HOURS)
    return {
        "time": t.to_numpy(), "o": o, "h": h, "l": l, "c": c,
        "atr": pd.Series(tr).rolling(14, min_periods=1).mean().to_numpy(),
        "nymin": (ny.dt.hour * 60 + ny.dt.minute).to_numpy(),
        "day": t.dt.floor("D").to_numpy(),
        "spread": np.maximum(df["spread"].to_numpy(float), p.min_spread),
    }


def _d1_bias(c: np.ndarray, day: np.ndarray) -> np.ndarray:
    s = pd.Series(c).groupby(day).last()
    ema = s.ewm(span=50, adjust=False).mean()
    ok = s.shift(1) > ema.shift(1)              # last *completed* day
    return pd.Series(day).map(ok).fillna(False).to_numpy(bool)


def _scan_long(o, h, l, c, atr, day, p: OBParams) -> list[dict]:
    n = len(c)
    _, swing_highs = _swings(h, l)
    bias = _d1_bias(c, day) if p.bias == "d1_ema" else None
    out = []
    sh_ptr = 0
    last_sh = None                  # (index, price) of the latest confirmed, unbroken swing high
    for i in range(n):
        while sh_ptr < len(swing_highs) and swing_highs[sh_ptr] + 2 <= i - 1:
            k = swing_highs[sh_ptr]
            last_sh = (k, h[k])
            sh_ptr += 1
        if last_sh is None:
            continue
        k_sh, level = last_sh
        if not (c[i] > level and c[i - 1] <= level):
            continue
        last_sh = None              # broken: wait for the next swing high
        seg = l[k_sh:i + 1]
        j_low = k_sh + int(np.argmin(seg))
        ob = None
        for k in range(i - 1, max(j_low - 4, 0), -1):
            if c[k] < o[k]:
                ob = k
                break
        if ob is None:
            continue
        if np.abs(c[ob + 1:i + 1] - o[ob + 1:i + 1]).max(initial=0) < p.disp_atr_mult * atr[i]:
            continue
        if p.require_fvg and not any(l[m] > h[m - 2] for m in range(ob + 2, i + 1)):
            continue
        entry = h[ob] if p.entry == "top" else (o[ob] + c[ob]) / 2
        # mitigated = price came back to the entry after it had closed away from the OB
        away = next((m for m in range(ob + 1, i + 1) if c[m] > h[ob]), i)
        if away < i and l[away + 1:i + 1].min() <= entry:
            continue
        if bias is not None and not bias[i]:
            continue
        sl = min(l[ob], l[j_low]) - p.sl_buffer_atr * atr[i]
        risk = entry - sl
        if not (p.min_risk_atr * atr[i] <= risk <= p.max_risk_atr * atr[i]):
            continue
        out.append(dict(idx=i, entry=entry, sl=sl, tp=entry + p.rr * risk, risk=risk,
                        killzone="H1", level="Order block", sweep_price=l[j_low],
                        fvg_low=l[ob], fvg_high=h[ob],
                        meta={"ob_idx": int(ob), "atr": float(atr[i])}))
    return out


def find_ob_signals(df: pd.DataFrame, p: OBParams) -> tuple[list[Signal], dict]:
    a = prepare_h1(df, p)
    longs = _scan_long(a["o"], a["h"], a["l"], a["c"], a["atr"], a["day"], p)
    shorts = _scan_long(-a["o"], -a["l"], -a["h"], -a["c"], a["atr"], a["day"], p)
    sigs = [Signal(time=pd.Timestamp(a["time"][s["idx"]]), direction="LONG", **s) for s in longs]
    for s in shorts:
        s = dict(s, entry=-s["entry"], sl=-s["sl"], tp=-s["tp"], sweep_price=-s["sweep_price"],
                 fvg_low=-s["fvg_high"], fvg_high=-s["fvg_low"])
        sigs.append(Signal(time=pd.Timestamp(a["time"][s["idx"]]), direction="SHORT", **s))
    sigs.sort(key=lambda s: s.idx)
    return sigs, a
