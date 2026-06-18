# Contributing

Thanks for your interest! This repo is published primarily as a **documented negative-result
research artifact** (see [`docs/research/2026-06-18-final-experiment-report.md`](docs/research/2026-06-18-final-experiment-report.md)),
so it is **parked** — but issues, corrections, and well-scoped PRs are welcome.

## Development setup

Dependencies are managed with [**uv**](https://docs.astral.sh/uv/).

```bash
uv sync                       # create .venv + install deps (incl. dev group)
uv run pytest                 # run the test suite
cp .env.example .env          # Linux/macOS (Windows: copy .env.example .env); fill in keys, keep CRYPTO_DRY_RUN=true

cd frontend && npm ci && npm run build   # build the dashboard SPA (optional)
```

## Before you open a PR

Run the same checks CI runs — they must pass:

```bash
uv run ruff check .           # lint
uv run ruff format --check .  # formatting
uv run mypy app mcp_server.py # type check
uv run pytest                 # tests (coverage gate enforced)

cd frontend && npm run lint && npm run typecheck && npm run build
```

Or install the git hooks so this happens automatically:

```bash
uv run pre-commit install
```

## Standards

- **Imports at module top only** (no function-level imports); PEP 8 throughout.
- **Docstrings** on every public function (Description / Args / Returns).
- **Unify, don't duplicate** — search for existing logic before adding a function; avoid
  trivial 1–3 line helpers.
- **Tests** mirror modules 1:1 (`app/engine/x.py` → `tests/engine/test_x.py`), are
  function-based (no test classes), and keep per-file coverage ≥ 90% / overall ≥ 80%.

## The non-negotiable trading rule

This is a **paper-trading research platform**. The discipline that keeps the research honest is
documented in [`docs/research/edge-hunt-ledger.md`](docs/research/edge-hunt-ledger.md):

- Strategies are validated **walk-forward, out-of-sample, net of fees**, against a
  pre-registered bar — never by a single in-sample backtest.
- **No real money** enters a strategy hunt. `CRYPTO_DRY_RUN` stays `true` until something
  genuinely passes the bar, and even then the first live step is a tiny plumbing test.

PRs that add a strategy must include its walk-forward evidence and a row in the ledger.
