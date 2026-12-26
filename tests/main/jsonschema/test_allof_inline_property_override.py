from __future__ import annotations

import json
import warnings
from typing import TYPE_CHECKING

from datamodel_code_generator import DataModelType, InputFileType, generate
from datamodel_code_generator.format import Formatter

if TYPE_CHECKING:
    from pathlib import Path


def test_property_beside_inline_allof_preserves_keywords_and_required(tmp_path: Path) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Pet",
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "maxLength": 5,
                "description": "Name on the tag",
            }
        },
        "required": ["name"],
        "allOf": [
            {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                },
                "required": ["id"],
            }
        ],
    }
    output = tmp_path / "pet.py"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        generate(
            json.dumps(schema),
            input_file_type=InputFileType.JsonSchema,
            output=output,
            output_model_type=DataModelType.PydanticV2BaseModel,
            formatters=[Formatter.BUILTIN],
            disable_timestamp=True,
        )
    assert not any("duplicated" in str(w.message) for w in caught)
    rendered = output.read_text(encoding="utf-8")
    assert "id: str" in rendered
    assert "max_length=5" in rendered
    assert "description='Name on the tag'" in rendered
    assert "name: str | None" not in rendered
