"""JSON reading: whether the library of an output model reads a JSON value as the type a format selects for it.

The function reads only its arguments: the output model's ``ModelType``, a JSON type and the name of a Python type.
"""

from __future__ import annotations

from itertools import product
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

from datamodel_code_generator.reference import ModelType

if TYPE_CHECKING:
    from collections.abc import Mapping

_MSGSPEC_REFUSED: Final[Mapping[tuple[str, str], str]] = MappingProxyType({
    **dict.fromkeys(product(("integer", "number"), ("str", "time")), ""),
    **dict.fromkeys(product(("integer", "number"), ("datetime", "timedelta")), " without strict=False"),
    ("string", "int"): " without strict=False",
})
"""The JSON types and the types ``msgspec.json.decode`` reads no such value as, each with when."""


def refused_json_value(model_type: ModelType, json_type: str, written: str) -> str | None:
    """Say that the library reads no value of ``json_type`` as the type ``written``; None where it reads them."""
    if model_type is not ModelType.MSGSPEC or (when := _MSGSPEC_REFUSED.get((json_type, written))) is None:
        return None
    return f"msgspec does not read a JSON {json_type}{when} as the {written}"
