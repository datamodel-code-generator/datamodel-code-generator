"""The configuration an Avro schema's conversion reads from the parser that converts it.

An Avro file (``AvroParser``) and an Avro schema an AsyncAPI document embeds (``AsyncAPIParser``) are converted with
the same configuration: the form of a logical default the output's type for it takes, and the type mappings and type
overrides that keep a default physical. Kept apart from the converter so that a parser reading documents that may
embed Avro does not load the converter until it meets an Avro schema.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypedDict

from datamodel_code_generator._user_keys import class_field_key, class_key, model_type_override
from datamodel_code_generator.imports import Import
from datamodel_code_generator.parser import _schema_documents
from datamodel_code_generator.parser._type_overrides import override_spells_builtin
from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

if TYPE_CHECKING:
    from collections.abc import Callable

    from datamodel_code_generator.python_literal import PythonRuntimeExpression

JsonSchema = dict[str, Any]

_PHYSICAL_DEFAULT_BUILTINS = frozenset({"int", "bytes"})


class AvroConverterOptions(TypedDict):
    """The arguments of an Avro schema converter that configure its defaults for the parser's output."""

    logical_default: Callable[[str, str, str], str | PythonRuntimeExpression]
    convert_logical_defaults: bool
    logical_default_enabled: Callable[[str, Import | None], bool] | None


def _is_physical_default_override(type_override: Import | None) -> bool:
    """Return whether an override writes the physical ``int`` or ``bytes`` of a logical default, alone or with None."""
    return override_spells_builtin(type_override, _PHYSICAL_DEFAULT_BUILTINS)


def _logical_default_expression(kind: str, value: str) -> PythonRuntimeExpression:
    """Build a logical constructor with an import identity that can be aliased."""
    from datamodel_code_generator.python_literal import (  # ruff: ignore[import-outside-top-level]
        PythonRuntimeExpression,
        _isoformat_expression,
        stable_repr,
    )

    if kind == "decimal":
        return PythonRuntimeExpression.from_import_call(Import(from_="decimal", import_="Decimal"), stable_repr(value))
    if kind == "timedelta":
        return PythonRuntimeExpression.from_import_call(
            Import(from_="datetime", import_="timedelta"), f"milliseconds={value}"
        )
    return _isoformat_expression(kind, value)


class AvroConvertingParser(JsonSchemaParser):
    """A parser that converts Avro schemas: an Avro file, or an Avro schema another document embeds."""

    def _avro_converter_options(self) -> AvroConverterOptions:
        """Return the converter arguments that configure Avro defaults for this parser's output."""
        return AvroConverterOptions(
            logical_default=self._logical_default,
            convert_logical_defaults=self.data_model_type.SUPPORTS_DESERIALIZED_DEFAULT_VALUES,
            logical_default_enabled=self._logical_default_enabled
            if self.type_mappings or self._type_override_imports
            else None,
        )

    def _default_type_overrides(self, name: str, schema: JsonSchema, as_root: bool) -> dict[str, Import]:  # ruff: ignore[boolean-type-hint-positional-argument]
        """Resolve default overrides with the existing model and field naming rules."""
        if as_root:
            name, preserve_name = _schema_documents.resolve_root_model_name(self, {"title": name})
        else:
            preserve_name = False
        class_name = self.model_resolver.get_class_name(
            name, unique=False, is_root=as_root, preserve_name=preserve_name
        ).name
        if schema["type"] == "fixed":
            model_overrides = self._model_type_override_imports
            return (
                {"": override}
                if (override := model_type_override(model_overrides, class_name, row="predicted-class-name"))
                else {}
            )
        if class_name not in self._reuse_optimization_context.type_override_model_names:
            return {}
        overrides = {}
        excludes: set[str] = set()
        for field in schema.get("fields", []):
            if not isinstance(field, dict) or not isinstance(field.get("name"), str):
                continue
            field_name, _ = self.model_resolver.get_valid_field_name_and_alias(
                field["name"],
                excludes=excludes,
                model_type=self.field_name_model_type,
                class_name=class_key("predicted", class_name),
            )
            excludes.add(field_name)
            if override := self._type_override_imports.get(class_field_key(class_name, field_name)):
                overrides[field["name"]] = override
        return overrides

    def _logical_default_enabled(self, format_: str, type_override: Import | None = None) -> bool:
        """Keep physical defaults when a mapping replaces the logical representation of a default of ``format_``."""
        if _is_physical_default_override(type_override):
            return False
        if not self.type_mappings:
            return True
        mapped_type = self._get_type_with_mappings("string", format_)
        return mapped_type == self._data_formats["string"][format_] or self._maps_to_str(format_)

    def _maps_to_str(self, format_: str) -> bool:
        """Return whether the backend writes the type the type mappings give a string of ``format_`` as ``str``."""
        return self.data_type_manager.get_data_type(self._get_type_with_mappings("string", format_)).type == "str"

    def _logical_default(self, kind: str, format_: str, value: str) -> str | PythonRuntimeExpression:
        """Keep defaults compatible with the backend's existing mapping of the logical type's ``format_``."""
        if self._maps_to_str(format_):
            return value
        self._register_runtime_expression()
        return _logical_default_expression(kind, value)
