"""Target Pydantic 2 type aliases still emit a dropped-constraint warning when a constraint is omitted (#8070)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from tests.conftest import assert_output, capture_warnings
from tests.main.conftest import BUILTIN_NO_TS_ARGS, run_main_and_assert

if TYPE_CHECKING:
    import warnings
    from pathlib import Path


def _user_warnings(records: list[warnings.WarningMessage]) -> str:
    lines = [
        str(record.message)
        for record in records
        if issubclass(record.category, UserWarning)
        and not issubclass(record.category, (DeprecationWarning, FutureWarning))
    ]
    return "\n".join(lines) + ("\n" if lines else "")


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
    with capture_warnings() as caught:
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
