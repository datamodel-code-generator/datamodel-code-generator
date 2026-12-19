"""Import Union for a union whose members are written differently although Python compares their values equal."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, get_type_hints

import pytest

from tests.main.conftest import JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "output_type",
    ["pydantic_v2.BaseModel", "pydantic_v2.dataclass", "dataclasses.dataclass", "typing.TypedDict"],
)
def test_union_members_equal_in_python(output_file: Path, output_type: str) -> None:
    """Evaluate the annotation of a field that takes the integer 1 or the boolean true.

    ``Literal[1]`` and ``Literal[True]`` are two members of the union, but ``1 == True`` in Python, so the import of
    ``Union`` was left out and the annotation named an undefined ``Union``.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "union_members_equal_in_python.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--formatters",
            "builtin",
            "--enum-field-as-literal",
            "all",
            "--no-use-union-operator",
            "--output-model-type",
            output_type,
        ],
    )
    with _generated_model(output_file, "union_members_equal_in_python_model", "Switch") as model:
        get_type_hints(model, localns=vars(sys.modules[model.__module__]))
