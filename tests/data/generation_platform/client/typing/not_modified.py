"""Type the results of operations declaring a 304 as optional, and keep a redirect's result the model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pets.protocols import CacheResult
from pets.responses import Response
from pets.types.default import GetItemResponse, GetMovedResponse
from typing_extensions import assert_type

if TYPE_CHECKING:
    from pets import AsyncClient, Client


def results(client: Client) -> None:
    """Check optional results of a declared 304 and the model of a declared redirect in synchronous views."""
    assert_type(client.default.get_item(), GetItemResponse)
    assert_type(client.default.with_response.get_item(), Response[GetItemResponse])
    assert_type(client.default.get_moved(), GetMovedResponse)
    assert_type(client.protocols.item.fetch(), CacheResult[GetItemResponse])
    item = client.default.get_item()
    if item is not None:
        assert_type(item.name, str)


async def results_async(client: AsyncClient) -> None:
    """Check optional results of a declared 304 in asynchronous views."""
    assert_type(await client.default.get_item(), GetItemResponse)
    assert_type(await client.default.with_response.get_item(), Response[GetItemResponse])
