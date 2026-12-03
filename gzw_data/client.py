"""Small, dependency-free client built on the standard library."""

from __future__ import annotations

import http.client
import json
import random
import threading
import time
import urllib.parse
from collections import OrderedDict
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence

from ._transport import Headers, KeepAliveTransport, OpenerTransport
from ._version import __version__
from .types import DatasetLike, Record

DEFAULT_BASE_URL = "https://gzw-data.dev/api/v1"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GzwApiError(Exception):
    """Raised when the API returns an error or cannot be reached."""

    def __init__(
        self, message: str, *, status: int = 0, code: str = "UNKNOWN", url: str = "", retry_after: Optional[float] = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.url = url
        self.retry_after = retry_after  # seconds, from the Retry-After header when present


class _CacheEntry:
    __slots__ = ("body", "etag", "expires")

    def __init__(self, body: bytes, etag: Optional[str], expires: float) -> None:
        self.body = body
        self.etag = etag
        self.expires = expires


class GzwDataClient:
    """Read-only client. No API key is needed.

    >>> client = GzwDataClient()
    >>> client.get("weapons", "ak-12")["name"]
    'AK-12'

    Connections are reused (HTTP keep-alive, one per thread). Use the client as a context
    manager, or call :meth:`close`, to release them. ``cache_ttl`` (seconds, off by default)
    keeps responses in a small in-memory cache and revalidates stale ones with ``ETag``.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        timeout: float = 10.0,
        retries: int = 2,
        user_agent: str = f"gzw-data-python/{__version__}",
        max_retry_wait: float = 65.0,
        cache_ttl: float = 0.0,
        cache_size: int = 256,
        opener: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.user_agent = user_agent
        self.max_retry_wait = max_retry_wait
        self.cache_ttl = cache_ttl
        self.cache_size = cache_size
        self._transport: Any = OpenerTransport(opener) if opener else KeepAliveTransport()
        self._cache: "OrderedDict[str, _CacheEntry]" = OrderedDict()
        self._cache_lock = threading.Lock()

    def __enter__(self) -> "GzwDataClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the pooled connections. The client stays usable and reconnects on demand."""
        self._transport.close()

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()

    # -- low level ---------------------------------------------------------

    def request(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """GET a path and return the full JSON envelope."""
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
        url = f"{self.base_url}/{path.lstrip('/')}" + (f"?{query}" if query else "")
        cached = self._cache_get(url)
        if cached is not None and cached.expires > time.monotonic():
            return self._parse(cached.body, 200, url)
        headers: Headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": self.user_agent,
            "X-Client": "gzw-data-python",
        }
        if cached is not None and cached.etag:
            headers["If-None-Match"] = cached.etag
        last: Optional[GzwApiError] = None
        for attempt in range(self.retries + 1):
            try:
                status, reply_headers, body = self._transport(url, headers, self.timeout)
            except (OSError, http.client.HTTPException) as exc:
                last = GzwApiError(f"Request failed: {exc}", code="NETWORK_ERROR", url=url)
            else:
                if status == 304 and cached is not None:
                    self._cache_put(url, cached.body, cached.etag)
                    return self._parse(cached.body, 200, url)
                if 200 <= status < 300:
                    payload = self._parse(body, status, url)
                    self._cache_put(url, body, reply_headers.get("etag"))
                    return payload
                last = self._from_error(status, reply_headers, body, url)
                if status not in RETRYABLE_STATUS:
                    raise last
            if attempt < self.retries:
                time.sleep(min(self._retry_delay(last, attempt), self.max_retry_wait))
        assert last is not None
        raise last

    @staticmethod
    def _retry_delay(error: GzwApiError, attempt: int) -> float:
        if error.retry_after is not None:
            return error.retry_after
        # Exponential backoff with jitter so concurrent clients do not retry in lockstep.
        return min(0.4 * 2.0**attempt, 4.0) * (0.5 + random.random() / 2)

    @staticmethod
    def _parse(body: bytes, status: int, url: str) -> Dict[str, Any]:
        try:
            payload = json.loads(body.decode("utf-8"))
        except ValueError as exc:  # JSONDecodeError and UnicodeDecodeError
            raise GzwApiError(f"Response is not valid JSON: {exc}", status=status, code="INVALID_RESPONSE", url=url) from None
        if not isinstance(payload, dict):
            raise GzwApiError("Response is not a JSON object", status=status, code="INVALID_RESPONSE", url=url)
        return payload

    @staticmethod
    def _from_error(status: int, headers: Headers, body: bytes, url: str) -> GzwApiError:
        code, message = "HTTP_ERROR", f"HTTP {status}"
        retry_after: Optional[float] = None
        try:
            retry_after = float(headers["retry-after"]) if headers.get("retry-after") else None
        except ValueError:
            pass
        try:
            error = json.loads(body.decode("utf-8")).get("error", {})
            code = error.get("code", code)
            message = error.get("message", message)
        except (ValueError, AttributeError):
            pass
        return GzwApiError(message, status=status, code=code, url=url, retry_after=retry_after)

    def _cache_get(self, url: str) -> Optional[_CacheEntry]:
        if self.cache_ttl <= 0:
            return None
        with self._cache_lock:
            entry = self._cache.get(url)
            if entry is not None:
                self._cache.move_to_end(url)
            return entry

    def _cache_put(self, url: str, body: bytes, etag: Optional[str]) -> None:
        if self.cache_ttl <= 0:
            return
        with self._cache_lock:
            self._cache[url] = _CacheEntry(body, etag, time.monotonic() + self.cache_ttl)
            self._cache.move_to_end(url)
            while len(self._cache) > max(self.cache_size, 1):
                self._cache.popitem(last=False)

    # -- API ---------------------------------------------------------------

    def datasets(self) -> Dict[str, int]:
        """Dataset name -> record count."""
        stats = self.request("stats")["data"]
        return {name: int(info.get("total", 0)) for name, info in stats.items()}

    def list(self, dataset: DatasetLike, *, page: int = 1, per_page: int = 50, search: Optional[str] = None, **filters: Any) -> Dict[str, Any]:
        """One page of a dataset. Returns the envelope (``data``, ``total``, ``totalPages`` ...)."""
        return self.request(dataset, {"page": page, "per_page": per_page, "search": search, **filters})

    def iterate(self, dataset: DatasetLike, *, per_page: int = 100, search: Optional[str] = None, **filters: Any) -> Iterator[Record]:
        """Yield every record of a dataset, following pagination."""
        page = 1
        while True:
            payload = self.list(dataset, page=page, per_page=per_page, search=search, **filters)
            yield from payload["data"]
            if page >= int(payload.get("totalPages", 1)) or not payload["data"]:
                return
            page += 1

    def get(self, dataset: DatasetLike, record_id: str) -> Optional[Record]:
        """One record by id, or ``None`` if it does not exist."""
        try:
            return self.request(f"{dataset}/{urllib.parse.quote(record_id, safe='')}")["data"]  # type: ignore[no-any-return]
        except GzwApiError as exc:
            if exc.code == "RECORD_NOT_FOUND":
                return None
            raise

    def get_many(self, dataset: DatasetLike, record_ids: Sequence[str]) -> Dict[str, Optional[Record]]:
        """Records by id as ``{id: record or None}``; duplicate ids are fetched once."""
        return {record_id: self.get(dataset, record_id) for record_id in dict.fromkeys(record_ids)}

    def find_by_name(self, dataset: DatasetLike, name: str) -> Optional[Record]:
        """The first record whose ``name`` equals ``name`` (case-insensitive), or ``None``."""
        wanted = name.casefold()
        for record in self.iterate(dataset, search=name):
            record_name = record.get("name")
            if isinstance(record_name, str) and record_name.casefold() == wanted:
                return record
        return None

    def search(
        self,
        query: str,
        *,
        datasets: Optional[Sequence[DatasetLike]] = None,
        fields: Optional[Sequence[str]] = None,
        fuzzy: Optional[bool] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, List[Record]]:
        """Search all datasets. Returns dataset name -> matching records.

        ``datasets`` limits the search to those datasets, ``fields`` to those record
        fields, ``fuzzy`` enables typo-tolerant matching and ``limit`` caps results.
        """
        params = {
            "q": query,
            "dataset": ",".join(datasets) if datasets else None,
            "fields": ",".join(fields) if fields else None,
            "fuzzy": None if fuzzy is None else str(fuzzy).lower(),
            "limit": limit,
        }
        return self.request("search", params)["data"]["results"]  # type: ignore[no-any-return]

    def export(self, dataset: DatasetLike, *, search: Optional[str] = None, limit: Optional[int] = None, sort: Optional[str] = None, **filters: Any) -> Dict[str, Any]:
        """Bounded export of one dataset (at most 500 matching records).

        Returns the envelope with ``data`` and an ``export`` object (``dataset``,
        ``count``, ``maxRecords``). A larger match raises ``GzwApiError`` with code
        ``EXPORT_TOO_LARGE``; narrow it with ``search``, ``limit`` or filters.
        """
        return self.request(f"export/{urllib.parse.quote(dataset, safe='')}", {"search": search, "limit": limit, "sort": sort, **filters})

    def item_context(self, item_id: str) -> Optional[Dict[str, Any]]:
        """An item with its vendors and textual references, or ``None`` if it does not exist."""
        try:
            return self.request(f"items/{urllib.parse.quote(item_id, safe='')}/context")["data"]  # type: ignore[no-any-return]
        except GzwApiError as exc:
            if exc.code == "RECORD_NOT_FOUND":
                return None
            raise

    def armor(self) -> List[Record]:
        """Smart route: vests, helmets and glasses combined (all pages)."""
        return [*self.iterate("armor")]

    def weapon_parts(self) -> List[Record]:
        """Smart route: all weapon parts combined (all pages)."""
        return [*self.iterate("weapon_parts")]

    def helmet_mods(self) -> List[Record]:
        """Smart route: night vision and helmet mounts (all pages)."""
        return [*self.iterate("helmet_mods")]

    # -- metadata and status -----------------------------------------------

    def metadata(self, dataset: Optional[DatasetLike] = None) -> Dict[str, Any]:
        """Field metadata and capabilities for one dataset, or for all datasets."""
        if dataset:
            return self.request(f"metadata/{urllib.parse.quote(dataset, safe='')}")["data"]  # type: ignore[no-any-return]
        return self.request("metadata", {"full": "true"})["data"]  # type: ignore[no-any-return]

    def schema(self, dataset: DatasetLike) -> Dict[str, Any]:
        """Machine-readable schema for one dataset."""
        return self.request(f"schema/{urllib.parse.quote(dataset, safe='')}")["data"]  # type: ignore[no-any-return]

    def version(self) -> Dict[str, Any]:
        """API version, implementation version, data version and latest snapshot."""
        return self.request("version")["data"]  # type: ignore[no-any-return]

    def changes(self) -> Dict[str, Any]:
        """Dataset count changes since the previous stored snapshot."""
        return self.request("changes")["data"]  # type: ignore[no-any-return]

    def health(self) -> Dict[str, Any]:
        """Lightweight liveness check."""
        return self.request("health")["data"]  # type: ignore[no-any-return]

    def ready(self) -> Dict[str, Any]:
        """Readiness probe; raises ``GzwApiError`` (503) until datasets are loaded."""
        return self.request("ready")["data"]  # type: ignore[no-any-return]

    def endpoints(self) -> Dict[str, Any]:
        """API root: name, implementation version and the list of endpoints."""
        return self.request("")["data"]  # type: ignore[no-any-return]

    def spec(self) -> Dict[str, Any]:
        """The OpenAPI document (returned as-is, not wrapped in a data envelope)."""
        return self.request("spec")

    def images(self) -> Dict[str, str]:
        """Item name -> image URL for every record that has an image."""
        return self.request("images")["data"]  # type: ignore[no-any-return]


__all__ = ["DEFAULT_BASE_URL", "GzwApiError", "GzwDataClient", "RETRYABLE_STATUS"]
