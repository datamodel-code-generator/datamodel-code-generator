"""Shared Pydantic import constants for model modules, and the class whose values each Pydantic scalar class holds.

``model/pydantic_v2/imports.py`` exports each constant under its name. The parser, which imports no output backend,
reads ``SCALAR_CLASS_IMPORTS`` (``parser/_type_overrides.py:written_classes``).
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Final

from datamodel_code_generator.imports import Import

if TYPE_CHECKING:
    from collections.abc import Mapping

IMPORT_ANYURL = Import.from_full_path("pydantic.AnyUrl")
IMPORT_FIELD = Import.from_full_path("pydantic.Field")
IMPORT_AWARE_DATETIME = Import.from_full_path("pydantic.AwareDatetime")
IMPORT_NAIVE_DATETIME = Import.from_full_path("pydantic.NaiveDatetime")
IMPORT_PAST_DATETIME = Import.from_full_path("pydantic.PastDatetime")
IMPORT_FUTURE_DATETIME = Import.from_full_path("pydantic.FutureDatetime")
IMPORT_PAST_DATE = Import.from_full_path("pydantic.PastDate")
IMPORT_FUTURE_DATE = Import.from_full_path("pydantic.FutureDate")
IMPORT_CONSTR = Import.from_full_path("pydantic.constr")
IMPORT_STRING_CONSTRAINTS = Import.from_full_path("pydantic.StringConstraints")
IMPORT_CONINT = Import.from_full_path("pydantic.conint")
IMPORT_CONFLOAT = Import.from_full_path("pydantic.confloat")
IMPORT_CONDECIMAL = Import.from_full_path("pydantic.condecimal")
IMPORT_CONBYTES = Import.from_full_path("pydantic.conbytes")
IMPORT_POSITIVE_INT = Import.from_full_path("pydantic.PositiveInt")
IMPORT_NEGATIVE_INT = Import.from_full_path("pydantic.NegativeInt")
IMPORT_NON_POSITIVE_INT = Import.from_full_path("pydantic.NonPositiveInt")
IMPORT_NON_NEGATIVE_INT = Import.from_full_path("pydantic.NonNegativeInt")
IMPORT_POSITIVE_FLOAT = Import.from_full_path("pydantic.PositiveFloat")
IMPORT_NEGATIVE_FLOAT = Import.from_full_path("pydantic.NegativeFloat")
IMPORT_NON_NEGATIVE_FLOAT = Import.from_full_path("pydantic.NonNegativeFloat")
IMPORT_NON_POSITIVE_FLOAT = Import.from_full_path("pydantic.NonPositiveFloat")
IMPORT_STRICT_INT = Import.from_full_path("pydantic.StrictInt")
IMPORT_STRICT_FLOAT = Import.from_full_path("pydantic.StrictFloat")
IMPORT_STRICT_STR = Import.from_full_path("pydantic.StrictStr")
IMPORT_STRICT_BOOL = Import.from_full_path("pydantic.StrictBool")
IMPORT_STRICT_BYTES = Import.from_full_path("pydantic.StrictBytes")

SCALAR_CLASS_IMPORTS: Final[Mapping[str, tuple[Import, ...]]] = MappingProxyType({
    "int": (
        IMPORT_STRICT_INT,
        IMPORT_CONINT,
        IMPORT_POSITIVE_INT,
        IMPORT_NEGATIVE_INT,
        IMPORT_NON_NEGATIVE_INT,
        IMPORT_NON_POSITIVE_INT,
    ),
    "float": (
        IMPORT_STRICT_FLOAT,
        IMPORT_CONFLOAT,
        IMPORT_POSITIVE_FLOAT,
        IMPORT_NEGATIVE_FLOAT,
        IMPORT_NON_NEGATIVE_FLOAT,
        IMPORT_NON_POSITIVE_FLOAT,
    ),
    "str": (IMPORT_STRICT_STR, IMPORT_CONSTR, IMPORT_STRING_CONSTRAINTS),
    "bytes": (IMPORT_STRICT_BYTES, IMPORT_CONBYTES),
    "bool": (IMPORT_STRICT_BOOL,),
    "decimal": (IMPORT_CONDECIMAL,),
    "date": (IMPORT_PAST_DATE, IMPORT_FUTURE_DATE),
    "datetime": (IMPORT_AWARE_DATETIME, IMPORT_NAIVE_DATETIME, IMPORT_PAST_DATETIME, IMPORT_FUTURE_DATETIME),
})
"""The Pydantic classes the type manager writes for a builtin scalar or a logical class, by the class their values are.

They are the strict classes of ``--strict-types``, the ``con*`` calls and the ``StringConstraints`` of constrained
types, the classes of one zero bound, and the classes of ``--output-date-class`` and ``--output-datetime-class``.
"""
