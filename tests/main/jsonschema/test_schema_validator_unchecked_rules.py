"""Check the warning that names the schema rules no generated validator checks (#8440, #8441)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.conftest import assert_output
from tests.main.conftest import BUILTIN_NO_TS_ARGS, JSON_SCHEMA_DATA_PATH, PYDANTIC_V2_ARGS, run_main_case

if TYPE_CHECKING:
    from pathlib import Path


UNCHECKED = "schema_validator_unchecked_rules.json"
FILES = "schema_validator_unchecked_rules_files"
OPTION = "--generate-schema-validators"


@pytest.mark.parametrize(
    ("input_name", "options"),
    [
        pytest.param("schema_validator_unchecked_rules_reported.json", (OPTION,), id="reported"),
        pytest.param(UNCHECKED, (OPTION,), id="unchecked"),
        pytest.param(f"{FILES}/order.json", (OPTION,), id="referenced_file"),
        pytest.param("schema_validator_checked_rules.json", (OPTION,), id="checked"),
        pytest.param("person.json", (OPTION,), id="no_rules"),
        pytest.param(UNCHECKED, (), id="without_option"),
        pytest.param(UNCHECKED, (OPTION, "--disable-warnings"), id="disable_warnings"),
    ],
)
def test_schema_validator_unchecked_rules(
    output_file: Path, recwarn: pytest.WarningsRecorder, input_name: str, options: tuple[str, ...]
) -> None:
    """One warning names the first places of each keyword; checked rules, no rules and --disable-warnings give none.

    ``unchecked`` names a rule inside another one with the outer one only, and ``referenced_file`` a rule of a file that
    two properties reference once. Without the option the line of ``warn_about_unread_object_rules`` names the rules
    that the option checks.
    """
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / input_name,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *options],
    )
    _assert_warnings(recwarn)


def test_schema_validator_unchecked_rules_two_inputs(output_dir: Path, recwarn: pytest.WarningsRecorder) -> None:
    """A directory gets one warning, whose places name their files."""
    run_main_case(
        output_dir, JSON_SCHEMA_DATA_PATH / FILES, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION]
    )
    _assert_warnings(recwarn)


def _assert_warnings(recwarn: pytest.WarningsRecorder) -> None:
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
    )
