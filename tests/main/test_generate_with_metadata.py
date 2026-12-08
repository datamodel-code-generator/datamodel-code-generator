"""Tests for generate_with_metadata(): the code generate() returns, with the model metadata of the same run."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from datamodel_code_generator import (
    ClientType,
    DataModelType,
    InputFileType,
    OpenAPIScope,
    ReadOnlyWriteOnlyModelType,
    ServerType,
    generate,
    generate_dynamic_module,
    generate_with_metadata,
)
from datamodel_code_generator.config import GenerateConfig
from datamodel_code_generator.format import Formatter
from tests.conftest import assert_generated_modules_output, assert_output
from tests.main.conftest import (
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    assert_generated_model_json_validation,
)

if TYPE_CHECKING:
    from datamodel_code_generator import GeneratedCode


def make_object(properties: dict[str, object], **keywords: object) -> dict[str, object]:
    """Return an object schema with ``properties`` and the other keywords given."""
    return {"type": "object", "properties": properties, **keywords}


JSON_SCHEMA = GenerateConfig(
    input_file_type=InputFileType.JsonSchema,
    output_model_type=DataModelType.PydanticV2BaseModel,
    formatters=[Formatter.BUILTIN],
    disable_timestamp=True,
)
ARRAY_ROOT: dict[str, object] = {
    "title": "Items",
    "type": "array",
    "items": {"$ref": "#/$defs/Item"},
    "$defs": {"Item": make_object({"x": {"type": "integer"}})},
}
ENUM_ROOT: dict[str, object] = {
    "title": "Color",
    "enum": ["red", "green"],
    "$defs": {"Unused": make_object({"x": {"type": "integer"}})},
}
SELF_REFERENCING_DEFINITION_ROOT: dict[str, object] = {
    "title": "Root",
    "$ref": "#/$defs/Node",
    "$defs": {"Node": make_object({"next": {"$ref": "#/$defs/Node"}})},
}
ASYNCAPI_DOCUMENT: dict[str, object] = {
    "asyncapi": "3.0.0",
    "info": {"title": "Events", "version": "1"},
    "components": {"schemas": {"Message": make_object({"x": {"type": "integer"}})}},
}

CASES: dict[str, tuple[dict[str, object] | str | Path | list[Path], GenerateConfig]] = {
    "plain_object": (make_object({"name": {"type": "string"}}, title="Root"), JSON_SCHEMA),
    "unused_definition_after_root": (
        {
            "title": "Root",
            **make_object({"a": {"$ref": "#/$defs/A"}}),
            "$defs": {"A": make_object({"x": {"type": "integer"}}), "Zed": make_object({"z": {"type": "integer"}})},
        },
        JSON_SCHEMA,
    ),
    "mutual_recursion": (
        {
            "title": "Root",
            **make_object({"child": {"$ref": "#/$defs/Child"}}),
            "$defs": {"Child": make_object({"parent": {"$ref": "#"}})},
        },
        JSON_SCHEMA,
    ),
    "title_taken_by_definition": (
        {
            "title": "Report",
            **make_object({"r": {"$ref": "#/$defs/Report"}}),
            "$defs": {"Report": make_object({"x": {"type": "integer"}})},
        },
        JSON_SCHEMA,
    ),
    "array_root": (ARRAY_ROOT, JSON_SCHEMA),
    "array_root_type_alias": (ARRAY_ROOT, JSON_SCHEMA.model_copy(update={"use_type_alias": True})),
    "enum_root": (ENUM_ROOT, JSON_SCHEMA),
    "nullable_enum_root": ({"title": "Level", "type": "string", "enum": ["low", "high", None]}, JSON_SCHEMA),
    "definition_reference_root_type_alias": (
        SELF_REFERENCING_DEFINITION_ROOT,
        JSON_SCHEMA.model_copy(update={"use_type_alias": True}),
    ),
    "no_title": (
        {**make_object({"a": {"$ref": "#/$defs/A"}}), "$defs": {"A": make_object({"x": {"type": "integer"}})}},
        JSON_SCHEMA,
    ),
    "request_response_split": (
        make_object({"id": {"type": "integer", "readOnly": True}, "name": {"type": "string"}}, title="Root"),
        JSON_SCHEMA.model_copy(update={"read_only_write_only_model_type": ReadOnlyWriteOnlyModelType.RequestResponse}),
    ),
    "any_of_root": (
        {
            "title": "Root",
            "anyOf": [make_object({"a": {"type": "integer"}}), make_object({"b": {"type": "string"}})],
        },
        JSON_SCHEMA,
    ),
    "skip_root_model": (ARRAY_ROOT, JSON_SCHEMA.model_copy(update={"skip_root_model": True})),
    "dataclass_array_root": (
        ARRAY_ROOT,
        JSON_SCHEMA.model_copy(update={"output_model_type": DataModelType.DataclassesDataclass}),
    ),
    "typed_dict_enum_root": (
        ENUM_ROOT,
        JSON_SCHEMA.model_copy(update={"output_model_type": DataModelType.TypingTypedDict}),
    ),
    "split_modules": (
        {
            "title": "Root",
            **make_object({"a": {"$ref": "#/$defs/pkg.sub.A"}, "b": {"$ref": "#/$defs/pkg.B"}}),
            "$defs": {
                "pkg.sub.A": make_object({"x": {"type": "integer"}}),
                "pkg.B": make_object({"y": {"type": "integer"}}),
            },
        },
        JSON_SCHEMA,
    ),
    "json_text_detected": (
        json.dumps(make_object({"x": {"type": "integer"}}, title="Root")),
        GenerateConfig(disable_timestamp=True),
    ),
    "openapi_file": (
        OPEN_API_DATA_PATH / "api.yaml",
        JSON_SCHEMA.model_copy(update={"input_file_type": InputFileType.OpenAPI}),
    ),
    "asyncapi_document": (
        ASYNCAPI_DOCUMENT,
        JSON_SCHEMA.model_copy(update={"input_file_type": InputFileType.AsyncAPI}),
    ),
    "file_with_referenced_files": (
        DATA_PATH / "dynamic_models" / "source_ref_files" / "schema.json",
        JSON_SCHEMA.model_copy(update={"input_file_type": InputFileType.Auto}),
    ),
    "file_with_referenced_files_and_input_file_type": (
        DATA_PATH / "dynamic_models" / "source_ref_files" / "schema.json",
        JSON_SCHEMA,
    ),
    "file_with_helper_models": (
        JSON_SCHEMA_DATA_PATH / "all_of_any_of_base_class_ref.json",
        JSON_SCHEMA.model_copy(update={"input_file_type": InputFileType.Auto}),
    ),
    "directory": (JSON_SCHEMA_DATA_PATH / "all_exports_multi_file", JSON_SCHEMA),
    "list_of_files": (
        [
            JSON_SCHEMA_DATA_PATH / "all_exports_multi_file" / "order.json",
            JSON_SCHEMA_DATA_PATH / "all_exports_multi_file" / "user.json",
        ],
        JSON_SCHEMA,
    ),
}


def describe_generated_code(result: GeneratedCode) -> dict[str, object]:
    """Describe the root model and the model of each location by module and class name."""
    return {
        "root_model": None
        if result.root_model is None
        else f"{result.root_model['module']}:{result.root_model['class_name']}",
        "models_by_source_ref": {
            source_ref: f"{model['module']}:{model['class_name']}"
            for source_ref, model in result.models_by_source_ref.items()
        },
        "values_are_metadata_entries": all(
            any(model is entry for entry in result.metadata["models"]) for model in result.models_by_source_ref.values()
        ),
    }


@pytest.mark.parametrize(("input_", "config"), CASES.values(), ids=CASES.keys())
def test_generate_with_metadata_matches_generate(
    input_: dict[str, object] | str | Path | list[Path],
    config: GenerateConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test the code is what generate() returns and the metadata is what it writes, with the root and locations.

    The working directory holds no input, so a list of files is named from the folder the files share.
    """
    monkeypatch.chdir(tmp_path)
    result = generate_with_metadata(input_, config=config)
    metadata_path = tmp_path / "metadata.json"
    code = generate(input_, config=config.model_copy(update={"emit_model_metadata": metadata_path}))
    facts = {
        "code_equals_generate": result.code == code,
        "metadata_equals_emitted_file": result.metadata == json.loads(metadata_path.read_text(encoding="utf-8")),
        **describe_generated_code(result),
    }
    assert_output(facts, name="metadata", suffix=".json")
    if isinstance(result.code, dict):
        assert_generated_modules_output(result.code, name="modules")
    else:
        assert_output(result.code, name="code", suffix=".py")


DYNAMIC_CASES: dict[str, tuple[dict[str, object], GenerateConfig]] = {
    name: (input_, config)
    for name, (input_, config) in CASES.items()
    if isinstance(input_, dict) and config.output_model_type is DataModelType.PydanticV2BaseModel
}


@pytest.mark.parametrize(("input_", "config"), DYNAMIC_CASES.values(), ids=DYNAMIC_CASES.keys())
def test_generate_with_metadata_agrees_with_dynamic_module(input_: dict[str, object], config: GenerateConfig) -> None:
    """Test each class of generate_dynamic_module() is the model of its location, and which locations it leaves out."""
    result = generate_with_metadata(input_, config=config)
    module = generate_dynamic_module(input_, config=config, cache_size=0)
    facts = {
        "classes_match": all(
            result.models_by_source_ref[source_ref]["class_name"] == cls.__name__
            for source_ref, cls in module.models_by_source_ref.items()
        ),
        "root_class": None if module.root_class is None else module.root_class.__name__,
        "locations_without_class": sorted(set(result.models_by_source_ref) - set(module.models_by_source_ref)),
    }
    assert_output(facts, suffix=".json")


ROOT_PAYLOADS: dict[str, tuple[str, str, str]] = {
    "plain_object": ('{"name": "a"}', '{"name": 1}', "string_type"),
    "mutual_recursion": ('{"child": {"parent": {"child": {}}}}', '{"child": {"parent": 1}}', "model_type"),
    "title_taken_by_definition": ('{"r": {"x": 1}}', '{"r": {"x": "a"}}', "int_parsing"),
    "array_root": ('[{"x": 1}]', '[{"x": "a"}]', "int_parsing"),
    "array_root_type_alias": ('[{"x": 1}]', '[{"x": "a"}]', "int_parsing"),
    "enum_root": ('"red"', '"blue"', "enum"),
    "definition_reference_root_type_alias": ('{"next": {"next": {}}}', '{"next": 1}', "model_type"),
    "dataclass_array_root": ('[{"x": 1}]', '[{"x": "a"}]', "int_parsing"),
    "typed_dict_enum_root": ('"red"', '"blue"', "literal_error"),
}


@pytest.mark.parametrize(("case", "payloads"), ROOT_PAYLOADS.items(), ids=ROOT_PAYLOADS.keys())
def test_root_model_validates_a_payload_from_stored_code(
    case: str, payloads: tuple[str, str, str], tmp_path: Path
) -> None:
    """Test the stored code, loaded as a module, validates the document through the root model, class or alias."""
    input_, config = CASES[case]
    result = generate_with_metadata(input_, config=config)
    output_path = tmp_path / "stored_models.py"
    output_path.write_text(str(result.code), encoding="utf-8")
    valid_json, invalid_json, error_type = payloads
    assert_generated_model_json_validation(
        output_path,
        module_name=f"stored_models_{case}",
        model_name=result.root_model["class_name"] if result.root_model is not None else "",
        valid_json=valid_json,
        invalid_json=invalid_json,
        expected_error_type=error_type,
    )


SERVER_OR_CLIENT_REFUSAL = (
    "generate_with_metadata() generates models only and does not take 'generate_server' or "
    "'generate_client'; call generate() to generate a server or client package."
)
REFUSED_CONFIGS: dict[str, tuple[GenerateConfig, str]] = {
    "output": (
        GenerateConfig(input_file_type=InputFileType.JsonSchema, output=Path("models.py")),
        (
            "generate_with_metadata() writes no files and does not take 'output'; "
            "call generate(output=..., emit_model_metadata=...) to write the models and their metadata."
        ),
    ),
    "emit_model_metadata": (
        GenerateConfig(input_file_type=InputFileType.JsonSchema, emit_model_metadata=Path("metadata.json")),
        (
            "generate_with_metadata() returns the model metadata and does not take 'emit_model_metadata'; "
            'write dump_model_metadata(result.metadata) + "\\n" (datamodel_code_generator.model_metadata) '
            "to get the file it writes."
        ),
    ),
    "generate_server": (
        GenerateConfig(input_file_type=InputFileType.JsonSchema, generate_server=ServerType.FastAPI),
        SERVER_OR_CLIENT_REFUSAL,
    ),
    "generate_client": (
        GenerateConfig(input_file_type=InputFileType.JsonSchema, generate_client=ClientType.HTTPX2),
        SERVER_OR_CLIENT_REFUSAL,
    ),
}


@pytest.mark.parametrize(("config", "message"), REFUSED_CONFIGS.values(), ids=REFUSED_CONFIGS.keys())
def test_options_that_write_or_select_a_target_are_refused_before_reading_input(
    config: GenerateConfig, message: str, tmp_path: Path
) -> None:
    """Test an option that writes a file or selects a server or client is refused before the input is read."""
    with pytest.raises(ValueError, match=re.escape(message)):
        generate_with_metadata(tmp_path / "missing.json", config=config)


def test_config_and_options_together_are_refused() -> None:
    """Test a config and options together are refused with generate()'s error."""
    with pytest.raises(ValueError, match=re.escape("Cannot specify both 'config' and keyword arguments.")):
        generate_with_metadata({}, config=GenerateConfig(), input_file_type=InputFileType.JsonSchema)


def test_api_scope_without_models() -> None:
    """Test an OpenAPI document whose api scope has no models gives no code, empty metadata, and fresh payloads."""
    document = {"openapi": "3.1.0", "info": {"title": "Empty", "version": "1"}, "paths": {}}
    result = generate_with_metadata(document, input_file_type=InputFileType.OpenAPI, openapi_scopes=[OpenAPIScope.Api])
    again = generate_with_metadata(
        document, config=GenerateConfig(input_file_type=InputFileType.OpenAPI, openapi_scopes=[OpenAPIScope.Api])
    )
    facts = {
        "code": result.code,
        "metadata": result.metadata,
        **describe_generated_code(result),
        "fresh_metadata": result.metadata is not again.metadata and result.metadata == again.metadata,
    }
    assert_output(facts, suffix=".json")
