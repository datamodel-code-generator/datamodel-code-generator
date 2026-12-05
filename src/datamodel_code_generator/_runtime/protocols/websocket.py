"""WebSocket helpers: the handshake as one child call of a session of their own, and typed sessions over HTTPX2's.

A helper sends its channel's GET with the upgrade headers through the client's call path and HTTP client, so
authentication, timeouts, and the HTTP client's event hooks, transport, proxy, and TLS settings apply to the
handshake as to any call; a handshake is never redirected, and only one proven unsent is retried. The 101's connection
then carries an HTTPX2 WebSocket session, through which the typed session sends and receives whole messages.
"""

from __future__ import annotations

import base64
import operator
import os
import socket
import threading
import time
from collections.abc import Mapping
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from enum import Enum
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Generic, Literal, cast, final

import anyio
from httpcore2 import NetworkStream
from httpx2.websockets import AsyncWebSocketSession as _AsyncNative
from httpx2.websockets import WebSocketDisconnect
from httpx2.websockets import WebSocketSession as _Native
from typing_extensions import Self, TypeVar, override
from wsproto.connection import ConnectionState
from wsproto.events import TextMessage
from wsproto.utilities import LocalProtocolError

from ..client.errors import (
    APIConnectionError,
    APITimeoutError,
    ConfigurationError,
    DecodeError,
    SDKError,
    bounded_body,
    is_client_closed,
    is_phase_timeout,
    request_failure,
)
from ..client.operations import codec_condition, request_errors
from ..client.raw import Closing, afinished, finished
from ..client.timing import Budget, earliest
from .errors import (
    HELPER_ERRORS,
    MAX_CLOSE_REASON,
    ProtocolDataError,
    WebSocketClosedError,
    state_error,
)
from .options import HelperLimits, WSOptions, layered, new_session
from .records import SessionState
from .routes import Unrouted, route

if TYPE_CHECKING:
    import builtins
    from collections.abc import AsyncGenerator, Callable

    import httpx2
    from wsproto.events import BytesMessage, Event

    from ..client.logical import LogicalCallContext, OperationSession
    from ..client.operations import InboundModelCodec, OperationPlan, OutboundModelCodec
    from ..client.raw import AsyncRawResponse, RawResponse
    from ..client.responses import HeadersView, ResponseInfo
    from .client import AsyncClientCore, ClientCore
    from .records import BodySelector, ProtocolProgress
    from .references import OperationRef

__all__ = (
    "AsyncWebSocketSession",
    "ChannelPlan",
    "Message",
    "MessageRoute",
    "PingReceipt",
    "WebSocketSession",
    "aconnect_socket",
    "connect_socket",
)

SendT = TypeVar("SendT")
RecvT = TypeVar("RecvT")
T_co = TypeVar("T_co", covariant=True, default=object)
ErrorT = TypeVar("ErrorT", bound=SDKError)

_MANAGED: Final = frozenset({
    "connection",
    "content-length",
    "host",
    "sec-websocket-accept",
    "sec-websocket-extensions",
    "sec-websocket-key",
    "sec-websocket-protocol",
    "sec-websocket-version",
    "transfer-encoding",
    "upgrade",
})
_NORMAL: Final = 1000
_GOING_AWAY: Final = 1001
_PROTOCOL_ERROR: Final = 1002
_INTERNAL_ERROR: Final = 1011
_CLEAN: Final = frozenset({_NORMAL, _GOING_AWAY})
_APPLICATION_CODES: Final = range(3000, 5000)
_MAX_PING: Final = 125


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class MessageRoute:
    """One message of a direction that carries several: its frame, its codec and model codec, and what tells it apart.

    A received text message among several JSON ones is the one whose body discriminator reads its `tag`. A sent value
    takes the message whose `type` comes first in its class's MRO (its own class, else its nearest base), so a string
    takes the `utf8` message and bytes the `bytes` one; then a mapping, such as a TypedDict's, the message whose `tag`
    it holds under `key`; and any other value the JSON message with neither.
    """

    frame: Literal["text", "binary"] = "text"
    codec: Literal["json", "utf8", "bytes"] = "json"
    encoder: OutboundModelCodec | None = None
    decoder: InboundModelCodec[object] | None = None
    tag: str | None = None
    type: builtins.type | None = None
    key: str | None = None


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ChannelPlan(Generic[SendT, RecvT]):
    """Everything fixed about one generated WebSocket helper: its identity, handshake call, and messages.

    A message's codec is `json`, decoded or encoded by the message's schema, `utf8` text, `bytes`, or `none` for a
    direction that carries no message; its frame is the kind every message of that direction uses. A direction of
    several messages lists them in its routes instead, and the received text messages among them are told apart by the
    string `discriminator` reads from their JSON.
    """

    helper_id: str
    operation: OperationRef
    call: OperationPlan[object]
    fingerprint: str
    send_codec: Literal["json", "utf8", "bytes", "none"] = "json"
    send_frame: Literal["text", "binary"] = "text"
    encoder: OutboundModelCodec | None = None
    receive_codec: Literal["json", "utf8", "bytes", "none"] = "json"
    receive_frame: Literal["text", "binary"] = "text"
    decoder: InboundModelCodec[RecvT] | None = None
    subprotocols: tuple[str, ...] = ()
    send_routes: tuple[MessageRoute, ...] = ()
    receive_routes: tuple[MessageRoute, ...] = ()
    discriminator: BodySelector | None = None


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Message(Generic[T_co]):
    """One message a session received: its decoded data, its frame kind, its sequence from 1, and its raw bytes.

    Neither the data nor the raw bytes appear in the representation.
    """

    data: T_co = field(repr=False)
    frame: Literal["text", "binary"]
    sequence: int
    raw: bytes = field(repr=False)


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PingReceipt:
    """The answer to an explicit ping: how many seconds its pong took."""

    latency: float


@dataclass(frozen=True, slots=True, kw_only=True)
class _Limits(HelperLimits):
    """The effective WebSocket limits, session limits, and call options of one connect."""

    open_timeout: float | None
    idle_timeout: float | None
    max_message_bytes: int | None
    ping_interval: float | None
    pong_timeout: float | None


def _limits(
    core: ClientCore | AsyncClientCore,
    plan: ChannelPlan[SendT, RecvT],
    ws_options: object,
    options: object,
) -> _Limits:
    """Check the call's option types and merge each limit: the call's, the client's helper defaults, the kind's.

    An idle timeout neither layer sets is the call's merged native read timeout, and a message size neither sets is
    left to HTTPX2.
    """
    request, kinds = core.helper_layers(plan.helper_id, "ws_options", ws_options, WSOptions, options)
    return _Limits(
        open_timeout=layered(kinds, "open_timeout", 5.0),
        idle_timeout=layered(kinds, "idle_timeout", core.call_settings(request, plan.call).timeout.read),
        max_message_bytes=layered(kinds, "max_message_bytes", None),
        ping_interval=layered(kinds, "ping_interval", 20.0),
        pong_timeout=layered(kinds, "pong_timeout", 20.0),
        total_timeout=layered(kinds, "total_timeout", None),
        options=request,
        clock=core.clock,
    )


def _message_size(limits: _Limits) -> dict[str, int]:
    """Return the message size limit as HTTPX2's keyword, or nothing, so that HTTPX2's own default applies."""
    return {} if (size := limits.max_message_bytes) is None else {"max_message_size_bytes": size}


def _checked_headers(headers: HeadersView) -> None:
    """Refuse a header the WebSocket handshake itself writes, before anything is sent."""
    for name in dict(headers.items()):
        if name.lower() in _MANAGED:
            raise ConfigurationError(field_path=("headers", name), reason="managed")


def _upgrade(subprotocols: tuple[str, ...]) -> Mapping[str, str]:
    """Return the upgrade headers of one handshake, with a fresh key and the offered subprotocols in order."""
    headers = {
        "Connection": "Upgrade",
        "Upgrade": "websocket",
        "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode("ascii"),
        "Sec-WebSocket-Version": "13",
    }
    if subprotocols:
        headers["Sec-WebSocket-Protocol"] = ", ".join(subprotocols)
    return headers


def _selected(info: ResponseInfo) -> str | None:
    """Return the subprotocol a handshake's 101 response selected, or None."""
    return info.headers.get("sec-websocket-protocol")


def _negotiated(offered: tuple[str, ...], info: ResponseInfo) -> None:
    """Refuse a 101 that selected no subprotocol the helper offered, or selected one it did not offer."""
    selected = _selected(info)
    if (selected is None and offered) or (selected is not None and selected not in offered):
        raise APIConnectionError(reason="negotiation_failed")


def _routes(
    codec: Literal["json", "utf8", "bytes", "none"],
    frame: Literal["text", "binary"],
    encoder: OutboundModelCodec | None = None,
    decoder: InboundModelCodec[object] | None = None,
) -> tuple[MessageRoute, ...]:
    """Return the one message of a direction as its route, or none for a direction that carries no message."""
    if codec == "none":
        return ()
    return (MessageRoute(frame=frame, codec=codec, encoder=encoder, decoder=decoder),)


def _classes(route: MessageRoute) -> tuple[type, ...]:
    """Return the classes of the values a sent message carries by class."""
    match route.codec:
        case "utf8":
            return (str,)
        case "bytes":
            return (bytes, bytearray)
        case _:
            pass
    return () if route.type is None else (route.type,)


def _tag_value(value: object) -> object:
    """Return a sent tag as the JSON value it is written as: an enum member's value, else the value itself."""
    return value.value if isinstance(value, Enum) else value


def _sent_route(routes: tuple[MessageRoute, ...], value: object) -> MessageRoute:
    """Return the message a sent value takes: the only one, else as `MessageRoute` tells them apart."""
    if not routes:
        msg = "The channel sends no message"
        raise TypeError(msg)
    if len(routes) == 1:
        return routes[0]
    kind = type(value)
    classes = [(item, _classes(item)) for item in routes]
    found = next((item for base in kind.__mro__ for item, kinds in classes if base in kinds), None)
    mapping = cast("Mapping[str, object]", value) if isinstance(value, Mapping) else None
    if found is None and mapping is not None:
        found = next(
            (item for item in routes if item.key is not None and _tag_value(mapping.get(item.key)) == item.tag), None
        )
    if found is None:
        found = next((item for item in routes if item.codec == "json" and item.type is None and item.key is None), None)
    if found is None:
        msg = f"No message of the channel carries a {kind.__name__}"
        raise TypeError(msg)
    return found


def _encoded(route: MessageRoute, value: object) -> str | bytes:
    """Return a value as a sent message: text for a text frame, else bytes."""
    data: str | bytes
    match route.codec:
        case "json":
            assert route.encoder is not None
            data = route.encoder.encode(value)
        case "utf8" if isinstance(value, str):
            data = value
        case "bytes" if isinstance(value, (bytes, bytearray)):
            data = bytes(value)
        case _:
            msg = f"A {route.codec} message cannot carry a {type(value).__name__}"
            raise TypeError(msg)
    if route.frame == "text" and isinstance(data, bytes):
        return data.decode("utf-8")
    return data


def _utf8(value: object) -> bytes | None:
    """Return a string as strict UTF-8, or None for another value or a string with a lone surrogate."""
    if not isinstance(value, str):
        return None
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError:
        return None


def _reason(value: str) -> str:
    """Return a received close reason cut to at most 123 UTF-8 bytes."""
    return value.encode("utf-8")[:MAX_CLOSE_REASON].decode("utf-8", "ignore")


class _Sockets(Generic[SendT, RecvT]):
    """What the synchronous and asyncio sessions share: the plan, the limits, the state, and the message codecs."""

    __slots__ = (
        "_call",
        "_closed",
        "_frames",
        "_info",
        "_limits",
        "_lock",
        "_plan",
        "_received",
        "_receiving",
        "_sends",
        "_sent",
        "_session",
        "_state",
    )

    def __init__(
        self,
        plan: ChannelPlan[SendT, RecvT],
        limits: _Limits,
        session: OperationSession,
        info: ResponseInfo,
        call: LogicalCallContext,
    ) -> None:
        """Start an open session on the connection a 101 handed over."""
        super().__init__()
        self._plan = plan
        self._sends = plan.send_routes or _routes(plan.send_codec, plan.send_frame, encoder=plan.encoder)
        received = plan.receive_routes or _routes(
            plan.receive_codec, plan.receive_frame, decoder=cast("InboundModelCodec[object] | None", plan.decoder)
        )
        self._frames: Mapping[str, tuple[MessageRoute, ...]] = {
            kind: tuple(item for item in received if item.frame == kind) for kind in ("text", "binary")
        }
        self._limits = limits
        self._session = session
        self._info = info
        self._call = call
        self._lock = threading.Lock()
        self._receiving = threading.Lock()
        self._state = SessionState.OPEN
        self._closed: tuple[int | None, str, bool] = (None, "", False)
        self._sent = 0
        self._received = 0

    @override
    def __repr__(self) -> str:
        """Name the helper, the state, and the selected subprotocol, never a message or a URL."""
        return (
            f"{type(self).__name__}(helper_id={self._plan.helper_id!r}, state={self._state.value!r}, "
            f"subprotocol={self.subprotocol!r})"
        )

    @property
    def response(self) -> ResponseInfo:
        """Return the metadata of the handshake's 101 response."""
        return self._info

    @property
    def subprotocol(self) -> str | None:
        """Return the subprotocol the server selected, or None."""
        return _selected(self._info)

    @property
    def progress(self) -> ProtocolProgress:
        """Return the messages sent and received so far."""
        return MappingProxyType({"messages_sent": self._sent, "messages_received": self._received})

    def _stamped(self, error: ErrorT) -> ErrorT:
        """Give a failure of the session the helper's context, the handshake call's measurements, and its 101."""
        if isinstance(error, HELPER_ERRORS):
            error.helper_id = self._plan.helper_id
            error.operation = self._plan.operation
        return self._call.snapshot_error(error).with_info(self._info)

    def _lost(self, error: BaseException) -> APIConnectionError:
        """Return a failure of the HTTPX2 session, such as its network error, as the session's lost connection."""
        return self._stamped(APIConnectionError(cause=error))

    def _state_error(self, action: str, state: str | None = None) -> ConfigurationError:
        return self._stamped(state_error(self._plan.helper_id, action, self._state.value if state is None else state))

    def _close_error(self) -> WebSocketClosedError:
        code, reason, clean = self._closed
        return self._stamped(WebSocketClosedError(code=code, reason=reason, clean=clean))

    def _closing(self) -> WebSocketClosedError:
        """Return the refusal of a send or ping on a connection already closing, before the session read its end."""
        return self._stamped(WebSocketClosedError(code=None, reason="", clean=False))

    def _usable(self, action: str) -> None:
        """Refuse an action once the session ended: the server's closure again, else the state it ended in."""
        if (state := self._state) is SessionState.OPEN:
            return
        if state is SessionState.ENDED:
            raise self._close_error()
        raise self._state_error(action)

    def _enter_receive(self) -> None:
        """Take the session's one receive, refusing a concurrent one and an ended session."""
        if not self._receiving.acquire(blocking=False):
            msg = "receive"
            raise self._state_error(msg, "receiving")
        try:
            self._usable("receive")
        except BaseException:
            self._receiving.release()
            raise

    def _closed_here(self) -> bool:
        """Return whether this session's own close ended it, which a wait in progress learns only afterwards."""
        return self._state is SessionState.CLOSED

    def _ending(self, state: SessionState) -> bool:
        """Leave the open state for an end once; return whether this call ended it."""
        with self._lock:
            if self._state is not SessionState.OPEN:
                return False
            self._state = state
            return True

    def _peer(self, closed: WebSocketDisconnect, connection: ConnectionState) -> SDKError:
        """Return what a received closure means: a message over the limit, or the server's closure.

        HTTPX2 closes with 1009 itself before reporting a message over the limit, so the closure is this end's own then.
        The code is kept as a plain int, as wsproto reports the codes it knows as `CloseReason` members.
        """
        if connection is ConnectionState.LOCAL_CLOSING:
            return self._stamped(ProtocolDataError(reason="too_large", cause=closed))
        code = operator.index(closed.code)
        self._closed = (code, _reason(closed.reason), code in _CLEAN)
        return self._close_error()

    def _payload(self, value: object) -> str | bytes:
        """Return a value's message, refusing a value no message's codec carries."""
        chosen: MessageRoute | None = None
        try:
            chosen = _sent_route(self._sends, value)
            return _encoded(chosen, value)
        except request_errors(None if chosen is None else chosen.encoder) as error:
            raise self._stamped(request_failure(("message",), cause=error)) from None

    def _message(self, event: Event) -> Message[RecvT]:
        """Return a received message decoded as declared, raising DecodeError for one that is not."""
        self._received += 1
        if text := isinstance(event, TextMessage):
            data = event.data.encode("utf-8")
        else:
            binary: BytesMessage = cast("BytesMessage", event)
            data = bytes(binary.data)
        kind: Literal["text", "binary"] = "text" if text else "binary"
        if not (members := self._frames[kind]):
            raise self._decode_error(data, "type")
        chosen = members[0] if len(members) == 1 else self._routed(members, data)
        value: object = data
        match chosen.codec:
            case "json":
                codec = chosen.decoder
                assert codec is not None
                try:
                    value = codec.decode(data)
                except codec.errors as error:
                    raise self._decode_error(data, codec_condition(codec, error), error) from None
            case "utf8":
                value = cast("TextMessage", event).data
            case _:
                pass
        return Message(data=cast("RecvT", value), frame=kind, sequence=self._received, raw=data)

    def _routed(self, members: tuple[MessageRoute, ...], data: bytes) -> MessageRoute:
        """Return the JSON message whose tag a received body's discriminator reads, raising DecodeError for none."""
        selector = self._plan.discriminator
        assert selector is not None
        if isinstance(found := route(data, selector), Unrouted):
            raise self._decode_error(data, found.reason, found.cause)
        _, key = found
        if (chosen := next((item for item in members if item.tag == key), None)) is None:
            raise self._decode_error(data, "value")
        return chosen

    def _decode_error(
        self,
        data: bytes,
        condition: Literal["missing", "null", "type", "value", "malformed"],
        cause: BaseException | None = None,
    ) -> DecodeError:
        """Return the decode failure of a message, keeping at most the message limit or 64 KiB of its bytes."""
        body, truncated = bounded_body(data, self._limits.max_message_bytes)
        return self._stamped(
            DecodeError(
                reason=condition,
                location=("message", self._received),
                body_bytes=body,
                truncated=truncated,
                cause=cause,
            )
        )

    @staticmethod
    def _close_code(error: BaseException) -> int:
        """Return the code a failure closes the connection with: going away for a closed client or a timed out wait."""
        if isinstance(error, DecodeError) and error.direction == "response":
            return _PROTOCOL_ERROR
        if is_client_closed(error) or is_phase_timeout(error):
            return _GOING_AWAY
        return _INTERNAL_ERROR

    def _phase_timeout(self, timeout: float | None) -> Exception:
        """Return what stops the call when its deadline passed, else the expiry of a read wait's own timeout.

        A wait without a timeout of its own ended at the deadline: by the client's clock, or by the real time it
        measured when it began when that clock lags behind.
        """
        if (halt := self._call.expired()) is not None:
            return halt
        if timeout is None and self._call.deadline is not None:
            return self._stamped(APITimeoutError(reason="deadline_exceeded"))
        return self._stamped(APITimeoutError(reason="phase_timeout"))

    def _ended_as(self, error: Exception) -> tuple[SessionState, int, str, BaseException | None]:
        """Return how a failure or a received closure ends the session: its state, close code and reason, and error.

        The server's closure is answered with its code and reason, and only one that was not normal is a failure.
        """
        if isinstance(error, WebSocketClosedError):
            return SessionState.ENDED, error.code or _NORMAL, error.reason, None if error.clean else error
        return SessionState.FAILED, self._close_code(error), "", error

    def _undelivered(self, error: Exception) -> APIConnectionError:
        """Return how a send in progress ended: a message that may have gone is undelivered and never sent again."""
        return self._stamped(APIConnectionError(reason="delivery_unknown", cause=error))

    def _wait(self, cap: float | None) -> float | None:
        """Return how long a native wait may block: the earlier of a cap and the session's deadline, never negative."""
        capped = None if cap is None else Budget.after(cap, clock=self._call.settings.clock)
        deadline = earliest(self._call.deadline, capped)
        return None if deadline is None else max(0.0, deadline.remaining())

    def _checked_close(self, code: object, reason: object) -> None:
        """Refuse a close code a client may not send, or a reason that is not at most 123 bytes of strict UTF-8."""
        if type(code) is not int or (code not in _CLEAN and code not in _APPLICATION_CODES):
            raise self._stamped(ConfigurationError(field_path=("code",), reason="invalid_value"))
        if (encoded := _utf8(reason)) is None or len(encoded) > MAX_CLOSE_REASON:
            raise self._stamped(ConfigurationError(field_path=("reason",), reason="invalid_value"))

    def _checked_ping(self, payload: object) -> None:
        if not isinstance(payload, bytes) or len(payload) > _MAX_PING:
            raise self._stamped(ConfigurationError(field_path=("payload",), reason="invalid_value"))


@final
class _Stream(NetworkStream):
    """A handed-over connection that HTTPX2's synchronous session releases only once no read of it is in progress.

    HTTPX2 closes the connection while its reader may still wait in a read on another thread, which closing a socket
    does not wake on Linux, so the read would take the bytes of the connection that reuses its descriptor. Closing
    shuts the socket down instead, which ends the read, waits for it, and only then closes; a later read ends at once.
    """

    __slots__ = ("_closed", "_idle", "_reads", "_stream")

    def __init__(self, stream: NetworkStream) -> None:
        self._stream = stream
        self._idle = threading.Condition()
        self._reads = 0
        self._closed = False

    @override
    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        with self._idle:
            reading = not self._closed
            self._reads += reading
        try:
            return self._stream.read(max_bytes, timeout) if reading else b""
        finally:
            with self._idle:
                self._reads -= reading
                self._idle.notify_all()

    @override
    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._stream.write(buffer, timeout)

    @override
    def close(self) -> None:
        with self._idle:
            if self._closed:
                return
            self._closed = True
        if isinstance(connection := self._stream.get_extra_info("socket"), socket.socket):
            with suppress(OSError):
                socket.socket.shutdown(connection, socket.SHUT_RDWR)
            with self._idle:
                _ = self._idle.wait_for(lambda: not self._reads)
        self._stream.close()


@final
class WebSocketSession(_Sockets[SendT, RecvT], Closing):
    """A synchronous WebSocket session: send typed messages, and receive them or iterate over them.

    The session owns its connection until it closes or fails; the connection belongs to the HTTP client's pool, which
    closes it with the client. One receive runs at a time, beside sends, which HTTPX2 writes one at a time. A closure by
    the server ends iteration when it was normal; `receive` raises WebSocketClosedError either way. After a failure or
    `close()` every step raises ConfigurationError, and iteration after `close()` stops. Closing a client that created
    its HTTP client closes its open sessions first.
    """

    __slots__ = ("_held", "_native", "_response")

    def __init__(  # noqa: PLR0913, PLR0917
        self,
        plan: ChannelPlan[SendT, RecvT],
        limits: _Limits,
        session: OperationSession,
        response: RawResponse,
        call: LogicalCallContext,
        upgraded: httpx2.Response,
        held: set[Callable[[], None]],
    ) -> None:
        """Take the handed-over handshake and run an HTTPX2 session on its connection, held open by the client."""
        super().__init__(plan, limits, session, response.info, call)
        self._response = response
        self._held = held
        self._native = _Native(
            _Stream(upgraded.extensions["network_stream"]),
            **_message_size(limits),
            queue_size=0,
            keepalive_ping_interval_seconds=limits.ping_interval,
            keepalive_ping_timeout_seconds=limits.pong_timeout,
            response=upgraded,
        ).__enter__()
        held.add(self.close)

    def _shut(self, code: int, reason: str = "") -> None:
        """Close the HTTPX2 session with a code and a reason and wait for its threads."""
        self._held.discard(self.close)
        native = self._native
        native.close(code, reason)
        native.__exit__(None, None, None)

    def _end(self, error: Exception, action: str) -> Exception:
        """End the session at a failure or a received closure, or report the end another step reached first."""
        state, code, reason, failure = self._ended_as(error)
        if not self._ending(state):
            return self._state_error(action)
        try:
            self._shut(code, reason)
        finally:
            finished(self._response, failure)
        return error

    def send(self, value: SendT) -> None:
        """Send one whole message; a message that may have gone is final."""
        data = self._payload(value)
        self._usable("send")
        self._call.check()
        try:
            if isinstance(data, str):
                self._native.send_text(data)
            else:
                self._native.send_bytes(data)
        except Exception as error:  # noqa: BLE001
            closing = isinstance(error, LocalProtocolError)
            raise self._closing() if closing else self._end(self._undelivered(error), "send") from None
        self._sent += 1

    def receive(self) -> Message[RecvT]:
        """Return the next message, waiting at most the idle timeout for it."""
        self._enter_receive()
        try:
            return self._receive()
        finally:
            self._receiving.release()

    def _receive(self) -> Message[RecvT]:
        self._call.check()
        native = self._native
        try:
            event = native.receive(self._wait(self._limits.idle_timeout))
        except TimeoutError:
            raise self._end(self._phase_timeout(self._limits.idle_timeout), "receive") from None
        except WebSocketDisconnect as closed:
            raise self._end(self._peer(closed, native.connection.state), "receive") from None
        except Exception as error:  # noqa: BLE001
            raise self._end(self._lost(error), "receive") from None
        try:
            return self._message(event)
        except DecodeError as error:
            del event
            raise self._end(error.with_traceback(None), "receive") from None

    def ping(self, payload: bytes = b"") -> PingReceipt:
        """Send a ping, beside any send, and wait at most the pong timeout for its pong.

        An empty payload asks HTTPX2 for a random one, so pings sent at once never share one.
        """
        self._checked_ping(payload)
        self._usable("ping")
        self._call.check()
        started = time.monotonic()
        try:
            pong = self._native.ping(payload)
        except Exception as error:  # noqa: BLE001
            closing = isinstance(error, LocalProtocolError)
            raise self._closing() if closing else self._end(self._lost(error), "ping") from None
        if not pong.wait(self._wait(timeout := self._limits.pong_timeout)):
            raise self._end(self._phase_timeout(timeout), "ping")
        return PingReceipt(latency=time.monotonic() - started)

    @override
    def close(self, code: int = 1000, reason: str = "") -> None:
        """Close with a code and a reason; closing again does nothing."""
        self._checked_close(code, reason)
        if self._ending(SessionState.CLOSED):
            try:
                self._shut(code, reason)
            finally:
                self._response.close()

    def __iter__(self) -> Self:
        """Iterate over the messages."""
        return self

    def __next__(self) -> Message[RecvT]:
        """Return the next message; a normal closure, the server's or this session's own, ends the iteration."""
        if self._closed_here():
            raise StopIteration
        try:
            return self.receive()
        except WebSocketClosedError as closed:
            if closed.clean:
                raise StopIteration from None
            raise
        except ConfigurationError:
            if self._closed_here():
                raise StopIteration from None
            raise


@final
class AsyncWebSocketSession(_Sockets[SendT, RecvT]):
    """An asyncio WebSocket session, with the synchronous session's contract, open for the block of its connect.

    The HTTPX2 session runs in the task that entered the block, since its task group must end there; tasks the block
    starts may use and close the session. Cancelling a receive's task leaves the session usable, as HTTPX2 queues whole
    messages; a cancelled send or ping fails the session, since a message may be half written.
    """

    __slots__ = ("_native", "_response")

    def __init__(  # noqa: PLR0913, PLR0917
        self,
        plan: ChannelPlan[SendT, RecvT],
        limits: _Limits,
        session: OperationSession,
        response: AsyncRawResponse,
        call: LogicalCallContext,
        upgraded: httpx2.Response,
    ) -> None:
        """Take the handed-over handshake and prepare an HTTPX2 session on its connection."""
        super().__init__(plan, limits, session, response.info, call)
        self._response = response
        self._native = _AsyncNative(
            upgraded.extensions["network_stream"],
            **_message_size(limits),
            keepalive_ping_interval_seconds=limits.ping_interval,
            keepalive_ping_timeout_seconds=limits.pong_timeout,
            response=upgraded,
        )

    @asynccontextmanager
    async def _opened(self) -> AsyncGenerator[Self, None]:
        """Run the HTTPX2 session for one block in the caller's task, then close the session.

        The block's own failure, an exit such as SystemExit too, leaves it as raised, not in the group HTTPX2's task
        group wraps it in; a failure of HTTPX2's background tasks, which cancels the block, leaves it as the session's
        lost connection, and any other exit, such as the task's cancellation, leaves as it came.
        """
        escaped: BaseException | None = None
        try:
            async with self._native:
                try:
                    yield self
                except BaseException as error:
                    escaped = error
                    raise
        except BaseException as exited:
            if getattr(exited, "exceptions", None) != (escaped,):
                if not isinstance(exited, Exception):
                    raise
                escaped = self._lost(exited)
        finally:
            with anyio.CancelScope(shield=True):
                await self.aclose()
        if escaped is not None:
            raise escaped

    async def _shut(self, code: int, reason: str = "") -> None:
        """Close the HTTPX2 session with a code and a reason; leaving the block ends its tasks."""
        with anyio.CancelScope(shield=True):
            await self._native.close(code, reason)

    async def _end(self, error: Exception, action: str) -> Exception:
        """End the session at a failure or a received closure, or report the end another step reached first."""
        state, code, reason, failure = self._ended_as(error)
        if not self._ending(state):
            return self._state_error(action)
        try:
            await self._shut(code, reason)
        finally:
            with anyio.CancelScope(shield=True):
                await afinished(self._response, failure)
        return error

    async def send(self, value: SendT) -> None:
        """Send one whole message; a message that may have gone is final."""
        data = self._payload(value)
        self._usable("send")
        self._call.check()
        try:
            await (self._native.send_text(data) if isinstance(data, str) else self._native.send_bytes(data))
        except Exception as error:  # noqa: BLE001
            closing = isinstance(error, LocalProtocolError)
            raise self._closing() if closing else await self._end(self._undelivered(error), "send") from None
        except BaseException:
            _ = await self._end(self._state_error("send"), "send")
            raise
        self._sent += 1

    async def receive(self) -> Message[RecvT]:
        """Return the next message, waiting at most the idle timeout for it."""
        self._enter_receive()
        try:
            return await self._receive()
        finally:
            self._receiving.release()

    async def _receive(self) -> Message[RecvT]:
        self._call.check()
        native = self._native
        try:
            event = await native.receive(self._wait(self._limits.idle_timeout))
        except TimeoutError:
            raise await self._end(self._phase_timeout(self._limits.idle_timeout), "receive") from None
        except WebSocketDisconnect as closed:
            raise await self._end(self._peer(closed, native.connection.state), "receive") from None
        except Exception as error:  # noqa: BLE001
            raise await self._end(self._lost(error), "receive") from None
        try:
            return self._message(event)
        except DecodeError as error:
            del event
            raise await self._end(error.with_traceback(None), "receive") from None

    async def ping(self, payload: bytes = b"") -> PingReceipt:
        """Send a ping, beside any send, and wait at most the pong timeout for its pong."""
        self._checked_ping(payload)
        self._usable("ping")
        self._call.check()
        started = time.monotonic()
        try:
            pong = await self._native.ping(payload)
            with anyio.move_on_after(self._wait(timeout := self._limits.pong_timeout)) as waited:
                await pong.wait()
        except Exception as error:  # noqa: BLE001
            closing = isinstance(error, LocalProtocolError)
            raise self._closing() if closing else await self._end(self._lost(error), "ping") from None
        except BaseException:
            _ = await self._end(self._state_error("ping"), "ping")
            raise
        if waited.cancelled_caught:
            raise await self._end(self._phase_timeout(timeout), "ping")
        return PingReceipt(latency=time.monotonic() - started)

    async def aclose(self, code: int = 1000, reason: str = "") -> None:
        """Close with a code and a reason; closing again does nothing."""
        self._checked_close(code, reason)
        if self._ending(SessionState.CLOSED):
            try:
                await self._shut(code, reason)
            finally:
                await self._response.aclose()

    def __aiter__(self) -> Self:
        """Iterate over the messages."""
        return self

    async def __anext__(self) -> Message[RecvT]:
        """Return the next message; a normal closure, the server's or this session's own, ends the iteration."""
        if self._closed_here():
            raise StopAsyncIteration
        try:
            return await self.receive()
        except WebSocketClosedError as closed:
            if closed.clean:
                raise StopAsyncIteration from None
            raise
        except ConfigurationError:
            if self._closed_here():
                raise StopAsyncIteration from None
            raise


def connect_socket(
    core: ClientCore,
    plan: ChannelPlan[SendT, RecvT],
    arguments: tuple[object, ...],
    *,
    ws_options: object = None,
    options: object = None,
) -> WebSocketSession[SendT, RecvT]:
    """Open a helper's WebSocket in a session of its own, returning once its handshake got a valid 101."""
    limits = _limits(core, plan, ws_options, options)
    session = new_session(limits)
    response, call, upgraded = core.open_socket(
        plan.call,
        arguments,
        _upgrade(plan.subprotocols),
        options=limits.options,
        session=session,
        open_timeout=limits.open_timeout,
        check=_checked_headers,
        accept=partial(_negotiated, plan.subprotocols),
    )
    return WebSocketSession(plan, limits, session, response, call, upgraded, core.sockets)


@asynccontextmanager
async def aconnect_socket(
    core: AsyncClientCore,
    plan: ChannelPlan[SendT, RecvT],
    arguments: tuple[object, ...],
    *,
    ws_options: object = None,
    options: object = None,
) -> AsyncGenerator[AsyncWebSocketSession[SendT, RecvT], None]:
    """Open a helper's WebSocket with asyncio for one block, entered once its handshake got a valid 101.

    The session runs in the task that enters the block and closes when it leaves.
    """
    limits = _limits(core, plan, ws_options, options)
    session = new_session(limits)
    response, call, upgraded = await core.open_socket(
        plan.call,
        arguments,
        _upgrade(plan.subprotocols),
        options=limits.options,
        session=session,
        open_timeout=limits.open_timeout,
        check=_checked_headers,
        accept=partial(_negotiated, plan.subprotocols),
    )
    opened = AsyncWebSocketSession(plan, limits, session, response, call, upgraded)
    async with opened._opened():  # pyright: ignore[reportPrivateUsage]  # noqa: SLF001
        yield opened
