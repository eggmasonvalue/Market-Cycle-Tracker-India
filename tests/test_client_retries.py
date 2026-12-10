"""Behavioural client tests over a fake transport (no network).

Payloads mirror the live successor ``/BackPage/*`` API captured 2026-12-10
from https://www.niftyindices.com/reports/historical-data (bare JSON arrays,
BOM-prefixed mapping at liveindexsa.niftyindices.com).
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from market_cycle.client import NiftyIndicesClient, NiftyIndicesError

MAPPING_ROWS = [
    {"Index_long_name": "Nifty 50", "Trading_Index_Name": "NIFTY 50"},
    {"Index_long_name": "Nifty Bank", "Trading_Index_Name": "Nifty Bank"},
]


class FakeResponse:
    def __init__(self, body, status_code=200):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.content = body
        self.status_code = status_code
        self.url = "https://www.niftyindices.com/BackPage/test"

    @property
    def text(self):
        return self.content.decode("utf-8-sig")


class FakeSession:
    """Records posts/gets and replays queued responses (or raises)."""

    def __init__(self, post_responses=None, get_responses=None):
        self.post_responses = list(post_responses or [])
        self.get_responses = list(get_responses or [])
        self.posts = []
        self.gets = []

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.posts.append(
            {"url": url, "json": json, "data": data, "headers": headers, "timeout": timeout}
        )
        item = self.post_responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def get(self, url, timeout=None):
        self.gets.append({"url": url, "timeout": timeout})
        item = self.get_responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def mapping_response():
    body = b"\xef\xbb\xbf" + json.dumps(MAPPING_ROWS).encode("utf-8")
    return FakeResponse(body)


def make_client(post_responses, get_responses=None):
    session = FakeSession(post_responses, get_responses or [mapping_response()])
    return NiftyIndicesClient(session=session), session


def test_bare_list_response_is_parsed():
    client, _session = make_client([FakeResponse([{"indextype": "Broad Market Indices"}])])
    assert client._post("/BackPage/test", {"cinfo": {}}) == [{"indextype": "Broad Market Indices"}]


def test_d_wrapped_string_and_list_are_unwrapped():
    client, _session = make_client(
        [
            FakeResponse({"d": json.dumps([{"indextype": "Sectoral Indices"}])}),
            FakeResponse({"d": [{"indextype": "Strategy Indices"}]}),
        ]
    )
    assert client.fetch_subindex_types("Total returns Index Values") == [
        {"indextype": "Sectoral Indices"}
    ]
    assert client.fetch_subindex_types("Total returns Index Values") == [
        {"indextype": "Strategy Indices"}
    ]


def test_html_redirect_body_raises_typed_error():
    html = "<!DOCTYPE html><html><head><title>Error</title></head></html>"
    client, _session = make_client([FakeResponse(html)])
    with pytest.raises(NiftyIndicesError, match="HTML"):
        client._post("/BackPage/getTotalReturnIndexString", {"cinfo": "{}"})


def test_non_json_body_raises_typed_error():
    client, _session = make_client([FakeResponse("not json at all")])
    with pytest.raises(NiftyIndicesError, match="non-JSON"):
        client._post("/BackPage/test", {})


def test_non_200_status_raises_typed_error():
    client, _session = make_client([FakeResponse("busy", status_code=503)])
    with pytest.raises(NiftyIndicesError, match="HTTP 503"):
        client._post("/BackPage/test", {})


def test_transport_error_raises_typed_error():
    client, _session = make_client([requests.ConnectionError("boom")])
    with pytest.raises(NiftyIndicesError, match="failed"):
        client._post("/BackPage/test", {})


def test_error_dict_raises_typed_error():
    client, _session = make_client([FakeResponse({"error": "upstream exploded"})])
    with pytest.raises(NiftyIndicesError, match="upstream exploded"):
        client._post("/BackPage/test", {})


def test_mapping_bom_decode_and_per_instance_cache():
    client, session = make_client([], get_responses=[mapping_response()])
    first = client.fetch_index_mapping()
    second = client.fetch_index_mapping()
    assert first == {"Nifty 50": "NIFTY 50", "Nifty Bank": "Nifty Bank"}
    assert second == first
    assert len(session.gets) == 1
    assert session.gets[0]["url"].startswith("https://liveindexsa.niftyindices.com/")
    # Case-insensitive resolution reuses the cache (still one GET).
    assert client.resolve_trading_name("nifty 50") == "NIFTY 50"
    assert client.resolve_trading_name("NIFTY BANK") == "Nifty Bank"
    assert len(session.gets) == 1


def test_mapping_failure_raises_and_is_not_cached():
    client, session = make_client(
        [], get_responses=[FakeResponse("oops", status_code=500), mapping_response()]
    )
    with pytest.raises(NiftyIndicesError, match="HTTP 500"):
        client.fetch_index_mapping()
    assert client.fetch_index_mapping()["Nifty 50"] == "NIFTY 50"
    assert len(session.gets) == 2


def test_indices_route_uses_form_encoded_payload():
    rows = [{"indextype": "NIFTY 50"}, {"indextype": "NIFTY 100"}]
    client, session = make_client([FakeResponse(rows)])
    assert client.fetch_indices("Broad Market Indices", "Total returns Index Values") == rows
    (call,) = session.posts
    assert call["url"].endswith("/BackPage/gethistoricaltypeindexdata")
    assert call["json"] is None
    assert call["data"] == {
        "cinfo[indextype]": "Broad Market Indices",
        "cinfo[indexgroup]": "Total returns Index Values",
    }
    assert call["headers"]["Content-Type"] == "application/x-www-form-urlencoded"


def test_series_payloads_map_name_and_pick_endpoint_per_group():
    client, session = make_client(
        [FakeResponse([]), FakeResponse([]), FakeResponse([])],
        get_responses=[mapping_response()],
    )
    client.fetch_index_data("Nifty 50", "01-Jan-2025", "31-Dec-2025", "Total returns Index Values")
    client.fetch_index_data("Nifty 50", "01-Jan-2025", "31-Dec-2025", "P/E, P/B & Div.Yield values")
    client.fetch_index_data("Nifty 50", "01-Jan-2025", "31-Dec-2025", "Historical Index Data")

    endpoints = [call["url"].split("/")[-1] for call in session.posts]
    assert endpoints == [
        "getTotalReturnIndexString",
        "getpepbHistoricaldataDBtoString",
        "getHistoricaldatatabletoString",
    ]
    for call in session.posts:
        cinfo = json.loads(call["json"]["cinfo"])
        assert cinfo == {
            "name": "NIFTY 50",
            "startDate": "01-Jan-2025",
            "endDate": "31-Dec-2025",
            "indexName": "NIFTY 50",
        }
    assert len(session.gets) == 1  # mapping fetched once across all series calls


def test_fetch_index_data_rejects_reversed_dates():
    client, session = make_client([FakeResponse([])])
    with pytest.raises(ValueError, match="must be on or before"):
        client.fetch_index_data("Nifty 50", "31-Dec-2025", "01-Jan-2025")
    assert session.posts == []


def test_default_client_mounts_retry_adapter():
    client = NiftyIndicesClient()
    for scheme in ("https://", "http://"):
        adapter = client.session.adapters[scheme]
        assert adapter.max_retries.total == 3
        assert adapter.max_retries.backoff_factor == 1
        assert set(adapter.max_retries.status_forcelist) == {429, 500, 502, 503, 504}
        assert set(adapter.max_retries.allowed_methods) == {"GET", "POST"}


def test_retry_on_503_is_actually_attempted_against_local_server():
    """Real urllib3 retry loop: 503, 503, then 200 => 3 attempts observed."""
    attempts = {"count": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - stdlib handler naming
            attempts["count"] += 1
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            if attempts["count"] < 3:
                body = b"busy"
                self.send_response(503)
            else:
                body = json.dumps([{"Date": "31 Dec 2025", "TotalReturnsIndex": "100"}]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = NiftyIndicesClient(base_url=f"http://127.0.0.1:{server.server_port}")
        result = client._post("/BackPage/getTotalReturnIndexString", {"cinfo": "{}"})
    finally:
        server.shutdown()
        server.server_close()
    assert result == [{"Date": "31 Dec 2025", "TotalReturnsIndex": "100"}]
    assert attempts["count"] == 3
