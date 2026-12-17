"""Keep on a msgspec union the constraints every member of one type implies, and on an alias those it names."""

from __future__ import annotations

import json
import warnings
from typing import TYPE_CHECKING, Any

import msgspec
import pytest
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaValidationError

from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import (
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

INPUT = JSON_SCHEMA_DATA_PATH / "msgspec_union_shared_bounds.json"
PAYLOADS = DATA_PATH / "payloads" / "msgspec_union_shared_bounds.json"
CHAIN_INPUT = JSON_SCHEMA_DATA_PATH / "msgspec_alias_chain_meta.json"
CHAIN_PAYLOADS = DATA_PATH / "payloads" / "msgspec_alias_chain_meta.json"
OPTION_SETS = {
    "default": (),
    "no_use_annotated": ("--no-use-annotated",),
    "collapse_root_models": ("--collapse-root-models",),
    "read_bounds_exactly": ("--read-msgspec-union-bounds-exactly",),
}


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_msgspec_union_shared_bounds(output_file: Path, option_set: str) -> None:
    """Write the constraints every member of a union of one type implies, also where no member writes just them.

    msgspec checks every member of one type against the constraints of all of them, so a union of differently
    constrained strings or integers was written without any (#4756, #6267) and accepted "abcd" for
    `str 2..3 | str <=3 ^a` and 0 for `int 1..5 | int >=7`. The union keeps `max_length=3` and `ge=1` now, which every
    member implies. A float member also counts the integers and the Decimal numbers msgspec decodes as a float: a
    Decimal member, which takes no Meta bound, keeps the floats unbounded (-0.5), and an integer member at least -5
    keeps -1.0. An int member beside a float or Decimal member stays without them, as before, and so does a member
    beside a Literal of its type. Every valid payload decodes under every option set; the invalid ones record whether
    the model rejects them.
    """
    warned, verdicts = _generate_and_decode(output_file, INPUT, PAYLOADS, "Bounds", OPTION_SETS[option_set])
    assert_output("".join(f"{message}\n" for message in warned if "union" in message), name="warnings")
    assert_output(verdicts, name="invalid")


@pytest.mark.parametrize(
    "option_set",
    [
        pytest.param((), id="default"),
        pytest.param(("--collapse-root-models",), id="collapse_root_models"),
        pytest.param(
            ("--preset", "standard-py314-20261216", "--target-python-version", "3.14"),
            id="preset",
            marks=needs("native-deferred-annotations"),
        ),
    ],
)
def test_msgspec_alias_chain_meta(output_file: Path, option_set: tuple[str, ...]) -> None:
    """Join the constraints of an alias and of the aliases it names where both set one, instead of two ``Meta``.

    ``Longer`` is ``anyOf: [Short]`` with ``minLength: 3`` beside it and ``Short`` has ``minLength: 2``: it was written
    ``Annotated[Short, Meta(min_length=3)]``, which msgspec refuses to decode ("Multiple Meta annotations setting
    min_length"), and so is every Struct that uses it. Such an alias now writes the type the chain ends in with one
    ``Meta`` holding the tighter bound or length, both patterns joined and the least common multiple, also two aliases
    down, beside None, as an array item and as a map value. ``Bounded`` sets another keyword than ``Short`` and keeps
    naming it. ``WordOnly`` keeps its own pattern where no pattern joins the lookbehind of ``Word``, with a warning.
    Every valid payload decodes; the invalid ones record whether the model rejects them.
    """
    warned, verdicts = _generate_and_decode(output_file, CHAIN_INPUT, CHAIN_PAYLOADS, "Model", option_set)
    assert_output("".join(f"{message}\n" for message in warned), name="warnings")
    assert_output(verdicts, name="invalid")


def test_msgspec_alias_chain_meta_modular(output_dir: Path) -> None:
    """Keep an alias that narrows an alias of another module as written, so that its module still imports.

    ``b.More`` narrows ``a.Items``, a list of ``a.Item``, with a ``minItems`` of its own. Writing the list the chain
    ends in into module ``b`` would name ``Item``, which module ``b`` does not import, and fail every model of ``b`` at
    import: ``More`` keeps naming ``a.Items``, and ``b.Other`` imports and decodes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_alias_chain_meta_modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--output-model-type", "msgspec.Struct", "--formatters", "builtin", "--disable-timestamp"],
    )
    with _generated_package_module(output_dir, "b") as module:
        msgspec.json.decode(json.dumps({"items": [{"name": "x"}]}), type=module.Other)
        assert_output(f"{_verdict(module.Other, {'items': []})}\n", name="invalid")


def _generate_and_decode(
    output_file: Path, input_path: Path, payloads_path: Path, model_name: str, option_set: tuple[str, ...]
) -> tuple[list[str], str]:
    """Generate msgspec models, decode every valid payload, and return the warnings and the invalid payloads' verdicts.

    Each payload is checked against the schema first: the valid ones must pass, the invalid ones must fail.
    """
    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                *("--output-model-type", "msgspec.Struct", "--formatters", "builtin", "--disable-timestamp"),
                *option_set,
            ],
        )
    payloads = json.loads(payloads_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(json.loads(input_path.read_text(encoding="utf-8")))
    with _generated_model(output_file, f"{input_path.stem}_model", model_name) as model:
        for field_name, values in payloads["valid"].items():
            for value in values:
                validator.validate({field_name: value})
                msgspec.json.decode(json.dumps({field_name: value}), type=model)
        verdicts = []
        for field_name, values in payloads["invalid"].items():
            for value in values:
                with pytest.raises(SchemaValidationError):
                    validator.validate({field_name: value})
                verdicts.append(f"{field_name} {json.dumps(value)}: {_verdict(model, {field_name: value})}\n")
    return [str(warning.message) for warning in recorded_warnings], "".join(verdicts)


def _verdict(model: Any, document: object) -> str:
    """Return whether the generated model decodes a JSON document."""
    try:
        msgspec.json.decode(json.dumps(document), type=model)
    except msgspec.ValidationError:
        return "rejected"
    return "accepted"
