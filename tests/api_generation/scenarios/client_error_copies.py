"""Copy and pickle every public error of a generated package, and report what each rebuilt error keeps."""

from __future__ import annotations

import copy
import pickle
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

_ABSENT: Final = object()
_STATUS_ERRORS: Final = (
    "APIStatusError",
    "BadRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
    "NotFoundError",
    "ConflictError",
    "UnprocessableEntityError",
    "RateLimitError",
    "InternalServerError",
)


def _arguments(responses: ModuleType, protocols: ModuleType | None) -> dict[str, dict[str, object]]:
    """Return the keyword arguments that make each error class the package exports, set as a caller sets them."""
    info = responses.ResponseInfo(
        status_code=503,
        headers=responses.HeadersView((("retry-after", "2"),)),
        elapsed=0.25,
        content_type="application/json",
        request_id="request-1",
        attempt_count=2,
    )
    common = {"operation_id": "copy_operation", "cause": ValueError("failure")}
    status = {
        "info": info,
        "body": {"detail": "busy"},
        "body_bytes": b'{"detail": "busy"}',
        "truncated": True,
        **common,
    }
    table: dict[str, dict[str, object]] = {
        "SDKError": {"reason": "any", "info": info, "attempt_count": 3, "elapsed": 1.5, **common},
        "KnownReasonError": {"reason": "known", "info": info, **common},
        "ConfigurationError": {
            "field_path": ("options", 0),
            "reason": "invalid_scope",
            "helper_id": "helper",
            "info": info,
            **common,
        },
        "APIConnectionError": {"reason": "connect", **common},
        "APITimeoutError": {"reason": "phase_timeout", **common},
        "DecodeError": {
            "reason": "invalid_syntax",
            "direction": "request",
            "location": ("body", 1),
            "body_bytes": b"{",
            "truncated": True,
            "media_type": "application/json",
            "info": info,
            **common,
        },
        "AuthError": {"reason": "oauth_error", "status_code": 400, "oauth_error": "invalid_client", **common},
        **{name: {"reason": "status", **status} for name in _STATUS_ERRORS},
    }
    if protocols is not None:
        helper = {
            "helper_id": "helper",
            "operation": protocols.OperationRef(pointer="/paths/~1pets/get", document="openapi.json"),
            "info": info,
            **common,
        }
        table |= {
            "ProtocolDataError": {
                "reason": "operation_failed",
                "location": protocols.BodySelector(pointer="/status"),
                "data": {"status": "failed"},
                **helper,
            },
            "SessionLimitError": {
                "reason": "pages",
                "limit": 3,
                "progress": {"pages": 3, "items": 30},
                "required_wait": 2.0,
                **helper,
            },
            "StreamInterruptedError": {"reason": "transport", "sequence": 7, **helper},
            "WebSocketClosedError": {"code": 4001, "reason": "going away", "clean": False, **helper},
        }
    return table


def _same(original: object, rebuilt: object) -> bool:
    """Return whether two attribute values are the same kind and equal, an exception by its class and arguments."""
    if isinstance(original, BaseException):
        return type(original) is type(rebuilt) and original.args == getattr(rebuilt, "args", None)
    return type(original) is type(rebuilt) and original == rebuilt


def _differences(original: BaseException, rebuilt: BaseException) -> str:
    """Return `same`, or what a rebuilt error lost or changed: its class, attributes or text."""
    kept, now = vars(original), vars(rebuilt)
    checks = (
        ("class", type(original) is not type(rebuilt)),
        *(
            (name, not _same(kept.get(name, _ABSENT), now.get(name, _ABSENT)))
            for name in sorted(kept.keys() | now.keys())
        ),
        ("text", str(original) != str(rebuilt)),
    )
    return ",".join(name for name, differs in checks if differs) or "same"


def error_copies(errors: ModuleType, responses: ModuleType, protocols: ModuleType | None, lines: list[str]) -> None:
    """Report that `copy`, `deepcopy` and every pickle protocol keep each error class the package exports.

    `protocols` is the package's protocol module when it has helpers.
    """
    arguments = _arguments(responses, protocols)
    later = responses.ResponseInfo(
        status_code=200, headers=responses.HeadersView(), elapsed=0.5, content_type=None, request_id="request-2"
    )
    rebuilds: dict[str, Callable[[BaseException], BaseException]] = {
        "copy": copy.copy,
        "deepcopy": copy.deepcopy,
        **{
            f"pickle{protocol}": lambda error, protocol=protocol: pickle.loads(pickle.dumps(error, protocol))
            for protocol in range(2, pickle.HIGHEST_PROTOCOL + 1)
        },
    }
    for name in errors.__all__:
        constructor = getattr(errors, name)
        if not (isinstance(constructor, type) and issubclass(constructor, BaseException)):
            continue
        error = constructor(**arguments[name])
        _ = error.with_info(later)
        error.add_note("noted after the error was made")
        error.attempt_count, error.elapsed = 5, 2.5
        outcomes = (f"{label}={_differences(error, rebuild(error))}" for label, rebuild in rebuilds.items())
        lines.append(f"  {name} {' '.join(outcomes)}")
    error = errors.DecodeError(reason="invalid_json", operation_id="getPet", info=later)
    rebuilt = pickle.loads(pickle.dumps(error))
    lines.append(
        f"  DecodeError pickled reason={rebuilt.reason!r} operation_id={rebuilt.operation_id!r} "
        f"info={rebuilt.info == later} request_id={rebuilt.request_id!r} text={str(rebuilt)!r}"
    )
