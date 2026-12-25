"""Check the warnings for rules of a schema that a run without validators leaves out (#8406, #8409, #8199)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from datamodel_code_generator.__main__ import Exit
from tests.conftest import assert_output
from tests.main.conftest import BUILTIN_NO_TS_ARGS, JSON_SCHEMA_DATA_PATH, run_main_case

if TYPE_CHECKING:
    from pathlib import Path


RULES = "unread_object_rules.json"
IMPLIED = "unread_object_rules_implied.json"
CONST = "const_beside_array_or_object.json"
BASE_MODEL = "pydantic_v2.BaseModel"
PRESET = ("--preset", "standard-py314-20261222")


@pytest.mark.parametrize(
    ("input_name", "output_model", "options"),
    [
        pytest.param(RULES, BASE_MODEL, (), id="default"),
        pytest.param(RULES, BASE_MODEL, PRESET, id="preset"),
        pytest.param(RULES, BASE_MODEL, ("--extra-fields", "allow"), id="extra_allowed"),
        pytest.param(RULES, BASE_MODEL, ("--extra-fields", "forbid"), id="extra_forbidden"),
        pytest.param(
            RULES, BASE_MODEL, ("--extra-fields", "forbid", "--use-generic-base-class"), id="extra_forbidden_by_base"
        ),
        pytest.param(RULES, BASE_MODEL, ("--generate-schema-validators",), id="validators"),
        pytest.param(RULES, BASE_MODEL, ("--disable-warnings",), id="disable_warnings"),
        pytest.param(RULES, BASE_MODEL, ("--type-overrides", '{"Contact": "my_app.Contact"}'), id="class_of_the_user"),
        pytest.param(RULES, "pydantic_v2.dataclass", (), id="pydantic_dataclass"),
        pytest.param(RULES, "msgspec.Struct", (), id="msgspec"),
        pytest.param(
            RULES,
            "msgspec.Struct",
            ("--extra-fields", "forbid", "--use-msgspec-forbid-unknown-fields"),
            id="msgspec_forbidden",
        ),
        pytest.param(RULES, "dataclasses.dataclass", (), id="dataclass"),
        pytest.param(RULES, "typing.TypedDict", (), id="typed_dict"),
        pytest.param(IMPLIED, BASE_MODEL, PRESET, id="implied"),
        pytest.param(IMPLIED, BASE_MODEL, (*PRESET, "--use-default"), id="implied_unless_default"),
        pytest.param(
            IMPLIED,
            BASE_MODEL,
            (*PRESET, "--base-class-map", '{"Audit": "my_app.Audit"}'),
            id="implied_unless_own_base",
        ),
        pytest.param(IMPLIED, "msgspec.Struct", (), id="implied_msgspec"),
        pytest.param(CONST, BASE_MODEL, (), id="const"),
        pytest.param(CONST, "pydantic_v2.dataclass", (), id="const_pydantic_dataclass"),
        pytest.param(CONST, "msgspec.Struct", (), id="const_msgspec"),
        pytest.param(CONST, BASE_MODEL, ("--disable-warnings",), id="const_disable_warnings"),
        pytest.param("const_beside_array_root.json", BASE_MODEL, (), id="const_root"),
    ],
)
def test_unread_object_rules(
    output_file: Path, recwarn: pytest.WarningsRecorder, input_name: str, output_model: str, options: tuple[str, ...]
) -> None:
    """One line names the property counts and key patterns that no class checks, in the outputs that check constraints.

    A rule the class or a map checks or implies is not named: a required property implies a count of one unless its
    default is kept, a class with a closed base is closed unless a base of the user may open it, and a pattern whose
    schema admits any value has no rule. A pattern is implied by the type of the extra values, which msgspec has not,
    and by the schema of each property it matches. A class that --type-overrides replaces is the user's. The const of
    an array or object has the line that a const no Literal holds has.
    """
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / input_name,
        "jsonschema",
        ["--output-model-type", output_model, "--use-annotated", *BUILTIN_NO_TS_ARGS, *options],
    )
    assert_output("".join(f"{warning.category.__name__}: {warning.message}\n" for warning in recwarn), name="warnings")


@pytest.mark.filterwarnings("default::UserWarning", r"error::UserWarning:datamodel_code_generator\.parser\.base")
@pytest.mark.parametrize("input_name", [RULES, CONST])
def test_unread_object_rules_as_errors(output_file: Path, capsys: pytest.CaptureFixture[str], input_name: str) -> None:
    """The filter by category and module that makes the dropped constraint warnings errors ends a run with the line."""
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / input_name,
        "jsonschema",
        ["--output-model-type", BASE_MODEL, "--use-annotated", *BUILTIN_NO_TS_ARGS],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
        capsys=capsys,
        expected_stderr_contains="generated without this constraint" if input_name == CONST else "do not check these",
    )
