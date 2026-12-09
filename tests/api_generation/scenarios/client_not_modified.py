"""Call operations that declare a 304 or a redirect through generated clients."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from tests.api_generation.support.client_runtime import Exchange, arecord, json_response, raw_response, record, run

if TYPE_CHECKING:
    from types import ModuleType


class _Info(Protocol):
    status_code: int


class _Viewed(Protocol):
    """A call's response view: its decoded data and its metadata."""

    data: object
    info: _Info


class _Fetched(Protocol):
    """A cache helper's result: where it came from, its response and its data."""

    source: str
    response: _Info
    data: object


def _described(response: _Viewed) -> str:
    """Summarize a call's response: its status and its data."""
    return f"{response.info.status_code} {response.data!r}"


def declared_not_modified(package: ModuleType, lines: list[str]) -> None:
    """Return None for a declared 304, also one declared with content or configured too, and the model for a 200."""
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        exchange.respond(json_response(200, {"name": "current"}, etag='"v1"'))
        record(lines, "200", api.default.get_item)
        exchange.respond(raw_response(304, etag='"v1"'))
        record(lines, "304", api.default.get_item)
        exchange.respond(raw_response(304, etag='"v1"'))
        record(lines, "304 with response", lambda: _described(api.default.with_response.get_item()))
        exchange.respond(raw_response(304))
        record(lines, "304 declared with content", api.default.get_stale)
        exchange.respond(raw_response(304))
        record(lines, "304 declared and configured", api.default.get_configured)
    run(lambda: _async_declared_not_modified(package, exchange, lines))


async def _async_declared_not_modified(package: ModuleType, exchange: Exchange, lines: list[str]) -> None:
    """Return None for a declared 304 and the model for a 200 through the asynchronous client."""
    async with exchange.async_client() as http, package.AsyncClient(http_client=http) as api:
        exchange.respond(json_response(200, {"name": "current"}, etag='"v1"'))
        await arecord(lines, "async 200", api.default.get_item)
        exchange.respond(raw_response(304, etag='"v1"'))
        await arecord(lines, "async 304", api.default.get_item)


def declared_redirects(package: ModuleType, lines: list[str]) -> None:
    """Keep raising for a declared redirect, an exact one or a range, as for any final status that is no result."""
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        exchange.respond(raw_response(302, location="https://api.example.com/item"))
        record(lines, "declared 302", api.default.get_moved)
        exchange.respond(raw_response(307, location="https://api.example.com/item"))
        record(lines, "declared 3XX", api.default.get_redirected)
        exchange.respond(raw_response(304))
        record(lines, "undeclared 304", api.default.get_redirected)


def cache_not_modified(package: ModuleType, lines: list[str]) -> None:
    """Revalidate a cached representation of an operation declaring a 304, which the cache answers from its entry."""
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        stale = {"etag": '"v1"', "cache-control": "max-age=0"}
        exchange.respond(json_response(200, {"name": "cached"}, **stale))
        record(lines, "fetch", lambda: _fetched(api.protocols.item.fetch()))
        exchange.respond(raw_response(304, b"", None, **stale))
        record(lines, "revalidated", lambda: _fetched(api.protocols.item.fetch()))


def _fetched(result: _Fetched) -> str:
    """Summarize a cache result: where it came from, its status and its data."""
    return f"{result.source} {result.response.status_code} {result.data!r}"
