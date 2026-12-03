"""Exceptions of protocol helpers, copied and exported only for packages that declare a helper.

Transport failures stay APIConnectionError or APITimeoutError, refused settings and calls ConfigurationError, and
values that do not decode as their declared model DecodeError; these classes cover what is left.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Literal, TypeAlias

from typing_extensions import override

from ..client.errors import MAX_ERROR_BODY_BYTES as MAX_RAW_PREFIX
from ..client.errors import ConfigurationError, KnownReasonError
from ..client.responses import ResponseInfo  # noqa: TC001 - Public annotations support get_type_hints().
from .records import ProtocolProgress, RequestTarget, Selector  # noqa: TC001 - Public annotations support get_type_hints().
from .references import OperationRef  # noqa: TC001 - Public annotations support get_type_hints().

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = (
    "HELPER_ERRORS",
    "MAX_CLOSE_REASON",
    "MAX_RAW_PREFIX",
    "DataRule",
    "ProtocolDataError",
    "Refuse",
    "SessionLimitError",
    "StreamInterruptedError",
    "WebSocketClosedError",
    "configuration_error",
    "data_error",
    "data_refusal",
    "state_error",
)

MAX_CLOSE_REASON: Final = 123
DataRule: TypeAlias = Literal["missing", "null", "type", "value", "malformed", "inconsistent"]
Refuse: TypeAlias = "Callable[[Selector, DataRule], ProtocolDataError]"
_Refusal: TypeAlias = Literal[
    "invalid_value",
    "invalid_state",
    "missing_metadata",
    "wrong_capability",
    "binding_mismatch",
    "source_changed",
    "expired",
]


class ProtocolDataError(KnownReasonError[str]):
    """Received protocol data a helper cannot use, or a failure the server reports through it.

    `reason` is `missing`, `null`, `type`, `value`, `malformed`, `inconsistent` or `too_large` for data that breaks
    the helper's rules; `pagination_cycle` for a continuation already seen; `operation_failed` or
    `operation_cancelled` for a polled operation that reached that declared state; `error_event` for a declared error
    event of a stream; and `malformed_signature`, `invalid_signature`, `missing_key` or `timestamp_window` for a
    webhook that failed verification. `data` is the value the server sent with it: the final poll's data or the
    event's, decoded as declared.
    """

    def __init__(  # noqa: PLR0913
        self,
        *,
        reason: str = "value",
        location: Selector | RequestTarget | None = None,
        data: object = None,
        helper_id: str | None = None,
        operation: OperationRef | None = None,
        operation_id: str | None = None,
        info: ResponseInfo | None = None,
        cause: BaseException | None = None,
    ) -> None:
        """Keep which rule the data broke, the selector or target it concerns, and the value that came with it."""
        super().__init__(reason=reason, operation_id=operation_id, info=info, cause=cause)
        self.helper_id = helper_id
        self.operation = operation
        self.location = location
        self.data = data


class SessionLimitError(KnownReasonError[str]):
    """A finite cap of a helper session reached while the operation goes on; partial progress is never a success.

    `reason` names the cap: `pages`, `items`, `polls`, `reconnects` or `parts`, or `wait` or `deadline` for a
    server-required wait, kept in `required_wait`, longer than the allowed wait or the remaining deadline. The handle's
    checkpoint continues it.
    """

    def __init__(  # noqa: PLR0913
        self,
        *,
        reason: str,
        limit: float,
        progress: ProtocolProgress | None = None,
        required_wait: float | None = None,
        helper_id: str | None = None,
        operation: OperationRef | None = None,
        operation_id: str | None = None,
        info: ResponseInfo | None = None,
        cause: BaseException | None = None,
    ) -> None:
        """Keep the exhausted cap and a read-only copy of the progress."""
        super().__init__(reason=reason, operation_id=operation_id, info=info, cause=cause)
        self.helper_id = helper_id
        self.operation = operation
        self.limit = limit
        self.progress: ProtocolProgress = MappingProxyType(dict(progress or {}))
        self.required_wait = required_wait

    @override
    def _details(self) -> tuple[tuple[str, object], ...]:
        return (*super()._details(), ("limit", self.limit))


class StreamInterruptedError(KnownReasonError[str]):
    """A stream that ended (`eof`) or failed (`transport`) before its declared termination.

    `sequence` is the last record delivered.
    """

    def __init__(  # noqa: PLR0913
        self,
        *,
        reason: str,
        sequence: int,
        helper_id: str | None = None,
        operation: OperationRef | None = None,
        operation_id: str | None = None,
        info: ResponseInfo | None = None,
        cause: BaseException | None = None,
    ) -> None:
        """Keep how the stream stopped and the last sequence delivered."""
        super().__init__(reason=reason, operation_id=operation_id, info=info, cause=cause)
        self.helper_id = helper_id
        self.operation = operation
        self.sequence = sequence

    @override
    def _details(self) -> tuple[tuple[str, object], ...]:
        return (*super()._details(), ("sequence", self.sequence))


class WebSocketClosedError(KnownReasonError[str]):
    """A WebSocket connection that closed: the close code and reason received, and whether the closure was normal.

    A normal closure ends a session's iteration; receive raises this class either way. The reason never appears in
    messages.
    """

    def __init__(  # noqa: PLR0913
        self,
        *,
        code: int | None,
        reason: str,
        clean: bool,
        helper_id: str | None = None,
        operation: OperationRef | None = None,
        operation_id: str | None = None,
        info: ResponseInfo | None = None,
        cause: BaseException | None = None,
    ) -> None:
        """Keep the close code, the close reason, and whether the closure was normal."""
        super().__init__(reason=reason, operation_id=operation_id, info=info, cause=cause)
        self.helper_id = helper_id
        self.operation = operation
        self.code = code
        self.clean = clean

    @override
    def _details(self) -> tuple[tuple[str, object], ...]:
        return (("operation_id", self.operation_id), ("code", self.code), ("clean", self.clean))


HELPER_ERRORS: Final = (ProtocolDataError, SessionLimitError, StreamInterruptedError, WebSocketClosedError)


def configuration_error(
    helper_id: str, field_path: tuple[str, ...], reason: _Refusal = "invalid_value"
) -> ConfigurationError:
    """Return a helper's refusal of a setting, an argument, or a call, by its field path and the rule it broke."""
    return ConfigurationError(field_path=field_path, reason=reason, helper_id=helper_id)


def state_error(helper_id: str, action: str, state: str) -> ConfigurationError:
    """Return a helper's refusal of an action the state of its handle, pager, stream, or session forbids."""
    return configuration_error(helper_id, (action, state), "invalid_state")


def data_error(
    helper_id: str,
    operation: OperationRef | None,
    info: ResponseInfo | None,
    reason: str,
    location: Selector | RequestTarget | None,
) -> ProtocolDataError:
    """Return a helper's refusal of data an operation's response gave, by the rule it broke and where it was read."""
    return ProtocolDataError(reason=reason, location=location, helper_id=helper_id, operation=operation, info=info)


def data_refusal(helper_id: str, operation: OperationRef | None, info: ResponseInfo | None) -> Refuse:
    """Return how a helper refuses data a response gave: by where it was read and the rule it broke."""
    return lambda location, reason: data_error(helper_id, operation, info, reason, location)
