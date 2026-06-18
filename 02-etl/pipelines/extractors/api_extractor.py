"""REST API extractor.

HTTP client with retry backoff, pagination support, and optional auth.
"""

from __future__ import annotations

import time
from typing import Any, Iterator, Optional
from urllib.parse import urlencode, urljoin

import polars as pl
import requests

from pipelines.extractors.base import Extractor, ExtractionError
from pipelines.utils import get_logger, with_retry


class APIExtractor(Extractor):
    """Extract data from a paginated REST API endpoint.

    Handles:
      - Offset/limit pagination (``?offset=N&limit=M``).
      - Bearer / Basic / API-key auth.
      - Retry with exponential backoff for 5xx and 429 responses.
      - Rate-limit awareness (configurable requests/second).
    """

    def __init__(
        self,
        base_url: str,
        endpoint: str,
        params: Optional[dict[str, Any]] = None,
        batch_size: int = 1000,
        timeout: int = 30,
        auth_type: str = "none",
        auth_credentials: Optional[dict[str, str]] = None,
        requests_per_second: int = 10,
        extract_name: str = "api",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._endpoint = endpoint.lstrip("/")
        self._params = params or {}
        self._batch_size = batch_size
        self._timeout = timeout
        self._auth_type = auth_type
        self._auth_credentials = auth_credentials or {}
        self._requests_per_second = requests_per_second
        self._extract_name = extract_name
        self._session: requests.Session | None = None
        self._record_count: int = 0
        self._last_request_time: float = 0.0
        self.logger = get_logger("api_extractor")

    @property
    def source_name(self) -> str:
        return self._extract_name

    def _get_session(self) -> requests.Session:
        """Create or return a cached requests Session with auth configured."""
        if self._session is not None:
            return self._session

        session = requests.Session()
        session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "EnterpriseETLPipeline/1.0",
            }
        )

        if self._auth_type == "bearer":
            token = self._auth_credentials.get("token", "")
            session.headers["Authorization"] = f"Bearer {token}"
        elif self._auth_type == "basic":
            session.auth = (
                self._auth_credentials.get("username", ""),
                self._auth_credentials.get("password", ""),
            )
        elif self._auth_type == "api_key":
            key = self._auth_credentials.get("token", "")
            session.headers["X-API-Key"] = key

        self._session = session
        return session

    def _rate_limit(self) -> None:
        """Ensure we don't exceed the configured requests/second."""
        if self._requests_per_second <= 0:
            return
        min_interval = 1.0 / self._requests_per_second
        elapsed = time.time() - self._last_request_time
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_request_time = time.time()

    def _fetch_page(self, offset: int) -> requests.Response:
        """Fetch a single page from the API."""
        session = self._get_session()
        url = urljoin(self._base_url + "/", self._endpoint)
        request_params = dict(self._params)
        request_params["offset"] = offset
        request_params["limit"] = self._batch_size

        self._rate_limit()
        response = session.get(
            url,
            params=request_params,
            timeout=self._timeout,
        )

        if response.status_code == 429:
            # Rate limited — let the retry mechanism handle it
            response.raise_for_status()
        elif response.status_code >= 500:
            response.raise_for_status()
        elif response.status_code == 401:
            raise ExtractionError(
                self.source_name,
                f"Authentication failed (HTTP 401) for {url}",
            )
        elif response.status_code == 404:
            raise ExtractionError(
                self.source_name,
                f"Endpoint not found (HTTP 404) for {url}",
            )
        elif not response.ok:
            raise ExtractionError(
                self.source_name,
                f"HTTP {response.status_code} from {url}: {response.text[:200]}",
            )

        return response

    def _parse_response(self, response: requests.Response) -> list[dict[str, Any]]:
        """Parse JSON response, handling both top-level arrays and ``{data: [...]}`` wrappers."""
        try:
            data = response.json()
        except ValueError as exc:
            raise ExtractionError(
                self.source_name,
                f"Non-JSON response: {response.text[:200]}",
                original=exc,
            ) from exc

        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            # Try common pagination wrappers
            for key in ("data", "results", "items", "records"):
                if key in data and isinstance(data[key], list):
                    return data[key]
            # If there's a "pagination" key, the data might still be there
            if "pagination" in data and "data" in data:
                return data["data"]
            # Fallback: return the dict as a single record
            return [data]
        return []

    def _has_more(self, response: requests.Response, offset: int) -> bool:
        """Determine if there are more pages."""
        try:
            data = response.json()
        except ValueError:
            return False

        if isinstance(data, list):
            return len(data) == self._batch_size

        if isinstance(data, dict) and "pagination" in data:
            pag = data["pagination"]
            total = pag.get("total", 0)
            returned = pag.get("returned", len(data.get("data", [])))
            has_more = pag.get("has_more", (offset + self._batch_size) < total)
            return bool(has_more)

        # If no pagination metadata, check if returned fewer than batch_size
        returned = self._parse_response(response)
        return len(returned) >= self._batch_size

    def extract(self) -> Iterator[pl.DataFrame]:
        """Fetch all pages from the API and yield batches as DataFrames."""
        self._record_count = 0
        offset = 0
        page = 0

        while True:
            page += 1
            try:
                response: requests.Response = with_retry(
                    self._fetch_page,
                    offset=offset,
                    max_attempts=3,
                    base_delay=1.0,
                    max_delay=30.0,
                    retryable_exceptions=(requests.ConnectionError, requests.Timeout, requests.HTTPError),
                )
            except Exception as exc:
                raise ExtractionError(
                    self.source_name,
                    f"Failed to fetch page {page} at offset {offset}: {exc}",
                    original=exc,
                ) from exc

            records = self._parse_response(response)
            self.logger.info(
                "[%s] Page %d: offset=%d, returned=%d records",
                self.source_name,
                page,
                offset,
                len(records),
            )

            if not records:
                break

            try:
                batch = pl.DataFrame(records, infer_schema_length=len(records))
            except Exception as exc:
                self.logger.error(
                    "[%s] Failed to convert page %d to DataFrame: %s",
                    self.source_name,
                    page,
                    exc,
                )
                # Attempt manual construction
                if records:
                    all_keys = sorted({k for r in records for k in r})
                    series_list = []
                    for key in all_keys:
                        values = [r.get(key) for r in records]
                        series_list.append(pl.Series(key, values))
                    batch = pl.DataFrame(series_list) if series_list else pl.DataFrame()
                else:
                    break

            self._record_count += batch.height
            yield batch

            if not self._has_more(response, offset):
                break

            offset += self._batch_size

        self.logger.info(
            "[%s] Extraction complete: fetched %d total records across %d pages",
            self.source_name,
            self._record_count,
            page,
        )
