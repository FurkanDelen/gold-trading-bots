"""Strategy E - Session opening-range breakout (M15), DST-aware.

London: opening range = first `range_minutes` after 08:00 London local time.
New York: opening range = first `range_minutes` after 08:30 NY local time (US data release).
Both clocks come from data/timeutils (handles the weeks when US and UK DST differ).
Breakout confirmation: an M15 close beyond the range during the entry window.
Market entry next open; stop = opposite side of the range; target rr x risk;
flat at the session's NY flat time. One trade per session per day. Range size must be
between min/max_range_atr x ATR(14, M15).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base_strategy import Signal, Strategy


class SessionBreakout(Strategy):
    name = "E_session_breakout"
    primary_tf = "M15"
    required_tfs = ("M15",)

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        d, p = data["M15"], self.p
        a = I.atr(d, 14).to_numpy()
        c, h, l = d.close.to_numpy(), d.high.to_numpy(), d.low.to_numpy()
        date = d["ny_date"].to_numpy()
        # contiguous blocks of bars per NY calendar date (data is time-ordered)
        cut = np.flatnonzero(date[1:] != date[:-1]) + 1
        blocks = np.split(np.arange(len(d)), cut)
        out = []
        for sess, cfg in p["sessions"].items():
            clock = d["london_min"].to_numpy() if sess == "london" else d["ny_min"].to_numpy()
            start = cfg["range_start_london"] if sess == "london" else cfg["range_start_ny"]
            r_end, w_end = start + cfg["range_minutes"], start + cfg["range_minutes"] + cfg["entry_window_minutes"]
            in_range = (clock >= start) & (clock < r_end)
            in_window = (clock >= r_end) & (clock < w_end)
            for blk in blocks:
                rr_idx = blk[in_range[blk]]
                win_idx = blk[in_window[blk]]
                if len(rr_idx) < max(1, cfg["range_minutes"] // 15) or not len(win_idx):
                    continue
                hi, lo = h[rr_idx].max(), l[rr_idx].min()
                atr_i = a[rr_idx[-1]]
                if np.isnan(atr_i) or not (p["min_range_atr"] * atr_i <= hi - lo <= p["max_range_atr"] * atr_i):
                    continue
                for i in win_idx:
                    if c[i] > hi or c[i] < lo:
                        dr = 1 if c[i] > hi else -1
                        out.append(self._sig(d, i, dr, "market", lo if dr == 1 else hi, rr=p["rr"],
                                             flat_ny_minute=cfg["flat_ny"],
                                             reason=f"{sess} opening range {lo:.2f}-{hi:.2f} broken, "
                                                    f"M15 close {c[i]:.2f}"))
                        break
        return sorted(out, key=lambda s: s.idx)
