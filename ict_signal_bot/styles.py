"""More trading styles on H1, same discipline as before.

All intraday (flat by NY 16:00, no overnight swap):
  rsi2      - RSI(2) mean reversion, optional SMA200 trend filter, stop 2 ATR,
              exit when RSI(2) crosses back (>70 long / <30 short)
  asia_fade - Bollinger(20) fade during the Asia session (NY 19:00-02:00),
              target = middle band, stop k ATR beyond entry, flat at NY 02:00
Execution: signal at bar close, fill at next bar open (ask for buys), stops intrabar
(gap fills at the open), spread on every trade plus slippage of half a typical spread.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config

META = None


def meta(sym: str) -> dict:
    global META
    if META is None:
        META = json.loads((config.DATA_DIR / "symbols_meta.json").read_text())
    return META[sym]


def load(sym: str, start: str, end: str) -> pd.DataFrame:
    df = pd.read_csv(config.DATA_DIR / f"{sym}_H1.csv", parse_dates=["time"])
    return df[(df.time >= pd.Timestamp(start) - pd.Timedelta(days=60)) & (df.time < end)].reset_index(drop=True)


def _arrays(df: pd.DataFrame, sym: str):
    t = pd.to_datetime(df["time"])
    ny = t - pd.Timedelta(hours=config.SERVER_MINUS_NY_HOURS)
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    spr = df["spread"].to_numpy(float)
    typical = float(np.median(spr[spr > 0])) if (spr > 0).any() else meta(sym)["spread_pts"] * meta(sym)["point"]
    spr = np.where(spr > 0, spr, typical)
    if sym == "GOLD":
        spr = np.maximum(spr, 0.30)
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    atr = pd.Series(tr).rolling(24, min_periods=1).mean().to_numpy()
    return t, ny.dt.hour.to_numpy(), o, h, l, c, spr, atr, typical * 0.5


def _rsi(c: np.ndarray, n: int) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    up = pd.Series(np.where(d > 0, d, 0.0)).ewm(alpha=1 / n, adjust=False).mean()
    dn = pd.Series(np.where(d < 0, -d, 0.0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50).to_numpy()


def _run(sym, df, start, entry_sig, exit_sig, stop_dist, tp_price, allowed_entry, force_flat):
    """Generic one-position-at-a-time simulator. entry_sig[i] in {-1,0,1} at close of i."""
    t, hr, o, h, l, c, spr, atr, slip = _arrays(df, sym)
    usd = meta(sym)["usd_per_price_move_001lot"]
    start_ts = pd.Timestamp(start)
    trades, n, i = [], len(c), 0
    pos = None
    while i < n:
        if pos is None:
            d = entry_sig[i]
            if d and i + 1 < n and t[i] >= start_ts and allowed_entry(i + 1):
                e = i + 1
                entry = o[e] + spr[e] if d == 1 else o[e]
                sd = stop_dist(i)
                pos = {"d": d, "e": e, "entry": entry, "stop": entry - d * sd, "risk": sd,
                       "tp": tp_price(i, d, entry)}
            i += 1
            continue
        k = i
        d, entry = pos["d"], pos["entry"]
        exit_px = None
        if k > pos["e"] and force_flat(k):
            exit_px = o[k] if d == 1 else o[k] + spr[k]
        else:
            lo_bid, hi_ask = l[k], h[k] + spr[k]
            if d == 1 and lo_bid <= pos["stop"]:
                exit_px = min(o[k], pos["stop"]) if k > pos["e"] else pos["stop"]
            elif d == -1 and hi_ask >= pos["stop"]:
                exit_px = max(o[k] + spr[k], pos["stop"]) if k > pos["e"] else pos["stop"]
            elif pos["tp"] is not None and k > pos["e"] and (
                    (d == 1 and h[k] >= pos["tp"]) or (d == -1 and l[k] + spr[k] <= pos["tp"])):
                exit_px = pos["tp"]
            elif exit_sig(k, d) and k + 1 < n:
                exit_px = o[k + 1] if d == 1 else o[k + 1] + spr[k + 1]
                k += 1
        if exit_px is not None:
            move = (exit_px - entry) * d - slip
            trades.append({"sym": sym, "time": str(t[pos["e"]]), "dir": d, "r": move / pos["risk"],
                           "usd": move * usd, "risk_usd": pos["risk"] * usd})
            pos = None
            i = k
            continue
        i += 1
    return trades


def rsi2(sym: str, start: str, end: str, lo: float = 10, trend: bool = True) -> list[dict]:
    df = load(sym, start, end)
    _, hr, o, h, l, c, spr, atr, _ = _arrays(df, sym)
    r = _rsi(c, 2)
    sma = pd.Series(c).rolling(200).mean().to_numpy()
    sig = np.zeros(len(c), int)
    up = (c > sma) if trend else np.ones(len(c), bool)
    dn = (c < sma) if trend else np.ones(len(c), bool)
    longs = (r < lo) & up
    shorts = (r > 100 - lo) & dn
    sig[longs & ~np.isnan(sma)] = 1
    sig[shorts & ~np.isnan(sma)] = -1
    return _run(sym, df, start, sig,
                exit_sig=lambda k, d: (r[k] > 70) if d == 1 else (r[k] < 30),
                stop_dist=lambda i: 2.0 * atr[i],
                tp_price=lambda i, d, e: None,
                allowed_entry=lambda e: 0 <= hr[e] < 14,
                force_flat=lambda k: 16 <= hr[k] < 19)


def asia_fade(sym: str, start: str, end: str, dev: float = 2.0, stop_atr: float = 1.0) -> list[dict]:
    df = load(sym, start, end)
    _, hr, o, h, l, c, spr, atr, _ = _arrays(df, sym)
    mid = pd.Series(c).rolling(20).mean().to_numpy()
    sd = pd.Series(c).rolling(20).std().to_numpy()
    asia = (hr >= 19) | (hr < 2)
    sig = np.zeros(len(c), int)
    sig[asia & (c < mid - dev * sd)] = 1
    sig[asia & (c > mid + dev * sd)] = -1
    return _run(sym, df, start, sig,
                exit_sig=lambda k, d: False,
                stop_dist=lambda i: stop_atr * atr[i],
                tp_price=lambda i, d, e: mid[i] if (mid[i] - e) * d > 0 else None,
                allowed_entry=lambda e: (hr[e] >= 19) or (hr[e] < 2),
                force_flat=lambda k: 2 <= hr[k] < 19)


def stats(trades: list[dict], days: float) -> dict:
    if not trades:
        return {"n": 0}
    r = np.array([x["r"] for x in trades])
    return {"n": len(r), "per_day": round(len(r) / days, 2), "win": round(float((r > 0).mean() * 100), 1),
            "exp_r": round(float(r.mean()), 3),
            "t": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2) if len(r) > 2 else 0.0,
            "usd": round(float(sum(x["usd"] for x in trades)))}
