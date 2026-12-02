# Gold & FX Trading Research Bots (XM MetaTrader 5)

Research code and Telegram **signal** bots for gold (XAUUSD / `GOLD` on XM) and FX.
Nothing here places real-money orders. **This is not financial advice; backtests do not guarantee
future results.** Most strategies tested here did *not* show a robust edge after costs — see the reports.

## Contents
| Folder | What it is |
|---|---|
| `ict_signal_bot/` | ICT / session-breakout research + the running **Asia-breakout Telegram signal bot** (`asia_live.py`, 19 markets, max 5 open signals, quality filter). Signals only - you decide. |
| `adaptive_gold_bot/` | Phased, research-first adaptive XAUUSD system: 8 strategies, event-driven backtester, walk-forward / Monte Carlo / stress tests, regime detector, risk engine, PAPER loop. See `adaptive_gold_bot/README.md` and `adaptive_gold_bot/reports/`. |
| `core/` | Minimal helpers used for Telegram messages (`telegram_notifier.py`, `logger.py`, `jarvis_paths.py`). |

## Setup (Windows, Python 3.11+)
```powershell
pip install MetaTrader5 pandas numpy matplotlib pyyaml python-dotenv pytest
```
1. Install and log in to the XM MT5 terminal (demo recommended).
2. Set the Telegram variables from `.env.example` as environment variables (never commit them).
3. Market data is not in the repo: run `adaptive_gold_bot/phase1_data_check.py` (and the download helpers in
   `ict_signal_bot/data.py`) to fetch history from your own terminal.

## Run
- Asia-breakout signal bot: `start_ict_forward_test.bat`
- Adaptive gold PAPER loop: `adaptive_gold_bot/start_paper.bat`
- Tests: `python -m pytest ict_signal_bot/tests` and (from `adaptive_gold_bot/`) `python -m pytest tests`
