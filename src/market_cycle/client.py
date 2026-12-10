"""Client for the niftyindices.com historical-data (``/BackPage/*``) API."""

from __future__ import annotations

import json
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from market_cycle.analysis import validate_date_range
from market_cycle.constants import (
    BASE_URL,
    ENDPOINT_HISTORICAL_TABLE,
    ENDPOINT_INDICES,
    ENDPOINT_PE_PB,
    ENDPOINT_SUBINDEX_TYPES,
    ENDPOINT_TOTAL_RETURN,
    GROUP_HISTORICAL,
    GROUP_PE_PB,
    GROUP_TOTAL_RETURN,
    MAPPING_URL,
)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
)


class NiftyIndicesError(RuntimeError):
    """Raised when an upstream fetch fails or returns an unusable payload."""


def _decode_json_text(response: Any) -> str:
    content = getattr(response, "content", None)
    if isinstance(content, bytes):
        return content.decode("utf-8-sig", errors="strict")
    text = getattr(response, "text", "") or ""
    return text.lstrip("\ufeff")


class NiftyIndicesClient:
    """Fetches index lists and historical series from niftyindices.com.

    All failures are loud: non-200 statuses, HTML redirect/error pages,
    non-JSON bodies, upstream error objects, and transport errors raise
    :class:`NiftyIndicesError` instead of returning empty containers.
    """

    def __init__(
        self,
        session: Any = None,
        base_url: str = BASE_URL,
        mapping_url: str = MAPPING_URL,
        timeout: float = 30,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.mapping_url = mapping_url
        self.timeout = timeout
        self._mapping_cache: dict[str, str] | None = None

        if session is None:
            session = requests.Session()
            session.headers.update(
                {
                    "User-Agent": _USER_AGENT,
                    "Referer": "https://www.niftyindices.com/reports/historical-data",
                    "Origin": "https://www.niftyindices.com",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                }
            )
            retries = Retry(
                total=3,
                backoff_factor=1,
                status_forcelist=[429, 500, 502, 503, 504],
                allowed_methods=["GET", "POST"],
            )
            adapter = HTTPAdapter(max_retries=retries)
            session.mount("https://", adapter)
            session.mount("http://", adapter)
        self.session = session

    # -- transport ---------------------------------------------------------

    def _post(
        self,
        endpoint: str,
        payload: dict[str, Any] | None = None,
        *,
        form_data: dict[str, str] | None = None,
    ) -> Any:
        """POST and return the unwrapped JSON payload (bare array or ``d``)."""
        url = f"{self.base_url}{endpoint}"
        try:
            if form_data is not None:
                response = self.session.post(
                    url,
                    data=form_data,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=self.timeout,
                )
            else:
                response = self.session.post(
                    url,
                    json=payload,
                    headers={"Content-Type": "application/json; charset=UTF-8"},
                    timeout=self.timeout,
                )
        except requests.RequestException as exc:
            raise NiftyIndicesError(f"POST {endpoint} failed: {exc}") from exc

        status = getattr(response, "status_code", 200)
        if status != 200:
            raise NiftyIndicesError(f"POST {endpoint} returned HTTP {status}")

        try:
            text = _decode_json_text(response)
        except UnicodeDecodeError as exc:
            raise NiftyIndicesError(f"POST {endpoint} returned undecodable body") from exc
        stripped = text.strip()
        if stripped.startswith("<"):
            raise NiftyIndicesError(
                f"POST {endpoint} returned non-JSON HTML (likely a redirect or error page)"
            )
        try:
            data = json.loads(stripped)
        except ValueError as exc:
            raise NiftyIndicesError(f"POST {endpoint} returned non-JSON body") from exc

        if isinstance(data, dict) and "d" in data:
            unwrapped = data["d"]
            if isinstance(unwrapped, str):
                try:
                    return json.loads(unwrapped)
                except ValueError as exc:
                    raise NiftyIndicesError(
                        f"POST {endpoint} returned a non-JSON 'd' payload"
                    ) from exc
            return unwrapped
        if isinstance(data, dict) and "error" in data:
            raise NiftyIndicesError(f"POST {endpoint} returned an error: {data['error']}")
        return data

    @staticmethod
    def _require_list(value: Any, endpoint: str) -> list[dict[str, Any]]:
        if isinstance(value, list):
            return value
        raise NiftyIndicesError(
            f"{endpoint} expected a JSON array, got {type(value).__name__}: {value!r}"
        )

    # -- mapping ------------------------------------------------------------

    def fetch_index_mapping(self) -> dict[str, str]:
        """Long index name -> trading name, fetched once per client instance."""
        if self._mapping_cache is not None:
            return dict(self._mapping_cache)
        try:
            response = self.session.get(self.mapping_url, timeout=self.timeout)
        except requests.RequestException as exc:
            raise NiftyIndicesError(f"GET index mapping failed: {exc}") from exc
        status = getattr(response, "status_code", 200)
        if status != 200:
            raise NiftyIndicesError(f"GET index mapping returned HTTP {status}")
        try:
            text = _decode_json_text(response)
            mapping_list = json.loads(text)
        except (UnicodeDecodeError, ValueError) as exc:
            raise NiftyIndicesError("GET index mapping returned non-JSON body") from exc
        if not isinstance(mapping_list, list):
            raise NiftyIndicesError("GET index mapping expected a JSON array")
        mapping = {
            str(item["Index_long_name"]).strip(): str(item["Trading_Index_Name"]).strip()
            for item in mapping_list
            if isinstance(item, dict)
            and item.get("Index_long_name")
            and item.get("Trading_Index_Name")
        }
        self._mapping_cache = mapping
        return dict(mapping)

    def resolve_trading_name(self, index_name: str) -> str:
        mapping = self.fetch_index_mapping()
        key = index_name.strip()
        if key in mapping:
            return mapping[key]
        lowered = {name.lower(): trading for name, trading in mapping.items()}
        return lowered.get(key.lower(), index_name)

    # -- list endpoints -----------------------------------------------------

    def fetch_subindex_types(self, index_group: str) -> list[dict[str, Any]]:
        result = self._post(
            ENDPOINT_SUBINDEX_TYPES,
            {"cinfo": {"indextype": "Equity", "indexgroup": index_group}},
        )
        return self._require_list(result, ENDPOINT_SUBINDEX_TYPES)

    def fetch_subindex_type_names(self, index_group: str) -> list[str]:
        return [
            str(item["indextype"])
            for item in self.fetch_subindex_types(index_group)
            if item.get("indextype")
        ]

    def fetch_indices(self, subindex_type: str, index_group: str) -> list[dict[str, Any]]:
        """Indices for a subindex type; the site sends this route form-encoded."""
        result = self._post(
            ENDPOINT_INDICES,
            form_data={"cinfo[indextype]": subindex_type, "cinfo[indexgroup]": index_group},
        )
        return self._require_list(result, ENDPOINT_INDICES)

    def fetch_index_names(self, subindex_type: str, index_group: str) -> list[str]:
        return [
            str(item["indextype"])
            for item in self.fetch_indices(subindex_type, index_group)
            if item.get("indextype")
        ]

    # -- series endpoints -----------------------------------------------------

    def fetch_index_data(
        self,
        index_name: str,
        start_date: str,
        end_date: str,
        index_group: str = GROUP_TOTAL_RETURN,
    ) -> list[dict[str, Any]]:
        """Raw rows for one index/group; name is mapped to its trading name."""
        validate_date_range(start_date, end_date)
        if index_group == GROUP_HISTORICAL:
            endpoint = ENDPOINT_HISTORICAL_TABLE
        elif index_group == GROUP_PE_PB:
            endpoint = ENDPOINT_PE_PB
        else:
            endpoint = ENDPOINT_TOTAL_RETURN

        trading_name = self.resolve_trading_name(index_name)
        cinfo = json.dumps(
            {
                "name": trading_name,
                "startDate": start_date,
                "endDate": end_date,
                "indexName": trading_name,
            }
        )
        result = self._post(endpoint, {"cinfo": cinfo})
        return self._require_list(result, endpoint)

    def fetch_total_return_index(
        self, index_name: str, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        return self.fetch_index_data(index_name, start_date, end_date, GROUP_TOTAL_RETURN)

    def fetch_pe_pb_history(
        self, index_name: str, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        return self.fetch_index_data(index_name, start_date, end_date, GROUP_PE_PB)

    def fetch_historical_table(
        self, index_name: str, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        return self.fetch_index_data(index_name, start_date, end_date, GROUP_HISTORICAL)
