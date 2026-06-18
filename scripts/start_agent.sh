#!/usr/bin/env bash
# Launches the deterministic paper-trading loop. Linux/macOS counterpart of start_agent.cmd.
# Logs to data/crypto/loop.log. Used by the systemd unit / nohup / cron @reboot.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/crypto
exec uv run python scripts/run_crypto_agent.py >> data/crypto/loop.log 2>&1
