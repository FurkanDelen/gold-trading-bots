# Adaptive XAUUSD (GOLD) Research & Trading System

Research-first, modular system for XM MT5 gold. **No live trading** (`config/settings.py: LIVE_TRADING = False`).
Separate from the running Asia-breakout signal bot in `../ict_signal_bot/` (do not modify it from here).

## Status
- Phase 1 (environment + data validation): done → `reports/PHASE1_REPORT.md`
- Phase 2 (8 strategies + tests): done → `reports/PHASE2_REPORT.md`, `python phase2_signal_census.py`
- Phase 3 (event-driven backtest, 8 strategies, train/validation, test sealed): done → `reports/PHASE3_REPORT.md`,
  `python -m research.strategy_comparison`, trades in `reports/results.db`
- Phase 4 (walk-forward, sensitivity, Monte Carlo, stress, regimes): done → `reports/PHASE4_REPORT.md`,
  `python -m research.robustness`. No strategy passed the gate; TEST period still sealed.
- Phase 5 (regime detector, adaptive engine, risk locks, Telegram, PAPER loop): done → `reports/PHASE5_REPORT.md`
  Paper loop: `start_paper.bat` (or `python main.py`); emergency stop: create a file `EMERGENCY_STOP` here.
- Phase 6 (MT5 demo orders): requires explicit user approval

## Run (Windows PowerShell, from this folder)
```powershell
$env:PYTHONPATH = (Get-Location).Path
python phase1_data_check.py        # re-download & validate data (read-only MT5)
python -m pytest tests -q          # unit tests
```

## Secrets
Copy `.env.example` to `.env` and fill in locally. `.env` is git-ignored and never logged.
