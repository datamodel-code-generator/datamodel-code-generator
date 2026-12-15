"""The union an allOf builds over the anyOf and oneOf it holds, as ``JsonSchemaParser.parse_all_of`` builds it.

The parser hands it to ``_all_of_union_type``, where the target bindings read which branch each union model combines.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from datamodel_code_generator.reference import Reference, SchemaLocation
    from datamodel_code_generator.types import DataType


class UnionPart(NamedTuple):
    """One union part of an allOf: the models of its branches, and the site and keyword of the union it parses."""

    site: tuple[SchemaLocation | None, str]
    models: list[Reference]


class AllOfUnion(NamedTuple):
    """The union an allOf builds over its union parts.

    ``models`` are its union models, each with the branches it combines with the shared part, and ``values`` the types
    of its value branches after them.
    """

    parts: list[UnionPart]
    models: list[tuple[DataType, tuple[Reference, ...]]]
    values: list[DataType]
