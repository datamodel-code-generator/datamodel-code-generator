"""End-to-end coverage for cycles of RootModel aliases, alone or holding constrained root models."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.main.conftest import (
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    NO_TS_BUILTIN_ARGS,
    OPEN_API_DATA_PATH,
    PYDANTIC_V2_ARGS,
    assert_generated_model_json_validation,
    run_main_case,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("target_python_version", ["3.10", "3.13"])
def test_main_jsonschema_root_model_type_alias_constrained_cycle(
    output_file: Path,
    target_python_version: str,
) -> None:
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "root_model_type_alias_constrained_cycle.json",
        "jsonschema",
        [
            *PYDANTIC_V2_ARGS,
            "--use-root-model-type-alias",
            "--target-python-version",
            target_python_version,
            *NO_TS_BUILTIN_ARGS,
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        "Model",
        valid_json='{"a":[[[[[[]]]]]]}',
        invalid_json='{"a":[[[[],[],[]]]]}',
        expected_error_type="too_long",
    )
    assert_generated_model_json_validation(
        output_file, "Model", valid_json='{"a":[[]]}', invalid_json='{"a":[]}', expected_error_type="too_short"
    )
    assert_generated_model_json_validation(
        output_file, "B", valid_json="[[[[[]]]]]", invalid_json="[[[], [], []]]", expected_error_type="too_long"
    )


def test_main_jsonschema_root_model_type_alias_alias_cycle(output_file: Path) -> None:
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "root_model_type_alias_alias_cycle.json",
        "jsonschema",
        [*PYDANTIC_V2_ARGS, "--use-root-model-type-alias", *NO_TS_BUILTIN_ARGS],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file, "H", valid_json='{"a": [[[]]]}', invalid_json='{"a": [1]}', expected_error_type="list_type"
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="settled-order"),
        pytest.param(["--keep-model-order"], id="keep-model-order"),
    ],
)
def test_main_jsonschema_validated_root_model_beside_type_aliases(output_file: Path, extra_args: list[str]) -> None:
    """Quote the item model of a validated root where its class comes later, in a cycle or not (#8389).

    --use-type-alias keeps a root with a schema validator rule, such as uniqueItems, a RootModel class, whose base
    evaluates the root type as the module runs like that of any other RootModel.
    """
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "unique_items_root_model_beside_type_aliases.json",
        "jsonschema",
        [
            *PYDANTIC_V2_ARGS,
            "--use-type-alias",
            "--schema-validator-type",
            "pydantic-v2",
            *extra_args,
            *NO_TS_BUILTIN_ARGS,
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        "Order",
        valid_json='{"lines": [{"sku": "a"}, {"sku": "b"}], "menu": [{"label": "x", "children": [{"label": "y"}]}]}',
        invalid_json='{"menu": [{"label": "x", "children": [{"label": "y"}, {"label": "y"}]}]}',
        expected_error_type="value_error",
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(
            [
                "--additional-imports",
                "decimal.Decimal,http.HTTPStatus",
                "--read-const-beside-enum",
                "--use-subclass-enum",
            ],
            id="names-kept-unquoted",
        ),
        pytest.param(["--use-root-model-sequence-interface"], id="sequence-interface"),
        pytest.param(
            ["--read-const-beside-enum", "--use-subclass-enum", "--collapse-root-models"], id="enum-member-literal"
        ),
        pytest.param(
            ["--custom-template-dir", str(DATA_PATH / "templates_root_model_without_generic")], id="custom-template"
        ),
    ],
)
def test_main_jsonschema_validated_root_model_base_names(output_file: Path, extra_args: list[str]) -> None:
    """Quote only the later names that a base of a validated root's class evaluates (#8389).

    Sinks holds a class that Pydantic builds only with arbitrary_types_allowed, so its generic is Any and its items
    stay unquoted unless the base of the sequence interface names them. An imported Decimal is bound where Amounts is
    defined, and an imported HTTPStatus where Accepted writes its member. The custom template leaves the generic out, so
    no base names a root type and every name stays unquoted.
    """
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "unique_items_root_model_base_names.json",
        "jsonschema",
        [
            *PYDANTIC_V2_ARGS,
            "--use-type-alias",
            "--schema-validator-type",
            "pydantic-v2",
            "--keep-model-order",
            *extra_args,
            *NO_TS_BUILTIN_ARGS,
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        "Report",
        valid_json='{"accepted": [202], "badges": ["sale"], "sinks": [{"url": "a"}, {"url": "b"}]}',
        invalid_json='{"sinks": [{"url": "a"}, {"url": "a"}]}',
        expected_error_type="value_error",
    )


def test_main_openapi_alias_cycle_used_from_another_module_keeps_its_name(output_dir: Path) -> None:
    """Keep the name of another module's alias whose value reaches a cycle of quoted aliases (#7652).

    ``foo.A`` is ``list["B"]``, ``B`` is ``list["C"]`` and ``C`` is ``list[A]``: writing ``A``'s value in ``bar`` would
    name an alias of the cycle again, whose quoted name ``bar`` cannot resolve either, so ``bar`` keeps ``foo.A``.
    """
    run_main_case(
        output_dir,
        OPEN_API_DATA_PATH / "root_model_type_alias_constrained_cycle_modular.json",
        "openapi",
        ["--output-model-type", "dataclasses.dataclass", *NO_TS_BUILTIN_ARGS],
    )


def test_main_openapi_root_model_type_alias_constrained_cycle_modular(output_dir: Path) -> None:
    run_main_case(
        output_dir,
        OPEN_API_DATA_PATH / "root_model_type_alias_constrained_cycle_modular.json",
        "openapi",
        [*PYDANTIC_V2_ARGS, "--use-root-model-type-alias", *NO_TS_BUILTIN_ARGS],
        force_exec_validation=True,
    )


def test_main_jsonschema_validated_root_model_same_short_name_keep_model_order(output_dir: Path) -> None:
    """Quote the class of a later item model, and not one of another module by its short name (#8389).

    v2.Parts holds v2.Product. v2.Assignees holds v1.Contact, though v2 has a later Contact of its own.
    """
    run_main_case(
        output_dir,
        JSON_SCHEMA_DATA_PATH / "unique_items_root_model_same_short_name.json",
        "jsonschema",
        [
            *PYDANTIC_V2_ARGS,
            "--use-type-alias",
            "--schema-validator-type",
            "pydantic-v2",
            "--keep-model-order",
            *NO_TS_BUILTIN_ARGS,
        ],
        runtime_validation_module="v2",
        runtime_validation_model_name="Ticket",
        runtime_validation_data={
            "owner": {"email": "a", "assignees": [{"email": "b"}, {"email": "c"}]},
            "parts": [{"sku": "x"}],
        },
    )
