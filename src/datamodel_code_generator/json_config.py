"""JSON configuration loading and validation helpers."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from io import TextIOBase
from pathlib import Path
from typing import Any, ClassVar, Literal, TypeAlias, cast

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError

from datamodel_code_generator._config_fields import DEFAULT_ENCODING, json_file
from datamodel_code_generator._json_config_fields import JsonConfigFieldName as _JsonConfigFieldName
from datamodel_code_generator._json_limits import CLIENT_PROTOCOLS_MAX_DEPTH
from datamodel_code_generator._json_output import JSON_SCHEMA_DRAFT_2020_12 as JSON_SCHEMA_DRAFT_2020_12
from datamodel_code_generator._json_output import (
    schema_document,
)
from datamodel_code_generator.deprecations import warn_deprecated
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.validators import ValidatorsConfig, format_validation_error

_JSON_STRING_OR_BRACKET = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"?|[\[\]{}]')

JsonConfigSource: TypeAlias = str | Path | TextIOBase | dict[str, Any] | None
JsonConfigFieldName: TypeAlias = _JsonConfigFieldName
JsonConfigOptionName: TypeAlias = Literal[
    "--aliases",
    "--base-class-map",
    "--client-operations",
    "--client-protocols",
    "--client-resource-names",
    "--custom-formatters-kwargs",
    "--default-values",
    "--duplicate-name-suffix",
    "--enum-field-as-literal-map",
    "--extra-template-data",
    "--import-overrides",
    "--model-name-map",
    "--open-enum-base-class-map",
    "--serialization-aliases",
    "--server-body-modes",
    "--server-dependency-arguments",
    "--server-handler-modes",
    "--server-operation-names",
    "--server-parameter-names",
    "--server-primary-responses",
    "--server-router-names",
    "--type-overrides",
    "--validators",
]
JsonConfigErrorName: TypeAlias = Literal[
    "alias mapping",
    "custom_formatters_kwargs mapping",
    "default values mapping",
    "extra template data",
    "serialization alias mapping",
    "validators configuration",
]


class JsonConfigError(Exception):
    """Error raised when a JSON configuration value cannot be loaded or validated."""


class StringMappingConfig(RootModel[dict[str, str]]):
    """JSON object with string keys and string values."""


class StringOrStringListMappingConfig(RootModel[dict[str, str | list[str]]]):
    """JSON object with string keys and string or list-of-string values."""


class EnumFieldAsLiteralMapConfig(RootModel[dict[str, Literal["literal", "enum"]]]):
    """Per-field enum/literal generation override mapping."""


class OpenEnumBaseClassMapConfig(RootModel[dict[Literal["Enum", "StrEnum", "IntEnum"], str]]):
    """Base classes that open the Enum classes of open enums, by the class an enum is written on."""


class DuplicateNameSuffixConfig(RootModel[dict[Literal["model", "enum", "default"], str]]):
    """Duplicate-name suffix mapping."""


class DefaultValuesConfig(RootModel[dict[str, Any]]):
    """Default value override mapping."""


class ExtraTemplateDataConfig(RootModel[dict[str, dict[str, Any]]]):
    """Extra template data mapping."""


class LegacyExtraTemplateDataConfig(RootModel[dict[str, Any]]):
    """Legacy extra template data mapping accepted during strict-validation migration."""


class ClientOperationsConfig(RootModel[dict[str, dict[str, Any]]]):
    """Client settings keyed by operation reference; the client target validates their members."""

    model_config = ConfigDict(defer_build=True)


class ClientProtocolsConfig(RootModel[dict[str, Any]]):
    """Client helper definitions keyed by helper name; the client target validates them."""

    model_config = ConfigDict(defer_build=True)


class ServerHandlerModesConfig(RootModel[dict[str, Literal["sync", "async"]]]):
    """Handler modes of server operations, keyed by operation reference."""

    model_config = ConfigDict(defer_build=True)


class ServerBodyModesConfig(RootModel[dict[str, Literal["typed", "request"]]]):
    """Request body modes of server operations, keyed by operation reference."""

    model_config = ConfigDict(defer_build=True)


class ServerPrimaryResponseConfig(BaseModel):
    """The declared response a bare server return value takes."""

    model_config = ConfigDict(extra="forbid", defer_build=True)

    status_code: int = Field(strict=True, ge=100, le=599)
    media_type: str | None = None


class ServerPrimaryResponsesConfig(RootModel[dict[str, ServerPrimaryResponseConfig]]):
    """Primary responses of server operations, keyed by operation reference."""

    model_config = ConfigDict(defer_build=True)


class ServerDependencyArgumentsConfig(RootModel[dict[str, dict[str, str]]]):
    """Import paths of the dependencies service methods receive, keyed by group key, then by argument name."""

    model_config = ConfigDict(defer_build=True)


class ServerParameterNamesConfig(RootModel[dict[str, dict[str, str]]]):
    """Server argument names keyed by operation reference, then by location and parameter name."""

    model_config = ConfigDict(defer_build=True)


JsonConfigStrictModel: TypeAlias = (
    type[StringMappingConfig]
    | type[StringOrStringListMappingConfig]
    | type[EnumFieldAsLiteralMapConfig]
    | type[DuplicateNameSuffixConfig]
    | type[OpenEnumBaseClassMapConfig]
    | type[DefaultValuesConfig]
    | type[ExtraTemplateDataConfig]
    | type[ClientOperationsConfig]
    | type[ClientProtocolsConfig]
    | type[ServerHandlerModesConfig]
    | type[ServerBodyModesConfig]
    | type[ServerPrimaryResponsesConfig]
    | type[ServerDependencyArgumentsConfig]
    | type[ServerParameterNamesConfig]
    | type[ValidatorsConfig]
)
JsonConfigLegacyModel: TypeAlias = type[StringMappingConfig] | type[LegacyExtraTemplateDataConfig]


class JsonConfigSchemasPayload(BaseModel):
    """Strict JSON configuration schemas accepted by datamodel-code-generator."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True, protected_namespaces=(), defer_build=True)

    aliases: StringOrStringListMappingConfig | None = Field(default=None)
    base_class_map: StringOrStringListMappingConfig | None = Field(default=None, alias="base-class-map")
    client_operations: ClientOperationsConfig | None = Field(default=None, alias="client-operations")
    client_protocols: ClientProtocolsConfig | None = Field(default=None, alias="client-protocols")
    client_resource_names: StringMappingConfig | None = Field(default=None, alias="client-resource-names")
    custom_formatters_kwargs: StringMappingConfig | None = Field(default=None, alias="custom-formatters-kwargs")
    default_values: DefaultValuesConfig | None = Field(default=None, alias="default-values")
    duplicate_name_suffix: DuplicateNameSuffixConfig | None = Field(default=None, alias="duplicate-name-suffix")
    enum_field_as_literal_map: EnumFieldAsLiteralMapConfig | None = Field(
        default=None, alias="enum-field-as-literal-map"
    )
    extra_template_data: ExtraTemplateDataConfig | None = Field(default=None, alias="extra-template-data")
    import_overrides: StringMappingConfig | None = Field(default=None, alias="import-overrides")
    model_name_map: StringMappingConfig | None = Field(default=None, alias="model-name-map")
    open_enum_base_class_map: OpenEnumBaseClassMapConfig | None = Field(default=None, alias="open-enum-base-class-map")
    serialization_aliases: StringMappingConfig | None = Field(default=None, alias="serialization-aliases")
    server_body_modes: ServerBodyModesConfig | None = Field(default=None, alias="server-body-modes")
    server_dependency_arguments: ServerDependencyArgumentsConfig | None = Field(
        default=None, alias="server-dependency-arguments"
    )
    server_handler_modes: ServerHandlerModesConfig | None = Field(default=None, alias="server-handler-modes")
    server_operation_names: StringMappingConfig | None = Field(default=None, alias="server-operation-names")
    server_parameter_names: ServerParameterNamesConfig | None = Field(default=None, alias="server-parameter-names")
    server_primary_responses: ServerPrimaryResponsesConfig | None = Field(
        default=None, alias="server-primary-responses"
    )
    server_router_names: StringMappingConfig | None = Field(default=None, alias="server-router-names")
    type_overrides: StringMappingConfig | None = Field(default=None, alias="type-overrides")
    validators: ValidatorsConfig | None = Field(default=None)


def json_config_json_schema() -> str:
    """Return JSON Schema for strict JSON configuration payloads."""
    return schema_document(JsonConfigSchemasPayload.model_json_schema(mode="validation"), "sorted-ascii")


def _invalid_json_message(option_name: str, error: object, load_error_name: str | None) -> str:
    if load_error_name:
        return f"Unable to load {load_error_name}: {error}"
    if option_name:
        return f"Invalid JSON for {option_name}: {error}"
    return f"Invalid JSON: {error}"


def document_base(value: Any, directory: Path, fallback: Path) -> Path:
    """Return the directory that the documents a JSON option value names resolve against.

    A value that names a JSON file resolves against that file's directory, or against the directory of a link when the
    file is given through one; a relative file is joined to ``directory``. Inline JSON, a table and no value resolve
    against ``fallback``.
    """
    if isinstance(value, str | Path) and (file := json_file(value)) is not None:
        return (directory / file).parent
    return fallback


def _read_json_or_inline(value: str) -> str:
    if (path := json_file(value)) is None:
        return value

    try:
        return path.read_text(encoding=DEFAULT_ENCODING)
    except (OSError, UnicodeDecodeError) as e:
        msg = f"Unable to read JSON file {stable_repr(value)}: {e}"
        raise JsonConfigError(msg) from e


def _nests_deeper(value: str, max_depth: int) -> bool:
    """Return whether JSON text opens more than max_depth arrays and objects at once, skipping strings."""
    depth = 0
    for match in _JSON_STRING_OR_BRACKET.finditer(value):
        match match.group():
            case "[" | "{":
                depth += 1
                if depth > max_depth:
                    return True
            case "]" | "}":
                depth -= 1
            case _:
                pass
    return False


def _loads_json(value: str, *, option_name: str, load_error_name: str | None, max_depth: int | None = None) -> Any:
    """Parse JSON text, reporting text the parser refuses, or nests deeper than max_depth, with one fixed message."""
    if max_depth is not None and _nests_deeper(value, max_depth):
        msg = _invalid_json_message(option_name, f"nests collections deeper than {max_depth} levels", load_error_name)
        raise JsonConfigError(msg)
    try:
        return json.loads(value)
    except json.JSONDecodeError as e:
        msg = _invalid_json_message(option_name, e, load_error_name)
        raise JsonConfigError(msg) from e
    except RecursionError as e:
        msg = _invalid_json_message(option_name, "nests too deeply to parse", load_error_name)
        raise JsonConfigError(msg) from e
    except ValueError as e:
        msg = _invalid_json_message(option_name, "has an integer with too many digits", load_error_name)
        raise JsonConfigError(msg) from e


def _load_json_source(
    value: JsonConfigSource, *, option_name: str, load_error_name: str | None = None, max_depth: int | None = None
) -> Any:
    match value:
        case None | dict():
            return value
        case TextIOBase() as data:
            with data:
                return _loads_json(
                    data.read(), option_name=option_name, load_error_name=load_error_name, max_depth=max_depth
                )

    text = _read_json_or_inline(str(value))
    return _loads_json(text, option_name=option_name, load_error_name=load_error_name, max_depth=max_depth)


def _to_defaultdict(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    return defaultdict(dict, {key: _to_defaultdict(child) for key, child in value.items()})


@dataclass(frozen=True)
class JsonConfigSpec:
    """Validation spec for a JSON configuration option."""

    option_name: JsonConfigOptionName
    strict_model: JsonConfigStrictModel
    legacy_model: JsonConfigLegacyModel | None = None
    as_defaultdict: bool = False
    load_error_name: JsonConfigErrorName | None = None
    validation_error_name: JsonConfigErrorName | None = None
    validation_error_message: str | None = None
    max_depth: int | None = None

    def validate(self, raw: Any) -> Any:
        """Validate a loaded JSON value and return the normalized config value."""
        try:
            result = self.strict_model.model_validate(raw).root
        except ValidationError as strict_error:
            result = self._validate_legacy(raw, strict_error)

        return _to_defaultdict(result) if self.as_defaultdict else result

    def _strict_validation_error(self, strict_error: ValidationError) -> JsonConfigError:
        error_message = self.validation_error_message or format_validation_error(strict_error)
        match self.validation_error_name, self.load_error_name:
            case str(name), _:
                msg = f"Invalid {name}: {error_message}"
            case None, str(name):
                msg = f"Unable to load {name}: {error_message}"
            case _:
                msg = f"Invalid {self.option_name}: {error_message}"
        return JsonConfigError(msg)

    def _validate_legacy(
        self,
        raw: Any,
        strict_error: ValidationError,
    ) -> Any:
        if self.legacy_model is None:
            raise self._strict_validation_error(strict_error) from strict_error

        try:
            result = self.legacy_model.model_validate(raw).root
        except ValidationError as legacy_error:
            msg = f"Invalid {self.option_name}: {format_validation_error(legacy_error)}"
            raise JsonConfigError(msg) from legacy_error

        warn_deprecated(
            "config.json-config-strict-validation",
            details=(
                f"{self.option_name} currently falls back to legacy validation for compatibility, "
                "but a future release will fail when the value does not match the documented JSON Schema. "
                f"First validation issue: {format_validation_error(strict_error)}"
            ),
        )
        return result


class JsonConfigSpecs:
    """Registry of JSON configuration specs."""

    by_field_name: ClassVar[dict[JsonConfigFieldName, JsonConfigSpec]] = {
        "aliases": JsonConfigSpec(
            "--aliases",
            StringOrStringListMappingConfig,
            load_error_name="alias mapping",
            validation_error_message=(
                "must be a JSON mapping with string keys and string or list of strings values "
                '(e.g. {"from": "to", "field": ["alias1", "alias2"]})'
            ),
        ),
        "base_class_map": JsonConfigSpec("--base-class-map", StringOrStringListMappingConfig),
        "client_operations": JsonConfigSpec("--client-operations", ClientOperationsConfig),
        "client_protocols": JsonConfigSpec(
            "--client-protocols", ClientProtocolsConfig, max_depth=CLIENT_PROTOCOLS_MAX_DEPTH
        ),
        "client_resource_names": JsonConfigSpec("--client-resource-names", StringMappingConfig),
        "custom_formatters_kwargs": JsonConfigSpec(
            "--custom-formatters-kwargs",
            StringMappingConfig,
            load_error_name="custom_formatters_kwargs mapping",
            validation_error_message='must be a JSON string mapping (e.g. {"key": "value", ...})',
        ),
        "default_values": JsonConfigSpec(
            "--default-values",
            DefaultValuesConfig,
            load_error_name="default values mapping",
            validation_error_message="must be a JSON object with string keys",
        ),
        "duplicate_name_suffix": JsonConfigSpec(
            "--duplicate-name-suffix",
            DuplicateNameSuffixConfig,
            legacy_model=StringMappingConfig,
        ),
        "enum_field_as_literal_map": JsonConfigSpec(
            "--enum-field-as-literal-map",
            EnumFieldAsLiteralMapConfig,
            legacy_model=StringMappingConfig,
        ),
        "extra_template_data": JsonConfigSpec(
            "--extra-template-data",
            ExtraTemplateDataConfig,
            legacy_model=LegacyExtraTemplateDataConfig,
            as_defaultdict=True,
            load_error_name="extra template data",
        ),
        "import_overrides": JsonConfigSpec("--import-overrides", StringMappingConfig),
        "model_name_map": JsonConfigSpec("--model-name-map", StringMappingConfig),
        "open_enum_base_class_map": JsonConfigSpec("--open-enum-base-class-map", OpenEnumBaseClassMapConfig),
        "serialization_aliases": JsonConfigSpec(
            "--serialization-aliases",
            StringMappingConfig,
            load_error_name="serialization alias mapping",
            validation_error_message='must be a JSON string mapping (e.g. {"key": "value", ...})',
        ),
        "server_body_modes": JsonConfigSpec("--server-body-modes", ServerBodyModesConfig),
        "server_dependency_arguments": JsonConfigSpec("--server-dependency-arguments", ServerDependencyArgumentsConfig),
        "server_handler_modes": JsonConfigSpec("--server-handler-modes", ServerHandlerModesConfig),
        "server_operation_names": JsonConfigSpec("--server-operation-names", StringMappingConfig),
        "server_parameter_names": JsonConfigSpec("--server-parameter-names", ServerParameterNamesConfig),
        "server_primary_responses": JsonConfigSpec("--server-primary-responses", ServerPrimaryResponsesConfig),
        "server_router_names": JsonConfigSpec("--server-router-names", StringMappingConfig),
        "type_overrides": JsonConfigSpec("--type-overrides", StringMappingConfig),
        "validators": JsonConfigSpec(
            "--validators",
            ValidatorsConfig,
            load_error_name="validators configuration",
            validation_error_name="validators configuration",
        ),
    }


def load_json_config_field(
    field_name: JsonConfigFieldName,
    value: JsonConfigSource,
) -> Any:
    """Load and validate a JSON configuration field by Config field name."""
    spec = JsonConfigSpecs.by_field_name[field_name]
    raw = _load_json_source(
        value, option_name=spec.option_name, load_error_name=spec.load_error_name, max_depth=spec.max_depth
    )
    return None if raw is None else spec.validate(raw)


def validate_json_value_or_file(value: str, *, option_name: str = "") -> dict[str, object]:
    """Parse and validate a JSON object or JSON file path for argparse-compatible callers."""
    raw = _load_json_source(value, option_name=option_name)
    if not isinstance(raw, dict):
        msg = f"Expected a JSON object, got {type(raw).__name__}"
        raise JsonConfigError(msg)
    return cast("dict[str, object]", raw)
