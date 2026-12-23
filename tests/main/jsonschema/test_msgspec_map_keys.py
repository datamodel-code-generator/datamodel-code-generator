"""Check the keys of a msgspec map whose keys propertyNames or patternProperties constrain."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import msgspec
import pytest
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaValidationError

from tests.conftest import assert_output
from tests.main.conftest import DATA_PATH, JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

INPUT = JSON_SCHEMA_DATA_PATH / "msgspec_map_keys.json"
PAYLOADS = DATA_PATH / "payloads" / "msgspec_map_keys.json"
OPTION_SETS = {
    "released": (),
    "meta": ("--use-msgspec-meta-for-map-keys",),
    "meta_no_annotated": ("--use-msgspec-meta-for-map-keys", "--no-use-annotated"),
    "meta_collapse_root_models": ("--use-msgspec-meta-for-map-keys", "--collapse-root-models"),
}


@pytest.mark.cli_doc(
    options=["--use-msgspec-meta-for-map-keys"],
    option_description="""Check the keys of a msgspec map whose keys propertyNames or patternProperties constrain.

A map whose keys a `propertyNames` schema or the patterns of `patternProperties` constrain by `pattern`, `minLength`
or `maxLength` is written with `str` keys in msgspec.Struct output, so every key decodes, while Pydantic output checks
them. With this option the keys are `Annotated[str, Meta(...)]`, which msgspec checks at decode. The keys of a
`propertyNames` union stay `str`, as msgspec decodes a union of strings by one of them.""",
    input_schema="jsonschema/msgspec_map_keys.json",
    cli_args=["--output-model-type", "msgspec.Struct", "--use-msgspec-meta-for-map-keys"],
    golden_output="main/jsonschema/msgspec_map_keys/msgspec_map_keys[meta].py",
    comparison_output="main/jsonschema/msgspec_map_keys/msgspec_map_keys[released].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_msgspec_map_keys(output_file: Path, option_set: str) -> None:
    """Write the constrained keys of a map as ``Annotated[str, Meta(...)]`` under --use-msgspec-meta-for-map-keys.

    Without it the keys are ``str`` and every invalid key decodes, as in 0.88.0. With it the keys of a propertyNames
    pattern, of its lengths, of patternProperties, of both, of a map inside an array and of an ``anyOf`` with one
    branch are rejected as the schema rejects them; the keys of a propertyNames union stay ``str``.
    """
    run_main_and_assert(
        input_path=INPUT,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "msgspec.Struct", "--formatters", "builtin", "--disable-timestamp"),
            *OPTION_SETS[option_set],
        ],
    )
    payloads = json.loads(PAYLOADS.read_text())
    validator = Draft202012Validator(json.loads(INPUT.read_text()))
    for payload in payloads["valid"]:
        validator.validate(payload)
    for change in payloads["invalid"]:
        with pytest.raises(SchemaValidationError):
            validator.validate({**payloads["valid"][0], **change})
    documents = [
        *(("valid", payload) for payload in payloads["valid"]),
        *((f"invalid {json.dumps(change)}", {**payloads["valid"][0], **change}) for change in payloads["invalid"]),
    ]
    with _generated_model(output_file, "msgspec_map_keys_model", "Model") as model:
        assert_output(
            "".join(f"{label}: {_verdict(model, document)}\n" for label, document in documents), name="payloads"
        )


PATTERNS_PYTHON_REJECTS = {
    "msgspec_map_key_patterns_python_rejects": {
        "document": {
            "levels": {"a": 1},
            "limits": {"a": 1},
            "extras": {"a": None},
            "tags": {"a": ["b"]},
            "kinds": {"a": 1},
            "nested": {"extras": {"a": None}},
            "ranks": {"a": 1},
            "pairs": {"a": 1, "b": 2},
        },
        "empty array at a key no pattern matches": {"tags": {"B1": []}},
        "key no enum value names": {"kinds": {"c": 1}},
    },
    "msgspec_patterns_with_late_flags": {
        "document": {"labels": {"x-a": "b", "Y-a": "c"}, "ports": {"Port-": 1}, "code": "Ab", "word": "A", "note": "a"},
        "key propertyNames rejects": {"ports": {"port-1": 1}},
        "word": {"word": "b"},
    },
    "msgspec_patterns_with_plain_parentheses": {
        "document": {"offsets": {"offset(-value)": 1, "offset-value": 2}, "codes": {"-(?A": 3}},
        "key without its hyphen": {"offsets": {"offset(value)": 1}},
        "key the class refuses": {"codes": {"-b": 1}},
    },
}


@pytest.mark.parametrize(
    ("document", "option_set"),
    [
        ("msgspec_map_key_patterns_python_rejects", "meta"),
        ("msgspec_patterns_with_late_flags", "released"),
        ("msgspec_patterns_with_late_flags", "meta"),
        ("msgspec_patterns_with_plain_parentheses", "meta"),
    ],
)
def test_msgspec_patterns_python_rejects(
    output_file: Path, recwarn: pytest.WarningsRecorder, document: str, option_set: str
) -> None:
    """Leave out the key pattern of a patternProperties map that Python's ``re`` rejects, as that of propertyNames.

    The pattern is read as the map writes it: two patterns that compile alone may set flags after the start once
    joined, or use one group name twice. Python rejects such flags from 3.11 on, also in the pattern of a string; a
    parenthesis after a backslash or in a class sets none, so its pattern stays. A map
    with propertyNames keeps their pattern and keys an enum types read no pattern. An allOf that writes no pattern stays
    without a warning. The values of a map without its pattern are written without their constraints, which
    hold only for the keys the pattern matches; the alias that holds them could be decoded alone and stays. The warning
    names each map once, where the document holds its patterns (#8383).
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / f"{document}.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "msgspec.Struct", "--formatters", "builtin", "--disable-timestamp"),
            *("--target-python-version", "3.11", *OPTION_SETS[option_set]),
        ],
    )
    outcomes = "".join(f"{warning.message}\n" for warning in recwarn if "compile" in str(warning.message))
    with _generated_model(output_file, document, "Settings") as model:
        outcomes += "".join(
            f"{label}: {_verdict(model, payload)}\n" for label, payload in PATTERNS_PYTHON_REJECTS[document].items()
        )
    assert_output(outcomes, name="outcomes")


def _verdict(model: Any, document: object) -> str:
    """Return whether the generated model decodes a JSON document."""
    try:
        msgspec.json.decode(json.dumps(document), type=model)
    except msgspec.ValidationError:
        return "rejected"
    return "accepted"
