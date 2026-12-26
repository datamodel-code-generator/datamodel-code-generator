from __future__ import annotations

import json
from typing import TYPE_CHECKING

from datamodel_code_generator import DataModelType, InputFileType, generate
from datamodel_code_generator.format import Formatter, PythonVersion

if TYPE_CHECKING:
    from pathlib import Path


def test_typed_dict_allof_over_closed_ref_is_closed(tmp_path: Path) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Root",
        "type": "object",
        "properties": {"named": {"$ref": "#/$defs/Named"}},
        "$defs": {
            "Person": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "additionalProperties": False,
            },
            "Named": {
                "allOf": [
                    {"$ref": "#/$defs/Person"},
                    {"required": ["name"]},
                ]
            },
        },
    }
    output = tmp_path / "model.py"
    generate(
        json.dumps(schema),
        input_file_type=InputFileType.JsonSchema,
        output=output,
        output_model_type=DataModelType.TypingTypedDict,
        target_python_version=PythonVersion.PY_314,
        formatters=[Formatter.BUILTIN],
        disable_timestamp=True,
    )
    rendered = output.read_text(encoding="utf-8")
    assert "class Person(TypedDict, closed=True):" in rendered
    assert "class Named(TypedDict, closed=True):" in rendered
