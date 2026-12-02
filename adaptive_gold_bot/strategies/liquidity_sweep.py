"""Strategy F - Liquidity sweep + market structure shift + FVG (M15).

Long (short is the exact mirror):
  1. In a killzone, price trades below a sell-side level: previous trading day's low or an
     unswept confirmed swing low from the last `level_lookback_bars`.
  2. Within `mss_window_bars`, a close above the last confirmed swing high formed before the
     sweep low (MSS/CHOCH) with a displacement candle (body >= displacement_atr x ATR).
  3. The leg left a bullish FVG (low[k] > high[k-2], gap >= fvg_min_atr x ATR) not yet revisited.
  4. Entry: BUY LIMIT at the FVG midpoint ("ce") or top, valid `expiry_bars`;
     stop: sweep low - buffer; target rr x risk; flat at NY `flat_ny`.
One signal per killzone per day. Filters kept moderate so the strategy actually trades.
"""
from __future__ import annotations

from bisect import bisect_left

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy


def _scan(o, h, l, c, atr, nymin, day, p) -> list[dict]:
    n = len(c)
    sh, sl = I.swing_points(pd.DataFrame({"high": h, "low": l}), p["swing_left"], p["swing_right"])
    lows, highs = list(np.flatnonzero(sl)), list(np.flatnonzero(sh))
    right = p["swing_right"]
    body = np.abs(c - o)
    kz = p["killzones_ny"]

    def zone(m):
        for k, (a_, b_) in enumerate(kz):
            if a_ <= m < b_:
                return k
        return None

    out, state, used, swept = [], None, set(), set()
    cur_day, d_lo, prev_lo = None, None, None
    for i in range(n):
        if day[i] != cur_day:
            prev_lo, cur_day, d_lo, state = d_lo, day[i], l[i], None
        z = zone(int(nymin[i]))
        # 1. levels known before bar i
        levels = []
        if prev_lo is not None and ("pd", cur_day) not in swept:
            levels.append((("pd", cur_day), prev_lo, "previous-day low"))
        j = bisect_left(lows, i - right)
        for k in lows[max(0, j - 3):j]:
            if k >= i - p["level_lookback_bars"] and ("sw", k) not in swept and l[k + 1:i].min(initial=np.inf) > l[k]:
                levels.append((("sw", k), l[k], "swing low"))
        for key, price, label in levels:
            if l[i] < price:
                swept.add(key)
                if z is not None and (state is None or l[i] < state["low"]):
                    state = {"low": l[i], "low_idx": i, "start": i, "label": label}
        if state is not None and l[i] < state["low"]:
            state["low"], state["low_idx"] = l[i], i
        # 2-4. MSS + displacement + FVG
        if state is not None and i > state["low_idx"] and z is not None and (cur_day, z) not in used:
            li = state["low_idx"]
            jh = bisect_left(highs, li)
            ref = next((h[k] for k in reversed(highs[max(0, jh - 5):jh]) if k + right <= i), None)
            if ref is not None and c[i] > ref:
                if body[li:i + 1].max() >= p["displacement_atr"] * atr[i]:
                    best = None
                    for k in range(li + 2, i + 1):
                        bottom, top = h[k - 2], l[k]
                        if top - bottom < p["fvg_min_atr"] * atr[i]:
                            continue
                        entry = (top + bottom) / 2 if p["entry"] == "ce" else top
                        if k < i and l[k + 1:i + 1].min() <= entry:
                            continue
                        best = (bottom, top, entry)
                    if best:
                        bottom, top, entry = best
                        stop = state["low"] - p["stop_buffer_atr"] * atr[i]
                        risk = entry - stop
                        if p["min_risk_atr"] * atr[i] <= risk <= p["max_risk_atr"] * atr[i]:
                            used.add((cur_day, z))
                            out.append({"idx": i, "entry": entry, "stop": stop, "fvg": (bottom, top),
                                        "label": state["label"], "sweep": state["low"]})
                state = None
        if state is not None and i - state["start"] >= p["mss_window_bars"]:
            state = None
        d_lo = min(d_lo, l[i])
    return out


class LiquiditySweep(Strategy):
    name = "F_liquidity_sweep"
    primary_tf = "M15"
    required_tfs = ("M15",)

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        d, p = data["M15"], self.p
        a = I.atr(d, 14).to_numpy()
        o, h, l, c = (d[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        nymin, day = d["ny_min"].to_numpy(), d["trade_day"].to_numpy()
        raw = [(s, 1) for s in _scan(o, h, l, c, a, nymin, day, p)]
        raw += [(s, -1) for s in _scan(-o, -l, -h, -c, a, nymin, day, p)]
        out = []
        for s, dr in sorted(raw, key=lambda x: x[0]["idx"]):
            entry, stop = s["entry"] * dr, s["stop"] * dr
            side = "sell-side" if dr == 1 else "buy-side"
            label = s["label"] if dr == 1 else s["label"].replace("low", "high")
            out.append(self._sig(d, s["idx"], dr, "limit", stop, price=float(entry), rr=p["rr"],
                                 expiry_bars=p["expiry_bars"], flat_ny_minute=p["flat_ny"],
                                 reason=f"{side} liquidity swept ({label}), MSS with displacement, "
                                        f"limit at FVG {'midpoint' if p['entry'] == 'ce' else 'edge'}"))
        return out
