"""Cache entries, cache results, and the contracts of the borrowed stores cache helpers keep their entries in."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Final, Generic, Literal, Protocol, TypeAlias

from typing_extensions import TypeIs, TypeVar

from ..client.responses import HeadersView, ResponseInfo
from ..client.timing import is_aware, usable_seconds
from ..model_codecs.media import OK, STATUSES, json_integer, json_number

__all__ = (
    "CACHED_STATUSES",
    "AsyncCacheStore",
    "CacheEntry",
    "CacheResult",
    "CacheSource",
    "CacheStore",
    "string_tuple",
)

T_co = TypeVar("T_co", covariant=True, default=object)

CacheSource: TypeAlias = Literal["network", "fresh_cache", "revalidated"]

_SOURCES: tuple[CacheSource, ...] = ("network", "fresh_cache", "revalidated")

CACHED_STATUSES: Final = (OK,)
"""The statuses a cache helper stores when its definition names none."""


def _kind(valid: bool, name: str) -> None:  # noqa: FBT001
    if not valid:
        msg = f"{name} has the wrong type"
        raise TypeError(msg)


def _typed(value: object, kinds: type | tuple[type, ...], name: str) -> None:
    _kind(isinstance(value, kinds), name)


def _tuple(value: object) -> TypeIs[tuple[object, ...]]:
    return isinstance(value, tuple)


def string_tuple(value: object) -> TypeIs[tuple[str, ...]]:
    """Return whether a value is a tuple of strings."""
    return _tuple(value) and all(isinstance(item, str) for item in value)


def _string_tuples(value: object) -> TypeIs[tuple[tuple[str, ...], ...]]:
    return _tuple(value) and all(string_tuple(item) for item in value)


def _range(valid: bool, message: str) -> None:  # noqa: FBT001
    if not valid:
        raise ValueError(message)


@dataclass(frozen=True, slots=True, kw_only=True)
class CacheEntry:
    """One stored representation, its timing, plain request Vary values, and schema fingerprint.

    The body is content-decoded and the headers are effective representation headers. Header values remain private
    process memory and are excluded from the representation.
    """

    vary: tuple[str, ...] = field(repr=False)
    vary_values: tuple[tuple[str, ...], ...] = field(repr=False)
    status_code: int
    headers: HeadersView = field(repr=False)
    body: bytes = field(repr=False)
    request_time: datetime = field(repr=False)
    response_time: datetime = field(repr=False)
    stored_at: datetime = field(repr=False)
    freshness_seconds: float = field(repr=False)
    initial_age_seconds: float = field(repr=False)
    schema_fingerprint: str = field(repr=False)

    def __post_init__(self) -> None:
        """Refuse wrong types with TypeError, and a status, time, duration, or Vary value count out of range."""
        _typed(self.schema_fingerprint, str, "schema_fingerprint")
        _kind(string_tuple(self.vary), "vary")
        _kind(_string_tuples(self.vary_values), "vary_values")
        _kind(json_integer(self.status_code), "status_code")
        _typed(self.headers, HeadersView, "headers")
        _typed(self.body, bytes, "body")
        _range(self.status_code in STATUSES, "status_code must be from 100 to 599")
        _range(len(self.vary_values) == len(self.vary), "vary_values must match vary one to one")
        for name in ("request_time", "response_time", "stored_at"):
            _typed(instant := getattr(self, name), datetime, name)
            _range(is_aware(instant), f"{name} must be timezone-aware")
        for name in ("freshness_seconds", "initial_age_seconds"):
            _kind(json_number(seconds := getattr(self, name)), name)
            _range(usable_seconds(seconds), f"{name} must be finite and not negative")
            object.__setattr__(self, name, float(seconds))


@dataclass(frozen=True, slots=True, kw_only=True)
class CacheResult(Generic[T_co]):
    """The decoded value of a cache fetch, where it came from, and the metadata of its response.

    `network_status` is the status the network returned, 304 for a revalidation, and None for a fresh stored entry.
    The representation never names the data.
    """

    data: T_co = field(repr=False)
    source: CacheSource
    response: ResponseInfo
    network_status: int | None

    def __post_init__(self) -> None:
        """Refuse an unknown source, response metadata of another type, and a status that is not an integer."""
        if self.source not in _SOURCES:
            msg = "source must be network, fresh_cache, or revalidated"
            raise ValueError(msg)
        _typed(self.response, ResponseInfo, "response")
        if self.network_status is not None:
            _kind(json_integer(self.network_status), "network_status")


class CacheStore(Protocol):
    """A borrowed store with one representation per key and last-write replacement."""

    def get(self, key: bytes) -> CacheEntry | None:
        """Return the key's representation, or None."""
        ...

    def set(self, key: bytes, entry: CacheEntry) -> None:
        """Replace the key's representation."""

    def delete(self, key: bytes) -> None:
        """Remove the key's representation, if present."""


class AsyncCacheStore(Protocol):
    """A borrowed asynchronous store with the same contract as CacheStore."""

    async def get(self, key: bytes) -> CacheEntry | None:
        """Return the key's representation, or None."""
        ...

    async def set(self, key: bytes, entry: CacheEntry) -> None:
        """Replace the key's representation."""

    async def delete(self, key: bytes) -> None:
        """Remove the key's representation, if present."""
