"""Signal assistant: watch GOLD M5 live, send ICT setups (with a checklist and chart)
and their outcomes to Telegram. The user decides whether to trade. Never places orders.

Settings: state/assistant_params.json (created with defaults on first start).
Run:  python -m ict_signal_bot.live
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from dataclasses import replace
from datetime import datetime, timedelta

import pandas as pd

from . import config
from .backtest import simulate_one
from .config import StrategyParams
from .data import connect, fetch_m5, server_to_tr
from .engine import Signal, find_signals, prepare

if str(config.JARVIS_ROOT) not in sys.path:
    sys.path.insert(0, str(config.JARVIS_ROOT))

STATE_FILE = config.STATE_DIR / "assistant_state.json"
PARAMS_FILE = config.STATE_DIR / "assistant_params.json"
LOG_FILE = config.STATE_DIR / "live.log"
CHART_DIR = config.STATE_DIR / "charts"
BARS = 3000
POLL_SECONDS = 15
DONE = ("win", "loss", "timeout", "cancelled", "be", "partial")

# Broad NY AM setup; the filters that were tested become checklist items instead.
ASSISTANT_PARAMS = replace(config.DEFAULT_PARAMS, killzones=(("NY AM", 420, 600),),
                           levels="session+swing", bias="none", entry="ce", rr=3.0)
SESSION_LEVEL_WORDS = ("Önceki gün", "Asya", "Londra")


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_params() -> StrategyParams:
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not PARAMS_FILE.exists():
        PARAMS_FILE.write_text(json.dumps(ASSISTANT_PARAMS.as_dict(), indent=2), encoding="utf-8")
    d = json.loads(PARAMS_FILE.read_text(encoding="utf-8"))
    d["killzones"] = tuple(tuple(k) for k in d["killzones"])
    return StrategyParams(**d)


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"sent": [], "active": [], "results": [], "started": datetime.now().isoformat()}


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(STATE_FILE)


def _tr(ts) -> str:
    return server_to_tr(pd.Timestamp(ts).to_pydatetime()).strftime("%H:%M")


def checklist(s: Signal) -> list[tuple[bool, str]]:
    m = s.meta or {}
    disp = m.get("disp_atr", 0.0)
    return [
        (bool(m.get("h1_aligned")), "H1 trendi işlem yönünde"),
        (disp >= 1.5, f"Güçlü displacement ({disp:.1f} ATR, ideal ≥ 1.5)"),
        (s.level.startswith(SESSION_LEVEL_WORDS), f"Seans likiditesi alındı ({s.level})"),
        (bool(m.get("pd_aligned")), "Önceki günün yönüyle uyumlu"),
    ]


def signal_message(s: Signal, p: StrategyParams) -> str:
    long = s.direction == "LONG"
    valid_until = pd.Timestamp(s.time) + timedelta(minutes=5 * (p.expiry_bars + 1))
    items = checklist(s)
    score = sum(ok for ok, _ in items)
    lines = [
        "🔔 <b>ICT KURULUMU — karar senin</b>",
        f"{'🟢 GOLD ALIŞ (BUY LIMIT)' if long else '🔴 GOLD SATIŞ (SELL LIMIT)'}",
        "",
        f"Giriş : {s.entry:.2f}",
        f"Stop  : {s.sl:.2f}  ({s.risk:.2f}$)",
        f"Hedef : {s.tp:.2f}  (1:{p.rr:g})",
        f"Geçerli: {_tr(valid_until)}'e kadar (TR), dolmazsa iptal",
        f"0.01 lot riski: {s.risk * config.USD_PER_DOLLAR_MOVE_PER_MICRO_LOT:.2f}$",
        "",
        f"Kurulum: {s.killzone} · {s.level} süpürüldü → MSS → FVG",
        f"📋 <b>Kontrol listesi: {score}/4</b>",
        *[f"{'✅' if ok else '⚠️'} {text}" for ok, text in items],
        "",
        "ℹ️ Bu kurulum testlerde tek başına kalıcı kâr göstermedi. "
        "Liste sana bağlam verir, garanti değildir. Haber saatlerine dikkat.",
    ]
    return "\n".join(lines)


def result_message(rec: dict, results: list) -> str:
    icon = {"win": "✅ HEDEF", "loss": "❌ STOP", "timeout": "⏱ SÜRE DOLDU",
            "cancelled": "🚫 İPTAL (emir dolmadı)", "be": "➖ BAŞABAŞ",
            "partial": "🟡 KISMİ KÂR + BAŞABAŞ"}[rec["status"]]
    filled = [r for r in results if r["status"] != "cancelled"]
    wins = sum(1 for r in filled if r["r"] > 0)
    total_r = sum(r["r"] for r in filled)
    lines = [f"📊 <b>KURULUM SONUCU</b> — {icon}",
             f"{'ALIŞ' if rec['direction'] == 'LONG' else 'SATIŞ'} @ {rec['entry']:.2f} "
             f"({_tr(rec['time'])} sinyali, liste {rec.get('score', '?')}/4)"]
    if rec["status"] != "cancelled":
        lines.append(f"Sonuç: {rec['r']:+.2f}R")
    lines += ["", f"Asistan toplamı: {len(filled)} işlem · {wins} kazanç · {total_r:+.2f}R"]
    return "\n".join(lines)


def _to_signal(rec: dict, idx: int) -> Signal:
    fields = {k: rec[k] for k in ("direction", "entry", "sl", "tp", "risk", "killzone", "level",
                                  "sweep_price", "fvg_low", "fvg_high")}
    return Signal(idx=idx, time=pd.Timestamp(rec["time"]), meta=rec.get("meta", {}), **fields)


def step(df: pd.DataFrame, state: dict, p: StrategyParams, send, send_photo=None) -> None:
    """Process closed bars in df: resolve tracked setups, then announce a new one."""
    a = prepare(df)
    pos = {t: i for i, t in enumerate(pd.to_datetime(df["time"]))}

    still = []
    for rec in state["active"]:
        idx = pos.get(pd.Timestamp(rec["time"]))
        if idx is None:
            rec.update(status="cancelled", r=0.0)
        else:
            res = simulate_one(_to_signal(rec, idx), a, p)
            rec["status"], rec["r"] = res["status"], res["r"]
        if rec["status"] in DONE:
            state["results"].append(rec)
            send(result_message(rec, state["results"]))
            log(f"result {rec['direction']} {rec['time']} {rec['status']} {rec['r']:+.2f}R")
        else:
            still.append(rec)
    state["active"] = still

    last = len(df) - 1
    for s in find_signals(df, p):
        key = f"{s.time}|{s.direction}"
        if s.idx < last - 1 or key in state["sent"]:
            continue
        state["sent"].append(key)
        if state["active"]:
            log(f"skip {key}: another setup still open")
            continue
        text = signal_message(s, p)
        sent_photo = False
        if send_photo is not None:
            try:
                from .chart import render
                png = render(df, s, CHART_DIR / f"{pd.Timestamp(s.time):%Y%m%d_%H%M}_{s.direction}.png")
                sent_photo = bool(send_photo(str(png), text))
            except Exception as exc:
                log(f"chart failed: {type(exc).__name__}: {exc}")
        if not sent_photo:
            send(text)
        rec = {**s.as_dict(), "status": "pending", "r": 0.0, "score": sum(ok for ok, _ in checklist(s))}
        rec.pop("idx")
        state["active"].append(rec)
        log(f"setup {key} entry={s.entry:.2f} sl={s.sl:.2f} tp={s.tp:.2f} score={rec['score']}")


def main() -> None:
    from core.telegram_notifier import send_message, send_photo

    def send(text: str) -> None:
        if not send_message(text):
            log("telegram send failed")

    def photo(path: str, caption: str) -> bool:
        # Telegram captions are limited to 1024 chars and use plain text here
        plain = caption.replace("<b>", "").replace("</b>", "")
        return send_photo(path, plain) if len(plain) <= 1024 else False

    p = load_params()
    state = load_state()
    save_state(state)
    log(f"assistant start params={p.as_dict()}")
    send("🔔 <b>ICT sinyal asistanı açıldı</b>\nGOLD M5 · NY AM killzone (TR 15:00–18:00 kış).\n"
         "Kurulum çıkınca grafik + kontrol listesiyle haber vereceğim, karar senin.")

    mt5, last_bar = None, None
    while True:
        try:
            if mt5 is None:
                mt5 = connect()
                log("MT5 connected")
            df = fetch_m5(BARS, mt5=mt5).iloc[:-1].reset_index(drop=True)   # closed bars only
            if df["time"].iloc[-1] != last_bar:
                last_bar = df["time"].iloc[-1]
                step(df, state, p, send, photo)
                save_state(state)
        except Exception:
            log("error: " + traceback.format_exc(limit=3).replace("\n", " | "))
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
