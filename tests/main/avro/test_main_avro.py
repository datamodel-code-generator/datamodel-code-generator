"""Tests for Avro schema code generation."""

from __future__ import annotations

import json
import operator
import warnings
from contextlib import nullcontext
from decimal import Inexact, Rounded, localcontext
from typing import TYPE_CHECKING, cast

import pytest

from datamodel_code_generator import (
    DataModelType,
    DatetimeClassType,
    DefaultValueType,
    DefaultValueTypeWarning,
    Error,
    InputFileType,
    generate,
    load_data,
)
from datamodel_code_generator.__main__ import Exit
from datamodel_code_generator.format import Formatter, PythonVersion, is_supported_in_black
from datamodel_code_generator.parser.avro import convert_avro_schema_data
from tests.conftest import assert_inputs_not_mutated, assert_mutable_copy_is_isolated, assert_output
from tests.main.conftest import (
    AVRO_DATA_PATH,
    BACKEND_GOLDEN_CASES,
    BACKEND_GOLDEN_TARGET_ARGS,
    CURRENT_PYTHON_VERSION,
    LEGACY_BLACK_SKIP,
    _generated_model,
    assert_generated_model_json_validation,
    get_current_version_args,
    run_generate_file_and_assert,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

_CURRENT_PYTHON_VERSION = PythonVersion(CURRENT_PYTHON_VERSION)
_SKIP_BLACK = pytest.mark.skipif(
    not is_supported_in_black(_CURRENT_PYTHON_VERSION),
    reason=f"Installed black doesn't support Python {CURRENT_PYTHON_VERSION}",
)


def _append_mutation_marker(value: object) -> None:
    cast("list[object]", value).append("__mutated__")


def test_convert_avro_schema_data_isolates_raw_lists() -> None:
    """Keep converted Avro metadata and enum lists independent from raw schema input."""
    raw_schema = cast("dict[str, object]", load_data((AVRO_DATA_PATH / "constructs.avsc").read_text(encoding="utf-8")))
    converted = convert_avro_schema_data(raw_schema)
    raw_id_field = next(
        field for field in cast("list[dict[str, object]]", raw_schema["fields"]) if field["name"] == "id"
    )
    raw_status_field = next(
        field for field in cast("list[dict[str, object]]", raw_schema["fields"]) if field["name"] == "status"
    )
    raw_status_type = cast("dict[str, object]", raw_status_field["type"])
    definitions = cast("dict[str, dict[str, object]]", converted["definitions"])
    record_schema = definitions["User"]
    field_schema = cast("dict[str, object]", record_schema["properties"])["id"]
    enum_schema = converted["definitions"]["Status"]

    assert_mutable_copy_is_isolated(
        original=raw_schema["aliases"],
        copied=record_schema["x-avro-aliases"],
        mutate_copied=_append_mutation_marker,
        label="Avro record aliases",
    )
    assert_mutable_copy_is_isolated(
        original=raw_id_field["aliases"],
        copied=field_schema["x-avro-aliases"],
        mutate_copied=_append_mutation_marker,
        label="Avro field aliases",
    )
    assert_mutable_copy_is_isolated(
        original=raw_status_type["symbols"],
        copied=enum_schema["enum"],
        mutate_copied=_append_mutation_marker,
        label="Avro enum symbols",
    )


@_SKIP_BLACK
def test_main_avro_constructs(output_file: Path) -> None:
    """Generate models for Avro primitive, complex, named, union, default, and logical types."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=AVRO_DATA_PATH / "constructs.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=get_current_version_args("--use-field-description"),
        force_exec_validation=True,
    )


def test_main_avro_fixed_reference_default(output_file: Path) -> None:
    """Decode defaults for both inline and previously declared fixed schemas."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "fixed_reference_default.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("fixture", "output_model_type", "type_overrides", "backend"),
    [
        pytest.param("record_default_other_namespace", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("record_default_other_namespace", DataModelType.DataclassesDataclass, {}, "dataclass"),
        pytest.param("record_default_other_namespace", DataModelType.MsgspecStruct, {}, "msgspec"),
        pytest.param(
            "record_default_other_namespace",
            DataModelType.PydanticV2BaseModel,
            {"Money": "builtins.bytes"},
            "pydantic_v2_bytes",
            id="type-overrides",
        ),
        pytest.param("record_default_shadowed_namespace", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("record_default_shadowed_namespace", DataModelType.DataclassesDataclass, {}, "dataclass"),
        pytest.param("record_default_shadowed_namespace", DataModelType.MsgspecStruct, {}, "msgspec"),
    ],
    ids=[
        "pydantic_v2",
        "dataclass",
        "msgspec",
        "type-overrides",
        "shadowed-pydantic_v2",
        "shadowed-dataclass",
        "shadowed-msgspec",
    ],
)
def test_main_avro_record_default_from_another_namespace(
    output_file: Path, fixture: str, output_model_type: DataModelType, type_overrides: dict[str, str], backend: str
) -> None:
    """Read a record or fixed default against the named schema it refers to, whichever namespace refers to it.

    A namespace that defines a schema of the same name does not take the default. msgspec decodes no
    union of untagged Structs, so msgspec output warns about the root union.
    """
    with (
        pytest.warns(UserWarning, match=r"msgspec cannot decode the union Model")
        if output_model_type == DataModelType.MsgspecStruct
        else nullcontext()
    ):
        run_main_and_assert(
            input_path=AVRO_DATA_PATH / f"{fixture}.avsc",
            output_path=output_file,
            input_file_type="avro",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--output-model-type",
                output_model_type.value,
                *(["--type-overrides", json.dumps(type_overrides)] if type_overrides else []),
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )
    with _generated_model(output_file, f"generated_{fixture}_{backend}", "Consumer") as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n")


@pytest.mark.parametrize(
    ("fixture", "output_model_type", "type_overrides", "backend"),
    [
        pytest.param("union_default_matching_branch", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_matching_branch", DataModelType.DataclassesDataclass, {}, "dataclass"),
        pytest.param("union_default_matching_branch", DataModelType.MsgspecStruct, {}, "msgspec"),
        pytest.param(
            "union_default_matching_branch",
            DataModelType.PydanticV2BaseModel,
            {"Money": "builtins.bytes"},
            "pydantic_v2_bytes",
        ),
        pytest.param("union_default_string_branch", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_string_branch", DataModelType.DataclassesDataclass, {}, "dataclass"),
        pytest.param("union_default_enum_branch", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_fixed_branch", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_int_branch", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_record_missing_field", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_record_field_value", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_record_array_field", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_record_map_field", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_record_namespace", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_bytes_code_points", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
        pytest.param("union_default_fixed_code_points", DataModelType.PydanticV2BaseModel, {}, "pydantic_v2"),
    ],
    ids=[
        "pydantic_v2",
        "dataclass",
        "msgspec",
        "type-overrides",
        "string-pydantic_v2",
        "string-dataclass",
        "enum-pydantic_v2",
        "fixed-pydantic_v2",
        "int-pydantic_v2",
        "record-missing-field-pydantic_v2",
        "record-field-value-pydantic_v2",
        "record-array-field-pydantic_v2",
        "record-map-field-pydantic_v2",
        "record-namespace-pydantic_v2",
        "bytes-code-points-pydantic_v2",
        "fixed-code-points-pydantic_v2",
    ],
)
def test_main_avro_union_default_reads_first_matching_branch(
    output_file: Path, fixture: str, output_model_type: DataModelType, type_overrides: dict[str, str], backend: str
) -> None:
    """Read the default of a union field against the first branch it fits, not the first branch (Avro 1.12).

    A branch fits a default that is a valid value of it: a symbol of an enum, a string of the size of a fixed, an int
    in 32 bits, a bytes or fixed of code points 0 through 255, a record with every field it has no default for, each of
    them valid, in the namespace of the record.
    msgspec decodes no union of untagged Structs, so msgspec output warns about the root union.
    """
    with (
        pytest.warns(UserWarning, match=r"msgspec cannot decode the union Model")
        if output_model_type == DataModelType.MsgspecStruct
        else nullcontext()
    ):
        run_main_and_assert(
            input_path=AVRO_DATA_PATH / f"{fixture}.avsc",
            output_path=output_file,
            input_file_type="avro",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--output-model-type",
                output_model_type.value,
                *(["--type-overrides", json.dumps(type_overrides)] if type_overrides else []),
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )
    with _generated_model(
        output_file,
        f"generated_{fixture}_{backend}",
        "StringBranch" if fixture == "union_default_string_branch" else "R",
    ) as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n")


@pytest.mark.parametrize(
    ("output_model_type", "backend"),
    [
        (DataModelType.PydanticV2BaseModel, "pydantic_v2"),
        (DataModelType.DataclassesDataclass, "dataclass"),
        (DataModelType.MsgspecStruct, "msgspec"),
    ],
)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_avro_container_bytes_defaults(
    output_file: Path, output_model_type: DataModelType, backend: str, entrypoint: str
) -> None:
    """Preserve bytes, fixed leaves, strings, order, scope, and isolated defaults through generation.

    msgspec decodes no union of bytes and str, so msgspec output warns about it.
    """
    input_path = AVRO_DATA_PATH / "container_bytes_defaults.avsc"
    with (
        pytest.warns(UserWarning, match=r"it holds the str-like members (bytes, str|str, bytes),")
        if output_model_type == DataModelType.MsgspecStruct
        else nullcontext()
    ):
        if entrypoint == "cli":
            run_main_and_assert(
                input_path=input_path,
                output_path=output_file,
                input_file_type="avro",
                extra_args=[
                    "--target-python-version",
                    "3.10",
                    "--output-model-type",
                    output_model_type.value,
                    "--disable-timestamp",
                    "--formatters",
                    "builtin",
                ],
                force_exec_validation=True,
            )
        else:
            run_generate_file_and_assert(
                input_path=input_path,
                output_path=output_file,
                input_file_type=InputFileType.Avro,
                output_model_type=output_model_type,
                target_python_version=PythonVersion.PY_310,
                disable_timestamp=True,
                formatters=[Formatter.BUILTIN],
                use_annotated=output_model_type == DataModelType.MsgspecStruct,
                field_constraints=output_model_type == DataModelType.MsgspecStruct,
            )
    with _generated_model(
        output_file, f"generated_container_defaults_{backend}_{entrypoint}", "ContainerDefaults"
    ) as model:
        first = model()
        first.array.append(b"changed")
        first.mapping["z"] = b"changed"
        first.nested[0]["z"].append(b"changed")
        rendered = repr(model())
    assert_output(f"{rendered}\n")


@pytest.mark.parametrize("fixture_name", ["container_bytes_defaults.avsc", "bytes_default_controls.yaml"])
def test_avro_bytes_defaults_raw_input_unchanged(output_file: Path, fixture_name: str) -> None:
    """Keep raw default objects intact, including already decoded bytes from YAML."""
    input_path = AVRO_DATA_PATH / fixture_name
    raw_schema = load_data(input_path.read_text(encoding="utf-8"))
    with assert_inputs_not_mutated({"schema": raw_schema}):
        generate(
            input_=raw_schema,
            output=output_file,
            input_file_type=InputFileType.Avro,
            input_filename=fixture_name,
            output_model_type=DataModelType.PydanticV2BaseModel,
            target_python_version=PythonVersion.PY_310,
            disable_timestamp=True,
            formatters=[Formatter.BUILTIN],
        )
    assert_output(output_file.read_text(encoding="utf-8"), name="model", suffix=".py")


@pytest.mark.parametrize(
    ("output_model_type", "backend", "datetime_class"),
    [
        (DataModelType.PydanticV2BaseModel, "pydantic_v2", None),
        (DataModelType.DataclassesDataclass, "dataclass", None),
        (DataModelType.MsgspecStruct, "msgspec", None),
        (DataModelType.TypingTypedDict, "typed_dict", None),
        (DataModelType.DataclassesDataclass, "dataclass_datetime", DatetimeClassType.Datetime),
        (DataModelType.MsgspecStruct, "msgspec_datetime", DatetimeClassType.Datetime),
        (DataModelType.TypingTypedDict, "typed_dict_datetime", DatetimeClassType.Datetime),
    ],
)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("fixture", ["temporal_defaults", "temporal_defaults_simple"])
def test_avro_temporal_defaults(
    output_file: Path,
    output_model_type: DataModelType,
    backend: str,
    datetime_class: DatetimeClassType | None,
    entrypoint: str,
    fixture: str,
) -> None:
    """Preserve temporal units, timezone, precision, nested defaults and backend type policies."""
    input_path = AVRO_DATA_PATH / f"{fixture}.avsc"
    # Keep the nested constructor regression independent of formatter layout differences.
    builtin = fixture == "temporal_defaults"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="avro",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--output-model-type",
                output_model_type.value,
                "--disable-timestamp",
                *(["--formatters", "builtin"] if builtin else []),
                *(["--output-datetime-class", datetime_class.value] if datetime_class else []),
            ],
            force_exec_validation=True,
        )
    else:
        run_generate_file_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=InputFileType.Avro,
            output_model_type=output_model_type,
            output_datetime_class=datetime_class,
            target_python_version=PythonVersion.PY_310,
            disable_timestamp=True,
            **({"formatters": [Formatter.BUILTIN]} if builtin else {}),
            use_annotated=output_model_type == DataModelType.MsgspecStruct,
            field_constraints=output_model_type == DataModelType.MsgspecStruct,
        )
    if output_model_type == DataModelType.TypingTypedDict:
        return
    with _generated_model(output_file, f"generated_{fixture}_{backend}_{entrypoint}", "TemporalDefaults") as model:
        assert_output(f"{model()!r}\n", name="runtime")
        if output_model_type == DataModelType.PydanticV2BaseModel:
            model.model_config["validate_default"] = True
            model.model_rebuild(force=True)
            assert_output(f"{model()!r}\n", name="runtime")


def test_avro_temporal_defaults_preserve_raw_input(output_file: Path) -> None:
    """Keep integer defaults untouched through raw API generation and public conversion."""
    raw_schema = load_data((AVRO_DATA_PATH / "temporal_defaults.avsc").read_text(encoding="utf-8"))
    with assert_inputs_not_mutated({"schema": raw_schema}):
        generate(
            raw_schema,
            output=output_file,
            input_file_type=InputFileType.Avro,
            input_filename="temporal_defaults.avsc",
            disable_timestamp=True,
            target_python_version=PythonVersion.PY_310,
            formatters=[Formatter.BUILTIN],
        )
        converted = convert_avro_schema_data(raw_schema)
    assert_output(output_file.read_text(encoding="utf-8"), name="model", suffix=".py")
    rendered = "\n".join(f"{name}: {field['default']!r}" for name, field in converted["properties"].items())
    assert_output(f"{rendered}\n")


@pytest.mark.parametrize(
    ("output_model_type", "backend"),
    [
        (DataModelType.PydanticV2BaseModel, "pydantic_v2"),
        (DataModelType.DataclassesDataclass, "dataclass"),
        (DataModelType.MsgspecStruct, "msgspec"),
    ],
)
def test_avro_mapped_logical_defaults(output_file: Path, output_model_type: DataModelType, backend: str) -> None:
    """Preserve physical defaults when temporal, decimal and duration formats are remapped."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "mapped_logical_defaults.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type.value,
            "--collapse-root-models",
            "--type-mappings",
            "date=integer",
            "time=integer",
            "date-time=integer",
            "date-time-local=integer",
            "decimal=binary",
            "duration=binary",
        ],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"mapped_defaults_{backend}", "MappedDefaults") as model:
        assert_output(f"{model()!r}\n", name="mapped_logical_defaults")
        if output_model_type == DataModelType.PydanticV2BaseModel:
            model.model_config["validate_default"] = True
            model.model_rebuild(force=True)
            assert_output(f"{model()!r}\n", name="mapped_logical_defaults")


@pytest.mark.parametrize(
    ("output_model_type", "backend"),
    [
        (DataModelType.PydanticV2BaseModel, "pydantic_v2"),
        (DataModelType.DataclassesDataclass, "dataclass"),
        (DataModelType.MsgspecStruct, "msgspec"),
    ],
)
@pytest.mark.parametrize(
    ("mapped_to", "mappings"),
    [
        ("string", ["decimal=string", "duration=string", "date=string"]),
        ("number", ["decimal=number", "date=number"]),
    ],
    ids=["string", "number"],
)
def test_avro_remapped_logical_defaults(
    output_file: Path, output_model_type: DataModelType, backend: str, mapped_to: str, mappings: list[str]
) -> None:
    """Write a logical default in the first form its field's type takes where ``--type-mappings`` remaps the type.

    Without ``--collapse-root-models`` the classes of a named decimal and duration ``fixed`` stay, and a field of one,
    and the items of a list of them, are read as the type the class holds. Mapped to ``str``, they get the text, and a
    union of a date and a timestamp that the mappings write as ``str | AwareDatetime`` takes the text, as no member is a
    date. Mapped to ``float``, the decimal keeps its object, as ``float`` takes neither the text nor the bytes Avro
    encodes, and the union, written as ``float | AwareDatetime``, takes the day count.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "remapped_logical_defaults.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type.value,
            "--type-mappings",
            *mappings,
        ],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"remapped_defaults_{mapped_to}_{backend}", "Ledger") as model:
        assert_output(f"{model()!r}\n", name="remapped_logical_defaults")


@pytest.mark.parametrize(
    "output_model_type",
    [DataModelType.PydanticV2BaseModel, DataModelType.PydanticV2Dataclass],
    ids=["model", "dataclass"],
)
@pytest.mark.parametrize(
    ("fixture", "model_name"),
    [("strict_remapped_logical_defaults", "Stop"), ("invalid_temporal_default_date_max", "Invalid")],
    ids=["nested", "out_of_range"],
)
def test_avro_strict_remapped_logical_defaults(
    output_file: Path, output_model_type: DataModelType, fixture: str, model_name: str
) -> None:
    """Write the value Avro encodes where a Pydantic strict class holds a logical type kept physical.

    ``--type-mappings`` keeps the date, decimal and duration physical and ``--strict-types`` writes them as strict
    classes. ``StrictInt`` and ``StrictBytes`` take the integer and the bytes as ``int`` and ``bytes`` do: in a field,
    in the items of a list, the values of a map, the fields of a record default and a named ``fixed``, and also for a
    date outside Python's range, which only the logical type cannot hold.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / f"{fixture}.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type.value,
            "--type-mappings",
            "date=integer",
            "decimal=binary",
            "duration=binary",
            "--strict-types",
            "int",
            "bytes",
        ],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"strict_remapped_{fixture}_{output_model_type.name}", model_name) as model:
        assert_output(f"{model()!r}\n", name="defaults")


@pytest.mark.parametrize(
    "output_model_type",
    [
        DataModelType.PydanticV2BaseModel,
        DataModelType.PydanticV2Dataclass,
        DataModelType.DataclassesDataclass,
        DataModelType.MsgspecStruct,
    ],
    ids=["pydantic", "pydantic-dataclass", "dataclass", "msgspec"],
)
def test_avro_container_override_logical_defaults(output_file: Path, output_model_type: DataModelType) -> None:
    """Read the items and values of a container that ``--type-overrides`` spells by the types it spells.

    ``list[int]`` and ``dict[str, int]`` over an array and a map of dates take the day counts Avro encodes, as a date
    field that an ``int`` override replaces does. A date default of a union with an array of dates is read by the date
    member, which the array beside it does not change.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "container_override_logical_defaults.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type.value,
            "--type-overrides",
            json.dumps({"Trip.days": "list[int]", "Trip.byName": "dict[str,int]"}),
        ],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"container_override_{output_model_type.name}", "Trip") as model:
        assert_output(f"{model()!r}\n", name="defaults")


@pytest.mark.parametrize(
    "case",
    json.loads((AVRO_DATA_PATH / "logical_default_overrides.json").read_text(encoding="utf-8")),
    ids=operator.itemgetter("name"),
)
def test_avro_overridden_logical_defaults(output_file: Path, capsys: pytest.CaptureFixture[str], case: dict) -> None:
    """Preserve physical overrides alongside logical defaults and revalidate their Python dumps."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / f"{case['fixture']}.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--type-overrides",
            json.dumps(case["overrides"]),
            *case["args"],
        ],
        force_exec_validation=True,
        capsys=capsys,
        assert_no_stderr=True,
    )
    for role, model_name in zip(
        ("runtime", "auxiliary"), [case["model"], *case.get("auxiliary_models", [])], strict=False
    ):
        with _generated_model(output_file, f"overridden_logical_defaults_{case['name']}", model_name) as model:
            instance = model()
            assert_output(f"{instance!r}\n{instance.model_dump(by_alias=True)!r}\n", name=role)
            instance = model.model_validate(instance.model_dump(by_alias=True))
            assert_output(f"{instance!r}\n{instance.model_dump(by_alias=True)!r}\n", name=role)
            model.model_config["validate_default"] = True
            model.model_rebuild(force=True)
            instance = model()
            assert_output(f"{instance!r}\n{instance.model_dump(by_alias=True)!r}\n", name=role)


@pytest.mark.parametrize(
    ("fixture", "overrides"),
    [
        ("invalid_temporal_default_nanos_precision", {"Invalid.value": "int"}),
        ("decimal_defaults_simple", {"DecimalDefaults.positive": "bytes"}),
        ("invalid_temporal_default_nanos_precision", {"Invalid.value": "int | None"}),
        ("invalid_temporal_default_nanos_precision", {"Invalid.value": "typing.Optional[int]"}),
        ("decimal_defaults_simple", {"DecimalDefaults.positive": "bytes | None"}),
        ("decimal_defaults_simple", {"DecimalDefaults.positive": "None | bytes"}),
        ("decimal_defaults_simple", {"DecimalDefaults.positive": "typing.Optional[bytes]"}),
        ("decimal_defaults_simple", {"DecimalDefaults.positive": "bytes | Decimal"}),
    ],
)
def test_avro_builtin_name_override_keeps_physical_default(
    output_file: Path, capsys: pytest.CaptureFixture[str], fixture: str, overrides: dict[str, str]
) -> None:
    """Keep the physical default of a field that ``int`` or ``bytes`` replaces, alone or unioned with ``None``.

    A bare name takes it as a ``builtins.*`` path does; a union with another type keeps the logical default.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / f"{fixture}.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--type-overrides",
            json.dumps(overrides),
        ],
        force_exec_validation=True,
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.parametrize(
    "mappings",
    [
        pytest.param(("date=date", "time=time"), id="date_time"),
        pytest.param(("date=string", "time=string"), id="strings"),
    ],
)
def test_avro_mapped_temporal_strings(output_file: Path, mappings: tuple[str, str]) -> None:
    """Retain logical defaults for matching formats and explicit string output."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "temporal_defaults_simple.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--type-mappings",
            *mappings,
        ],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "mapped_temporal_defaults", "TemporalDefaults") as model:
        model.model_config["validate_default"] = True
        model.model_rebuild(force=True)
        assert_output(f"{model()!r}\n", name="runtime")


def test_main_avro_temporal_default_controls(output_file: Path) -> None:
    """Leave ordinary defaults, unsupported annotations and temporal fields without defaults unchanged."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "temporal_default_controls.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=["--target-python-version", "3.10", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )


def test_main_avro_temporal_defaults_unused_by_typed_dict(output_file: Path) -> None:
    """Do not normalize unused defaults for backends which do not emit them."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "invalid_temporal_default_nanos_precision.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--output-model-type",
            DataModelType.TypingTypedDict.value,
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "type_options",
    [
        pytest.param(["--type-overrides", "{}"], id="type_overrides0"),
        pytest.param(["--type-overrides", json.dumps({"Other.value": "builtins.int"})], id="type_overrides1"),
    ],
)
@pytest.mark.parametrize(
    ("fixture", "message"),
    [
        ("date_min", "Avro date default is outside the Python date range"),
        ("date_max", "Avro date default is outside the Python date range"),
        ("date_huge", "Avro date default is outside the Python date range"),
        ("time_millis_negative", "Avro time-millis default must be within a single day"),
        ("time_millis_next_day", "Avro time-millis default must be within a single day"),
        ("time_micros_negative", "Avro time-micros default must be within a single day"),
        ("time_micros_next_day", "Avro time-micros default must be within a single day"),
        ("timestamp_min", "Avro timestamp-micros default is outside the Python datetime range"),
        ("timestamp_max", "Avro timestamp-micros default is outside the Python datetime range"),
        ("local_huge", "Avro local-timestamp-millis default is outside the Python datetime range"),
        ("nanos_precision", "Avro timestamp-nanos default cannot be represented exactly at microsecond precision"),
        ("local_nanos_precision", "Avro local-timestamp-nanos default cannot be represented exactly"),
    ],
)
def test_main_avro_unrepresentable_temporal_default(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    fixture: str,
    message: str,
    type_options: list[str],
) -> None:
    """Report only temporal range and exactness errors through the real CLI.

    Also where an override names another class: the record's class keeps the logical type, which cannot hold the
    default.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / f"invalid_temporal_default_{fixture}.avsc",
        output_path=output_file,
        input_file_type="avro",
        expected_exit=Exit.ERROR,
        extra_args=type_options,
        capsys=capsys,
        expected_stderr_contains=message,
    )


@pytest.mark.parametrize(
    "fixture",
    [
        "date_min",
        "date_max",
        "date_huge",
        "time_millis_negative",
        "time_millis_next_day",
        "time_micros_negative",
        "time_micros_next_day",
        "timestamp_min",
        "timestamp_max",
        "local_huge",
        "nanos_precision",
        "local_nanos_precision",
    ],
)
def test_main_avro_unrepresentable_temporal_default_of_the_root_class(
    output_file: Path, capsys: pytest.CaptureFixture[str], fixture: str
) -> None:
    """Write the root record once under ``--class-name`` so an override of that class reaches the field.

    The record has no class of its own that keeps the logical type, so the default the logical type cannot hold is
    not reported.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / f"invalid_temporal_default_{fixture}.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--class-name",
            "Renamed",
            "--aliases",
            json.dumps({"Renamed.value": "count"}),
            "--type-overrides",
            json.dumps({"Renamed.count": "builtins.int"}),
        ],
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.parametrize(
    ("output_model_type", "backend"),
    [
        (DataModelType.PydanticV2BaseModel, "pydantic_v2"),
        (DataModelType.PydanticV2Dataclass, "pydantic_dataclass"),
        (DataModelType.DataclassesDataclass, "dataclass"),
        (DataModelType.MsgspecStruct, "msgspec"),
        (DataModelType.TypingTypedDict, "typed_dict"),
    ],
)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("fixture", ["decimal_defaults", "decimal_defaults_simple"])
@pytest.mark.parametrize("deserialize", [False, True])
def test_avro_decimal_defaults(
    output_file: Path,
    output_model_type: DataModelType,
    backend: str,
    entrypoint: str,
    fixture: str,
    deserialize: bool,
) -> None:
    """Preserve signed coefficients and scale despite restrictive decimal contexts."""
    input_path = AVRO_DATA_PATH / f"{fixture}.avsc"
    builtin = fixture == "decimal_defaults"
    with localcontext() as context:
        context.prec = 2
        context.capitals = 0
        context.traps[Inexact] = True
        context.traps[Rounded] = True
        if entrypoint == "cli":
            run_main_and_assert(
                input_path=input_path,
                output_path=output_file,
                input_file_type="avro",
                extra_args=[
                    "--target-python-version",
                    "3.10",
                    "--disable-timestamp",
                    "--output-model-type",
                    output_model_type.value,
                    *(["--formatters", "builtin"] if builtin else []),
                    *(["--deserialize-default-values", "decimal"] if deserialize else []),
                ],
                force_exec_validation=True,
            )
        else:
            run_generate_file_and_assert(
                input_path=input_path,
                output_path=output_file,
                input_file_type=InputFileType.Avro,
                output_model_type=output_model_type,
                target_python_version=PythonVersion.PY_310,
                disable_timestamp=True,
                **({"formatters": [Formatter.BUILTIN]} if builtin else {}),
                deserialize_default_values=[DefaultValueType.Decimal] if deserialize else [],
                use_annotated=output_model_type == DataModelType.MsgspecStruct,
                field_constraints=output_model_type == DataModelType.MsgspecStruct,
            )
        if output_model_type == DataModelType.TypingTypedDict:
            return
        with _generated_model(output_file, f"generated_{fixture}_{backend}_{entrypoint}", "DecimalDefaults") as model:
            assert_output(f"{model()!r}\n", name="runtime")
            if output_model_type == DataModelType.PydanticV2BaseModel:
                model.model_config["validate_default"] = True
                model.model_rebuild(force=True)
                assert_output(f"{model()!r}\n", name="runtime")


@pytest.mark.parametrize("fixture", ["decimal_defaults.avsc", "decimal_defaults_raw.yaml"])
def test_avro_decimal_defaults_preserve_raw_input(output_file: Path, fixture: str) -> None:
    """Normalize JSON strings and raw YAML bytes without changing their input objects."""
    raw_schema = load_data((AVRO_DATA_PATH / fixture).read_text(encoding="utf-8"))
    with localcontext() as context, assert_inputs_not_mutated({"schema": raw_schema}):
        context.prec = 2
        context.traps[Inexact] = True
        context.traps[Rounded] = True
        generate(
            raw_schema,
            output=output_file,
            input_file_type=InputFileType.Avro,
            input_filename=fixture,
            disable_timestamp=True,
            target_python_version=PythonVersion.PY_310,
            formatters=[Formatter.BUILTIN],
        )
        converted = convert_avro_schema_data(raw_schema)
    assert_output(output_file.read_text(encoding="utf-8"), name="model", suffix=".py")
    rendered = "\n".join(f"{name}: {field['default']!r}" for name, field in converted["properties"].items())
    assert_output(f"{rendered}\n")


@pytest.mark.parametrize("collapse_args", [[], ["--collapse-root-models"]], ids=["named", "collapsed"])
def test_main_avro_fixed_type_overrides_keep_physical_defaults(output_file: Path, collapse_args: list[str]) -> None:
    """Keep the physical defaults of the fixed types that model-level overrides replace, also when roots collapse."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "fixed_type_overrides_defaults.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--type-overrides",
            json.dumps({"Money": "builtins.bytes", "Dur": "builtins.bytes"}),
            *collapse_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("fixture", "extra_args", "warning"),
    [
        pytest.param(
            "decimal_default_controls",
            [],
            "10 Decimal default values were emitted as serialized data",
            id="decimal_default_controls",
        ),
        pytest.param(
            "decimal_default_controls",
            ["--deserialize-default-values", "decimal"],
            "10 Decimal default values could not be deserialized",
            id="decimal_default_controls-deserialized",
        ),
        *(
            pytest.param(
                "decimal_defaults_simple",
                [
                    "--type-overrides",
                    '{"DecimalDefaults.positive":"decimal.Decimal"}',
                    "--type-mappings",
                    "decimal=binary",
                    *(["--deserialize-default-values", "decimal"] if deserialize else []),
                ],
                None,
                id=f"logical_override_mapping-{'deserialized' if deserialize else 'serialized'}",
            )
            for deserialize in (False, True)
        ),
    ],
)
def test_main_avro_decimal_default_controls(
    output_file: Path, fixture: str, extra_args: list[str], warning: str | None
) -> None:
    """Keep ordinary bytes, unsupported metadata and default-free logical schemas unchanged.

    Under ``--deserialize-default-values decimal`` the bytes of a ``Decimal`` field that no decimal metadata converts
    (a ``big-decimal``, a decimal whose precision or scale is invalid) stay serialized, with a warning. A
    ``decimal.Decimal`` override of a decimal that ``--type-mappings`` maps to bytes takes the decimal itself, which
    needs no warning.
    """
    with (
        pytest.warns(DefaultValueTypeWarning, match=warning)
        if warning
        else warnings.catch_warnings(action="error", category=DefaultValueTypeWarning)
    ):
        run_main_and_assert(
            input_path=AVRO_DATA_PATH / f"{fixture}.avsc",
            output_path=output_file,
            input_file_type="avro",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                "--formatters",
                "builtin",
                *extra_args,
            ],
            force_exec_validation=True,
        )


def test_main_avro_decimal_defaults_unused_by_typed_dict(output_file: Path) -> None:
    """Do not reject unrepresentable decimal defaults when no default is emitted."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "invalid_decimal_default_scale.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--output-model-type",
            DataModelType.TypingTypedDict.value,
        ],
        force_exec_validation=True,
    )


def test_main_avro_unrepresentable_default_in_untyped_mapping(
    output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Report a decimal default that its class cannot hold inside a record default that ``Any`` replaces."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "mapping_override_unrepresentable_default.avsc",
        output_path=output_file,
        input_file_type="avro",
        expected_exit=Exit.ERROR,
        extra_args=["--type-overrides", json.dumps({"Holder.any_amount": "Any"})],
        capsys=capsys,
        expected_stderr_contains="Avro decimal default exceeds precision 2: 258",
    )


@pytest.mark.parametrize(
    ("fixture", "message"),
    [
        ("scale", "Avro decimal default scale is outside the Python Decimal range"),
        ("unicode", "Avro bytes and fixed defaults must contain only code points from 0 through 255"),
        ("fixed_short", "Avro fixed decimal default must contain exactly 2 bytes: 1"),
        ("fixed_long", "Avro fixed decimal default must contain exactly 2 bytes: 3"),
        ("fixed_reference", "Avro fixed decimal default must contain exactly 2 bytes: 1"),
        ("precision", "Avro decimal default exceeds precision 2: 300"),
        ("negative_precision", "Avro decimal default exceeds precision 2: -300"),
    ],
)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_main_avro_unrepresentable_decimal_default(
    output_file: Path, capsys: pytest.CaptureFixture[str], fixture: str, message: str, entrypoint: str
) -> None:
    """Report invalid encoded defaults and unrepresentable scales through CLI/API."""
    input_path = AVRO_DATA_PATH / f"invalid_decimal_default_{fixture}.avsc"
    if entrypoint == "api":
        with pytest.raises(Error, match=message):
            generate(input_path, input_file_type=InputFileType.Avro, output=output_file)
        return
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="avro",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=message,
    )


@pytest.mark.parametrize(
    ("output_model_type", "backend"),
    [
        (DataModelType.PydanticV2BaseModel, "pydantic_v2"),
        (DataModelType.PydanticV2Dataclass, "pydantic_dataclass"),
        (DataModelType.DataclassesDataclass, "dataclass"),
        (DataModelType.MsgspecStruct, "msgspec"),
        (DataModelType.TypingTypedDict, "typed_dict"),
    ],
)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("fixture", ["duration_defaults", "duration_defaults_simple"])
@pytest.mark.parametrize("deserialize", [False, True])
def test_avro_duration_defaults(
    output_file: Path,
    output_model_type: DataModelType,
    backend: str,
    entrypoint: str,
    fixture: str,
    deserialize: bool,
) -> None:
    """Preserve fixed milliseconds, named/container defaults and backend policies."""
    input_path = AVRO_DATA_PATH / f"{fixture}.avsc"
    builtin = fixture == "duration_defaults"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="avro",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                "--output-model-type",
                output_model_type.value,
                *(["--formatters", "builtin"] if builtin else []),
                *(["--deserialize-default-values", "decimal"] if deserialize else []),
            ],
            force_exec_validation=True,
        )
    else:
        run_generate_file_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=InputFileType.Avro,
            output_model_type=output_model_type,
            target_python_version=PythonVersion.PY_310,
            disable_timestamp=True,
            **({"formatters": [Formatter.BUILTIN]} if builtin else {}),
            deserialize_default_values=[DefaultValueType.Decimal] if deserialize else [],
            use_annotated=output_model_type == DataModelType.MsgspecStruct,
            field_constraints=output_model_type == DataModelType.MsgspecStruct,
        )
    if output_model_type == DataModelType.TypingTypedDict:
        return
    with _generated_model(output_file, f"generated_{fixture}_{backend}_{entrypoint}", "DurationDefaults") as model:
        assert_output(f"{model()!r}\n", name="runtime")
        if output_model_type == DataModelType.PydanticV2BaseModel:
            model.model_config["validate_default"] = True
            model.model_rebuild(force=True)
            assert_output(f"{model()!r}\n", name="runtime")


@pytest.mark.parametrize("fixture", ["duration_defaults.avsc", "duration_defaults_raw.yaml"])
def test_avro_duration_defaults_preserve_raw_input(output_file: Path, fixture: str) -> None:
    """Normalize JSON strings and raw YAML bytes without changing their input objects."""
    raw_schema = load_data((AVRO_DATA_PATH / fixture).read_text(encoding="utf-8"))
    with assert_inputs_not_mutated({"schema": raw_schema}):
        generate(
            raw_schema,
            output=output_file,
            input_file_type=InputFileType.Avro,
            input_filename=fixture,
            disable_timestamp=True,
            target_python_version=PythonVersion.PY_310,
            formatters=[Formatter.BUILTIN],
        )
        converted = convert_avro_schema_data(raw_schema)
    assert_output(output_file.read_text(encoding="utf-8"), name="model", suffix=".py")
    rendered = "\n".join(f"{name}: {field['default']!r}" for name, field in converted["properties"].items())
    assert_output(f"{rendered}\n")


def test_main_avro_duration_default_controls(output_file: Path) -> None:
    """Keep ordinary bytes, unsupported metadata and default-free logical schemas unchanged."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "duration_default_controls.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=["--target-python-version", "3.10", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )


def test_main_avro_duration_defaults_unused_by_typed_dict(output_file: Path) -> None:
    """Skip unused duration defaults, including unsupported calendar components."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "invalid_duration_default_months.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--output-model-type",
            DataModelType.TypingTypedDict.value,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("fixture", "message"),
    [
        ("months", "months=1, days=0"),
        ("days", "months=0, days=1"),
        ("calendar_maximum", "months=4294967295, days=4294967295"),
        ("short", "Avro duration default requires a fixed size of 12 and exactly 12 encoded bytes"),
        ("long", "Avro duration default requires a fixed size of 12 and exactly 12 encoded bytes"),
        ("size", "Avro duration default requires a fixed size of 12 and exactly 12 encoded bytes"),
        ("unicode", "Avro bytes and fixed defaults must contain only code points from 0 through 255"),
    ],
)
def test_main_avro_unrepresentable_duration_default(
    output_file: Path, capsys: pytest.CaptureFixture[str], fixture: str, message: str
) -> None:
    """Report invalid encodings and unsupported calendar components through the real CLI."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / f"invalid_duration_default_{fixture}.avsc",
        output_path=output_file,
        input_file_type="avro",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=message,
    )


@pytest.mark.parametrize(("output_model_type", "expected_name"), BACKEND_GOLDEN_CASES)
def test_main_avro_output_model_types(
    output_file: Path,
    output_model_type: str,
    expected_name: str,
) -> None:
    """Generate representative Avro models across supported output backends."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "constructs.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--output-model-type",
            output_model_type,
            "--use-field-description",
        ],
        force_exec_validation=True,
        importable_module_name=f"generated_avro_{expected_name}",
        importable_module_attribute="User",
    )
    if output_model_type != DataModelType.MsgspecStruct.value:
        return
    import msgspec

    with _generated_model(output_file, f"decoded_avro_{expected_name}", "User") as model:
        msgspec.json.Decoder(type=model)


@_SKIP_BLACK
def test_main_avro_infer_input_file_type(output_file: Path) -> None:
    """Infer Avro schema input and generate a model."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=AVRO_DATA_PATH / "constructs.avsc",
        output_path=output_file,
        extra_args=get_current_version_args("--use-field-description"),
        force_exec_validation=True,
    )


@_SKIP_BLACK
def test_main_avro_namespace_collisions(output_file: Path) -> None:
    """Resolve Avro fullname collisions by namespace."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=AVRO_DATA_PATH / "namespace_collisions.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=get_current_version_args(),
        force_exec_validation=True,
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_avro_namespace_reference_precedence(output_file: Path, entrypoint: str) -> None:
    """Resolve local record, enum, fixed and recursive references before names in the null namespace."""
    input_path = AVRO_DATA_PATH / "namespace_reference_precedence.avsc"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="avro",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )
    else:
        run_generate_file_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=InputFileType.Avro,
            output_model_type=DataModelType.PydanticV2BaseModel,
            target_python_version=PythonVersion.PY_310,
            disable_timestamp=True,
            formatters=[Formatter.BUILTIN],
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"generated_namespace_references_{entrypoint}",
        model_name="Container",
        valid_json=(AVRO_DATA_PATH / "namespace_reference_precedence.valid.json").read_text(encoding="utf-8"),
        invalid_json=(AVRO_DATA_PATH / "namespace_reference_precedence.invalid.json").read_text(encoding="utf-8"),
        expected_error_type="missing",
        expected_attribute_path=("chosen", "local_value"),
        expected_attribute_value=3,
        expected_repr=(
            "Container(local_record=NsThing(local_value=1, next=NsThing(local_value=2, next=None)), "
            "chosen=NsThing(local_value=3, next=None), qualified_record=NsThing(local_value=4, next=None), "
            "local_enum=<NsTone.LOCAL: 'LOCAL'>, enum_reference=<NsTone.SECOND: 'SECOND'>, "
            "qualified_enum='SECOND', local_fixed=NsToken(root=b'A'), fixed_reference=NsToken(root=b'\\xff'), "
            "qualified_fixed=NsToken(root=b'A'), fixed_array=[NsToken(root=b'\\xff'), NsToken(root=b'A')], "
            "fixed_map={'z': NsToken(root=b'\\xff'), 'a': NsToken(root=b'A')}, "
            "record_default=NsThing(local_value=7, next=None), record_array=[NsThing(local_value=8, "
            "next=None)], mixed_definition=NsMixed(root=b'B'), mixed_reference=NsMixed(root=b'\\xff'))"
        ),
    )


@_SKIP_BLACK
def test_main_avro_official_spec_long_list(output_file: Path) -> None:
    """Generate the recursive LongList record from the Apache Avro specification."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=AVRO_DATA_PATH / "official_long_list.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=get_current_version_args(),
        force_exec_validation=True,
    )


@_SKIP_BLACK
def test_main_avro_single_value_enum_as_const_keeps_converted_enums(output_file: Path) -> None:
    """Keep one-symbol Avro enums as Enum classes, as Avro is converted rather than read as a JSON Schema document."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=AVRO_DATA_PATH / "spec_matrix.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=get_current_version_args("--use-field-description", "--use-single-value-enum-as-const"),
    )


@_SKIP_BLACK
def test_main_avro_spec_matrix(output_file: Path) -> None:
    """Generate models for Avro specification schema forms and edge-case attributes."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=AVRO_DATA_PATH / "spec_matrix.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=get_current_version_args("--use-field-description"),
        force_exec_validation=True,
    )
    required_values = {
        "ascendingOrder": "ascending",
        "descendingOrder": "descending",
        "sameKindNamedUnion": {"a": "record"},
        "arrayOfRecords": [],
        "mapOfEnums": {},
        "emptyNamespace": b"ok",
        "fullnameIgnoresNamespace": {"understanding": "YES", "understandingRef": "NO"},
        "fullnameReference": {"understanding": "NO", "understandingRef": "YES"},
        "complexTypeNameReuse": {"value": "array"},
        "unknownLogicalType": 1,
        "precisionOnlyDecimal": "1.25",
    }
    with _generated_model(output_file, "generated_avro_defaults", "SpecMatrix") as model:
        first = model(**required_values)
        second = model(**required_values)
        first.arrayDefault.append(2)
        first.mapDefault["b"] = 2
        rendered = "\n".join(
            f"{name}: {type(value).__name__} = {value!r}"
            for name in (
                "nullDefault",
                "booleanDefault",
                "bytesDefault",
                "recordDefault",
                "enumDefault",
                "arrayDefault",
                "mapDefault",
                "fixedDefault",
                "nullableAfterValue",
            )
            if (value := getattr(second, name)) is not ...
        )
    assert_output(f"{rendered}\n")


@pytest.mark.parametrize(
    ("fixture_name", "explicit_type"),
    [
        ("root_string.avsc", False),
        ("root_type_object.avsc", False),
        ("root_type_union.avsc", True),
        ("root_map.avsc", False),
        ("root_array.avsc", True),
        ("root_enum.avsc", True),
        ("root_fixed.avsc", True),
        ("root_fixed_uuid.avsc", True),
        pytest.param("root_union_named.avsc", False, marks=LEGACY_BLACK_SKIP),
        ("name_suffix_collision.avsc", True),
        ("namespace_null_collision.avsc", True),
    ],
)
@_SKIP_BLACK
def test_main_avro_schema_declaration_forms(output_file: Path, fixture_name: str, explicit_type: bool) -> None:
    """Generate importable code for Avro schema string/object/array declaration forms."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=AVRO_DATA_PATH / fixture_name,
        output_path=output_file,
        input_file_type="avro" if explicit_type else None,
        extra_args=get_current_version_args(),
        force_exec_validation=True,
    )


OFFICIAL_SCHEMA_PASS_FIXTURES = tuple(sorted((AVRO_DATA_PATH / "official_schema_pass").glob("*.avsc")))


@pytest.mark.parametrize("fixture_path", OFFICIAL_SCHEMA_PASS_FIXTURES, ids=lambda path: path.stem)
@_SKIP_BLACK
def test_main_avro_official_c_schema_pass_corpus(output_file: Path, fixture_path: Path) -> None:
    """Generate importable code for Apache Avro release-1.12.1 C schema pass fixtures."""
    run_main_and_assert(
        varies_with=("native-deferred-annotations",),
        input_path=fixture_path,
        output_path=output_file,
        input_file_type="avro",
        extra_args=get_current_version_args(),
        force_exec_validation=True,
    )


def test_main_avro_schema_version_not_supported(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Reject explicit schema-version for Avro, which does not define an in-schema version marker."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "constructs.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=["--schema-version", "1.12"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Avro schemas do not carry a version marker",
    )


@pytest.mark.parametrize(
    "type_overrides",
    [{}, {"BrokenField.value": "builtins.int", "BrokenFieldItem.value": "builtins.int"}],
)
@pytest.mark.parametrize(
    ("fixture_name", "expected_stderr_contains"),
    [
        ("invalid_schema_no_type.avsc", "Avro schema object requires a string, object, or union type"),
        ("invalid_schema_bad_name.avsc", "Avro record schema requires a string name"),
        ("invalid_schema_bad_fields.avsc", "Avro record fields must be a list"),
        ("invalid_schema_bad_field.avsc", "Avro record field requires a string name"),
        ("invalid_schema_field_item.avsc", "Avro record field requires a string name"),
        ("invalid_schema_recursive_default_fields.avsc", "Avro record field requires a string name"),
        ("invalid_schema_recursive_default_field_type.avsc", "Unsupported Avro schema value"),
        ("invalid_schema_field_value.avsc", "Unsupported Avro schema value"),
        ("invalid_schema_duplicate.avsc", "Duplicate Avro named type"),
        ("invalid_schema_unknown_ref.avsc", "Unknown Avro named type reference"),
        ("invalid_schema_root_ref.avsc", "Unknown Avro named type reference"),
        ("invalid_schema_simple_ref.avsc", "Unknown Avro named type reference"),
        ("invalid_schema_unknown_simple_ref_in_namespace.avsc", "Unknown Avro named type reference"),
        ("invalid_schema_bad_enum_symbols.avsc", "Avro enum symbols must be a list of strings"),
        ("invalid_schema_duplicate_enum_symbol.avsc", "Duplicate Avro enum symbol"),
        ("invalid_schema_bad_enum_symbol_name.avsc", "Invalid Avro enum symbol"),
        ("invalid_schema_bad_fixed_size.avsc", "Avro fixed size must be an integer"),
        ("invalid_schema_duplicate_field_name.avsc", "Duplicate Avro record field name"),
        ("invalid_schema_bad_named_type_name.avsc", "Invalid Avro record name"),
        ("invalid_schema_bad_namespace.avsc", "Invalid Avro namespace"),
        ("invalid_schema_bad_field_name.avsc", "Invalid Avro record field name"),
        (
            "invalid_schema_bytes_default_unicode.avsc",
            "Avro bytes and fixed defaults must contain only code points from 0 through 255",
        ),
        (
            "invalid_schema_array_bytes_default_unicode.avsc",
            "Avro bytes and fixed defaults must contain only code points from 0 through 255",
        ),
        (
            "invalid_schema_map_bytes_default_unicode.avsc",
            "Avro bytes and fixed defaults must contain only code points from 0 through 255",
        ),
        (
            "invalid_schema_record_bytes_default_unicode.avsc",
            "Avro bytes and fixed defaults must contain only code points from 0 through 255",
        ),
        ("invalid_schema_primitive_name_reuse.avsc", "Avro primitive type names may not be redefined"),
        ("invalid_schema_union_bad_value.avsc", "Unsupported Avro union value"),
        ("invalid_schema_union_nested.avsc", "Avro unions may not immediately contain other unions"),
        ("invalid_schema_union_type_list.avsc", "Avro unions may not immediately contain other unions"),
        ("invalid_schema_union_duplicate.avsc", "Avro unions may not contain duplicate unnamed type"),
        ("invalid_schema_union_ref.avsc", "Unknown Avro named type reference"),
    ],
)
def test_main_avro_invalid_schema_errors(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    fixture_name: str,
    expected_stderr_contains: str,
    type_overrides: dict[str, str],
) -> None:
    """Report Avro parser errors through the normal CLI path."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / fixture_name,
        output_path=output_file,
        input_file_type="avro",
        expected_exit=Exit.ERROR,
        extra_args=["--type-overrides", json.dumps(type_overrides)],
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
    )


@pytest.mark.parametrize(
    ("file_text", "expected_stderr_contains"),
    [
        ("[]", "Can't infer input file type"),
        ("[1]", "Can't infer input file type"),
        ('["Custom"]', "Can't infer input file type"),
        ('[{"not": "a schema"}]', "Can't infer input file type"),
    ],
)
def test_main_avro_auto_detection_rejects_non_avro_shapes(
    tmp_path: Path,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    file_text: str,
    expected_stderr_contains: str,
) -> None:
    """Avoid auto-detecting generic JSON/YAML shapes as Avro schemas."""
    input_path = tmp_path / "input.json"
    input_path.write_text(file_text, encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
    )


@pytest.mark.parametrize(
    ("file_text", "expected_stderr_contains"),
    [
        ('[["null", "string"]]', "Avro unions may not immediately contain other unions"),
        ('[{"type": ["null", "string"]}]', "Avro unions may not immediately contain other unions"),
        ('["null", "example.Ref"]', "Unknown Avro named type reference"),
        ('[{"type": "example.Ref"}]', "Unknown Avro named type reference"),
        ('{"type": "example.Ref"}', "Unknown Avro named type reference"),
    ],
)
def test_main_avro_auto_detection_routes_invalid_avro_shapes_to_avro_errors(
    tmp_path: Path,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    file_text: str,
    expected_stderr_contains: str,
) -> None:
    """Infer Avro-looking inputs before reporting Avro parser errors."""
    input_path = tmp_path / "input.avsc"
    input_path.write_text(file_text, encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
    )


@pytest.mark.parametrize(
    "file_text",
    [
        '{"type": ["null", "string"]}',
        '{"type": "record"}',
        '{"type": "enum", "name": "Broken"}',
        '{"type": "fixed", "name": "Broken"}',
        '{"type": 1}',
        '{"$schema": "http://json-schema.org/draft-07/schema#", "type": "object"}',
    ],
)
def test_main_avro_auto_detection_leaves_json_schema_shapes_as_json_schema(
    tmp_path: Path,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    file_text: str,
) -> None:
    """Do not route JSON Schema-looking inputs through the Avro parser."""
    input_path = tmp_path / "input.json"
    input_path.write_text(file_text, encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        capsys=capsys,
        expected_stderr_contains="The input file type was determined to be:",
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="default"),
        pytest.param(["--ignore-ref-siblings-by-schema-version"], id="ignore-ref-siblings"),
        pytest.param(
            ["--ignore-ref-siblings-by-schema-version", "--read-schema-version-per-document"], id="per-document"
        ),
    ],
)
def test_main_avro_named_type_field_defaults(output_file: Path, extra_args: list[str]) -> None:
    """Keep the default and doc of a field typed by a named type under --ignore-ref-siblings-by-schema-version (#6394).

    The converter writes them beside the ``$ref`` to the named type, as parts of the Avro field, so the option, which
    ignores the keywords beside a draft 7 ``$ref``, keeps them.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "named_type_field_defaults.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[*extra_args, "--target-python-version", "3.10", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="avro_named_type_field_defaults",
        model_name="Hand",
        valid_json="{}",
        invalid_json='{"suit": "SPADES"}',
        expected_error_type="enum",
        expected_attribute_path=("trump",),
        expected_attribute_value="CLUBS",
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args", "model_name"),
    [
        pytest.param(DataModelType.PydanticV2BaseModel, [], "Stop", id="pydantic_v2"),
        pytest.param(DataModelType.DataclassesDataclass, [], "Stop", id="dataclass"),
        pytest.param(DataModelType.MsgspecStruct, [], "Stop", id="msgspec"),
        pytest.param(
            DataModelType.PydanticV2BaseModel,
            ["--model-name-map", json.dumps({"Stop": "Route"})],
            "Route",
            id="model-name-map",
        ),
    ],
)
def test_main_avro_root_record_type_overrides_write_one_class(
    output_file: Path, output_model_type: DataModelType, extra_args: list[str], model_name: str
) -> None:
    """Write the root record of an Avro file once when type overrides name its fields (#7812).

    The record is the root model, and its own references (Optional, and through a record in a list) name that class,
    so the overrides reach every place the record is used and no copy with the original types is written.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "root_record_type_overrides.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            *extra_args,
            "--output-model-type",
            output_model_type.value,
            "--type-overrides",
            json.dumps({f"{model_name}.day": "builtins.int", f"{model_name}.count": "builtins.float"}),
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    if output_model_type == DataModelType.MsgspecStruct:
        return
    assert_generated_model_json_validation(
        output_file,
        module_name=f"avro_root_record_type_overrides_{output_model_type.name}_{model_name}",
        model_name=model_name,
        valid_json='{"day": 3, "count": 1.5, "next": {"day": 4}, "legs": [{"stop": {"day": 5, "count": 2.5}}]}',
        invalid_json='{"day": 3, "next": {"day": "1970-01-05"}}',
        expected_error_type="int_parsing",
        expected_attribute_path=("next", "day"),
        expected_attribute_value=4,
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args", "model_name"),
    [
        pytest.param(
            DataModelType.PydanticV2BaseModel,
            ["--class-name", "Stop", "--class-name-prefix", "X"],
            "Stop",
            id="pydantic_v2",
        ),
        pytest.param(
            DataModelType.DataclassesDataclass,
            ["--class-name", "Stop", "--class-name-prefix", "X"],
            "Stop",
            id="dataclass",
        ),
        pytest.param(
            DataModelType.MsgspecStruct, ["--class-name", "Stop", "--class-name-prefix", "X"], "Stop", id="msgspec"
        ),
        pytest.param(DataModelType.PydanticV2BaseModel, ["--class-name-prefix", "X"], "XStop", id="prefixed-root"),
    ],
)
def test_main_avro_root_record_default_names_root_class(
    output_file: Path, output_model_type: DataModelType, extra_args: list[str], model_name: str
) -> None:
    """Resolve a default that names the root record with the type overrides of the root class (#7812).

    ``--class-name Stop`` names the root model apart from the prefix of the other classes, so the root is ``Stop`` and
    its other records are ``XLeg``. A default of ``Stop`` found in the root (``next``) or in ``XLeg`` (``stop``) is a
    value of the root class, whose ``day`` the override makes an int: the default holds ``0``, not a date.
    """
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "root_record_default_names_root.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            *extra_args,
            "--output-model-type",
            output_model_type.value,
            "--type-overrides",
            json.dumps({f"{model_name}.day": "builtins.int"}),
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    if output_model_type == DataModelType.MsgspecStruct:
        return
    assert_generated_model_json_validation(
        output_file,
        module_name=f"avro_root_record_default_names_root_class_{output_model_type.name}_{model_name}",
        model_name=model_name,
        valid_json='{"day": 3}',
        invalid_json='{"day": "1970-01-04"}',
        expected_error_type="int_parsing",
        expected_attribute_path=("next", "day"),
        expected_attribute_value=0,
    )


def test_main_avro_model_override_of_the_only_record_finds_no_models(
    tmp_path: Path, output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Stop with "Models not found" when a model-level override replaces the only record of a file (#7812).

    The record is written once, as the root model, so the override leaves nothing to write, as it does for the same
    JSON Schema document. It no longer writes the original record again under a numbered name.
    """
    input_path = tmp_path / "stop.avsc"
    input_path.write_text(
        json.dumps({"type": "record", "name": "Stop", "fields": [{"name": "n", "type": "int"}]}), encoding="utf-8"
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="avro",
        extra_args=["--type-overrides", json.dumps({"Stop": "builtins.dict"}), "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Models not found in the input data",
    )


def test_main_avro_model_override_of_the_only_record_skips_its_module_in_a_directory(
    tmp_path: Path, output_dir: Path
) -> None:
    """Write no module for an Avro file whose only record a model-level override replaces (#7812).

    The stored output of the directory lists the module of the other file only, as for a directory of JSON Schema
    documents.
    """
    input_dir = tmp_path / "schemas"
    input_dir.mkdir()
    for name, field in (("money", "cents"), ("order", "id")):
        (input_dir / f"{name}.avsc").write_text(
            json.dumps({
                "type": "record",
                "name": name.capitalize(),
                "fields": [{"name": field, "type": "int"}],
            }),
            encoding="utf-8",
        )

    run_main_and_assert(
        input_path=input_dir,
        output_path=output_dir,
        input_file_type="avro",
        extra_args=[
            "--type-overrides",
            json.dumps({"Money": "decimal.Decimal"}),
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


_QUIET_ARGS = ["--target-python-version", "3.10", "--disable-timestamp", "--formatters", "builtin"]
_NODE_RECORD = {
    "type": "record",
    "name": "Node",
    "fields": [{"name": "n", "type": "int"}, {"name": "next", "type": ["null", "Node"], "default": None}],
}


@pytest.mark.parametrize(
    ("schema", "extra_args"),
    [
        pytest.param(_NODE_RECORD, [], id="self_reference"),
        pytest.param(
            _NODE_RECORD, ["--type-overrides", json.dumps({"Foo.n": "float"})], id="type_override_of_the_root"
        ),
        pytest.param(_NODE_RECORD, ["--reuse-model"], id="reuse_model"),
        pytest.param({"type": "enum", "name": "Color", "symbols": ["RED", "GREEN"]}, [], id="root_enum"),
    ],
)
def test_main_avro_class_name_writes_the_root_record_once(
    tmp_path: Path, output_file: Path, schema: dict[str, object], extra_args: list[str]
) -> None:
    """Write the root record, enum or fixed once under ``--class-name`` (#7879).

    The root class takes the name and the record's references point at it, as for a JSON Schema document, so an
    override of that class reaches the field the references read too.
    """
    input_path = tmp_path / "schema.avsc"
    input_path.write_text(json.dumps(schema), encoding="utf-8")

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="avro",
        extra_args=["--class-name", "Foo", *_QUIET_ARGS, *extra_args],
    )


def test_main_avro_class_name_writes_one_root_class_per_module_in_a_directory(tmp_path: Path, output_dir: Path) -> None:
    """Write one ``--class-name`` root class in each module of a directory of Avro files (#7879)."""
    input_dir = tmp_path / "schemas"
    input_dir.mkdir()
    (input_dir / "node.avsc").write_text(json.dumps(_NODE_RECORD), encoding="utf-8")
    (input_dir / "stop.avsc").write_text(
        json.dumps({"type": "record", "name": "Stop", "fields": [{"name": "day", "type": "int"}]}), encoding="utf-8"
    )

    run_main_and_assert(
        input_path=input_dir,
        output_path=output_dir,
        input_file_type="avro",
        extra_args=["--class-name", "Foo", *_QUIET_ARGS],
    )


def test_main_avro_record_default_with_a_key_the_record_does_not_declare(tmp_path: Path, output_file: Path) -> None:
    """Keep a record default as written when it holds a key that the record does not declare."""
    input_path = tmp_path / "stale_default_key.avsc"
    input_path.write_text(
        json.dumps({
            "type": "record",
            "name": "Parent",
            "fields": [
                {
                    "name": "child",
                    "type": {"type": "record", "name": "Child", "fields": [{"name": "known", "type": "string"}]},
                    "default": {"known": "ok", "legacy": "x"},
                }
            ],
        }),
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="avro",
        extra_args=["--target-python-version", "3.10", "--disable-timestamp", "--formatters", "builtin"],
    )


def test_main_avro_nested_record_default_runtime_imports(output_file: Path) -> None:
    """Import the module of a record default two records deep with a date at the bottom (#8084)."""
    run_main_and_assert(
        input_path=AVRO_DATA_PATH / "nested_record_default_runtime_imports.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
