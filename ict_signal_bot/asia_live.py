"""Live signal bot: filtered Asia breakout on 19 markets, max 5 open signals.

Sends Telegram messages only. Never places orders - the user decides.
Uses exactly the backtested engine (strategies.asia_breakout) and the quality model
frozen in results/selective_model.json (trained on 2014-2020).
Run: python -m ict_signal_bot.asia_live
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from datetime import datetime

import numpy as np
import pandas as pd

from . import config
from . import strategies as S
from .asia_improve import MARKETS, _data
from .data import connect, fetch_rates, server_to_tr
from .selective import add_features, load_model, score_with
from .styles import meta

if str(config.JARVIS_ROOT) not in sys.path:
    sys.path.insert(0, str(config.JARVIS_ROOT))

STATE_FILE = config.STATE_DIR / "asia_state.json"
LOG_FILE = config.STATE_DIR / "asia_live.log"
SETTINGS_FILE = config.STATE_DIR / "asia_settings.json"
F2 = {"min_prev_move_atr": -3.0}
POLL_SECONDS = 30
STALE_HOURS = 2
NAMES = {"GOLD": "ALTIN", "SILVER": "GÜMÜŞ", "OILCash": "PETROL", "BTCUSD": "BITCOIN",
         "US100Cash": "NASDAQ 100", "US30Cash": "DOW 30", "US500Cash": "S&P 500", "GER40Cash": "DAX 40"}


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def settings() -> dict:
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text(json.dumps({"account_usd": 200, "max_risk_pct_warn": 6}, indent=2), encoding="utf-8")
    return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"seen": [], "active": {}, "results": [], "reminded": []}


def save_state(st: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(STATE_FILE)


def _fmt(sym: str, x: float) -> str:
    digits = max(0, int(round(-np.log10(meta(sym)["point"]))))
    return f"{x:.{digits}f}"


def _tr(ts) -> str:
    return server_to_tr(pd.Timestamp(ts).to_pydatetime()).strftime("%H:%M")


def signal_message(sym: str, t: dict, score: float, thr: float, n_open: int, cfg: dict) -> str:
    long = t["direction"] == "LONG"
    usd = meta(sym)["usd_per_price_move_001lot"]
    risk_001 = t["risk"] * usd
    lines = [
        f"🔔 <b>SİNYAL — {NAMES.get(sym, sym)} {'ALIŞ 🟢' if long else 'SATIŞ 🔴'}</b>",
        f"Asya aralığı {'yukarı' if long else 'aşağı'} kırıldı (piyasa emri)",
        "",
        f"Giriş ≈ {_fmt(sym, t['entry'])}",
        f"Stop  : {_fmt(sym, t['stop'])}",
        f"Hedef : {_fmt(sym, t['tp'])}  (1:2)",
        "",
        f"Risk: 0.01 lot ≈ {risk_001:.2f}$ · 0.001 lot ≈ {risk_001 / 10:.2f}$",
    ]
    lim = cfg["account_usd"] * cfg["max_risk_pct_warn"] / 100
    if risk_001 > lim:
        lines.append(f"⚠️ 0.01 lotla risk {cfg['account_usd']}$ kasanın %{risk_001 / cfg['account_usd'] * 100:.0f}'i. "
                     f"0.001 lot kullan ya da bu işlemi atla.")
    lines += [
        f"Kalite puanı: {score:+.3f} (eşik {thr:+.3f})",
        f"Açık sinyal: {n_open}/5",
        f"⏰ Hedef/stop olmazsa en geç TR {_tr(pd.Timestamp(t['time']).normalize() + pd.Timedelta(hours=12 + config.SERVER_MINUS_NY_HOURS))}'de kapat.",
        "",
        "ℹ️ Testlerde bu sistem kalıcı kâr göstermedi. Karar ve risk senin.",
    ]
    return "\n".join(lines)


def result_message(sym: str, rec: dict, results: list) -> str:
    icon = {"tp": "✅ HEDEF", "stop": "❌ STOP", "time": "⏱ SÜRE DOLDU (kapatıldı)"}[rec["exit_reason"]]
    done = [r for r in results]
    total = sum(r["r"] for r in done)
    wins = sum(1 for r in done if r["r"] > 0)
    usd = rec["r"] * rec["risk"] * meta(sym)["usd_per_price_move_001lot"]
    return "\n".join([
        f"📊 <b>SONUÇ — {NAMES.get(sym, sym)} {'ALIŞ' if rec['direction'] == 'LONG' else 'SATIŞ'}</b>: {icon}",
        f"{rec['r']:+.2f}R · 0.01 lot ≈ {usd:+.2f}$ (yaklaşık, kendi dolumun farklı olabilir)",
        f"Toplam: {len(done)} sinyal · {wins} kazanç · {total:+.2f}R",
    ])


def step(fetch, now: pd.Timestamp, st: dict, model: dict, send, cfg: dict) -> None:
    thr = model["threshold"]
    for sym in MARKETS:
        try:
            df = fetch(sym)
        except Exception as exc:
            log(f"{sym} veri yok: {type(exc).__name__}")
            continue
        _, floor, _ = _data(sym)
        trades = S.asia_breakout(df, model["rr"], "opp", "none", min_spread=floor, filters=F2)
        for t in trades:
            tt = pd.Timestamp(t["time"])
            if tt < now - pd.Timedelta(hours=14):
                continue
            key = f"{sym}|{t['time']}"
            if key not in st["seen"]:
                st["seen"].append(key)
                sc = float(score_with(model, add_features(pd.DataFrame([t])))[0])
                if now - tt > pd.Timedelta(hours=STALE_HOURS):
                    log(f"skip {key}: eski ({sc:+.3f})")
                elif sc < thr:
                    log(f"skip {key}: puan düşük {sc:+.3f}")
                elif len(st["active"]) >= model["max_open"]:
                    log(f"skip {key}: 5 açık sinyal var")
                else:
                    st["active"][key] = {**t, "sym": sym, "score": sc}
                    send(signal_message(sym, t, sc, thr, len(st["active"]), cfg))
                    log(f"SIGNAL {key} {t['direction']} entry={t['entry']} score={sc:+.3f}")
            if key in st["active"] and t["exit_reason"] in ("tp", "stop", "time"):
                rec = {**st["active"].pop(key), "r": t["r"], "exit_reason": t["exit_reason"]}
                st["results"].append(rec)
                send(result_message(sym, rec, st["results"]))
                log(f"RESULT {key} {t['exit_reason']} {t['r']:+.2f}R")
    # drop signals that could not be followed (e.g. data gap) after their closing deadline
    for key in list(st["active"]):
        v = st["active"][key]
        deadline = pd.Timestamp(v["time"]).normalize() + pd.Timedelta(hours=13 + config.SERVER_MINUS_NY_HOURS)
        if now > deadline:
            st["active"].pop(key)
            send(f"⚠️ {NAMES.get(v['sym'], v['sym'])} sinyalinin sonucu takip edilemedi, listeden çıkarıldı. "
                 f"Açık işlemin varsa kendin kontrol et.")
            log(f"DROP {key}: sonuç bulunamadı")
    # reminder 5 minutes before NY 12:00 (server 18:55) if signals are still open
    day = str(now.date())
    if st["active"] and now.hour == 12 + config.SERVER_MINUS_NY_HOURS - 1 and now.minute >= 55 \
            and day not in st["reminded"]:
        st["reminded"].append(day)
        names = ", ".join(NAMES.get(v["sym"], v["sym"]) for v in st["active"].values())
        send(f"⏰ <b>Hatırlatma:</b> 5 dakika içinde açık işlemleri kapat: {names}")


def main() -> None:
    from core.telegram_notifier import send_message

    def send(text: str) -> None:
        if not send_message(text):
            log("telegram gönderilemedi")

    model, cfg, st = load_model(), settings(), load_state()
    for s in MARKETS:
        _data(s)                                   # typical spreads from history
    save_state(st)
    log(f"asia live start, {len(MARKETS)} markets, thr={model['threshold']:+.4f}")
    send("🔔 <b>Asya kırılımı sinyal botu açıldı</b>\n19 piyasa · en fazla 5 açık sinyal · hedef 1:2\n"
         "Sinyaller kışın TR 10:00–16:00 arası gelir. İşlem açmam, karar senin.")
    mt5 = None
    while True:
        try:
            if mt5 is None:
                mt5 = connect()
                log("MT5 bağlandı")
            tick = mt5.symbol_info_tick("EURUSD")
            now = pd.Timestamp(tick.time, unit="s")
            step(lambda s: fetch_rates("H1", 3000, s, mt5=mt5), now, st, model, send, cfg)
            save_state(st)
        except Exception:
            log("hata: " + traceback.format_exc(limit=3).replace("\n", " | "))
            try:
                if mt5 is not None:
                    mt5.shutdown()
            except Exception:
                pass
            mt5 = None
            time.sleep(30)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
