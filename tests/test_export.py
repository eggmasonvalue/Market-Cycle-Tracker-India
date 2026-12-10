"""Export artifact schema and CLI behaviour tests (stub client, offline)."""

import json
from datetime import date

import pytest

from market_cycle import cli
from market_cycle.client import NiftyIndicesError
from market_cycle.constants import GROUP_TOTAL_RETURN, SCHEMA_VERSION
from market_cycle.export import ExportError, export_indices, slugify

TRI_ROWS = [
    {"Date": "31 Dec 2025", "TotalReturnsIndex": "300.0"},
    {"Date": "30 Dec 2025", "TotalReturnsIndex": "200.0"},
    {"Date": "29 Dec 2025", "TotalReturnsIndex": "100.0"},
]
PEPB_ROWS = [
    {"DATE": "31 Dec 2025", "pe": "30.0", "pb": "3.0", "divYield": "1.0"},
    {"DATE": "30 Dec 2025", "pe": "20.0", "pb": "2.0", "divYield": "1.5"},
    {"DATE": "29 Dec 2025", "pe": "10.0", "pb": "1.0", "divYield": "2.0"},
]


class StubClient:
    def __init__(self, fail_for=None, empty_ratios_for=None):
        self.fail_for = fail_for
        self.empty_ratios_for = empty_ratios_for
        self.calls = []

    def fetch_index_data(self, index_name, start_date, end_date, index_group):
        self.calls.append((index_name, start_date, end_date, index_group))
        if index_name == self.fail_for:
            raise NiftyIndicesError("upstream down")
        if index_group == GROUP_TOTAL_RETURN:
            return list(TRI_ROWS)
        if index_name == self.empty_ratios_for:
            return []
        return list(PEPB_ROWS)


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("NIFTY 50", "nifty-50"),
        ("NIFTY OIL & GAS", "nifty-oil-gas"),
        ("NIFTY MIDSMALLCAP400 50:50", "nift-midsmallcap400-50-50".replace("nift", "nifty")),
        ("", "index"),
    ],
)
def test_slugify(name, slug):
    assert slugify(name) == slug


def test_export_writes_versioned_artifact_set(tmp_path):
    out = tmp_path / "data"
    manifest = export_indices(
        StubClient(),
        out,
        years=1,
        indices=[("NIFTY 50", "Broad Market Indices")],
        end_date=date(2025, 12, 31),
        generated_at="2026-01-01T00:00:00Z",
    )

    assert manifest["schema_version"] == SCHEMA_VERSION
    assert manifest["generated_at"] == "2026-01-01T00:00:00Z"
    assert manifest["date_range"] == {"from": "2024-12-31", "to": "2025-12-31", "years": 1}
    assert (out / "indices_manifest.json").exists()
    assert (out / "screener.json").exists()
    detail_path = out / "indices" / "nifty-50.json"
    assert detail_path.exists()

    detail = json.loads(detail_path.read_text())
    assert detail["schema_version"] == SCHEMA_VERSION
    assert detail["name"] == "NIFTY 50"
    assert detail["segment"] == "Broad Market Indices"
    assert [row["date"] for row in detail["rows"]] == ["2025-12-29", "2025-12-30", "2025-12-31"]
    assert detail["rows"][-1]["close"] == pytest.approx(300.0)
    assert detail["rows"][-1]["roe"] == pytest.approx(10.0)  # PB/PE*100 = 3/30*100
    assert detail["latest"]["date"] == "2025-12-31"
    assert detail["latest"]["pe"] == pytest.approx(30.0)
    assert detail["stats"]["pe"]["count"] == 3
    assert detail["stats"]["pe"]["zone"] in {"Undervalued", "Fairly valued", "Overvalued"}

    screener = json.loads((out / "screener.json").read_text())
    assert screener["schema_version"] == SCHEMA_VERSION
    (row,) = screener["indices"]
    assert row["slug"] == "nifty-50"
    assert row["pe_latest"] == pytest.approx(30.0)
    assert row["roe_latest"] == pytest.approx(10.0)
    assert row["pe_zone"] == detail["stats"]["pe"]["zone"]

    (manifest_index,) = manifest["indices"]
    assert manifest_index["file"] == "indices/nifty-50.json"
    assert manifest_index["rows"] == 3


def test_export_failure_writes_no_manifest(tmp_path):
    out = tmp_path / "data"
    with pytest.raises(ExportError, match="upstream down"):
        export_indices(
            StubClient(fail_for="NIFTY 50"),
            out,
            years=1,
            indices=[("NIFTY 50", "Broad Market Indices")],
            end_date=date(2025, 12, 31),
        )
    assert not (out / "indices_manifest.json").exists()


def test_export_empty_ratios_fails_loudly(tmp_path):
    out = tmp_path / "data"
    with pytest.raises(ExportError, match="No PE/PB rows"):
        export_indices(
            StubClient(empty_ratios_for="NIFTY 50"),
            out,
            years=1,
            indices=["NIFTY 50"],
            end_date=date(2025, 12, 31),
        )
    assert not (out / "indices_manifest.json").exists()


def test_export_rejects_bad_years(tmp_path):
    with pytest.raises(ValueError, match="at least 1"):
        export_indices(StubClient(), tmp_path, years=0, indices=["NIFTY 50"])


def test_cli_export_success_and_indices_flag(tmp_path, monkeypatch):
    seen = {}

    class RecordingClient(StubClient):
        def fetch_index_data(self, index_name, start_date, end_date, index_group):
            seen.setdefault("names", set()).add(index_name)
            return super().fetch_index_data(index_name, start_date, end_date, index_group)

    monkeypatch.setattr(cli, "NiftyIndicesClient", lambda: RecordingClient())
    out = tmp_path / "data"
    rc = cli.main(["export", "--out", str(out), "--indices", "NIFTY 50,NIFTY BANK", "--years", "1"])
    assert rc == 0
    assert seen["names"] == {"NIFTY 50", "NIFTY BANK"}
    assert (out / "indices_manifest.json").exists()


def test_cli_export_failure_returns_1_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "NiftyIndicesClient", lambda: StubClient(fail_for="NIFTY 50"))
    out = tmp_path / "data"
    rc = cli.main(["export", "--out", str(out), "--indices", "NIFTY 50"])
    assert rc == 1
    assert "error:" in capsys.readouterr().err
    assert not (out / "indices_manifest.json").exists()


def test_cli_rejects_zero_years(tmp_path):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["export", "--out", str(tmp_path), "--years", "0"])
    assert excinfo.value.code == 2
