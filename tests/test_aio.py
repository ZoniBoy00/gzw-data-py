from __future__ import annotations

import asyncio
import unittest

from _server import LocalApi

from gzw_data import AsyncGzwDataClient, GzwApiError


class AsyncClientTests(unittest.TestCase):
    def test_calls_return_the_same_data_as_the_sync_client(self) -> None:
        async def scenario(url: str) -> None:
            async with AsyncGzwDataClient(url) as client:
                self.assertEqual(await client.health(), {"status": "ok"})
                self.assertEqual(await client.get("weapons", "w3"), {"id": "w3", "name": "Weapon 3"})
                self.assertIsNone(await client.get("weapons", "nope"))
                self.assertEqual((await client.find_by_name("weapons", "WEAPON 4"))["id"], "w4")  # type: ignore[index]
                page = await client.list("weapons", per_page=2)
                self.assertEqual((page["total"], page["totalPages"]), (7, 4))

        with LocalApi() as api:
            asyncio.run(scenario(api.base_url))

    def test_iterate_and_get_many(self) -> None:
        async def scenario(url: str) -> None:
            async with AsyncGzwDataClient(url) as client:
                ids = [record["id"] async for record in client.iterate("weapons", per_page=3)]
                self.assertEqual(ids, [f"w{n}" for n in range(1, 8)])
                many = await client.get_many("weapons", ["w1", "w9", "w1"])
                self.assertEqual(many, {"w1": {"id": "w1", "name": "Weapon 1"}, "w9": None})

        with LocalApi() as api:
            asyncio.run(scenario(api.base_url))

    def test_gather_runs_requests_concurrently_on_separate_connections(self) -> None:
        async def scenario(url: str) -> None:
            async with AsyncGzwDataClient(url) as client:
                results = await asyncio.gather(*(client.get("weapons", f"w{n}") for n in range(1, 6)))
                self.assertEqual([r["id"] for r in results if r], [f"w{n}" for n in range(1, 6)])

        with LocalApi() as api:
            asyncio.run(scenario(api.base_url))

    def test_errors_propagate(self) -> None:
        async def scenario(url: str) -> None:
            async with AsyncGzwDataClient(url, retries=0) as client:
                with self.assertRaises(GzwApiError) as ctx:
                    await client.request("nope")
                self.assertEqual(ctx.exception.code, "NOT_FOUND")

        with LocalApi() as api:
            asyncio.run(scenario(api.base_url))


if __name__ == "__main__":
    unittest.main()
