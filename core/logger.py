"""
JARVIS CORE v2.0 - Logger
Tüm JARVIS işlemlerini logs\ altına kaydeder.
Secret değerleri asla loglamaz.
"""

import json
import os
from datetime import datetime
from pathlib import Path

from core.jarvis_paths import JARVIS_ROOT, LOGS_DIR

# Secret içerebilecek anahtar kelimeleri reddet
SECRET_KEYWORDS = {
    "password", "passwd", "secret", "api_key", "apikey",
    "token", "credential", "auth", "private_key", "access_key",
    "secret_key", "client_secret", "bearer", "authorization"
}


def _sanitize(value: str) -> str:
    """Değer içinde secret anahtar kelimesi varsa maskele."""
    if not isinstance(value, str):
        value = str(value)
    lower = value.lower()
    for keyword in SECRET_KEYWORDS:
        if keyword in lower:
            return "[REDACTED - possible secret]"
    return value


def _get_log_file() -> Path:
    """Bugünün log dosyasını döndür."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    return LOGS_DIR / f"{date_str}_jarvis-session.md"


def log(action: str, category: str = "GENERAL", risk: str = "LOW",
        result: str = "OK", detail: str = "") -> None:
    """
    Bir işlemi log dosyasına yazar.

    Args:
        action   : Yapılan işlemin kısa açıklaması
        category : FILE | CODE | PROJECT | SYSTEM | GIT | MEMORY | POLICY | GENERAL
        risk     : LOW | MEDIUM | HIGH | FORBIDDEN
        result   : OK | WARN | ERROR | BLOCKED
        detail   : Ek açıklama (secret içermemeli)
    """
    # Secret kontrolü
    action = _sanitize(action)
    detail = _sanitize(detail)

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_file = _get_log_file()

    # İlk kez yazılıyorsa başlık ekle
    if not log_file.exists():
        with open(log_file, "w", encoding="utf-8") as f:
            f.write(f"# JARVIS Oturum Logu — {datetime.now().strftime('%Y-%m-%d')}\n\n")
            f.write("| Zaman | Kategori | Risk | İşlem | Sonuç | Detay |\n")
            f.write("|-------|----------|------|-------|-------|-------|\n")

    with open(log_file, "a", encoding="utf-8") as f:
        detail_safe = detail.replace("|", "/").replace("\n", " ")
        action_safe = action.replace("|", "/").replace("\n", " ")
        f.write(f"| {timestamp} | {category} | {risk} | {action_safe} | {result} | {detail_safe} |\n")


def log_error(action: str, error: str, category: str = "GENERAL") -> None:
    """Hata durumunu logla."""
    log(action=action, category=category, risk="HIGH",
        result="ERROR", detail=str(error)[:200])


def log_blocked(action: str, reason: str) -> None:
    """Engellenen işlemi logla."""
    log(action=action, category="POLICY", risk="FORBIDDEN",
        result="BLOCKED", detail=reason)


def get_recent_logs(n: int = 20) -> list[dict]:
    """Son n log girişini döndür (basit okuma)."""
    log_file = _get_log_file()
    if not log_file.exists():
        return []

    entries = []
    with open(log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    # Header satırlarını atla (ilk 3 satır)
    for line in lines[3:]:
        line = line.strip()
        if line.startswith("|") and line.endswith("|"):
            parts = [p.strip() for p in line.split("|")[1:-1]]
            if len(parts) == 6:
                entries.append({
                    "timestamp": parts[0],
                    "category": parts[1],
                    "risk": parts[2],
                    "action": parts[3],
                    "result": parts[4],
                    "detail": parts[5],
                })

    return entries[-n:]


def list_log_files() -> list[str]:
    """logs\ altındaki tüm log dosyalarını listele."""
    if not LOGS_DIR.exists():
        return []
    return sorted([f.name for f in LOGS_DIR.iterdir() if f.suffix in (".md", ".log")])