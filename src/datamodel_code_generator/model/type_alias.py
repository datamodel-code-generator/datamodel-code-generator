"""Type alias model generators.

Provides classes for generating type aliases using different Python syntax:
TypeAlias annotation, TypeAliasType, and type statement (Python 3.12+).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from typing_extensions import override

from datamodel_code_generator.imports import (
    IMPORT_ANNOTATED,
    IMPORT_TYPE_ALIAS,
    IMPORT_TYPE_ALIAS_TYPE,
    Import,
)
from datamodel_code_generator.model import DataModel
from datamodel_code_generator.types import chain_as_tuple

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from datamodel_code_generator._requirements import PydanticConstruct
    from datamodel_code_generator.model._decisions.hashability import SetItemHash
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType


class TypeAliasBase(DataModel):
    """Base class for all type alias implementations."""

    IS_ALIAS: ClassVar[bool] = True
    SUPPORTS_GENERIC_BASE_CLASS: ClassVar[bool] = False
    SUPPORTS_ANNOTATED_CONSTRAINTS: ClassVar[bool] = True
    ANNOTATED_CONSTRAINTS_CONTEXT: ClassVar[object | None] = None
    DOCSTRING_INDENT: ClassVar[int] = 0
    FIELD_DOCSTRING_INDENT: ClassVar[int] = 0
    _FREEZES_FIELD_RENDER_PLANS: ClassVar[bool] = True
    """A field that renders from a plan (Pydantic's) writes the alias from its frozen plan; others build none."""
    _WRITES_REFERENCE_ALIAS_TYPE: ClassVar[bool] = False
    """Whether an alias whose value is another model or alias is a ``TypeAliasType`` too."""

    @override
    def _class_hash(self, generic_base_config: Mapping[str, Any] | None) -> SetItemHash:
        """Return ``alias``: the values of a type alias are those of its type, which a set item is read as."""
        return "alias"

    @property
    def writes_evaluated_alias(self) -> bool:
        """Return whether the alias is written ``Name: TypeAlias = value``, so its name is the value at runtime."""
        return False

    @property
    @override
    def imports(self) -> tuple[Import, ...]:
        """Get imports including Annotated if needed."""
        imports = super().imports
        if self.fields and (self.fields[0].annotated or self.fields[0].field):
            imports = chain_as_tuple(imports, (IMPORT_ANNOTATED,))

        return imports


def _alias_value(data_type: DataType) -> tuple[TypeAliasBase, DataModelFieldBase] | None:
    """Return the type alias ``data_type`` names with the field that holds its value, or None for no alias with one."""
    if (
        (reference := data_type.reference) is None
        or not isinstance(alias := reference.source, TypeAliasBase)
        or not alias.fields
    ):
        return None
    return alias, alias.fields[0]


def _alias_links(data_type: DataType) -> Iterator[tuple[Reference, TypeAliasBase, DataType]]:
    """Yield the aliases ``data_type`` names alone, one after another, with the reference naming each and its value.

    The value is the type of the alias's field, or for the fieldless alias ``--reuse-model`` makes of a duplicate, its
    base: the alias it reuses. The links end at a type that names no such alias or one already passed; a reader stops
    where its own rule does.
    """
    seen: set[int] = set()
    while (
        (reference := data_type.reference) is not None
        and isinstance(alias := reference.source, TypeAliasBase)
        and (alias.fields or alias.base_classes)
        and id(alias) not in seen
    ):
        seen.add(id(alias))
        data_type = alias.fields[0].data_type if alias.fields else alias.base_classes[0]
        yield reference, alias, data_type


class TypeAlias(TypeAliasBase):
    """TypeAlias annotation for Python 3.10+ (Name: TypeAlias = type)."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "TypeAliasAnnotation.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_TYPE_ALIAS,)
    IS_EVALUATED_ALIAS: ClassVar[bool] = True
    """Whether the name is the value itself at runtime, so a name of the value None is None."""

    @property
    @override
    def writes_evaluated_alias(self) -> bool:
        """Return ``IS_EVALUATED_ALIAS``: every alias of the class is written ``Name: TypeAlias = value``."""
        return self.IS_EVALUATED_ALIAS


class TypeAliasTypeBackport(TypeAliasBase):
    """TypeAliasType for Python 3.10-3.11 (Name = TypeAliasType("Name", type))."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "TypeAliasType.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_TYPE_ALIAS_TYPE,)
    DEFERS_RECURSIVE_TYPE_HINT: ClassVar[bool] = True
    _WRITES_REFERENCE_ALIAS_TYPE: ClassVar[bool] = True

    def _aliases_reference(self) -> bool:
        """Return whether the alias's value is another model or alias."""
        return bool(self.fields) and self.fields[0].data_type.reference is not None

    @override
    def _pydantic_constructs(self) -> Iterator[tuple[PydanticConstruct, str | None]]:
        """Also yield an alias of another model or alias: Pydantic resolves it inside a model from 2.10 on."""
        yield from super()._pydantic_constructs()
        if self._WRITES_REFERENCE_ALIAS_TYPE and self._aliases_reference():
            yield "pydantic.model_type_alias", None


class TypeStatement(TypeAliasBase):
    """Type statement for Python 3.12+ (type Name = type).

    Note: Python 3.12+ type statements use deferred evaluation,
    so forward references don't need to be quoted.
    """

    TEMPLATE_FILE_PATH: ClassVar[str] = "TypeStatement.jinja2"
    _WRITES_REFERENCE_ALIAS_TYPE: ClassVar[bool] = True
    _PYDANTIC_FORM: ClassVar[PydanticConstruct | None] = "pydantic.type_statement"
