"""Asia breakout (F2, rr 2, opposite-side stop, no trend filter) on markets it has never
been tested on. Rules are frozen; nothing is tuned here. Reports per market and pooled.
Run: python -m ict_signal_bot.new_markets
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config
from . import strategies as S
from .styles import meta

F2 = {"min_prev_move_atr": -3.0}
SEEN = ["GOLD", "USDJPY", "EURUSD", "GBPUSD"]
NEW = ["AUDUSD", "NZDUSD", "USDCAD", "USDCHF", "EURJPY", "GBPJPY", "AUDJPY", "EURGBP",
       "SILVER", "OILCash", "BTCUSD", "US100Cash", "US30Cash", "US500Cash", "GER40Cash"]


def market(sym: str, start="2014-01-01", end="2100-01-01") -> list[dict]:
    path = config.DATA_DIR / f"{sym}_H1.csv"
    if not path.exists():
        return []
    df = pd.read_csv(path, parse_dates=["time"])
    df = df[(df.time >= pd.Timestamp(start) - pd.Timedelta(days=40)) & (df.time < end)].reset_index(drop=True)
    spr = df["spread"].to_numpy(float)
    typical = float(np.median(spr[spr > 0])) if (spr > 0).any() else meta(sym)["spread_pts"] * meta(sym)["point"]
    floor = 0.30 if sym == "GOLD" else typical
    usd = meta(sym)["usd_per_price_move_001lot"]
    out = []
    for t in S.asia_breakout(df, 2.0, "opp", "none", min_spread=floor, filters=F2):
        if t["time"] < start:
            continue
        slip = typical * 0.5 if sym != "GOLD" else 0.30
        t["sym"] = sym
        t["r"] = t["r"] - slip / t["risk"]
        t["usd"] = (t["r"] * t["risk"]) * usd
        t["risk_usd"] = t["risk"] * usd
        out.append(t)
    return out


def summary(tr: list[dict]) -> dict:
    if len(tr) < 3:
        return {"n": len(tr)}
    r = np.array([x["r"] for x in tr])
    yrs = pd.Series(r, index=pd.to_datetime([x["time"] for x in tr]).year).groupby(level=0).sum()
    return {"n": len(r), "win": round(float((r > 0).mean() * 100), 1), "exp_r": round(float(r.mean()), 3),
            "t": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2),
            "years_pos": f"{int((yrs > 0).sum())}/{len(yrs)}",
            "first": str(pd.Timestamp(tr[0]["time"]).date()),
            "med_risk_usd_001": round(float(np.median([x["risk_usd"] for x in tr])), 2)}


def main():
    res = {}
    for s in SEEN + NEW:
        res[s] = summary(market(s))
        print(f"{s:10s} {'(gorulmus)' if s in SEEN else '(YENI)    '} {res[s]}")
    new_all = [x for s in NEW for x in market(s)]
    res["POOL_NEW"] = summary(new_all)
    print("\nYENI piyasalar toplam:", res["POOL_NEW"])
    (config.RESULTS_DIR / "new_markets.json").write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
