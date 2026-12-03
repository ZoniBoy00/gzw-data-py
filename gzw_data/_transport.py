"""HTTP transports: a keep-alive default and an adapter for urllib-style openers."""

from __future__ import annotations

import gzip
import http.client
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

Headers = Dict[str, str]
Reply = Tuple[int, Headers, bytes]

REDIRECT_STATUS = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 3


def _lower(headers: Any) -> Headers:
    if not headers:
        return {}
    return {str(key).lower(): str(value) for key, value in headers.items()}


def _decode(body: bytes, headers: Headers) -> bytes:
    if headers.get("content-encoding", "").lower() == "gzip" and body:
        return gzip.decompress(body)
    return body


class KeepAliveTransport:
    """HTTP/1.1 keep-alive over ``http.client``: one connection per thread and host.

    Same-scheme redirects are followed. A connection the server closed while idle is
    reopened once transparently (the requests are idempotent GETs).
    """

    def __init__(self) -> None:
        self._local = threading.local()
        self._lock = threading.Lock()
        self._opened: List[http.client.HTTPConnection] = []

    def __call__(self, url: str, headers: Headers, timeout: float) -> Reply:
        for _ in range(MAX_REDIRECTS + 1):
            reply = self._once(url, headers, timeout)
            location = reply[1].get("location")
            if reply[0] in REDIRECT_STATUS and location:
                url = urllib.parse.urljoin(url, location)
                continue
            return reply
        raise OSError("Too many redirects")

    def _connections(self) -> Dict[Tuple[str, str], http.client.HTTPConnection]:
        connections: Optional[Dict[Tuple[str, str], http.client.HTTPConnection]] = getattr(self._local, "connections", None)
        if connections is None:
            connections = self._local.connections = {}
        return connections

    def _once(self, url: str, headers: Headers, timeout: float) -> Reply:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise OSError(f"Unsupported URL: {url}")
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        key = (parts.scheme, parts.netloc)
        for attempt in (0, 1):
            connections = self._connections()
            connection = connections.get(key)
            reused = connection is not None and connection.sock is not None
            if connection is None:
                factory = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
                connection = factory(parts.netloc, timeout=timeout)
                connections[key] = connection
                with self._lock:
                    self._opened.append(connection)
            connection.timeout = timeout
            try:
                connection.request("GET", target, headers=headers)
                response = connection.getresponse()
                body = response.read()
            except (http.client.HTTPException, OSError):
                connection.close()
                connections.pop(key, None)
                if attempt == 0 and reused:
                    continue
                raise
            reply_headers = _lower(dict(response.getheaders()))
            if response.will_close:
                connection.close()
                connections.pop(key, None)
            return response.status, reply_headers, _decode(body, reply_headers)
        raise OSError("Request failed")  # pragma: no cover

    def close(self) -> None:
        with self._lock:
            opened, self._opened = self._opened, []
        for connection in opened:
            connection.close()
        self._connections().clear()


class OpenerTransport:
    """Adapter for a ``urlopen``-style callable ``opener(request, timeout=...)`` (used in tests and proxies)."""

    def __init__(self, opener: Callable[..., Any]) -> None:
        self._open = opener

    def __call__(self, url: str, headers: Headers, timeout: float) -> Reply:
        request = urllib.request.Request(url, headers=headers)
        try:
            with self._open(request, timeout=timeout) as response:
                reply_headers = _lower(getattr(response, "headers", None))
                return int(getattr(response, "status", 200)), reply_headers, _decode(response.read(), reply_headers)
        except urllib.error.HTTPError as exc:
            reply_headers = _lower(exc.headers)
            return exc.code, reply_headers, _decode(exc.read(), reply_headers)

    def close(self) -> None:
        pass
