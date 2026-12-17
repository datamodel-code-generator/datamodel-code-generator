"""Scalar type model generator.

Generates type aliases for GraphQL scalar types.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any, ClassVar

from typing_extensions import override

from datamodel_code_generator._user_keys import class_key
from datamodel_code_generator.imports import (
    IMPORT_TYPE_ALIAS,
    IMPORT_TYPE_ALIAS_TYPE,
    Import,
)
from datamodel_code_generator.model.base import UNDEFINED as UNDEFINED
from datamodel_code_generator.model.type_alias import TypeAliasBase
from datamodel_code_generator.python_literal import represent_untrusted_public_type_name

if TYPE_CHECKING:
    from typing_extensions import Unpack

    from datamodel_code_generator._requirements import PydanticConstruct
    from datamodel_code_generator.model.base import DataModelArguments

_INT: str = "int"
_FLOAT: str = "float"
_BOOLEAN: str = "bool"
_STR: str = "str"

DEFAULT_GRAPHQL_SCALAR_TYPE = _STR

DEFAULT_GRAPHQL_SCALAR_TYPES: dict[str, str] = {
    "Boolean": _BOOLEAN,
    "String": _STR,
    "ID": _STR,
    "Int": _INT,
    "Float": _FLOAT,
}


class _DataTypeScalarBase(TypeAliasBase):
    """Base class for GraphQL scalar types with shared __init__ logic."""

    def __init__(self, **arguments: Unpack[DataModelArguments]) -> None:
        """Initialize GraphQL scalar type with Python type mapping."""
        reference = arguments["reference"]
        extra_template_data = arguments.get("extra_template_data") or defaultdict(dict)

        scalar_name = class_key("reference-name", reference)
        if scalar_name not in extra_template_data:
            extra_template_data[scalar_name] = defaultdict(dict)

        py_type = extra_template_data[class_key("original-name", reference)].get(
            "py_type",
            DEFAULT_GRAPHQL_SCALAR_TYPES.get(reference.original_name, DEFAULT_GRAPHQL_SCALAR_TYPE),
        )
        extra_template_data[scalar_name]["py_type"] = py_type

        arguments["extra_template_data"] = extra_template_data
        super().__init__(**arguments)

    @override
    def _builtin_template_data(self) -> dict[str, Any]:
        """Serialize public scalar aliases before built-in templates emit them."""
        template_data = super()._builtin_template_data()
        return {
            **template_data,
            "py_type": represent_untrusted_public_type_name(
                template_data.get("py_type", DEFAULT_GRAPHQL_SCALAR_TYPE), target=self.target_python_version
            ),
        }


class DataTypeScalar(_DataTypeScalarBase):
    """GraphQL scalar using TypeAlias annotation for Python 3.10+ (Name: TypeAlias = type)."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "ScalarTypeAliasAnnotation.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_TYPE_ALIAS,)


class DataTypeScalarTypeBackport(_DataTypeScalarBase):
    """GraphQL scalar using TypeAliasType for Python 3.10-3.11 (Name = TypeAliasType("Name", type))."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "ScalarTypeAliasType.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_TYPE_ALIAS_TYPE,)


class DataTypeScalarTypeStatement(_DataTypeScalarBase):
    """GraphQL scalar using type statement for Python 3.12+ (type Name = type)."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "ScalarTypeStatement.jinja2"
    _PYDANTIC_FORM: ClassVar[PydanticConstruct | None] = "pydantic.type_statement"
