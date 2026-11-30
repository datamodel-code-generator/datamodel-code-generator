"""End-to-end coverage for cycles of RootModel aliases, alone or holding constrained root models."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    assert_generated_model_json_validation,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("target_python_version", ["3.10", "3.13"])
def test_main_jsonschema_root_model_type_alias_constrained_cycle(
    output_file: Path,
    target_python_version: str,
) -> None:
    """Order and quote the root classes of a cycle whose constrained members cannot be aliases."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "root_model_type_alias_constrained_cycle.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-root-model-type-alias",
            "--target-python-version",
            target_python_version,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"root_model_type_alias_constrained_cycle_{target_python_version.replace('.', '_')}",
        model_name="Model",
        valid_json='{"a":[[[[[[]]]]]]}',
        invalid_json='{"a":[[[[],[],[]]]]}',
        expected_error_type="too_long",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"root_model_type_alias_constrained_cycle_empty_{target_python_version.replace('.', '_')}",
        model_name="Model",
        valid_json='{"a":[[]]}',
        invalid_json='{"a":[]}',
        expected_error_type="too_short",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"root_model_type_alias_constrained_cycle_alias_{target_python_version.replace('.', '_')}",
        model_name="B",
        valid_json="[[[[[]]]]]",
        invalid_json="[[[], [], []]]",
        expected_error_type="too_long",
    )


def test_main_jsonschema_root_model_type_alias_alias_cycle(output_file: Path) -> None:
    """Rebuild a RootModel alias whose value names a later alias of its cycle, so its users validate."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "root_model_type_alias_alias_cycle.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-root-model-type-alias",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="root_model_type_alias_alias_cycle",
        model_name="H",
        valid_json='{"a": [[[]]]}',
        invalid_json='{"a": [1]}',
        expected_error_type="list_type",
    )


def test_main_openapi_alias_cycle_used_from_another_module_keeps_its_name(output_dir: Path) -> None:
    """Keep the name of another module's alias whose value reaches a cycle of quoted aliases (#7652).

    ``foo.A`` is ``list["B"]``, ``B`` is ``list["C"]`` and ``C`` is ``list[A]``: writing ``A``'s value in ``bar`` would
    name an alias of the cycle again, whose quoted name ``bar`` cannot resolve either, so ``bar`` keeps ``foo.A``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "root_model_type_alias_constrained_cycle_modular.json",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_main_openapi_root_model_type_alias_constrained_cycle_modular(output_dir: Path) -> None:
    """Order and quote the root classes of each module of a modular output."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "root_model_type_alias_constrained_cycle_modular.json",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-root-model-type-alias",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
