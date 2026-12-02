"""Render a setup chart (PNG) for a signal: candles, swept level, FVG, entry/SL/TP."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .data import server_to_tr  # noqa: E402
from .engine import Signal  # noqa: E402

BG, FG, GRID = "#111418", "#d6d9de", "#2a2f36"
UP, DOWN = "#26a69a", "#ef5350"


def render(df: pd.DataFrame, sig: Signal, out: Path, bars_before: int = 60, bars_after: int = 14) -> Path:
    lo = max(0, sig.idx - bars_before)
    w = df.iloc[lo:sig.idx + 1].reset_index(drop=True)
    n = len(w)
    fig, ax = plt.subplots(figsize=(9, 5), dpi=110)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)

    for i, r in w.iterrows():
        col = UP if r.close >= r.open else DOWN
        ax.vlines(i, r.low, r.high, color=col, linewidth=1)
        ax.add_patch(plt.Rectangle((i - 0.35, min(r.open, r.close)), 0.7,
                                   max(abs(r.close - r.open), 1e-9), color=col))

    right = n - 1 + bars_after
    ax.axhspan(sig.fvg_low, sig.fvg_high, xmin=0, xmax=1, color="#5c6bc0", alpha=0.18, lw=0)
    for y, col, label in ((sig.tp, UP, f"Hedef {sig.tp:.2f}"), (sig.entry, "#42a5f5", f"Giriş {sig.entry:.2f}"),
                          (sig.sl, DOWN, f"Stop {sig.sl:.2f}")):
        ax.hlines(y, n - 1, right, color=col, linewidth=1.6)
        ax.text(right, y, " " + label, color=col, va="center", fontsize=9)
    ax.hlines(sig.sweep_price, 0, n - 1, color="#ffb300", linewidth=1, linestyles="dashed")
    ax.text(0, sig.sweep_price, f" süpürme {sig.sweep_price:.2f}", color="#ffb300", va="bottom", fontsize=8)

    ticks = list(range(0, n, 12))
    ax.set_xticks(ticks)
    ax.set_xticklabels([server_to_tr(pd.Timestamp(w.time[i]).to_pydatetime()).strftime("%H:%M") for i in ticks])
    ax.set_xlim(-1, right + 12)
    ax.tick_params(colors=FG, labelsize=8)
    ax.grid(color=GRID, linewidth=0.5)
    for s in ax.spines.values():
        s.set_color(GRID)
    side = "ALIŞ" if sig.direction == "LONG" else "SATIŞ"
    ax.set_title(f"GOLD M5 · {side} · {sig.killzone} · {sig.level} (saatler TR)", color=FG, fontsize=10)
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, facecolor=BG)
    plt.close(fig)
    return out
