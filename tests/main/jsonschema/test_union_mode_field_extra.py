"""A schema ``union_mode`` that a field keeps as an extra (``--field-extra-keys union_mode``).

A field of a Pydantic v2 model or dataclass writes a kept ``union_mode`` that names a Pydantic mode (``smart``,
``left_to_right``) as ``--union-mode`` writes its own, which failed with an ``AttributeError`` since 0.26.0 (#7744):
kept by name, with ``--field-include-all-keys`` or as an ``x-`` key without its prefix, from an OpenAPI document, on a
nested union, on a union with a ``$ref`` member, and on a union model a property refers to (a root model, collapsed in
place, a type alias). ``--union-mode`` wins when both are set. A value that names no mode, and a mode on a field that
is no union or a discriminated one, are left out. ``--order-bool-before-float-union-members`` keeps the written order
of the own union of a field whose mode is ``left_to_right``, which Pydantic tries in that order; the unions inside its
containers, and other output types, are ordered as before.
"""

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

    from tests.main.conftest import InputFileTypeLiteral

DATA_PATH = JSON_SCHEMA_DATA_PATH / "union_mode_field_extra"

FIELDS_JSON = '{"count": 2, "firstMatch": true, "bestMatch": true, "label": 1, "position": true, "level": 1}'
"""Values each mode reads its own way: ``left_to_right`` takes the first member that accepts a value, ``smart`` the
member of the value's own type."""

FIELDS_REPR = "Reading(count=2, firstMatch=1.0, bestMatch=True, label=1.0, position=True, level=Level(root=1.0))"


@pytest.mark.cli_doc(
    options=["--field-extra-keys"],
    option_description="""Include specific extra keys in Field() definitions.

A kept `union_mode` that names a Pydantic union mode (`smart`, `left_to_right`) is written as `--union-mode` writes
it, on a field that Pydantic validates as a union.""",
    input_schema="jsonschema/union_mode_field_extra/fields.json",
    cli_args=["--field-extra-keys", "union_mode"],
    golden_output="jsonschema/union_mode_field_extra/union_mode_kept_as_field_extra[field-extra-keys].py",
)
@pytest.mark.parametrize(
    ("input_path", "input_file_type", "extra_args", "valid_json", "expected_repr"),
    [
        pytest.param(
            DATA_PATH / "fields.json",
            "jsonschema",
            ["--field-extra-keys", "union_mode"],
            FIELDS_JSON,
            FIELDS_REPR,
            id="field-extra-keys",
        ),
        pytest.param(
            DATA_PATH / "fields.json",
            "jsonschema",
            ["--field-include-all-keys"],
            FIELDS_JSON,
            FIELDS_REPR,
            id="field-include-all-keys",
        ),
        pytest.param(
            DATA_PATH / "x_prefix.json",
            "jsonschema",
            ["--field-extra-keys-without-x-prefix", "x-union_mode"],
            '{"count": 2, "firstMatch": true}',
            "Reading(count=2, firstMatch=1.0)",
            id="without-x-prefix",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "union_mode_field_extra.yaml",
            "openapi",
            ["--field-extra-keys", "union_mode"],
            '{"count": 2, "firstMatch": true}',
            "Reading(count=2, firstMatch=1.0)",
            id="openapi",
        ),
        pytest.param(
            DATA_PATH / "fields.json",
            "jsonschema",
            ["--field-extra-keys", "union_mode", "--output-model-type", "pydantic_v2.dataclass"],
            FIELDS_JSON,
            "Reading(count=2, firstMatch=1.0, bestMatch=True, label=1.0, position=True, level=1.0)",
            id="pydantic-v2-dataclass",
        ),
    ],
)
def test_union_mode_kept_as_field_extra(
    input_path: Path,
    input_file_type: InputFileTypeLiteral,
    extra_args: list[str],
    valid_json: str,
    expected_repr: str,
    output_file: Path,
    request: pytest.FixtureRequest,
) -> None:
    """Write a kept ``union_mode`` that names a Pydantic mode as ``--union-mode`` writes it (#7744)."""
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[*extra_args, "--formatters", "builtin", "--disable-timestamp"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"union_mode_field_extra_{request.node.callspec.id.replace('-', '_')}",
        model_name="Reading",
        valid_json=valid_json,
        invalid_json='{"count": "x"}',
        expected_error_type="int_parsing",
        expected_repr=expected_repr,
    )


def test_union_mode_kept_as_field_extra_not_a_mode(output_file: Path, tmp_path: Path) -> None:
    """Leave out a kept ``union_mode`` that names no mode, or sits on a field that is no union or a discriminated one.

    The output equals the one that keeps no ``union_mode``.
    """
    for kept, output_path in ((["--field-extra-keys", "union_mode"], output_file), ([], tmp_path / "unkept.py")):
        run_main_and_assert(
            input_path=DATA_PATH / "not_a_mode.json",
            output_path=output_path,
            input_file_type="jsonschema",
            extra_args=[*kept, "--formatters", "builtin", "--disable-timestamp"],
            name="model",
        )
    assert_generated_model_json_validation(
        output_file,
        module_name="union_mode_field_extra_not_a_mode",
        model_name="Pet",
        valid_json='{"weight": true, "name": "a", "animal": {"kind": "cat"}}',
        invalid_json='{"animal": {"kind": "cow"}}',
        expected_error_type="union_tag_invalid",
        expected_repr="Pet(weight=True, name='a', nickname=None, animal=Cat(kind='cat'))",
    )


@pytest.mark.parametrize("union_mode", ["smart", "left_to_right"])
def test_union_mode_kept_as_field_extra_beside_union_mode_option(
    union_mode: str, output_file: Path, tmp_path: Path
) -> None:
    """Write the ``--union-mode`` value on a field that keeps another one: the output equals the option's alone."""
    for kept, output_path in ((["--field-extra-keys", "union_mode"], output_file), ([], tmp_path / "unkept.py")):
        run_main_and_assert(
            input_path=DATA_PATH / "fields.json",
            output_path=output_path,
            input_file_type="jsonschema",
            extra_args=[*kept, "--union-mode", union_mode, "--formatters", "builtin", "--disable-timestamp"],
            name="model",
        )


@pytest.mark.parametrize(
    ("extra_args", "expected_repr"),
    [
        pytest.param([], "Gauge(count=2, value=Value(root=1.0))", id="root-model"),
        pytest.param(["--collapse-root-models"], "Gauge(count=2, value=1.0)", id="collapse"),
        pytest.param(["--use-type-alias"], "Gauge(count=2, value=1.0)", id="type-alias"),
        pytest.param(
            ["--order-bool-before-float-union-members"], "Gauge(count=2, value=Value(root=1.0))", id="root-model-order"
        ),
        pytest.param(
            ["--order-bool-before-float-union-members", "--collapse-root-models"],
            "Gauge(count=2, value=1.0)",
            id="collapse-order",
        ),
        pytest.param(
            ["--order-bool-before-float-union-members", "--use-type-alias"],
            "Gauge(count=2, value=1.0)",
            id="type-alias-order",
        ),
    ],
)
def test_union_mode_kept_as_field_extra_through_ref(
    extra_args: list[str], expected_repr: str, output_file: Path, request: pytest.FixtureRequest
) -> None:
    """Write a ``union_mode`` kept on a union model where the property that refers to it takes the union (#7744)."""
    run_main_and_assert(
        input_path=DATA_PATH / "through_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--field-extra-keys", "union_mode", *extra_args, "--formatters", "builtin", "--disable-timestamp"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"union_mode_field_extra_through_ref_{request.node.callspec.id.replace('-', '_')}",
        model_name="Gauge",
        valid_json='{"count": 2, "value": true}',
        invalid_json='{"count": "x"}',
        expected_error_type="int_parsing",
        expected_repr=expected_repr,
    )


@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "dataclasses.dataclass"])
def test_union_mode_kept_as_field_extra_keeps_member_order(
    output_model_type: str, output_file: Path, tmp_path: Path
) -> None:
    """Keep the written order of a field whose own ``union_mode`` is ``left_to_right`` under bool-before-float.

    Pydantic tries the members of such a field in their written order, so ``1`` stays ``1.0`` and is not read as
    ``True``; a field whose mode is ``smart`` takes the bool first. Output types without ``union_mode`` drop the
    keyword and reorder every union, as without it.
    """
    order = ["--order-bool-before-float-union-members", "--output-model-type", output_model_type]
    run_main_and_assert(
        input_path=DATA_PATH / "fields.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--field-extra-keys", "union_mode", *order, "--formatters", "builtin", "--disable-timestamp"],
        name="model",
    )
    if output_model_type == "dataclasses.dataclass":
        run_main_and_assert(
            input_path=DATA_PATH / "fields.json",
            output_path=tmp_path / "unkept.py",
            input_file_type="jsonschema",
            extra_args=[*order, "--formatters", "builtin", "--disable-timestamp"],
            name="model",
        )
        return
    assert_generated_model_json_validation(
        output_file,
        module_name="union_mode_field_extra_keeps_member_order",
        model_name="Reading",
        valid_json='{"count": 2, "firstMatch": 1, "bestMatch": true}',
        invalid_json='{"count": "x"}',
        expected_error_type="int_parsing",
        expected_repr="Reading(count=2, firstMatch=1.0, bestMatch=True, label=None, position=None, level=None)",
    )


def test_union_mode_kept_as_field_extra_orders_unions_inside_containers(output_file: Path) -> None:
    """Order the union inside a container field that keeps a ``union_mode``: Pydantic validates it in smart mode.

    The mode governs only the field's own union, so ``list[float | bool]`` and ``dict[str, float | bool]`` are written
    with the bool member first, as without the keyword.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "containers.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--field-extra-keys",
            "union_mode",
            "--order-bool-before-float-union-members",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        name="model",
    )
