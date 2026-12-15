"""End-to-end coverage for the uniqueItems paths a union keeps and the paths a child model already owns."""

from __future__ import annotations

from typing import TYPE_CHECKING

from datamodel_code_generator import DataModelType, Formatter, InputFileType
from tests.main.conftest import run_generate_and_assert

if TYPE_CHECKING:
    from pathlib import Path

UNIQUE_ARRAY = {"type": "array", "uniqueItems": True}
UNIQUE_STRINGS = {"type": "array", "uniqueItems": True, "items": {"type": "string"}}


def _unique_values_model() -> dict[str, object]:
    return {"type": "object", "properties": {"values": UNIQUE_STRINGS}}


def test_main_jsonschema_unique_items_union_branch_shapes(output_file: Path) -> None:
    """Keep a union's uniqueItems path only where every branch that may take an array has it.

    A `true` branch, a `$ref` to a false schema, an allOf of strings, a const outside its enum and an item tail each
    decide whether a branch can take the array.
    """
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "$defs": {"Never": False},
        "properties": {
            "anything": {"anyOf": [True, UNIQUE_ARRAY]},
            "never": {"anyOf": [{"$ref": "#/$defs/Never"}, UNIQUE_ARRAY]},
            "text": {"anyOf": [{"allOf": [{"type": "string"}]}, UNIQUE_ARRAY]},
            "conflict": {"anyOf": [{"const": 1, "enum": [2]}, UNIQUE_ARRAY]},
            "tail": {
                "anyOf": [
                    {"type": "array", "prefixItems": [{"type": "string"}], "items": UNIQUE_ARRAY},
                    {"type": "array", "prefixItems": [{"type": "string"}], "items": UNIQUE_ARRAY},
                ]
            },
        },
    }
    run_generate_and_assert(
        input_=schema,
        output=output_file,
        input_file_type=InputFileType.JsonSchema,
        input_filename="unique_items_union_branch_shapes.json",
        output_model_type=DataModelType.PydanticV2BaseModel,
        generate_schema_validators=True,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
    )


def test_main_jsonschema_unique_items_owned_by_child_models(output_file: Path) -> None:
    """Leave a uniqueItems path to the child model that checks it, through unions, tuples, lists and aliases.

    Three list branches share their child path; a recursive root model takes no array; a fixed-length tuple keeps
    the path of each position; a holder's additional-values path names fewer input names than its child under
    --allow-population-by-field-name and is still the child's.
    """
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "Tags": _unique_values_model(),
            "Labels": _unique_values_model(),
            "Marks": _unique_values_model(),
            "Nested": {"anyOf": [{"type": "string"}, {"$ref": "#/$defs/Nested"}]},
            "Codes": {"allOf": [UNIQUE_ARRAY, {"uniqueItems": True}], "items": {"type": "string"}},
            "Holder": {
                "type": "object",
                "properties": {
                    "groups": {
                        "anyOf": [
                            {"type": "array", "items": {"$ref": "#/$defs/Tags"}},
                            {"type": "array", "items": {"$ref": "#/$defs/Labels"}},
                            {"type": "array", "items": {"$ref": "#/$defs/Marks"}},
                        ]
                    },
                    "nested": {
                        "anyOf": [{"type": "array", "items": {"$ref": "#/$defs/Tags"}}, {"$ref": "#/$defs/Nested"}]
                    },
                    "pair": {"type": "array", "items": {"$ref": "#/$defs/Tags"}, "minItems": 2, "maxItems": 2},
                    "codes": {"$ref": "#/$defs/Codes"},
                    "choice": {
                        "anyOf": [
                            {"type": "object", "properties": {"flag": True, "entries": UNIQUE_ARRAY}},
                            {"type": "object", "properties": {"entries": UNIQUE_ARRAY}},
                        ]
                    },
                    "bags": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"my-field": {"type": "string"}, "other": UNIQUE_ARRAY},
                            "additionalProperties": UNIQUE_ARRAY,
                        },
                    },
                },
            },
        },
    }
    run_generate_and_assert(
        input_=schema,
        output=output_file,
        input_file_type=InputFileType.JsonSchema,
        input_filename="unique_items_owned_by_child_models.json",
        output_model_type=DataModelType.PydanticV2BaseModel,
        generate_schema_validators=True,
        use_tuple_for_fixed_length_arrays=True,
        allow_population_by_field_name=True,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
    )
