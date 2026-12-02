"""SQLite storage for backtest runs and trades (reports/results.db)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from config import settings

DB = settings.REPORTS_DIR / "results.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, phase TEXT, strategy TEXT, split TEXT,
  start TEXT, end TEXT, risk_locks INTEGER, params TEXT, costs TEXT, metrics TEXT, skipped TEXT);
CREATE TABLE IF NOT EXISTS trades (
  run_id INTEGER, signal_time TEXT, entry_time TEXT, exit_time TEXT, direction INTEGER, entry REAL,
  exit REAL, stop REAL, tp REAL, lots REAL, exit_reason TEXT, swap REAL, pnl REAL, r REAL, reason TEXT);
"""


def save_run(phase: str, strategy: str, split: str, start, end, risk_locks: bool, params: dict, costs: dict,
             metrics: dict, skipped: dict, trades: list[dict]) -> int:
    settings.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB) as con:
        con.executescript(SCHEMA)
        cur = con.execute(
            "INSERT INTO runs (created, phase, strategy, split, start, end, risk_locks, params, costs, metrics, skipped)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), phase, strategy, split, str(start), str(end),
             int(risk_locks), json.dumps(params, default=str), json.dumps(costs, default=str),
             json.dumps(metrics, default=str), json.dumps(skipped)))
        rid = cur.lastrowid
        con.executemany(
            "INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(rid, t["signal_time"], t["entry_time"], t["exit_time"], t["direction"], t["entry"], t["exit"],
              t["stop"], t["tp"], t["lots"], t["exit_reason"], t["swap"], t["pnl"], t["r"], t["reason"])
             for t in trades])
    return rid
