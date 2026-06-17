@echo off
REM Launches the dashboard server using the project's venv Python.
REM Used by the "CryptoDashboard" scheduled task (and double-clickable). Logs to data\crypto\dash.log.
cd /d "%~dp0.."
if not exist "data\crypto" mkdir "data\crypto"
".venv\Scripts\python.exe" scripts\run_dashboard.py --port 8787 >> "data\crypto\dash.log" 2>&1
