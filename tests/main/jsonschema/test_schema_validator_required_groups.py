"""Check the group rules of if/then/else branches under --generate-schema-validators (#7700, #7701)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pydantic
import pytest
from jsonschema.validators import validator_for

from datamodel_code_generator.model.base import TEMPLATE_DIR
from tests.conftest import assert_output
from tests.main.conftest import DATA_PATH, JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

INPUT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups.json"
READ_ONLY_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_read_only.json"
DOCUMENTS = (
    {"partition": {"partitioning": True, "schemes": [1]}},
    {"partition": {"partitioning": False, "schemes": [1]}},
    {"partition": {"partitioning": True}},
    {"partition": {"schemes": [1]}},
    {"rounds": {"alternating": True}},
    {"rounds": {"alternating": False, "rounds": 1}},
    {"rounds": {"alternating": True, "schemes": [1]}},
    {"rounds": {"rounds": 1}},
    {"direct": {"mode": "a", "x": 1}},
    {"direct": {"mode": "a", "y": 1}},
    {"direct": {"mode": "b", "y": 1}},
    {"direct": {"mode": "b", "x": 1}},
    {"direct": {"y": 1}},
    {"choice": {"kind": "one", "a": 1}},
    {"choice": {"kind": "one", "a": 1, "b": 1}},
    {"choice": {"kind": "one"}},
    {"choice": {"kind": "two", "c": 1}},
    {"choice": {"kind": "two", "a": 1}},
    {"choice": {"a": 1}},
    {"composed": {"on": True, "a": 1, "c": 1, "d": 1}},
    {"composed": {"on": True, "a": 1, "c": 1, "e": 1}},
    {"composed": {"on": True, "a": 1, "c": 1}},
    {"composed": {"on": True, "a": 1, "d": 1}},
    {"composed": {"on": True, "c": 1, "d": 1}},
    {"composed": {"on": True, "a": 1, "b": 1, "c": 1, "d": 1}},
    {"composed": {"on": False, "b": 1}},
    {"forbidden": {"lock": False, "r": 1}},
    {"forbidden": {"p": 1}},
    {"forbidden": {"q": 1}},
    {"forbidden": {"lock": True, "s": 1}},
    {"forbidden": {"lock": True, "r": 1}},
    {"forbidden": {"lock": True}},
    {"unsupported": {"k": True, "a": 1}},
    {"unsupported": {"k": True, "b": 2}},
    {"unsupported": {"k": True, "a": 2, "b": 1}},
    {"unsupported": {"k": True, "a": 2}},
    {"bare": {"a": 1, "b": 1}},
    {"bare": {"a": 1}},
    {"bare": {"b": 1}},
    {"child": {"partitioning": True, "schemes": [1], "label": "l"}},
    {"child": {"partitioning": True, "label": "l"}},
    {"names": {"wire-kind": "a", "wireValue": 1}},
    {"names": {"wire-kind": "a"}},
    {"names": {"wire-kind": "b"}},
    {"names": {"wire-kind": "b", "other-value": 1}},
    {"names": {"wireValue": 1}},
    {"trueFirst": {"kind": True}},
    {"trueFirst": {"kind": 1}},
    {"trueFirst": {"kind": 1.0, "note": "n"}},
    {"trueFirst": {"kind": 2}},
    {"oneFirst": {"kind": True}},
    {"oneFirst": {"kind": 1}},
    {"oneFirst": {"kind": True, "note": "n"}},
)


@pytest.mark.parametrize(
    "option",
    [
        (),
        ("--snake-case-field",),
        ("--allow-population-by-field-name",),
        ("--strict-types", "str", "bytes", "int", "float", "bool", "--use-title-as-name"),
    ],
    ids=["default", "snake_case_field", "population_by_field_name", "strict_types"],
)
def test_schema_validator_required_groups(output_file: Path, option: tuple[str, ...]) -> None:
    """Accept and reject objects as the group rules of the branch the condition selects do, as the schema does.

    A branch checks its ``not``, ``anyOf`` and ``oneOf`` of required-only members, a ``not`` of an ``anyOf`` of them,
    and the ``required`` and groups of its allOf members and of the schema its ``$ref`` names. A branch keyword that
    is not a presence rule stays unchecked (``unsupported``: the model accepts what the schema rejects there, never the
    reverse). A condition on ``true`` and one on ``1`` are two rules.
    """
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
            *option,
        ],
    )
    with _generated_model(output_file, INPUT_PATH.stem, "Groups") as model:
        assert_output(_verdicts(INPUT_PATH, model, DOCUMENTS), name="payloads")


@pytest.mark.parametrize("template", ["builtin_jinja", "custom_directory", "custom_helper"])
def test_schema_validator_required_groups_templates(output_file: Path, tmp_path: Path, template: str) -> None:
    """Check the branch group rules through the built-in templates, an empty template folder and a custom helper."""
    custom_dirs = {
        "builtin_jinja": TEMPLATE_DIR,
        "custom_directory": tmp_path,
        "custom_helper": DATA_PATH / "templates/schema_validators_presence",
    }
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
            "--custom-template-dir",
            str(custom_dirs[template]),
        ],
    )
    with _generated_model(output_file, INPUT_PATH.stem, "Groups") as model:
        assert_output(_verdicts(INPUT_PATH, model, DOCUMENTS), name="payloads")


def test_schema_validator_required_groups_read_only(output_file: Path) -> None:
    """A request model keeps the branch group rules of its properties and drops those of a read-only property."""
    run_main_and_assert(
        input_path=READ_ONLY_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
            "--read-only-write-only-model-type",
            "request-response",
        ],
    )
    with _generated_model(output_file, READ_ONLY_PATH.stem, "OrderResponse") as model:
        assert_output(
            _verdicts(
                READ_ONLY_PATH,
                model,
                (
                    {"kind": "a", "note": "n"},
                    {"kind": "a"},
                    {"kind": "a", "id": 1, "note": "n"},
                    {"id": 1, "tag": "t"},
                    {"id": 1},
                    {"kind": "b"},
                ),
            ),
            name="payloads",
        )


def _verdicts(input_path: Path, model: type[pydantic.BaseModel], documents: tuple[object, ...]) -> str:
    """Return the schema's verdict and the model's in Python and in JSON for each document, one per line."""
    schema = json.loads(input_path.read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    return "".join(
        f"{json.dumps(document)} ({'valid' if validator.is_valid(document) else 'invalid'}): "
        f"{_accepts(model.model_validate, document)}/{_accepts(model.model_validate_json, json.dumps(document))}\n"
        for document in documents
    )


def _accepts(validate: Callable[..., object], value: object) -> str:
    """Return whether ``validate`` accepts ``value``."""
    try:
        validate(value)
    except pydantic.ValidationError:
        return "rejected"
    return "accepted"
