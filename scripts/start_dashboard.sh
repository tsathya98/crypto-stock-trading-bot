#!/usr/bin/env bash
# Launches the dashboard server. Linux/macOS counterpart of start_dashboard.cmd.
# Logs to data/crypto/dash.log.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/crypto
exec uv run python scripts/run_dashboard.py --port 8787 >> data/crypto/dash.log 2>&1
