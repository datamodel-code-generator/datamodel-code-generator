"""Target Pydantic 2 type aliases kept by compatibility do not emit a dropped-constraint warning (#8070)."""

from __future__ import annotations

import json
import warnings
from typing import TYPE_CHECKING

from tests.conftest import assert_output
from tests.main.conftest import BUILTIN_NO_TS_ARGS, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path


TARGET_2_STAMP_SCHEMA: dict[str, object] = {
    "$defs": {"Stamp": {"type": "string", "format": "date-time"}},
    "type": "object",
    "properties": {
        "stamps": {
            "type": "array",
            "items": {"allOf": [{"$ref": "#/$defs/Stamp"}], "maxLength": 40},
        }
    },
    "required": ["stamps"],
}


def _user_warnings(records: list[warnings.WarningMessage]) -> str:
    lines = [
        str(record.message)
        for record in records
        if issubclass(record.category, UserWarning)
        and not issubclass(record.category, (DeprecationWarning, FutureWarning))
    ]
    return "\n".join(lines) + ("\n" if lines else "")


def test_target_pydantic_2_kept_alias_constraint_emits_no_dropped_warning(
    tmp_path: Path,
    output_file: Path,
) -> None:
    """Do not emit a dropped-constraint warning when target Pydantic 2 keeps the parsed constraint (#8070)."""
    schema_path = tmp_path / "schema.json"
    schema_path.write_text(json.dumps(TARGET_2_STAMP_SCHEMA), encoding="utf-8")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=schema_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                *BUILTIN_NO_TS_ARGS,
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--target-pydantic-version",
                "2",
                "--use-type-alias",
                "--field-constraints",
            ],
            force_exec_validation=True,
        )
    assert_output(_user_warnings(caught), name="warnings")


TARGET_2_UNION_UNIQUE_ITEMS_SCHEMA: dict[str, object] = {
    "$defs": {"X": {"type": ["string", "array"], "items": {"type": "integer"}}},
    "type": "object",
    "properties": {
        "xs": {
            "type": "array",
            "items": {"allOf": [{"$ref": "#/$defs/X"}], "uniqueItems": True},
        }
    },
    "required": ["xs"],
}


def test_target_pydantic_2_omitted_unique_items_still_warns(
    tmp_path: Path,
    output_file: Path,
) -> None:
    """Keep the dropped-constraint warning when target Pydantic 2 omits uniqueItems on a union alias (#8070)."""
    schema_path = tmp_path / "schema.json"
    schema_path.write_text(json.dumps(TARGET_2_UNION_UNIQUE_ITEMS_SCHEMA), encoding="utf-8")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=schema_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                *BUILTIN_NO_TS_ARGS,
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--target-pydantic-version",
                "2",
                "--use-type-alias",
                "--field-constraints",
            ],
            force_exec_validation=True,
        )
    assert_output(_user_warnings(caught), name="warnings")
