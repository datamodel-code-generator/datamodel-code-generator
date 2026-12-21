"""Regression coverage for generated names and union annotations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from datamodel_code_generator.__main__ import Exit
from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, run_main_case

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_main_jsonschema_optional_literal_with_brackets(output_file: Path) -> None:
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "optional_literal_brackets.json",
        "jsonschema",
        ["--disable-timestamp", "--target-python-version", "3.10", "--no-use-union-operator"],
        force_exec_validation=True,
    )


def test_main_jsonschema_invalid_special_field_prefix(capsys: pytest.CaptureFixture[str], output_file: Path) -> None:
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "invalid_special_field_prefix.json",
        "jsonschema",
        ["--special-field-name-prefix", "1"],
        expected_exit=Exit.ERROR,
    )
    assert_output(capsys.readouterr().err)


def test_main_jsonschema_empty_original_field_delimiter(output_file: Path) -> None:
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "empty_original_field_delimiter.json",
        "jsonschema",
        [
            "--disable-timestamp",
            "--target-python-version",
            "3.10",
            "--snake-case-field",
            "--original-field-name-delimiter",
            "",
        ],
        force_exec_validation=True,
    )
