"""Configuration models for datamodel-code-generator."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path  # noqa: TC003 - used at runtime by Pydantic
from threading import RLock
from typing import TYPE_CHECKING, Annotated, Any, cast

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationInfo, field_validator

from datamodel_code_generator._config_fields import DEFAULT_ENCODING as DEFAULT_ENCODING
from datamodel_code_generator._config_fields import OUTPUT_PATH_FIELDS, option_path
from datamodel_code_generator._format_types import (
    NEWEST_TARGET,
    DateClassType,
    DatetimeClassType,
)
from datamodel_code_generator._format_types import Formatter as Formatter
from datamodel_code_generator._format_types import PythonVersion as PythonVersion
from datamodel_code_generator._format_types import PythonVersionMin as PythonVersionMin
from datamodel_code_generator._shared_types import DefaultPutDict
from datamodel_code_generator._shared_types import LiteralType as LiteralType
from datamodel_code_generator._template_data import lift_template_data_imports
from datamodel_code_generator.base_config import (
    _NAMED_PATHS,
    BaseGenerateConfig,
    ConfigFields,
    _schema_validator_base_class_name_error,
    validate_named_paths,
)
from datamodel_code_generator.base_config import validate_untyped_value_type as validate_untyped_value_type
from datamodel_code_generator.enums import DEFAULT_SHARED_MODULE_NAME as DEFAULT_SHARED_MODULE_NAME
from datamodel_code_generator.enums import AliasGenerator as AliasGenerator
from datamodel_code_generator.enums import (
    AllExportsCollisionStrategy,
    AllExportsScope,
    AsyncAPIVersion,
    ConstructorFieldOrder,
    DefaultValueType,
    GraphQLScope,
    JsonSchemaVersion,
    ModuleSplitMode,
    OpenAPIAsDefinitions,
    OpenAPIScope,
    OpenAPIVersion,
    ProtobufVersion,
    ReuseScope,
    UnionMode,
    VersionMode,
    XMLSchemaVersion,
)
from datamodel_code_generator.enums import AllOfClassHierarchy as AllOfClassHierarchy
from datamodel_code_generator.enums import AllOfMergeMode as AllOfMergeMode
from datamodel_code_generator.enums import ClassNameAffixScope as ClassNameAffixScope
from datamodel_code_generator.enums import CollapseRootModelsNameStrategy as CollapseRootModelsNameStrategy
from datamodel_code_generator.enums import DataclassArguments as DataclassArguments
from datamodel_code_generator.enums import FieldTypeCollisionStrategy as FieldTypeCollisionStrategy
from datamodel_code_generator.enums import HTTPBackend as HTTPBackend
from datamodel_code_generator.enums import NamingStrategy as NamingStrategy
from datamodel_code_generator.enums import OpenEnums as OpenEnums
from datamodel_code_generator.enums import ReadOnlyWriteOnlyModelType as ReadOnlyWriteOnlyModelType
from datamodel_code_generator.enums import TargetPydanticVersion as TargetPydanticVersion
from datamodel_code_generator.model import pydantic_v2
from datamodel_code_generator.model.base import DataModel, DataModelFieldBase
from datamodel_code_generator.model.scalar import DataTypeScalar
from datamodel_code_generator.model.union import DataTypeUnion
from datamodel_code_generator.types import DataTypeManager, StrictTypes
from datamodel_code_generator.validators import ModelValidators  # noqa: TC001 - used by Pydantic at runtime

CallableSchema = Callable[[str], str]
DumpResolveReferenceAction = Callable[[Iterable[str]], str]
_CONFIG_REBUILD_LOCK = RLock()
DefaultPutDictSchema = DefaultPutDict[str, str]
_FORMAT_PARSER_CONFIGS = frozenset({
    "AsyncAPIParserConfig",
    "AvroParserConfig",
    "GraphQLParserConfig",
    "OpenAPIParserConfig",
    "ProtobufParserConfig",
    "XMLSchemaParserConfig",
})
if TYPE_CHECKING:
    from datamodel_code_generator._parser_context import ParserSourceContext

    ExtraTemplateDataType = defaultdict[str, dict[str, Any]]
else:
    ExtraTemplateDataType = defaultdict[str, Annotated[dict[str, Any], Field(default_factory=dict)]]

    def __getattr__(name: str) -> type[ParserConfig] | list[str]:
        """Build the parser config models of the other input formats on the first access to one of them (PEP 562).

        ``__all__`` lists the names a star import took when they were built at import.
        """
        if name == "__all__":
            return [member for member in __dir__() if not member.startswith("_")]
        if name not in _FORMAT_PARSER_CONFIGS:
            msg = f"module {__name__!r} has no attribute {name!r}"
            raise AttributeError(msg)
        with _CONFIG_REBUILD_LOCK:
            return globals().get(name) or _define_format_parser_configs(name)

    def __dir__() -> list[str]:
        """List the names of the module, the models not built yet included, as if they were built at import."""
        hooks = {"__dir__", "__getattr__", "_FORMAT_PARSER_CONFIGS", "_define_format_parser_configs"}
        return sorted(globals().keys() - hooks | _FORMAT_PARSER_CONFIGS)


def validate_schema_validator_base_class_name(value: str | None) -> str | None:
    """Validate the generated shared schema validator base class name."""
    if (msg := _schema_validator_base_class_name_error(value, NEWEST_TARGET)) is not None:
        raise ValueError(msg)
    return value


class GenerateConfig(BaseGenerateConfig):
    """Configuration model for generate()."""

    input_filename: str | None = None
    extra_template_data: ExtraTemplateDataType | None = None
    validators: Mapping[str, ModelValidators] | None = None
    aliases: Mapping[str, str | list[str]] | None = None
    serialization_aliases: Mapping[str, str] | None = None
    command_line: str | None = None
    apply_default_values_for_required_fields: bool = False
    force_optional_for_required_fields: bool = False
    strict_types: Sequence[StrictTypes] | None = None
    custom_class_name_generator: CallableSchema | None = None
    openapi_scopes: list[OpenAPIScope] | None = None
    graphql_scopes: list[GraphQLScope] | None = None
    custom_formatters_kwargs: dict[str, Any] | None = None
    settings_path: Path | None = None
    default_value_overrides: Mapping[str, Any] | None = None

    _validate_schema_validator_base_class_name = field_validator("schema_validator_base_class_name")(
        validate_schema_validator_base_class_name
    )

    @field_validator(*OUTPUT_PATH_FIELDS)
    @classmethod
    def expand_output_paths(cls, value: Path | None, info: ValidationInfo) -> Path | None:
        """Read a leading ``~`` of a path the run writes as the home directory, as the command line reads it.

        Every reader of the path then reads one place: the files written, and the checks that the outputs, the model
        metadata and the remote lock are different paths that do not overlap. A ``~user`` that names no user raises
        ``Error``, as on the command line (``option_path``).
        """
        return None if value is None else option_path(cast("str", info.field_name), value)


def _lift_template_data_imports(config: GenerateConfig) -> GenerateConfig:
    """Return the config with the imports its template data declares moved into ``additional_imports``."""
    return lift_template_data_imports(config)


def _rebuild_config_model(model_type: type[BaseModel], types_namespace: dict[str, Any]) -> None:
    """Build one deferred config model without racing shared Pydantic state."""
    if model_type.__pydantic_complete__:
        return
    with _CONFIG_REBUILD_LOCK:
        if model_type.__pydantic_complete__:
            return
        model_type.model_rebuild(_types_namespace=types_namespace)


_CONFIG_TYPES_NAMESPACE: dict[str, Any] = {
    "ConstructorFieldOrder": ConstructorFieldOrder,
    "DataModel": DataModel,
    "DataModelFieldBase": DataModelFieldBase,
    "DataTypeManager": DataTypeManager,
    "DefaultValueType": DefaultValueType,
    "OpenAPIAsDefinitions": OpenAPIAsDefinitions,
    "StrictTypes": StrictTypes,
    "UnionMode": UnionMode,
}
"""The names the deferred config models resolve when they are rebuilt."""


def _config_types_namespace(*names: str) -> dict[str, Any]:
    """Return the part of ``_CONFIG_TYPES_NAMESPACE`` a deferred model resolves when it is rebuilt."""
    return {name: _CONFIG_TYPES_NAMESPACE[name] for name in names}


def _rebuild_generate_config() -> None:
    _rebuild_config_model(
        GenerateConfig,
        _config_types_namespace(
            "ConstructorFieldOrder", "DefaultValueType", "OpenAPIAsDefinitions", "StrictTypes", "UnionMode"
        ),
    )


class ParserConfig(ConfigFields):
    """Configuration model for Parser.__init__()."""

    _source_context: ParserSourceContext | None = PrivateAttr(default=None)
    # These CLI-only flags are kept private while the stdout repair flow is
    # migrated out of the parser configuration in a later boundary change.
    _repair_invalid_dotted_stdout: bool = PrivateAttr(default=False)
    _forced_invalid_dotted_stdout_repair_modules: tuple[tuple[str, ...], ...] = PrivateAttr(default=())

    @property
    def repair_invalid_dotted_stdout(self) -> bool:
        """Return the internal stdout repair switch used by generation retries."""
        return self._repair_invalid_dotted_stdout

    @property
    def forced_invalid_dotted_stdout_repair_modules(self) -> tuple[tuple[str, ...], ...]:
        """Return modules explicitly selected by the stdout repair retry."""
        return self._forced_invalid_dotted_stdout_repair_modules

    data_model_type: type[DataModel] = pydantic_v2.BaseModel
    data_model_root_type: type[DataModel] = pydantic_v2.RootModel
    data_type_manager_type: type[DataTypeManager] = pydantic_v2.DataTypeManager
    data_model_field_type: type[DataModelFieldBase] = pydantic_v2.DataModelField
    base_class: str | None = None
    extra_template_data: ExtraTemplateDataType | None = None
    validators: Mapping[str, ModelValidators] | None = None
    dump_resolve_reference_action: DumpResolveReferenceAction | None = None
    aliases: Mapping[str, str | list[str]] | None = None
    serialization_aliases: Mapping[str, str] | None = None
    apply_default_values_for_required_fields: bool = False
    force_optional_for_required_fields: bool = False
    use_standard_collections: bool = False
    base_path: Path | None = None
    reuse_scope: ReuseScope | None = None
    remote_text_cache: DefaultPutDictSchema | None = None
    strict_types: Sequence[StrictTypes] | None = None
    custom_class_name_generator: CallableSchema | None = None
    use_union_operator: bool = False
    allow_responses_without_content: bool = False
    known_third_party: list[str] | None = None
    custom_formatters_kwargs: dict[str, Any] | None = None
    default_field_extras: dict[str, Any] | None = None
    target_datetime_class: DatetimeClassType | None = None
    target_date_class: DateClassType | None = None
    defer_formatting: bool = False
    default_value_overrides: Mapping[str, Any] | None = None

    _validate_named_paths = field_validator(*_NAMED_PATHS)(validate_named_paths)
    _validate_schema_validator_base_class_name = field_validator("schema_validator_base_class_name")(
        validate_schema_validator_base_class_name
    )


class JSONSchemaParserConfig(ParserConfig):
    """Configuration model for JsonSchemaParser.__init__()."""

    jsonschema_version: JsonSchemaVersion | None = None
    schema_version_mode: VersionMode | None = None


class ParseConfig(BaseModel):
    """Configuration model for Parser.parse()."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True, defer_build=True)

    with_import: bool | None = True
    format_: bool | None = True
    settings_path: Path | None = None
    disable_future_imports: bool = False
    all_exports_scope: AllExportsScope | None = None
    all_exports_collision_strategy: AllExportsCollisionStrategy | None = None
    module_split_mode: ModuleSplitMode | None = None
    collect_model_metadata: bool = False


def _define_format_parser_configs(name: str) -> type[ParserConfig]:
    """Build the parser config models of the input formats besides JSON Schema, which a JSON Schema run never reads."""
    global AsyncAPIParserConfig, AvroParserConfig, GraphQLParserConfig, OpenAPIParserConfig, ProtobufParserConfig, XMLSchemaParserConfig  # noqa: E501, PLW0603  # ty: ignore[unresolved-global]

    class GraphQLParserConfig(ParserConfig):
        """Configuration model for GraphQLParser.__init__()."""

        data_model_scalar_type: type[DataModel] = DataTypeScalar
        data_model_union_type: type[DataModel] = DataTypeUnion
        graphql_no_typename: bool = False

    class AvroParserConfig(JSONSchemaParserConfig):
        """Configuration model for AvroParser.__init__()."""

    class OpenAPIParserConfig(JSONSchemaParserConfig):
        """Configuration model for OpenAPIParser.__init__()."""

        openapi_scopes: list[OpenAPIScope] | None = None
        include_path_parameters: bool = False
        use_status_code_in_response_name: bool = False
        keep_first_character_of_path_keys: bool = False
        keep_content_parameter_refs: bool = False
        skip_path_extension_keys: bool = False
        use_enum_field_as_literal_in_operations: bool = False
        openapi_include_paths: list[str] | None = None
        openapi_include_schemas: list[str] | None = None
        openapi_include_info_version: bool = False
        openapi_as_definitions: Sequence[OpenAPIAsDefinitions] = ()
        openapi_version: OpenAPIVersion | None = None

    class AsyncAPIParserConfig(JSONSchemaParserConfig):
        """Configuration model for AsyncAPIParser.__init__()."""

        openapi_scopes: list[OpenAPIScope] | None = None
        include_path_parameters: bool = False
        use_status_code_in_response_name: bool = False
        keep_first_character_of_path_keys: bool = False
        keep_content_parameter_refs: bool = False
        skip_path_extension_keys: bool = False
        use_enum_field_as_literal_in_operations: bool = False
        openapi_include_paths: list[str] | None = None
        openapi_include_schemas: list[str] | None = None
        openapi_include_info_version: bool = False
        openapi_as_definitions: Sequence[OpenAPIAsDefinitions] = ()
        openapi_version: OpenAPIVersion | None = None
        asyncapi_version: AsyncAPIVersion | None = None
        name_converted_payloads_by_message: bool = False
        merge_message_trait_headers: bool = False

    class XMLSchemaParserConfig(JSONSchemaParserConfig):
        """Configuration model for XMLSchemaParser.__init__()."""

        xmlschema_version: XMLSchemaVersion | None = None

    class ProtobufParserConfig(JSONSchemaParserConfig):
        """Configuration model for ProtobufParser.__init__()."""

        protobuf_version: ProtobufVersion | None = None

    return globals()[name]
