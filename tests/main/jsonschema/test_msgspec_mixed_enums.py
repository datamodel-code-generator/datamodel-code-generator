"""Warn about the msgspec enums whose values msgspec refuses, and the unions it refuses for their members."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import msgspec
import pytest
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaValidationError

from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_ARGS,
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    run_main_case,
)

if TYPE_CHECKING:
    from pathlib import Path

INPUT_PATH = JSON_SCHEMA_DATA_PATH / "msgspec_mixed_enums.json"
PAYLOADS_PATH = DATA_PATH / "payloads" / "msgspec_mixed_enums" / "msgspec_mixed_enums.json"
OPTION_SETS = {
    "default": (),
    "subclass_enum": ("--use-subclass-enum",),
    "literal_one": ("--enum-field-as-literal", "one"),
    "literal_all": ("--enum-field-as-literal", "all"),
    "nullable_enum_alias": ("--use-msgspec-nullable-enum-alias",),
}


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_msgspec_mixed_enums(output_file: Path, recwarn: pytest.WarningsRecorder, option_set: str) -> None:
    """Keep the enums msgspec cannot decode as they are, and name --enum-field-as-literal all in a warning.

    msgspec decodes an Enum only when its values are all str or all int, so the Struct holding such an enum refuses
    every payload; Literal values, which that option writes, decode, and a float value is written as float.
    """
    run_main_case(
        output_file,
        INPUT_PATH,
        "jsonschema",
        [*BUILTIN_ARGS, "--output-model-type", "msgspec.Struct", *OPTION_SETS[option_set]],
    )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
        ),
        name="warnings",
    )
    payloads = json.loads(PAYLOADS_PATH.read_text())
    validator = Draft202012Validator(json.loads(INPUT_PATH.read_text()))
    valid = payloads["valid"][0]
    validator.validate(valid)
    for change in payloads["invalid"]:
        with pytest.raises(SchemaValidationError):
            validator.validate({**valid, **change})
    documents = [
        ("valid", valid),
        *((f"invalid {json.dumps(change)}", {**valid, **change}) for change in payloads["invalid"]),
    ]
    with _generated_model(output_file, "msgspec_mixed_enums_model", "Model") as model:
        verdicts = "".join(f"{label}: {_verdict(model, document)}\n" for label, document in documents)
    assert_output(verdicts, name="payloads")


BESIDE_LITERAL_OPTION_INPUT = JSON_SCHEMA_DATA_PATH / "msgspec_enums_beside_literal_option.json"
BESIDE_LITERAL_OPTION_SETS = {
    "default": ("--enum-field-as-literal-map", '{"mapped": "enum"}'),
    "literal_all": ("--enum-field-as-literal", "all", "--enum-field-as-literal-map", '{"mapped": "enum"}'),
}


@pytest.mark.parametrize("option_set", BESIDE_LITERAL_OPTION_SETS)
def test_msgspec_mixed_enums_beside_literal_option(
    output_file: Path, recwarn: pytest.WarningsRecorder, option_set: str
) -> None:
    """Name --enum-field-as-literal all only for the enums msgspec cannot decode that the option writes as a Literal.

    ``x-enum-field-as-literal: false``, a ``--enum-field-as-literal-map`` entry other than ``literal`` and the enum of a
    ``type`` list holding ``array`` keep an Enum class under the option, as the ``Letters`` of the union does, so their
    warnings say only that msgspec cannot decode them. ``Free`` is written as a Literal under the option.
    """
    run_main_case(
        output_file,
        BESIDE_LITERAL_OPTION_INPUT,
        "jsonschema",
        [*BUILTIN_ARGS, "--output-model-type", "msgspec.Struct", *BESIDE_LITERAL_OPTION_SETS[option_set]],
    )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
        ),
        name="warnings",
    )
    payloads = json.loads((PAYLOADS_PATH.parent / "msgspec_enums_beside_literal_option.json").read_text())
    validator = Draft202012Validator(json.loads(BESIDE_LITERAL_OPTION_INPUT.read_text()))
    valid = payloads["valid"]
    validator.validate(valid)
    for change in payloads["invalid"]:
        with pytest.raises(SchemaValidationError):
            validator.validate({**valid, **change})
    documents = [
        ("valid", valid),
        *((f"invalid {json.dumps(change)}", {**valid, **change}) for change in payloads["invalid"]),
    ]
    with _generated_model(output_file, "msgspec_enums_beside_literal_option_model", "Model") as model:
        verdicts = "".join(f"{label}: {_verdict(model, document)}\n" for label, document in documents)
    assert_output(verdicts, name="payloads")


def test_msgspec_mixed_operation_enum(output_file: Path, recwarn: pytest.WarningsRecorder) -> None:
    """Name --enum-field-as-literal all for a component enum but not for an operation's, which keeps an Enum class.

    An operation whose response schema is an enum gets an Enum class whatever --enum-field-as-literal says.
    """
    run_main_case(
        output_file,
        OPEN_API_DATA_PATH / "msgspec_mixed_operation_enum.yaml",
        "openapi",
        [*BUILTIN_ARGS, "--output-model-type", "msgspec.Struct", "--openapi-scopes", "schemas", "paths"],
    )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
        ),
        name="warnings",
    )


MEMBER_KINDS_OPTION_SETS = {
    "enum_members": ("msgspec_enum_member_kinds", ("--use-specialized-enum", "--target-python-version", "3.11")),
    "enum_members_nullable_alias": (
        "msgspec_enum_member_kinds",
        ("--use-specialized-enum", "--target-python-version", "3.11", "--use-msgspec-nullable-enum-alias"),
    ),
    "union_members": ("msgspec_union_member_kinds", ()),
    "written_union_members": ("msgspec_union_written_member_kinds", ()),
}


@pytest.mark.parametrize("option_set", MEMBER_KINDS_OPTION_SETS)
def test_msgspec_refused_member_kinds(output_file: Path, recwarn: pytest.WarningsRecorder, option_set: str) -> None:
    """Warn about each enum and union msgspec refuses for the members it reads, and about no other.

    An enum holds its members as written (``True`` after ``1`` is an alias, an ``IntEnum`` makes ``2.0`` an int) and
    msgspec skips a list value, so the null member alone refuses ``Aliased`` and ``Listed``, which
    --use-msgspec-nullable-enum-alias writes without it, and ``IntegralFloat`` is
    an int-like Enum beside ``int``. A union holds one dict-like member (``dict`` or Struct types), one array-like and
    one str-like member (``str`` and its Literal values, an Enum of str values, ``bytes``, ``timedelta``, ...); a member
    an ``x-python-type`` annotation types counts as the classes the annotation writes, and the values of a map of
    several types are a union too. Each field's type is decoded alone, so the warned fields are exactly the ones
    msgspec refuses, but for ``listed`` with the option, whose enum decodes and is warned about for its list value.
    """
    fixture, options = MEMBER_KINDS_OPTION_SETS[option_set]
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / f"{fixture}.json",
        "jsonschema",
        [*BUILTIN_ARGS, "--output-model-type", "msgspec.Struct", *options],
    )
    warnings = dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
    with _generated_model(output_file, f"{fixture}_model", "Model") as model:
        fields = "".join(f"{field.name}: {_type_verdict(field.type)}\n" for field in msgspec.structs.fields(model))
    assert_output("".join(f"{message}\n" for message in warnings) + fields)


def _type_verdict(type_: object) -> str:
    """Return whether msgspec builds a JSON decoder for a type."""
    try:
        msgspec.json.Decoder(type_)
    except TypeError:
        return "refused by msgspec"
    return "decoded"


def _verdict(model: Any, document: object) -> str:
    """Return whether the generated model decodes a JSON document, or that msgspec refuses the model's type."""
    try:
        msgspec.json.decode(json.dumps(document), type=model)
    except msgspec.ValidationError:
        return "rejected"
    except TypeError:
        return "type refused by msgspec"
    return "accepted"


def test_msgspec_int_literal_beside_float(output_file: Path, recwarn: pytest.WarningsRecorder) -> None:
    """Warn about the union of an int ``Literal`` and ``float``, which msgspec decodes for no other integer (#4740).

    msgspec sends every JSON integer to the int ``Literal`` member, so ``6`` fails with ``Invalid enum value 6`` where
    ``float`` alone decodes it. The output is the one written without the warning; a str ``Literal``, ``int`` and
    ``float`` alone are not warned about, nor is a union that also holds ``int``, which takes every integer. An int Enum
    beside ``float`` loses the same integers.
    """
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "msgspec_int_literal_beside_float.json",
        "jsonschema",
        [*BUILTIN_ARGS, "--output-model-type", "msgspec.Struct"],
    )
    warnings = dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
    assert_output("".join(f"{message}\n" for message in warnings), name="warnings")


REFUSED_VALUES_OPTION_SETS = {
    "int_enum_beside_float": ("msgspec_int_enum_beside_float", ()),
    "skipped_values": ("msgspec_enum_skipped_values", ("--use-msgspec-nullable-enum-alias",)),
}


@pytest.mark.parametrize("option_set", REFUSED_VALUES_OPTION_SETS)
def test_msgspec_refused_enum_values(output_file: Path, recwarn: pytest.WarningsRecorder, option_set: str) -> None:
    """Warn about the values a decoding enum loses: the integers of ``float`` beside it, its list and object values.

    msgspec sends every JSON integer to the int Enum of a union that also holds ``float``, as to an int ``Literal``, and
    skips the list and object values of an Enum (#8403). The payloads are all valid. ``enum_or_fraction`` is warned
    about although its number admits no integer, as the bounds are not read, and so is ``beside_object``, whose ``dict``
    takes the object its enum refuses.
    """
    fixture, options = REFUSED_VALUES_OPTION_SETS[option_set]
    input_path = JSON_SCHEMA_DATA_PATH / f"{fixture}.json"
    run_main_case(
        output_file,
        input_path,
        "jsonschema",
        [*BUILTIN_ARGS, "--output-model-type", "msgspec.Struct", *options],
    )
    warnings = dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
    assert_output("".join(f"{message}\n" for message in warnings), name="warnings")
    payloads = json.loads((PAYLOADS_PATH.parent / f"{fixture}.json").read_text())
    documents = [{name: value} for name, values in payloads.items() for value in values]
    validator = Draft202012Validator(json.loads(input_path.read_text()))
    for document in documents:
        validator.validate(document)
    with _generated_model(output_file, f"{fixture}_model", "Model") as model:
        types = {field.encode_name: field.type for field in msgspec.structs.fields(model)}
    verdicts = "".join(
        f"{json.dumps(document)}: {_verdict(types[name], value)}\n"
        for document in documents
        for name, value in document.items()
    )
    assert_output(verdicts, name="payloads")
