"""Reject reading an object schema's field from an event's data, which is text."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pets import Client


def untyped(client: Client) -> None:
    """Reject the data of an object schema's event stream as the object."""
    for event in client.protocols.default.stream_chunks.open():
        text = event.data.text  # error
        del text
