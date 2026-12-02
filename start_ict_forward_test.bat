@echo off
REM Asya kirilimi sinyal botu - 19 piyasa, en fazla 5 acik sinyal. Islem acmaz, sadece Telegram'a sinyal atar.
cd /d "%~dp0"
set PYTHONPATH=%~dp0
start "Asya kirilimi sinyal botu" /min python -m ict_signal_bot.asia_live
