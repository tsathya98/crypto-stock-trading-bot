## What & why

<!-- What does this change and why? Link any related issue. -->

## Checklist

- [ ] `uv run ruff check .` and `uv run ruff format --check .` pass
- [ ] `uv run mypy app mcp_server.py` passes
- [ ] `uv run pytest` passes (coverage gate met)
- [ ] Frontend (if touched): `npm run lint && npm run typecheck && npm run build` pass
- [ ] No secrets, credentials, or personal paths added
- [ ] Docs updated if behavior changed

## Trading-strategy PRs only

- [ ] Includes walk-forward, out-of-sample evidence (net of fees)
- [ ] Adds a row to `docs/research/edge-hunt-ledger.md`
- [ ] Keeps `CRYPTO_DRY_RUN=true` — no real-money path enabled by default
