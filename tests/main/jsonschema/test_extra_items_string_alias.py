"""TypedDict ``extra_items`` that join the name of a string type alias and a class."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.main.conftest import JSON_SCHEMA_DATA_PATH, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("target", ["3.10", "3.11"])
def test_extra_items_of_a_string_alias_and_a_class(output_file: Path, target: str) -> None:
    """Quote ``extra_items`` where ``|`` joins a string alias and a class first (#8416).

    With ``--keep-model-order`` the classes follow ``Condition: TypeAlias = "Expression"``, so ``Condition | bool``
    raised TypeError as the module was imported. ``Condition | Literal['always'] | bool`` evaluates and stays as it is,
    and so does ``Literal['always'] | Condition | None``, whose schema holds ``Condition | None`` as a union of its own.
    Pydantic builds none of these classes, quoted or not: it does not look up the names in the module of the TypedDict.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "extra_items_string_alias.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "typing.TypedDict",
            "--target-python-version",
            target,
            "--keep-model-order",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
