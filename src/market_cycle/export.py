"""Export versioned JSON data artifacts for any downstream consumer."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from market_cycle.analysis import calculate_stats, process_index_data, validate_date_range
from market_cycle.constants import (
    CURATED_INDICES,
    DATE_FMT_API,
    GROUP_PE_PB,
    GROUP_TOTAL_RETURN,
    METRICS,
    SCHEMA_VERSION,
    SEGMENT_BY_INDEX,
)

__all__ = ["ExportError", "export_indices", "slugify"]


class ExportError(RuntimeError):
    """Raised when a required upstream fetch or payload cannot be exported."""


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "index"


def _generated_at() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _clean_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(number) or np.isinf(number):
        return None
    return round(number, 4)


def _stats_for(df: pd.DataFrame) -> dict[str, Any]:
    return {metric: calculate_stats(df[metric], metric=metric) for metric in METRICS}


def _latest_snapshot(df: pd.DataFrame) -> tuple[pd.Timestamp, dict[str, Any]]:
    """Most recent row carrying PE/PB (fallback: most recent row overall)."""
    with_ratios = df[df["pe"].notna() & df["pb"].notna()]
    source = with_ratios if not with_ratios.empty else df
    row = source.iloc[-1]
    latest = {metric: _clean_number(row.get(metric)) for metric in METRICS}
    if latest["close"] is None:
        close_values = df.dropna(subset=["close"])
        if not close_values.empty:
            latest["close"] = _clean_number(close_values.iloc[-1]["close"])
    return row["date"], latest


def _rows_payload(df: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in df.to_dict("records"):
        rows.append(
            {
                "date": pd.Timestamp(record["date"]).strftime("%Y-%m-%d"),
                "close": _clean_number(record.get("close")),
                "pe": _clean_number(record.get("pe")),
                "pb": _clean_number(record.get("pb")),
                "div_yield": _clean_number(record.get("div_yield")),
                "roe": _clean_number(record.get("roe")),
            }
        )
    return rows


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.tmp"
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp_path, path)


def export_indices(
    client: Any,
    out_dir: str | Path,
    *,
    years: int = 10,
    indices: list[tuple[str, str]] | list[str] | None = None,
    end_date: date | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Fetch every selected index and write the JSON artifact set.

    All payloads are built in memory first; nothing is written unless every
    index yields non-empty price and PE/PB series. Files are then replaced
    atomically, with ``indices_manifest.json`` written last. Returns the
    manifest payload.
    """
    if years < 1:
        raise ValueError("--years must be at least 1")

    end = end_date or date.today()
    try:
        start = end.replace(year=end.year - years)
    except ValueError:  # 29 Feb -> 28 Feb in non-leap target years
        start = end.replace(year=end.year - years, day=end.day - 1)
    validate_date_range(start, end)
    start_str = start.strftime(DATE_FMT_API)
    end_str = end.strftime(DATE_FMT_API)
    stamp = generated_at or _generated_at()
    out_path = Path(out_dir)

    if indices is None:
        selected = list(CURATED_INDICES)
    else:
        selected = [
            (item, SEGMENT_BY_INDEX.get(item, "Custom")) if isinstance(item, str) else item
            for item in indices
        ]
    if not selected:
        raise ExportError("No indices selected for export")

    slugs: dict[str, str] = {}
    for name, _segment in selected:
        slug = slugify(name)
        if slug in slugs:
            raise ExportError(f"Slug collision for {name!r} and {slugs[slug]!r}: {slug}")
        slugs[slug] = name

    index_payloads: dict[str, dict[str, Any]] = {}
    screener_rows: list[dict[str, Any]] = []
    manifest_indices: list[dict[str, Any]] = []

    for name, segment in selected:
        slug = slugify(name)
        try:
            price_rows = client.fetch_index_data(name, start_str, end_str, GROUP_TOTAL_RETURN)
            ratio_rows = client.fetch_index_data(name, start_str, end_str, GROUP_PE_PB)
        except Exception as exc:  # fail loudly; the CLI maps this to exit 1
            raise ExportError(f"Failed to fetch {name}: {exc}") from exc
        if not price_rows:
            raise ExportError(f"No total-return rows returned for {name}")
        if not ratio_rows:
            raise ExportError(f"No PE/PB rows returned for {name}")

        df = process_index_data(price_rows, ratio_rows)
        if df.empty:
            raise ExportError(f"No usable rows after normalization for {name}")
        latest_date, latest = _latest_snapshot(df)
        if latest["pe"] is None and latest["pb"] is None:
            raise ExportError(f"No usable PE/PB values for {name}")

        stats = _stats_for(df)
        payload = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": stamp,
            "name": name,
            "segment": segment,
            "slug": slug,
            "date_range": {"from": start.isoformat(), "to": end.isoformat(), "years": years},
            "stats": stats,
            "latest": {"date": pd.Timestamp(latest_date).strftime("%Y-%m-%d"), **latest},
            "rows": _rows_payload(df),
        }
        index_payloads[slug] = payload

        screener_row = {
            "name": name,
            "slug": slug,
            "segment": segment,
            "latest_date": payload["latest"]["date"],
            "close_latest": latest["close"],
            "pe_latest": latest["pe"],
            "pe_median": stats["pe"]["median"],
            "pe_percentile": stats["pe"]["percentile"],
            "pe_zone": stats["pe"]["zone"],
            "pe_z_score": stats["pe"]["z_score"],
            "pb_latest": latest["pb"],
            "pb_median": stats["pb"]["median"],
            "pb_percentile": stats["pb"]["percentile"],
            "pb_zone": stats["pb"]["zone"],
            "pb_z_score": stats["pb"]["z_score"],
            "div_yield_latest": latest["div_yield"],
            "div_yield_median": stats["div_yield"]["median"],
            "div_yield_percentile": stats["div_yield"]["percentile"],
            "div_yield_zone": stats["div_yield"]["zone"],
            "roe_latest": latest["roe"],
            "roe_median": stats["roe"]["median"],
            "roe_percentile": stats["roe"]["percentile"],
            "roe_zone": stats["roe"]["zone"],
        }
        screener_rows.append(screener_row)
        manifest_indices.append(
            {
                "name": name,
                "slug": slug,
                "segment": segment,
                "file": f"indices/{slug}.json",
                "rows": len(payload["rows"]),
                "latest_date": payload["latest"]["date"],
                "latest": latest,
            }
        )

    screener_payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": stamp,
        "date_range": {"from": start.isoformat(), "to": end.isoformat(), "years": years},
        "indices": screener_rows,
    }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": stamp,
        "source": "https://www.niftyindices.com",
        "date_range": {"from": start.isoformat(), "to": end.isoformat(), "years": years},
        "indices": manifest_indices,
    }

    for slug, payload in index_payloads.items():
        _write_json_atomic(out_path / "indices" / f"{slug}.json", payload)
    _write_json_atomic(out_path / "screener.json", screener_payload)
    _write_json_atomic(out_path / "indices_manifest.json", manifest)
    return manifest
