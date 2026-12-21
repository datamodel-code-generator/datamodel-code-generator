"""Tests for AsyncAPI input file code generation."""

from __future__ import annotations

import json
import subprocess
import sys
import warnings
from typing import TYPE_CHECKING

import pytest
import yaml

from datamodel_code_generator import DataModelType, InputFileType, inferred_message
from datamodel_code_generator.__main__ import Exit
from datamodel_code_generator.parser.asyncapi import AsyncAPIParser
from tests.conftest import MockHttpxResponse, assert_httpx_get_kwargs, assert_output, assert_warnings_contain
from tests.main.conftest import (
    ASYNC_API_DATA_PATH,
    BACKEND_GOLDEN_CASES,
    BACKEND_GOLDEN_TARGET_ARGS,
    DATA_PATH,
    _generated_model,
    assert_generated_model_json_validation,
    run_generate_file_and_assert,
    run_main_and_assert,
)

PY310_TARGET_ARGS = ["--target-python-version", "3.10"]
ASYNCAPI_IMPORT_PROBE_TIMEOUT_SECONDS = 15
ASYNCAPI_CONVERTER_MODULES = (
    "datamodel_code_generator.parser.avro",
    "datamodel_code_generator.parser.protobuf",
    "datamodel_code_generator.parser.xmlschema",
)

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import HttpxGetMockFactory


@pytest.mark.allow_direct_assert
def test_import_asyncapi_parser_does_not_load_embedded_schema_converters() -> None:
    code = f"""
import importlib
import json
import sys

importlib.import_module("datamodel_code_generator.parser.asyncapi")

converter_modules = {ASYNCAPI_CONVERTER_MODULES!r}
loaded = sorted(module_name for module_name in converter_modules if module_name in sys.modules)
print(json.dumps(loaded))
"""

    result = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
        timeout=ASYNCAPI_IMPORT_PROBE_TIMEOUT_SECONDS,
    )

    assert json.loads(result.stdout) == []


@pytest.mark.allow_direct_assert
def test_asyncapi_converter_compatibility_attributes_are_lazy() -> None:
    from datamodel_code_generator.parser.asyncapi import (
        convert_avro_schema_data,
        convert_protobuf_schema_data,
        convert_xml_schema_data,
    )

    assert convert_avro_schema_data.__module__ == "datamodel_code_generator.parser.avro"
    assert convert_protobuf_schema_data.__module__ == "datamodel_code_generator.parser.protobuf"
    assert convert_xml_schema_data.__module__ == "datamodel_code_generator.parser.xmlschema"


def test_main_asyncapi_2_yaml(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "user-events.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
    )


@pytest.mark.parametrize("version", ["v2", "v3"])
@pytest.mark.parametrize(
    ("directory", "extra_args"),
    [
        pytest.param("single_value_enum_as_const", ["--use-single-value-enum-as-const"], id="enum"),
        pytest.param("single_value_enum_as_const/written_as_const", [], id="written-as-const"),
    ],
)
def test_main_asyncapi_single_value_enum_as_const(
    directory: str, extra_args: list[str], version: str, output_file: Path
) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / directory / f"{version}.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", *extra_args],
    )


@pytest.mark.parametrize("extra_args", [["--use-single-value-enum-as-const"], []], ids=["option", "without-option"])
def test_main_asyncapi_single_value_enum_as_const_keeps_xml_schema(extra_args: list[str], output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "single_value_enum_as_const" / "xml_schema.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", *extra_args],
    )


def test_main_asyncapi_3_json(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "order-events.json",
        output_path=output_file,
        input_file_type="asyncapi",
    )


@pytest.mark.parametrize("option", ["default", "option"])
def test_held_root_ids_late_asyncapi(option: str, output_dir: Path) -> None:
    """Read the input that declares the `$id` a component of another AsyncAPI input refers to, parsed later.

    `MyFacet` of `afacet.yaml` refers to `BaseFacet` of `zbase.yaml` by its `$id` URL, which no request reads under
    --no-allow-remote-refs. Every input is read before the first is parsed, so `MyFacet` imports `BaseFacet`; up to
    0.111.0 the run failed on the refused read, as `zbase.yaml` was parsed later, also under
    --read-refs-in-their-resources.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "held_root_ids_late",
        output_path=output_dir,
        input_file_type="asyncapi",
        extra_args=[
            "--no-allow-remote-refs",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            *(["--read-refs-in-their-resources"] if option == "option" else []),
        ],
    )


def test_main_asyncapi_discriminator_state_isolated_per_document(output_dir: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "discriminator_state_isolation",
        output_path=output_dir,
        input_file_type="asyncapi",
        extra_args=["--disable-timestamp"],
        runtime_validation_module="b",
        runtime_validation_model_name="Holder",
        runtime_validation_data={"pet": {"name": "Milo"}},
    )


@pytest.mark.parametrize(("output_model_type", "expected_name"), BACKEND_GOLDEN_CASES)
def test_main_asyncapi_output_model_types(
    output_file: Path,
    output_model_type: str,
    expected_name: str,
) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "order-events.json",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*BACKEND_GOLDEN_TARGET_ARGS, "--output-model-type", output_model_type],
        force_exec_validation=True,
        importable_module_name=f"generated_asyncapi_{expected_name}",
        importable_module_attribute="Order",
    )


@pytest.mark.parametrize(
    ("version", "model_name"),
    [("v2", "AdoptionsPublishPayload"), ("v3", "PetsAdoptionPayload")],
    ids=["v2", "v3"],
)
def test_main_asyncapi_string_discriminator(version: str, model_name: str, output_file: Path) -> None:
    """Read a string discriminator, the AsyncAPI Schema Object's form, as the object naming that property (#6638).

    A reference to its schema is the union of the schemas whose ``allOf`` references it, tagged by their names.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "string_discriminator" / f"{version}.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"asyncapi_string_discriminator_{version}",
        model_name=model_name,
        valid_json=json.dumps({"pet": {"petType": "Cat", "meows": True}}),
        invalid_json=json.dumps({"pet": {"petType": "Bird"}}),
        expected_error_type="union_tag_invalid",
        expected_repr=f"{model_name}(pet=Cat(petType='Cat', meows=True))",
    )


def test_main_asyncapi_auto_inference(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "user-events.yaml",
        output_path=output_file,
        input_file_type=None,
        capsys=capsys,
        expected_stderr=inferred_message.format("asyncapi") + "\n",
    )


def test_generate_asyncapi(output_file: Path) -> None:
    run_generate_file_and_assert(
        input_path=ASYNC_API_DATA_PATH / "user-events.yaml",
        output_path=output_file,
        input_file_type=InputFileType.AsyncAPI,
    )


def test_main_asyncapi_schema_version(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "order-events.json",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=["--schema-version", "3.0"],
        expected_exit=Exit.OK,
    )


def test_main_asyncapi_unknown_version_falls_back_to_v3(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "unknown-version.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--schema-version-mode", "strict"],
    )


def test_main_asyncapi_edge_cases(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "edge-cases.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_non_object_components(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "non-object-components.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


@pytest.mark.parametrize(
    "components", [pytest.param("components:\n", id="null"), pytest.param("components: []\n", id="list")]
)
def test_main_asyncapi_components_that_are_not_an_object(tmp_path: Path, output_file: Path, components: str) -> None:
    document = (ASYNC_API_DATA_PATH / "non-object-components.yaml").read_text(encoding="utf-8")
    input_path = tmp_path / "non-object-components.yaml"
    input_path.write_text(document[: document.index("components:")] + components, encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_external_message_ref(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "external-message-ref.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_root_message_ref(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "root-message-ref.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_dynamic_ref(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "dynamic_ref" / "events.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_stable_surface(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "stable-surface.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


@pytest.mark.parametrize(
    "input_name",
    ["orders", "references", "no_message", "payload_references", "publish_and_subscribe", "taken_names"],
)
def test_main_asyncapi_v2_operation_bindings_and_traits(output_file: Path, input_name: str) -> None:
    """Generate the schemas in the bindings and traits of AsyncAPI 2 `publish` and `subscribe` operations (#8295).

    They are named as those of an AsyncAPI 3 operation are, after every other class: a component two channels refer to
    is one class, an operation needs no message, and a name that a channel parameter or a payload's nested class has
    stays with it (`taken_names`), as does the name of a binding's schema that a payload refers to
    (`payload_references`).
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "operation_bindings_v2" / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_v2_operation_bindings_of_two_documents(output_dir: Path) -> None:
    """Keep the class names of two AsyncAPI 2 documents whose operation bindings would take them (#8295).

    The payload of the second document refers to a binding of the first, whose other binding has the name of a component
    of the second.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "operation_bindings_v2" / "two_documents",
        output_path=output_dir,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--disable-timestamp"],
    )


def test_main_asyncapi_v2_operation_bindings_of_subtypes_in_another_document(output_dir: Path) -> None:
    """Read a discriminated base in an operation binding as its subtypes of every document (#8295)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "operation_bindings_v2" / "subtypes_in_another_document",
        output_path=output_dir,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--disable-timestamp"],
    )


def test_main_asyncapi_v2_operation_bindings_that_are_no_schema(output_file: Path) -> None:
    """Leave out the bindings of an AsyncAPI 2 operation whose Kafka `groupId` is a string, with a warning (#8295)."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=ASYNC_API_DATA_PATH / "operation_bindings_v2" / "string_group_id.yaml",
            output_path=output_file,
            input_file_type="asyncapi",
            extra_args=PY310_TARGET_ARGS,
        )
    assert_warnings_contain(
        recorded,
        "The traits and bindings of an AsyncAPI operation are left out: AsyncAPI schemaFormat 'default AsyncAPI "
        "schema' requires a schema object at string_group_id.yaml/#/channels/payments/subscribe/bindings/kafka/groupId",
    )


def test_main_asyncapi_v2_operation_traits_in_a_document_with_a_subtype(output_dir: Path) -> None:
    """Keep the union of a payload when the trait document of its operation holds a subtype of its base (#8295)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "operation_bindings_v2" / "subtype_in_a_trait_document",
        output_path=output_dir,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--disable-timestamp"],
    )


def test_main_asyncapi_v2_operation_bindings_with_a_missing_file(output_file: Path) -> None:
    """Leave out a binding schema that refers to a missing file, with a warning, and write the rest (#8295)."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=ASYNC_API_DATA_PATH / "operation_bindings_v2" / "missing_file_in_a_binding.yaml",
            output_path=output_file,
            input_file_type="asyncapi",
            extra_args=PY310_TARGET_ARGS,
        )
    assert_warnings_contain(
        recorded,
        "A schema of the traits and bindings of an AsyncAPI operation is left out: $ref file not found: ",
        "order-event.yaml",
    )


def test_main_asyncapi_multi_format_schema_objects(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "multi-format-schemas.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_avro_named_types(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "avro-named-types.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_avro_named_types",
        model_name="OrdersOrderPayload",
        valid_json='{"address": {"street": "a"}, "billing": {"street": "b"}, "color": "RED", "favorite": "GREEN"}',
        invalid_json='{"address": {"street": 1}, "billing": {"street": "b"}, "color": "RED", "favorite": "GREEN"}',
        expected_error_type="string_type",
    )


@pytest.mark.parametrize(
    ("output_model_type", "backend"),
    [(DataModelType.PydanticV2BaseModel, "pydantic_v2"), (DataModelType.MsgspecStruct, "msgspec")],
)
def test_main_asyncapi_avro_union_default_matching_branch(
    output_file: Path, output_model_type: DataModelType, backend: str
) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "avro-union-defaults.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", output_model_type.value],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"asyncapi_avro_union_defaults_{backend}", "EventsEventPayload") as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n")


@pytest.mark.parametrize(
    ("output_model_type", "backend"),
    [
        (DataModelType.PydanticV2BaseModel, "pydantic_v2"),
        (DataModelType.PydanticV2Dataclass, "pydantic_v2_dataclass"),
        (DataModelType.DataclassesDataclass, "dataclass"),
        (DataModelType.MsgspecStruct, "msgspec"),
        (DataModelType.TypingTypedDict, "typeddict"),
    ],
)
def test_main_asyncapi_avro_temporal_defaults(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, output_file: Path, output_model_type: DataModelType, backend: str
) -> None:
    """Write the temporal defaults of an embedded Avro schema as an Avro file of the same schema writes them.

    Every temporal logical type alone, in a union's first branch, in an array, in a map and inside a record default;
    the module imports and builds the payload with its defaults.
    """
    document_path = ASYNC_API_DATA_PATH / "avro-temporal-defaults.yaml"
    document = yaml.safe_load(document_path.read_text(encoding="utf-8"))
    avro_path = tmp_path / "trip.avsc"
    avro_path.write_text(
        json.dumps(document["channels"]["trips"]["messages"]["trip"]["payload"]["schema"]), encoding="utf-8"
    )
    for input_path, input_file_type in ((document_path, "asyncapi"), (avro_path, "avro")):
        run_main_and_assert(
            stdin_path=input_path,
            monkeypatch=monkeypatch,
            output_path=output_file,
            input_file_type=input_file_type,
            extra_args=[*PY310_TARGET_ARGS, "--output-model-type", output_model_type.value, "--formatters", "builtin"],
            force_exec_validation=True,
            name="model",
        )
    with _generated_model(output_file, f"asyncapi_avro_temporal_defaults_{backend}", "TripsTripPayload") as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n", name="defaults")


def test_main_asyncapi_avro_date_default_with_type_override_on_the_record_name(
    monkeypatch: pytest.MonkeyPatch, output_file: Path
) -> None:
    """Keep the date default when an override names the Avro record, not the class an AsyncAPI document gives it.

    The class is `CmPayloadPayload`, so `Root.d` matches no field; the output equals the output without the override.
    """
    overrides = ["--type-overrides", json.dumps({"Root.d": "builtins.int"})]
    for extra_args in ([], overrides):
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always")
            run_main_and_assert(
                stdin_path=ASYNC_API_DATA_PATH / "avro-date-default.yaml",
                monkeypatch=monkeypatch,
                output_path=output_file,
                input_file_type="asyncapi",
                extra_args=[*PY310_TARGET_ARGS, "--formatters", "builtin", *extra_args],
                force_exec_validation=True,
                name="model",
            )
    assert_warnings_contain(recorded, "--type-overrides: 1 key matched no generated model or field: 'Root.d'")


@pytest.mark.parametrize(
    ("output_model_type", "override"),
    [
        pytest.param(DataModelType.DataclassesDataclass, "builtins.int", id="dataclass-int"),
        pytest.param(DataModelType.MsgspecStruct, "builtins.int", id="msgspec-int"),
        pytest.param(DataModelType.PydanticV2BaseModel, "builtins.int", id="pydantic-int"),
        pytest.param(DataModelType.PydanticV2BaseModel, "builtins.str", id="pydantic-str"),
    ],
)
def test_main_asyncapi_avro_date_default_takes_the_overridden_type(
    monkeypatch: pytest.MonkeyPatch,
    output_file: Path,
    output_model_type: DataModelType,
    override: str,
) -> None:
    """Write the date default of an embedded Avro schema in the type ``--type-overrides`` gives its field (#7811).

    The override names the class the AsyncAPI document gives the payload: ``int`` takes the value Avro encodes the
    date as and ``str`` its ISO text, as for an Avro file.
    """
    run_main_and_assert(
        stdin_path=ASYNC_API_DATA_PATH / "avro-date-default.yaml",
        monkeypatch=monkeypatch,
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            *PY310_TARGET_ARGS,
            "--output-model-type",
            output_model_type.value,
            "--formatters",
            "builtin",
            "--type-overrides",
            json.dumps({"CmPayloadPayload.d": override}),
        ],
        force_exec_validation=True,
    )
    module_name = f"asyncapi_avro_date_default_overridden_{output_model_type.name}_{override.replace('.', '_')}"
    with _generated_model(output_file, module_name, "CmPayloadPayload") as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n", name="defaults")


@pytest.mark.parametrize(
    "output_model_type",
    [DataModelType.PydanticV2BaseModel, DataModelType.PydanticV2Dataclass],
    ids=["model", "dataclass"],
)
def test_main_asyncapi_avro_date_default_in_a_strict_mapped_type(
    monkeypatch: pytest.MonkeyPatch, output_file: Path, output_model_type: DataModelType
) -> None:
    """Write the day count of an embedded Avro date that is a ``StrictInt``, as for an Avro file.

    ``--type-mappings date=integer`` keeps the date physical and ``--strict-types int`` writes it as ``StrictInt``.
    """
    run_main_and_assert(
        stdin_path=ASYNC_API_DATA_PATH / "avro-date-default.yaml",
        monkeypatch=monkeypatch,
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            *PY310_TARGET_ARGS,
            "--output-model-type",
            output_model_type.value,
            "--formatters",
            "builtin",
            "--type-mappings",
            "date=integer",
            "--strict-types",
            "int",
        ],
        force_exec_validation=True,
    )
    module_name = f"asyncapi_avro_date_strict_{output_model_type.name}"
    with _generated_model(output_file, module_name, "CmPayloadPayload") as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n", name="defaults")


def test_main_asyncapi_avro_temporal_defaults_with_type_mappings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, output_file: Path
) -> None:
    document_path = ASYNC_API_DATA_PATH / "avro-temporal-defaults.yaml"
    document = yaml.safe_load(document_path.read_text(encoding="utf-8"))
    avro_path = tmp_path / "trip.avsc"
    avro_path.write_text(
        json.dumps(document["channels"]["trips"]["messages"]["trip"]["payload"]["schema"]), encoding="utf-8"
    )
    for input_path, input_file_type in ((document_path, "asyncapi"), (avro_path, "avro")):
        run_main_and_assert(
            stdin_path=input_path,
            monkeypatch=monkeypatch,
            output_path=output_file,
            input_file_type=input_file_type,
            extra_args=[*PY310_TARGET_ARGS, "--type-mappings", "date=integer", "--formatters", "builtin"],
            force_exec_validation=True,
            name="model",
        )


def test_main_asyncapi_xml_schema_temporal_defaults(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "xml-schema-temporal-defaults.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--formatters", "builtin"],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "asyncapi_xml_schema_temporal_defaults", "TripsTripPayload") as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n")


def test_main_asyncapi_xml_schema_temporal_defaults_as_text(output_file: Path) -> None:
    """Write the date and time defaults of an embedded XML Schema as their text where the fields are ``str`` (#7809)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "xml-schema-temporal-defaults.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--formatters", "builtin", "--output-model-type", "dataclasses.dataclass"],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "asyncapi_xml_schema_temporal_defaults_as_text", "TripsTripPayload") as model:
        rendered = repr(model())
    assert_output(f"{rendered}\n")


def test_main_asyncapi_xml_schema_union_member_default(output_file: Path) -> None:
    """Give the root model of a union member of an embedded XML Schema the date default of its element (#7925)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "xml-schema-union-member-default.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--formatters", "builtin", "--field-constraints"],
        force_exec_validation=True,
    )


def test_main_asyncapi_v2_message_schema_format(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "schema-format-v2.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_protobuf_schema_format(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "protobuf-schema-format.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_protobuf_schema_format_local_import(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "protobuf-local-import.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_xml_schema_format(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "xml-schema-format.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


@pytest.mark.parametrize(
    "input_name",
    [
        pytest.param("protobuf-schema-format.yaml", id="protobuf"),
        pytest.param("protobuf-local-import.yaml", id="protobuf-import"),
        pytest.param("xml-schema-format.yaml", id="xml-schema"),
    ],
)
def test_main_asyncapi_converted_schemas_with_escaped_ref_pointers(
    output_file: Path, tmp_path: Path, input_name: str
) -> None:
    """Resolve the references of a converted schema to its named types in either reading of pointers."""
    for path, option in ((output_file, []), (tmp_path / "read_escaped.py", ["--read-escaped-ref-pointers"])):
        run_main_and_assert(
            input_path=ASYNC_API_DATA_PATH / input_name,
            output_path=path,
            input_file_type="asyncapi",
            extra_args=[*PY310_TARGET_ARGS, *option],
        )


def test_main_asyncapi_similar_channel_names(output_file: Path) -> None:
    """Write the converted payload of every channel, also where two names differ only in an escaped character."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "wrapper_references" / "similar_channel_names.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_non_finite_embedded_schemas(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "non_finite_embedded_schemas.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        force_exec_validation=True,
    )


def test_asyncapi_parser_renders_non_finite_embedded_schemas() -> None:
    parser = AsyncAPIParser(ASYNC_API_DATA_PATH / "non_finite_embedded_schemas.yaml")

    assert_output(f"{parser.parse(format_=False)}\n", suffix=".py")


@pytest.mark.parametrize(
    ("fixture_name", "expected_stderr_contains"),
    [
        (
            "message-schema-format-non-string.yaml",
            "AsyncAPI message schemaFormat must be a string",
        ),
        (
            "multiple-trait-headers.yaml",
            "Multiple AsyncAPI message traits define headers",
        ),
        (
            "schema-format-missing-schema.yaml",
            "AsyncAPI Multi Format Schema Object requires a schema field",
        ),
        (
            "schema-format-non-string.yaml",
            "AsyncAPI schemaFormat must be a string",
        ),
        (
            "raml-schema-format.yaml",
            "Unsupported AsyncAPI schemaFormat 'application/raml+yaml'",
        ),
        (
            "protobuf-schema-format-non-string.yaml",
            "Protocol Buffers schemaFormat requires a .proto schema string",
        ),
        (
            "xml-schema-format-non-string.yaml",
            "XML Schema schemaFormat requires an XSD schema string",
        ),
        (
            "schema-format-scalar-schema.yaml",
            "requires a schema object",
        ),
        (
            "unsupported-custom-schema-format.yaml",
            "Unsupported AsyncAPI schemaFormat 'application/vnd.example.custom+json'",
        ),
    ],
)
def test_main_asyncapi_invalid_schema_format_documents(
    fixture_name: str,
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_main_and_assert(
        input_path=DATA_PATH / "asyncapi_invalid" / fixture_name,
        output_path=output_file,
        input_file_type="asyncapi",
        expected_exit=Exit.ERROR,
        expected_stderr_contains=expected_stderr_contains,
        capsys=capsys,
    )


def test_main_asyncapi_validation_flag(output_file: Path) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "user-events.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=["--validation"],
    )


def test_main_asyncapi_invalid_schema_version(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "user-events.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=["--schema-version", "invalid-version"],
        expected_exit=Exit.ERROR,
        expected_stderr_contains="Invalid AsyncAPI version: invalid-version",
        capsys=capsys,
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
def test_main_asyncapi_v2_converted_payload_ref_siblings(output_file: Path, extra_args: list[str]) -> None:
    """Keep the defaults an Avro or XML Schema payload of an AsyncAPI 2 document writes beside a ``$ref`` (#6394).

    AsyncAPI 2 ignores the keywords beside a ``$ref``, so --ignore-ref-siblings-by-schema-version leaves out the
    ``default`` beside ``Tone`` in the JSON Schema payload; the converted payloads write theirs as parts of a field
    typed by a named type, so ``suit`` and ``color`` keep them.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "converted_payload_ref_siblings_v2.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, *extra_args],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_v2_converted_payload_ref_siblings",
        model_name="PaintsPublishPayload",
        valid_json="{}",
        invalid_json='{"color": "green"}',
        expected_error_type="enum",
        expected_attribute_path=("color",),
        expected_attribute_value="blue",
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--ignore-ref-siblings-by-schema-version"], id="first-read"),
        pytest.param(
            ["--ignore-ref-siblings-by-schema-version", "--read-schema-version-per-document"], id="per-document"
        ),
    ],
)
def test_main_asyncapi_read_schema_version_per_document_external_ref_siblings(
    output_file: Path, extra_args: list[str]
) -> None:
    """Read a document an AsyncAPI 2 document references, which declares no version, as AsyncAPI 2.

    AsyncAPI 2 ignores the keywords beside a ``$ref``, so ``Short`` is ``Text`` alone, without its ``maxLength``. With
    ``--read-schema-version-per-document`` the referenced document takes the version of the AsyncAPI 2 document whose
    reference loads it, as without it, where the document parsed decides.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "ref_siblings_external_v2" / "api.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, *extra_args],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_read_schema_version_per_document_external_ref_siblings",
        model_name="Note",
        valid_json='"abcd"',
        invalid_json="1",
        expected_error_type="string_type",
    )


@pytest.mark.cli_doc(
    options=["--name-converted-payloads-by-message"],
    option_description="""Name a converted payload that names no type of its own after its message.

An AsyncAPI payload in Avro or XML Schema is converted to JSON Schema first. A payload that names no type of its own,
such as an Avro `string`, array, map or union, or an XML Schema with several global elements, takes the converter's
placeholder title `Model`: the root of a string, array or union payload writes `Field(..., title='Model')`, and under
`--use-title-as-name` a string, array, map or XML Schema payload is named `Model`, `Model1`, .... With
`--name-converted-payloads-by-message` such a payload takes no title, as a JSON Schema payload, so its class is named
after its message (`PingPublishPayload`) under `--use-title-as-name` too. A payload that names its type, such as an Avro
record, keeps that name.""",
    input_schema="asyncapi/converted_payload_names.yaml",
    cli_args=["--name-converted-payloads-by-message"],
    golden_output="main/asyncapi/main_asyncapi/name_converted_payloads_by_message[by-message].py",
    comparison_output="main/asyncapi/main_asyncapi/name_converted_payloads_by_message[released].py",
    related_options=["--use-title-as-name"],
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--name-converted-payloads-by-message"], id="by-message"),
        pytest.param(["--use-title-as-name"], id="title-as-name-released"),
        pytest.param(["--use-title-as-name", "--name-converted-payloads-by-message"], id="title-as-name-by-message"),
    ],
)
def test_main_asyncapi_name_converted_payloads_by_message(output_file: Path, extra_args: list[str]) -> None:
    """Drop the converter's placeholder title of a converted payload under ``--name-converted-payloads-by-message``.

    The Avro ``string``, array, map and union payloads and the XML Schema payload with two global elements take the
    title ``Model`` without the option: the root of the string, array and union payloads writes ``title='Model'``, and
    ``--use-title-as-name`` names the string, array, map and XML Schema payloads ``Model``, ``Model1``, ...; with it
    they take no title and the names of their messages (#5677). The record named ``Model`` keeps its name.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "converted_payload_names.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, *extra_args],
    )
    if "--name-converted-payloads-by-message" in extra_args:
        assert_generated_model_json_validation(
            output_file,
            module_name="asyncapi_name_converted_payloads_by_message",
            model_name="TextPublishPayload",
            valid_json='"a"',
            invalid_json="1",
            expected_error_type="string_type",
        )


def test_main_asyncapi_trait_headers_inline_and_ref_in_either_order(output_file: Path) -> None:
    """Read the headers of an inline trait beside a referenced one the same way in either order (#5884).

    The referenced trait keeps its component model; the inline trait's headers are the message's headers.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "trait_headers_inline_and_ref.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


@pytest.mark.cli_doc(
    options=["--merge-message-trait-headers"],
    option_description="""Give an AsyncAPI message the headers of all its traits, merged in order, and then its own.

AsyncAPI 2 and 3 apply the traits of a message in the order they are listed, each as a JSON Merge Patch, and the
message's own fields win over them. Without the option a message's headers are its own, else those of its one trait
that is no `$ref` and defines them, else those of a referenced trait; the headers of the other traits are left out, and
a second inline trait with headers is an error. With `--merge-message-trait-headers` the headers of every trait, inline
or `$ref`, are merged in order and then the message's own: a property a later trait or the message gives replaces the
earlier one, a `$ref` is read as the schema it names, and a property set to null is removed. A message whose headers
come from one place keeps the model it has without the option.""",
    input_schema="asyncapi/merged_trait_headers/v3.yaml",
    cli_args=["--merge-message-trait-headers"],
    golden_output="main/asyncapi/main_asyncapi/merge_message_trait_headers[v3-merged].py",
    comparison_output="main/asyncapi/main_asyncapi/merge_message_trait_headers[v3-released].py",
)
@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("merged_trait_headers/v3.yaml", [], id="v3-released"),
        pytest.param("merged_trait_headers/v3.yaml", ["--merge-message-trait-headers"], id="v3-merged"),
        pytest.param("merged_trait_headers/v2/api.yaml", [], id="v2-released"),
        pytest.param("merged_trait_headers/v2/api.yaml", ["--merge-message-trait-headers"], id="v2-merged"),
        pytest.param("merged_trait_headers/null_member.yaml", ["--merge-message-trait-headers"], id="null-merged"),
    ],
)
def test_main_asyncapi_merge_message_trait_headers(output_file: Path, input_name: str, extra_args: list[str]) -> None:
    """Merge the headers of every trait of a message in order, then its own, under ``--merge-message-trait-headers``.

    Without the option an inline trait's headers drop those of a referenced trait in either order and a message's own
    headers drop those of its traits (#5884); with it they are merged as JSON Merge Patches in AsyncAPI 2 and 3, a
    later string ``b`` replacing an earlier integer one, a referenced ``Trace`` read as its properties, a ``$ref`` of
    another file keeping its model and a null property or headers removed.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / input_name,
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel", *extra_args],
    )
    if input_name == "merged_trait_headers/v3.yaml" and extra_args:
        assert_generated_model_json_validation(
            output_file,
            module_name="asyncapi_merge_message_trait_headers",
            model_name="COwnHeadersHeaders",
            valid_json='{"id": 1, "b": true, "traceId": "123e4567-e89b-12d3-a456-426614174000"}',
            invalid_json='{"b": true}',
            expected_error_type="missing",
        )


def test_main_asyncapi_merge_message_trait_headers_of_two_inline_traits(output_file: Path) -> None:
    """Merge the headers of two inline traits under ``--merge-message-trait-headers``, an error without it (#5884)."""
    run_main_and_assert(
        input_path=DATA_PATH / "asyncapi_invalid" / "multiple-trait-headers.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            *PY310_TARGET_ARGS,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--merge-message-trait-headers",
        ],
    )


def test_main_asyncapi_merge_message_trait_headers_in_schema_format_wrappers(output_file: Path) -> None:
    """Merge headers given as Multi Format Schema Objects as the schemas they hold (#7395).

    A trait's headers in a ``schemaFormat`` wrapper, inline or through a ``$ref`` to a component wrapper, and a
    message's own headers in a ``schema`` wrapper keep the other side's properties instead of replacing them.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "merged_trait_headers" / "wrapped.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            *PY310_TARGET_ARGS,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--merge-message-trait-headers",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_merge_message_trait_headers_in_schema_format_wrappers",
        model_name="CRefWrapperHeaders",
        valid_json='{"id": 1, "traceId": "123e4567-e89b-12d3-a456-426614174000"}',
        invalid_json='{"traceId": "123e4567-e89b-12d3-a456-426614174000"}',
        expected_error_type="missing",
    )


def test_main_asyncapi_merge_message_trait_headers_in_schema_format_wrapper_of_another_document(
    output_file: Path,
) -> None:
    """Merge a trait's headers that are a wrapper of another document whose schema is a `$ref` there (#7395).

    The reference is read in the wrapper's own document, and that document's other components are not written.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "merged_trait_headers" / "external" / "api.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            *PY310_TARGET_ARGS,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--merge-message-trait-headers",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_merge_message_trait_headers_in_schema_format_wrapper_of_another_document",
        model_name="NotesNoteHeaders",
        valid_json='{"id": 1, "traceId": "123e4567-e89b-12d3-a456-426614174000"}',
        invalid_json='{"traceId": "123e4567-e89b-12d3-a456-426614174000"}',
        expected_error_type="missing",
    )


@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("api.yaml", ["--merge-message-trait-headers"], id="merged-headers-and-payload"),
        pytest.param("unreferenced.yaml", [], id="unreferenced"),
    ],
)
def test_main_asyncapi_schema_format_wrapper_components_of_another_document(
    output_file: Path, input_name: str, extra_args: list[str]
) -> None:
    """Read a wrapper component of a shared file as the schema it holds, as that of the input document (#7874).

    A message's headers merged with its trait's and another message's payload name the same wrapper, which is one
    class with the fields of its schema and its `$ref` to a sibling component; a wrapper the input names nowhere is
    written the same way when the shared file is loaded for another component.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "merged_trait_headers" / "shared_wrapper" / input_name,
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel", *extra_args],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"asyncapi_schema_format_wrapper_components_of_another_document_{input_name[:-5]}",
        model_name="Trace",
        valid_json='{"span": {"spanId": "a1"}}',
        invalid_json='{"span": {}}',
        expected_error_type="missing",
    )


def test_main_asyncapi_merge_message_trait_headers_in_avro(output_file: Path) -> None:
    """Merge headers given in Avro as the JSON Schema they convert to (#7873).

    An inline trait's Avro record with a nested record, an enum and an optional union, a message's own Avro headers
    under a JSON Schema trait, and a shared Avro trait of two messages keep the other side's fields; the nested record
    and the enum are written once, as when the Avro headers are read alone.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "merged_trait_headers" / "avro.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            *PY310_TARGET_ARGS,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--merge-message-trait-headers",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_merge_message_trait_headers_in_avro",
        model_name="OrdersOrderCreatedHeaders",
        valid_json='{"tenant": "acme", "traceId": "t1", "span": {"id": 1}, "kind": "PRODUCER"}',
        invalid_json='{"tenant": "acme", "span": {}}',
        expected_error_type="missing",
    )


@pytest.mark.parametrize(
    "input_name",
    [
        pytest.param("recursive_avro.yaml", id="avro"),
        pytest.param("recursive_json_schema.yaml", id="json-schema"),
    ],
)
def test_main_asyncapi_merge_message_trait_headers_of_recursive_schemas(output_file: Path, input_name: str) -> None:
    """Merge two header layers that both hold a recursive schema, an Avro record or a JSON Schema `$ref` (#7873).

    The records of the two layers name each other's `children` again where they recurse, so the merge keeps that
    reference instead of merging the same two schemas once more; a nested `children` value validates.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "merged_trait_headers" / input_name,
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            *PY310_TARGET_ARGS,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--merge-message-trait-headers",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"asyncapi_merge_message_trait_headers_of_recursive_schemas_{input_name[:-5]}",
        model_name="TreeNodeAddedHeaders",
        valid_json='{"label": "root", "children": [{"label": "leaf", "children": [{"label": "deep", "children": []}]}]}'
        if input_name == "recursive_avro.yaml"
        else '{"label": "root", "children": [{"children": [{"children": []}]}]}',
        invalid_json='{"label": "root", "children": [{"children": "no"}]}',
        expected_error_type="list_type",
    )


@pytest.mark.parametrize(
    ("fixture_name", "expected_stderr_contains"),
    [
        pytest.param(
            "merged-protobuf-trait-headers.yaml",
            "AsyncAPI headers in schemaFormat 'application/vnd.google.protobuf;version=3' at "
            "merged-protobuf-trait-headers.yaml/#/channels/orders/messages/orderCreated/traits/0/headers cannot be "
            "merged",
            id="protobuf",
        ),
        pytest.param(
            "merged-xml-schema-trait-headers.yaml",
            "AsyncAPI headers in schemaFormat 'application/xml' at "
            "merged-xml-schema-trait-headers.yaml/#/channels/orders/messages/orderCreated/traits/0/headers cannot be "
            "merged",
            id="xml-schema",
        ),
        pytest.param(
            "merged-raml-trait-headers.yaml",
            "Unsupported AsyncAPI schemaFormat 'application/raml+yaml;version=1.0' at "
            "merged-raml-trait-headers.yaml/#/channels/orders/messages/orderCreated/headers/schema.",
            id="raml",
        ),
    ],
)
def test_main_asyncapi_merge_message_trait_headers_refuses_converted_layers(
    fixture_name: str, expected_stderr_contains: str, output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Refuse to merge trait headers in Protocol Buffers or XML Schema with other headers (#7873).

    They convert to a schema per message or element, not to one schema of the headers. Headers in a format dcg does
    not read merge as written and are refused where the merged headers are read, as they were before.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "asyncapi_invalid" / fixture_name,
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=["--merge-message-trait-headers"],
        expected_exit=Exit.ERROR,
        expected_stderr_contains=expected_stderr_contains,
        capsys=capsys,
    )


def test_main_asyncapi_merge_message_trait_headers_of_one_mapped_reference(output_file: Path) -> None:
    """Import the class a mapped `$ref` names for the one source of a message's headers, without reading its document.

    Only a message with two or more sources of headers merges them under ``--merge-message-trait-headers``; a message
    whose own headers, or whose one trait's headers, are a reference to a document of ``--external-ref-mapping`` is
    typed by the import as it is without the option, and the document, which does not exist, is not read (#7395).
    """
    # pkg, which --external-ref-mapping names for missing.yaml, is a module this test names but does not ship.
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "merged_trait_headers" / "mapped_single_layer.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--merge-message-trait-headers",
            "--external-ref-mapping",
            "missing.yaml=pkg",
        ],
    )


def test_main_asyncapi_component_schema_plain_name_anchors(output_file: Path) -> None:
    """Resolve a reference to the plain-name `$id` or `$anchor` of a component schema, as OpenAPI input does (#6841)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "plain-name-anchors.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_message_payload_plain_name_anchor(output_file: Path) -> None:
    """Resolve a message payload that is a reference to the plain-name `$anchor` of a component schema (#6841)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "plain-name-anchor-payload.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_schema_format_bare_json_schema_media_type(output_file: Path) -> None:
    """Read `application/schema;version=draft-07` as a JSON Schema schemaFormat, as the AsyncAPI parser does (#6937)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "schema-format-bare-json-schema.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_reference_to_multi_format_schema_object(output_file: Path) -> None:
    """Unwrap a Multi Format Schema Object a payload or headers `$ref` names, through a chain of references (#6936)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "multi-format-schema-refs.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_multi_format_schema_refs",
        model_name="NotesNotePayload",
        valid_json='{"text": "a"}',
        invalid_json='{"text": 5}',
        expected_error_type="string_type",
    )


def test_main_asyncapi_reference_to_multi_format_schema_object_of_another_document(output_file: Path) -> None:
    """Unwrap a Multi Format Schema Object a payload `$ref` names in another document (#6936)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "multi-format-schema-ref-external.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize("input_name", ["same_document", "other_document"])
def test_main_asyncapi_schema_references_to_multi_format_schema_objects(output_file: Path, input_name: str) -> None:
    """Read a `$ref` inside a schema to a component wrapper as the schema it holds (#8189, #8190).

    A property, array items, `allOf`, a discriminator and a payload name one class of each component, in JSON Schema,
    OpenAPI, Avro and XML Schema; a component refers to itself and to its siblings. A discriminator selects the variants
    by its mapping or by the component names. Protocol Buffers has no root schema, so a reference to it keeps any value.
    In the other document, a `$ref` to the schema a component holds names the same class, before or after one to the
    component, and an Avro component that cannot be converted keeps any value, whether something refers to it or not.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "wrapper_references" / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel"],
    )
    for model_name, valid_json, invalid_json, expected_error_type, expected_repr in (
        (
            "NotesEnvelopePayload",
            '{"traces": [{"span": {"spanId": "a"}}]}',
            '{"traces": [{"span": {}}]}',
            "missing",
            None,
        ),
        (
            "Event",
            '{"kind": "deleted"}',
            '{"kind": "other"}',
            "union_tag_invalid",
            "Event(root=Deleted(kind='deleted', reason=None))",
        ),
        (
            "Change",
            '{"action": "Removed"}',
            '{"action": "other"}',
            "union_tag_invalid",
            "Change(root=Removed(action='Removed', by=None))",
        ),
        ("NotesEnvelopePayload", '{"order": {"id": 1}}', '{"order": {}}', "missing", None),
        ("NotesNamedPayload", '{"span": {"spanId": "a"}, "name": "b"}', '{"name": "b"}', "missing", None),
        ("NotesReadingPayload", '{"value": 1.5, "unit": "KELVIN"}', '{"value": 1.5, "unit": "x"}', "enum", None),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"asyncapi_schema_references_to_multi_format_schema_objects_{input_name}",
            model_name=model_name,
            valid_json=valid_json,
            invalid_json=invalid_json,
            expected_error_type=expected_error_type,
            expected_repr=expected_repr,
        )


@pytest.mark.parametrize("input_name", ["inputs", "dotted_names.yaml"])
def test_main_asyncapi_schema_references_to_multi_format_schema_objects_in_modules(
    output_dir: Path, input_name: str
) -> None:
    """Write the models of a wrapper in the module its place and its name give it.

    That is the module of its own input, when an input read before it refers to it, and for the dotted names of the
    versions of one event, in Avro in a file that a `$ref` loads, the module before the last dot.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "wrapper_references" / input_name,
        output_path=output_dir,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_asyncapi_schema_references_into_multi_format_schema_objects(output_file: Path) -> None:
    """Name one class by a `$ref` to a wrapper and by one to the schema it holds, and keep pointers below it."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "wrapper_references" / "held_schema_pointer.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize("input_name", ["lone_reference", "unused_mapping"])
def test_main_asyncapi_reference_reads_only_the_documents_it_names(output_file: Path, input_name: str) -> None:
    """Load the file a reference names as any reference does, and no file for a mapping entry that is no variant.

    The other components of the file of a lone `$ref` to an Avro component are written beside the converted one. A
    discriminator mapping can name a file that does not exist, and selects a variant by the schema its wrapper holds.
    """
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "wrapper_references" / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_asyncapi_references_to_wrapper_components_with_escaped_names(output_file: Path, tmp_path: Path) -> None:
    """Name one class after the key of a component that a JSON pointer escapes, in either reading of pointers."""
    for path, option in ((output_file, []), (tmp_path / "read_escaped.py", ["--read-escaped-ref-pointers"])):
        run_main_and_assert(
            input_path=ASYNC_API_DATA_PATH / "wrapper_references" / "escaped_names.yaml",
            output_path=path,
            input_file_type="asyncapi",
            extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel", *option],
        )


def test_main_asyncapi_references_to_wrapper_components_at_a_url(
    output_file: Path, mock_httpx_get: HttpxGetMockFactory
) -> None:
    """Read Avro and XML Schema components of documents at a URL, requesting only the documents references name.

    The first document refers to the second by a relative path, and its discriminator mapping names a third one that no
    variant is in.
    """
    urls = [f"https://example.com/schemas/{name}.yaml" for name in ("site", "readings")]
    remote = ASYNC_API_DATA_PATH / "wrapper_references" / "remote"
    httpx_get_mock = mock_httpx_get(*(MockHttpxResponse(url, remote / url.rpartition("/")[2]) for url in urls))
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "wrapper_references" / "remote_documents.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel", "--allow-remote-refs"],
    )
    assert_httpx_get_kwargs(httpx_get_mock, call_count=2, expected_urls=urls)


def test_main_asyncapi_plain_name_anchor_in_multi_format_schema_object(output_file: Path) -> None:
    """Resolve a plain-name `$anchor` inside the schema a component Multi Format Schema Object holds (#6841)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "plain-name-anchor-wrapped-schema.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=PY310_TARGET_ARGS,
    )


def test_main_asyncapi_component_aliases_of_multi_format_schema_object(output_file: Path) -> None:
    """Keep each component alias of a Multi Format Schema Object as its own class over the schema it holds (#6936)."""
    run_main_and_assert(
        input_path=ASYNC_API_DATA_PATH / "multi-format-schema-component-aliases.yaml",
        output_path=output_file,
        input_file_type="asyncapi",
        extra_args=[*PY310_TARGET_ARGS, "--output-model-type", "pydantic_v2.BaseModel"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="asyncapi_multi_format_schema_component_aliases",
        model_name="LegacyLabel",
        valid_json='{"name": "a"}',
        invalid_json='{"name": 5}',
        expected_error_type="string_type",
    )
