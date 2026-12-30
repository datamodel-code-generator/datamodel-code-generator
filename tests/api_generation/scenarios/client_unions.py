"""Decode each member of a union: by its required properties, its discriminator, its whole schema, or its variant's."""

from __future__ import annotations

from dataclasses import is_dataclass, replace
from enum import Enum
from typing import TYPE_CHECKING, Any, Final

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

_MEMBERS: Final = (
    ("get_shape", "circle", {"radius": 1}),
    ("get_shape", "square", {"side": 2}),
    ("get_pet", "cat", {"kind": "cat", "lives": 9}),
    ("get_pet", "dog", {"kind": "dog", "good": True}),
    ("get_overlap", "paired", {"x": "s", "y": "t"}),
    ("get_overlap", "single, which the paired schema refuses", {"x": "s"}),
    ("get_holder", "holder circle", {"b": 1, "shape": {"radius": 1}}),
    ("get_holder", "holder square", {"b": 1, "shape": {"side": 2}}),
    ("get_inline", "inline circle", {"b": 1, "shape": {"radius": 1}}),
    ("get_inline", "inline square", {"b": 1, "shape": {"side": 2}}),
    ("get_level", "level 1", {"level": 1, "since": "2024-01-02"}),
    ("get_level", "level 2", {"level": 2, "certified": "2024-01-02T03:04:05Z"}),
    ("get_level", "level named as its schema", {"level": "Basic", "since": "2024-01-02"}),
    ("get_level", "level true is no integer", {"level": True, "since": "2024-01-02"}),
    ("get_rank", "rank 1", {"rank": 1, "since": "2024-01-02"}),
    ("get_rank", "rank 2", {"rank": 2, "certified": "2024-01-02T03:04:05Z"}),
    ("get_switch", "switch on", {"enabled": True, "since": "2024-01-02"}),
    ("get_switch", "switch off", {"enabled": False, "until": "2024-01-02T03:04:05Z"}),
    ("get_switch", "switch 1 is no true", {"enabled": 1, "since": "2024-01-02"}),
    ("get_switch", "switch 0 is no false", {"enabled": 0, "until": "2024-01-02T03:04:05Z"}),
    ("get_mixed", "mixed integer", {"code": 1, "since": "2024-01-02"}),
    ("get_mixed", "mixed boolean", {"code": True, "until": "2024-01-02T03:04:05Z"}),
    ("get_odd", "odd plain", {"kind": "plain", "since": "2024-01-02"}),
    ("get_odd", "odd object", {"kind": {"a": 1}, "until": "2024-01-02T03:04:05Z"}),
    ("get_animal", "animal cat", {"kind": "cat", "born": "2024-01-02"}),
    ("get_animal", "animal dog", {"kind": "dog", "fed": "2024-01-02T03:04:05Z"}),
    ("get_feline", "feline cat", {"kind": "cat", "born": "2024-01-02"}),
    ("get_feline", "feline kitty", {"kind": "kitty", "born": "2024-01-02"}),
    ("get_feline", "feline named as its schema", {"kind": "Feline", "born": "2024-01-02"}),
    ("get_feline", "feline dog", {"kind": "dog", "fed": "2024-01-02T03:04:05Z"}),
    ("get_mapped_feline", "mapped feline cat", {"kind": "cat", "born": "2024-01-02"}),
    ("get_mapped_feline", "mapped feline kitty", {"kind": "kitty", "born": "2024-01-02"}),
    ("get_mapped_feline", "mapped feline dog", {"kind": "dog", "fed": "2024-01-02T03:04:05Z"}),
    ("get_grade", "grade 1", {"grade": 1, "since": "2024-01-02"}),
    ("get_grade", "grade 2", {"grade": 2, "until": "2024-01-02T03:04:05Z"}),
    ("get_grade", "grade '1' is no integer", {"grade": "1", "since": "2024-01-02"}),
)


class _Level(Enum):
    one = 1
    two = 2


_COPIES: Final = (
    ("get_child", "inherited pet c", {"pet": {"kind": "c", "mane": True}, "pets_by_name": {"a": {"kind": "d"}}}),
    ("get_child", "inherited pet d", {"pet": {"kind": "d"}, "pets_by_name": {"b": {"kind": "c", "mane": False}}}),
    ("get_child", "inherited pet of an unknown tag", {"pet": {"kind": "Lion"}, "pets_by_name": {}}),
    ("get_holder", "held Fish", {"pet": {"kind": "Fish", "fins": 2}}),
    ("get_holder", "held Bird", {"pet": {"kind": "Bird"}}),
    ("get_holder", "held null", {"pet": None}),
    ("list_pets", "listed pets", [{"kind": "Cat"}, {"kind": "Dog", "bark": True}]),
)
_SPLIT: Final = ({"radius": 1}, {"side": 2}, {"radius": 1, "id": 4}, {"side": 2, "secret": "s"})
_NULLABLE_PETS: Final = (
    ("pet dog", {"pet": {"kind": "dog", "good": True}}, True),
    ("pet cat", {"pet": {"kind": "cat", "lives": 9}}, True),
    ("pet null", {"pet": None}, True),
    ("no pet", {}, True),
    ("pet of an unknown kind", {"pet": {"kind": "lion"}}, False),
)
_NULLABLE_UNIONS: Final = (
    *_NULLABLE_PETS,
    ("one pet cat", {"one_pet": {"kind": "cat"}}, True),
    ("one pet null", {"one_pet": None}, True),
    ("mapped pet dog", {"mapped_pet": {"kind": "dog"}}, True),
    ("mapped pet null", {"mapped_pet": None}, True),
    ("pets with null", {"pets": [{"kind": "cat"}, None, {"kind": "dog"}]}, True),
    ("pets of an unknown kind", {"pets": [{"kind": "lion"}]}, False),
    ("pets by name with null", {"pets_by_name": {"a": {"kind": "cat"}, "b": None}}, True),
    ("pets by name of an unknown kind", {"pets_by_name": {"a": {"kind": "lion"}}}, False),
    ("pet or name dog", {"pet_or_name": {"kind": "dog"}}, True),
    ("pet or name text", {"pet_or_name": "rex"}, True),
    ("inline pet cat", {"inline_pet": {"kind": "cat"}}, True),
    ("inline pet null", {"inline_pet": None}, True),
    ("inline pet of an unknown kind", {"inline_pet": {"kind": "lion"}}, False),
    ("pet or animal dog", {"pet_or_animal": {"kind": "dog"}}, True),
    ("pet or animal fish", {"pet_or_animal": {"kind": "fish"}}, True),
    ("pet or animal null", {"pet_or_animal": None}, True),
    ("pet or animal of an unknown kind", {"pet_or_animal": {"kind": "lion"}}, False),
    ("maybe pet cat", {"maybe_pet": {"kind": "cat"}}, True),
    ("maybe pet null", {"maybe_pet": None}, True),
    ("maybe pet of an unknown kind", {"maybe_pet": {"kind": "lion"}}, False),
)

_ALLOF_SHAPES: Final = (
    ("shape circle", {"shape": {"kind": "Circle", "radius": 1}}, True),
    ("shape square", {"shape": {"kind": "Square", "side": 2}}, True),
    ("shape null", {"shape": None}, True),
    ("no shape", {}, True),
    ("shape of an unknown kind", {"shape": {"kind": "Triangle"}}, False),
    ("plain shape square", {"plain_shape": {"kind": "Square", "side": 2}}, True),
    ("plain shape of an unknown kind", {"plain_shape": {"kind": "Triangle"}}, False),
    ("named shape circle", {"named_shape": {"kind": "Circle", "name": "c"}}, True),
    ("named shape null", {"named_shape": None}, True),
    ("named shape of an unknown kind", {"named_shape": {"kind": "Triangle", "name": "t"}}, False),
    ("mark dot", {"mark": {"type": "dot", "size": 1}}, True),
    ("mark line", {"mark": {"type": "line", "length": 2}}, True),
    ("mark null", {"mark": None}, True),
    ("mark tagged by its schema name", {"mark": {"type": "Dot"}}, False),
)
_ALLOF_BODIES: Final = (
    ("body circle", {"kind": "Circle", "radius": 1}, True),
    ("body square", {"kind": "Square", "side": 2}, True),
    ("body of an unknown kind", {"kind": "Triangle"}, False),
)
_ALLOF_THINGS: Final = (
    ("thing dog", {"thing": {"kind": "dog", "bark": True}}, True),
    ("thing cat", {"thing": {"kind": "cat", "meow": True}}, True),
    ("thing car", {"thing": {"kind": "car", "wheels": 4}}, True),
    ("thing null", {"thing": None}, True),
    ("thing of an unknown kind", {"thing": {"kind": "lion"}}, False),
)
_ALLOF_SITES: Final = (
    ("site cat", {"site": {"kind": "cat", "meow": True, "name": "a"}}, True),
    ("site dog", {"site": {"kind": "dog", "bark": True, "name": "b"}}, True),
    ("site null", {"site": None}, True),
    ("no site", {}, True),
    ("site of an unknown kind", {"site": {"kind": "lion"}}, False),
)
_ALLOF_INLINE_SITES: Final = (
    ("inline site cat", {"inline_site": {"kind": "cat", "meow": True, "name": "a"}}, True),
    ("inline site dog", {"inline_site": {"kind": "dog", "bark": True, "name": "b"}}, True),
    ("inline site null", {"inline_site": None}, True),
    ("inline site of an unknown kind", {"inline_site": {"kind": "lion"}}, False),
)
_POLYMORPHIC_PETS: Final = (
    ("cat", {"cat": {"petType": "cat", "meow": True}}, True),
    ("cat of an unknown kind", {"cat": {"petType": "lion"}}, False),
)


def unions(package: ModuleType, lines: list[str]) -> None:
    """Read every member of each selected operation's union natively, as the backend's converter tells them apart."""
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        for operation, label, payload in _MEMBERS:
            if (method := getattr(api.default, operation, None)) is not None:
                exchange.respond(json_response(200, payload))
                record(lines, label, method)


def _with_member(body: object, member: _Level) -> object:
    """Return the body with its tag field holding the Enum member."""
    if isinstance(body, dict):
        return {**body, "level": member}
    return replace(body, level=member) if is_dataclass(body) and not isinstance(body, type) else body


def enum_tag_bodies(package: ModuleType, lines: list[str]) -> None:
    """Send bodies of a union whose tag is an Enum member, which selects the variant its value tags."""
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        for member, wire in (
            (_Level.one, {"level": 1, "since": "2024-01-02"}),
            (_Level.two, {"level": 2, "certified": "2024-01-02T03:04:05Z"}),
        ):
            body = _with_member(request_body(package, "createLevel", None, wire), member)
            exchange.respond(raw_response(204))
            record(lines, f"send {member.name}", lambda body=body: api.default.create_level(body=body))


def _split(exchange: Exchange, api: Any, package: ModuleType, payload: dict[str, object]) -> Callable[[], Any]:
    """Queue the shape the server returns without its write-only property, and return the call that sends it."""
    exchange.respond(json_response(200, {key: value for key, value in payload.items() if key != "secret"}))
    return lambda: api.default.shape(body=request_body(package, "shape", None, payload))


def split_unions(package: ModuleType, lines: list[str]) -> None:
    """Send and read each member of a union whose members split into request and response models.

    Each member is told apart by the schema of its own variant, in both execution modes.
    """
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        for payload in _SPLIT:
            record(lines, f"split {payload}", _split(exchange, api, package, payload))
    run(lambda: _async_split_unions(package, lines))


async def _async_split_unions(package: ModuleType, lines: list[str]) -> None:
    exchange = Exchange(lines)
    async with exchange.async_client() as http, package.AsyncClient(http_client=http) as api:
        for payload in _SPLIT:
            await arecord(lines, f"async split {payload}", _split(exchange, api, package, payload))


def copied_unions(package: ModuleType, lines: list[str]) -> None:
    """Read and send the unions that inherited fields, request and response variants, and null members copy.

    Each is told apart by the discriminator its schema declares, a mapped schema name included, and a body field
    whose model requires it despite a schema default is a required argument. Each call's answer is dropped after it.
    """
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        calls = [
            (label, json_response(200, payload), getattr(api.default, operation))
            for operation, label, payload in _COPIES
        ]
        calls.extend(
            (
                f"pet {payload['kind']}",
                json_response(200, payload),
                lambda payload=payload: api.default.create_pet(body=request_body(package, "createPet", None, payload)),
            )
            for payload in ({"kind": "kitty"}, {"kind": "doggo", "bark": False})
        )
        calls.extend((
            ("item without its count", raw_response(204), lambda: api.default.create_item(name="n")),
            ("item with its count", raw_response(204), lambda: api.default.create_item(name="n", count=1)),
        ))
        for label, answer, call in calls:
            exchange.respond(answer)
            record(lines, label, call)
            exchange.responders.clear()


def _rows(
    package: ModuleType,
    lines: list[str],
    rows: tuple[tuple[str, dict[str, object], bool], ...],
    operation: tuple[str, str] = ("createRow", "create_row"),
    sent: object = None,
) -> None:
    """Send each valid row and read it back, and read and build each invalid one, which its converter refuses.

    ``operation`` names the operation that takes and returns the rows, by its id and its method; an invalid row is
    read back beside ``sent``, an empty row by default.
    """
    operation_id, method = operation
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        send = getattr(api.default, method)
        for label, row, valid in rows:
            exchange.respond(json_response(200, row))
            body = row if valid else sent or {}
            record(lines, label, lambda body=body: send(body=request_body(package, operation_id, None, body)))
            if not valid:
                record(lines, f"build {label}", lambda row=row: request_body(package, operation_id, None, row))
            exchange.responders.clear()


def nullable_pets(package: ModuleType, lines: list[str]) -> None:
    """Read and send a nullable discriminated union, each model told apart by the discriminator it declares."""
    _rows(package, lines, _NULLABLE_PETS)


def nullable_unions(package: ModuleType, lines: list[str]) -> None:
    """Read and send discriminated unions beside null, a string or another union, as fields, items and values.

    Each model is told apart by the discriminator of the union it comes from, a named wrapper's included.
    """
    _rows(package, lines, _NULLABLE_UNIONS)


def _kind_rows(unions: tuple[str, ...], kinds: tuple[str, ...]) -> tuple[tuple[str, dict[str, object], bool], ...]:
    """Return a row for each kind in each union, of which only a cow is invalid."""
    return tuple((f"{union} {kind}", {union: {"kind": kind}}, kind != "cow") for union in unions for kind in kinds)


def listed_schemas(package: ModuleType, lines: list[str]) -> None:
    """Read and send a model that one union lists by its name and another by an alias, with the keys of both."""
    _rows(package, lines, _kind_rows(("pet", "guest"), ("lion", "cat", "dog", "cow")))


def merged_listed_schemas(package: ModuleType, lines: list[str]) -> None:
    """Read and send the models of ``listed_schemas`` with every key that ``--merge-shared-variant-tags`` gives them."""
    _rows(package, lines, _kind_rows(("pet", "guest", "patient"), ("lion", "cat", "dog", "puppy", "cow")))


def allof_shapes(package: ModuleType, lines: list[str]) -> None:
    """Read and send discriminated unions an allOf names, nullable or not, beside a property or with a mapping.

    Each variant of the allOf is told apart by the tag of the branch of the union it comes from, also where the
    allOf is the body itself.
    """
    _rows(package, lines, _ALLOF_SHAPES)
    _rows(package, lines, _ALLOF_BODIES, ("createShape", "create_shape"), {"kind": "Circle"})


def allof_things(package: ModuleType, lines: list[str]) -> None:
    """Read and send the variants an allOf distributes over a union whose branch is a discriminated base itself."""
    _rows(package, lines, _ALLOF_THINGS)


def allof_sites(package: ModuleType, lines: list[str]) -> None:
    """Read and send a discriminated union an allOf holds beside another member, as an alias or through an allOf.

    Each variant of the outer allOf is told apart by the tag of the union.
    """
    _rows(package, lines, _ALLOF_SITES)


def allof_nested_sites(package: ModuleType, lines: list[str]) -> None:
    """Read and send a discriminated union that a nested allOf member holds, named or written in place."""
    _rows(package, lines, _ALLOF_SITES)
    _rows(package, lines, _ALLOF_INLINE_SITES)


def allof_polymorphism(package: ModuleType, lines: list[str]) -> None:
    """Read and send a parent that lists its children, each child an allOf over the parent, with reuse_model."""
    _rows(package, lines, _POLYMORPHIC_PETS)
