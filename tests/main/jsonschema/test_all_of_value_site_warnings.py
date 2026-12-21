"""Warning-order regressions for allOf value-site intersections."""

from __future__ import annotations

import json
import warnings
from typing import TYPE_CHECKING

import pytest

from tests.conftest import assert_output
from tests.main.conftest import run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path


_UNCONJOINABLE_TARGET_AND_CONFLICTING_SITE = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$defs": {
        "X": {
            "allOf": [
                {"type": "string", "pattern": "(?<a>a)", "minLength": 5},
                {"pattern": "(?<a>b)"},
            ]
        }
    },
    "type": "object",
    "properties": {
        "x": {"allOf": [{"$ref": "#/$defs/X"}], "maxLength": 1},
    },
}

_SHORT_CIRCUIT_PARTS_NONE = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$defs": {
        "X": {
            "allOf": [
                {"type": "string", "pattern": "(?<a>a)", "minLength": 5},
                {"pattern": "(?<a>b)"},
            ]
        }
    },
    "type": "object",
    "properties": {
        "x": {
            "allOf": [{"$ref": "#/$defs/X"}, {"x-python-type": "str"}],
            "maxLength": 1,
        },
        "y": {"type": "string", "allOf": [{"minLength": 5}, {"maxLength": 1}]},
    },
}

_UNKNOWN_FORMAT_AND_UNCONJOINABLE_TARGET = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$defs": {
        "X": {
            "allOf": [
                {"type": "string", "pattern": "(?<a>a)"},
                {"pattern": "(?<a>b)"},
            ]
        }
    },
    "allOf": [{"type": "string", "format": "unknown-x"}, {"$ref": "#/$defs/X"}],
}


@pytest.mark.parametrize(
    ("schema", "extra_args"),
    [
        pytest.param(
            _UNCONJOINABLE_TARGET_AND_CONFLICTING_SITE,
            ["--preset", "standard-py314-20261217", "--formatters", "builtin"],
            id="preset_conflict_and_unconjoinable_target_pattern",
        ),
        pytest.param(
            _UNCONJOINABLE_TARGET_AND_CONFLICTING_SITE,
            [
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--intersect-allof-keywords",
                "--field-constraints",
                "--formatters",
                "builtin",
            ],
            id="intersect_conflict_and_unconjoinable_target_pattern",
        ),
        pytest.param(
            _SHORT_CIRCUIT_PARTS_NONE,
            [
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--intersect-allof-keywords",
                "--field-constraints",
                "--formatters",
                "builtin",
            ],
            id="x_python_type_short_circuits_target_intersection",
        ),
        pytest.param(
            _UNKNOWN_FORMAT_AND_UNCONJOINABLE_TARGET,
            [
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--intersect-allof-keywords",
                "--field-constraints",
                "--formatters",
                "builtin",
            ],
            id="unknown_format_before_unconjoinable_target_pattern",
        ),
    ],
)
def test_all_of_value_site_warning_order(
    tmp_path: Path,
    output_file: Path,
    schema: dict[str, object],
    extra_args: list[str],
) -> None:
    """Keep exact warning emission order across allOf value-site gates."""
    schema_path = tmp_path / "schema.json"
    schema_path.write_text(json.dumps(schema), encoding="utf-8")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=schema_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=extra_args,
        )

    assert_output("\n".join(str(record.message) for record in caught), name="warnings")
