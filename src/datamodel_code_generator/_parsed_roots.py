"""The record of the schemas a parse walks, which ``--recommend-options`` reads instead of walking a document itself."""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import TYPE_CHECKING, TypeAlias

from datamodel_code_generator._context_scope import context_values

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from datamodel_code_generator.reference import SchemaLocation

ParsedRoot: TypeAlias = tuple[str, "SchemaLocation | None", tuple[str, ...]]
"""A schema the walk parses: its role, where it is, and the key of the model it builds (parameters share one)."""
_PARSED_ROOTS: ContextVar[list[ParsedRoot] | None] = ContextVar("parsed_roots", default=None)


@contextlib.contextmanager
def parsed_roots_recorded() -> Generator[list[ParsedRoot]]:
    """Record the schemas the walk of the generations run inside parses, in the order it parses them."""
    record: list[ParsedRoot] = []
    with context_values({_PARSED_ROOTS: record}):
        yield record


def record_parsed_root(role: str, location: SchemaLocation | None, key: Sequence[str]) -> None:
    """Note a schema the walk parses where a recording runs (``parsed_roots_recorded``)."""
    if (record := _PARSED_ROOTS.get()) is not None:
        record.append((role, location, tuple(key)))
