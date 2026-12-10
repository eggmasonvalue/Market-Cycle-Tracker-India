# MAP

## Overview

Standalone engine: fetch Nifty index history from `niftyindices.com`,
normalize and derive valuation metrics, export versioned JSON, and serve
a zero-backend static dashboard from GitHub Pages. No Streamlit, no
server process, and no dependency on any sibling Indian Markets repo.

```mermaid
graph TD
    CLI["market-cycle CLI<br/>src/market_cycle/cli.py"] --> Export["Exporter<br/>src/market_cycle/export.py"]
    Export --> Client["Client<br/>src/market_cycle/client.py"]
    Export --> Analysis["Analysis<br/>src/market_cycle/analysis.py"]
    Client --> Upstream["niftyindices.com<br/>/BackPage/* + liveindexsa mapping"]
    Export --> Artifacts["JSON artifacts<br/>data/ (schema_version 1)"]
    Artifacts --> Site["Static site<br/>site/ (Plotly CDN)"]
```

## Modules

- `src/market_cycle/constants.py` — base/map URLs, endpoint paths, index
  groups, API date format, schema version, curated index universe.
- `src/market_cycle/client.py` — `NiftyIndicesClient`: session with urllib3
  retries, per-instance cached BOM-safe index mapping, form-encoded indices
  route, JSON series routes, and typed `NiftyIndicesError` failures.
- `src/market_cycle/analysis.py` — `parse_date`, `normalize_data`,
  `calculate_roe`, `process_index_data`, `calculate_stats`,
  `valuation_zone`, `validate_date_range`.
- `src/market_cycle/export.py` — builds all payloads in memory, then writes
  per-index JSON, `screener.json`, and `indices_manifest.json` last, each
  file via a same-directory temp file plus `os.replace`.
- `src/market_cycle/cli.py` — `market-cycle export --out DIR [--years N]
  [--indices A,B,...]`; exit 1 on any fetch/export failure.
- `site/index.html`, `site/styles.css`, `site/app.js` — deep dive, PE
  percentile-band chart, zone distribution, PE-vs-ROE scatter, sortable
  screener table, CSV download, stale/missing-data banners.

## Upstream endpoints

| Purpose | Route |
| --- | --- |
| Index mapping | `GET https://liveindexsa.niftyindices.com/assets/json/IndexMapping.json` |
| Subindex types | `POST /BackPage/gethistoricaltypeSubindexdata` (JSON) |
| Indices in subindex | `POST /BackPage/gethistoricaltypeindexdata` (form-encoded) |
| Total-return series | `POST /BackPage/getTotalReturnIndexString` (JSON) |
| PE/PB/div-yield series | `POST /BackPage/getpepbHistoricaldataDBtoString` (JSON) |
| Historical OHLC table | `POST /BackPage/getHistoricaldatatabletoString` (JSON) |

Series payloads send `{"cinfo": "<json string with name/startDate/endDate/
indexName>"}` with dates as `%d-%b-%Y`. Responses are bare JSON arrays
(array mislabelled `text/html` upstream); legacy `{"d": ...}` wrapping is
also unwrapped. HTML bodies, non-JSON bodies, non-200 statuses, and error
objects raise `NiftyIndicesError`.

## Normalized contract

`process_index_data(price_rows, ratio_rows)` always returns columns
`date, close, pe, pb, div_yield, roe` sorted by date over the union of
input dates. Missing upstream columns become all-NaN columns. Static-site
JSON mirrors this: `null` for missing numeric values, ISO `YYYY-MM-DD`
dates in per-index rows.

## Automation

- `.github/workflows/refresh-and-deploy.yml` — weekly Saturday (IST
  morning) cron plus `workflow_dispatch`: `uv sync`, export to `site/data`,
  deploy `site/` to GitHub Pages. Refreshed data is never committed.
- `.github/workflows/live-contracts.yml` — weekly staggered cron plus
  `workflow_dispatch`: `uv run pytest -m api -q`.
