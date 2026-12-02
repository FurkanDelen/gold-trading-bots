"""PHASE 1: environment check, MT5 connection, symbol spec, historical data download + validation.

Read-only: never sends orders. Writes reports/phase1_data_quality.json and data/historical_data/*.csv.
Run (from the adaptive_gold_bot folder):  python phase1_data_check.py
"""
from __future__ import annotations

import json
import logging
import platform
import sys
from datetime import datetime
from pathlib import Path

from config import settings
from data import mt5_data
from data.data_validator import validate

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    handlers=[logging.StreamHandler(sys.stdout)])
log = logging.getLogger("phase1")


def main() -> dict:
    report: dict = {"generated": datetime.now().isoformat(timespec="seconds"),
                    "python": platform.python_version(), "live_trading": settings.LIVE_TRADING}
    mt5 = mt5_data.connect()
    try:
        report["terminal"] = {"build": list(mt5.version()), "max_bars": mt5.terminal_info().maxbars,
                              "connected": mt5.terminal_info().connected}
        report["account"] = mt5_data.account_summary(mt5)
        sym = mt5_data.find_gold_symbol(mt5)
        report["symbol"] = sym
        report["spec"] = mt5_data.symbol_spec(mt5, sym)
        report["server_utc_offset_hours"] = mt5_data.server_utc_offset_hours(mt5, sym)
        report["timeframes"] = {}
        for tf in settings.TIMEFRAMES:
            df = mt5_data.fetch_bars(mt5, sym, tf)
            path = mt5_data.save(df, sym, tf)
            rep = validate(df, tf)
            rep["file"] = str(Path(path).relative_to(settings.ROOT))
            report["timeframes"][tf] = rep
            log.info("%s %s rows=%s %s..%s ok=%s", sym, tf, rep["rows"], rep["start"], rep["end"], rep["ok"])
        # macro proxy for Strategy H (optional)
        try:
            dxy = mt5_data.fetch_bars(mt5, "USDX-DEC26", "D1")
            mt5_data.save(dxy, "USDX-DEC26", "D1")
            report["dxy_proxy"] = validate(dxy, "D1") | {"symbol": "USDX-DEC26"}
        except Exception as exc:   # noqa: BLE001 - reported, not swallowed
            log.warning("DXY proxy unavailable: %s", exc)
            report["dxy_proxy"] = {"error": str(exc)}
    finally:
        mt5.shutdown()
    settings.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = settings.REPORTS_DIR / "phase1_data_quality.json"
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    log.info("report written to %s", out)
    return report


if __name__ == "__main__":
    main()
