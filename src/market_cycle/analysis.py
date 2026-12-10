"""Pure analytics for Nifty index price and valuation-ratio series."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from market_cycle.constants import METRICS

_DATE_FORMATS = ("%d %b %Y", "%d-%b-%Y", "%Y-%m-%d")

_DATE_COLUMNS = ("Date", "DATE", "HistoricalDate", "date")
_CLOSE_COLUMNS = ("TotalReturnsIndex", "EOD_CLOSE_INDEX_VAL", "CLOSE", "close")
_RATIO_SOURCE_COLUMNS = (
    ("pe", ("pe", "PE")),
    ("pb", ("pb", "PB")),
    ("div_yield", ("divYield", "DivYield", "div_yield", "DIV_YIELD")),
)

EMPTY_COLUMNS = ["date", *METRICS]


def parse_date(value: Any) -> datetime | None:
    """Parse a date string in any live upstream format; ``None`` when invalid."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    if not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def validate_date_range(from_date: Any, to_date: Any) -> None:
    """Raise ``ValueError`` unless ``from_date <= to_date``."""
    start_dt = parse_date(from_date)
    end_dt = parse_date(to_date)
    if start_dt is None or end_dt is None:
        raise ValueError(f"Unparseable date range: {from_date!r} .. {to_date!r}")
    if start_dt.date() > end_dt.date():
        raise ValueError(f"from_date ({from_date}) must be on or before to_date ({to_date})")


def normalize_data(data: list[dict[str, Any]] | None) -> pd.DataFrame:
    """Normalize raw upstream rows into date-sorted typed columns.

    Handles the total-return shape (``Date``/``TotalReturnsIndex``), the PE/PB
    shape (``DATE``/``pe``/``pb``/``divYield``), and the historical-table shape
    (``HistoricalDate``/``CLOSE``). Only columns actually present upstream are
    emitted, in addition to ``date``. Duplicate dates keep the last row.
    """
    if not data:
        return pd.DataFrame(columns=["date"])

    df = pd.DataFrame(data)

    date_col = next((col for col in _DATE_COLUMNS if col in df.columns), None)
    if date_col is None:
        return pd.DataFrame(columns=["date"])
    df["date"] = pd.to_datetime(df[date_col].map(parse_date), errors="coerce")

    out = pd.DataFrame({"date": df["date"]})
    close_col = next((col for col in _CLOSE_COLUMNS if col in df.columns), None)
    if close_col is not None:
        out["close"] = pd.to_numeric(df[close_col], errors="coerce")
    for target, sources in _RATIO_SOURCE_COLUMNS:
        source_col = next((col for col in sources if col in df.columns), None)
        if source_col is not None:
            out[target] = pd.to_numeric(df[source_col], errors="coerce")

    out = out.dropna(subset=["date"])
    out = out.sort_values("date").drop_duplicates(subset=["date"], keep="last")
    return out.reset_index(drop=True)


def calculate_roe(pb_series: pd.Series, pe_series: pd.Series) -> pd.Series:
    """ROE = PB / PE * 100, with non-positive PE mapped to NaN (undefined)."""
    pe_safe = pd.to_numeric(pe_series, errors="coerce").where(lambda s: s > 0)
    return (pd.to_numeric(pb_series, errors="coerce") / pe_safe) * 100


def process_index_data(
    price_data: list[dict[str, Any]] | None,
    ratios_data: list[dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """Merge price and ratio rows on date (union of dates).

    The result always carries ``date, close, pe, pb, div_yield, roe`` columns;
    series absent upstream become all-NaN columns instead of raising KeyError.
    """
    df_price = normalize_data(price_data)
    df_ratios = normalize_data(ratios_data)

    if df_price.empty and df_ratios.empty:
        return pd.DataFrame(columns=EMPTY_COLUMNS)

    merged = pd.merge(df_price, df_ratios, on="date", how="outer", suffixes=("", "_r"))
    # If both frames carried "close", the ratios-side copy is dropped.
    merged = merged.drop(columns=[col for col in merged.columns if col.endswith("_r")])
    merged = merged.sort_values("date").reset_index(drop=True)

    for col in METRICS:
        if col not in merged.columns:
            merged[col] = np.nan

    merged["roe"] = calculate_roe(merged["pb"], merged["pe"])
    return merged[EMPTY_COLUMNS]


def _clean_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(number) or np.isinf(number) else number


def valuation_zone(metric: str, percentile: float | None) -> str | None:
    """Percentile band label for a metric's latest value.

    PE/PB zones read as valuation (Undervalued/Fairly valued/Overvalued);
    dividend yield and ROE bands are neutral percentile labels
    (Low/Average/High) because a high percentile is favourable for them.
    """
    if percentile is None:
        return None
    if metric in ("pe", "pb"):
        if percentile < 20:
            return "Undervalued"
        if percentile > 80:
            return "Overvalued"
        return "Fairly valued"
    if metric in ("div_yield", "roe"):
        if percentile < 20:
            return "Low"
        if percentile > 80:
            return "High"
        return "Average"
    return None


def calculate_stats(series: pd.Series, metric: str | None = None) -> dict[str, Any]:
    """Descriptive stats for a (chronologically ordered) series.

    ``z_score`` is the standard score ``(latest - mean) / std``;
    ``robust_z_score`` is ``0.6745 * (latest - median) / MAD`` where MAD is the
    median absolute deviation from the median. For ``n < 2`` spreads are 0.0
    and both z-scores are 0.0. ``percentile`` uses the mid-rank of the latest
    value: ``100 * (count_below + 0.5 * count_equal) / n``.
    """
    clean = (
        pd.to_numeric(series, errors="coerce").dropna()
        if series is not None
        else pd.Series(dtype=float)
    )
    count = int(len(clean))
    if count == 0:
        return {
            "count": 0,
            "min": None,
            "max": None,
            "mean": None,
            "median": None,
            "std": None,
            "mad": None,
            "latest": None,
            "percentile": None,
            "z_score": None,
            "robust_z_score": None,
            "zone": None,
        }

    latest = float(clean.iloc[-1])
    mean = float(clean.mean())
    median = float(clean.median())
    mad = float((clean - median).abs().median())
    std = float(clean.std(ddof=1)) if count >= 2 else 0.0
    if np.isnan(std):
        std = 0.0

    z_score = (latest - mean) / std if std > 0 else 0.0
    robust_z = 0.6745 * (latest - median) / mad if mad > 0 else 0.0

    below = int((clean < latest).sum())
    equal = int((clean == latest).sum())
    percentile = 100.0 * (below + 0.5 * equal) / count

    stats: dict[str, Any] = {
        "count": count,
        "min": _clean_float(clean.min()),
        "max": _clean_float(clean.max()),
        "mean": _clean_float(mean),
        "median": _clean_float(median),
        "std": _clean_float(std),
        "mad": _clean_float(mad),
        "latest": _clean_float(latest),
        "percentile": _clean_float(percentile),
        "z_score": _clean_float(z_score),
        "robust_z_score": _clean_float(robust_z),
    }
    if metric is not None:
        stats["zone"] = valuation_zone(metric, stats["percentile"])
    return stats
