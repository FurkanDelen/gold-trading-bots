"""Telegram notifications. Token and chat id come only from the environment:
TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID (fallback: JARVIS_TELEGRAM_BOT_TOKEN / JARVIS_TELEGRAM_CHAT_ID).
They are never logged. A failed send is logged (without secrets) and reported as False."""
from __future__ import annotations

import json
import logging
import os
import urllib.request

log = logging.getLogger(__name__)
PREFIX = "🟡 <b>[Adaptive Gold · PAPER]</b>\n"


def _creds() -> tuple[str | None, str | None]:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("JARVIS_TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get("JARVIS_TELEGRAM_CHAT_ID")
    return (tok or None), (chat or None)


def send(text: str, timeout: float = 10.0) -> bool:
    tok, chat = _creds()
    if not tok or not chat:
        log.warning("telegram: credentials not configured, message not sent")
        return False
    body = json.dumps({"chat_id": chat, "text": (PREFIX + text)[:4000], "parse_mode": "HTML"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ok = bool(json.loads(r.read()).get("ok"))
            if not ok:
                log.warning("telegram: API returned not ok")
            return ok
    except Exception as exc:  # noqa: BLE001 - logged without the URL (it contains the token)
        log.warning("telegram: send failed (%s)", type(exc).__name__)
        return False


# ---- message templates -------------------------------------------------------------
def fmt_started(mode: str, strategies: list[str]) -> str:
    return f"Bot başladı · mod: {mode} · stratejiler: {', '.join(strategies)}\nGerçek emir YOK."


def fmt_signal(sig, lots: float, entry_ref: float, risk_usd: float, tr_time: str) -> str:
    side = "ALIŞ 🟢" if sig.direction == 1 else "SATIŞ 🔴"
    tp = entry_ref + sig.direction * sig.rr * abs(entry_ref - sig.stop) if sig.rr else sig.tp
    return (f"<b>SİNYAL · GOLD {side}</b> ({sig.strategy})\n"
            f"Zaman (TR): {tr_time} · rejim: {sig.meta.get('regime')}\n"
            f"Giriş ≈ {entry_ref:.2f} (sonraki M5 açılışı)\nStop: {sig.stop:.2f} · Hedef: {tp:.2f} (1:{sig.rr:g})\n"
            f"Kâğıt pozisyon: {lots:.3f} lot · risk ≈ {risk_usd:.2f}$\nNeden: {sig.reason}")


def fmt_closed(t: dict, total_r: float, n: int) -> str:
    icon = {"tp": "✅ HEDEF", "stop": "❌ STOP", "signal_exit": "↩️ ÇIKIŞ", "time_exit": "⏱ SÜRE",
            "session_flat": "⏱ SEANS"}.get(t["exit_reason"], t["exit_reason"])
    return (f"<b>KAPANDI · {icon}</b>\n{'ALIŞ' if t['direction'] == 1 else 'SATIŞ'} {t['entry']:.2f} → {t['exit']:.2f}\n"
            f"Sonuç: {t['r']:+.2f}R ({t['pnl']:+.2f}$ kâğıt)\nToplam: {n} işlem · {total_r:+.2f}R")


def fmt_regime(old: str, new: str) -> str:
    return f"Piyasa rejimi değişti: {old} → <b>{new}</b>"


def fmt_daily(day: str, n: int, day_r: float, total_r: float, equity: float) -> str:
    return f"<b>Günlük rapor {day}</b>\nBugün: {n} işlem · {day_r:+.2f}R\nToplam: {total_r:+.2f}R · kâğıt bakiye {equity:.2f}$"
