# gzw-data (Python)

[![PyPI](https://img.shields.io/pypi/v/gzw-data?label=PyPI&c=1)](https://pypi.org/project/gzw-data/)
[![Python versions](https://img.shields.io/pypi/pyversions/gzw-data?c=1)](https://pypi.org/project/gzw-data/)
[![CI](https://github.com/ZoniBoy00/gzw-data-py/actions/workflows/ci.yml/badge.svg)](https://github.com/ZoniBoy00/gzw-data-py/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/ZoniBoy00/gzw-data-py)](LICENSE)

Dependency-free Python client for the free [Gray Zone Warfare data API](https://gzw-data.dev). Fan-made and not affiliated with the game's developer.

- **PyPI:** <https://pypi.org/project/gzw-data/>
- **Guide:** <https://gzw-data.dev/docs/python/>
- **API reference:** <https://gzw-data.dev/docs/>

```bash
pip install gzw-data
```

```python
from gzw_data import GzwDataClient

client = GzwDataClient()                       # no API key needed
print(client.datasets())                       # {'ammo': 79, 'weapons': 44, ...}
print(client.get("weapons", "ak-12")["name"])  # AK-12
for ammo in client.iterate("ammo", search="5.56"):
    print(ammo["name"])
print(list(client.search("AK")))               # dataset names that matched
```

Async (same methods, awaitable; no extra dependencies):

```python
import asyncio
from gzw_data import AsyncGzwDataClient

async def main():
    async with AsyncGzwDataClient() as client:
        ak, m193 = await asyncio.gather(client.get("weapons", "ak-12"), client.get("ammo", "5.56x45mm-fmj-m193"))
        async for ammo in client.iterate("ammo"):
            print(ammo["name"])

asyncio.run(main())
```

More methods:

```python
client.search("ak", datasets=["weapons", "ammo"], fuzzy=True, limit=5)
client.export("weapons", search="ak", limit=25)   # bounded export, max 500 records
client.item_context("advanced-tracking-tag")      # item + vendors + references, or None
client.armor()                                    # smart routes: armor(), weapon_parts(), helmet_mods()
client.find_by_name("weapons", "AK-12")           # first record with that name (case-insensitive), or None
client.get_many("weapons", ["ak-12", "m4a1"])     # {id: record or None}
client.metadata("weapons"), client.schema("weapons")
client.version(), client.changes(), client.health(), client.ready()
client.endpoints(), client.spec(), client.images()
```

Connections are reused (HTTP keep-alive, one per thread), so use the client as a context manager or call `client.close()` when you are done. Responses are gzip-compressed on the wire.

Optional in-memory cache: `GzwDataClient(cache_ttl=300)` serves repeated requests without calling the API for 5 minutes, then revalidates with `ETag` (a `304` costs no data transfer). It is off by default; `client.clear_cache()` empties it, and `cache_size` bounds it (256 entries).

Errors raise `GzwApiError` (`.status`, `.code`, `.url`, `.retry_after`). Rate-limit (honouring `Retry-After`), 5xx and network errors are retried with jittered backoff; an invalid JSON body is reported once as `INVALID_RESPONSE` and not retried.

### Types

Dataset names autocomplete (`DatasetName`, `DATASET_NAMES`) while any string still works, so a dataset the API adds today works before the package is updated. `gzw_data.datasets` also holds a `TypedDict` per dataset (for example `WeaponsRecord`):

```python
from typing import cast
from gzw_data.datasets import WeaponsRecord

weapon = cast(WeaponsRecord, client.get("weapons", "ak-12"))
print(weapon["caliber"])
```

The file is generated from the live API metadata by `python scripts/generate_types.py` (a weekly workflow opens a pull request when the API structure changes).

Game data comes from the community wiki and has its own terms: see the [data license](https://github.com/ZoniBoy00/gzw-data/blob/main/DATA_LICENSE.md). Code is MIT.

## Development

```bash
pip install -e ".[dev]"
python -m unittest discover -s tests   # unit tests plus end-to-end tests against a local server
ruff check . && mypy                   # lint and strict type check
python scripts/generate_types.py --check
```

Releases are automatic: bump the version and push to `main`. See [RELEASING.md](RELEASING.md).
