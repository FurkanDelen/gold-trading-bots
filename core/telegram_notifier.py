"""
JARVIS CORE — Telegram Notifier
================================
Proje tamamlandığında / başarısız olduğunda / müdahale gerektiğinde
kullanıcıya Telegram üzerinden bildirim gönderir.

Konfigürasyon (environment variables):
    JARVIS_TELEGRAM_BOT_TOKEN  — Bot API token
    JARVIS_TELEGRAM_CHAT_ID    — Mesajın gideceği chat/user ID

Her iki env var da yoksa bildirim sessizce devre dışı kalır.
JARVIS ana akışı hiçbir zaman Telegram hatası yüzünden çökmez.

Güvenlik:
    - Token / Chat ID asla loglara veya exception mesajlarına yazılmaz.
    - Telegram mesajlarında API key, password, secret veya token bilgisi yer almaz.
    - Duplicate notification prevention: notification state dosyasında takip edilir.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.logger import log
from core.jarvis_paths import JARVIS_ROOT

# ── Sabitler ──────────────────────────────────────────────────────────────
_NOTIF_STATE_FILE = JARVIS_ROOT / "workspace" / "drafts" / "telegram_notif_state.json"
_API_TIMEOUT      = 10      # saniye
_MAX_MSG_LEN      = 4000    # Telegram limit 4096, güvenli marj
_SECRET_PATTERN   = re.compile(
    r"(token|api[_\-]?key|apikey|password|passwd|secret|credential|bearer|"
    r"authorization|chat[_\-]?id)\s*[=:]\s*\S+",
    re.IGNORECASE,
)


def _get_credentials() -> tuple[Optional[str], Optional[str]]:
    """Env var'lardan token ve chat_id döndürür. Eksikse (None, None)."""
    token   = os.environ.get("JARVIS_TELEGRAM_BOT_TOKEN", "").strip() or None
    chat_id = os.environ.get("JARVIS_TELEGRAM_CHAT_ID", "").strip() or None
    return token, chat_id


def _redact_secrets(text: str) -> str:
    """Secret pattern'lere uyan ifadeleri maskele."""
    return _SECRET_PATTERN.sub(r"\1=***REDACTED***", text)


def _safe_truncate(text: str, max_len: int = _MAX_MSG_LEN) -> str:
    """Mesaji guvenle kisalt; secret redaction once uygula."""
    text = _redact_secrets(str(text))
    if len(text) > max_len:
        trimmed = max_len - 40
        char_count = len(text) - trimmed
        text = text[:trimmed] + f"\n…[{char_count} karakter kısaltıldı]"
    return text


def _split_text(text: str, chunk_size: int = 3800) -> list[str]:
    """
    Uzun metni Telegram uyumlu parcalara bol.

    - Her parca chunk_size karakter sinirini gecmez (Telegram max 4096)
    - Satir sonlarinda bol — kelime ici kesme yok
    - Secret redaction her parcaya uygulanir
    - Bos parca dondurmez
    """
    text = _redact_secrets(str(text))
    if len(text) <= chunk_size:
        return [text] if text.strip() else []

    parts: list[str] = []
    while text:
        if len(text) <= chunk_size:
            parts.append(text)
            break
        # chunk_size icinde son newline'i bul
        cut = text.rfind("\n", 0, chunk_size)
        if cut <= 0:
            cut = chunk_size  # newline yoksa zorla kes
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip("\n")

    return [p for p in parts if p.strip()]


def _send_raw(token: str, chat_id: str, text: str) -> bool:
    """
    Telegram Bot API'ye HTTP POST gönderir.
    Başarı → True, her türlü hata → False (exception yutulur).
    Token hiçbir hata mesajına / loga yazılmaz.
    """
    try:
        url  = f"https://api.telegram.org/bot{token}/sendMessage"
        data = json.dumps({
            "chat_id":    chat_id,
            "text":       text,
            "parse_mode": "HTML",
        }).encode("utf-8")
        req  = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=_API_TIMEOUT) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            ok   = bool(body.get("ok"))
            log(action=f"telegram.send ok={ok}", category="GENERAL",
                risk="LOW", result="OK" if ok else "WARN")
            return ok
    except urllib.error.HTTPError as exc:
        log(action=f"telegram.http_error status={exc.code}",
            category="GENERAL", risk="LOW", result="WARN")
    except urllib.error.URLError as exc:
        reason = str(exc.reason)[:60] if exc.reason else "network_error"
        log(action=f"telegram.url_error reason={reason}",
            category="GENERAL", risk="LOW", result="WARN")
    except Exception as exc:
        exc_type = type(exc).__name__
        log(action=f"telegram.error type={exc_type}",
            category="GENERAL", risk="LOW", result="WARN")
    return False


def _load_notif_state() -> dict:
    try:
        if _NOTIF_STATE_FILE.exists():
            return json.loads(_NOTIF_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_notif_state(state: dict) -> None:
    try:
        _NOTIF_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _NOTIF_STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(_NOTIF_STATE_FILE)
    except Exception:
        pass


def _already_notified(project_id: str, event: str) -> bool:
    """Aynı project_id + event için daha önce bildirim gönderildi mi?"""
    state = _load_notif_state()
    return bool(state.get(f"{project_id}:{event}"))


def _mark_notified(project_id: str, event: str) -> None:
    state = _load_notif_state()
    state[f"{project_id}:{event}"] = datetime.now().isoformat()
    _save_notif_state(state)


# ── Public API ────────────────────────────────────────────────────────────

def send_message(text: str) -> bool:
    """Serbest metin mesajı gönder. Credentials yoksa False döndürür."""
    token, chat_id = _get_credentials()
    if not token or not chat_id:
        return False
    return _send_raw(token, chat_id, _safe_truncate(text))


def send_completion(
    project_id: str,
    project_name: str = "",
    duration: str = "",
    iterations: int = 0,
    gate_status: Optional[dict] = None,
    report_path: str = "",
    extra_info: str = "",
    cline_report: str = "",
) -> bool:
    """
    Proje COMPLETED olduğunda gönderilir. Duplicate prevention aktif.

    extra_info  : Test sonucu, hedef dizin gibi kisa ozet bilgiler (tek mesaj).
    cline_report: Cline model ciktisi — uzunsa otomatik olarak sayfalanir.
                  Her sayfa gorev ID'siyle isaretlenir.
                  Bos ise gonderilmez; sahte icerik eklenmez.
    """
    token, chat_id = _get_credentials()
    if not token or not chat_id:
        log(action="telegram.completion_skipped:no_credentials",
            category="GENERAL", risk="LOW", result="SKIP")
        return False
    if _already_notified(project_id, "completed"):
        log(action=f"telegram.completion_duplicate_skipped:{project_id}",
            category="GENERAL", risk="LOW", result="SKIP")
        return False

    gate     = gate_status or {}
    decision = gate.get("decision", "-")
    summary  = gate.get("summary", "")

    # ── Ana mesaj (ozet) ──────────────────────────────────────────────────
    lines = [
        "🚀 <b>JARVIS GÖREVİ TAMAMLADI</b>", "",
        f"📋 Proje    : {_safe_truncate(project_name or project_id, 80)}",
        f"🆔 ID       : {project_id}",
        f"⏱ Süre     : {duration or '-'}",
        f"🔁 İterasyon: {iterations}",
        f"👤 İnsan müdahalesi: 0",
    ]
    if summary:
        lines += ["", f"📊 Gate    : {_safe_truncate(summary, 200)}"]
    if decision:
        lines += [f"✅ Karar   : {decision}"]
    if extra_info:
        # extra_info: test sonucu + hedef dizin — kisa tutulur (max 1200 karakter)
        lines += ["", "📈 SONUÇLAR:", _safe_truncate(extra_info, 1200)]
    if report_path:
        lines += ["", f"📄 Rapor   : {report_path}"]
    if cline_report:
        lines += ["", "📝 Cline raporu aşağıdaki mesajda ↓"]
    lines += ["", "✅ <b>DURUM: TAMAMLANDI</b>"]

    ok = _send_raw(token, chat_id, _safe_truncate("\n".join(lines)))
    if not ok:
        log(action=f"telegram.completion_send_failed:{project_id}",
            category="GENERAL", risk="LOW", result="WARN")
        return False

    _mark_notified(project_id, "completed")
    log(action=f"telegram.completion_sent:{project_id}",
        category="GENERAL", risk="LOW", result="OK")

    # ── Cline raporu: sayfalanmis (ayri mesajlar) ─────────────────────────
    if cline_report:
        _send_paged_report(token, chat_id, project_id, cline_report)

    return True


def _send_paged_report(
    token: str, chat_id: str, project_id: str, report: str,
    chunk_size: int = 3500,
) -> None:
    """
    Uzun Cline raporunu sayfalara bolup sirasyla gonderir.

    - Her sayfanin basinda gorev ID'si ve sayfa numarasi gosterilir.
    - Secret redaction _split_text icinde uygulanir.
    - Gonderim hatasi durumunda kalan sayfalar denenmeye devam edilir.
    - Hic sayfa yoksa (bos rapor) sessizce cikis yapar.
    """
    pages = _split_text(report, chunk_size=chunk_size)
    if not pages:
        return

    total = len(pages)
    for i, page in enumerate(pages, start=1):
        header = (
            f"📝 <b>Cline Raporu</b> "
            f"[{i}/{total}] — <code>{project_id}</code>\n\n"
        )
        msg = _safe_truncate(header + page, max_len=4000)
        ok  = _send_raw(token, chat_id, msg)
        log(
            action=f"telegram.report_page:{project_id}:{i}/{total}:ok={ok}",
            category="GENERAL", risk="LOW", result="OK" if ok else "WARN",
        )


def send_failure(
    project_id: str,
    project_name: str = "",
    iteration: int = 0,
    error: str = "",
    recovery_attempts: int = 0,
    final_state: str = "FAILED",
) -> bool:
    """Proje FAILED olduğunda gönderilir. Duplicate prevention + secret redaction."""
    token, chat_id = _get_credentials()
    if not token or not chat_id:
        log(action="telegram.failure_skipped:no_credentials",
            category="GENERAL", risk="LOW", result="SKIP")
        return False
    if _already_notified(project_id, "failed"):
        log(action=f"telegram.failure_duplicate_skipped:{project_id}",
            category="GENERAL", risk="LOW", result="SKIP")
        return False

    safe_error = _safe_truncate(error or "-", 400)
    lines = [
        "❌ <b>JARVIS GÖREVİ BAŞARISIZ</b>", "",
        f"📋 Proje    : {_safe_truncate(project_name or project_id, 80)}",
        f"🆔 ID       : {project_id}",
        f"🔁 İterasyon: {iteration}",
        f"💥 Hata     : {safe_error}",
        f"♻️ Kurtarma : {recovery_attempts}",
        f"📌 Durum    : {final_state}",
    ]
    ok = _send_raw(token, chat_id, _safe_truncate("\n".join(lines)))
    if ok:
        _mark_notified(project_id, "failed")
        log(action=f"telegram.failure_sent:{project_id}",
            category="GENERAL", risk="LOW", result="OK")
    return ok


def send_intervention_required(
    project_id: str,
    project_name: str = "",
    reason: str = "",
    iteration: int = 0,
    current_task: str = "",
) -> bool:
    """Gerçekten insan müdahalesi gerektiğinde gönderilir. Hedef: sıfır çağrı."""
    token, chat_id = _get_credentials()
    if not token or not chat_id:
        return False
    event_key = f"intervention:{iteration}"
    if _already_notified(project_id, event_key):
        return False

    lines = [
        "⚠️ <b>JARVIS — İNSAN MÜDAHALESİ GEREKİYOR</b>", "",
        f"📋 Proje    : {_safe_truncate(project_name or project_id, 80)}",
        f"🆔 ID       : {project_id}",
        f"❓ Neden    : {_safe_truncate(reason or '-', 300)}",
        f"🔁 İterasyon: {iteration}",
        f"🔧 Görev    : {_safe_truncate(current_task or '-', 200)}",
    ]
    ok = _send_raw(token, chat_id, _safe_truncate("\n".join(lines)))
    if ok:
        _mark_notified(project_id, event_key)
        log(action=f"telegram.intervention_sent:{project_id}:{iteration}",
            category="GENERAL", risk="LOW", result="OK")
    return ok


def send_final_handoff(
    project_id: str,
    project_name: str = "",
    oos_wr: str = "",
    oos_pf: str = "",
    oos_trades: str = "",
    max_dd: str = "",
    walk_forward: str = "",
    robustness: str = "",
    human_intervention: int = 0,
    extra_note: str = "",
) -> bool:
    """
    Tüm acceptance gate'ler geçildikten sonra gönderilen FINAL HANDOFF mesajı.
    "Bot kullanıma hazır" bildirimi — yalnızca bir kez gönderilir.
    Kullanıcıdan herhangi bir aksiyon beklenmez.
    """
    token, chat_id = _get_credentials()
    if not token or not chat_id:
        log(action="telegram.handoff_skipped:no_credentials",
            category="GENERAL", risk="LOW", result="SKIP")
        return False
    if _already_notified(project_id, "final_handoff"):
        log(action=f"telegram.handoff_duplicate_skipped:{project_id}",
            category="GENERAL", risk="LOW", result="SKIP")
        return False

    name = _safe_truncate(project_name or project_id, 80)
    results_lines = []
    if oos_wr:       results_lines.append(f"  OOS WR    : {oos_wr}")
    if oos_pf:       results_lines.append(f"  OOS PF    : {oos_pf}")
    if oos_trades:   results_lines.append(f"  OOS Trades: {oos_trades}")
    if max_dd:       results_lines.append(f"  Max DD    : {max_dd}")
    if walk_forward: results_lines.append(f"  WF        : {walk_forward}")
    if robustness:   results_lines.append(f"  Robustness: {robustness}")

    lines = [
        "🏆 <b>JARVIS GÖREVİ TAMAMLADI</b>", "",
        f"📋 {name}", "",
        "✅ Tüm testler başarılı",
        "✅ OOS doğrulaması başarılı",
        "✅ Walk-forward başarılı",
        "✅ Robustness testleri başarılı",
        "✅ Overfitting kontrolü başarılı",
        "✅ Final validation başarılı",
        f"✅ Human intervention: {human_intervention}",
    ]
    if results_lines:
        lines += ["", "📊 <b>Backtest Sonuçları:</b>"] + results_lines
    lines += [
        "", "🤖 <b>BOT HAZIR</b>", "",
        "Backtest ve validation süreçlerinde belirlenen kabul",
        "kriterlerini başarıyla geçti.", "",
        "💰 <b>BOTU KULLANABİLİRSİN.</b>", "",
        "Bundan sonra başka bir işlem yapmana gerek yok.",
        "Bot kullanıma hazır.", "",
        "⚠️ Geçmiş backtest sonuçları gelecekteki kârı garanti etmez.",
        "Gerçek piyasada risk, spread, slippage ve execution",
        "farkları oluşabilir.",
    ]
    if extra_note:
        lines += ["", f"📝 {_safe_truncate(extra_note, 300)}"]
    lines += ["", "JARVIS: MISSION COMPLETE ✅"]

    ok = _send_raw(token, chat_id, _safe_truncate("\n".join(lines)))
    if ok:
        _mark_notified(project_id, "final_handoff")
        log(action=f"telegram.final_handoff_sent:{project_id}",
            category="GENERAL", risk="LOW", result="OK")
    return ok


def is_configured() -> bool:
    """Telegram credentials mevcut mu?"""
    token, chat_id = _get_credentials()
    return bool(token and chat_id)


def status() -> dict:
    """Telegram konfigürasyon durumu — token/ID ifşa etmez."""
    token, chat_id = _get_credentials()
    return {
        "configured":      bool(token and chat_id),
        "token_present":   bool(token),
        "chat_id_present": bool(chat_id),
    }
def send_photo(image_path: str, caption: str = "") -> bool:
    """PNG/JPG dosyasını Telegram'a fotoğraf olarak gönderir.

    Args:
        image_path: Gönderilecek görsel dosyanın tam yolu.
        caption:    Fotoğrafın altında görünecek açıklama metni.

    Returns:
        True  — gönderim başarılı
        False — token/chat_id eksik veya API hatası
    """
    token, chat_id = _get_credentials()
    if not token or not chat_id:
        return False

    img_p = Path(image_path)
    if not img_p.exists():
        log(action=f"telegram.send_photo file_not_found={img_p.name}",
            category="NOTIFY", risk="LOW", result="FAIL")
        return False

    boundary = "JARVISPhotoUpload93827465"
    png_data  = img_p.read_bytes()
    ctype     = "image/png" if img_p.suffix.lower() == ".png" else "image/jpeg"

    parts = []
    for name, val in [("chat_id", chat_id), ("caption", caption[:1024])]:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n"
            .encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; "
        f"filename=\"{img_p.name}\"\r\nContent-Type: {ctype}\r\n\r\n"
        .encode("utf-8") + png_data + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            rd = json.loads(resp.read().decode("utf-8"))
            ok = rd.get("ok", False)
            log(action=f"telegram.send_photo ok={ok} file={img_p.name}",
                category="NOTIFY", risk="LOW", result="OK" if ok else "FAIL")
            return ok
    except Exception as e:
        log(action=f"telegram.send_photo error={type(e).__name__}",
            category="NOTIFY", risk="LOW", result="FAIL")
        return False

