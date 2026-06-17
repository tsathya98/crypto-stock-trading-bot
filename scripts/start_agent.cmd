@echo off
REM Launches the deterministic paper-trading loop using the project's venv Python.
REM Used by the "CryptoAgentLoop" scheduled task (and double-clickable). Logs to data\crypto\loop.log.
cd /d "%~dp0.."
if not exist "data\crypto" mkdir "data\crypto"
".venv\Scripts\python.exe" scripts\run_crypto_agent.py >> "data\crypto\loop.log" 2>&1
