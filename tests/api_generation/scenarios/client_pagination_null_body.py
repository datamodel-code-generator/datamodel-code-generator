"""Page through an offset helper whose position is written to a required JSON body that takes null."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.api_generation.scenarios.client_pagination import Harness, adrained, afetched, drained, fetched, user_page
from tests.api_generation.support.client_runtime import Exchange, arecord, record, run

if TYPE_CHECKING:
    from types import ModuleType


def pagination_null_body(package: ModuleType, lines: list[str]) -> None:
    """Send null as the body of the operation and of its helper, which writes the next offset into a body of null."""
    harness = Harness(package)
    exchange = Exchange(lines)
    with exchange.client() as native, package.Client(http_client=native) as api:
        exchange.respond(user_page("1", "2", has_more=True))
        record(lines, "call with a null body", lambda: api.lookups.lookup(body=None))
        exchange.respond(user_page("1", "2", has_more=True), user_page("3", has_more=False))
        drained(lines, "items of a null body", api.protocols.lookups.all.iterate(body=None))
        exchange.respond(user_page("1", "2", has_more=True), user_page("3", has_more=False))
        first = fetched(lines, "first page of a null body", lambda: api.protocols.lookups.all.page(body=None))
        fetched(lines, "next page of a null body", lambda: api.protocols.lookups.all.next_page(first))
    run(lambda: _async_null_body(harness, lines))


async def _async_null_body(harness: Harness, lines: list[str]) -> None:
    """Send null as the body with asyncio, through the operation and through its helper."""
    exchange = Exchange(lines)
    async with exchange.async_client() as native, harness.package.AsyncClient(http_client=native) as api:
        exchange.respond(user_page("1", "2", has_more=True))
        await arecord(lines, "async call with a null body", lambda: api.lookups.lookup(body=None))
        exchange.respond(user_page("1", "2", has_more=True), user_page("3", has_more=False))
        await adrained(lines, "async items of a null body", api.protocols.lookups.all.iterate(body=None))
        exchange.respond(user_page("1", "2", has_more=True), user_page("3", has_more=False))
        first = await afetched(
            lines, "async first page of a null body", lambda: api.protocols.lookups.all.page(body=None)
        )
        await afetched(lines, "async next page of a null body", lambda: api.protocols.lookups.all.next_page(first))
