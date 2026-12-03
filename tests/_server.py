"""A small local HTTP/1.1 API double for transport and end-to-end tests."""

from __future__ import annotations

import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Tuple
from urllib.parse import parse_qs, urlsplit

WEAPONS = [{"id": f"w{n}", "name": f"Weapon {n}"} for n in range(1, 8)]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: Any) -> None:
        pass

    def reply(self, status: int, payload: Any, *, headers: Dict[str, str] | None = None, gz: bool = False, close: bool = False) -> None:
        body = json.dumps(payload).encode()
        if gz:
            body = gzip.compress(body)
        self.server.state["peers"].append(self.client_address)  # type: ignore[attr-defined]
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if gz:
            self.send_header("Content-Encoding", "gzip")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        if close:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        state = self.server.state  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        state["requests"].append((self.path, dict(self.headers)))
        path = parts.path
        if path == "/api/v1/redirect":
            self.send_response(302)
            self.send_header("Location", "/api/v1/health")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/v1/health":
            return self.reply(200, {"data": {"status": "ok"}}, gz=True)
        if path == "/api/v1/etagged":
            if self.headers.get("If-None-Match") == '"v1"':
                self.send_response(304)
                self.send_header("ETag", '"v1"')
                self.end_headers()
                return
            return self.reply(200, {"data": {"n": 1}}, headers={"ETag": '"v1"'})
        if path == "/api/v1/close":
            return self.reply(200, {"data": {"closed": True}}, close=True)
        if path == "/api/v1/drop":
            # Answer, then silently close the socket without announcing it (a stale keep-alive connection).
            self.reply(200, {"data": {"dropped": True}})
            self.close_connection = True
            return
        if path == "/api/v1/broken":
            body = b"<html>not json</html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/v1/weapons":
            per_page = int(query.get("per_page", "50"))
            page = int(query.get("page", "1"))
            search = query.get("search")
            rows = [w for w in WEAPONS if not search or search.lower() in w["name"].lower()]
            pages = max(1, -(-len(rows) // per_page))
            return self.reply(200, {"data": rows[(page - 1) * per_page : page * per_page], "total": len(rows), "totalPages": pages})
        if path.startswith("/api/v1/weapons/"):
            record = next((w for w in WEAPONS if w["id"] == path.rsplit("/", 1)[1]), None)
            if record is None:
                return self.reply(404, {"error": {"code": "RECORD_NOT_FOUND", "message": "missing"}})
            return self.reply(200, {"data": record})
        if path == "/api/v1/flaky":
            state["flaky"] = state.get("flaky", 0) + 1
            if state["flaky"] < 3:
                return self.reply(503, {"error": {"code": "UNAVAILABLE", "message": "later"}}, headers={"Retry-After": "0"})
            return self.reply(200, {"data": {"attempts": state["flaky"]}})
        self.reply(404, {"error": {"code": "NOT_FOUND", "message": path}})


class LocalApi:
    """Run the handler on a free port for the duration of a ``with`` block."""

    def __enter__(self) -> "LocalApi":
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.state = {"requests": [], "peers": []}  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/api/v1"

    @property
    def requests(self) -> List[Tuple[str, Dict[str, str]]]:
        return self.server.state["requests"]  # type: ignore[attr-defined, no-any-return]

    @property
    def peers(self) -> List[Tuple[str, int]]:
        return self.server.state["peers"]  # type: ignore[attr-defined, no-any-return]
