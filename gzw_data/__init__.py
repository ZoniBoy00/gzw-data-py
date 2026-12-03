"""Python client for the free Gray Zone Warfare data API (https://gzw-data.dev)."""

from ._version import __version__
from .aio import AsyncGzwDataClient
from .client import GzwApiError, GzwDataClient
from .datasets import DATASET_NAMES, DatasetName
from .types import DatasetLike, Record

__all__ = [
    "AsyncGzwDataClient",
    "DATASET_NAMES",
    "DatasetLike",
    "DatasetName",
    "GzwApiError",
    "GzwDataClient",
    "Record",
    "__version__",
]
