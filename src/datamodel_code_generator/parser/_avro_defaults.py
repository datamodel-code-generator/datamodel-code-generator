"""The configuration an Avro schema's conversion reads from the parser that converts it.

An Avro file (``AvroParser``) and an Avro schema an AsyncAPI document embeds (``AsyncAPIParser``) are converted with
the same configuration: whether the output writes the logical defaults it would convert at all, and the parser that
writes them in the form their fields' final types take (``defaults.write_converted_defaults_in_final_types``).
Kept apart from the converter so that a parser reading documents that may embed Avro does not load the converter until
it meets an Avro schema.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, TypedDict

from datamodel_code_generator.imports import Import
from datamodel_code_generator.parser._passes._shared import register_runtime_expression
from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

if TYPE_CHECKING:
    from collections.abc import Callable

    from datamodel_code_generator.python_literal import PythonRuntimeExpression


class AvroConverterOptions(TypedDict):
    """The arguments of an Avro schema converter that configure its defaults for the parser's output."""

    convert_logical_defaults: bool
    register_runtime_expression: Callable[[], None] | None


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
            convert_logical_defaults=self.data_model_type.SUPPORTS_DESERIALIZED_DEFAULT_VALUES,
            register_runtime_expression=partial(register_runtime_expression, self),
        )
