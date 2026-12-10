# CONVENTIONS

## Commands

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
uv run pytest -m api -q
uv run market-cycle export --out site/data --years 10
uv run market-cycle export --out /tmp/mcti-smoke --indices "NIFTY 50,NIFTY BANK" --years 2
npx --yes markdownlint-cli2 AGENTS.md README.md "context/**/*.md"
python3 -m http.server --directory site 8000
```

## Code

- Package: `src/market_cycle/`; snake_case functions/variables;
  `SCREAMING_SNAKE_CASE` constants.
- Python >=3.12; line length 100; ruff `E,F,I,UP,B`.
- Floored deps only (`>=`); never commit `uv.lock`, `.venv/`, caches,
  `*.pyc`, or generated `site/data/`.
- No sibling-repo imports; no Streamlit/Plotly-Python in the engine.
- Raise `NiftyIndicesError`/`ExportError` on upstream failure; never
  return silent `[]`, `{}`, or `None` for a failed fetch.
- `calculate_stats`: `z_score` = (latest-mean)/std (ddof=1);
  `robust_z_score` = 0.6745*(latest-median)/MAD; `n < 2` spreads are 0.0.
- ROE = PB/PE*100; PE <= 0 means ROE is undefined (NaN/null).
- Dates: API `%d-%b-%Y`; artifact rows ISO `YYYY-MM-DD`; validate
  `from_date <= to_date` before fetching.

## Tests

- Offline (`pytest -q`): fake transport, captured live shapes, loopback
  server only; zero external network.
- Live (`pytest -m api -q`): `pytestmark = pytest.mark.api`, zero
  `pytest.skip`, module-scoped client, <=2 requests per endpoint.
- New endpoint behaviour needs an offline fake-transport test plus a live
  contract probe.

## Docs

- Five-file layout: `AGENTS.md`, `README.md`, `context/MAP.md`,
  `context/DECISIONS.md`, `context/CONVENTIONS.md`.
- No `CHANGELOG`; git history is the changelog.
