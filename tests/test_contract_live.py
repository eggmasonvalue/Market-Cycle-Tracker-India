"""Live upstream contract probes for the successor ``/BackPage/*`` API.

Opt-in only (``pytest -m api``); deselected by default via addopts. These
tests fail loudly on any transport, status, shape, or emptiness problem --
they never skip.
"""

from datetime import date, timedelta

import pytest

from market_cycle.analysis import normalize_data, process_index_data
from market_cycle.client import NiftyIndicesClient
from market_cycle.constants import (
    GROUP_HISTORICAL,
    GROUP_PE_PB,
    GROUP_TOTAL_RETURN,
)

pytestmark = pytest.mark.api


@pytest.fixture(scope="module")
def client():
    return NiftyIndicesClient()


def _recent_window():
    end = date.today()
    start = end - timedelta(days=370)
    fmt = "%d-%b-%Y"
    return start.strftime(fmt), end.strftime(fmt)


def test_live_mapping_resolves_nifty_50(client):
    mapping = client.fetch_index_mapping()
    assert mapping, "index mapping returned empty"
    assert client.resolve_trading_name("Nifty 50")
    assert client.resolve_trading_name("nifty 50")


def test_live_subindex_types_and_indices(client):
    subindex_names = client.fetch_subindex_type_names(GROUP_TOTAL_RETURN)
    assert "Broad Market Indices" in subindex_names
    assert "Sectoral Indices" in subindex_names

    index_names = client.fetch_index_names("Broad Market Indices", GROUP_TOTAL_RETURN)
    assert "NIFTY 50" in index_names


def test_live_nifty_50_series_shapes_and_normalization(client):
    start_str, end_str = _recent_window()

    tri_rows = client.fetch_index_data("NIFTY 50", start_str, end_str, GROUP_TOTAL_RETURN)
    assert tri_rows, "total-return series returned no rows"
    assert {"Date", "TotalReturnsIndex"} <= set(tri_rows[0])

    pe_rows = client.fetch_index_data("NIFTY 50", start_str, end_str, GROUP_PE_PB)
    assert pe_rows, "PE/PB series returned no rows"
    assert {"DATE", "pe", "pb", "divYield"} <= set(pe_rows[0])

    df_tri = normalize_data(tri_rows)
    assert {"date", "close"} <= set(df_tri.columns)
    assert not df_tri.empty

    df = process_index_data(tri_rows, pe_rows)
    assert list(df.columns) == ["date", "close", "pe", "pb", "div_yield", "roe"]
    assert not df.empty
    assert df["pe"].notna().any()
    assert df["roe"].notna().any()


def test_live_historical_table_shape(client):
    start_str, end_str = _recent_window()
    rows = client.fetch_index_data("NIFTY 50", start_str, end_str, GROUP_HISTORICAL)
    assert rows, "historical table returned no rows"
    assert {"HistoricalDate", "CLOSE"} <= set(rows[0])
    df = normalize_data(rows)
    assert {"date", "close"} <= set(df.columns)
    assert not df.empty
