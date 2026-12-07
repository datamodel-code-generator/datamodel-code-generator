"""Tests for dataclass model field generation."""

from __future__ import annotations

import pytest

from datamodel_code_generator.model.dataclass import DataClass, DataModelField
from datamodel_code_generator.reference import Reference
from datamodel_code_generator.types import DataType


def test_data_model_field_process_const() -> None:
    field = DataModelField(name="test_field", data_type=DataType(type="str"), required=True, extras={"const": "v1"})

    field.process_const()

    assert field.const is True
    assert field.nullable is False
    assert field.data_type.literals == ["v1"]
    assert field.default == "v1"


def test_data_model_field_process_const_no_const() -> None:
    """Test process_const when no const is in extras."""
    field = DataModelField(name="test_field", data_type=DataType(type="str"), required=True, extras={})

    original_nullable = field.nullable
    original_default = field.default
    original_const = field.const

    field.process_const()

    assert field.const == original_const
    assert field.nullable == original_nullable
    assert field.default == original_default


@pytest.mark.parametrize(
    ("extras", "strip_default_none", "expected"),
    [
        pytest.param({"repr": False}, False, "field(repr=False, default=None)", id="metadata"),
        pytest.param({"kw_only": True}, False, "field(kw_only=True, default=None)", id="keyword-only"),
        pytest.param({"repr": False}, True, "field(repr=False)", id="stripped-metadata"),
        pytest.param({"init": False}, False, "field(init=False, default=None)", id="init-disabled"),
        pytest.param({"init": False}, True, "field(init=False, default=None)", id="stripped-init-disabled"),
    ],
)
def test_data_model_field_optional_none_preserves_field_semantics(
    extras: dict[str, bool],
    strip_default_none: bool,
    expected: str,
) -> None:
    """Preserve optional defaults whenever field metadata bypasses the template default."""
    field = DataModelField(
        name="value",
        data_type=DataType(type="str"),
        default=None,
        required=False,
        strip_default_none=strip_default_none,
        extras=extras,
    )

    assert str(field) == expected


def test_data_model_field_init_false_preserves_default_factory() -> None:
    """Do not add a competing None default when init-disabled fields use a factory."""
    field = DataModelField(
        name="value",
        data_type=DataType(type="list"),
        default=None,
        required=False,
        extras={"default_factory": "list", "init": False},
    )

    assert str(field) == "field(default_factory=list, init=False)"


def test_data_model_field_init_false_prefers_computed_nested_default_factory() -> None:
    """A computed nested factory must replace the otherwise necessary None default."""
    nested_reference = Reference(path="Nested", original_name="Nested", name="Nested")
    DataClass(reference=nested_reference, fields=[])
    field = DataModelField(
        name="value",
        data_type=DataType(reference=nested_reference),
        default=None,
        required=False,
        extras={"init": False},
        use_default_factory_for_optional_nested_models=True,
    )

    assert str(field) == "field(init=False, default_factory=Nested)"


def test_data_model_field_nested_constructor_rejects_recursive_mapping_factories() -> None:
    """Self- and mutually recursive defaults must not generate recursive factories."""
    node_reference = Reference(path="Node", original_name="Node", name="Node")
    DataClass(
        reference=node_reference,
        fields=[
            DataModelField(
                name="metadata",
                data_type=DataType(is_dict=True),
                default={},
            ),
            DataModelField(
                name="child",
                data_type=DataType(reference=node_reference),
                default={},
            ),
        ],
    )
    field = DataModelField(
        name="node",
        data_type=DataType(reference=node_reference),
        default={},
    )

    assert str(field) == "field(default_factory=dict)"

    left_reference = Reference(path="Left", original_name="Left", name="Left")
    right_reference = Reference(path="Right", original_name="Right", name="Right")
    DataClass(
        reference=left_reference,
        fields=[
            DataModelField(
                name="right",
                data_type=DataType(reference=right_reference),
                default={},
            ),
        ],
    )
    DataClass(
        reference=right_reference,
        fields=[
            DataModelField(
                name="left",
                data_type=DataType(reference=left_reference),
                default={},
            ),
        ],
    )
    field.data_type = DataType(reference=left_reference)

    assert str(field) == "field(default_factory=dict)"


@pytest.mark.parametrize(
    ("data_type", "default", "expected"),
    [
        pytest.param(
            DataType(is_dict=True),
            {"value": "preset"},
            "field(default_factory=lambda: {'value': 'preset'})",
            id="mapping",
        ),
        pytest.param(
            DataType(data_types=[DataType(is_mapping=True), DataType(type="str")]),
            {"value": "preset"},
            "field(default_factory=lambda: {'value': 'preset'})",
            id="mapping-union",
        ),
        pytest.param(
            DataType(type="str"),
            {"unknown": "preset"},
            "field(default_factory=lambda: {'unknown': 'preset'})",
            id="non-model",
        ),
    ],
)
def test_data_model_field_preserves_plain_mapping_default(
    data_type: DataType,
    default: dict[str, str],
    expected: str,
) -> None:
    """Keep mapping factories when no nested dataclass constructor applies."""
    field = DataModelField(name="value", data_type=data_type, default=default)

    assert str(field) == expected


@pytest.mark.parametrize(
    ("const", "default", "type_"),
    [
        (True, False, "bool"),
        (3, 0, "int"),
        ("fast", "", "str"),
    ],
)
def test_data_model_field_process_const_preserves_explicit_falsy_default(
    const: bool | int | str,
    default: bool | int | str,
    type_: str,
) -> None:
    """Do not treat explicit falsy schema defaults as missing defaults."""
    field = DataModelField(
        name="test_field",
        data_type=DataType(type=type_),
        default=default,
        has_default=True,
        extras={"const": const},
    )

    field.process_const()

    assert field.const is True
    assert field.nullable is False
    assert field.data_type.literals == [const]
    assert field.default == default
