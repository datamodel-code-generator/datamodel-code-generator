"""End-to-end coverage for the uniqueItems paths a union keeps and the paths a child model already owns."""

from __future__ import annotations

from typing import TYPE_CHECKING

from datamodel_code_generator import DataModelType, Formatter, InputFileType
from tests.main.conftest import run_generate_and_assert

if TYPE_CHECKING:
    from pathlib import Path

UNIQUE_ARRAY = {"type": "array", "uniqueItems": True}
UNIQUE_STRINGS = {"type": "array", "uniqueItems": True, "items": {"type": "string"}}


def _item_with_parent_rule(name: str) -> dict[str, object]:
    """Return a reference to a root array model beside a parent rule on the path the model checks."""
    return {"allOf": [{"$ref": f"#/$defs/{name}"}], "uniqueItems": True}


def test_main_jsonschema_unique_items_union_branch_shapes(output_file: Path) -> None:
    """Keep a union's uniqueItems path only where every branch that may take an array has it.

    A `true` branch, a `$ref` to a false schema, an allOf of strings, a const outside its enum, a const or enum
    holding an array or an object, a const and enum apart only by a nested `true` against `1`, and an item tail each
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
            "constArray": {"anyOf": [UNIQUE_ARRAY, {"const": [1, 1]}]},
            "enumObject": {
                "anyOf": [
                    {"type": "object", "additionalProperties": UNIQUE_ARRAY},
                    {"enum": [{"x": [1, 1]}]},
                ]
            },
            "nestedBool": {"anyOf": [UNIQUE_ARRAY, {"const": [{"nested": [True]}], "enum": [[{"nested": [1]}]]}]},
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

    Each of `groups`, `nested`, `pair` and `kept` has a parent rule on the path its child root model checks. Three
    list branches share their child path and `nested` has a branch that takes no array, so the holder drops the
    path; `kept` and the two tuple positions go through models that check nothing, so the holder keeps theirs. A
    holder's additional-values path names fewer input names than its child under --allow-population-by-field-name
    and is still the child's. `fixed` is a two-item array of models that check their own values, so each position
    is the child's.
    """
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "Tags": UNIQUE_STRINGS,
            "Labels": UNIQUE_STRINGS,
            "Marks": UNIQUE_STRINGS,
            "Values": {"type": "object", "properties": {"values": UNIQUE_STRINGS}},
            "Nested": {"anyOf": [{"type": "string"}, {"$ref": "#/$defs/Nested"}]},
            "Codes": {"allOf": [UNIQUE_ARRAY, {"uniqueItems": True}], "items": {"type": "string"}},
            "Holder": {
                "type": "object",
                "properties": {
                    "groups": {
                        "anyOf": [
                            {"type": "array", "items": _item_with_parent_rule("Tags")},
                            {"type": "array", "items": _item_with_parent_rule("Labels")},
                            {"type": "array", "items": _item_with_parent_rule("Marks")},
                        ]
                    },
                    "nested": {
                        "anyOf": [
                            {"type": "array", "items": _item_with_parent_rule("Tags")},
                            {"$ref": "#/$defs/Nested"},
                        ]
                    },
                    "pair": {
                        "type": "array",
                        "prefixItems": [_item_with_parent_rule("Tags"), _item_with_parent_rule("Labels")],
                        "minItems": 2,
                        "maxItems": 2,
                    },
                    "kept": {"type": "array", "uniqueItems": True, "items": _item_with_parent_rule("Tags")},
                    "fixed": {"type": "array", "items": {"$ref": "#/$defs/Values"}, "minItems": 2, "maxItems": 2},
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


def test_main_jsonschema_unique_items_owned_by_one_tuple_position(output_file: Path) -> None:
    """Keep a tuple position's rule beside a position whose model checks the rule of its own.

    The first position of `pair` is a model that checks its array, so the holder leaves that path to it. The second
    is a model that checks nothing beside a parent rule, so the holder keeps its path although the path of the
    first has the same length.
    """
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "Tags": UNIQUE_STRINGS,
            "Plain": {"type": "array", "items": {"type": "string"}},
            "Holder": {
                "type": "object",
                "properties": {
                    "pair": {
                        "type": "array",
                        "prefixItems": [{"$ref": "#/$defs/Tags"}, _item_with_parent_rule("Plain")],
                        "minItems": 2,
                        "maxItems": 2,
                    },
                },
            },
        },
    }
    run_generate_and_assert(
        input_=schema,
        output=output_file,
        input_file_type=InputFileType.JsonSchema,
        input_filename="unique_items_owned_by_one_tuple_position.json",
        output_model_type=DataModelType.PydanticV2BaseModel,
        generate_schema_validators=True,
        use_tuple_for_fixed_length_arrays=True,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
    )
