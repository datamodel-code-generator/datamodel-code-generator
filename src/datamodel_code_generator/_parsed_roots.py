"""The record of the schemas a parse walks, which ``--recommend-options`` reads instead of walking a document itself."""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import TYPE_CHECKING, TypeAlias

from datamodel_code_generator._context_scope import context_values

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from datamodel_code_generator._source import YamlValue
    from datamodel_code_generator.reference import SchemaLocation

ParsedRoot: TypeAlias = tuple[str, "SchemaLocation", tuple[str, ...], "YamlValue"]
"""A schema the walk parses: its role, where it is, the key of the model it builds (parameters share one), and the
schema parsed where its document holds none there, as for one converted from another format, else None.

The parse of any schema notes it with role ``schema``, after the role its holder gives it: ``target`` for what a
reference names, ``declared`` for what the AsyncAPI walk reads, ``avro`` for a document converted from Avro.
A root whose type its const decides (row ``const`` or ``legacy-root-const-unread`` of
``JsonSchemaParser._root_type_row``, whether the run reads it or leaves the root any value) is noted again with role
``const-root``.
"""
_PARSED_ROOTS: ContextVar[list[ParsedRoot] | None] = ContextVar("parsed_roots", default=None)


@contextlib.contextmanager
def parsed_roots_recorded() -> Generator[list[ParsedRoot]]:
    record: list[ParsedRoot] = []
    with context_values({_PARSED_ROOTS: record}):
        yield record


def parsed_roots_restarted() -> None:
    if (record := _PARSED_ROOTS.get()) is not None:
        record.clear()


def parsed_roots_recording() -> bool:
    return _PARSED_ROOTS.get() is not None


def record_parsed_root(
    role: str, location: SchemaLocation | None, key: Sequence[str], converted: YamlValue = None
) -> None:
    """Note a schema the walk parses where a recording runs (``parsed_roots_recorded``), if it has a location."""
    if (record := _PARSED_ROOTS.get()) is not None and location is not None:
        record.append((role, location, tuple(key), converted))
