"""Type the events of 3.1 event streams without an itemSchema as text, and keep each operation's body type."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pets.protocols import AsyncEventStream, EventStream, StreamEvent
from pets.types.default import StreamChatResponse
from typing_extensions import assert_type

if TYPE_CHECKING:
    from pets import AsyncClient, Client


def events(client: Client) -> None:
    """Check that each derived helper yields events whose data is a string."""
    stream = client.protocols.default.stream_chat.open(topic="a")
    assert_type(stream, EventStream[str])
    for event in stream:
        assert_type(event, StreamEvent[str])
        assert_type(event.data, str)
    assert_type(client.protocols.default.watch_feed.open(), EventStream[str])
    assert_type(client.protocols.default.tail_bare.open(), EventStream[str])
    assert_type(client.protocols.default.stream_chunks.open(), EventStream[str])
    assert_type(client.default.stream_chat(), StreamChatResponse)


async def events_async(client: AsyncClient) -> None:
    """Check the asynchronous helper's events."""
    stream = await client.protocols.default.stream_chat.open()
    assert_type(stream, AsyncEventStream[str])
    async for event in stream:
        assert_type(event.data, str)
