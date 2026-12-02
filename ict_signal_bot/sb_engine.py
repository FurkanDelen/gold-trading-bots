"""ICT Silver Bullet on M5.

Windows (NY time): London 03:00-04:00, AM 10:00-11:00, PM 14:00-15:00.
Long setup (short is the exact mirror), at bar k (closed):
  * bars k-2, k-1, k are all inside the window
  * bullish FVG: low[k] > high[k-2], gap >= fvg_min_atr x ATR
  * displacement: candle k-1 is bullish with body >= disp_atr x ATR
  * optional: a sell-side sweep in the 2 hours before (lowest low of the last 24 bars
    is below the lowest low of the 24 bars before them)
  * entry: BUY LIMIT at the FVG top ("top") or its 50% ("ce"), valid until the window ends
  * stop: lowest low of the last 6 bars (the displacement leg) - 0.1 ATR
  * target: fixed RR; flat by NY 16:00
One signal per window per day.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .engine import Signal, prepare

WINDOWS = {"SB Londra": (180, 240), "SB NY AM": (600, 660), "SB NY PM": (840, 900)}


@dataclass(frozen=True)
class SBParams:
    entry: str = "top"
    rr: float = 2.0
    need_sweep: bool = False
    disp_atr: float = 1.0
    fvg_min_atr: float = 0.1
    sl_buffer_atr: float = 0.1
    min_risk_atr: float = 0.3
    max_risk_atr: float = 5.0
    windows: tuple = ("SB Londra", "SB NY AM", "SB NY PM")


def _window(m: int, p: SBParams):
    for name in p.windows:
        a, b = WINDOWS[name]
        if a <= m < b:
            return name
    return None


def _scan_long(o, h, l, c, atr, nymin, day, p: SBParams) -> list[dict]:
    out, used = [], set()
    n = len(c)
    for k in range(50, n):
        w = _window(int(nymin[k]), p)
        if w is None or _window(int(nymin[k - 2]), p) != w or day[k - 2] != day[k]:
            continue
        key = (int(day[k]), w)
        if key in used:
            continue
        gap = l[k] - h[k - 2]
        if gap < p.fvg_min_atr * atr[k]:
            continue
        if not (c[k - 1] > o[k - 1] and c[k - 1] - o[k - 1] >= p.disp_atr * atr[k]):
            continue
        if p.need_sweep and not (l[k - 24:k].min() < l[k - 48:k - 24].min()):
            continue
        top, bottom = l[k], h[k - 2]
        entry = top if p.entry == "top" else (top + bottom) / 2
        sl = l[k - 6:k].min() - p.sl_buffer_atr * atr[k]
        risk = entry - sl
        if not (p.min_risk_atr * atr[k] <= risk <= p.max_risk_atr * atr[k]):
            continue
        end = WINDOWS[w][1]
        rem = 0
        while k + rem + 1 < n and nymin[k + rem + 1] < end and day[k + rem + 1] == day[k]:
            rem += 1
        if rem == 0:
            continue                      # FVG completed on the last bar of the window
        used.add(key)
        out.append(dict(idx=k, entry=entry, sl=sl, tp=entry + p.rr * risk, risk=risk, killzone=w,
                        level="FVG", sweep_price=sl, fvg_low=bottom, fvg_high=top,
                        meta={"expiry_bars": rem, "window_end_min": end}))
    return out


def find_sb_signals(df: pd.DataFrame, p: SBParams) -> tuple[list[Signal], dict]:
    a = prepare(df)
    longs = _scan_long(a["o"], a["h"], a["l"], a["c"], a["atr"], a["nymin"], a["day"], p)
    shorts = _scan_long(-a["o"], -a["l"], -a["h"], -a["c"], a["atr"], a["nymin"], a["day"], p)
    sigs = [Signal(time=pd.Timestamp(a["time"][s["idx"]]), direction="LONG", **s) for s in longs]
    for s in shorts:
        s = dict(s, entry=-s["entry"], sl=-s["sl"], tp=-s["tp"], sweep_price=-s["sweep_price"],
                 fvg_low=-s["fvg_high"], fvg_high=-s["fvg_low"])
        sigs.append(Signal(time=pd.Timestamp(a["time"][s["idx"]]), direction="SHORT", **s))
    # one signal per window per day (first one wins, longs and shorts together)
    sigs.sort(key=lambda s: s.idx)
    seen, out = set(), []
    for s in sigs:
        key = (int(a["day"][s.idx]), s.killzone)
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out, a
