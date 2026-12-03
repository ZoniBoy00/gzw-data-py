"""End-to-end tests of the default keep-alive transport against a local server."""

from __future__ import annotations

import threading
import unittest

from _server import LocalApi

from gzw_data import GzwApiError, GzwDataClient


class KeepAliveTests(unittest.TestCase):
    def test_reuses_one_connection_for_several_requests(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            for _ in range(3):
                self.assertEqual(client.health(), {"status": "ok"})
            self.assertEqual(len(api.requests), 3)
            self.assertEqual(len(set(api.peers)), 1)

    def test_sends_identifying_headers_and_decodes_gzip(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            self.assertEqual(client.health(), {"status": "ok"})  # the server answers gzip-compressed
            headers = {k.lower(): v for k, v in api.requests[0][1].items()}
            self.assertEqual(headers["x-client"], "gzw-data-python")
            self.assertTrue(headers["user-agent"].startswith("gzw-data-python/"))
            self.assertIn("gzip", headers["accept-encoding"])

    def test_follows_redirects(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            self.assertEqual(client.request("redirect")["data"], {"status": "ok"})

    def test_reconnects_after_the_server_closes_the_connection(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            self.assertEqual(client.request("close")["data"], {"closed": True})
            self.assertEqual(client.health(), {"status": "ok"})
            self.assertEqual(len(set(api.peers)), 2)

    def test_retries_transparently_on_a_stale_keep_alive_connection(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url, retries=0) as client:
            self.assertEqual(client.request("drop")["data"], {"dropped": True})
            self.assertEqual(client.health(), {"status": "ok"})  # no error even with retries=0

    def test_each_thread_gets_its_own_connection(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            client.health()
            results: list[object] = []
            worker = threading.Thread(target=lambda: results.append(client.health()))
            worker.start()
            worker.join()
            self.assertEqual(results, [{"status": "ok"}])
            self.assertEqual(len(set(api.peers)), 2)

    def test_connection_refused_is_a_network_error(self) -> None:
        with LocalApi() as api:
            url = api.base_url
        client = GzwDataClient(url, retries=0, timeout=2)
        with self.assertRaises(GzwApiError) as ctx:
            client.health()
        self.assertEqual(ctx.exception.code, "NETWORK_ERROR")

    def test_invalid_json_is_reported_and_not_retried(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url, retries=3) as client:
            with self.assertRaises(GzwApiError) as ctx:
                client.request("broken")
            self.assertEqual(ctx.exception.code, "INVALID_RESPONSE")
            self.assertEqual(len(api.requests), 1)

    def test_retries_server_errors_then_succeeds(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url, retries=2) as client:
            self.assertEqual(client.request("flaky")["data"], {"attempts": 3})

    def test_not_found_raises_with_the_api_error_code(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            with self.assertRaises(GzwApiError) as ctx:
                client.request("nope")
            self.assertEqual((ctx.exception.status, ctx.exception.code), (404, "NOT_FOUND"))


class HelperTests(unittest.TestCase):
    def test_iterate_get_many_and_find_by_name(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            self.assertEqual([r["id"] for r in client.iterate("weapons", per_page=3)], [f"w{n}" for n in range(1, 8)])
            self.assertEqual(client.get_many("weapons", ["w2", "nope", "w2"]), {"w2": {"id": "w2", "name": "Weapon 2"}, "nope": None})
            self.assertEqual(client.find_by_name("weapons", "weapon 5"), {"id": "w5", "name": "Weapon 5"})
            self.assertIsNone(client.find_by_name("weapons", "Weapon 99"))


class CacheTests(unittest.TestCase):
    def test_cache_is_off_by_default(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url) as client:
            client.request("etagged")
            client.request("etagged")
            self.assertEqual(len(api.requests), 2)
            self.assertNotIn("If-None-Match", api.requests[1][1])

    def test_fresh_entries_are_served_without_a_request(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url, cache_ttl=60) as client:
            first = client.request("etagged")
            first["data"]["n"] = 99  # mutating a result must not corrupt the cache
            self.assertEqual(client.request("etagged")["data"], {"n": 1})
            self.assertEqual(len(api.requests), 1)

    def test_stale_entries_are_revalidated_with_the_etag(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url, cache_ttl=0.05) as client:
            client.request("etagged")
            threading.Event().wait(0.1)
            self.assertEqual(client.request("etagged")["data"], {"n": 1})  # served from the 304
            self.assertEqual(len(api.requests), 2)
            self.assertEqual(api.requests[1][1].get("If-None-Match"), '"v1"')

    def test_clear_cache_forces_a_new_request(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url, cache_ttl=60) as client:
            client.request("etagged")
            client.clear_cache()
            client.request("etagged")
            self.assertEqual(len(api.requests), 2)

    def test_cache_size_is_bounded(self) -> None:
        with LocalApi() as api, GzwDataClient(api.base_url, cache_ttl=60, cache_size=2) as client:
            for path in ("health", "weapons/w1", "weapons/w2"):
                client.request(path)
            client.request("health")  # evicted by the two newer entries
            self.assertEqual(len(api.requests), 4)


if __name__ == "__main__":
    unittest.main()
