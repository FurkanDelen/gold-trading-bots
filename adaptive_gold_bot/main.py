"""PAPER trading loop for the adaptive engine (Phase 5). Reads live MT5 data, sends Telegram
notifications, and tracks paper positions with the backtest engine's own rules.
It NEVER sends orders (there is no order code in this file; settings.LIVE_TRADING stays False).

Run (from the adaptive_gold_bot folder):  python main.py
Emergency stop: create a file named EMERGENCY_STOP in this folder -> no new paper entries.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import pandas as pd

from adaptive.engine import AdaptiveEngine
from backtesting.engine import BacktestConfig, run
from config import settings
from data import mt5_data
from data.timeutils import server_to_utc
from market_regime.detector import detect
from notifications import telegram_bot as tg
from risk.risk_manager import DrawdownLock, SymbolSpec, position_size
from strategies.base_strategy import Signal, prepare

settings.LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    handlers=[logging.FileHandler(settings.LOG_DIR / "paper.log", encoding="utf-8"),
                              logging.StreamHandler(sys.stdout)])
log = logging.getLogger("paper")
STATE = settings.LOG_DIR / "paper_state.json"
BARS = {"M5": 3000, "M15": 1500, "H1": 1500, "H4": 600, "D1": 400}
assert settings.LIVE_TRADING is False, "paper loop must never run with LIVE_TRADING enabled"


def _tr(ts) -> str:
    return (server_to_utc(pd.Series([pd.Timestamp(ts)])).iloc[0] + pd.Timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")


def trade_day(server_ts) -> str:
    """Trading day label (starts at NY 18:00 = server 01:00), same as strategies.base_strategy.prepare."""
    return str((pd.Timestamp(server_ts) - pd.Timedelta(hours=1)).normalize().date())


def load_state(equity: float) -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"seen": [], "open": None, "closed": [], "equity": equity, "peak": equity, "regime": None,
            "regime_bar": None, "daily_reported": None, "locked_day": None}


def save_state(st: dict) -> None:
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2, default=str), encoding="utf-8")
    tmp.replace(STATE)


def _sig_from(d: dict, idx: int) -> Signal:
    return Signal(**{**d, "idx": idx, "time": pd.Timestamp(d["time"])})


def step(data: dict[str, pd.DataFrame], st: dict, eng: AdaptiveEngine, send, pcfg: dict) -> None:
    m5 = data["M5"]
    last = len(m5) - 1
    pos_by_time = {pd.Timestamp(t): i for i, t in enumerate(m5["time"])}
    # 1. follow the open paper trade with the backtest engine's rules
    if st["open"] is not None:
        idx = pos_by_time.get(pd.Timestamp(st["open"]["time"]))
        if idx is None:
            log.warning("open paper trade's signal bar left the data window - dropping it")
            send("⚠️ Açık kâğıt işlemin verisi pencereden çıktı, takip bırakıldı.")
            st["open"] = None
        else:
            ex_l, ex_s = eng.exit_flags(data)
            res = run(m5, [_sig_from(st["open"], idx)], BacktestConfig(initial_equity=st["equity"],
                      risk_pct=pcfg["risk_pct"], risk_locks=False), ex_l, ex_s, start=pd.Timestamp(st["open"]["time"]))
            tr = res["trades"]
            if tr and tr[0]["exit_reason"] != "end_of_data":
                t = tr[0]
                st["equity"] += t["pnl"]
                st["peak"] = max(st["peak"], st["equity"])
                st["closed"].append({k: t[k] for k in ("entry_time", "exit_time", "direction", "entry", "exit",
                                                       "exit_reason", "pnl", "r")} | {"strategy": t["strategy"]})
                st["open"] = None
                send(tg.fmt_closed(t, sum(c["r"] for c in st["closed"]), len(st["closed"])))
                log.info("paper trade closed %s %+.2fR", t["exit_reason"], t["r"])
            elif res["skipped"]["invalid_fill"] or res["skipped"]["size_below_min"]:
                send("ℹ️ Son sinyal geçersiz dolum/lot nedeniyle açılmadı.")
                st["open"] = None
    # 2. daily loss lock (2% of equity on the current trading day)
    day = str(m5["trade_day"].iat[last])[:10]
    day_pnl = sum(c["pnl"] for c in st["closed"] if trade_day(c["exit_time"]) == day)
    if st["locked_day"] != day and day_pnl <= -settings.RISK.daily_max_loss_pct / 100 * st["equity"]:
        st["locked_day"] = day
        send(f"🛑 Günlük zarar limiti (%{settings.RISK.daily_max_loss_pct:g}) aşıldı, bugün yeni işlem yok.")
    # 3. new signals on the bar(s) that just closed
    ddl = DrawdownLock(eng.cfg["filters"]["max_drawdown_pct"], peak=st["peak"])
    for s in eng.generate(data):
        key = f"{s.strategy}|{s.time}|{s.direction}"
        if s.idx < last - 1 or key in st["seen"]:
            continue
        st["seen"].append(key)
        if st["open"] is not None:
            log.info("signal %s ignored: paper position open", key)
            continue
        if st["locked_day"] == day or ddl.update(st["equity"]):
            send(f"🔒 Sinyal kilit nedeniyle alınmadı ({'günlük zarar' if st['locked_day'] == day else 'max düşüş'}).")
            continue
        entry_ref = float(m5["close"].iat[s.idx])
        lots = position_size(st["equity"], pcfg["risk_pct"], entry_ref, s.stop, SymbolSpec())
        risk_usd = abs(entry_ref - s.stop) * 100 * lots
        st["open"] = {k: v for k, v in asdict(s).items() if k != "idx"} | {"time": str(s.time)}
        send(tg.fmt_signal(s, lots, entry_ref, risk_usd, _tr(s.time)))
        log.info("paper signal %s", key)
    # 4. regime change on a new H1 bar
    h1 = data["H1"]
    lab, bar = str(detect(h1).iat[-1]), str(h1["time"].iat[-1])
    if bar != st["regime_bar"]:
        if st["regime"] and lab != st["regime"]:
            send(tg.fmt_regime(st["regime"], lab))
        st["regime"], st["regime_bar"] = lab, bar
    # 5. daily report after the NY close (first M5 bar of a new trading day)
    prev_day = str(m5["trade_day"].iat[last - 1])[:10] if last > 0 else day
    if prev_day != day and st["daily_reported"] != prev_day:
        today = [c for c in st["closed"] if trade_day(c["exit_time"]) == prev_day]
        send(tg.fmt_daily(prev_day, len(today), sum(c["r"] for c in today), sum(c["r"] for c in st["closed"]), st["equity"]))
        st["daily_reported"] = prev_day


def fetch_all(mt5, symbol: str) -> dict[str, pd.DataFrame]:
    return {tf: prepare(mt5_data.fetch_bars(mt5, symbol, tf, n), tf) for tf, n in BARS.items()}


def main() -> None:
    eng = AdaptiveEngine()
    pcfg = eng.cfg["paper"]
    st = load_state(pcfg["equity_usd"])
    tg.send(tg.fmt_started("PAPER", list(eng.strategies)))
    mt5, symbol, down_since = None, None, None
    while True:
        try:
            if mt5 is None:
                mt5 = mt5_data.connect()
                symbol = mt5_data.find_gold_symbol(mt5)
                if down_since:
                    tg.send("✅ MT5 bağlantısı geri geldi.")
                down_since = None
            step(fetch_all(mt5, symbol), st, eng, tg.send, pcfg)
            save_state(st)
        except Exception:
            log.exception("loop error")
            if down_since is None:
                down_since = datetime.now()
                tg.send("⚠️ MT5 bağlantısı/veri hatası, yeniden deneniyor.")
            try:
                if mt5 is not None:
                    mt5.shutdown()
            except Exception:
                log.exception("mt5 shutdown failed")
            mt5 = None
            time.sleep(30)
        time.sleep(pcfg["poll_seconds"])


if __name__ == "__main__":
    main()
