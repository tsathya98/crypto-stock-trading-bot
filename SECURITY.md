# Security Policy

## Reporting a vulnerability

Please **do not** open a public issue for security vulnerabilities. Instead, use
GitHub's [private vulnerability reporting](https://github.com/tsathya98/crypto-stock-trading-bot/security/advisories/new)
("Report a vulnerability" under the **Security** tab). You'll get an acknowledgement
within a few days.

## Threat model & built-in safeguards

This is a personal research project, but it touches an exchange API and real money,
so it is designed defensively:

- **No secrets in the repo.** API credentials live only in a local, git-ignored `.env`
  (see `.env.example`). The key/secret are never logged, printed, or serialized into the
  order audit log. CI runs a secret scan (gitleaks) on every push to catch accidental commits.
- **Withdrawal-incapable keys.** The CoinDCX trading API has **no withdrawal endpoint**, so
  even a leaked key can place trades but can never move funds off the exchange. Create keys
  with withdrawal permission **off**.
- **Paper-safe by default.** `CRYPTO_DRY_RUN=true` simulates every fill; the live endpoint is
  never called until you explicitly flip it off. A per-order value cap (`CRYPTO_MAX_ORDER_VALUE`)
  is enforced server-side in the single guarded order path.
- **Read-only, loopback dashboard.** The dashboard binds `127.0.0.1` and serves only a fixed,
  whitelisted set of state files behind a path-traversal guard. **Do not bind it to a public
  interface** (`--host 0.0.0.0`) without putting authentication and TLS in front of it.
- **Autonomous LLM modes.** The optional Claude "brain" (`run_claude_agent.py`) and the
  dashboard's `--narrate` flag run an LLM unattended in `--permission-mode auto` (never
  `--dangerously-skip-permissions`). The auto-mode classifier still blocks real-money and
  secret-touching actions. Review `ALLOWED_TOOLS` before changing this.

## Supported versions

This project is **parked** (see the README). Security reports are still welcome and will be
addressed on a best-effort basis on the `main` branch.
