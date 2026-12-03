"""Async wrapper: every call runs the blocking client in a worker thread (no extra dependencies)."""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Sequence, TypeVar

from .client import DEFAULT_BASE_URL, GzwDataClient
from .types import DatasetLike, Record

T = TypeVar("T")


class AsyncGzwDataClient:
    """Awaitable twin of :class:`GzwDataClient` with the same options and methods.

    >>> async with AsyncGzwDataClient() as client:
    ...     weapon = await client.get("weapons", "ak-12")
    ...     async for ammo in client.iterate("ammo"):
    ...         print(ammo["name"])

    Calls run in the event loop's default thread pool, each worker thread keeping its own
    connection, so several awaited calls (``asyncio.gather``) really run concurrently.
    """

    def __init__(self, base_url: str = DEFAULT_BASE_URL, **options: Any) -> None:
        self.client = GzwDataClient(base_url, **options)

    async def __aenter__(self) -> "AsyncGzwDataClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._run(self.client.close)

    def clear_cache(self) -> None:
        self.client.clear_cache()

    @staticmethod
    async def _run(function: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        return await asyncio.to_thread(function, *args, **kwargs)

    async def request(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return await self._run(self.client.request, path, params)

    async def datasets(self) -> Dict[str, int]:
        return await self._run(self.client.datasets)

    async def list(self, dataset: DatasetLike, *, page: int = 1, per_page: int = 50, search: Optional[str] = None, **filters: Any) -> Dict[str, Any]:
        return await self._run(self.client.list, dataset, page=page, per_page=per_page, search=search, **filters)

    async def iterate(self, dataset: DatasetLike, *, per_page: int = 100, search: Optional[str] = None, **filters: Any) -> AsyncIterator[Record]:
        page = 1
        while True:
            payload = await self.list(dataset, page=page, per_page=per_page, search=search, **filters)
            for record in payload["data"]:
                yield record
            if page >= int(payload.get("totalPages", 1)) or not payload["data"]:
                return
            page += 1

    async def get(self, dataset: DatasetLike, record_id: str) -> Optional[Record]:
        return await self._run(self.client.get, dataset, record_id)

    async def get_many(self, dataset: DatasetLike, record_ids: Sequence[str]) -> Dict[str, Optional[Record]]:
        unique = list(dict.fromkeys(record_ids))
        records = await asyncio.gather(*(self.get(dataset, record_id) for record_id in unique))
        return dict(zip(unique, records))

    async def find_by_name(self, dataset: DatasetLike, name: str) -> Optional[Record]:
        return await self._run(self.client.find_by_name, dataset, name)

    async def search(
        self,
        query: str,
        *,
        datasets: Optional[Sequence[DatasetLike]] = None,
        fields: Optional[Sequence[str]] = None,
        fuzzy: Optional[bool] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, List[Record]]:
        return await self._run(self.client.search, query, datasets=datasets, fields=fields, fuzzy=fuzzy, limit=limit)

    async def export(self, dataset: DatasetLike, *, search: Optional[str] = None, limit: Optional[int] = None, sort: Optional[str] = None, **filters: Any) -> Dict[str, Any]:
        return await self._run(self.client.export, dataset, search=search, limit=limit, sort=sort, **filters)

    async def item_context(self, item_id: str) -> Optional[Dict[str, Any]]:
        return await self._run(self.client.item_context, item_id)

    async def armor(self) -> List[Record]:
        return await self._run(self.client.armor)

    async def weapon_parts(self) -> List[Record]:
        return await self._run(self.client.weapon_parts)

    async def helmet_mods(self) -> List[Record]:
        return await self._run(self.client.helmet_mods)

    async def metadata(self, dataset: Optional[DatasetLike] = None) -> Dict[str, Any]:
        return await self._run(self.client.metadata, dataset)

    async def schema(self, dataset: DatasetLike) -> Dict[str, Any]:
        return await self._run(self.client.schema, dataset)

    async def version(self) -> Dict[str, Any]:
        return await self._run(self.client.version)

    async def changes(self) -> Dict[str, Any]:
        return await self._run(self.client.changes)

    async def health(self) -> Dict[str, Any]:
        return await self._run(self.client.health)

    async def ready(self) -> Dict[str, Any]:
        return await self._run(self.client.ready)

    async def endpoints(self) -> Dict[str, Any]:
        return await self._run(self.client.endpoints)

    async def spec(self) -> Dict[str, Any]:
        return await self._run(self.client.spec)

    async def images(self) -> Dict[str, str]:
        return await self._run(self.client.images)
