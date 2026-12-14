"""Read OpenAPI 3.1 event streams, which declare no itemSchema, through the stream helpers the client derives.

Each event's data is its text, whatever schema the response names for the whole body; the plain operations read the
same bodies whole.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import httpx2

from tests.api_generation.scenarios.client_streams import _adrained, _Body, _drained, _event
from tests.api_generation.support.client_runtime import Exchange, injected, raw_response, record, run

if TYPE_CHECKING:
    from types import ModuleType

_EVENTS: Final = (
    b"event: delta\ndata: Hel\ndata: lo\nid: 7\nretry: 1500\n\n"
    b': a comment\ndata: {"text": "not decoded"}\n\n'
    b"event: done\ndata: [DONE]\n\n"
)
_CHUNKS: Final = b'data: {"text": "hi"}\n\ndata: not JSON\n\n'


def raw_events(package: ModuleType, lines: list[str]) -> None:
    """Stream each event's data as text, whatever schema or none, then read the same body whole, in both modes."""
    exchange = Exchange(lines)
    exchange.respond(
        raw_response(200, _EVENTS, "text/event-stream"),
        raw_response(200, _EVENTS, "text/event-stream"),
        raw_response(200, _EVENTS, "text/event-stream"),
        raw_response(200, _EVENTS, "text/event-stream"),
    )
    with exchange.client() as http, package.Client(http_client=http) as api:
        protocols = api.protocols.default
        with protocols.stream_chat.open(topic="a") as stream:
            _drained(lines, "string schema", stream)
        _drained(lines, "empty schema", protocols.watch_feed.open())
        _drained(lines, "no schema", protocols.tail_bare.open())
        record(lines, "chat whole", lambda: repr(api.default.stream_chat(topic="a")))
    exchange = Exchange(lines)
    exchange.respond(raw_response(200, _EVENTS, "text/event-stream"))
    run(lambda: _async_raw_events(package, exchange, lines))


async def _async_raw_events(package: ModuleType, exchange: Exchange, lines: list[str]) -> None:
    """Stream each event's data as text through the asyncio client."""
    async with (
        exchange.async_client() as http,
        package.AsyncClient(http_client=http) as api,
        await api.protocols.default.stream_chat.open() as stream,
    ):
        await _adrained(lines, "async string schema", stream)


def open_feed(package: ModuleType, lines: list[str]) -> None:
    """Take the first event of a feed whose body has not ended, then close it, in both modes."""

    def feed() -> _Body:
        return _Body(lines, (b"data: first\n\n", lambda: lines.append("  ! read past the first event"), b"data: x\n\n"))

    exchange = Exchange(lines)
    exchange.respond(
        injected(lambda _: httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=feed()))
    )
    with exchange.client() as http, package.Client(http_client=http) as api:
        stream = api.protocols.default.watch_feed.open()
        lines.append(f"  first {_event(next(stream))}")
        stream.close()
        lines.append("  closed")
    exchange = Exchange(lines)
    exchange.respond(
        injected(lambda _: httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=feed()))
    )
    run(lambda: _async_feed(package, exchange, lines))


async def _async_feed(package: ModuleType, exchange: Exchange, lines: list[str]) -> None:
    """Take the first event of an open feed through the asyncio client, then close it."""
    async with exchange.async_client() as http, package.AsyncClient(http_client=http) as api:
        stream = await api.protocols.default.watch_feed.open()
        lines.append(f"  async first {_event(await anext(stream))}")
        await stream.aclose()
        lines.append("  async closed")


def object_schema_text(package: ModuleType, lines: list[str]) -> None:
    """Give an event's data as text where the response names an object schema, JSON or not."""
    exchange = Exchange(lines)
    exchange.respond(raw_response(200, _CHUNKS, "text/event-stream"))
    with exchange.client() as http, package.Client(http_client=http) as api:
        _drained(lines, "object schema", api.protocols.default.stream_chunks.open())
