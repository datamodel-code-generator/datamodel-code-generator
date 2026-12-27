"""Runtime symbols that end-to-end fixtures import into generated models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar

_T = TypeVar("_T")


class StrEnum(str):  # noqa: FURB189  # The mapped target intentionally has string semantics.
    """A target-independent stand-in for an explicitly mapped schema type."""

    __slots__ = ()


def Literal_aliased(cls: _T) -> _T:
    """Return a class unchanged, under the name that an alias of ``typing.Literal`` would take."""
    return cls


@dataclass
class Decimal:
    """An amount of money, named like the standard-library class that is written as a string."""

    units: int = 0
    nanos: int = 0


@dataclass
class UUID:
    """An identifier in two halves, named like the standard-library class that is written as a string."""

    high: int = 0
    low: int = 0
