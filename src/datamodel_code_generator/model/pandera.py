"""Pandera DataFrameModel model generator.

Generates ``pandera.DataFrameModel`` classes for DataFrame schema validation.

Discussed in https://github.com/datamodel-code-generator/datamodel-code-generator/issues/2980.
"""

from __future__ import annotations

from typing import ClassVar, Final

from typing_extensions import override

from datamodel_code_generator.imports import Import
from datamodel_code_generator.model import DataModel, DataModelFieldBase
from datamodel_code_generator.model._constraints import Constraints  # ruff: ignore[typing-only-first-party-import] # needed for pydantic

IMPORT_PANDERA_FIELD = Import.from_full_path("pandera.Field")

_FIELD_COMPARISONS: Final = ("gt", "ge", "lt", "le")


class DataModelField(DataModelFieldBase):
    """DataModelField for pandera DataFrameModel.

    A constrained or an optional column writes ``Field(...)``; pandera takes
    ``nullable=False`` by default, so an optional column declares ``nullable=True``.
    """

    constraints: Constraints | None = None

    @property
    @override
    def field(self) -> str | None:
        """The ``Field(...)`` call the column writes, or None for a plain annotation."""
        kwargs: list[str] = []
        if (constraints := self.constraints) is not None:
            dumped = constraints._exclude_unset_dump  # ruff: ignore[private-member-access]
            kwargs.extend(f"{name}={dumped[name]}" for name in _FIELD_COMPARISONS if name in dumped)
        if self.has_default and (self.represented_default != "None" or not self.strip_default_none):
            kwargs.append(f"default={self.represented_default}")
        if not self.required or self.nullable or self.data_type.is_optional:
            kwargs.append("nullable=True")
        if not kwargs:
            return None
        return f"Field({', '.join(kwargs)})"

    @property
    @override
    def imports(self) -> tuple[Import, ...]:
        """All imports required for this field: its type hint's, then ``Field`` where a call writes."""
        return (*super().imports, IMPORT_PANDERA_FIELD) if self.field else super().imports


class DataFrameModel(DataModel):
    """DataModel implementation for pandera DataFrameModel."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "pandera.jinja2"
    BASE_CLASS: ClassVar[str] = "pandera.DataFrameModel"
