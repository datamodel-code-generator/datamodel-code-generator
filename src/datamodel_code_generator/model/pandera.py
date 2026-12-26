"""Pandera DataFrameModel model generator.

Generates pandera.DataFrameModel classes for DataFrame schema validation.
"""

from __future__ import annotations

from typing import ClassVar, Final

from typing_extensions import override

from datamodel_code_generator.imports import Import
from datamodel_code_generator.model import DataModel, DataModelFieldBase
from datamodel_code_generator.model._constraints import Constraints  # ruff: ignore[typing-only-first-party-import] # needed for pydantic
from datamodel_code_generator.python_literal import stable_repr

IMPORT_PANDERA_FIELD = Import.from_full_path("pandera.Field")

_FIELD_COMPARISONS: Final = ("gt", "ge", "lt", "le")


class DataModelField(DataModelFieldBase):
    """DataModelField for Pandera DataFrameModel.

    A constrained or optional column writes Field(...). Pandera treats columns
    as non-nullable by default, so nullable columns explicitly declare that policy.
    """

    constraints: Constraints | None = None

    @property
    @override
    def field(self) -> str | None:
        """Return the Field call for a constrained, aliased, or nullable column."""
        kwargs: list[str] = []
        if self.alias:
            kwargs.append(f"alias={stable_repr(self.alias)}")
        if (constraints := self.constraints) is not None:
            dumped = constraints._exclude_unset_dump  # ruff: ignore[private-member-access]
            kwargs.extend(f"{name}={dumped[name]}" for name in _FIELD_COMPARISONS if name in dumped)
        if self.has_default and (self.represented_default != "None" or not self.strip_default_none):
            kwargs.append(f"default={self.represented_default}")
        if self.required and (self.nullable or self.data_type.is_optional):
            kwargs.append("required=True")
        if not self.required or self.nullable or self.data_type.is_optional:
            kwargs.append("nullable=True")
        if not kwargs:
            return None
        return f"Field({', '.join(kwargs)})"

    @property
    @override
    def imports(self) -> tuple[Import, ...]:
        """Return type imports and the Field import when the column writes a Field call."""
        return (*super().imports, IMPORT_PANDERA_FIELD) if self.field else super().imports


class DataFrameModel(DataModel):
    """DataModel implementation for Pandera DataFrameModel."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "pandera.jinja2"
    BASE_CLASS: ClassVar[str] = "pandera.DataFrameModel"
