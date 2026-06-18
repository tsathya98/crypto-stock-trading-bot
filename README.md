# Crypto Trading Agent — CoinDCX × Claude (MCP)

[![CI](https://github.com/tsathya98/crypto-stock-trading-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/tsathya98/crypto-stock-trading-bot/actions/workflows/ci.yml)
[![Security](https://github.com/tsathya98/crypto-stock-trading-bot/actions/workflows/security.yml/badge.svg)](https://github.com/tsathya98/crypto-stock-trading-bot/actions/workflows/security.yml)
[![CodeQL](https://github.com/tsathya98/crypto-stock-trading-bot/actions/workflows/codeql.yml/badge.svg)](https://github.com/tsathya98/crypto-stock-trading-bot/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue.svg)](https://www.python.org)
[![codecov](https://codecov.io/gh/tsathya98/crypto-stock-trading-bot/branch/main/graph/badge.svg)](https://codecov.io/gh/tsathya98/crypto-stock-trading-bot)
[![Code style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

A **24/7 crypto trading agent** you run on your own machine. A local
[MCP](https://modelcontextprotocol.io) server gives Claude **eyes + hands** on
[CoinDCX](https://coindcx.com): it reads the live market, computes a deterministic
EMA/RSI signal, and places **guarded** spot orders. Your keys stay in `.env` and
never leave your computer; Anthropic gets the LLM call, CoinDCX gets the order,
nothing else gets anything.

Crypto needs **no static IP** (the SEBI static-IP rule applies to stocks only) and
trades round the clock — so this is the path that actually runs unattended.

![Crypto Agent dashboard — live paper-trading view](docs/img/dashboard.png)

> _The local, read-only dashboard (no LLM in the loop): equity curve, open positions, order log,
> and per-coin signals served over a zero-dependency `/state` API. Shown here running a paper
> DCA-hold session on real CoinDCX price history — note the **PAPER · DRY-RUN** badge._

> ⚠️ **Educational/research tool. Dry-run by default — orders are simulated until
> you explicitly flip the switch.** A trading strategy you haven't validated will
> lose money faster on autopilot, not slower. Prove the signal on paper first.

> 📍 **Roadmap:** see [`PROGRESS.md`](PROGRESS.md) for the prioritized plan and
> [`docs/research/2026-06-17-feature-research.md`](docs/research/2026-06-17-feature-research.md)
> for the deep-research report (what to borrow from Freqtrade / `svamja/coindcx-python`,
> CoinDCX spot constraints, and the honest verdict on the "$3,800/week MCP" article).

---

## 🅿️ Status: PARKED — a documented negative result (2026-06-18)

This project is **parked** and published as a **pseudo-research artifact**. We rigorously tested
whether a retail bot can find real trading edge at ₹1,100, and the robust, honest answer is **no
deployable edge at this scale** — reached having lost **₹0** to the strategy hunt.

> **📄 Read the capstone:
> [`docs/research/2026-06-18-final-experiment-report.md`](docs/research/2026-06-18-final-experiment-report.md)**
> — the full experiment report (question, methods, results, live-deployment findings, conclusion).

The short version:
- **Strategy:** seven families (momentum, mean-reversion, rotation, slow-trend, vol-regime, and
  the classic EMA crossovers) all **FAIL** the pre-registered bar — beat buy-and-hold *and* be
  net-positive, out-of-sample, net of fees — across coins and timeframes. Confirmed three ways:
  our walk-forward, an exhaustive risk-adjusted sweep, and an adversarial literature review. The
  only honest property is *defensive* (drawdown avoidance), not alpha.
- **Live deployment:** we attempted to go live with the honest hold/DCA strategy, found and fixed
  two real integration bugs (lot-step quantization, scientific-notation serialization), but hit a
  hard external blocker: CoinDCX's **public order API returns `400` for every order** on this
  account, even though balance reads *and* manual-UI trading both work. That is an account-level
  API-order gate (needs CoinDCX support), not a code defect — our request matches their live docs
  and reference library exactly. **Zero rupees moved via the bot.**

Everything below still runs and is fully tested. Treat it as a **paper-safe learning/research
platform and a hold/DCA tool**, not an income stream.

---

## How it works

```mermaid
flowchart TB
    user(["You — plain English"]) --> cc["Claude Code"]
    cc <-->|"MCP (stdio)"| mcp["mcp_server.py<br/>(9 tools)"]
    cc -.->|"drives unattended"| loopB

    subgraph brains["Two interchangeable brains — run ONE"]
        loopA["Brain A · deterministic loop<br/>pure EMA/RSI, ~₹0"]
        loopB["Brain B · Claude Opus<br/>+ WebSearch"]
    end

    subgraph core["Shared core · app/engine"]
        signal["crypto_signal<br/>EMA/RSI signal"]
        trader["crypto_trader<br/>guarded order path"]
        book["crypto_book<br/>paper position & PnL"]
    end

    mcp --> signal
    loopA --> signal
    loopB --> mcp
    signal --> trader --> book
    trader -->|"dry-run · value cap · audit log"| client["coindcx.py"]
    client -->|"HTTPS · keys from .env"| api[("CoinDCX API<br/>market data · balances · orders")]

    book --> state[("data/crypto/*.json")]
    state --> dash["Dashboard<br/>React + /state API"]
```

The signal is computed in **code** (deterministic, testable), not eyeballed off a
chart — so you can trust and backtest it. Two interchangeable "brains" can run the
agent unattended (run **one** at a time — they share one paper book):

- **Deterministic loop** (`scripts/run_crypto_agent.py`) — pure EMA/RSI code, **~₹0** to
  run forever. Trailing-stop + take-profit + max-drawdown kill switch built in.
- **Claude-Code brain** (`scripts/run_claude_agent.py`) — Opus 4.8 reasons over the market
  via the MCP tools **+ WebSearch** for news ("what to invest"), placing dry-run orders and
  journaling each cycle to `agent/JOURNAL.md`. The "$3,800/week" article's pattern, for
  CoinDCX and paper-safe.

## Quick start

Dependencies use [**uv**](https://docs.astral.sh/uv/). Install it once, then:

```bash
cd crypto-stock-trading-bot
uv sync                                  # creates .venv, installs deps incl. the MCP SDK

cp .env.example .env                     # Linux/macOS  (Windows: copy .env.example .env)
# then paste your CoinDCX key + secret; keep CRYPTO_DRY_RUN=true for the first run

uv run python mcp_server.py              # smoke-run the server (Ctrl-C to stop)
```

`.mcp.json` registers the server with Claude Code automatically. Open Claude Code in
this folder and just talk to it:

> *"Analyze BTCINR and ETHINR. If either is a BUY with confidence above 0.6,
> dry-run a ₹300 order. Show me my balances first."*

Or let it run on its own — **pick one brain**:

```bash
uv run python scripts/run_crypto_agent.py    # deterministic loop (5-min ticks)
uv run python scripts/run_claude_agent.py    # Claude-Code brain; watch: tail -f agent/JOURNAL.md
```

**Does the signal even make money?** Backtest it on real CoinDCX history vs buy-and-hold,
net of fees — run this *before* trusting any of it:

```bash
uv run python scripts/run_crypto_backtest.py            # single backtest: watchlist, 1h, 1000 bars
uv run python scripts/run_walkforward.py --top 10 --mode trend      # honest OUT-OF-SAMPLE test, 10 coins, net of fees
uv run python scripts/run_walkforward.py --top 10 --mode reversion
uv run python scripts/run_walkforward.py --top 10 --mode slowtrend  # low-turnover trend (hold above long EMA)
uv run python scripts/run_walkforward.py --top 10 --mode volregime  # volatility-regime gating
uv run python scripts/run_rotation.py --top 10                      # cross-sectional momentum rotation
```

> **Does it actually have an edge? No — and the search is now complete.** The fixed hypothesis
> list is exhausted: six families tested out-of-sample across the 10 most-liquid INR coins, net of
> fees — momentum, momentum+MACD/volume, mean-reversion, cross-sectional rotation, low-turnover
> trend, and volatility-regime gating **all FAIL** (none both beats buy-and-hold *and* is
> net-positive). Funding-rate and alternative-data are data-blocked (no free backtestable history).
> The disciplined search is the **`edge-hunt` skill**; the full ledger + a cited literature review
> are in [`docs/research/`](docs/research/), and the dashboard's **Strategy Lab** tab renders the
> verdicts live. The bot stays on **paper** — treat it as a learning/infra platform, not an income
> stream.

**Watch it like Grafana** — a live local dashboard (Vite + React + Tailwind) reads the
agent's state files (equity curve, open positions, trades, per-coin signals, orders) and its
markdown journal over a zero-dependency Python `/state` API, no LLM in the loop. **Build the
frontend once**, then run the server (it serves the built app + the API):

```bash
cd frontend && npm install && npm run build && cd ..   # one-time (output frontend/dist)
uv run python scripts/run_dashboard.py            # → http://127.0.0.1:8787
uv run python scripts/run_dashboard.py --narrate  # + an LLM-written plain-English summary panel
# Dashboard hacking: `cd frontend && npm run dev` (port 5173, HMR, proxies /state → 8787)
```

### Get a CoinDCX API key

coindcx.com → **API Dashboard** → create a key. There is **no per-key permission selector** —
keys are full-access (Place Limit/Market Orders + Funds Balance + Account Details; no withdrawal
permission exists — good). Leave **Bind IP** off (dynamic home IP). Copy the **secret
immediately** — it's shown once. Paste both into `.env`.

> ⚠️ **Known blocker (this account, 2026-06-18):** balance reads work and **manual-UI trading
> works**, but the **public `POST /exchange/v1/orders/create` endpoint returns `400 "Invalid
> request"` for every API order** — market or limit, any size, any quantity format. The request
> matches CoinDCX's live docs and the `svamja/coindcx-python` reference library byte-for-byte, so
> this is an **account-level API-order gate**, not a code bug. If you hit this: confirm the
> account can trade manually, then open a CoinDCX support ticket to enable API order placement.
> See the [final experiment report](docs/research/2026-06-18-final-experiment-report.md) §5.

## Run it 24/7 (operations)

**Pick ONE brain** — both share the same paper book, so never run two at once:

```bash
uv run python scripts/run_crypto_agent.py    # Brain A — deterministic (pure code, ~₹0, recommended for the paper-proving phase)
uv run python scripts/run_claude_agent.py    # Brain B — Claude Opus + WebSearch (needs you logged into Claude Code)
```

> **Brain A now defaults to `crypto_strategy="hold"`** — buy-and-hold / DCA, since the edge hunt
> proved active trading loses to just holding (even on BTC/ETH alone, out-of-sample). Each
> `crypto_dca_every_hours` (24h) it spreads `crypto_dca_amount` (₹200) equally across
> `crypto_hold_markets` (default **`BTCINR,ETHINR`** — the safe big coins; empty = auto-scan the top
> `crypto_dca_basket_n` liquid non-pegged large-caps) and holds — **no stop-loss, no kill switch**
> (riding through dips is the point). Set `CRYPTO_STRATEGY=signal` to switch back to the active loop.

Plus the dashboard in its own terminal:

```bash
uv run python scripts/run_dashboard.py       # → http://127.0.0.1:8787
```

### Monitor it
- **Dashboard** → http://127.0.0.1:8787 — the equity curve, open positions, per-coin signal strip, order log, and the **agent-liveness chip** (green = alive, amber = stale/stopped).
- **Logs** (when started via the launcher scripts / auto-start; a manual `uv run` prints to its own terminal):
  ```bash
  # Linux / macOS
  tail -f data/crypto/loop.log     # follow the loop (Ctrl-C to stop watching)
  tail -f data/crypto/dash.log     # follow the dashboard
  ```
  ```powershell
  # Windows (PowerShell)
  Get-Content data\crypto\loop.log -Tail 30 -Wait
  Get-Content data\crypto\dash.log -Tail 30 -Wait
  ```
- **State files** (the source of truth): `data/crypto/{positions,equity,marks,signals,orders}.json`.

### Auto-start so it survives reboots / closing the terminal
Cross-platform launcher scripts wrap the env + logging:
`scripts/start_agent.{sh,cmd}` and `scripts/start_dashboard.{sh,cmd}` (append to `data/crypto/*.log`).
Pick **one** method for your OS — never run two loops, they share one paper book.

#### Linux / macOS

**Simplest — `nohup` (starts now, survives logout):**
```bash
chmod +x scripts/*.sh
nohup scripts/start_agent.sh &       # the deterministic loop
nohup scripts/start_dashboard.sh &   # the dashboard → http://127.0.0.1:8787
```

**Survives reboot — systemd user service (Linux):**
```bash
mkdir -p ~/.config/systemd/user
ROOT="$(pwd)"
cat > ~/.config/systemd/user/crypto-agent.service <<EOF
[Unit]
Description=Crypto paper-trading loop (dry-run)
[Service]
WorkingDirectory=$ROOT
ExecStart=$ROOT/scripts/start_agent.sh
Restart=on-failure
[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now crypto-agent.service
loginctl enable-linger "$USER"       # keep running after you log out
```
Repeat for a `crypto-dashboard.service` pointing at `start_dashboard.sh`. Manage with
`systemctl --user status|stop|disable crypto-agent`. (**macOS:** use the `nohup` route above,
or a `launchd` plist.)

#### Windows
Launcher scripts: `scripts\start_agent.cmd` and `scripts\start_dashboard.cmd`
(they use the venv Python and append to `data\crypto\*.log`).

**Option 1 — Startup folder (no admin).** Put shortcuts to those two `.cmd` files in
`shell:startup` (Win+R → `shell:startup`). They auto-launch (minimized) at every logon.

**Option 2 — Task Scheduler (needs admin; adds auto-restart-on-crash + no 3-day limit).**
Open **PowerShell as Administrator** and run:

```powershell
$root = "C:\path\to\crypto-stock-trading-bot"   # ← set this to where you cloned the repo
# stop any running copies + remove the Startup shortcuts so nothing double-runs
Get-CimInstance Win32_Process | ? { $_.CommandLine -like '*run_crypto_agent*' -or $_.CommandLine -like '*run_dashboard*' } | % { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\CryptoAgentLoop.lnk","$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\CryptoDashboard.lnk" -ErrorAction SilentlyContinue
$trigger = New-ScheduledTaskTrigger -AtLogOn
foreach ($t in @(
  @{ Name="CryptoAgentLoop"; Cmd="$root\scripts\start_agent.cmd";     Desc="Crypto paper-trading loop (dry-run)" },
  @{ Name="CryptoDashboard"; Cmd="$root\scripts\start_dashboard.cmd"; Desc="Crypto dashboard http://127.0.0.1:8787" })) {
  $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  $s.ExecutionTimeLimit = "PT0S"; $s.RestartCount = 3; $s.RestartInterval = "PT1M"
  Register-ScheduledTask -TaskName $t.Name -Action (New-ScheduledTaskAction -Execute $t.Cmd) -Trigger $trigger -Settings $s -Force -Description $t.Desc
}
Start-ScheduledTask -TaskName CryptoAgentLoop, CryptoDashboard      # start now (no logoff needed)
Get-ScheduledTask -TaskName CryptoAgentLoop, CryptoDashboard | Select TaskName, State
```

Check status / stop later (normal PowerShell, no admin):
```powershell
Get-ScheduledTask -TaskName CryptoAgentLoop, CryptoDashboard | Select TaskName, State
Stop-ScheduledTask  -TaskName CryptoAgentLoop, CryptoDashboard          # stop the running instances
Disable-ScheduledTask -TaskName CryptoAgentLoop, CryptoDashboard        # stop auto-starting at logon
```

> Pick **one** auto-start method, not both, or two loops will fight over one paper book.
> Stays in `CRYPTO_DRY_RUN=true` regardless — going live is a separate, deliberate flip.

## The MCP tools (what Claude can call)

| Tool | Auth | What it does |
|---|---|---|
| `get_markets(quote)` | public | List active spot markets for a quote currency (INR/USDT) |
| `get_ticker(market)` | public | Last price, bid/ask, 24h change for one market |
| `analyze(market, interval)` | public | Fused EMA9/21 + RSI(14) signal: side, confidence, stop, target |
| `get_balance()` | signed | Your non-zero balances |
| `place_order(market, side, quantity, ...)` | signed | **Guarded** spot order (dry-run + value cap + audit log) |
| `get_open_orders(market)` | signed | Your active (un-filled) orders |
| `cancel_order(order_id)` | signed | Cancel one open order |
| `get_positions()` | local+public | Paper book: open positions marked to live price, PnL, equity |
| `trade_log()` | local | Every order attempt recorded (dry or live) |

## The signal logic (`crypto_signal.analyze_candles`)

Per market, on the chosen interval, from raw CoinDCX candles:

- **Trend** — EMA9 vs EMA21. **Momentum** — RSI(14). (`ema`/`rsi` live in `crypto_signal.py`.)
- **Decision** — `BUY` when trend is up **and** RSI ≥ 55; `SELL` when trend is down
  **and** RSI ≤ 45; otherwise **`FLAT`** (trend and momentum disagree → no trade).
- **Confidence** — scales with how strongly trend and momentum agree.
- **Stop / target** — sized from recent candle-range volatility, target at ~1.5× the
  stop distance (R:R ≈ 1.5).

Deliberately conservative: a mixed read returns `FLAT` rather than forcing a coin-flip
entry. Pure code → same candles always produce the same signal → unit-tested and backtestable.

## Safety model (defense in depth)

1. **Dry-run by default** (`CRYPTO_DRY_RUN=true`) — `place_order` simulates the fill and
   **never calls the live endpoint**. Flip to `false` only after a clean rehearsal.
2. **Per-order value cap** (`CRYPTO_MAX_ORDER_VALUE`, quote ccy) — entries above it are
   rejected before any live call.
3. **Long-only spot** — the agent can only `sell` what it `buy`s first; it never shorts.
4. **Max-drawdown kill switch** — the loop halts + flattens if equity drops `CRYPTO_MAX_DRAWDOWN_PCT` from its peak.
5. **Withdrawals impossible** — the CoinDCX trading API has no withdrawal endpoint, so a
   leaked key can trade but can never move funds off the exchange.
6. **Full audit log** — every attempt (dry or live) is appended to `data/crypto/orders.json`.

**Going live** (after the signal proves itself on paper): set `CRYPTO_DRY_RUN=false`,
then place **one tiny real order** (e.g. ₹50, well under the cap) as a deliberate live
smoke test before letting the agent loop. CoinDCX has no testnet, so this is your real-API
rehearsal.

## What's inside

| Piece | Where | Notes |
|---|---|---|
| CoinDCX client | `app/engine/coindcx.py` | HMAC-SHA256 signed private calls + public market data |
| MCP server | `mcp_server.py` | The tools above; FastMCP over stdio (thin wrappers) |
| Signal | `app/engine/crypto_signal.py` | EMA/RSI fusion, pure & deterministic |
| Guarded orders | `app/engine/crypto_trader.py` | The one order path: dry-run, value cap, audit, paper fill |
| Paper book | `app/engine/crypto_book.py` | Positions, realised/unrealised PnL, equity curve |
| Deterministic brain | `app/engine/crypto_loop.py`, `scripts/run_crypto_agent.py` | Trailing stop + kill switch + entries |
| Claude-Code brain | `agent/PLAYBOOK.md`, `scripts/run_claude_agent.py` | Opus loop over the MCP + WebSearch |
| Dashboard | `frontend/` (Vite + React + Tailwind), `scripts/run_dashboard.py` (`/state` API) | Live read-only viewer (facts) + optional LLM narrator |
| Backtest | `app/engine/crypto_backtest.py`, `scripts/run_crypto_backtest.py` | Replays history through the signal; return vs buy-and-hold, net of fees |
| Walk-forward | `app/engine/crypto_walkforward.py`, `scripts/run_walkforward.py` | Out-of-sample edge test (optimise in-sample, score unseen) — the honest gate |
| Rotation | `app/engine/crypto_xsectional.py`, `scripts/run_rotation.py` | Cross-sectional momentum rotation across the universe (edge-hunt #1) |
| Edge hunt | `.claude/skills/edge-hunt/`, `docs/research/edge-hunt-ledger.md` | The disciplined alpha search + the ledger of what's been tried (all FAIL so far) |
| Settings | `app/config/settings.py` | `coindcx_*`, `crypto_*` knobs |
| API reference | `.claude/skills/coindcx-api/SKILL.md` | Auth, endpoints, signing, gotchas |
| State (gitignored) | `data/crypto/*.json`, `agent/JOURNAL.md` | Audit log, paper book, equity, agent journal |

## Tests

```bash
uv run pytest                 # full suite (crypto-only)
uv run pytest --cov=app       # with coverage
```

CoinDCX is fully mocked — tests never hit a real API.
