"""Local dashboard for the crypto agent — deterministic, read-only, zero deps.

Serves the built React app (`frontend/dist`, made by `npm run build`) plus a
`/state` JSON endpoint that reads the agent's state files and returns them. It computes
nothing and trades nothing — it just renders the *facts* the trader writes
(`data/crypto/{marks,equity,positions,orders}.json`) and the agent's *reasoning*
(`agent/JOURNAL.md`). Decoupled by design: if the agent dies the dashboard still
shows the last state; if the dashboard dies the agent keeps trading.

Only whitelisted files are exposed (never `.env` or the repo) — a plain static
file server from the repo root would leak secrets, so this uses a fixed handler.

Optional **`--narrate`**: a background thread periodically asks `claude` (auto
mode, read-only) to write a plain-English status to `agent/SUMMARY.md`, which the
page shows as the "Narrator" panel — the LLM layer on top of the deterministic facts.

Usage:
  uv run python scripts/run_dashboard.py                 # http://127.0.0.1:8787
  uv run python scripts/run_dashboard.py --port 9000 --narrate --narrate-interval 600
"""

import argparse
import json
import mimetypes
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config.settings import settings

DIST = ROOT / "frontend" / "dist"  # built Vite + React app (run `npm run build` in frontend/)
EDGE_RESULTS = (
    ROOT / "docs" / "research" / "edge-results.json"
)  # edge-hunt verdicts (Strategy Lab tab)
CRYPTO = settings.data_dir / "crypto"
JOURNAL = ROOT / "agent" / "JOURNAL.md"
SUMMARY = ROOT / "agent" / "SUMMARY.md"
NARRATE_PROMPT = (
    "Read data/crypto/marks.json (current equity, open positions, realised/unrealised PnL) and "
    "the last entries of agent/JOURNAL.md, then OVERWRITE agent/SUMMARY.md with a 3-5 sentence "
    "plain-English status for a human glancing at a dashboard: current equity vs starting cash, "
    "what's open and the gist of why, what the agent is watching, and any risk flag. Factual and "
    "concise — no preamble, just the status."
)
NARRATE_TOOLS = "Read,Write,mcp__coindcx"


def _read_json(path: Path, default):
    """Return parsed JSON from path, or default if missing/unreadable.

    Args:
        path: File to read.
        default: Value to return when the file is absent or invalid.

    Returns:
        The parsed JSON, or default.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def build_state() -> dict:
    """Assemble the dashboard payload from the agent's state files (read-only).

    Returns:
        ``{dry_run, watchlist, loop_interval, book, open_marked, scoreboard,
        marks_ts, equity, orders, journal, summary, agent_state, now}`` — equity
        is the time series, open_marked the last marked open positions, marks_ts
        the agent's last mark (for liveness), book the raw paper book.
    """
    marks = _read_json(CRYPTO / "marks.json", {})
    journal = JOURNAL.read_text(encoding="utf-8")[-8000:] if JOURNAL.exists() else ""
    summary = SUMMARY.read_text(encoding="utf-8").strip() if SUMMARY.exists() else ""
    return {
        "dry_run": settings.crypto_dry_run,
        "watchlist": settings.crypto_watchlist,
        "loop_interval": settings.crypto_loop_interval,
        "book": _read_json(CRYPTO / "positions.json", {}),
        "open_marked": marks.get("open", []),
        "scoreboard": marks.get("scoreboard", {}),
        "marks_ts": marks.get("ts"),
        "signals": _read_json(CRYPTO / "signals.json", {}),
        "equity": _read_json(CRYPTO / "equity.json", []),
        "orders": _read_json(CRYPTO / "orders.json", [])[-50:],
        "journal": journal,
        "summary": summary,
        "agent_state": _read_json(CRYPTO / "agent.json", {}),
        "now": int(time.time() * 1000),
    }


class Handler(BaseHTTPRequestHandler):
    """Serves the dashboard page and the /state JSON; nothing else."""

    def _send(self, body: bytes, content_type: str) -> None:
        """Write a 200 response with the given body and content type."""
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        """Serve /state (JSON) and the built SPA from frontend/dist (with SPA fallback)."""
        if self.path.startswith("/state"):
            self._send(json.dumps(build_state()).encode(), "application/json")
            return
        if self.path.startswith("/strategies"):  # edge-hunt ledger as JSON (Strategy Lab tab)
            self._send(json.dumps(_read_json(EDGE_RESULTS, {})).encode(), "application/json")
            return
        if not DIST.exists():
            self.send_error(503, "frontend not built — run `npm run build` in frontend/")
            return
        rel = self.path.split("?", 1)[0].lstrip("/") or "index.html"
        target = (DIST / rel).resolve()
        if not target.is_file() or not target.is_relative_to(DIST):
            target = DIST / "index.html"  # SPA fallback; never escapes dist
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send(target.read_bytes(), ctype)

    def log_message(self, *_a) -> None:  # silence per-request logging
        """Suppress the default stderr request log."""


def _narrate_loop(interval: float, model: str) -> None:
    """Periodically have `claude` refresh agent/SUMMARY.md (best-effort).

    Args:
        interval: Seconds between narration refreshes.
        model: Model alias for `claude --model`.
    """
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            subprocess.run(
                [
                    "claude",
                    "-p",
                    NARRATE_PROMPT,
                    "--permission-mode",
                    "auto",
                    "--allowedTools",
                    NARRATE_TOOLS,
                    "--model",
                    model,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=180,
            )
        except Exception as exc:  # never let narration kill the dashboard
            print(f"[dashboard] narrate error: {exc!r}", flush=True)
        time.sleep(interval)


def main() -> None:
    """Parse args, optionally start the narrator thread, and serve forever."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument(
        "--narrate", action="store_true", help="LLM-write agent/SUMMARY.md periodically"
    )
    parser.add_argument("--narrate-interval", type=float, default=600.0)
    parser.add_argument("--model", default="opus")
    args = parser.parse_args()

    if args.narrate:
        threading.Thread(
            target=_narrate_loop, args=(args.narrate_interval, args.model), daemon=True
        ).start()
        print(f"[dashboard] narrator on (every {args.narrate_interval:.0f}s)", flush=True)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[dashboard] http://{args.host}:{args.port}  (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[dashboard] stopped.")


if __name__ == "__main__":
    main()
