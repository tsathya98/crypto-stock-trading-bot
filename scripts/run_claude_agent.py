"""Run the Claude-Code brain in a 24/7 loop over the CoinDCX MCP server.

The LLM variant of the agent (vs the deterministic `run_crypto_agent.py`): each
iteration invokes `claude` headless with the standing orders in `agent/PLAYBOOK.md`,
letting Opus read the market via the MCP tools, research coins with WebSearch, and
place **dry-run** orders — then append a cycle entry to `agent/JOURNAL.md`, which is
both its memory across iterations and the human-readable feed you watch.

This is the "$3,800/week" article's eyes+brain+hands pattern, but for CoinDCX and
paper-safe: it inherits every guard in `execute_order` (dry-run, value cap, audit).

Runs under Claude's **auto mode** (`--permission-mode auto`), not
`--dangerously-skip-permissions`: an LLM safety classifier still vets every action,
so genuinely dangerous moves (real-money transactions, pushing to main, editing
secrets, spawning unsafe agents) stay blocked. We pre-allow only this project's
dry-run-guarded MCP tools + WebSearch + the journal files so the paper loop can
actually function unattended; the classifier governs everything else.

Usage:
  uv run python scripts/run_claude_agent.py                 # loop forever, 5-min ticks
  uv run python scripts/run_claude_agent.py --interval 600 --max-iters 10
  uv run python scripts/run_claude_agent.py --model opus

Requires the `claude` CLI on PATH and `.mcp.json` (auto-registers the coindcx server).
Refuses to start if CRYPTO_DRY_RUN is off, unless you pass --i-understand-live.
Watch it live in another terminal:  tail -f agent/JOURNAL.md
"""

# Tools pre-approved each cycle (auto mode's classifier vets everything else): this
# project's dry-run-guarded MCP server, web research, and the journal read/write.
ALLOWED_TOOLS = "mcp__coindcx,WebSearch,WebFetch,Read,Edit,Write"

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config.settings import settings

JOURNAL = ROOT / "agent" / "JOURNAL.md"
RUN_LOG = ROOT / "agent" / "runs.log"
PROMPT = (
    "You are the autonomous crypto trading agent. Read agent/PLAYBOOK.md for your standing "
    "orders and agent/JOURNAL.md for your recent history, then run exactly ONE trading cycle "
    "now per the playbook (recall → ground truth via get_positions/get_balance → manage open "
    "positions → hunt the watchlist using analyze + WebSearch → place any dry-run orders), and "
    "finish by appending a concise dated entry to agent/JOURNAL.md. Doing nothing is fine if "
    "nothing is a clean trade. Be brief."
)


def _run_cycle(model: str, timeout: float) -> None:
    """Invoke `claude` headless for one trading cycle and tee output to the run log.

    Args:
        model: Model alias passed to `claude --model` (e.g. "opus").
        timeout: Per-cycle wall-clock limit in seconds.
    """
    cmd = [
        "claude",
        "-p",
        PROMPT,
        "--permission-mode",
        "auto",
        "--allowedTools",
        ALLOWED_TOOLS,
        "--model",
        model,
    ]
    try:
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        out = (result.stdout or "") + (result.stderr or "")
    except subprocess.TimeoutExpired:
        out = f"[cycle timed out after {timeout:.0f}s]"
    except FileNotFoundError:
        raise SystemExit("`claude` CLI not found on PATH — install Claude Code first.") from None
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    print(out.strip()[-2000:], flush=True)
    with RUN_LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"\n===== {stamp} =====\n{out}\n")


def main() -> None:
    """Parse args, enforce the dry-run gate, then loop the Claude cycle on an interval."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interval",
        type=float,
        default=settings.crypto_loop_interval,
        help="seconds to sleep between cycles",
    )
    parser.add_argument("--max-iters", type=int, default=0, help="0 = run forever")
    parser.add_argument("--model", default="opus", help="claude --model alias")
    parser.add_argument("--timeout", type=float, default=600.0, help="per-cycle timeout (s)")
    parser.add_argument(
        "--i-understand-live",
        action="store_true",
        help="allow running while CRYPTO_DRY_RUN is off (real orders)",
    )
    args = parser.parse_args()

    if not settings.crypto_dry_run and not args.i_understand_live:
        raise SystemExit(
            "CRYPTO_DRY_RUN is off — refusing to start. Re-run with "
            "--i-understand-live only if you truly mean to place real orders."
        )

    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    if not JOURNAL.exists():
        JOURNAL.write_text(
            "# Crypto Agent Journal\n\nThe brain appends one entry per cycle below.\n"
        )

    mode = "DRY-RUN (paper)" if settings.crypto_dry_run else "LIVE (real money)"
    print(
        f"[claude-agent] starting — {mode}, model={args.model}, every {args.interval:.0f}s, "
        f"watchlist {settings.crypto_watchlist}",
        flush=True,
    )
    i = 0
    try:
        while True:
            i += 1
            print(f"[claude-agent] --- cycle {i} ---", flush=True)
            _run_cycle(args.model, args.timeout)
            if args.max_iters and i >= args.max_iters:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[claude-agent] stopped.", flush=True)


if __name__ == "__main__":
    main()
