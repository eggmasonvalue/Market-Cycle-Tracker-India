# DECISIONS

Curated architecture decisions only. Newest first within each topic;
superseded entries stay for history.

## 2026-12-10 — Standalone repo, niftyindices.com is the sole source

- Status: accepted.
- Context: index-level valuation history (TRI, PE/PB/div-yield) is not part
  of the exchange equity surface in `exchange-access`; this repo is its
  only consumer of `niftyindices.com` routes.
- Decision: keep the client here, standalone and public, with zero
  dependency on `exchange-access` or any sibling repo. Promote the raw
  client only if a second consumer appears.
- Consequences: endpoint migrations are detected by this repo's own
  `-m api` contract tests.

## 2026-12-10 — Replace Streamlit with decoupled export + static Pages site

- Status: accepted; supersedes the legacy Streamlit Cloud deployment
  (`app.py` + `requirements.txt`, removed).
- Context: Streamlit tied data access to a stateful server process and UI
  code; the valuable asset is the dataset, not the widget tree.
- Decision: a `market-cycle` CLI exports versioned JSON artifacts
  (`schema_version`, `generated_at`, manifest/screener/per-index files);
  `site/` is a zero-backend static frontend deployed via GitHub Pages.
- Consequences: any external app or agent can consume the artifacts; the
  weekly workflow builds data into the Pages artifact instead of
  committing refreshed JSON.

## 2026-12-10 — Successor `/BackPage/*` routes and response handling

- Status: accepted.
- Context: the old `/Backpage.aspx/*` page methods redirect to HTML, the
  old mapping host no longer resolves, and successor responses are bare
  JSON arrays (probed live 2026-12-10).
- Decision: use `/BackPage/<method>` routes; mapping from
  `liveindexsa.niftyindices.com` decoded as `utf-8-sig` (BOM) and cached
  per client instance; indices route form-encoded with
  `cinfo[indextype]`/`cinfo[indexgroup]`; all unwrapping lives in `_post`,
  which raises `NiftyIndicesError` on HTML/non-JSON/non-200/error payloads.
- Consequences: route or shape migrations fail loudly in the weekly
  `live-contracts` job instead of rendering empty UI.

## 2026-12-10 — Curated export universe

- Status: accepted.
- Decision: export a curated list of 27 broad, sectoral, strategy and
  thematic indices (`constants.CURATED_INDICES`), each probed live to
  return both total-return and PE/PB rows. `--indices` overrides the list.
- Consequences: the weekly Pages build stays small and fast; newly listed
  indices join only after a live probe confirms both series.

## 2026-12-10 — Derived ROE and accurately labelled stats

- Status: accepted.
- Decision: ROE is derived as `PB / PE * 100` and is undefined (NaN/null)
  when PE is not positive. `calculate_stats` reports `z_score` as
  `(latest - mean) / std` (ddof=1) and `robust_z_score` as
  `0.6745 * (latest - median) / MAD`; percentiles use the mid-rank of the
  latest value. PE/PB zones are Undervalued/Fairly valued/Overvalued at
  the 20/80 percentiles; dividend yield and ROE use Low/Average/High.
- Consequences: screener and site labels match the computed quantities;
  `n < 2` yields zero spreads and zero z-scores, never NaN-as-truthy.

## 2026-12-10 — Fail-loud, all-or-nothing artifacts

- Status: accepted.
- Decision: the exporter builds every payload in memory before writing;
  any failed or empty critical fetch aborts with a non-zero CLI exit and
  no manifest update. Files are replaced atomically, manifest last.
- Consequences: downstream consumers never see silently empty artifacts.

## 2026-12-10 — Floored uv project, two-lane tests

- Status: accepted.
- Decision: `pyproject.toml` (Python >=3.12) with floored dependencies
  (`requests`, `pandas`, `numpy`; dev `pytest`, `pytest-cov`, `ruff`),
  explicit ruff and pytest config, `-m 'not api'` default addopts, and no
  committed `uv.lock`. Offline tests use fake transports and captured live
  shapes; live probes (`tests/test_contract_live.py`) never skip.
- Consequences: dependency drift is visible in CI logs (`uv pip list`)
  rather than frozen in a lockfile.

## 2026-02-24 — Streamlit Cloud deployment (superseded)

- Status: superseded by "Replace Streamlit with decoupled export +
  static Pages site" (2026-12-10).
- Historical decision: deploy via Streamlit Cloud using a root
  `requirements.txt` and `streamlit run app.py`.
