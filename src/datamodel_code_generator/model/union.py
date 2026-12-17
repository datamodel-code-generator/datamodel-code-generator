"""Union type model generators.

Provides classes for generating union type aliases for GraphQL union types.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from datamodel_code_generator._python_syntax import comment_safe
from datamodel_code_generator.imports import (
    IMPORT_TYPE_ALIAS,
    IMPORT_TYPE_ALIAS_TYPE,
    IMPORT_UNION,
    Import,
)
from datamodel_code_generator.model import DataModel
from datamodel_code_generator.model import DataModelFieldBase as DataModelFieldBase
from datamodel_code_generator.model.base import UNDEFINED as UNDEFINED

if TYPE_CHECKING:
    from typing_extensions import Unpack

    from datamodel_code_generator._requirements import PydanticConstruct
    from datamodel_code_generator.model.base import DataModelArguments


class _DataTypeUnionBase(DataModel):
    """Base class for GraphQL union types with shared __init__ logic."""

    FORMAT_DESCRIPTION_AS_DOCSTRING: ClassVar[bool] = False

    def __init__(self, **arguments: Unpack[DataModelArguments]) -> None:
        """Initialize GraphQL union type."""
        arguments["description"] = comment_safe(arguments.get("description"))
        super().__init__(**arguments)


class DataTypeUnion(_DataTypeUnionBase):
    """GraphQL union using TypeAlias annotation for Python 3.10+ (Name: TypeAlias = Union[...])."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "UnionTypeAliasAnnotation.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (
        IMPORT_TYPE_ALIAS,
        IMPORT_UNION,
    )


class DataTypeUnionTypeBackport(_DataTypeUnionBase):
    """GraphQL union using TypeAliasType for Python 3.10-3.11 (Name = TypeAliasType("Name", Union[...]))."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "UnionTypeAliasType.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (
        IMPORT_TYPE_ALIAS_TYPE,
        IMPORT_UNION,
    )


class DataTypeUnionTypeStatement(_DataTypeUnionBase):
    """GraphQL union using type statement for Python 3.12+ (type Name = Union[...])."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "UnionTypeStatement.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_UNION,)
    _PYDANTIC_FORM: ClassVar[PydanticConstruct | None] = "pydantic.type_statement"
