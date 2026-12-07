"""Parse an allOf of one or more object members as the schema written without allOf."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pydantic
from jsonschema.validators import validator_for

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

PATTERN_INPUT = JSON_SCHEMA_DATA_PATH / "one_member_pattern_properties.json"
COMMON_ARGS = ("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp")
PATTERN_PAYLOADS: tuple[object, ...] = ({"abc": 1}, {"abc": "bad"}, {"bcd": "text"}, {"zzz": 1})


def test_one_member_pattern_properties_with_schema_validators(output_file: Path) -> None:
    """Parse an allOf of pattern properties objects as the schema written without allOf (#7713).

    Under --generate-schema-validators and --intersect-merged-allof-members, ``wrapped`` and ``split`` are the
    validator model ``direct`` is: a value of the wrong type for its pattern is rejected and a key no pattern names is
    accepted, as the schema says. Earlier releases wrote a union of maps for them.
    """
    run_main_and_assert(
        input_path=PATTERN_INPUT,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*COMMON_ARGS, "--generate-schema-validators", "--intersect-merged-allof-members"],
        name="model",
    )
    documents = [{field: value} for field in ("direct", "wrapped", "split") for value in PATTERN_PAYLOADS]
    assert_output(_verdicts(output_file, PATTERN_INPUT, documents), name="payloads")


def _verdicts(output_file: Path, schema_path: Path, documents: list[dict[str, object]]) -> str:
    """Return one line per document: what the schema says and what the generated ``Model`` does with it."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    is_valid = validator_for(schema)(schema).is_valid
    with _generated_model(output_file, f"{schema_path.stem}_model", "Model") as model:
        adapter = pydantic.TypeAdapter(model)
        return "".join(
            f"{json.dumps(document)}: schema {'valid' if is_valid(document) else 'invalid'}, "
            f"model {_model_verdict(adapter, document)}\n"
            for document in documents
        )


def _model_verdict(adapter: pydantic.TypeAdapter[object], document: object) -> str:
    """Return ``accepted`` or ``rejected`` for a document the generated model validates."""
    try:
        adapter.validate_python(document)
    except pydantic.ValidationError:
        return "rejected"
    return "accepted"
