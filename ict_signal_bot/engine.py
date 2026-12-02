"""ICT 2022 model setup detection.

Long setup (short is the exact mirror):
  1. Inside/just before a killzone, price takes a sell-side liquidity pool
     (previous day low, Asia low, London low, optionally an unswept swing low).
  2. Within `mss_window` bars, a candle closes above the last swing high that
     formed before the sweep low (market structure shift) and the leg contains
     a displacement candle.
  3. The leg left a bullish FVG that price has not traded back into yet.
  4. Signal = BUY LIMIT at the FVG, stop beyond the sweep low, fixed-RR target.

A signal at bar i only uses bars <= i (bar i closed), so live and backtest agree.
"""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, asdict, field

import numpy as np
import pandas as pd

from .config import SERVER_MINUS_NY_HOURS, StrategyParams

LONG_NAMES = {"pd": "Önceki gün dibi (PDL)", "asia": "Asya dibi",
              "london": "Londra dibi", "swing": "Swing dibi"}
SHORT_NAMES = {"pd": "Önceki gün tepesi (PDH)", "asia": "Asya tepesi",
               "london": "Londra tepesi", "swing": "Swing tepesi"}


@dataclass
class Signal:
    idx: int
    time: pd.Timestamp
    direction: str
    entry: float
    sl: float
    tp: float
    risk: float
    killzone: str
    level: str
    sweep_price: float
    fvg_low: float
    fvg_high: float
    meta: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["time"] = str(self.time)
        return d


def prepare(df: pd.DataFrame) -> dict:
    t = pd.to_datetime(df["time"])
    ny = t - pd.Timedelta(hours=SERVER_MINUS_NY_HOURS)
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    prev_c = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    atr = pd.Series(tr).rolling(14, min_periods=1).mean().to_numpy()
    day = (((ny + pd.Timedelta(hours=6)).dt.floor("D") - pd.Timestamp("1970-01-01"))
           // pd.Timedelta(days=1)).to_numpy()
    return {
        "time": t.to_numpy(), "o": o, "h": h, "l": l, "c": c, "atr": atr,
        "nymin": (ny.dt.hour * 60 + ny.dt.minute).to_numpy(),
        "day": day,
        "hour": (t.dt.floor("h").astype("int64")).to_numpy(),
        "spread": df["spread"].to_numpy(float) if "spread" in df else np.zeros(len(df)),
    }


def _h1_bias(c: np.ndarray, hour: np.ndarray) -> np.ndarray:
    """Per bar: last *completed* H1 close above its EMA50 (bullish for this price series)."""
    s = pd.Series(c).groupby(hour).last()
    ema = s.ewm(span=50, adjust=False).mean()
    ok = (s.shift(1) > ema.shift(1))
    return pd.Series(hour).map(ok).fillna(False).to_numpy(bool)


def _swings(h: np.ndarray, l: np.ndarray):
    n = len(h)
    lows, highs = [], []
    for k in range(2, n - 2):
        if l[k] < l[k - 1] and l[k] < l[k - 2] and l[k] <= l[k + 1] and l[k] <= l[k + 2]:
            lows.append(k)
        if h[k] > h[k - 1] and h[k] > h[k - 2] and h[k] >= h[k + 1] and h[k] >= h[k + 2]:
            highs.append(k)
    return lows, highs


def _kz_name(m: int, p: StrategyParams, lead: int = 0):
    for name, start, end in p.killzones:
        if start - lead <= m < end:
            return name
    return None


def _scan_long(a: dict, o, h, l, c, p: StrategyParams, names: dict) -> list[dict]:
    atr, nymin, day = a["atr"], a["nymin"], a["day"]
    n = len(c)
    body = np.abs(c - o)
    swing_lows, swing_highs = _swings(h, l)
    bias_h1 = _h1_bias(c, a["hour"])

    out = []
    cur_day = None
    d_hi = d_lo = d_close = None
    prev = None              # (high, low, close) of previous trading day
    asia_lo = london_lo = None
    swept: set = set()
    state = None             # active sweep

    for i in range(n):
        m = int(nymin[i])
        if day[i] != cur_day:
            if cur_day is not None:
                prev = (d_hi, d_lo, d_close)
            cur_day = day[i]
            d_hi, d_lo = h[i], l[i]
            asia_lo = london_lo = None
            swept = set()
            state = None

        after_midnight = m < 1080
        # ---- 1. liquidity levels known before bar i
        levels = []
        if prev is not None:
            levels.append(("pd", prev[1]))
        if after_midnight and asia_lo is not None:
            levels.append(("asia", asia_lo))
        if after_midnight and m >= 300 and london_lo is not None:
            levels.append(("london", london_lo))
        if p.levels == "session+swing":
            j = bisect_left(swing_lows, i - 2)          # swings with k <= i-3
            for k in swing_lows[max(0, j - 2):j]:
                if k >= i - p.swing_lookback and l[k + 1:i].min(initial=np.inf) > l[k]:
                    levels.append((f"swing{k}", l[k]))

        in_sweep_window = _kz_name(m, p, p.sweep_lead_min) is not None
        for key, price in levels:
            if key in swept or not (l[i] < price):
                continue
            swept.add(key)
            if in_sweep_window and (state is None or l[i] < state["low"]):
                state = {"low": l[i], "low_idx": i, "start": i, "level_price": price,
                         "level": names["swing" if key.startswith("swing") else key]}

        if state is not None and l[i] < state["low"]:
            state["low"], state["low_idx"] = l[i], i

        # ---- 2. MSS + displacement + FVG
        if state is not None and i > state["low_idx"]:
            li = state["low_idx"]
            j = bisect_left(swing_highs, li)
            ref = None
            for k in reversed(swing_highs[max(0, j - 5):j]):
                if k + 2 <= i and k >= li - p.swing_lookback:
                    ref = h[k]
                    break
            if ref is None:
                ref = h[max(0, li - 12):li].max(initial=-np.inf)
            if c[i] > ref:
                sig = None
                kz = _kz_name(m, p)
                disp_ok = body[li:i + 1].max() >= p.disp_atr_mult * atr[i]
                bias_ok = True
                if p.bias == "h1_ema":
                    bias_ok = bool(bias_h1[i])
                elif p.bias == "pd_range":
                    bias_ok = prev is not None and prev[2] > (prev[0] + prev[1]) / 2
                if kz and disp_ok and bias_ok:
                    best = None
                    for k in range(li + 2, i + 1):
                        bottom, top = h[k - 2], l[k]
                        gap = top - bottom
                        if gap < p.fvg_min_atr * atr[i]:
                            continue
                        entry = top if p.entry == "top" else (top + bottom) / 2
                        if k < i and l[k + 1:i + 1].min() <= entry:
                            continue
                        if best is None or gap > best[0]:
                            best = (gap, bottom, top, entry)
                    if best:
                        _, bottom, top, entry = best
                        sl = state["low"] - p.sl_buffer_atr * atr[i]
                        risk = entry - sl
                        if p.min_risk_atr * atr[i] <= risk <= p.max_risk_atr * atr[i]:
                            sig = dict(idx=i, entry=entry, sl=sl, tp=entry + p.rr * risk,
                                       risk=risk, killzone=kz, level=state["level"],
                                       sweep_price=state["low"], fvg_low=bottom, fvg_high=top,
                                       meta=dict(
                                           atr=float(atr[i]),
                                           sweep_depth_atr=float((state["level_price"] - state["low"]) / atr[i]),
                                           disp_atr=float(body[li:i + 1].max() / atr[i]),
                                           bars_to_mss=int(i - li),
                                           fvg_atr=float((top - bottom) / atr[i]),
                                           risk_atr=float(risk / atr[i]),
                                           mss_ext_atr=float((c[i] - ref) / atr[i]),
                                           h1_aligned=bool(bias_h1[i]),
                                           pd_aligned=bool(prev is not None and prev[2] > (prev[0] + prev[1]) / 2),
                                           day_high=float(d_hi), day_low=float(d_lo),
                                       ))
                if sig:
                    out.append(sig)
                state = None
        if state is not None and i - state["start"] >= p.mss_window:
            state = None

        # ---- 3. update session stats with bar i
        d_hi, d_lo, d_close = max(d_hi, h[i]), min(d_lo, l[i]), c[i]
        if 1200 <= m < 1440:
            asia_lo = l[i] if asia_lo is None else min(asia_lo, l[i])
        if 120 <= m < 300:
            london_lo = l[i] if london_lo is None else min(london_lo, l[i])
    return out


def find_signals(df: pd.DataFrame, p: StrategyParams) -> list[Signal]:
    a = prepare(df)
    longs = _scan_long(a, a["o"], a["h"], a["l"], a["c"], p, LONG_NAMES)
    shorts = _scan_long(a, -a["o"], -a["l"], -a["h"], -a["c"], p, SHORT_NAMES)
    raw = [(s, "LONG") for s in longs]
    for s in shorts:
        s = dict(s, entry=-s["entry"], sl=-s["sl"], tp=-s["tp"], sweep_price=-s["sweep_price"],
                 fvg_low=-s["fvg_high"], fvg_high=-s["fvg_low"],
                 meta=dict(s["meta"], day_high=-s["meta"]["day_low"], day_low=-s["meta"]["day_high"]))
        raw.append((s, "SHORT"))
    raw.sort(key=lambda x: x[0]["idx"])

    seen, out = set(), []
    for s, d in raw:
        key = (int(a["day"][s["idx"]]), s["killzone"])
        if key in seen:
            continue                      # max one signal per killzone
        seen.add(key)
        out.append(Signal(time=pd.Timestamp(a["time"][s["idx"]]), direction=d, **s))
    return out
