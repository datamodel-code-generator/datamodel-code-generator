"""Write the keywords an allOf site adds to its one ``$ref`` where the field's type is no class."""

from __future__ import annotations

import json
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any

import msgspec
import pydantic
import pytest

from tests.conftest import assert_output
from tests.main.conftest import DATA_PATH, JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

CASES = {
    "pydantic_v2-default": ("pydantic_v2.BaseModel",),
    "pydantic_v2-collapse": ("pydantic_v2.BaseModel", "--collapse-root-models"),
    "pydantic_v2-collapse_field_constraints": (
        "pydantic_v2.BaseModel",
        "--collapse-root-models",
        "--field-constraints",
    ),
    "pydantic_v2-collapse_annotated": ("pydantic_v2.BaseModel", "--collapse-root-models", "--use-annotated"),
    "pydantic_v2-type_alias": ("pydantic_v2.BaseModel", "--use-type-alias"),
    "pydantic_v2_dataclass-default": ("pydantic_v2.dataclass",),
    "pydantic_v2_dataclass-strip_default_none": ("pydantic_v2.dataclass", "--strip-default-none"),
    "msgspec-default": ("msgspec.Struct",),
    "msgspec-collapse": ("msgspec.Struct", "--collapse-root-models"),
    "typed_dict-collapse": ("typing.TypedDict", "--collapse-root-models"),
    "msgspec-reuse": ("msgspec.Struct", "--reuse-model"),
}


@pytest.mark.parametrize("case", CASES)
def test_allof_site_constraints(output_file: Path, case: str) -> None:
    """Check the keywords an allOf site adds to its one ``$ref`` wherever the field writes no class (#6024, #6234).

    A site typed by its first ``$ref`` alone kept only that target: ``name`` lost ``maxLength``, ``labels`` its
    ``minProperties``, ``counts`` the ``minItems`` of its second member, ``code`` the pattern of its second member,
    ``score`` the bound beside its ``$ref`` to an allOf of one ``$ref`` with its own bound, and ``short`` the
    ``maxLength`` of the definition it names. Where root-model collapse inlines the target or the field names a type
    alias (``--use-type-alias``, the aliases of Pydantic dataclasses and msgspec), the field writes them, so every
    invalid payload is rejected; where the field names a root model class, as Pydantic writes by default, it keeps
    its output, and a TypedDict writes no constraint. A Pydantic dataclass field that writes no ``Field()`` call takes
    them in ``Annotated``, so it keeps its place in the constructor, also where ``--strip-default-none`` leaves the
    optional fields without a default. A site whose ``$ref`` names a duplicate that ``--reuse-model``
    makes an alias of the type it reuses reads that type (``e``).
    """
    output_model_type, *options = CASES[case]
    name = "allof_site_constraints_reuse" if case == "msgspec-reuse" else "allof_site_constraints"
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / f"{name}.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", output_model_type, "--formatters", "builtin", "--disable-timestamp"),
            *options,
        ],
    )
    if output_model_type == "typing.TypedDict":
        return
    payloads = json.loads((DATA_PATH / "payloads" / f"{name}.json").read_text())
    documents = [
        *((f"valid {json.dumps(payload)}", payload) for payload in payloads["valid"]),
        *((f"invalid {json.dumps(payload)}", payload) for payload in payloads["invalid"]),
    ]
    with _generated_model(output_file, "allof_site_constraints_model", "Model") as model:
        assert_output(
            "".join(f"{label}: {_verdict(model, document)}\n" for label, document in documents), name="payloads"
        )


PRESET = ("--preset", "standard-py311-20261128")
PYTHON_ENGINE_CASES = {
    "msgspec-default": ("msgspec.Struct",),
    "msgspec-preset": ("msgspec.Struct", *PRESET),
    "pydantic_v2_dataclass-default": ("pydantic_v2.dataclass",),
    "pydantic_v2_dataclass-preset": ("pydantic_v2.dataclass", *PRESET),
    "pydantic_v2-default": ("pydantic_v2.BaseModel",),
    "pydantic_v2-preset": ("pydantic_v2.BaseModel", *PRESET),
    "pydantic_v2-type_alias": ("pydantic_v2.BaseModel", "--use-type-alias"),
    "pydantic_v2-type_alias_preset": ("pydantic_v2.BaseModel", "--use-type-alias", *PRESET),
    "pydantic_v2-collapse": ("pydantic_v2.BaseModel", "--collapse-root-models"),
    "pydantic_v2-collapse_preset": ("pydantic_v2.BaseModel", "--collapse-root-models", *PRESET),
}


PYTHON_ENGINE_INPUTS = {
    "allof_site_constraints_python_engine": JSON_SCHEMA_DATA_PATH,
    "allof_site_constraints_python_engine_kept": DATA_PATH / "parser" / "jsonschema",
}


@pytest.mark.parametrize("name", PYTHON_ENGINE_INPUTS)
@pytest.mark.parametrize("case", PYTHON_ENGINE_CASES)
def test_allof_site_constraints_python_engine(output_file: Path, case: str, name: str) -> None:
    """Merge allOf parts whose pattern needs Python's ``re`` where the regex engine of no other model moves (#7872).

    An allOf part with a lookaround (``Base``) or a counted repetition past pydantic-core's compiled-size limit
    (``Slug``) kept the earlier form of its site, so ``code`` lost its ``minLength`` on msgspec, and ``name``,
    ``slug`` and ``tags`` lost the length beside their ``$ref`` wherever the field writes no class, as the plain
    pattern of ``plain`` does not. A ``$ref`` part now keeps its pattern in the type it names, and the site writes the
    other parts' keywords beside it. Pydantic outputs keep the earlier form where the pattern would leave that type
    for the field, since its engine would then apply to the other patterns of the model that holds the field: ``code``
    there, and ``pair``, whose two references no type keeps. ``other``, whose ``$`` takes a trailing newline only on
    Python's ``re``, shows the engine of ``Model``, which stays as it was: the default engine, or ``python-re`` where
    a Pydantic dataclass reads the patterns of the types its fields name, so ``name`` checks the lookaround and the
    length at run time. Patterns that no single engine conjoins alike keep the earlier form: a lookaround beside
    another pattern (``short``), and a ``$ref`` member's own pattern, which its merge would fold with the lookaround
    of its target (``suffix``; the preset warns about the fold), where pydantic would check ``x$`` in place of the
    lookaround and accept ``"ax"``. ``choice`` keeps the referenced type rather than become an enum of the values the
    parts admit together under the preset. The branches of an ``anyOf`` beside a length (``branch``, a pattern string
    or an integer) read their patterns as before.
    """
    output_model_type, *options = PYTHON_ENGINE_CASES[case]
    with (
        pytest.warns(UserWarning, match=r"properties/suffix: no single regular expression checks `x\$`")
        if "--preset" in options and name.endswith("_kept")
        else nullcontext()
    ):
        run_main_and_assert(
            input_path=PYTHON_ENGINE_INPUTS[name] / f"{name}.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                *("--output-model-type", output_model_type, "--formatters", "builtin", "--disable-timestamp"),
                *options,
            ],
        )
    payloads = json.loads((DATA_PATH / "payloads" / f"{name}.json").read_text())
    documents = [
        *((f"valid {json.dumps(payload)}", payload) for payload in payloads["valid"]),
        *((f"invalid {json.dumps(payload)}", payload) for payload in payloads["invalid"]),
    ]
    with _generated_model(output_file, f"{name}_model", "Model") as model:
        assert_output(
            "".join(f"{label}: {_verdict(model, document)}\n" for label, document in documents), name="payloads"
        )


INLINE_PYTHON_ENGINE_CASES = {
    "msgspec": ("msgspec.Struct",),
    "pydantic_v2": ("pydantic_v2.BaseModel",),
    "pydantic_v2-field_constraints": ("pydantic_v2.BaseModel", "--field-constraints"),
    "pydantic_v2-collapse": ("pydantic_v2.BaseModel", "--field-constraints", "--collapse-root-models"),
    "pydantic_v2-collapse_annotated": (
        "pydantic_v2.BaseModel",
        "--use-annotated",
        "--collapse-root-models",
        "--collapse-constrained-root-models-as-annotated",
    ),
    "pydantic_v2-preset": ("pydantic_v2.BaseModel", "--preset", "standard-py311-20261222"),
    "pydantic_v2_dataclass-field_constraints": ("pydantic_v2.dataclass", "--field-constraints"),
    "pydantic_v2_dataclass-preset": ("pydantic_v2.dataclass", "--preset", "standard-py311-20261222"),
}


@pytest.mark.parametrize("case", INLINE_PYTHON_ENGINE_CASES)
def test_allof_inline_python_engine_patterns(output_file: Path, case: str) -> None:
    """Write what one schema without the allOf does where a pattern needs Python's ``re`` (#8370).

    Under the preset each allOf writes its length, its format and its pattern at every position, as ``own_length`` and
    ``own_pattern`` do with the option left out, and ``several``, whose patterns no engine conjoins, the first of them
    with a warning. The other options keep the released forms: ``password`` writes neither keyword with field
    constraints.
    """
    output_model_type, *options = INLINE_PYTHON_ENGINE_CASES[case]
    name = "allof_inline_python_engine_patterns"
    with (
        pytest.warns(UserWarning, match=r"properties/several: no single regular expression checks")
        if "--preset" in options
        else nullcontext()
    ):
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / f"{name}.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                *("--output-model-type", output_model_type, "--formatters", "builtin", "--disable-timestamp"),
                *options,
            ],
        )
    assert_output(_payload_verdicts(output_file, name, "Account"), name="payloads")


def _payload_verdicts(output_file: Path, name: str, model_name: str) -> str:
    """Return a line for each payload of the input ``name``: whether the generated model decodes it."""
    payloads = json.loads((DATA_PATH / "payloads" / f"{name}.json").read_text())
    with _generated_model(output_file, f"{name}_model", model_name) as model:
        return "".join(
            f"{validity} {json.dumps(document)}: {_verdict(model, document)}\n"
            for validity in ("valid", "invalid")
            for document in payloads[validity]
        )


def _verdict(model: Any, document: object) -> str:
    """Return whether the generated model decodes a document."""
    try:
        if isinstance(model, type) and issubclass(model, msgspec.Struct):
            msgspec.convert(document, model)
        else:
            pydantic.TypeAdapter(model).validate_python(document)
    except (msgspec.ValidationError, pydantic.ValidationError):
        return "rejected"
    return "accepted"
