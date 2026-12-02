"""Diagnostics on IN-SAMPLE data only: why do trades stop out, and what do winners look like.

Uses a deliberately broad version of the setup (both killzones, all levels, no bias)
to get enough samples. Run: python -m ict_signal_bot.analysis
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from . import config
from .data import load_history
from .engine import find_signals, prepare

IS_SHARE = 0.6
BROAD = replace(config.DEFAULT_PARAMS, levels="session+swing", bias="none", entry="ce", rr=3.0)


def excursions(sig, a, p) -> dict | None:
    """Fill like the backtest, then follow price (no SL/TP) until NY 16:00 / max hold."""
    h, l, c, spr, nymin = a["h"], a["l"], a["c"], a["spread"], a["nymin"]
    long = sig.direction == "LONG"
    n = len(h)
    fill = None
    for b in range(sig.idx + 1, min(n, sig.idx + 1 + p.expiry_bars)):
        if (l[b] + spr[b] <= sig.entry) if long else (h[b] >= sig.entry):
            fill = b
            break
        if (h[b] >= sig.tp) if long else (l[b] + spr[b] <= sig.tp):
            return None
    if fill is None:
        return None
    R = sig.risk
    mfe = mae = 0.0
    mfe_before_stop = None
    mfe_after_stop = 0.0
    stop_bar = None
    for b in range(fill, min(n, fill + p.max_hold_bars)):
        if b > fill and 960 <= nymin[b] < 1080:
            break
        fav = ((h[b] - sig.entry) if long else (sig.entry - l[b] - spr[b])) / R
        adv = ((sig.entry - l[b]) if long else (h[b] + spr[b] - sig.entry)) / R
        if b == fill:
            fav = 0.0  # unknown order inside the fill bar: be conservative
        if stop_bar is None:
            mae = max(mae, adv)
            if adv >= 1.0:
                stop_bar = b
                mfe_before_stop = mfe
            else:
                mfe = max(mfe, fav)
        else:
            mfe_after_stop = max(mfe_after_stop, fav)
    return {
        "mfe": mfe if stop_bar is None else mfe_before_stop,
        "mae": mae,
        "stopped": stop_bar is not None,
        "mfe_after_stop": mfe_after_stop,
        "bars_to_fill": fill - sig.idx,
        "bars_to_stop": None if stop_bar is None else stop_bar - fill,
    }


def build_table(df: pd.DataFrame, p=BROAD) -> pd.DataFrame:
    a = prepare(df)
    rows = []
    for s in find_signals(df, p):
        e = excursions(s, a, p)
        if e is None:
            continue
        ny = pd.Timestamp(s.time) - pd.Timedelta(hours=config.SERVER_MINUS_NY_HOURS)
        rows.append({"time": s.time, "dir": s.direction, "kz": s.killzone, "level": s.level,
                     "ny_hour": ny.hour, "dow": ny.dayofweek, **s.meta, **e,
                     "risk": s.risk, "entry": s.entry})
    t = pd.DataFrame(rows)
    # R outcome at a 1:3 target with the standard stop (target must come before stop)
    t["win3"] = (t["mfe"] >= 3.0)
    t["win2"] = (t["mfe"] >= 2.0)
    t["level_kind"] = t["level"].str.split().str[0]
    return t


def _grp(t: pd.DataFrame, col: str) -> pd.DataFrame:
    g = t.groupby(col).agg(n=("win3", "size"), stop_pct=("stopped", "mean"),
                           win3_pct=("win3", "mean"), win2_pct=("win2", "mean"),
                           mfe_med=("mfe", "median"))
    g[["stop_pct", "win3_pct", "win2_pct"]] *= 100
    return g.round(2)


def report(t: pd.DataFrame) -> None:
    n = len(t)
    print(f"Doldurulan islem: {n}")
    print(f"Stop olan (1R ters): %{t.stopped.mean() * 100:.1f}")
    for x in (0.5, 1, 1.5, 2, 3):
        print(f"  stop olmadan once +{x}R gorenler: %{(t.mfe >= x).mean() * 100:.1f}")
    st = t[t.stopped]
    for x in (1, 2, 3):
        print(f"  stop olduktan sonra +{x}R'ye gidenler (stoplarin icinde): %{(st.mfe_after_stop >= x).mean() * 100:.1f}")
    print("Stop olanlar kac mumda stop oldu (medyan):", st.bars_to_stop.median())
    print("\nKazananlarin (+3R) MAE dagilimi (R):",
          t[t.win3].mae.quantile([.5, .75, .9]).round(2).to_dict())

    for col in ("dir", "kz", "level_kind", "ny_hour", "dow", "h1_aligned", "pd_aligned"):
        print(f"\n== {col}\n{_grp(t, col)}")
    for col, bins in (("sweep_depth_atr", [0, .25, .5, 1, 99]), ("disp_atr", [0, 1, 1.5, 2.5, 99]),
                      ("fvg_atr", [0, .3, .6, 1, 99]), ("risk_atr", [0, 1, 1.5, 2.5, 99]),
                      ("bars_to_mss", [0, 3, 6, 12, 99]), ("mss_ext_atr", [-1, .25, .5, 1, 99]),
                      ("bars_to_fill", [0, 1, 3, 6, 99])):
        t[col + "_b"] = pd.cut(t[col], bins)
        print(f"\n== {col}\n{_grp(t, col + '_b')}")


def main():
    df = load_history()
    df_is = df.iloc[: int(len(df) * IS_SHARE)].reset_index(drop=True)
    t = build_table(df_is)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    t.to_csv(config.RESULTS_DIR / "analysis_is.csv", index=False)
    pd.set_option("display.width", 200)
    report(t)


if __name__ == "__main__":
    main()
