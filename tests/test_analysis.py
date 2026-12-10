"""Pure-logic tests using real captured live row shapes.

Provenance: https://www.niftyindices.com/BackPage/* responses captured
2026-12-10 (NIFTY 50, see scratch audit A.3): total-return rows carry
``Date``/``TotalReturnsIndex`` descending; PE/PB rows carry
``DATE``/``pe``/``pb``/``divYield``; historical rows carry
``HistoricalDate``/``CLOSE``.
"""

import math

import pandas as pd
import pytest

from market_cycle.analysis import (
    calculate_roe,
    calculate_stats,
    normalize_data,
    parse_date,
    process_index_data,
    validate_date_range,
    valuation_zone,
)

TRI_ROWS = [
    {"Date": "31 Dec 2025", "TotalReturnsIndex": "39333.55", "NTR_Value": "34279.31"},
    {"Date": "30 Dec 2025", "TotalReturnsIndex": "39046.40", "NTR_Value": "34029.05"},
]
PEPB_ROWS = [
    {"DATE": "31 Dec 2025", "pe": "22.75", "pb": "3.55", "divYield": "1.28"},
    {"DATE": "30 Dec 2025", "pe": "22.58", "pb": "3.53", "divYield": "1.29"},
]
HISTORICAL_ROWS = [
    {"HistoricalDate": "31 Dec 2025", "OPEN": "25971.05", "CLOSE": "26129.60"},
    {"HistoricalDate": "30 Dec 2025", "OPEN": "25940.9", "CLOSE": "25938.85"},
]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("31 Dec 2025", (2025, 12, 31)),
        ("31-Dec-2025", (2025, 12, 31)),
        ("2025-12-31", (2025, 12, 31)),
        ("  01-Jan-2025  ", (2025, 1, 1)),
    ],
)
def test_parse_date_accepts_live_formats(value, expected):
    parsed = parse_date(value)
    assert parsed is not None
    assert (parsed.year, parsed.month, parsed.day) == expected


@pytest.mark.parametrize("value", ["garbage", "", None, 20251231, ["2025"]])
def test_parse_date_rejects_garbage(value):
    assert parse_date(value) is None


def test_normalize_total_return_shape_sorts_and_coerces():
    df = normalize_data(TRI_ROWS)
    assert list(df.columns) == ["date", "close"]
    assert df["close"].tolist() == [39046.40, 39333.55]
    assert df["date"].is_monotonic_increasing


def test_normalize_pepb_shape():
    df = normalize_data(PEPB_ROWS)
    assert list(df.columns) == ["date", "pe", "pb", "div_yield"]
    assert df.iloc[-1]["pe"] == pytest.approx(22.75)
    assert df.iloc[-1]["div_yield"] == pytest.approx(1.28)


def test_normalize_historical_shape_maps_close():
    df = normalize_data(HISTORICAL_ROWS)
    assert list(df.columns) == ["date", "close"]
    assert df.iloc[-1]["close"] == pytest.approx(26129.60)


def test_normalize_dedupes_dates_keeping_last():
    rows = TRI_ROWS + [{"Date": "31 Dec 2025", "TotalReturnsIndex": "1"}]
    df = normalize_data(rows)
    assert len(df) == 2
    assert df.iloc[-1]["close"] == pytest.approx(1.0)


def test_normalize_empty_and_dateless_inputs():
    assert normalize_data([]).empty
    assert normalize_data(None).empty
    assert normalize_data([{"foo": "bar"}]).empty


def test_calculate_roe_guards_non_positive_pe():
    roe = calculate_roe(pd.Series([3.55, 2.0, 2.0]), pd.Series([22.75, 0.0, -5.0]))
    assert roe.iloc[0] == pytest.approx(3.55 / 22.75 * 100)
    assert math.isnan(roe.iloc[1])
    assert math.isnan(roe.iloc[2])


def test_process_merges_on_date_and_derives_roe():
    df = process_index_data(TRI_ROWS, PEPB_ROWS)
    assert list(df.columns) == ["date", "close", "pe", "pb", "div_yield", "roe"]
    assert len(df) == 2
    assert df.iloc[-1]["roe"] == pytest.approx(3.55 / 22.75 * 100)


def test_process_never_keyerrors_on_missing_ratio_columns():
    partial = [{"DATE": "31 Dec 2025", "pe": "20.0", "divYield": "1.5"}]  # no pb
    df = process_index_data(TRI_ROWS[:1], partial)
    assert df["pb"].isna().all()
    assert df["roe"].isna().all()
    assert df.iloc[-1]["pe"] == pytest.approx(20.0)


def test_process_price_only_and_ratios_only():
    price_only = process_index_data(TRI_ROWS, [])
    assert price_only["pe"].isna().all()
    assert price_only["close"].notna().all()

    ratios_only = process_index_data([], PEPB_ROWS)
    assert ratios_only["close"].isna().all()
    assert ratios_only.iloc[-1]["pb"] == pytest.approx(3.55)
    assert ratios_only.iloc[-1]["roe"] == pytest.approx(3.55 / 22.75 * 100)


def test_process_both_empty_returns_contract_columns():
    df = process_index_data([], [])
    assert df.empty
    assert list(df.columns) == ["date", "close", "pe", "pb", "div_yield", "roe"]


def test_process_takes_union_of_dates():
    price = [{"Date": "02 Jan 2025", "TotalReturnsIndex": "100"}]
    ratios = [{"DATE": "03 Jan 2025", "pe": "10", "pb": "1", "divYield": "2"}]
    df = process_index_data(price, ratios)
    assert len(df) == 2
    assert df["close"].iloc[0] == pytest.approx(100.0)
    assert df["pe"].iloc[1] == pytest.approx(10.0)


def test_calculate_stats_empty_series():
    stats = calculate_stats(pd.Series([], dtype=float), metric="pe")
    assert stats["count"] == 0
    assert stats["latest"] is None
    assert stats["z_score"] is None
    assert stats["zone"] is None


def test_calculate_stats_single_value_has_zero_spread_not_nan():
    stats = calculate_stats(pd.Series([42.0]), metric="pe")
    assert stats["count"] == 1
    assert stats["std"] == 0.0
    assert stats["mad"] == 0.0
    assert stats["z_score"] == 0.0
    assert stats["robust_z_score"] == 0.0
    assert stats["percentile"] == pytest.approx(50.0)
    assert stats["median"] == pytest.approx(42.0)


def test_calculate_stats_constant_series():
    stats = calculate_stats(pd.Series([7.0, 7.0, 7.0]), metric="pb")
    assert stats["std"] == 0.0
    assert stats["z_score"] == 0.0
    assert stats["robust_z_score"] == 0.0


def test_calculate_stats_standard_and_robust_z_labels():
    series = pd.Series([10.0, 12.0, 14.0, 16.0, 30.0])
    stats = calculate_stats(series, metric="pe")
    assert stats["mean"] == pytest.approx(16.4)
    assert stats["median"] == pytest.approx(14.0)
    assert stats["std"] == pytest.approx(series.std(ddof=1))
    # z_score is (latest - mean) / std; robust uses median/MAD scaling.
    assert stats["z_score"] == pytest.approx((30.0 - 16.4) / series.std(ddof=1))
    assert stats["mad"] == pytest.approx(2.0)
    assert stats["robust_z_score"] == pytest.approx(0.6745 * (30.0 - 14.0) / 2.0)
    assert stats["percentile"] == pytest.approx(90.0)  # (4 below + 0.5*1 equal) / 5
    assert stats["zone"] == "Overvalued"


def test_calculate_stats_percentile_midrank_with_ties():
    stats = calculate_stats(pd.Series([1.0, 2.0, 2.0, 2.0]), metric="div_yield")
    # latest=2: 1 below + 0.5*3 equal -> 62.5th percentile.
    assert stats["percentile"] == pytest.approx(62.5)
    assert stats["zone"] == "Average"


@pytest.mark.parametrize(
    ("metric", "percentile", "zone"),
    [
        ("pe", 10.0, "Undervalued"),
        ("pe", 50.0, "Fairly valued"),
        ("pb", 90.0, "Overvalued"),
        ("div_yield", 90.0, "High"),
        ("div_yield", 10.0, "Low"),
        ("roe", 50.0, "Average"),
        ("close", 50.0, None),
        ("pe", None, None),
    ],
)
def test_valuation_zone_bands(metric, percentile, zone):
    assert valuation_zone(metric, percentile) == zone


def test_validate_date_range():
    validate_date_range("01-Jan-2025", "31-Dec-2025")
    validate_date_range("31 Dec 2025", "31 Dec 2025")
    with pytest.raises(ValueError, match="must be on or before"):
        validate_date_range("01-Jan-2026", "31-Dec-2025")
    with pytest.raises(ValueError, match="Unparseable"):
        validate_date_range("nope", "31-Dec-2025")
