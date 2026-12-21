@echo off
rem OpenView Chess setup: packages, Stockfish and a desktop shortcut.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
echo.
pause
