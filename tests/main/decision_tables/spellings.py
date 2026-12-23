"""The spelling table: one value schema, in every equal spelling and at every position, must decide its payloads alike.

A value (``VALUES``) is the conjunction of two parts, a type and what narrows it. JSON Schema lets an author write that
conjunction in one schema, as ``allOf`` members, beside an ``allOf`` or a ``$ref``, through a reference, or as the only
member of a combinator (``SPELLINGS``), and lets the schema stand as a property, an item, a map value or a union member
(``POSITIONS``). None of that changes its meaning, so a decision that reads one spelling or position in its own way
shows as a model that refuses one of the value's ``valid`` instances or accepts its ``invalid`` one.

The rows of one value and position share a document, each spelling the property ``v`` of an object of its own with
definitions of its own, so one generation reads every spelling. The table is judged under the newest dated preset with
``--read-allof-sites-by-their-schema``, which no preset sets, only: the default output is frozen, with the spellings it
reads apart, and the stored outputs hold it.

The bound: 20 values x 12 spellings x 6 positions, 1,440 rows, each generated for Pydantic v2 and msgspec.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from tests.main.shape_families.families import DIALECT, MSGSPEC, PYDANTIC_V2, REF
from tests.main.shape_families.verdict import Batch, Row

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from typing import TypeAlias

    from tests.main.shape_families.families import Schema

    Define: TypeAlias = Callable[[str, Schema], Schema]
    """Writes a definition of a row under a name of its own and returns the reference to it."""

TABLE: Final = "spellings"
BACKENDS: Final = (PYDANTIC_V2, MSGSPEC)
"""The output model types that check values; TypedDict and standard dataclasses write no constraint."""
OPTIONS: Final = ("--read-allof-sites-by-their-schema",)
"""The options the table is judged with beside the preset."""

_STRING: Final[Schema] = {"type": "string"}
_INTEGER: Final[Schema] = {"type": "integer"}
_ARRAY: Final[Schema] = {"type": "array"}
_MAP: Final[Schema] = {"type": "object", "additionalProperties": _INTEGER}
_OBJECT: Final[Schema] = {"type": "object", "properties": {"a": _STRING}}
_UUID: Final = "12345678-1234-5678-1234-567812345678"
_ASSERTED: Final = ('"format": "uuid"', '"pattern": "^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$"')
"""The one format the values write, and the pattern of its text: the validator asserts no format, so it reads that."""


@dataclass(frozen=True)
class Value:
    """A value schema as the conjunction of two parts, with instances it admits and the one only ``second`` refuses.

    ``together`` is the conjunction in one schema, where the keywords of the parts do not simply stand side by side.
    """

    first: Schema
    second: Schema
    valid: tuple[object, ...]
    invalid: object
    together: Schema | None = None

    @property
    def whole(self) -> Schema:
        """The conjunction written in one schema."""
        return self.together or {**self.first, **self.second}


VALUES: Final[Mapping[str, Value]] = {
    "str-length": Value(_STRING, {"minLength": 3}, ("abc",), "ab"),
    "str-format": Value(_STRING, {"format": "uuid"}, (_UUID,), "zz"),
    "int-minimum": Value(_INTEGER, {"minimum": 3}, (3,), 2),
    "enum": Value(_STRING, {"enum": ["a", "b"]}, ("a",), "c"),
    "enum-narrowed": Value({**_STRING, "enum": ["a", "b", "c"]}, {"enum": ["a", "b"]}, ("a",), "c"),
    "const": Value(_STRING, {"const": "a"}, ("a",), "c"),
    "array-length": Value({**_ARRAY, "items": _STRING}, {"minItems": 2}, (["a", "b"],), ["a"]),
    "array-items": Value(_ARRAY, {"items": _INTEGER}, ([1],), ["a"]),
    "map-count": Value(_MAP, {"minProperties": 2}, ({"a": 1, "b": 2},), {"a": 1}),
    "map-value": Value({"type": "object"}, {"additionalProperties": _INTEGER}, ({"a": 1},), {"a": "x"}),
    "object-required": Value(_OBJECT, {"required": ["a"]}, ({"a": "x"},), {}),
    "object-property": Value(
        _OBJECT,
        {"properties": {"b": _INTEGER}},
        ({"a": "x", "b": 1},),
        {"a": "x", "b": "q"},
        {"type": "object", "properties": {"a": _STRING, "b": _INTEGER}},
    ),
    "nullable-length": Value({"type": ["string", "null"]}, {"minLength": 3}, ("abc", None), "ab"),
    "union-length": Value({"anyOf": [_STRING, _INTEGER]}, {"minLength": 3}, ("abc", 5), "ab"),
    "number-integer": Value({"type": "number"}, _INTEGER, (3,), 3.5),
    "enum-null-unlisted": Value({"type": ["string", "null"]}, {"enum": ["a", "b"]}, ("a",), None),
    "enum-minimum": Value({**_INTEGER, "enum": [1, 2, 3]}, {"minimum": 2}, (2,), 1),
    "enum-pattern": Value({**_STRING, "enum": ["a", "b1"]}, {"pattern": "^[a-z]$"}, ("a",), "b1"),
    "union-union": Value(
        {"anyOf": [_STRING, _INTEGER]},
        {"anyOf": [{**_STRING, "maxLength": 2}, {"type": "boolean"}]},
        ("ab",),
        5,
        {**_STRING, "maxLength": 2},
    ),
    "union-required": Value({"anyOf": [_OBJECT, _INTEGER]}, {"required": ["a"]}, ({"a": "x"}, 5), {}),
}
"""Every value of the table by name: scalars, enums, arrays, maps, objects, nullables and unions, each narrowed."""

SPELLINGS: Final[Mapping[str, Callable[[Value, Define], Schema]]] = {
    "plain": lambda value, _: value.whole,
    "all-of-one": lambda value, _: {"allOf": [value.whole]},
    "all-of-one-described": lambda value, _: {"allOf": [value.whole], "description": "d"},
    "any-of-one": lambda value, _: {"anyOf": [value.whole]},
    "ref": lambda value, define: define("Whole", value.whole),
    "all-of": lambda value, _: {"allOf": [value.first, value.second]},
    "beside-type-member": lambda value, _: {"allOf": [value.first], **value.second},
    "beside-type": lambda value, _: {**value.first, "allOf": [value.second]},
    "ref-sibling": lambda value, define: {**define("Type", value.first), **value.second},
    "beside-ref-member": lambda value, define: {"allOf": [define("Type", value.first)], **value.second},
    "all-of-ref": lambda value, define: {"allOf": [define("Type", value.first), value.second]},
    "all-of-two-refs": lambda value, define: {"allOf": [define("Type", value.first), define("Limit", value.second)]},
}
"""Every way to write the conjunction of a value's two parts, ``plain`` (both in one schema) first."""

POSITIONS: Final[Mapping[str, tuple[Callable[[Schema, Define], Schema], Callable[[object], object]]]] = {
    "property": (lambda schema, _: schema, lambda value: value),
    "definition": (lambda schema, define: define("Definition", schema), lambda value: value),
    "item": (lambda schema, _: {"type": "array", "items": schema}, lambda value: [value]),
    "map-value": (lambda schema, _: {"type": "object", "additionalProperties": schema}, lambda value: {"k": value}),
    "pattern-value": (
        lambda schema, _: {"type": "object", "patternProperties": {"^k": schema}, "additionalProperties": False},
        lambda value: {"k": value},
    ),
    "union-null": (lambda schema, _: {"anyOf": [schema, {"type": "null"}]}, lambda value: value),
}
"""Every position by name: the schema of the property ``v`` that holds a schema there, and its value that holds one."""


def batch(value_name: str, position_name: str) -> Batch:
    """Return the rows of one value at one position, a row per spelling, ``plain`` first."""
    value, (place, instance) = VALUES[value_name], POSITIONS[position_name]
    payloads = tuple({"v": instance(payload)} for payload in (*value.valid, value.invalid))
    definitions: Schema = {}
    rows = []
    for spelling, write in SPELLINGS.items():
        prefix = spelling.title().replace("-", "")

        def define(name: str, schema: Schema, prefix: str = prefix) -> Schema:
            definitions[prefix + name] = schema
            return {"$ref": REF + prefix + name}

        schema = place(write(value, define), define)
        define("Row", {"type": "object", "properties": {"v": schema}, "required": ["v"]})
        params = (("value", value_name), ("spelling", spelling), ("position", position_name))
        rows.append(Row(params, f"{prefix}Row", payloads))
    asserted = json.loads(json.dumps(definitions).replace(*_ASSERTED))
    return Batch(
        TABLE, {"$schema": DIALECT, "$defs": definitions}, tuple(rows), REF, {"$defs": asserted}, options=OPTIONS
    )


DIMENSIONS: Final = (("value", tuple(VALUES)), ("position", tuple(POSITIONS)))
"""The dimensions of a batch, beside the spelling of each row and the backend."""


def batches() -> tuple[Batch, ...]:
    """Return every batch of the table, in the order of its dimensions."""
    return tuple(itertools.starmap(batch, itertools.product(*(values for _, values in DIMENSIONS))))
