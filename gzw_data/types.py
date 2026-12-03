"""Shared type aliases."""

from __future__ import annotations

from typing import Any, Dict, Union

from .datasets import DatasetName

#: A record as returned by the API. Use the TypedDicts in ``gzw_data.datasets`` for field hints.
Record = Dict[str, Any]

#: A dataset name. Known names autocomplete; any other string is still accepted at runtime
#: because new datasets appear in the API before the generated list is refreshed.
DatasetLike = Union[DatasetName, str]
