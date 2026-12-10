# India Market Cycle Tracker

Decoupled Python data engine plus a zero-backend static dashboard for NSE
index valuation cycles. Daily total-return, P/E, P/B and dividend-yield
history is fetched from `niftyindices.com`, derived into ROE and percentile
valuation zones, and exported as versioned JSON that any frontend, agent,
or script can consume directly.

## Features

- **Single-index deep dive**: price, P/E, P/B, dividend yield and ROE
  overlays, PE percentile valuation bands, and per-metric percentile stats.
- **Market screener**: PE valuation-zone distribution, interactive PE-vs-ROE
  scatter (bubble size = dividend yield), sortable table, and CSV download.
- **Decoupled data contract**: `market-cycle export` writes
  `indices_manifest.json`, `screener.json`, and `indices/<slug>.json`, each
  carrying `schema_version` and `generated_at`.
- **Fail-loud pipeline**: a failed upstream fetch exits non-zero and writes
  no new artifacts instead of publishing empty data.

## Quick start

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
uv run market-cycle export --out site/data --years 10
```

Serve the static site (any static file server works):

```bash
python3 -m http.server --directory site 8000
```

Then open <http://localhost:8000>. An export limited to a few indices is
useful for a smoke test:

```bash
uv run market-cycle export --out /tmp/mcti-smoke --indices "NIFTY 50,NIFTY BANK" --years 2
```

## Data contract

Artifacts written by the exporter:

- `indices_manifest.json` — source, date range, and one entry per index
  (`name`, `segment`, `slug`, `file`, `rows`, `latest_date`, `latest`).
- `screener.json` — one summary row per index with latest/median values,
  percentiles, zones and z-scores for PE, PB, dividend yield and ROE.
- `indices/<slug>.json` — full daily `rows`
  (`date`, `close`, `pe`, `pb`, `div_yield`, `roe`), `latest` snapshot, and
  per-metric `stats` (`count`, `min`, `max`, `mean`, `median`, `std`, `mad`,
  `latest`, `percentile`, `z_score`, `robust_z_score`, `zone`).

ROE is derived as `PB / PE * 100` (undefined when PE is not positive).
PE/PB percentile zones are Undervalued (<20), Fairly valued (20-80) and
Overvalued (>80); dividend yield and ROE use Low/Average/High bands.

## Development

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
uv run pytest -m api -q
npx --yes markdownlint-cli2 AGENTS.md README.md "context/**/*.md"
```

Offline tests use a fake transport plus real captured live payload shapes.
Live contract probes are opt-in with `-m api` and fail loudly.

## Deployment

GitHub Actions (`.github/workflows/refresh-and-deploy.yml`) exports fresh
data weekly and deploys `site/` to GitHub Pages; refreshed data is built
into the Pages artifact and never committed to the repo.

## Licence

GPL-3.0 — see `LICENSE`.
