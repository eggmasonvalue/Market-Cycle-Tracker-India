# AGENTS.md

## Purpose

Standalone public repo that tracks NSE index valuation cycles (price, P/E,
P/B, dividend yield, ROE) from `niftyindices.com` and publishes a static
dashboard. This repo has zero dependency on `exchange-access` or any other
Indian Markets repo.

## Layout

- `src/market_cycle/client.py` — `niftyindices.com` `/BackPage/*` client.
- `src/market_cycle/analysis.py` — normalization, ROE, stats, zones.
- `src/market_cycle/export.py` — versioned JSON artifact writer.
- `src/market_cycle/cli.py` — `market-cycle` entry point.
- `src/market_cycle/constants.py` — endpoints, groups, curated universe.
- `site/` — zero-backend static frontend (Plotly via CDN, no build step).
- `tests/` — offline tests plus opt-in live probes (`-m api`).
- `context/` — `MAP.md`, `DECISIONS.md`, `CONVENTIONS.md`.

## Commands

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
uv run pytest -m api -q
uv run market-cycle export --out site/data
npx --yes markdownlint-cli2 AGENTS.md README.md "context/**/*.md"
```

## Rules

- Keep the repo standalone and public; add no sibling-repo dependencies.
- Fail loudly: upstream errors raise `NiftyIndicesError`/`ExportError` and
  the CLI exits non-zero; never publish empty artifacts silently.
- Live `api` tests never skip; offline tests never touch the network
  (loopback test server excepted).
- Floors only in `pyproject.toml` (`>=`); never commit `uv.lock`.
- Update `context/` docs in the same change as behaviour changes that
  affect the data contract, commands, or architecture.
