"""Selectors, request targets, poll snapshots, cancel receipts, progress keys, canonical JSON, and helper steps."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import FrozenInstanceError, dataclass, field
from enum import Enum
from types import MemberDescriptorType
from typing import TYPE_CHECKING, Final, Generic, Literal, NoReturn, TypeAlias, final, get_args

from typing_extensions import Self, TypeVar, override

from ..client.responses import ResponseInfo
from ..model_codecs.media import (
    TOKEN,
    JSONValue,
    json_bytes,
    json_value,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

__all__ = (
    "AsyncSteps",
    "BodySelector",
    "BodyTarget",
    "CancelReceipt",
    "HeaderSelector",
    "ParameterTarget",
    "PollSnapshot",
    "ProgressKey",
    "ProtocolProgress",
    "QuerystringTarget",
    "RequestTarget",
    "Selector",
    "SessionState",
    "StatusSelector",
    "Steps",
)

P_co = TypeVar("P_co", covariant=True, default=object)
C_co = TypeVar("C_co", covariant=True, default=object)
R_co = TypeVar("R_co", covariant=True)

ProgressKey: TypeAlias = Literal[
    "pages",
    "items",
    "polls",
    "reconnects",
    "parts",
    "confirmed_bytes",
    "messages_sent",
    "messages_received",
]
ProtocolProgress: TypeAlias = Mapping[ProgressKey, int]

PROGRESS_KEYS: Final = get_args(ProgressKey)
_OCCURRENCES: Final = ("single", "all")
_PARAMETER_LOCATIONS: Final = ("path", "query", "header", "cookie")
_POINTER: Final = re.compile(r"(?:/(?:[^~/]|~[01])*)*")


def record_string(value: object, name: str) -> str:
    """Return a record field that must be a string, refusing another type with TypeError."""
    if isinstance(value, str):
        return value
    msg = f"{name} must be a string"
    raise TypeError(msg)


def record_instance(value: object, kinds: type | tuple[type, ...], message: str) -> None:
    """Refuse a record field of another type with TypeError."""
    if not isinstance(value, kinds):
        raise TypeError(message)


def _matching(value: object, name: str, pattern: re.Pattern[str]) -> None:
    if not pattern.fullmatch(record_string(value, name)):
        msg = f"{name} is not in its required form"
        raise ValueError(msg)


def _nonempty(value: object, name: str) -> None:
    if not record_string(value, name):
        msg = f"{name} must not be empty"
        raise ValueError(msg)


def _choice(value: object, name: str, choices: tuple[str, ...]) -> None:
    if record_string(value, name) not in choices:
        msg = f"{name} must be one of its declared values"
        raise ValueError(msg)


def plain_copy(value: object) -> JSONValue:
    """Copy a JSON value through its UTF-8 JSON text, refusing what `canonical_json` refuses."""
    return json_value(json_bytes(value))


def canonical_json(value: object) -> bytes:
    """Encode a JSON value compactly as UTF-8, with members sorted by name, refusing non-finite numbers.

    A value nested beyond the interpreter recursion limit, a lone surrogate, or an integer over the interpreter's
    decimal conversion limit raises ValueError, and a value that is not JSON raises TypeError.
    """
    return json_bytes(value, sort_keys=True)


def json_digest(value: object) -> bytes:
    """Return the SHA-256 digest of a JSON value's canonical JSON, which identifies the value as `canonical_json` does.

    It refuses what `canonical_json` refuses.
    """
    from hashlib import sha256  # noqa: PLC0415 - Only a pager and a cache helper digest values, as they use them.

    return sha256(canonical_json(value)).digest()


@dataclass(frozen=True, slots=True, kw_only=True)
class BodySelector:
    """Select a decoded JSON body member by its RFC 6901 pointer over wire names; an empty pointer is the body."""

    pointer: str

    def __post_init__(self) -> None:
        """Require an RFC 6901 pointer, never JSONPath, expressions, or wildcards."""
        _matching(self.pointer, "pointer", _POINTER)


@dataclass(frozen=True, slots=True, kw_only=True)
class HeaderSelector:
    """Select a response header by its case-insensitive name, requiring one value unless `all` is declared."""

    name: str
    occurrence: Literal["single", "all"] = "single"

    def __post_init__(self) -> None:
        """Require an HTTP token name, kept as given, and a declared occurrence."""
        _matching(self.name, "name", TOKEN)
        _choice(self.occurrence, "occurrence", _OCCURRENCES)


@dataclass(frozen=True, slots=True, kw_only=True)
class StatusSelector:
    """Select the final response status code."""


Selector: TypeAlias = BodySelector | HeaderSelector | StatusSelector


@dataclass(frozen=True, slots=True, kw_only=True)
class ParameterTarget:
    """Write a path, query, header, or cookie parameter by its wire name."""

    location: Literal["path", "query", "header", "cookie"]
    name: str

    def __post_init__(self) -> None:
        """Require a declared location and a nonempty name, an HTTP token for headers and cookies."""
        _choice(self.location, "location", _PARAMETER_LOCATIONS)
        if self.location in {"header", "cookie"}:
            _matching(self.name, "name", TOKEN)
        else:
            _nonempty(self.name, "name")


@dataclass(frozen=True, slots=True, kw_only=True)
class QuerystringTarget:
    """Write the whole declared querystring value, or one of its properties by an RFC 6901 pointer."""

    name: str
    pointer: str

    def __post_init__(self) -> None:
        """Require the nonempty declaration identity, which is never sent, and an RFC 6901 pointer."""
        _nonempty(self.name, "name")
        _matching(self.pointer, "pointer", _POINTER)


@dataclass(frozen=True, slots=True, kw_only=True)
class BodyTarget:
    """Write a request body member by its RFC 6901 pointer; an empty pointer is the whole body."""

    pointer: str

    def __post_init__(self) -> None:
        """Require an RFC 6901 pointer."""
        _matching(self.pointer, "pointer", _POINTER)


RequestTarget: TypeAlias = ParameterTarget | QuerystringTarget | BodyTarget


class Sealed:
    """Refuse attribute assignment after construction, deletion, and pickling; a copy is the value itself."""

    __slots__ = ()

    @override
    def __setattr__(self, name: str, value: object) -> None:
        """Set a slot the constructor has not set yet; refuse any other assignment, because the value is immutable."""
        if isinstance(slot := getattr(type(self), name, None), MemberDescriptorType):
            try:
                _ = slot.__get__(self)
            except AttributeError:
                slot.__set__(self, value)
                return
        msg = f"{type(self).__name__} is immutable"
        raise FrozenInstanceError(msg)

    @override
    def __delattr__(self, name: str) -> NoReturn:
        """Refuse deletion, because the value is immutable."""
        msg = f"{type(self).__name__} is immutable"
        raise FrozenInstanceError(msg)

    def __copy__(self) -> Self:
        """Return the value itself, since it never changes."""
        return self

    def __deepcopy__(self, _memo: dict[int, object]) -> Self:
        """Return the value itself, since it never changes."""
        return self

    @override
    def __reduce__(self) -> NoReturn:
        """Refuse pickling, because the value is bound to this process's helpers."""
        msg = f"{type(self).__name__} cannot be pickled"
        raise TypeError(msg)


@dataclass(frozen=True, slots=True, kw_only=True)
class PollSnapshot(Generic[P_co]):
    """One poll of a long-running operation: its exact state value, whether it is terminal, and the poll data."""

    state: JSONValue = field(repr=False)
    terminal: bool
    data: P_co = field(repr=False)
    response: ResponseInfo

    def __post_init__(self) -> None:
        """Copy the state value and require a boolean terminal flag and the response metadata."""
        object.__setattr__(self, "state", plain_copy(self.state))
        record_instance(self.terminal, bool, "terminal must be a bool")
        record_instance(self.response, ResponseInfo, "response must be a ResponseInfo")


@dataclass(frozen=True, slots=True, kw_only=True)
class CancelReceipt(Generic[C_co]):
    """The response of a remote cancel request: its decoded body and metadata, never a sign the operation ended."""

    data: C_co = field(repr=False)
    response: ResponseInfo

    def __post_init__(self) -> None:
        """Require the response metadata."""
        record_instance(self.response, ResponseInfo, "response must be a ResponseInfo")


class SessionState(Enum):
    """Where a stream or a WebSocket session stands: open, ended as declared, failed, or closed by its caller."""

    OPEN = "open"
    ENDED = "ended"
    FAILED = "failed"
    CLOSED = "closed"


@final
class Steps(Generic[R_co]):
    """Iterate by calling a helper's step, such as the next page of a pager or the data of a stream's next event."""

    __slots__ = ("_step",)

    def __init__(self, step: Callable[[], R_co]) -> None:
        """Keep the step that returns the next value, or raises StopIteration after the last."""
        self._step = step

    def __iter__(self) -> Self:
        """Return this iterator."""
        return self

    def __next__(self) -> R_co:
        """Return the next value."""
        return self._step()


@final
class AsyncSteps(Generic[R_co]):
    """Iterate with asyncio by awaiting a helper's step, as `Steps` iterates by calling one."""

    __slots__ = ("_step",)

    def __init__(self, step: Callable[[], Awaitable[R_co]]) -> None:
        """Keep the step that returns the next value, or raises StopAsyncIteration after the last."""
        self._step = step

    def __aiter__(self) -> Self:
        """Return this iterator."""
        return self

    async def __anext__(self) -> R_co:
        """Return the next value."""
        return await self._step()
