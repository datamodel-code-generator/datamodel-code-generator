"""Read an allOf, anyOf or oneOf of one schema as that schema with the keywords beside it."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pydantic
import pytest
from jsonschema.validators import validator_for

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

INPUT = JSON_SCHEMA_DATA_PATH / "one_member_combinators.json"
PATTERN_INPUT = JSON_SCHEMA_DATA_PATH / "one_member_pattern_properties.json"
OPTION = "--read-one-member-combinators-as-their-member"
OPTION_SETS = {"released": (), "member": (OPTION,)}
ARG_SETS = {"plain": (), "constraints": ("--field-constraints", "--collapse-root-models")}
COMMON_ARGS = ("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp")
PAYLOADS: dict[str, tuple[object, ...]] = {
    "plain": (1, 3, 5),
    "anyRef": (1, 3, 5),
    "oneRef": (1, 3, 5),
    "allRef": (1, 3, 5),
    "refMax": (3, 4),
    "anyRefMax": (3, 4),
    "loneMax": (1, 3, 4),
    "arrDirect": (["abc"], ["abcd"]),
    "allArr": (["abc"], ["abcd"]),
    "strDirect": ("abc", "abcd", 1),
    "trueType": ("abc", "abcd", 1),
    "sub": ({"a": "x"}, {"a": 1}),
    "refEnum": ("a", "b"),
    "sameEnum": ("a", "b", "c"),
    "subsetEnum": ("a", "b"),
    "trueOnly": ("abc", "abcd", 1),
    "metaOnly": (3, 4, "x"),
    "node": ({"v": 1}, {"v": "x"}),
    "dated": ("2026-12-08", "not a date"),
    "datedMax": ("2026-12-08", "not a date"),
}
PATTERN_PAYLOADS: tuple[object, ...] = ({"abc": 1}, {"abc": "bad"}, {"bcd": "text"}, {"zzz": 1})


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Read an allOf, anyOf or oneOf of one schema as that schema with the keywords beside it.

A schema often wraps one schema in a combinator to put a description, a default or a bound beside it
(`anyOf: [{$ref: Rating}]`, `allOf: [{type: array, ...}]`). Earlier releases kept a union, model or wrapper of its own
for such a site, which could leave keywords out: the bounds of the referenced type under `--field-constraints` and
`--collapse-root-models`, the item constraints of a wrapped array, a bound beside the combinator, or a `type` beside
an allOf of `true`. With this option the site is typed as the schema written in its place. A member that is a `$ref`
to a model (an allOf of it is a subclass), a `$ref` with value keywords beside it, a `$dynamicRef` and a `$ref` beside
`nullable` only keep their form.""",
    input_schema="jsonschema/one_member_combinators.json",
    cli_args=["--field-constraints", "--collapse-root-models", OPTION],
    golden_output="main/jsonschema/one_member_combinators/one_member_combinators[constraints-member].py",
    comparison_output="main/jsonschema/one_member_combinators/one_member_combinators[constraints-released].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("arg_set", ARG_SETS)
def test_one_member_combinators(output_file: Path, arg_set: str, option_set: str) -> None:
    """Type each one-member site as its member under the option (#7711, #7712, #6974, #7842, #7843).

    Under the option ``anyRef``, ``oneRef`` and ``allRef`` keep the bounds of ``Rating`` as ``plain`` does,
    ``anyRefMax`` and ``loneMax`` apply the ``maximum`` beside the combinator as ``refMax`` does, ``allArr`` checks its
    items as ``arrDirect`` does and ``trueType`` is the string ``strDirect`` is; the verdicts of each pair are equal and
    those of the schema. ``sub`` (a subclass of a model), ``refEnum`` (a ``$ref`` with an ``enum`` beside it) and
    ``node`` (a ``$dynamicRef``) keep their released form; so do ``dated`` and ``datedMax``, whose ``$ref`` names a
    schema with an ``x-python-import``: the site is the class it imports, as ``get_ref_data_type`` reads it.
    ``sameEnum`` repeats the ``enum`` of its ``$ref`` target beside the allOf and is typed as the target ``plain`` is,
    with no class of its own; ``subsetEnum`` narrows it.
    Without the option every site is written as in 0.108.0.
    """
    run_main_and_assert(
        input_path=INPUT,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*COMMON_ARGS, *ARG_SETS[arg_set], *OPTION_SETS[option_set]],
    )
    documents = [{field: value} for field, values in PAYLOADS.items() for value in values]
    assert_output(_verdicts(output_file, INPUT, documents), name="payloads")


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
