"""Enum definitions for datamodel-code-generator.

This module contains all enum types used by the CLI and code generation,
separated from the main module to allow fast CLI startup without loading pydantic.
"""

from __future__ import annotations

from enum import Enum
from typing import Final

from typing_extensions import TypedDict, assert_never


class DataclassArguments(TypedDict, total=False):
    """Arguments for @dataclass decorator."""

    init: bool
    repr: bool
    eq: bool
    order: bool
    unsafe_hash: bool
    frozen: bool
    match_args: bool
    kw_only: bool
    slots: bool
    weakref_slot: bool


MIN_VERSION: Final[int] = 10
MAX_VERSION: Final[int] = 15
DEFAULT_SHARED_MODULE_NAME: Final[str] = "shared"


class _ExitCode:
    """The exit codes of the command line: `__main__.Exit`, and those its fast paths and target runs return as ints."""

    OK: Final = 0
    DIFF: Final = 1
    ERROR: Final = 2
    INTERRUPTED: Final = 3


class InputFileType(Enum):
    """Supported input file types for schema parsing."""

    Auto = "auto"
    OpenAPI = "openapi"
    AsyncAPI = "asyncapi"
    JsonSchema = "jsonschema"
    MCPTools = "mcp-tools"
    XMLSchema = "xmlschema"
    Protobuf = "protobuf"
    Avro = "avro"
    Json = "json"
    Yaml = "yaml"
    Dict = "dict"
    CSV = "csv"
    GraphQL = "graphql"


class DataModelType(Enum):
    """Supported output data model types."""

    PydanticV2BaseModel = "pydantic_v2.BaseModel"
    PydanticV2Dataclass = "pydantic_v2.dataclass"
    DataclassesDataclass = "dataclasses.dataclass"
    TypingTypedDict = "typing.TypedDict"
    MsgspecStruct = "msgspec.Struct"
    PanderaDataFrameModel = "pandera.DataFrameModel"


_PYDANTIC_MODEL_TYPES: Final = frozenset({DataModelType.PydanticV2BaseModel, DataModelType.PydanticV2Dataclass})


class _OutputModelFamily(str, Enum):
    """Compatibility family used when preserving input-model references."""

    PYDANTIC = "pydantic"
    DATACLASS = "dataclass"
    TYPEDDICT = "typeddict"
    MSGSPEC = "msgspec"
    PANDERA = "pandera"


def _get_output_model_family(data_model_type: DataModelType | None) -> _OutputModelFamily:
    """Resolve the reference-compatible family for an output model selection."""
    match data_model_type:
        case None | DataModelType.PydanticV2BaseModel | DataModelType.PydanticV2Dataclass:
            return _OutputModelFamily.PYDANTIC
        case DataModelType.DataclassesDataclass:
            return _OutputModelFamily.DATACLASS
        case DataModelType.TypingTypedDict:
            return _OutputModelFamily.TYPEDDICT
        case DataModelType.MsgspecStruct:
            return _OutputModelFamily.MSGSPEC
        case DataModelType.PanderaDataFrameModel:
            return _OutputModelFamily.PANDERA
    assert_never(data_model_type)


def _extends_pydantic_model(data_model_type: DataModelType | None) -> bool:
    """Return whether a class of the output can extend a Pydantic model: Pydantic builds no dataclass on one."""
    return data_model_type not in {DataModelType.PydanticV2Dataclass, DataModelType.PanderaDataFrameModel}


class ReuseScope(Enum):
    """Scope for model reuse deduplication.

    module: Deduplicate identical models within each module (default).
    tree: Deduplicate identical models across all modules, placing shared models in shared.py.
    """

    Module = "module"
    Tree = "tree"


class OpenAPIScope(Enum):
    """Scopes for OpenAPI model generation."""

    Schemas = "schemas"
    Paths = "paths"
    Tags = "tags"
    Parameters = "parameters"
    Webhooks = "webhooks"
    RequestBodies = "requestbodies"
    Api = "api"


_DEFAULT_OPENAPI_SCOPES: Final = (OpenAPIScope.Schemas,)


def _openapi_scopes_or_default(scopes: list[OpenAPIScope] | None) -> list[OpenAPIScope]:
    """Return the OpenAPI scopes a configuration gives, or a new list of the default ones where it gives none."""
    return scopes or [*_DEFAULT_OPENAPI_SCOPES]


class AllExportsScope(Enum):
    """Scope for __all__ exports in __init__.py.

    children: Export models from direct child modules only.
    recursive: Export models from all descendant modules recursively.
    """

    Children = "children"
    Recursive = "recursive"


class AllExportsCollisionStrategy(Enum):
    """Strategy for handling name collisions in recursive exports.

    error: Raise an error when name collision is detected.
    minimal_prefix: Add module prefix only to colliding names.
    full_prefix: Add full module path prefix to all colliding names.
    """

    Error = "error"
    MinimalPrefix = "minimal-prefix"
    FullPrefix = "full-prefix"


class FieldTypeCollisionStrategy(Enum):
    """Strategy for handling field name and type name collisions.

    rename_field: Rename the field with a suffix and add alias (default).
    rename_type: Rename the type class with a suffix to preserve field name.
    """

    RenameField = "rename-field"
    RenameType = "rename-type"


class ExtraFields(str, Enum):
    """Generated model behavior for unknown input fields."""

    Allow = "allow"
    Ignore = "ignore"
    Forbid = "forbid"


class SchemaValidatorType(Enum):
    """Schema-derived runtime validator backend."""

    PydanticV2 = "pydantic-v2"


class HTTPBackend(Enum):
    """HTTP client backend selection policy."""

    AUTO = "auto"
    HTTPX = "httpx"
    HTTPX2 = "httpx2"


class NamingStrategy(Enum):
    """Strategy for naming models and telling duplicate model names apart.

    numbered: Append numeric suffix (Address1, Address2) [default].
    parent_prefixed: Prefix every nested model with the name of the model that holds it, in CamelCase, nested parents
        included (CompanyAddress, CompanyEmployeeHomeAddress); the model names are those of full_path where the class
        names are converted as by default, as a custom_class_name_generator gets the names joined by an underscore
        (Company_address) here and in CamelCase (CompanyAddress) under full_path.
    full_path: Prefix every nested model with the names of the models that hold it (CompanyEmployeeHomeAddress).
    primary_first: Prioritize primary schema definitions, others get suffix.
    definitions_first: Give a definition its own name before any other model that asks for it, in every document, and
        number the model that took it first; the models are numbered as by numbered otherwise.
    enclosing_model: Prefix every nested model with the final name of the model it is built for, once (CompanyAddress,
        StreamEvent1 for the first branch of the union StreamEvent); a definition keeps its own name.
    """

    Numbered = "numbered"
    ParentPrefixed = "parent-prefixed"
    FullPath = "full-path"
    PrimaryFirst = "primary-first"
    DefinitionsFirst = "definitions-first"
    EnclosingModel = "enclosing-model"


class ClassNameAffixScope(Enum):
    """Scope for applying class name prefix/suffix.

    All: Apply to all classes including enums (default).
    Models: Apply only to model classes (BaseModel, TypedDict, dataclass, msgspec).
    Enums: Apply only to enum classes.
    """

    All = "all"
    Models = "models"
    Enums = "enums"


class CollapseRootModelsNameStrategy(Enum):
    """Strategy for naming when collapsing root models with object references.

    child: Keep the inner (child) model's name, remove the wrapper.
    parent: Rename inner model to wrapper's name, remove the wrapper.
    """

    Child = "child"
    Parent = "parent"


class AllOfMergeMode(Enum):
    """Mode for field merging in allOf schemas.

    constraints: Merge only constraint fields (minItems, maxItems, pattern, etc.) from parent.
    all: Merge constraints plus annotation fields (default, examples) from parent.
    none: Do not merge any fields from parent properties.
    """

    Constraints = "constraints"
    All = "all"
    NoMerge = "none"


class AllOfClassHierarchy(Enum):
    """How to map allOf references to class hierarchies."""

    IfNoConflict = "if-no-conflict"
    Always = "always"


class GraphQLScope(Enum):
    """Scopes for GraphQL model generation."""

    Schema = "schema"


class ReadOnlyWriteOnlyModelType(Enum):
    """Model generation strategy for readOnly/writeOnly fields.

    RequestResponse: Generate only Request/Response model variants (no base model).
    All: Generate Base, Request, and Response models.
    """

    RequestResponse = "request-response"
    All = "all"


class OpenEnums(Enum):
    """Which enums accept values they do not list (``--open-enums``).

    None_: no enum, as without the option.
    Extensible: the enums whose schema marks them open (``x-extensible-enum: true``, or ``x-ms-enum`` with
        ``modelAsString: true``).
    Responses: as All for an enum that only the responses of an OpenAPI document's operations reach (and the request
        bodies of its webhooks and callbacks, which the API sends), as Extensible for every other enum.
    All: every enum of two or more values, except one whose schema closes it (``x-extensible-enum: false``,
        ``modelAsString: false``).
    """

    None_ = "none"
    Extensible = "extensible"
    Responses = "responses"
    All = "all"


class ModuleSplitMode(Enum):
    """Mode for splitting generated models into separate files.

    Single: Generate one file per model class.
    """

    Single = "single"


class TargetPydanticVersion(Enum):
    """Target Pydantic version for generated code.

    An unset target emits the newest supported feature forms and keeps the populate_by_name config naming of V2,
    and the experimental MISSING import of V2_12.

    V2: Generate code tested on Pydantic 2.8.2+, in forms that need 2.1+ (uses populate_by_name).
    V2_11: Generate code for Pydantic 2.11+ (uses validate_by_name).
    V2_12: Generate code for Pydantic 2.12+ (supports MISSING sentinel).
    V2_14: Generate code for Pydantic 2.14+ (imports MISSING from pydantic; bytes patterns can select Python's
        regex engine; pydantic_v2.dataclass writes required Field(...) fields before the fields with defaults of
        the same class; a number schema keeps multipleOf on a timedelta).
    """

    V2 = "2"
    V2_11 = "2.11"
    V2_12 = "2.12"
    V2_14 = "2.14"


def _version_key(version: str) -> tuple[int, ...]:
    """Convert a dotted version, such as a target or a requirement's minimum, into comparable integer parts."""
    return tuple(int(part) for part in version.split("."))


def _pydantic_version_key(target_version: TargetPydanticVersion | str) -> tuple[int, ...]:
    """Convert a target Pydantic version into comparable integer parts."""
    return _version_key(target_version.value if isinstance(target_version, TargetPydanticVersion) else target_version)


def _is_pydantic_version_at_least(
    target_version: TargetPydanticVersion | str,
    minimum: TargetPydanticVersion | str,
) -> bool:
    return _pydantic_version_key(target_version) >= _pydantic_version_key(minimum)


class AliasGenerator(Enum):
    """Supported Pydantic v2 alias generator helpers."""

    ToCamel = "to_camel"
    ToPascal = "to_pascal"
    ToSnake = "to_snake"


class UnionMode(Enum):
    """Union discriminator mode for Pydantic v2."""

    smart = "smart"
    left_to_right = "left_to_right"


class CustomFileHeaderMode(Enum):
    """Strategy for combining custom and generated file headers."""

    Replace = "replace"
    Prepend = "prepend"


class InputModelRefStrategy(Enum):
    """Strategy for handling referenced types in --input-model.

    RegenerateAll: Regenerate all referenced types into target output type.
    ReuseForeign: Reuse types from different model families via import,
                  regenerate same-family types into target output type.
    ReuseAll: Reuse all referenced types via import, no regeneration.
    """

    RegenerateAll = "regenerate-all"
    ReuseForeign = "reuse-foreign"
    ReuseAll = "reuse-all"


class StrictTypes(Enum):
    """Strict type options for generated models."""

    str = "str"
    bytes = "bytes"
    int = "int"
    float = "float"
    bool = "bool"
    datetime = "datetime"
    date = "date"
    time = "time"


class DefaultValueType(Enum):
    """Schema default value types that can be deserialized in generated code."""

    Decimal = "decimal"
    Enum = "enum"
    Model = "model"


class ConstructorFieldOrder(Enum):
    """What decides the order of the constructor fields of dataclass and msgspec.Struct models."""

    FinalNames = "final-names"
    WrittenDefaults = "written-defaults"


class OpenAPIAsDefinitions(Enum):
    """OpenAPI schemas that get the model a definitions entry of the same schema gets."""

    PathsBodies = "paths-bodies"
    RefComponents = "ref-components"


class JsonSchemaVersion(Enum):
    """JSON Schema draft versions.

    Auto: Auto-detect from $schema field or heuristics (default).
    """

    Draft4 = "draft-04"
    Draft6 = "draft-06"
    Draft7 = "draft-07"
    Draft201909 = "2019-09"
    Draft202012 = "2020-12"
    Auto = "auto"


class OpenAPIVersion(Enum):
    """OpenAPI specification versions.

    Auto: Auto-detect from openapi field (default).
    """

    V30 = "3.0"
    V31 = "3.1"
    V32 = "3.2"
    Auto = "auto"


class AsyncAPIVersion(Enum):
    """AsyncAPI specification versions.

    Auto: Auto-detect from asyncapi field (default).
    """

    V2 = "2.0"
    V3 = "3.0"
    Auto = "auto"


class XMLSchemaVersion(Enum):
    """XML Schema specification versions.

    Auto: Auto-detect from XML Schema versioning attributes and XSD 1.1 constructs (default).
    """

    V10 = "1.0"
    V11 = "1.1"
    Auto = "auto"


class ProtobufVersion(Enum):
    """Protocol Buffers schema syntax versions.

    Auto: Auto-detect from each file's syntax or edition declaration. Files without a syntax declaration are proto2.
    """

    Proto2 = "proto2"
    Proto3 = "proto3"
    Edition2023 = "2023"
    Auto = "auto"


class VersionMode(Enum):
    """Schema version validation mode.

    Lenient: Accept all features regardless of declared version (default).
    Strict: Warn on features outside declared/detected version.
    """

    Lenient = "lenient"
    Strict = "strict"


class ServerType(Enum):
    """Server package a generation run adds to the models."""

    FastAPI = "fastapi"


class ServerLayout(Enum):
    """Module layout of a generated server package."""

    Routers = "routers"
    Single = "single"


class ServerHandlerMode(Enum):
    """Kind of function a generated service method is."""

    Sync = "sync"
    Async = "async"


class ServerBodyMode(Enum):
    """How a generated server passes request bodies to services."""

    Typed = "typed"
    Request = "request"


class ClientType(Enum):
    """Client package a generation run adds to the models."""

    HTTPX2 = "httpx2"


class ClientSignatureStyle(Enum):
    """How generated client methods declare keyword arguments."""

    Explicit = "explicit"
    Unpack = "unpack"


class ClientBodyArguments(Enum):
    """How generated client methods take request bodies."""

    Body = "body"
    Both = "both"


class ClientAsyncAPIPerspective(Enum):
    """Which side of its channels an AsyncAPI document describes, whose sends a generated client receives."""

    Server = "server"
    Client = "client"


class ClientTools(Enum):
    """Which tool table a generated client adds over its operations, for agents that call them by name."""

    Functions = "functions"
    Mcp = "mcp"


__all__ = [
    "DEFAULT_SHARED_MODULE_NAME",
    "MAX_VERSION",
    "MIN_VERSION",
    "AliasGenerator",
    "AllExportsCollisionStrategy",
    "AllExportsScope",
    "AllOfClassHierarchy",
    "AllOfMergeMode",
    "AsyncAPIVersion",
    "ClassNameAffixScope",
    "ClientAsyncAPIPerspective",
    "ClientBodyArguments",
    "ClientSignatureStyle",
    "ClientTools",
    "ClientType",
    "CollapseRootModelsNameStrategy",
    "ConstructorFieldOrder",
    "CustomFileHeaderMode",
    "DataModelType",
    "DataclassArguments",
    "DefaultValueType",
    "FieldTypeCollisionStrategy",
    "GraphQLScope",
    "HTTPBackend",
    "InputFileType",
    "InputModelRefStrategy",
    "JsonSchemaVersion",
    "ModuleSplitMode",
    "NamingStrategy",
    "OpenAPIAsDefinitions",
    "OpenAPIScope",
    "OpenAPIVersion",
    "OpenEnums",
    "ProtobufVersion",
    "ReadOnlyWriteOnlyModelType",
    "ReuseScope",
    "SchemaValidatorType",
    "ServerBodyMode",
    "ServerHandlerMode",
    "ServerLayout",
    "ServerType",
    "StrictTypes",
    "TargetPydanticVersion",
    "UnionMode",
    "VersionMode",
    "XMLSchemaVersion",
]
