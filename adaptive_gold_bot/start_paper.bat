@echo off
REM Adaptive Gold - PAPER mode (no orders). Telegram notifications only.
cd /d "%~dp0"
set PYTHONPATH=%~dp0
start "Adaptive Gold PAPER" /min python main.py
