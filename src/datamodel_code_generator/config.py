"""Configuration models for datamodel-code-generator."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path  # noqa: TC003 - used at runtime by Pydantic
from threading import RLock
from typing import TYPE_CHECKING, Annotated, Any, cast

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationInfo, field_validator

from datamodel_code_generator._config_fields import DEFAULT_ENCODING, OUTPUT_PATH_FIELDS, option_path
from datamodel_code_generator._format_types import (
    NEWEST_TARGET,
    DateClassType,
    DatetimeClassType,
    Formatter,
    PythonVersion,
    PythonVersionMin,
)
from datamodel_code_generator._shared_types import DefaultPutDict, LiteralType
from datamodel_code_generator._template_data import lift_template_data_imports
from datamodel_code_generator.base_config import (
    _NAMED_PATHS,
    BaseGenerateConfig,
    _schema_validator_base_class_name_error,
    _validate_additional_import_paths,
    validate_named_paths,
    validate_untyped_value_type,
)
from datamodel_code_generator.enums import (
    DEFAULT_SHARED_MODULE_NAME,
    AliasGenerator,
    AllExportsCollisionStrategy,
    AllExportsScope,
    AllOfClassHierarchy,
    AllOfMergeMode,
    AsyncAPIVersion,
    ClassNameAffixScope,
    CollapseRootModelsNameStrategy,
    ConstructorFieldOrder,
    DataclassArguments,
    DefaultValueType,
    FieldTypeCollisionStrategy,
    GraphQLScope,
    HTTPBackend,
    JsonSchemaVersion,
    ModuleSplitMode,
    NamingStrategy,
    OpenAPIAsDefinitions,
    OpenAPIScope,
    OpenAPIVersion,
    OpenEnums,
    ProtobufVersion,
    ReadOnlyWriteOnlyModelType,
    ReuseScope,
    TargetPydanticVersion,
    UnionMode,
    VersionMode,
    XMLSchemaVersion,
)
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


class ParserConfig(BaseModel):
    """Configuration model for Parser.__init__()."""

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
        protected_namespaces=(),
        defer_build=True,
    )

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
    base_class_map: dict[str, str | list[str]] | None = None
    model_name_map: dict[str, str] | None = None
    additional_imports: list[str] | None = None
    class_decorators: list[str] | None = None
    custom_template_dir: Path | None = None
    extra_template_data: ExtraTemplateDataType | None = None
    validators: Mapping[str, ModelValidators] | None = None
    generate_schema_validators: bool = False
    check_pattern_maps_strictly: bool = False
    schema_validator_base_class_name: str | None = None
    target_python_version: PythonVersion = PythonVersionMin
    dump_resolve_reference_action: DumpResolveReferenceAction | None = None
    validation: bool = False
    field_constraints: bool = False
    alias_generator: AliasGenerator | None = None
    pin_aliases_with_alias_generator: bool = False
    snake_case_field: bool = False
    strip_default_none: bool = False
    aliases: Mapping[str, str | list[str]] | None = None
    serialization_aliases: Mapping[str, str] | None = None
    allow_population_by_field_name: bool = False
    apply_default_values_for_required_fields: bool = False
    allow_extra_fields: bool = False
    extra_fields: str | None = None
    use_generic_base_class: bool = False
    keep_bases_beside_generic_base_class: bool = False
    keep_bases_of_typed_dicts_listed_before_their_parents: bool = False
    keep_inherited_dataclass_config: bool = False
    merge_config_of_generated_bases: bool = False
    use_root_model_any_for_custom_type_path: bool = False
    force_optional_for_required_fields: bool = False
    class_name: str | None = None
    allow_leading_underscore_class_name: bool = False
    class_name_prefix: str | None = None
    class_name_suffix: str | None = None
    class_name_affix_scope: ClassNameAffixScope = ClassNameAffixScope.All
    use_standard_collections: bool = False
    base_path: Path | None = None
    use_schema_description: bool = False
    use_field_description: bool = False
    use_field_description_example: bool = False
    use_attribute_docstrings: bool = False
    use_inline_field_description: bool = False
    use_single_line_docstring: bool = False
    use_default_kwarg: bool = False
    apply_field_options_to_every_field: bool = False
    apply_default_values_to_true_properties: bool = False
    deserialize_default_values: Sequence[DefaultValueType] = ()
    use_missing_sentinel: bool = False
    reuse_model: bool = False
    reuse_scope: ReuseScope | None = None
    shared_module_name: str = DEFAULT_SHARED_MODULE_NAME
    encoding: str = DEFAULT_ENCODING
    enum_field_as_literal: LiteralType | None = None
    enum_field_as_literal_map: dict[str, str] | None = None
    open_enums: OpenEnums | None = None
    open_enum_base_class_map: dict[str, str] | None = None
    ignore_enum_constraints: bool = False
    set_default_enum_member: bool = False
    use_subclass_enum: bool = False
    use_specialized_enum: bool = True
    strict_nullable: bool = False
    omit_redundant_reference_null: bool = False
    keep_reference_null_on_merged_models: bool = False
    use_generic_container_types: bool = False
    enable_faux_immutability: bool = False
    remote_text_cache: DefaultPutDictSchema | None = None
    disable_appending_item_suffix: bool = False
    singularize_last_word_of_item_names: bool = False
    keep_singular_words_in_item_names: bool | None = None
    strict_types: Sequence[StrictTypes] | None = None
    empty_enum_field_name: str | None = None
    custom_class_name_generator: CallableSchema | None = None
    field_extra_keys: set[str] | None = None
    field_include_all_keys: bool = False
    field_extra_keys_without_x_prefix: set[str] | None = None
    model_extra_keys: set[str] | None = None
    model_extra_keys_without_x_prefix: set[str] | None = None
    wrap_string_literal: bool | None = None
    use_title_as_name: bool = False
    infer_union_variant_names: bool = False
    use_tag_as_union_variant_name: bool = False
    infer_union_discriminators: bool = False
    name_allof_union_members_after_branches: bool = False
    use_operation_id_as_name: bool = False
    use_unique_items_as_set: bool = False
    use_unique_items_as_set_by_value: bool = False
    read_set_item_fields_in_class_order: bool = False
    use_tuple_for_fixed_items: bool = False
    use_tuple_for_closed_arrays: bool = False
    use_tuple_for_fixed_length_arrays: bool = False
    use_total_false_for_typed_dict: bool = False
    use_closed_typed_dict: bool = True
    allof_merge_mode: AllOfMergeMode = AllOfMergeMode.Constraints
    allof_class_hierarchy: AllOfClassHierarchy = AllOfClassHierarchy.IfNoConflict
    allow_remote_refs: bool | None = None
    strict_refs: bool = False
    untrusted_input: bool = False
    allow_private_network: bool = False
    http_backend: HTTPBackend = HTTPBackend.AUTO
    http_headers: Sequence[tuple[str, str]] | None = None
    http_local_ref_path: Path | None = None
    http_ignore_tls: bool = False
    http_timeout: float | None = None
    use_annotated: bool = False
    use_serialize_as_any: bool = False
    use_serialize_as_any_for_every_subclass: bool = False
    use_non_positive_negative_number_constrained_types: bool = False
    use_decimal_for_multiple_of: bool = False
    use_decimal_in_field_forms: bool = False
    use_encoded_str_for_constrained_base64: bool = False
    use_strict_str_for_base64: bool = False
    use_msgspec_meta_for_map_keys: bool = False
    merge_msgspec_str_like_union_members: bool = False
    order_bool_before_float_union_members: bool = False
    omit_redundant_constraints: bool = False
    read_length_keywords_by_type: bool = False
    read_object_keywords_by_type: bool = False
    read_msgspec_union_bounds_exactly: bool = False
    keep_string_keywords_beside_formats: bool = False
    use_site_models_for_constrained_refs: bool = False
    use_one_model_per_ref_site: bool = False
    original_field_name_delimiter: str | None = None
    use_double_quotes: bool = False
    use_union_operator: bool = False
    allow_responses_without_content: bool = False
    collapse_root_models: bool = False
    collapse_root_models_name_strategy: CollapseRootModelsNameStrategy | None = None
    collapse_shared_parent_wrappers: bool = False
    keep_constrained_root_models_in_every_container: bool = False
    keep_enum_literal_aliases: bool = False
    keep_reference_null_on_collapsed_root_models: bool = False
    keep_shared_members_on_collapsed_root_models: bool = False
    keep_discriminators_on_collapsed_root_models: bool = False
    collapse_constrained_root_models_as_annotated: bool = False
    remove_unused_models_beside_type_overrides: bool = False
    keep_self_referencing_array_items: bool = False
    keep_defaults_of_inherited_required_fields: bool = False
    omit_incomplete_model_defaults: bool = False
    collapse_reuse_models: bool = False
    skip_root_model: bool = False
    use_root_model_sequence_interface: bool = False
    use_type_alias: bool = False
    use_validate_default_for_root_model_type_aliases: bool = False
    keep_constrained_map_roots_as_classes: bool = False
    keep_root_model_bases_of_fieldless_children: bool = False
    use_plain_alias_for_recursive_models: bool = False
    special_field_name_prefix: str | None = None
    remove_special_field_name_prefix: bool = False
    capitalise_enum_members: bool = False
    capitalise_numbered_enum_members: bool = False
    keep_model_order: bool = False
    order_constructor_fields_by: Sequence[ConstructorFieldOrder] = ()
    use_one_literal_as_default: bool = False
    use_enum_values_in_discriminator: bool = False
    merge_shared_variant_tags: bool = False
    use_unmapped_variant_tag_values: bool = False
    read_mapping_keys_by_schema_tag_type: bool = False
    use_mapped_variants_beside_subtypes: bool = False
    use_root_types_for_mixed_union_map_keys: bool = False
    rename_redeclared_fields_hiding_types: bool = False
    rename_fields_hiding_types_from_type_checkers: bool = False
    read_schema_version_per_document: bool = False
    read_escaped_ref_pointers: bool = False
    read_dynamic_anchors_in_document_order: bool = False
    read_ids_with_empty_fragment: bool = False
    read_refs_in_their_resources: bool = False
    read_single_allof_refs_in_their_documents: bool = False
    read_ref_siblings_in_closed_allof_members: bool = False
    read_one_member_combinators_as_their_member: bool = False
    ignore_ref_siblings_by_schema_version: bool = False
    read_yaml_1_1_numbers_as_text: bool = False
    use_msgspec_tagged_unions: bool = False
    tag_msgspec_by_payload_name: bool = False
    use_msgspec_nullable_enum_alias: bool = False
    use_msgspec_forbid_unknown_fields: bool = False
    use_typed_nullable_map_values: bool = False
    use_typed_map_values_beside_other_types: bool = False
    use_single_dict_for_object_maps: bool = False
    read_unevaluated_properties: bool = False
    read_kubernetes_extensions: bool = False
    use_single_value_enum_as_const: bool = False
    read_const_beside_enum: bool = False
    read_format_as_annotation: bool = False
    read_uuid6_uuid7_uuid8_formats: bool = False
    filter_literal_values: bool = False
    intersect_allof_keywords: bool = False
    intersect_combined_schema_keywords: bool = False
    distribute_allof_over_unions: bool = False
    distribute_allof_over_object_branches: bool = False
    intersect_merged_allof_members: bool = False
    read_allof_parents_as_their_models: bool = False
    read_allof_parents_in_mro_order: bool = False
    read_inherited_property_schemas_in_mro_order: bool = False
    read_nullable_beside_type_list: bool = False
    keep_null_of_nullable_items: bool = False
    keep_field_defaults_off_branch_roots: bool = False
    keep_enum_member_values: bool = False
    known_third_party: list[str] | None = None
    custom_formatters: list[str] | None = None
    custom_formatters_kwargs: dict[str, Any] | None = None
    use_pendulum: bool = False
    use_standard_primitive_types: bool = False
    use_str_for_formats_msgspec_cannot_decode: bool = False
    use_object_type: bool = False
    untyped_value_type: str | None = None
    http_query_parameters: Sequence[tuple[str, str]] | None = None
    treat_dot_as_module: bool | None = None
    strict_dotted_module_names: bool = False
    rename_submodules_hidden_by_classes: bool = False
    use_exact_imports: bool = False
    use_type_checking_imports: bool | None = None
    default_field_extras: dict[str, Any] | None = None
    target_datetime_class: DatetimeClassType | None = None
    target_date_class: DateClassType | None = None
    keyword_only: bool = False
    frozen_dataclasses: bool = False
    no_alias: bool = False
    use_serialization_alias: bool = False
    use_frozen_field: bool = False
    use_default_factory_for_optional_nested_models: bool = False
    formatters: list[Formatter] | None = None
    builtin_format_line_length: int | None = None
    defer_formatting: bool = False
    parent_scoped_naming: bool = False
    naming_strategy: NamingStrategy | None = None
    duplicate_name_suffix: dict[str, str] | None = None
    use_duplicate_name_suffix_for_every_collision: bool = False
    dataclass_arguments: DataclassArguments | None = None
    keep_false_dataclass_arguments: bool = False
    import_overrides: dict[str, str] | None = None
    type_mappings: list[str] | None = None
    type_overrides: dict[str, str] | None = None
    type_overrides_replace_whole_type: bool = False
    use_x_python_type_as_written: bool = False
    use_x_python_import_for_every_ref: bool = False
    use_bytes_for_content_media_type: bool = False
    use_bounds_for_float_const: bool = False
    read_only_write_only_model_type: ReadOnlyWriteOnlyModelType | None = None
    dedupe_request_response_variants: bool = False
    dedupe_numbered_request_response_variants: bool = False
    field_type_collision_strategy: FieldTypeCollisionStrategy | None = None
    target_pydantic_version: TargetPydanticVersion | None = None
    default_value_overrides: Mapping[str, Any] | None = None
    external_ref_mapping: dict[str, str] | None = None

    @field_validator("additional_imports")
    @classmethod
    def validate_additional_imports(cls, value: list[str] | None) -> list[str] | None:
        """Require additional imports to be safe Python import paths."""
        return _validate_additional_import_paths(value, NEWEST_TARGET)

    _validate_named_paths = field_validator(*_NAMED_PATHS)(validate_named_paths)
    _validate_untyped_value_type = field_validator("untyped_value_type")(validate_untyped_value_type)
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
