"""Which members of a union msgspec counts as str-like, of which a union holds at most one.

msgspec decodes a union only if it holds at most one member that it decodes from a JSON string: ``str`` (with the str
values of a ``Literal``, which count as the same member), an Enum of str values, ``bytes``, ``bytearray``, the dates and
times, ``UUID`` and ``Decimal``. The msgspec decoding warnings (``parser/_passes/imports.py:_msgspec_member_slots``)
and the decision of ``--merge-msgspec-str-like-union-members`` (``parser/_str_like_unions.py``) walk a union through
``parser/_passes/_shared.py:union_root_members``, read a member through ``types.py:_written_member`` and a leaf
member through ``msgspec_str_like_leaf``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, NamedTuple

from datamodel_code_generator.model._decisions.enum_kind import literal_value_kind
from datamodel_code_generator.types import _leaf_type_path

if TYPE_CHECKING:
    from collections.abc import Hashable, Iterable, Sequence

    from datamodel_code_generator.types import DataType

MSGSPEC_STR_LIKE_TYPES: Final[frozenset[str]] = frozenset({
    "bytes",
    "bytearray",
    "datetime",
    "date",
    "time",
    "timedelta",
    "UUID",
    "Decimal",
})
"""The types besides ``str`` that msgspec decodes from a JSON string, of which a union holds at most one."""

MSGSPEC_DECODED_STANDARD_CLASSES: Final[frozenset[str]] = frozenset({
    "datetime.datetime",
    "datetime.date",
    "datetime.time",
    "datetime.timedelta",
    "uuid.UUID",
    "decimal.Decimal",
    "collections.abc.Mapping",
    "collections.abc.MutableMapping",
})
"""The standard-library classes in a module that msgspec decodes, by the path that classifies them."""

_UNCOUNTED_MODULES: Final[frozenset[str]] = frozenset({"typing", "typing_extensions", "enum"})
"""The modules whose names are forms msgspec reads (``Any``, ``Mapping``) or Enum classes, which it decodes."""

STR: Final = "str"
"""The builtin str, which the str values of a ``Literal`` count as."""


class StrLikeCount(NamedTuple):
    """What a type counts as among the str-like members of a union: by the name it writes and by the class it imports.

    Only the class tells a type written under another name (``datetime_aliased`` beside a field ``datetime``), and only
    the name a class of the user's called like one msgspec decodes.
    """

    written: Hashable
    imported: Hashable


_COUNTED_NAMES: Final = frozenset({STR, *MSGSPEC_STR_LIKE_TYPES})
STR_COUNT: Final = StrLikeCount(STR, STR)
ANY_COUNT: Final = StrLikeCount(None, None)
"""What ``typing.Any`` counts as: no str-like member, but msgspec reads no member after it and refuses none."""


def msgspec_str_like_count(written: str | None, path: str) -> StrLikeCount | None:
    """Return what a type counts as by its written name and its import path, or None when it counts as none."""
    imported = path.rpartition(".")[2] if path in MSGSPEC_DECODED_STANDARD_CLASSES else path.removeprefix("builtins.")
    count = StrLikeCount(*(name if name in _COUNTED_NAMES else None for name in (written, imported)))
    return None if count == ANY_COUNT and path != "typing.Any" else count


def msgspec_refuses_str_like(counts: Iterable[object]) -> bool:
    """Return whether two str-like members of a union differ by their written names, or two by their classes.

    The names count apart from the classes, so a user's class never clashes with a type that only its class tells.
    """
    counted = {count for count in counts if isinstance(count, StrLikeCount)}
    written, imported = ({count[index] for count in counted} - {None} for index in (0, 1))
    return len(written) > 1 or (len(imported) > 1 and ANY_COUNT not in counted)


def msgspec_str_like_leaf(leaf: DataType) -> StrLikeCount | None:
    """Return the str-like member msgspec counts a type that names no model as, or None when it counts as none.

    ``str`` and a ``Literal`` holding a str value count as ``str``. A type with members, or one that writes enum member
    literals, is no leaf.
    """
    if leaf.literals:
        counted = STR_COUNT if any(literal_value_kind(literal) == STR for literal in leaf.literals) else None
    else:
        counted = msgspec_str_like_count(leaf.type, _leaf_type_path(leaf))
    return None if leaf.data_types or leaf.enum_member_literals else counted


def msgspec_custom_class(path: str, *, known: bool) -> bool:
    """Return whether msgspec has no decoder for the class at a classifying path, so a union holds it only beside None.

    Such a class is one the generator knows (``known``) in a module other than typing and enum, outside
    ``MSGSPEC_DECODED_STANDARD_CLASSES``: ``Path``, the ``ipaddress`` classes, ``OrderedDict``, ``deque`` and
    the other collections, ``re.Pattern``. A class the generator does not know (a user's class, ``Fraction``,
    ``Logger``) counts as none: a NewType or an alias of a type msgspec decodes is one too.
    """
    module, dot, _ = path.partition(".")
    return known and bool(dot) and module not in _UNCOUNTED_MODULES and path not in MSGSPEC_DECODED_STANDARD_CLASSES


def merged_str_like_union_message(name: str, members: Sequence[str]) -> str:
    """Describe a union whose str-like members ``--merge-msgspec-str-like-union-members`` wrote as one ``str``."""
    return (
        f"--merge-msgspec-str-like-union-members writes {name} with str in place of its str-like members "
        f"{', '.join(members)}, which a msgspec union holds only one of; the union accepts every string and decodes "
        "it as str, without the formats and constraints of those members."
    )
