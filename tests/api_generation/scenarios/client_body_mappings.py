"""Call generated clients with an object body given as the JSON object it sends, and with the model it decodes to."""

from __future__ import annotations

from collections import UserDict
from functools import partial
from operator import attrgetter
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

from tests.api_generation.support.client_runtime import (
    Exchange,
    arecord,
    json_response,
    raw_response,
    record,
    request_body,
    run,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

_JSON: Final = "application/json"
_SENT: Final = {
    "owner": {"since": "2021-03-04", "email": "a@example.com"},
    "pet-tag": "calm",
    "birthDate": "2020-01-02",
    "name": "Mimi",
}
"""A pet's JSON object with its members out of the model's field order, an aliased one and a nested object."""
_CREATED: Final = {"id": 1, "name": "Mimi"}


def mapping_matches_model(package: ModuleType, lines: list[str]) -> None:
    """Send a JSON object body given as a mapping as the model it decodes to, also an optional one that takes null.

    A TypedDict body is a mapping itself, which is sent as given.
    """
    exchange = Exchange(lines)
    model = request_body(package, "createPet", _JSON, _SENT)
    replaced = request_body(package, "replacePet", None, _SENT)
    with exchange.client() as http, package.Client(http_client=http) as api:
        exchange.respond(json_response(201, _CREATED))
        record(lines, "model", lambda: api.default.create_pet(body=model, media_type=_JSON))
        exchange.respond(json_response(201, _CREATED))
        record(lines, "mapping", lambda: api.default.create_pet(body=_SENT, media_type=_JSON))
        exchange.respond(json_response(201, _CREATED))
        record(lines, "mapping proxy", lambda: api.default.create_pet(body=MappingProxyType(_SENT), media_type=_JSON))
        exchange.respond(json_response(201, _CREATED))
        record(lines, "user dict", lambda: api.default.create_pet(body=UserDict(_SENT), media_type=_JSON))
        exchange.respond(raw_response(204))
        record(lines, "optional model", lambda: api.default.replace_pet(petId=1, body=replaced))
        exchange.respond(raw_response(204))
        record(lines, "optional mapping", lambda: api.default.replace_pet(petId=1, body=_SENT))
        exchange.respond(raw_response(204))
        record(lines, "optional null", lambda: api.default.replace_pet(petId=1, body=None))
    run(lambda: _async_mapping(package, exchange, lines))


async def _async_mapping(package: ModuleType, exchange: Exchange, lines: list[str]) -> None:
    """Send a mapping body through the asynchronous client."""
    async with exchange.async_client() as http, package.AsyncClient(http_client=http) as api:
        exchange.respond(json_response(201, _CREATED))
        await arecord(lines, "async mapping", lambda: api.default.create_pet(body=_SENT, media_type=_JSON))


def _refused(exchange: Exchange, lines: list[str], label: str, call: Callable[[], object]) -> None:
    """Record a call with an answer queued for it; a call refused before sending leaves the answer unused."""
    exchange.respond(json_response(201, _CREATED))
    record(lines, label, call)
    exchange.responders.clear()


def _owner(pet: object) -> object:
    """Return the owner model a pet model holds, an item of a TypedDict pet."""
    return pet["owner"] if isinstance(pet, dict) else attrgetter("owner")(pet)


def mapping_refused(package: ModuleType, lines: list[str]) -> None:
    """Refuse before sending a mapping its model's decoding refuses, and one holding a model, which is no JSON object.

    A backend that does not validate takes what its decoding converts, and a TypedDict body is sent as given.
    """
    exchange = Exchange(lines)
    owner = _owner(request_body(package, "createPet", _JSON, _SENT))
    with exchange.client() as http, package.Client(http_client=http) as api:
        for label, body in (
            ("missing name", {"pet-tag": "calm"}),
            ("name not a string", {"name": 5}),
            ("name too long", {"name": "Mimi the cat"}),
            ("birth date not a date", {"name": "Mimi", "birthDate": "soon"}),
            ("owner model", {"name": "Mimi", "owner": owner}),
        ):
            _refused(exchange, lines, label, partial(api.default.create_pet, body=body, media_type=_JSON))
