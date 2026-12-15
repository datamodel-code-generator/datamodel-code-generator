"""End-to-end coverage for the propertyNames references a request/response split follows."""

from __future__ import annotations

from typing import TYPE_CHECKING

from datamodel_code_generator import DataModelType, Formatter, InputFileType, ReadOnlyWriteOnlyModelType
from tests.main.conftest import run_generate_and_assert

if TYPE_CHECKING:
    from pathlib import Path


def test_main_jsonschema_request_response_property_name_refs(output_file: Path) -> None:
    """Follow a propertyNames `$ref` with a sibling and an anyOf of refs, and stop at a mapped external one.

    The external document is never read: --external-ref-mapping names the module that holds it.
    """
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "Key": {"type": "string", "pattern": "^[a-z]+$"},
            "OtherKey": {"type": "string", "pattern": "^[A-Z]+$"},
            "Labels": {
                "type": "object",
                "additionalProperties": {"type": "string"},
                "propertyNames": {"$ref": "#/$defs/Key", "minLength": 1},
            },
            "Codes": {
                "type": "object",
                "additionalProperties": {"type": "integer"},
                "propertyNames": {"anyOf": [{"$ref": "#/$defs/Key"}, {"$ref": "#/$defs/OtherKey"}]},
            },
            "ExternalKeys": {
                "type": "object",
                "additionalProperties": {"type": "string"},
                "propertyNames": {"$ref": "shared_keys.json#/$defs/SharedKey"},
            },
            "Owner": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer", "readOnly": True},
                    "labels": {"$ref": "#/$defs/Labels"},
                    "codes": {"$ref": "#/$defs/Codes"},
                    "external_keys": {"$ref": "#/$defs/ExternalKeys"},
                },
            },
        },
    }
    run_generate_and_assert(
        input_=schema,
        output=output_file,
        input_file_type=InputFileType.JsonSchema,
        input_filename="request_response_property_name_refs.json",
        output_model_type=DataModelType.PydanticV2BaseModel,
        read_only_write_only_model_type=ReadOnlyWriteOnlyModelType.RequestResponse,
        external_ref_mapping={"shared_keys.json": "mypkg.shared_keys"},
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
    )
