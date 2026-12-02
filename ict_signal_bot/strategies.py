"""Non-ICT strategy families on GOLD, tested with the same discipline.

D1 position systems (signal at close of bar i, executed at open of bar i+1):
  A. Donchian breakout (N-day high/low in, M-day opposite channel out), stop 2 ATR
  B. Moving-average trend (fast vs slow SMA), protective stop 3 ATR
  C. Time-series momentum (L-day return sign, checked at month end), protective stop 3 ATR
H1 intraday:
  D. Asia range breakout during London (NY 02:00-08:00), flat at NY 12:00

Costs: spread on every trade (floor 0.30$), overnight swap at today's XM rates
(long -69.5 pts, short +15.07 pts per night at ~3600$, scaled to price; Wednesday x3).
Results in R (multiples of the initial stop distance).

Pre-registered split and gates are at the bottom (VALIDATION). Run:
    python -m ict_signal_bot.strategies
"""
from __future__ import annotations

import itertools
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config
from .backtest import metrics

MIN_SPREAD = 0.30
SWAP_REF_PRICE = 3600.0
SWAP_LONG = -0.695 / SWAP_REF_PRICE      # fraction of price per night (negative = cost)
SWAP_SHORT = 0.1507 / SWAP_REF_PRICE


def _atr(h, l, c, n):
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return pd.Series(tr).rolling(n, min_periods=1).mean().to_numpy()


def load_d1() -> pd.DataFrame:
    return pd.read_csv(config.DATA_DIR / "GOLD_D1.csv", parse_dates=["time"])


# ─────────────────────────── D1 position simulator ────────────────────────────
@dataclass
class Rules:
    long_entry: np.ndarray
    long_exit: np.ndarray
    short_entry: np.ndarray
    short_exit: np.ndarray
    stop_atr: float


def simulate_positions(df: pd.DataFrame, rules: Rules, allow_short: bool, swap: bool = True) -> list[dict]:
    t = pd.to_datetime(df["time"])
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    spr = np.maximum(df["spread"].to_numpy(float), MIN_SPREAD)
    atr = _atr(h, l, c, 20)
    wed = (t.dt.dayofweek == 2).to_numpy()
    n = len(c)
    trades, pos = [], None

    def close(i, px, why):
        nonlocal pos
        d = pos["dir"]
        gross = (px - pos["entry"]) * d
        nights = sum(3 if wed[k] else 1 for k in range(pos["i"], i))
        rate = SWAP_LONG if d == 1 else SWAP_SHORT
        sw = (rate * pos["entry"] * nights) if swap else 0.0
        r = (gross - spr[pos["i"]] + sw) / pos["risk"]
        trades.append({"time": str(t[pos["i"]]), "direction": "LONG" if d == 1 else "SHORT",
                       "entry": pos["entry"], "exit": px, "r": float(r), "why": why,
                       "bars": i - pos["i"], "swap_r": float(sw / pos["risk"])})
        pos = None

    for i in range(1, n):
        # 1) stop check during bar i (gap through the stop fills at the open)
        stopped_now = False
        if pos is not None:
            stopped_now = True
            d, st = pos["dir"], pos["stop"]
            if d == 1 and l[i] <= st:
                close(i, min(o[i], st), "stop")
            elif d == -1 and h[i] >= st:
                close(i, max(o[i], st), "stop")
            else:
                stopped_now = False
        if stopped_now:
            continue        # the open of bar i came before the stop: no re-entry on this bar
        # 2) signals from bar i-1 close, executed at bar i open
        s = i - 1
        if pos is not None and ((pos["dir"] == 1 and (rules.long_exit[s] or (allow_short and rules.short_entry[s])))
                                or (pos["dir"] == -1 and (rules.short_exit[s] or rules.long_entry[s]))):
            close(i, o[i], "exit")
        if pos is None:
            d = 1 if rules.long_entry[s] else (-1 if allow_short and rules.short_entry[s] else 0)
            if d:
                risk = rules.stop_atr * atr[s]
                pos = {"dir": d, "entry": o[i], "risk": risk, "i": i, "stop": o[i] - d * risk}
                if (d == 1 and l[i] <= pos["stop"]) or (d == -1 and h[i] >= pos["stop"]):
                    close(i, pos["stop"], "stop")
    if pos is not None:
        close(n - 1, c[n - 1], "open_at_end")
    return trades


def donchian(df, n_in, m_out) -> Rules:
    h, l, c = df.high, df.low, df.close
    hi, lo = h.rolling(n_in).max().shift(1), l.rolling(n_in).min().shift(1)
    xlo, xhi = l.rolling(m_out).min().shift(1), h.rolling(m_out).max().shift(1)
    return Rules((c > hi).to_numpy(), (c < xlo).to_numpy(), (c < lo).to_numpy(), (c > xhi).to_numpy(), 2.0)


def ma_trend(df, fast, slow) -> Rules:
    f, s = df.close.rolling(fast).mean(), df.close.rolling(slow).mean()
    up = (f > s) & s.notna()
    dn = (f < s) & s.notna()
    return Rules((up & ~up.shift(1, fill_value=False)).to_numpy(), (~up).to_numpy(),
                 (dn & ~dn.shift(1, fill_value=False)).to_numpy(), (~dn).to_numpy(), 3.0)


def tsmom(df, lookback) -> Rules:
    ret = df.close / df.close.shift(lookback) - 1
    month_end = (df.time.dt.month != df.time.dt.month.shift(-1)).to_numpy()
    up, dn = (ret > 0).to_numpy() & month_end, (ret < 0).to_numpy() & month_end
    return Rules(up, dn, dn, up, 3.0)


# ─────────────────────────── H1 Asia range breakout ───────────────────────────
def asia_breakout(df: pd.DataFrame, rr: float, sl_mode: str, trend: str,
                  min_spread: float = MIN_SPREAD, filters: dict | None = None) -> list[dict]:
    """filters (all optional, decided in advance): max_range_atr, min_range_atr,
    last_entry_hour (NY), skip_dows (tuple of NY weekdays), min_trend_dist_atr."""
    f = filters or {}
    t = pd.to_datetime(df["time"])
    ny = t - pd.Timedelta(hours=config.SERVER_MINUS_NY_HOURS)
    hr = ny.dt.hour.to_numpy()
    dow = ny.dt.dayofweek.to_numpy()
    tday = (ny + pd.Timedelta(hours=5)).dt.floor("D").to_numpy()   # Asia (19:00 NY) starts the day
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    spr = np.maximum(df["spread"].to_numpy(float), min_spread)
    atr = _atr(h, l, c, 24)
    sday = t.dt.floor("D").to_numpy()
    dcl = pd.Series(c).groupby(sday).last()
    dema = dcl.ewm(span=50, adjust=False).mean()
    ok = (dcl.shift(1) > dema.shift(1))
    bull = pd.Series(sday).map(ok).fillna(False).to_numpy(bool)
    d_atr = pd.Series((pd.Series(h).groupby(sday).max() - pd.Series(l).groupby(sday).min())
                      .rolling(14, min_periods=1).mean().shift(1))
    dist = pd.Series(sday).map((dcl.shift(1) - dema.shift(1)) / d_atr).to_numpy(float)
    trades = []
    n, i = len(c), 0
    while i < n:
        day = tday[i]
        j = i
        while j < n and tday[j] == day:
            j += 1
        idx = np.arange(i, j)
        asia = idx[(hr[idx] >= 19) | (hr[idx] < 2)]
        london = idx[(hr[idx] >= 2) & (hr[idx] < 8)]
        if len(asia) >= 5 and len(london):
            rh, rl = h[asia].max(), l[asia].min()
            rng = rh - rl
            range_atr = rng / atr[asia[-1]]
            if (max(0.3, f.get("min_range_atr", 0)) <= range_atr <= min(6, f.get("max_range_atr", 99))
                    and dow[asia[-1]] not in f.get("skip_dows", ())):
                close_mode = f.get("entry_mode", "stop") == "close"
                buf = f.get("entry_buffer_frac", 0.0) * rng
                for b in london:
                    if close_mode:
                        up, dn = c[b] > rh + buf, c[b] < rl - buf
                    else:
                        up, dn = h[b] > rh + buf, l[b] + spr[b] < rl - buf
                    if up and dn:
                        break                              # ambiguous bar: skip the day
                    if not (up or dn):
                        continue
                    d = 1 if up else -1
                    e = b                                   # bar in which the position is opened
                    if close_mode:
                        e = b + 1
                        if e >= j or hr[e] >= 12:
                            break
                    if trend == "d1_ema" and (bull[b] != (d == 1)):
                        break
                    if hr[b] > f.get("last_entry_hour", 99):
                        break
                    trend_dist = float(dist[b]) * d if np.isfinite(dist[b]) else 0.0
                    if trend_dist < f.get("min_trend_dist_atr", -99):
                        break
                    prev_move = float(d * (c[asia[0]] - c[max(asia[0] - 24, 0)]) / atr[asia[-1]])
                    if prev_move < f.get("min_prev_move_atr", -99):
                        break
                    if close_mode:
                        entry = o[e] + spr[e] if d == 1 else o[e]
                    else:
                        entry = rh + buf + spr[b] if d == 1 else rl - buf
                    stop = (rl if d == 1 else rh + spr[b]) if sl_mode == "opp" else (rl + rh) / 2
                    risk = abs(entry - stop)
                    if risk <= 0 or (d == 1 and stop >= entry) or (d == -1 and stop <= entry):
                        break
                    tp = entry + d * rr * risk
                    r = None
                    ex = j - 1
                    reason = "open"            # still running when the data ends (live use)
                    for k in range(e, j):
                        ex = k
                        if k > e and hr[k] >= 12 and hr[k] < 19:
                            px = c[k - 1] if d == 1 else c[k - 1] + spr[k - 1]
                            r = (px - entry) * d / risk
                            reason = "time"
                            break
                        stop_hit = (l[k] <= stop) if d == 1 else (h[k] + spr[k] >= stop)
                        tp_hit = (h[k] >= tp) if d == 1 else (l[k] + spr[k] <= tp)
                        if stop_hit:
                            r = -1.0
                            reason = "stop"
                            break
                        if tp_hit and k > e:
                            r = rr
                            reason = "tp"
                            break
                    if r is None:
                        r = ((c[j - 1] - entry) * d) / risk
                        ex = j - 1
                    trades.append({"time": str(t[b]), "direction": "LONG" if d == 1 else "SHORT", "r": float(r),
                                   "range_atr": float(range_atr), "entry_hour": int(hr[b]),
                                   "dow": int(dow[asia[-1]]), "trend_dist_atr": trend_dist,
                                   "aligned": bool(bull[b] == (d == 1)),
                                   "range_pct": float(rng / entry * 100),
                                   "entry": float(entry), "risk": float(risk),
                                   "exit_time": str(t[ex] + pd.Timedelta(hours=1)),
                                   "exit_reason": reason, "stop": float(stop), "tp": float(tp),
                                   "stopped": r == -1.0, "bars_to_break": int(b - london[0]),
                                   "asia_close_pos": float(((c[asia[-1]] - rl) / rng) if d == 1
                                                           else ((rh - c[asia[-1]]) / rng)),
                                   "prev_move_atr": prev_move})
                    break
        i = j
    return trades


# ─────────────────────────────── validation ───────────────────────────────────
VALIDATION = {
    "D1": {"is": ("2001-01-01", "2014-01-01"), "oos": ("2014-01-01", "2100-01-01"),
           "min_is_trades": 30, "gate": {"min_trades": 20, "min_pf": 1.25, "min_expectancy_r": 0.15,
                                         "max_dd_r": 15.0, "min_year_share": 0.6}},
    "H1": {"is": ("2014-01-01", "2021-01-01"), "oos": ("2021-01-01", "2100-01-01"),
           "min_is_trades": 100, "gate": {"min_trades": 30, "min_pf": 1.25, "min_expectancy_r": 0.15,
                                          "max_dd_r": 15.0, "min_year_share": 0.6}},
}

FAMILIES = {
    "A_donchian": ("D1", [dict(n_in=n, m_out=m, short=s) for n, m, s in
                          itertools.product([20, 55, 100], [10, 20], [False, True])]),
    "B_ma_trend": ("D1", [dict(fast=f, slow=sl, short=s) for (f, sl), s in
                          itertools.product([(20, 100), (50, 200)], [False, True])]),
    "C_tsmom": ("D1", [dict(lookback=lb, short=s) for lb, s in itertools.product([63, 126, 252], [False, True])]),
    "D_asia_breakout": ("H1", [dict(rr=rr, sl_mode=m, trend=tr) for rr, m, tr in
                               itertools.product([1.0, 2.0], ["opp", "mid"], ["none", "d1_ema"])]),
}


def run_family(name: str, cfg: dict, df: pd.DataFrame, swap: bool = True) -> list[dict]:
    if name == "A_donchian":
        return simulate_positions(df, donchian(df, cfg["n_in"], cfg["m_out"]), cfg["short"], swap)
    if name == "B_ma_trend":
        return simulate_positions(df, ma_trend(df, cfg["fast"], cfg["slow"]), cfg["short"], swap)
    if name == "C_tsmom":
        return simulate_positions(df, tsmom(df, cfg["lookback"]), cfg["short"], swap)
    return asia_breakout(df, cfg["rr"], cfg["sl_mode"], cfg["trend"])


def _years(trades):
    if not trades:
        return {}
    t = pd.DataFrame(trades)
    return {int(y): round(float(g.r.sum()), 2) for y, g in t.groupby(pd.to_datetime(t.time).dt.year)}


def _slice(df, a, b):
    return df[(df.time >= a) & (df.time < b)].reset_index(drop=True)


def main():
    from .data import load_h1
    data = {"D1": load_d1(), "H1": load_h1()}
    report = {}
    for fam, (tf, grid) in FAMILIES.items():
        v = VALIDATION[tf]
        df_is, df_oos = _slice(data[tf], *v["is"]), _slice(data[tf], *v["oos"])
        mi_n = (df_is.time.iloc[-1] - df_is.time.iloc[0]).days / 30.44
        mo_n = (df_oos.time.iloc[-1] - df_oos.time.iloc[0]).days / 30.44
        rows = [(cfg, metrics(run_family(fam, cfg, df_is), mi_n)) for cfg in grid]
        ok = [x for x in rows if x[1]["trades"] >= v["min_is_trades"]]
        print(f"\n=== {fam} ({tf})")
        for cfg, m in sorted(rows, key=lambda x: x[1]["expectancy_r"], reverse=True):
            print("  IS", cfg, m)
        if not ok:
            report[fam] = {"passed": False, "reason": "not enough in-sample trades"}
            continue
        best_cfg, best_is = max(ok, key=lambda x: (x[1]["expectancy_r"], x[1]["total_r"]))
        tr = run_family(fam, best_cfg, df_oos)
        mo = metrics(tr, mo_n)
        mo_noswap = metrics(run_family(fam, best_cfg, df_oos, swap=False), mo_n)
        yrs = _years(tr)
        share = sum(v_ > 0 for v_ in yrs.values()) / max(len(yrs), 1)
        g = v["gate"]
        checks = {"oos_trades": mo["trades"] >= g["min_trades"], "oos_pf": mo["profit_factor"] >= g["min_pf"],
                  "oos_expectancy": mo["expectancy_r"] >= g["min_expectancy_r"],
                  "oos_dd": mo["max_dd_r"] <= g["max_dd_r"], "is_positive": best_is["expectancy_r"] > 0,
                  "years_positive": share >= g["min_year_share"]}
        report[fam] = {"passed": all(checks.values()), "checks": checks, "best": best_cfg, "is": best_is,
                       "oos": mo, "oos_no_swap": mo_noswap, "oos_years": yrs, "year_share": share}
        print("  BEST", best_cfg, "\n  OOS ", mo, "\n  OOS no swap", mo_noswap, "\n  years", yrs,
              "\n  PASSED", all(checks.values()), checks)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "strategies_validation.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
