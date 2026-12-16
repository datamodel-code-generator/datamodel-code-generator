"""OpenAPI and Swagger specification parser.

Extends JsonSchemaParser to handle OpenAPI 2.0 (Swagger), 3.0, 3.1, and 3.2
specifications, including paths, operations, parameters, and request/response bodies.
"""

from __future__ import annotations

import fnmatch as fnmatch
import re
from collections import defaultdict
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from enum import Enum
from functools import cache, cached_property, partial
from operator import getitem
from re import Pattern
from types import UnionType
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Final, Optional, TypeVar, Union, cast, get_args, get_origin
from warnings import warn

from pydantic import Field, StrictBool, ValidationError, WrapValidator, field_validator
from typing_extensions import Unpack, override

from datamodel_code_generator._debug import snooper_to_methods
from datamodel_code_generator._document_reader import as_mapping as _as_mapping
from datamodel_code_generator._document_reader import discriminator_mapping_ref, string_key, string_keys
from datamodel_code_generator._graph import reach
from datamodel_code_generator._json_pointer import document_part, join_pointer
from datamodel_code_generator._message_text import install_command
from datamodel_code_generator._openapi_objects import OBJECT_MEMBERS as _OBJECT_MEMBERS
from datamodel_code_generator._openapi_paths import (
    OPERATION_METHODS,
    PATHS_PARAMETERS,
    effective_operation,
    effective_parameters,
    holds_path_item,
    name_selected,
    operation_responses,
    path_item_operations,
    path_key_row,
    path_selected,
    rooted_path,
)
from datamodel_code_generator._records import record
from datamodel_code_generator._runtime.model_codecs.parameters import parameter_key
from datamodel_code_generator._shared_types import DanglingRefWarning, Error, SchemaParseError
from datamodel_code_generator._source import YamlValue, is_swagger_2
from datamodel_code_generator._url_redaction import redact_reference
from datamodel_code_generator._user_keys import ClassScope, class_key
from datamodel_code_generator.deprecations import warn_deprecated
from datamodel_code_generator.enums import (
    InputFileType,
    OpenAPIAsDefinitions,
    OpenAPIScope,
    OpenAPIVersion,
    VersionMode,
    _openapi_scopes_or_default,
)
from datamodel_code_generator.parser import _rw_split, _schema_documents, _schema_refs, _union_tags
from datamodel_code_generator.parser._api_reference import pointer_fragment as _pointer_fragment
from datamodel_code_generator.parser._naming import composed_name
from datamodel_code_generator.parser._pipeline import warn_at_parse_caller
from datamodel_code_generator.parser._rw_split import update_field_refs_for_variant
from datamodel_code_generator.parser._schema_dispatch import Default, DispatchTable, Row, SchemaSite
from datamodel_code_generator.parser._schema_graph import keep_resolved_ref, validate_resolved_ref
from datamodel_code_generator.parser._schema_object import _has_map_key_keywords, _located_model_schema
from datamodel_code_generator.parser._schema_refs import read_ref_value as read_ref_value
from datamodel_code_generator.parser._schema_refs import ref_file_document as ref_file_document
from datamodel_code_generator.parser._usage_sides import Side, path_item_schema_roots, reached_sides
from datamodel_code_generator.parser.base import Result, get_special_path
from datamodel_code_generator.parser.jsonschema import (
    Discriminator,
    JsonSchemaObject,
    JsonSchemaParser,
    _all_of_applies,
    _all_of_beside_one_of_applies,
    _array_applies,
    _get_ref_data_type_site,
    _locate,
    _located,
    _named_path,
    _one_of_any_of_applies,
    _parse_all_of_site,
    _parse_combined_root,
    _parse_root_type_site,
    _ref_applies,
)
from datamodel_code_generator.parser.jsonschema import get_model_by_path as get_model_by_path
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.reference import (
    FIELD_ORIGIN_KEY,
    SCHEMA_LOCATION_KEY,
    FieldNameResolver,
    _source_path,
    snake_to_upper_camel,
)
from datamodel_code_generator.types import (
    DataType,
    _with_subtype_ref,
    _with_type_origin,
    build_union,
)
from datamodel_code_generator.types import EmptyDataType as EmptyDataType
from datamodel_code_generator.util import BaseModel, YamlStringKeywords

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
    from contextlib import AbstractContextManager
    from pathlib import Path
    from urllib.parse import ParseResult

    from pydantic import GetCoreSchemaHandler, ValidatorFunctionWrapHandler
    from pydantic_core import CoreSchema

    from datamodel_code_generator._format_types import PythonVersion
    from datamodel_code_generator._types import OpenAPIParserConfigDict
    from datamodel_code_generator.config import OpenAPIParserConfig
    from datamodel_code_generator.model import DataModel, DataModelFieldBase
    from datamodel_code_generator.parser._null_facts import NullMode
    from datamodel_code_generator.parser._usage_sides import Follow
    from datamodel_code_generator.parser.base import Source
    from datamodel_code_generator.parser.schema_version import OpenAPISchemaFeatures, SchemaKind
    from datamodel_code_generator.reference import SchemaLocation


RE_APPLICATION_JSON_PATTERN: Pattern[str] = re.compile(r"^application/.*json$")

OPERATION_NAMES: list[str] = list(OPERATION_METHODS)


class ParameterLocation(Enum):
    """Represent OpenAPI parameter locations."""

    query = "query"
    querystring = "querystring"
    header = "header"
    path = "path"
    cookie = "cookie"


BaseModelT = TypeVar("BaseModelT", bound=BaseModel)
_SchemaT = TypeVar("_SchemaT")


class ReferenceObject(BaseModel):
    """Represent an OpenAPI reference object ($ref)."""

    ref: str = Field(..., alias="$ref")

    @field_validator("ref", mode="wrap")
    @classmethod
    def _keep_resolved_ref(cls, value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
        """Keep the edge of a reference of a loaded document."""
        return validate_resolved_ref(value, handler)


def _reference_first(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    """Validate a mapping whose ``$ref`` is a string as a Reference Object, and any other value as the union does.

    The other members of a Reference Object are ignored (OpenAPI 3.0: they "SHALL be ignored"), whatever members of
    the object they set; a smart union picks the member that sets more fields, which pydantic 2.8 counts.
    """
    if isinstance(value, dict) and isinstance(value.get("$ref"), str):
        return ReferenceObject.model_validate(value)
    return handler(value)


_ObjectT = TypeVar("_ObjectT")
OrReference = Annotated[Union[ReferenceObject, _ObjectT], WrapValidator(_reference_first)]
"""An OpenAPI object or a Reference Object, the reference for a mapping whose ``$ref`` is a string."""


class ExampleObject(BaseModel):
    """Represent an OpenAPI example object."""

    summary: Optional[str] = None
    description: Optional[str] = None
    value: YamlValue = None
    externalValue: Optional[str] = None  # noqa: N815


class MediaObject(BaseModel):
    """Represent an OpenAPI media type object."""

    schema_: Optional[Union[ReferenceObject, JsonSchemaObject, bool]] = Field(None, alias="schema")
    itemSchema: Optional[Union[ReferenceObject, JsonSchemaObject, bool]] = None  # noqa: N815
    example: YamlValue = None
    examples: Optional[Union[str, OrReference[ExampleObject]]] = None

    @classmethod
    @override
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler, /) -> CoreSchema:
        """Validate media type objects so that each takes the location of the document object it is validated from."""
        return _located_model_schema(source, handler)

    @property
    def schema_location(self) -> SchemaLocation | None:
        """Return the location of the media type object in its document."""
        return self.__dict__.get(SCHEMA_LOCATION_KEY)


MediaSchema = JsonSchemaObject | ReferenceObject | bool
RawSchema = dict[str, YamlValue] | StrictBool


@record(slots=False)
class MediaSchemaSource:
    """Schema extracted from a parsed OpenAPI media type object.

    ``location`` locates a boolean schema, whose value cannot carry its location.
    """

    schema: MediaSchema
    from_item_schema: bool = False
    location: SchemaLocation | None = None


@record(slots=False)
class RawMediaSchemaSource:
    """Schema extracted from a raw OpenAPI media type object."""

    schema: RawSchema
    from_item_schema: bool = False


def _item_schema_array(items: RawSchema) -> dict[str, YamlValue]:
    """Return the array schema OpenAPI 3.2 ``itemSchema`` stands for: an array whose items are the item schema."""
    return {"type": "array", "items": items}


class RawMediaObject(BaseModel):
    """Raw OpenAPI media type object fields used by the parser."""

    schema_: RawSchema | None = Field(None, alias="schema")
    itemSchema: RawSchema | None = None  # noqa: N815


class ParameterObject(BaseModel):
    """Represent an OpenAPI parameter object."""

    name: Optional[str] = None
    in_: Optional[ParameterLocation] = Field(None, alias="in")
    description: Optional[str] = None
    required: bool = False
    deprecated: bool = False
    schema_: JsonSchemaObject | bool | None = Field(None, alias="schema")
    example: YamlValue = None
    examples: Optional[Union[str, OrReference[ExampleObject]]] = None
    content: dict[str, MediaObject] = Field(default_factory=dict)

    @classmethod
    @override
    def __get_pydantic_core_schema__(cls, source: type[BaseModel], handler: GetCoreSchemaHandler, /) -> CoreSchema:
        """Validate parameter objects so that each takes the location of the document object it is validated from."""
        return _located_model_schema(source, handler)

    @property
    def schema_location(self) -> SchemaLocation | None:
        """Return the location of the parameter object in its document."""
        return self.__dict__.get(SCHEMA_LOCATION_KEY)


class HeaderObject(BaseModel):
    """Represent an OpenAPI header object."""

    description: Optional[str] = None
    required: bool = False
    deprecated: bool = False
    schema_: JsonSchemaObject | bool | None = Field(None, alias="schema")
    example: YamlValue = None
    examples: Optional[Union[str, OrReference[ExampleObject]]] = None
    content: dict[str, MediaObject] = Field(default_factory=dict)


class RequestBodyObject(BaseModel):
    """Represent an OpenAPI request body object."""

    description: Optional[str] = None
    content: dict[str, MediaObject] = Field(default_factory=dict)
    required: bool = False


class ResponseObject(BaseModel):
    """Represent an OpenAPI response object."""

    description: Optional[str] = None
    headers: dict[str, ParameterObject] = Field(default_factory=dict)
    content: dict[Union[str, int], MediaObject] = Field(default_factory=dict)


class Operation(BaseModel):
    """Represent an OpenAPI operation object."""

    tags: list[str] = Field(default_factory=list)
    summary: Optional[str] = None
    description: Optional[str] = None
    operationId: Optional[str] = None  # noqa: N815
    parameters: list[OrReference[ParameterObject]] = Field(default_factory=list)
    requestBody: Optional[OrReference[RequestBodyObject]] = None  # noqa: N815
    responses: dict[Union[str, int], OrReference[ResponseObject]] = Field(default_factory=dict)
    deprecated: bool = False

    @field_validator("responses", mode="before")
    @classmethod
    def _without_extensions(cls, value: Any) -> Any:
        """Leave the extensions that hold no response out of the Responses Object (`operation_responses`)."""
        return operation_responses(value) if isinstance(value, dict) else value


class ComponentsObject(BaseModel):
    """Represent an OpenAPI components object."""

    schemas: dict[str, Union[ReferenceObject, JsonSchemaObject]] = Field(default_factory=dict)
    responses: dict[str, OrReference[ResponseObject]] = Field(default_factory=dict)
    examples: dict[str, OrReference[ExampleObject]] = Field(default_factory=dict)
    requestBodies: dict[str, OrReference[RequestBodyObject]] = Field(default_factory=dict)  # noqa: N815
    headers: dict[str, OrReference[HeaderObject]] = Field(default_factory=dict)


_MODEL_ROLES: dict[type[BaseModel], str] = {
    Operation: "operation",
    ParameterObject: "parameter",
    RequestBodyObject: "requestBody",
    ResponseObject: "response",
    MediaObject: "mediaType",
}
"""The role (``OBJECT_MEMBERS``) of the objects each OpenAPI object model validates whose members hold schemas."""
_ROLE_MODELS: dict[str, type[BaseModel]] = {
    **{role: model for model, role in _MODEL_ROLES.items()},
    "header": ParameterObject,
}
"""The model that validates an object of each such role; a response's headers validate as parameter objects."""
_DOCUMENT_MODELS: Final = (
    JsonSchemaObject,
    Discriminator,
    ReferenceObject,
    ExampleObject,
    MediaObject,
    RawMediaObject,
    ParameterObject,
    HeaderObject,
    RequestBodyObject,
    ResponseObject,
    Operation,
    ComponentsObject,
)
"""The models that validate the objects of an OpenAPI or a JSON Schema document."""
_VALUE_SHAPES: Final = ("scalar", "list", "map")


def _value_kinds(annotation: object) -> dict[str, set[str]]:
    """Return whether a field typed ``annotation`` admits a string, a number, both or neither, in each shape of value.

    The shapes are the value itself, the items of a list and the values of a map; None and a model admit neither. A
    type this reading does not know, such as ``Any``, may hold a number in any shape.
    """
    kinds: dict[str, set[str]] = {shape: set() for shape in _VALUE_SHAPES}

    def visit(member: object, shape: str) -> None:
        origin = get_origin(member)
        if origin in {Union, UnionType}:
            for argument in get_args(member):
                visit(argument, shape)
        elif origin is Annotated:
            visit(get_args(member)[0], shape)
        elif shape == "scalar" and origin in {list, dict}:
            visit(get_args(member)[-1], "list" if origin is list else "map")
        elif member is str or (
            isinstance(member, type)
            and issubclass(member, Enum)
            and all(isinstance(item.value, str) for item in member)
        ):
            kinds[shape].add("string")
        elif (
            member is type(None)
            or origin in {list, dict}
            or (isinstance(member, type) and issubclass(member, BaseModel))
        ):
            return
        else:
            kinds[shape].add("number")
            if shape == "scalar" and member not in {bool, int, float}:
                kinds["list"].add("number")
                kinds["map"].add("number")

    visit(annotation, "scalar")
    return kinds


@cache
def yaml_string_keywords() -> YamlStringKeywords:
    """Return the keywords whose values the document models read as strings: a scalar, a list's items, a map's values.

    A keyword is in a shape where a model types it as strings in that shape and none types it as admitting a number
    there, so ``examples`` (any value in a schema object) and a scalar ``required`` (a boolean in a parameter) are not.
    A run whose YAML 1.1 reading of numbers is refused reads them again as text there (``settle_yaml_numbers``).
    """
    strings: dict[str, set[str]] = {shape: set() for shape in _VALUE_SHAPES}
    numbers: dict[str, set[str]] = {shape: set() for shape in _VALUE_SHAPES}
    for model in _DOCUMENT_MODELS:
        for name, field in model.model_fields.items():
            for shape, kinds in _value_kinds(field.annotation).items():
                if "number" in kinds:
                    numbers[shape].add(field.alias or name)
                elif kinds:
                    strings[shape].add(field.alias or name)
    scalars, lists, maps = (frozenset(strings[shape] - numbers[shape]) for shape in _VALUE_SHAPES)
    return YamlStringKeywords(scalars=scalars, lists=lists, maps=maps)


def _held_members(role: str, model: type[BaseModel]) -> tuple[tuple[str, str, str], ...]:
    """Return the members of an object of ``role`` that ``model`` validates and that hold schemas or such objects.

    Each is its name, how it holds them (``OBJECT_MEMBERS``) and their role, in the order of the model's fields.
    """
    members = _OBJECT_MEMBERS[role]
    names = (field.alias or field_name for field_name, field in model.model_fields.items())
    return tuple(
        (name, *members[name]) for name in names if name in members and members[name][1] in {"schema", *_ROLE_MODELS}
    )


_HELD_MEMBERS: dict[str, tuple[tuple[str, str, str], ...]] = {
    role: _held_members(role, model) for role, model in _ROLE_MODELS.items()
}
"""The held members (``_held_members``) of an object of each role."""


def _held_schemas(
    raw: object, role: str, tokens: tuple[str, ...] = ()
) -> Iterator[tuple[dict[str, YamlValue], str, tuple[str, ...]]]:
    """Yield the holder, key and tokens below ``raw`` of each schema that ``raw``, an OpenAPI object of ``role``, holds.

    A reference object holds none, and a field set to null holds nothing, as the models read it.
    """
    if not isinstance(raw, dict) or "$ref" in raw:
        return
    for field, form, member in _HELD_MEMBERS.get(role, ()):
        if (value := raw.get(field)) is None:
            continue
        at = (*tokens, field)
        if member == "schema":
            yield raw, field, at
        elif form == "one":
            yield from _held_schemas(value, member, at)
        else:
            entries = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
            for key, entry in entries:
                yield from _held_schemas(entry, member, (*at, str(key)))


@record
class _DiscriminatorScan:
    """How a parser reads a document and its component schemas for their discriminators.

    ``canonical_keys`` (the api scope) keys the document by its canonical path (``ModelResolver.join_path``), requires
    each component name to be a string, names a component schema by its escaped pointer and locates an invalid one
    under the document key; otherwise the key is the current document with an empty fragment, a schema is named
    ``#/components/schemas/<name>`` as written and an invalid one is located under the current root path components.
    ``string_refs`` (the api scope) takes each string ``$ref`` of an ``allOf`` for a parent, the empty one too, instead
    of each truthy one. ``components_only`` (AsyncAPI) reads the component schemas as ``_iter_asyncapi_schemas`` does,
    where a value that is no object holds no schema, and reads no discriminator at the root.
    ``string_discriminators`` (AsyncAPI) reads a string ``discriminator``, the AsyncAPI Schema Object's form, as the
    Discriminator Object that names the same property, ``{"propertyName": <name>}``; OpenAPI requires the object. Only
    such a discriminator takes the component schemas whose ``allOf`` references it for its subtypes, as OpenAPI's does;
    an object one, which AsyncAPI does not define, keeps none.
    """

    canonical_keys: bool = False
    string_refs: bool = False
    components_only: bool = False
    string_discriminators: bool = False


def is_inline_object_body(obj: JsonSchemaObject) -> bool:
    """Return whether the legacy paths and webhooks dispatch types an object body inline that a definition models.

    Such a body admits objects by its type array, or by its map keywords without a type; a definition of the same
    schema gets a model, and so does the body with ``--openapi-as-definitions paths-bodies``. Bodies that are
    arrays, combinations, enums, or references get the definitions' model kind either way, and ``is_object`` bodies get
    a model either way, whose kind follows the definitions only with that value.
    """
    if obj.ref or obj.is_array or obj.is_object or obj.enum or any((obj.allOf, obj.oneOf, obj.anyOf)):
        return False
    if obj.type is not None:
        return isinstance(obj.type, list) and "object" in obj.type
    return any(keyword is not None for keyword in (obj.additionalProperties, obj.patternProperties, obj.propertyNames))


def _is_closed_pattern_map_body(obj: JsonSchemaObject) -> bool:
    """Return whether an object body is a map closed to the keys its ``patternProperties`` admit.

    0.86.0 typed such a body as an empty model that forbids every key, so the legacy paths and webhooks dispatch gives
    it the model its definition gets with or without ``--openapi-as-definitions paths-bodies``.
    """
    return not obj.properties and bool(obj.patternProperties) and obj.additionalProperties is False


def is_object_map_body(obj: JsonSchemaObject) -> bool:
    """Return whether an object body gets the root model of a map only with ``--openapi-as-definitions paths-bodies``.

    That is an ``is_object`` body without ``properties`` whose ``patternProperties`` or ``propertyNames`` make a map,
    other than one that ``_is_closed_pattern_map_body`` gives that model by default.
    """
    return obj.is_object and not obj.properties and _has_map_key_keywords(obj) and not _is_closed_pattern_map_body(obj)


def _parameter_identity(name: str, location: str) -> tuple[str, str]:
    """Return what identifies a parameter among those of an operation: its name and its location.

    A header's name is read without regard to case (``parameter_key``), so an operation's header overrides the path
    item's one that another case spells. Both walks of an operation's parameters identify a parameter by this pair.
    """
    return parameter_key(location, name)[1], location


def _missing_operation_id(path_name: str) -> Error:
    """Return the error for an operation at ``path_name`` without the operationId --use-operation-id-as-name needs."""
    return Error(
        "All operations must have an operationId when --use-operation-id-as-name is set. "
        f"The following path was missing an operationId: {path_name}"
    )


def _mapping(value: YamlValue, path: Sequence[str]) -> dict[str, Any]:
    """Return an object of a specification that its walk reads, at its declaration boundary without copying it.

    Any other value is a schema error at ``path``, the same in every scope.
    """
    if isinstance(value, dict):
        return value
    msg = "API_INVALID_OBJECT: expected an object"
    raise SchemaParseError(msg, path=list(path))


def _parameter_array(value: YamlValue, path: Sequence[str]) -> list[Any]:
    """Return the ``parameters`` of a path item, of ``paths`` or of an operation; any other value is an error."""
    if isinstance(value, list):
        return value
    msg = "API_INVALID_OBJECT: expected parameter array"
    raise SchemaParseError(msg, path=list(path))


_CONTENT_MEDIA_TYPE_OCTETS_VERSIONS: Final = frozenset({OpenAPIVersion.V30, OpenAPIVersion.V31, OpenAPIVersion.V32})

_INLINE_OBJECT_BODIES_HINT: Final = (
    "; request or response bodies of the paths or webhooks scope are typed inline, and "
    "--openapi-as-definitions paths-bodies gives them the models their schema definitions get"
)
_SWAGGER_2_HINT: Final = (
    ': the input is a Swagger 2.0 document ("swagger: 2.0"), and the OpenAPI reader reads OpenAPI 3 '
    '"components/schemas", not "definitions". Convert it to OpenAPI 3, or read its definitions as JSON Schema '
    "with --input-file-type jsonschema."
)


@cache
def _operation_name_resolver(target_python_version: PythonVersion) -> FieldNameResolver:
    """Return the resolver that names operation models by the rules of the target Python version."""
    return FieldNameResolver(target_python_version=target_python_version)


@snooper_to_methods()
class OpenAPIParser(JsonSchemaParser):
    """Parser for OpenAPI 2.0/3.0/3.1/3.2 and Swagger specifications."""

    SCHEMA_PATHS: ClassVar[list[str]] = ["#/components/schemas"]
    _input_file_type: ClassVar[InputFileType] = InputFileType.OpenAPI
    _non_dict_source_is_invalid: ClassVar[bool] = True
    _component_schemas_are_resources: ClassVar[bool] = True
    config: OpenAPIParserConfig

    _schema_kind: ClassVar[SchemaKind] = "openapi"

    @cached_property
    def schema_features(self) -> OpenAPISchemaFeatures:
        """Get schema features based on config or detected OpenAPI version."""
        # OpenAPI parses a single document context, so caching is intentional.
        # AsyncAPI overrides this with a live property because it swaps raw_obj while resolving refs.
        return cast("OpenAPISchemaFeatures", self._schema_features_for(self.raw_obj))

    @property
    @override
    def _content_media_type_is_octets(self) -> bool:
        """Whether the document's OpenAPI version reads a content media type without a content encoding as raw octets.

        OpenAPI 3.1 and later write a binary string so in place of 3.0's ``format: binary``, and 3.0 is read so too
        (its multipart members stay files); an AsyncAPI document reads its strings as JSON Schema does.
        """
        return self._read_dialect(self.raw_obj).version in _CONTENT_MEDIA_TYPE_OCTETS_VERSIONS

    @override
    def _features_at(self, at: JsonSchemaObject | SchemaLocation | None) -> OpenAPISchemaFeatures:
        """Return the OpenAPI schema features that read a schema object, or the document being parsed for None."""
        return cast("OpenAPISchemaFeatures", super()._features_at(at))

    @property
    @override
    def _ref_siblings_are_parts(self) -> bool:
        """Whether the document's OpenAPI or AsyncAPI version reads the keywords beside a ``$ref`` as parts."""
        return self.schema_features.ref_sibling_keywords

    @override
    def _definition_entry_prefixes(self) -> tuple[tuple[str, ...], ...]:
        """Return the definitions containers, and under --openapi-as-definitions ref-components the components too.

        A specification parses its components under ``#/components``, ``schemas``, which then name a container as
        ``#/components/schemas`` does where another document's components are parsed.
        """
        prefixes = super()._definition_entry_prefixes()
        if OpenAPIAsDefinitions.RefComponents not in self.config.openapi_as_definitions:
            return prefixes
        return (*prefixes, *((f"#/{first}", *rest) for _, (first, *rest) in self.schema_paths))

    _config_class_name: ClassVar[str] = "OpenAPIParserConfig"
    _supports_api_scope: ClassVar[bool] = False
    _api_scope_error: ClassVar[str] = "OpenAPIScope.Api requires ApiOpenAPIParser"
    _named_entry_maps: ClassVar[frozenset[str]] = JsonSchemaParser._named_entry_maps | {"headers"}  # ruff: ignore[private-member-access]
    _discriminator_scan: ClassVar[_DiscriminatorScan] = _DiscriminatorScan()

    def __init__(
        self,
        source: str | Path | list[Path] | ParseResult,
        *,
        config: OpenAPIParserConfig | None = None,
        **options: Unpack[OpenAPIParserConfigDict],
    ) -> None:
        """Initialize the OpenAPI parser with extensive configuration options."""
        if config is None and options.get("wrap_string_literal") is None:
            options["wrap_string_literal"] = False
        super().__init__(source=source, config=config, **options)
        self.open_api_scopes: list[OpenAPIScope] = _openapi_scopes_or_default(self.config.openapi_scopes)
        if OpenAPIScope.Api in self.open_api_scopes and not self._supports_api_scope:
            raise Error(self._api_scope_error)
        self.include_path_parameters: bool = self.config.include_path_parameters
        self.use_status_code_in_response_name: bool = self.config.use_status_code_in_response_name
        self.keep_first_character_of_path_keys: bool = self.config.keep_first_character_of_path_keys
        self.keep_content_parameter_refs: bool = self.config.keep_content_parameter_refs
        self.skip_path_extension_keys: bool = self.config.skip_path_extension_keys
        self.use_enum_field_as_literal_in_operations: bool = self.config.use_enum_field_as_literal_in_operations
        self.openapi_include_paths: list[str] | None = self.config.openapi_include_paths
        self.openapi_include_schemas: list[str] | None = self.config.openapi_include_schemas
        self.openapi_include_info_version: bool = self.config.openapi_include_info_version
        self.openapi_info_version: str | None = None
        self.inline_object_bodies = False
        self.swagger_2 = False
        for scope, patterns in (
            (OpenAPIScope.Paths, self.openapi_include_paths),
            (OpenAPIScope.Schemas, self.openapi_include_schemas),
        ):
            if patterns and scope not in self.open_api_scopes and OpenAPIScope.Api not in self.open_api_scopes:
                warn(
                    f"--openapi-include-{scope.value} has no effect without --openapi-scopes {scope.value} or api",
                    stacklevel=2,
                )
        self._discriminator_documents: set[str] = set()
        self._discriminator_schemas: dict[str, dict[str, Any]] = {}
        self._discriminator_subtypes: dict[str, list[str]] = defaultdict(list)
        self._string_discriminators: set[str] = set()
        self._parameter_models: list[tuple[DataModel, tuple[str, ...]]] = []
        self._specification_documents: set[str] = set()

    def get_ref_model(self, ref: str, role: str | None = None) -> dict[str, Any]:
        """Resolve a reference to its model definition.

        ``role`` is the OpenAPI object the reference's position expects, which a document it names at its root holds.
        The pointer is read by row ``legacy-split-pointer-tokens``.
        """
        value = read_ref_value(self, self._ref_path(ref), reading="legacy-split-pointer-tokens", role=role)
        return cast("dict[str, Any]", value)

    @contextmanager
    def openapi_self_context(self, specification: dict[str, Any]) -> Generator[None, None, None]:
        """Temporarily use OpenAPI 3.2 $self as the document root identifier."""
        if not isinstance(openapi_self := specification.get("$self"), str) or not self._features_at(None).openapi_self:
            yield
            return

        previous_root_id = self.root_id
        self.root_id = openapi_self
        try:
            yield
        finally:
            self.root_id = previous_root_id

    @override
    def _document_self_context(self, document: str, raw: dict[str, Any]) -> AbstractContextManager[None]:
        """Return the context in which an input specification names itself by its OpenAPI 3.2 `$self`.

        A document loaded through a reference answers to its `$self` only for references spelled with it, and keeps the
        location it was loaded from as the base of every other.
        """
        if document in self._specification_documents:
            return self.openapi_self_context(raw)
        if (
            "openapi" in raw
            and isinstance(openapi_self := raw.get("$self"), str)
            and self._features_at(None).openapi_self
        ):
            scope = self.model_resolver.current_document
            self.model_resolver.ids[scope].setdefault(openapi_self, f"{scope}#")
        return nullcontext()

    def _key_path(self, holder: object, path: list[str]) -> Callable[[object], list[str]]:
        """Return the function that locates the error for a key of ``holder`` at ``path``."""
        return lambda key: _named_path(self._member_location(holder, str(key)), [*path, str(key)])

    def _key_name(self, holder: object, key: object, path: list[str], kind: str) -> str:
        """Return ``key``, which names a ``kind`` in ``holder`` at ``path``; a key that is no string is an error."""
        return string_key(key, kind, self._key_path(holder, path))

    def _named_components(self, components: dict[Any, YamlValue], path: list[str]) -> dict[str, YamlValue]:
        """Return ``components`` once each of its keys names a component."""
        string_keys(components, "component name", self._key_path(components, path))
        return components

    def _selected_components(self, schemas: dict[str, YamlValue], path: list[str]) -> list[str]:
        """Return the keys of ``components/schemas`` parsed as roots: those ``--openapi-include-schemas`` selects.

        The option selects with each schema the schemas its ``discriminator.mapping`` names, resolved here as a
        reference to the schema resolves them (``_get_discriminator_union_type``); an ``allOf`` subtype the mapping
        does not name is not selected.
        """
        selected = [
            name for name in self._named_components(schemas, path) if name_selected(name, self.openapi_include_schemas)
        ]
        if self.openapi_include_schemas:
            for name in selected:
                mapping = _as_mapping(_as_mapping(_as_mapping(schemas[name]).get("discriminator")).get("mapping"))
                for ref in _union_tags.discriminator_mapping_refs(self, mapping).values():
                    self.resolve_ref(ref)
        return selected

    @property
    def models_not_found_hint(self) -> str:
        """Return what ends the "Models not found in the input data" message of this parse, or an empty text."""
        if self.swagger_2:
            return _SWAGGER_2_HINT
        return _INLINE_OBJECT_BODIES_HINT if self.inline_object_bodies else ""

    def _parse_specification(self, specification: dict[str, Any], path_parts: list[str]) -> None:
        self.swagger_2 |= is_swagger_2(specification)
        if self.openapi_include_info_version:
            self._update_openapi_info_version(specification)
        self._collect_discriminator_schemas()
        components = _mapping(specification.get("components", {}), [*path_parts, "#/components"])
        schemas = _mapping(components.get("schemas", {}), [*path_parts, "#/components", "schemas"])
        paths: dict[str, Any] = specification.get("paths", {})
        security: list[dict[str, list[str]]] | None = specification.get("security")
        # Warn if schemas is empty but paths exist and only Schemas scope is used
        if not schemas and self.open_api_scopes == _openapi_scopes_or_default(None) and paths:
            warn(
                "No schemas found in components/schemas. If your schemas are defined in "
                "external files referenced from paths, consider using --openapi-scopes paths",
                stacklevel=2,
            )
        if OpenAPIScope.Schemas in self.open_api_scopes:
            for obj_name in self._selected_components(schemas, [*path_parts, "#/components", "schemas"]):
                self._parse_raw_member(obj_name, schemas, obj_name, [*path_parts, "#/components", "schemas", obj_name])
        if OpenAPIScope.Paths in self.open_api_scopes:
            paths = _mapping(paths, [*path_parts, "#/paths"])
            global_parameters = self._paths_parameters(paths, [*path_parts, "#/paths", PATHS_PARAMETERS])
            self._process_path_items(paths, path_parts, "paths", global_parameters, security)

        if OpenAPIScope.Webhooks in self.open_api_scopes:
            webhooks = _mapping(specification.get("webhooks", {}), [*path_parts, "#/webhooks"])
            self._process_path_items(
                webhooks,
                path_parts,
                "webhooks",
                [],
                security,
                strip_leading_slash=False,
                apply_path_filter=False,
            )

        if OpenAPIScope.RequestBodies in self.open_api_scopes:
            bodies_path = [*path_parts, "#/components", "requestBodies"]
            request_bodies = _mapping(components.get("requestBodies", {}), bodies_path)
            for body_name, raw_body_ in request_bodies.items():
                raw_body = _mapping(raw_body_, [*bodies_path, str(body_name)])
                resolved_body = self.get_ref_model(raw_body["$ref"], "requestBody") if "$ref" in raw_body else raw_body
                content = resolved_body.get("content", {})
                for media_type, media_obj in content.items():
                    media_schema = self._get_raw_media_schema(media_obj)
                    if media_schema is None:
                        continue
                    name = self._key_name(
                        request_bodies, body_name, [*path_parts, "#/components", "requestBodies"], "component name"
                    )
                    media_path = [
                        *path_parts,
                        "#/components",
                        "requestBodies",
                        name,
                        "content",
                        media_type,
                    ]
                    schema_path = self._media_schema_path(
                        media_path if media_schema.from_item_schema else [*media_path, "schema"],
                        from_item_schema=media_schema.from_item_schema,
                    )
                    if media_schema.from_item_schema:
                        self.parse_raw_obj(name, media_schema.schema, schema_path)
                    else:
                        self._parse_raw_member(name, media_obj, "schema", schema_path)

    def _paths_parameters(self, paths: dict[str, Any], path: list[str]) -> list[dict[str, Any]]:
        """Return the parameters of every path at ``path``, each reference resolved, the objects of the list only.

        An object under the key is a path item, which the paths scope's walk reads (row
        ``legacy-object-extension-paths``), so it declares no parameter.
        """
        declared = paths.get(PATHS_PARAMETERS, [])
        if holds_path_item(PATHS_PARAMETERS, declared, "legacy-object-extension-paths"):
            return []
        return [
            self.get_ref_model(p["$ref"], "parameter") if "$ref" in p else p
            for p in _parameter_array(declared, path)
            if isinstance(p, dict)
        ]

    def _insert_info_version_constant(self, body: str, info_version: str) -> str:  # noqa: PLR6301
        constant = f"OPENAPI_INFO_VERSION = {stable_repr(info_version)}"
        if not body:
            return constant

        lines = body.splitlines()
        insert_line = 0
        while insert_line < len(lines):
            stripped = lines[insert_line].strip()
            if not stripped:
                insert_line += 1
                continue
            if not stripped.startswith(("import ", "from ")):
                break

            paren_balance = stripped.count("(") - stripped.count(")")
            insert_line += 1
            while paren_balance > 0 and insert_line < len(lines):
                stripped = lines[insert_line].strip()
                paren_balance += stripped.count("(") - stripped.count(")")
                insert_line += 1

        prefix = lines[:insert_line]
        while prefix and not prefix[-1].strip():
            prefix.pop()
        return "\n".join([*prefix, "", constant, "", "", *lines[insert_line:]])

    def _update_openapi_info_version(self, specification: dict[str, Any]) -> None:
        info = specification.get("info")
        if isinstance(info, dict) and info.get("version") is not None:
            self.openapi_info_version = str(info["version"])
            return

        warn(
            "--openapi-include-info-version was specified, but info.version was not found",
            stacklevel=2,
        )

    def parse(self, *args: Any, **kwargs: Any) -> str | dict[tuple[str, ...], Result]:
        """Parse OpenAPI schema and optionally emit the info.version constant."""
        result = super().parse(*args, **kwargs)
        if not self.openapi_include_info_version or self.openapi_info_version is None:
            return result

        if isinstance(result, str):
            return self._insert_info_version_constant(result, self.openapi_info_version)

        root_init = ("__init__.py",)
        root_result = result.get(root_init)
        if root_result is None:
            result[root_init] = Result(body=self._insert_info_version_constant("", self.openapi_info_version))
        else:
            root_result.body = self._insert_info_version_constant(root_result.body, self.openapi_info_version)
        return result

    @cached_property
    @override
    def _null_mode(self) -> NullMode:
        """The null mode of JSON Schema, reading ``nullable`` beside a scalar type as a type list holding null."""
        return replace(super()._null_mode, nullable_as_type_list=True)

    def _get_data_type(self, obj: JsonSchemaObject, *, localize_constraints: bool) -> DataType:
        """Get data type from JSON schema object, warning on ``nullable`` where the OpenAPI version deprecates it.

        OpenAPI 3.0 writes ``nullable: true``; 3.1 and later write ``type: [..., "null"]`` and still read ``nullable``,
        with a warning in Strict mode (``nullable_keyword`` of its schema features).
        """
        if (
            obj.nullable
            and not self._features_at(obj).nullable_keyword
            and (self.config.schema_version_mode == VersionMode.Strict)
        ):
            warn_deprecated("schema.openapi-nullable")
        return super()._get_data_type(obj, localize_constraints=localize_constraints)

    def _normalize_discriminator(self, discriminator: dict[str, Any]) -> dict[str, Any]:
        """Return a copy of the discriminator dict with its mapping values as the references they name.

        Each is the reference the union is read from (``_get_discriminator_union_type``), with the location the parser
        resolves it to from the document that declares the mapping (``_located_mapping``).
        """
        result = discriminator.copy()
        if mapping := discriminator.get("mapping"):
            result["mapping"] = self._located_mapping(mapping, text="reference")
        return result

    @override
    def _discriminator_mapping_ref(self, name: str, value: str, mapping: SchemaLocation | None) -> str:
        """Return a discriminator mapping value as a reference, with the edge of the mapping located at ``mapping``."""
        normalized = discriminator_mapping_ref(value)
        return _schema_refs.derived_ref(self, normalized, mapping, name, normalized)

    def _get_discriminator_subtype_data_type(self, ref: str) -> DataType:
        """Resolve one subtype without recursively expanding its discriminator, recording the `$ref` it stands for."""
        self.resolve_ref(ref)
        return _with_subtype_ref(super().get_ref_data_type(ref), ref)

    def _discriminator_union_refs(self, ref: str) -> tuple[list[str], bool]:
        """Return the references of the union the discriminator schema at the key ``ref`` stands for, and their source.

        The allOf subtypes linked to it come first; without them, the references its ``mapping`` names (the flag is
        then True). Beside the subtypes, ``--use-mapped-variants-beside-subtypes`` adds the mapping targets that are no
        subtype, in mapping order, as the paths they resolve to; without it row ``legacy-subtypes-hide-mapping`` leaves
        them out. A key that holds no discriminator has its allOf subtypes, or none. The union of
        ``_get_discriminator_union_type`` and the usage-side walk of ``--open-enums responses`` both read them here.
        """
        subtypes = (
            self._discriminator_subtypes.get(ref, [])
            if not self._discriminator_scan.string_discriminators or ref in self._string_discriminators
            else []
        )
        if not (mapping := self._discriminator_schemas.get(ref, {}).get("mapping")):
            return subtypes, False
        if not subtypes:
            return [*_union_tags.discriminator_mapping_refs(self, mapping).values()], True
        members = (
            "mapped-beside-subtypes"
            if self.config.use_mapped_variants_beside_subtypes
            else "legacy-subtypes-hide-mapping"
        )
        if members == "legacy-subtypes-hide-mapping":
            return subtypes, False
        known = set(subtypes)
        mapped = {
            path: keep_resolved_ref(value, path)
            for value in _union_tags.discriminator_mapping_refs(self, mapping).values()
            if (path := self._ref_path(value)) not in known
        }
        return [*subtypes, *mapped.values()], False

    @contextmanager
    def _other_document_context(self) -> Generator[None]:
        """Resolve a reference to a schema of another document from the root of the parse, as a subtype is."""
        with (
            _schema_documents.base_path_context(self, self.base_path),
            self.model_resolver.base_url_context(None),
            self.root_id_context({}),
        ):
            yield

    def _load_mapped_variant_documents(self, ref: str) -> None:
        """Load the other documents the mapping of the discriminator base at the key ``ref`` names, before its union.

        Under ``--use-mapped-variants-beside-subtypes`` a mapping target that is no subtype joins the union, and
        loading its document can link another allOf subtype of the base (``_link_discriminator_subtypes``). Loading
        them first makes every union of the base read the same final members (``_discriminator_union_refs``).
        """
        if not self.config.use_mapped_variants_beside_subtypes or not (
            mapping := self._discriminator_schemas.get(ref, {}).get("mapping")
        ):
            return
        current_document = self.model_resolver.current_document
        for value in _union_tags.discriminator_mapping_refs(self, mapping).values():
            if document_part(path := self._ref_path(value)) != current_document:
                with self._other_document_context():
                    self.resolve_ref(keep_resolved_ref(value, path))

    def _get_discriminator_union_type(self, ref: str) -> DataType | None:
        """Create a union type for discriminator subtypes if available.

        First tries to use allOf subtypes. If none found, falls back to using
        the discriminator mapping to create the union type. This handles cases
        where schemas don't use allOf inheritance but have explicit discriminator mappings.
        """
        current_document = self.model_resolver.current_document
        self._load_mapped_variant_documents(ref)
        subtypes, mapped = self._discriminator_union_refs(ref)
        if mapped:
            if subtypes and document_part(ref) == current_document:
                return build_union(self.data_type, [self._get_discriminator_subtype_data_type(v) for v in subtypes])
            subtypes = [keep_resolved_ref(v, self._ref_path(v)) for v in subtypes]
        if not subtypes:
            return None
        data_types: list[DataType] = []
        for subtype in subtypes:
            document, _, fragment = subtype.partition("#")
            if document != current_document:
                with self._other_document_context():
                    data_types.append(self._get_discriminator_subtype_data_type(subtype))
            else:
                data_types.append(self._get_discriminator_subtype_data_type(keep_resolved_ref(subtype, f"#{fragment}")))
        return build_union(self.data_type, data_types)

    def get_ref_data_type(self, ref: str) -> DataType:
        """Get data type for a reference, handling discriminator polymorphism."""
        if self._discriminator_schemas and (resolved_ref := self._ref_path(ref)) in self._discriminator_schemas:
            return self._get_discriminator_union_type(resolved_ref) or super().get_ref_data_type(ref)
        document_count = len(self._discriminator_documents)
        data_type = super().get_ref_data_type(ref)
        if (
            len(self._discriminator_documents) != document_count
            and self._discriminator_schemas
            and (resolved_ref := self._ref_path(ref)) in self._discriminator_schemas
        ):
            return self._get_discriminator_union_type(resolved_ref) or data_type
        return data_type

    def parse_object_fields(
        self,
        obj: JsonSchemaObject,
        path: list[str],
        module_name: Optional[str] = None,
        class_name: Optional[str] = None,
        *,
        output_names: tuple[str, ...] = (),
    ) -> list[DataModelFieldBase]:
        """Parse object fields, adding discriminator info for allOf polymorphism."""
        fields = super().parse_object_fields(obj, path, module_name, class_name=class_name, output_names=output_names)
        properties = obj.properties or {}

        result_fields: list[DataModelFieldBase] = []
        for field_obj in fields:
            field = properties.get(field_obj.original_name)

            if (
                isinstance(field, JsonSchemaObject)
                and field.ref
                and self._discriminator_schemas
                and (discriminator := self._discriminator_schemas.get(resolved_ref := self._ref_path(field.ref)))
            ):
                new_field_type = self._get_discriminator_union_type(resolved_ref)
                if new_field_type is None:
                    result_fields.append(field_obj)
                    continue
                normalized_discriminator = self._normalize_discriminator(discriminator)
                origin = field_obj.__dict__.get(FIELD_ORIGIN_KEY)
                field_obj = self.data_model_field_type(**{  # noqa: PLW2901
                    **field_obj.__dict__,
                    "data_type": _with_type_origin(new_field_type, field.schema_location),
                    "extras": {**field_obj.extras, "discriminator": normalized_discriminator},
                })
                field_obj.__dict__[FIELD_ORIGIN_KEY] = origin
            result_fields.append(field_obj)

        return result_fields

    def resolve_object(
        self, obj: ReferenceObject | BaseModelT, object_type: type[BaseModelT], role: str | None = None
    ) -> BaseModelT:
        """Resolve a reference object to its actual type or return the object as-is.

        ``role`` is the OpenAPI object the reference's position expects (``get_ref_model``).
        """
        if isinstance(obj, ReferenceObject):
            return self._validated_target(self.get_ref_model(obj.ref, role), object_type)
        return obj

    def _validated_target(self, raw: object, object_type: type[BaseModelT]) -> BaseModelT:
        """Return the ``object_type`` a value of a loaded document validates to, validated once and shared."""
        return _schema_refs.shared_object(
            self, raw, object_type, partial(self._validated_object, raw, object_type, [], self._raw_location(raw))
        )

    def _validated_object(
        self, raw: object, object_type: type[BaseModelT], path: list[str], location: SchemaLocation | None
    ) -> BaseModelT:
        """Validate ``raw``, an OpenAPI object at ``location`` (``path`` when unknown), as ``object_type``.

        One that does not validate is an error at the first schema in it that is no schema object, with the message of
        such a schema in ``components/schemas``, or else at the object itself. Under --schema-version-mode strict, the
        schemas it holds are checked first (``_check_loaded_schema_versions``).
        """
        if self.config.schema_version_mode == VersionMode.Strict:
            for holder, key, tokens in _held_schemas(raw, _MODEL_ROLES.get(object_type, "")):
                self._check_loaded_schema_versions(holder[key], [*path, *tokens])
        try:
            return object_type.model_validate(raw, context=self._schema_validation_context)
        except ValidationError as error:
            for holder, key, tokens in _held_schemas(raw, _MODEL_ROLES.get(object_type, "")):
                self._validate_member(holder[key], [*path, *tokens], self._member_location(holder, key))
            message = f"{type(error).__name__}: {error}"
            raise SchemaParseError(message, _named_path(location, path), error) from error

    def _parse_schema_or_ref(
        self,
        name: str,
        schema: MediaSchema,
        path: list[str],
        *,
        location: SchemaLocation | None = None,
    ) -> DataType:
        """Parse a schema object or resolve a reference to get DataType; ``location`` locates a boolean schema."""
        if isinstance(schema, (bool, JsonSchemaObject)):
            return self.parse_schema(name, self._schema_value(schema=schema, path=path, location=location), path)
        self.resolve_ref(schema.ref)
        return self.get_ref_data_type(schema.ref)

    def _schema_value(
        self, *, schema: JsonSchemaObject | bool, path: list[str], location: SchemaLocation | None
    ) -> JsonSchemaObject:
        """Return a schema an OpenAPI object holds as a schema object; a boolean schema is located at ``location``."""
        if isinstance(schema, bool):
            return _locate(self._validate_schema_object(schema, path), location)
        return schema

    @classmethod
    def _array_schema_from_media_item_schema(cls, item_schema: MediaSchema) -> JsonSchemaObject:
        """Represent OpenAPI 3.2 itemSchema as an array schema."""
        if isinstance(item_schema, bool):
            raw_item_schema: RawSchema = item_schema
        else:
            raw_item_schema = cast("dict[str, YamlValue]", item_schema.model_dump(by_alias=True, exclude_none=True))
        return JsonSchemaObject.model_validate(_item_schema_array(raw_item_schema))

    def _pick_media_schema(
        self, schema: _SchemaT | None, item_schema: _SchemaT | None, location: SchemaLocation | None
    ) -> tuple[_SchemaT, bool] | None:
        """Return the schema of a media type object, and whether it is its ``itemSchema``, from the two keys' values.

        The schema is ``schema``, else the ``itemSchema`` of OpenAPI 3.2, as the version of the document at
        ``location``, the media type object's, reads it (``_features_at``). A key set to null holds nothing, as the
        models read it, so the ``itemSchema`` beside ``schema: null`` is read. A media type object with neither has
        none.
        """
        if schema is not None:
            return schema, False
        if item_schema is not None and self._features_at(location).media_item_schema:
            return item_schema, True
        return None

    def _declared(self, value: object) -> SchemaLocation:
        """Return the location L0 recorded for a JSON object of a loaded document; a value below it is ``.child()``."""
        return cast("SchemaLocation", self._raw_location(value))

    def _reference_use(self, raw: YamlValue, path: list[str]) -> tuple[str | None, JsonSchemaObject | None]:
        """Return the reference ``raw`` is used as, if any, and ``raw`` validated when a reference has siblings.

        A reference is used as the model it names unless a sibling keyword constrains it.
        """
        if not isinstance(raw, dict) or not isinstance(ref := raw.get("$ref"), str):
            return None, None
        validated = self._validate_schema_object(raw, path) if len(raw) > 1 else None
        return (None if validated and validated.has_ref_with_schema_keywords else ref), validated

    def _get_media_schema(self, media_obj: MediaObject) -> MediaSchemaSource | None:
        """Return the schema represented by an OpenAPI media type object.

        The array that represents an ``itemSchema`` stands for the media type object that holds it.
        """
        location = media_obj.schema_location
        if (picked := self._pick_media_schema(media_obj.schema_, media_obj.itemSchema, location)) is None:
            return None
        schema, from_item_schema = picked
        if from_item_schema:
            return MediaSchemaSource(
                _locate(self._array_schema_from_media_item_schema(schema), location), from_item_schema=True
            )
        return MediaSchemaSource(schema, location=location and location.child("schema"))

    def _get_raw_media_schema(self, media_obj: object) -> RawMediaSchemaSource | None:
        try:
            RawMediaObject.model_validate(media_obj)
        except ValidationError:  # pragma: no cover - not proven unreachable: a media object refused earlier
            return None

        raw_media_obj = cast("dict[str, RawSchema | None]", media_obj)
        location = self._raw_location(media_obj)
        if (
            picked := self._pick_media_schema(raw_media_obj.get("schema"), raw_media_obj.get("itemSchema"), location)
        ) is None:
            return None
        schema, from_item_schema = picked
        if from_item_schema:
            return RawMediaSchemaSource(_located(_item_schema_array(schema), location), from_item_schema=True)
        return RawMediaSchemaSource(schema)

    def _media_schema_path(self, path: list[str], *, from_item_schema: bool) -> list[str]:  # noqa: PLR6301
        if from_item_schema:
            return get_special_path("itemSchema", path)
        return path

    def _normalize_path(self, path: str) -> str:  # noqa: PLR6301
        """Normalize path for consistent matching.

        Note: This is an instance method (not static) due to the snooper_to_methods
        class decorator which does not preserve staticmethod descriptors.
        """
        return rooted_path(path)

    def _matches_path_pattern(self, path: str) -> bool:
        """Check if path matches any of the include patterns."""
        return path_selected(path, self.openapi_include_paths, self._normalize_path)

    def _process_path_items(
        self,
        items: dict[str, dict[str, Any]],
        base_path: list[str],
        scope_name: str,
        global_parameters: list[dict[str, Any]],
        security: list[dict[str, list[str]]] | None,
        *,
        strip_leading_slash: bool = True,
        apply_path_filter: bool = True,
    ) -> None:
        """Process path or webhook items with operations.

        A webhook name loses only a leading slash; a paths key loses its first character whatever it is (row
        ``legacy-first-character-of-path-key``: ``pets`` names ``Ets...``), or only a leading slash under
        ``--keep-first-character-of-path-keys``. A key of ``paths`` that holds no path item is skipped; an ``x-`` key
        that holds an object is read as a path (row ``legacy-object-extension-paths``) unless
        ``--skip-path-extension-keys`` skips it, as the api scope does.
        """
        scope_path = [*base_path, f"#/{scope_name}"]
        kind = "path" if scope_name == "paths" else "webhook name"
        for item_name, methods_ in items.items():
            self._key_name(items, item_name, scope_path, kind)
            if scope_name == "paths" and not holds_path_item(
                item_name, methods_, path_key_row(skip_extension_keys=self.skip_path_extension_keys)
            ):
                continue
            if apply_path_filter and not self._matches_path_pattern(item_name):
                continue
            item_path = [*scope_path, item_name]
            item_ref = _mapping(methods_, item_path).get("$ref")
            if item_ref:
                methods = self.get_ref_model(item_ref, "pathItem")
                # Extract base path from reference for external file resolution
                resolved_ref = self._ref_path(item_ref)
                ref_file = document_part(resolved_ref)
                ref_base_path = _schema_refs.schema_document_directory(self, ref_file) if ref_file else None
            else:
                methods = methods_
                ref_base_path = None

            item_parameters = global_parameters.copy()
            if "parameters" in methods:
                item_parameters.extend(_parameter_array(methods["parameters"], [*item_path, "parameters"]))

            relative_name = (
                item_name[1:]
                if strip_leading_slash and not self.keep_first_character_of_path_keys
                else item_name.removeprefix("/")
            )
            path = [*scope_path, relative_name] if relative_name else get_special_path("root", scope_path)

            base_path_context = (
                _schema_documents.base_path_context(self, ref_base_path) if ref_base_path else nullcontext()
            )
            with base_path_context:
                for operation_name, raw_operation_ in methods.items():
                    if operation_name not in OPERATION_NAMES:
                        continue
                    raw_operation = _mapping(raw_operation_, [*item_path, operation_name])
                    parameters = None
                    if item_parameters:
                        parameters = (
                            effective_parameters(raw_operation["parameters"], item_parameters, self._declared_identity)
                            if "parameters" in raw_operation
                            else item_parameters.copy()
                        )
                    operation = effective_operation(raw_operation, parameters, security)
                    self.parse_operation(operation, [*path, operation_name], location=self._raw_location(raw_operation))

    def _declared_identity(self, parameter: Any) -> tuple[str, str] | None:
        """Return what identifies a parameter among its operation's (`_parameter_identity`), or None without it."""
        return None if (declared := self._parameter_key(parameter)) is None else _parameter_identity(*declared)

    def _parameter_key(self, parameter: Any) -> tuple[str, str] | None:
        """Return the name and location a parameter declares, its reference resolved, or None without both."""
        if not isinstance(parameter, dict):
            return None
        if isinstance(ref := parameter.get("$ref"), str):
            parameter = self.get_ref_model(ref, "parameter")
        if not isinstance(name := parameter.get("name"), str) or not isinstance(location := parameter.get("in"), str):
            return None
        return name, location

    def parse_schema(
        self,
        name: str,
        obj: JsonSchemaObject,
        path: list[str],
    ) -> DataType:
        """Parse a JSON schema object into a data type (``_OPENAPI_OPERATION_TABLE``)."""
        site = SchemaSite(name, self._site_schema(obj), path)
        choice = self._OPENAPI_OPERATION_TABLE.choose(self, site)
        data_type = choice.build(self, choice.site)
        self.parse_ref(site.obj, path)
        return data_type

    def _parse_unmodeled_operation_schema(self, site: SchemaSite[JsonSchemaObject]) -> DataType:
        self.inline_object_bodies |= is_inline_object_body(site.obj)
        return self.get_data_type(site.obj)

    def _build_operation_array(self, site: SchemaSite[JsonSchemaObject]) -> DataType:
        return self.parse_array(site.name, site.obj, [*site.path, site.name])

    def _operation_all_of_beside_one_of_applies(self, site: SchemaSite[JsonSchemaObject]) -> bool:
        """Return whether a body is the union of the anyOf or oneOf beside its allOf, as a definition of it is.

        Not under ``legacy-operation-all-of-before-union``, where the allOf row parses it and the union is dropped.
        """
        return "legacy-operation-all-of-before-union" not in self._legacy_intersection and (
            _all_of_beside_one_of_applies(self, site)
        )

    def _operation_object_applies(self, site: SchemaSite[JsonSchemaObject]) -> bool:  # noqa: PLR6301
        return site.obj.is_object

    def _build_operation_object(self, site: SchemaSite[JsonSchemaObject]) -> DataType:
        """Parse an object body as 0.86.0 did, or as its definition is parsed under ``paths-bodies``.

        A body that ``_is_closed_pattern_map_body`` gets the definition's model by default.
        """
        if (
            OpenAPIAsDefinitions.PathsBodies in self.config.openapi_as_definitions
            or _is_closed_pattern_map_body(site.obj)
        ) and (data_type := self._parse_object_kind_schema(site.name, site.obj, site.path)) is not None:
            return data_type
        return self.parse_object(site.name, site.obj, site.path)

    def _operation_inline_object_body_applies(self, site: SchemaSite[JsonSchemaObject]) -> bool:
        return (
            is_inline_object_body(site.obj) and OpenAPIAsDefinitions.PathsBodies in self.config.openapi_as_definitions
        )

    def _build_operation_inline_object_body(self, site: SchemaSite[JsonSchemaObject]) -> DataType:
        return self._parse_object_kind_schema(site.name, site.obj, site.path) or self.parse_root_type(
            site.name, site.obj, site.path
        )

    def _operation_enum_applies(self, site: SchemaSite[JsonSchemaObject]) -> bool:
        return self._reads_enum_class(site.obj)

    def _operation_literal_enum_applies(self, site: SchemaSite[JsonSchemaObject]) -> bool:
        """Return whether a body or response enum is a root model of a Literal, as a definition's enum would be.

        Only under ``--use-enum-field-as-literal-in-operations``, which reads ``x-enum-field-as-literal``,
        ``--enum-field-as-literal-map`` and ``--enum-field-as-literal`` as ``_definition_enum_applies`` does.
        """
        return (
            self.use_enum_field_as_literal_in_operations
            and self._reads_enum(site.obj)
            and self._enum_site_form(site.obj, site.name) == "literal"
        )

    def _build_operation_enum(self, site: SchemaSite[JsonSchemaObject]) -> DataType:
        """Parse a body or response enum into an Enum class, as a definition's under the option, else as in 0.90.0."""
        if self.use_enum_field_as_literal_in_operations:
            return self._parse_enum_class(site.name, self._definition_enum(site.obj), site.path)
        return self.parse_enum(site.name, self._definition_enum(site.obj), site.path)

    _OPENAPI_OPERATION_TABLE: ClassVar[DispatchTable[OpenAPIParser, JsonSchemaObject, DataType]] = DispatchTable(
        (
            Row("array", _array_applies, _build_operation_array),
            Row("all-of-beside-one-of", _operation_all_of_beside_one_of_applies, _parse_combined_root),
            Row("all-of", _all_of_applies, _parse_all_of_site),
            Row("one-of-any-of", _one_of_any_of_applies, _parse_combined_root),
            Row("object", _operation_object_applies, _build_operation_object),
            Row("inline-object-body", _operation_inline_object_body_applies, _build_operation_inline_object_body),
            Row("literal-enum", _operation_literal_enum_applies, _parse_root_type_site),
            Row("enum", _operation_enum_applies, _build_operation_enum),
            Row("ref", _ref_applies, _get_ref_data_type_site),
        ),
        Default("data-type", _parse_unmodeled_operation_schema),
    )

    def _parse_media_schema(self, name: str, media_obj: MediaObject, path: list[str]) -> DataType | None:
        """Parse the schema of a media type object at ``path`` into a data type, none for one without a schema.

        The array that stands for an ``itemSchema`` is parsed at the special path of ``path``.
        """
        if (media_schema := self._get_media_schema(media_obj)) is None:
            return None
        return self._parse_schema_or_ref(
            name,
            media_schema.schema,
            self._media_schema_path(path, from_item_schema=media_schema.from_item_schema),
            location=media_schema.location,
        )

    def parse_request_body(
        self,
        name: str,
        request_body: RequestBodyObject,
        path: list[str],
    ) -> dict[str, DataType]:
        """Parse request body content into data types by media type."""
        data_types: dict[str, DataType] = {}
        for media_type, media_obj in request_body.content.items():
            if (data_type := self._parse_media_schema(name, media_obj, [*path, media_type])) is not None:
                data_types[media_type] = data_type
        return data_types

    def parse_responses(
        self,
        name: str,
        responses: dict[str | int, ReferenceObject | ResponseObject],
        path: list[str],
    ) -> dict[str | int, dict[str, DataType]]:
        """Parse response objects into data types by status code and content type."""
        data_types: defaultdict[str | int, dict[str, DataType]] = defaultdict(dict)
        for status_code, detail in responses.items():
            response_name = (
                composed_name(name, "status", word=str(status_code)) if self.use_status_code_in_response_name else name
            )

            if isinstance(detail, ReferenceObject):
                if not detail.ref:  # pragma: no cover - not proven unreachable: a response reference with an empty $ref
                    continue
                ref_model = self.get_ref_model(detail.ref, "response")
                content = {k: self._validated_target(v, MediaObject) for k, v in ref_model.get("content", {}).items()}
            else:
                content = detail.content

            if self.allow_responses_without_content and not content:
                data_types[status_code]["application/json"] = DataType(type="None")

            for content_type, obj in content.items():
                response_path: list[str] = [*path, str(status_code), str(content_type)]
                if (data_type := self._parse_media_schema(response_name, obj, response_path)) is not None:
                    data_types[status_code][content_type] = data_type  # ty: ignore[invalid-assignment]

        return data_types

    @classmethod
    def parse_tags(
        cls,
        name: str,  # noqa: ARG003
        tags: list[str],
        path: list[str],  # noqa: ARG003
    ) -> list[str]:
        """Parse operation tags."""
        return tags

    def _get_model_name(self, path_name: str, method: str, suffix: str) -> str:
        target = self.target_python_version
        normalized = _operation_name_resolver(target).get_valid_name(path_name, ignore_snake_case_field=True)
        camel_path_name = snake_to_upper_camel(normalized, target_python_version=target)
        return f"{camel_path_name}{method.capitalize()}{suffix}"

    def _content_parameter_schema(self, source: MediaSchemaSource, path: list[str]) -> JsonSchemaObject:
        """Return the schema a parameter reads from the media schema of its content, at ``path``.

        Row ``legacy-content-parameter-copy``: a media schema that is a Reference Object reads as a copy of the schema
        it names, which gets a model of its own or, for a scalar, the inline type, default and description of the
        target; under --keep-content-parameter-refs it stays the ``$ref``, as a parameter's own schema does.
        """
        schema = source.schema
        if isinstance(schema, bool):
            return self._site_schema(self._schema_value(schema=schema, path=path, location=source.location))
        if isinstance(schema, ReferenceObject) and self.keep_content_parameter_refs:
            return _locate(JsonSchemaObject.model_validate({"$ref": schema.ref}), source.location)
        return self._site_schema(self.resolve_object(schema, JsonSchemaObject))

    def parse_all_parameters(  # noqa: PLR0912, PLR0914, PLR0915
        self,
        name: str,
        parameters: list[ReferenceObject | ParameterObject],
        path: list[str],
        *,
        location: SchemaLocation | None = None,
    ) -> DataType | None:
        """Parse all operation parameters into a data model located at the operation object.

        A parameter whose content lists several media types is the union of their types, without the schema's
        constraints. Under ``--read-only-write-only-model-type request-response`` the model names the Request variants
        of the models its parameters use, as a request sends them.
        """
        fields: list[DataModelFieldBase] = []
        field_schemas: list[tuple[JsonSchemaObject, list[str]]] = []
        exclude_field_names: set[str] = set()
        seen_parameter_names: set[str] = set()
        reference = self.model_resolver.add(path, name, class_name=True, unique=True)
        output_names = self.model_resolver.output_names(reference.path)
        for parameter_ in parameters:
            parameter = self.resolve_object(parameter_, ParameterObject, "parameter")
            match parameter.in_:
                case ParameterLocation.querystring if self._features_at(None).querystring_parameter:
                    parameter_name = parameter.name or "querystring"
                case ParameterLocation.query | ParameterLocation.path:
                    if not (parameter_name := parameter.name):
                        continue
                case _:
                    continue

            if parameter.in_ == ParameterLocation.path and not self.include_path_parameters:
                continue

            if parameter_name in seen_parameter_names:
                msg = f"Parameter name '{parameter_name}' is used more than once."
                raise Exception(msg)  # noqa: TRY002
            seen_parameter_names.add(parameter_name)

            field_name, alias = self.model_resolver.get_valid_field_name_and_alias(
                field_name=parameter_name,
                excludes=exclude_field_names,
                model_type=self.field_name_model_type,
                class_name=class_key("predicted", name),
                output_names=output_names,
            )
            if parameter.schema_ is not None:
                schema_path = [*path, name, parameter_name]
                schema_location = (declared := parameter.schema_location) and declared.child("schema")
                field_schema = self._site_schema(
                    self._schema_value(schema=parameter.schema_, path=schema_path, location=schema_location),
                    merge_ref_siblings=True,
                )
                field_schemas.append((field_schema, schema_path))
                field_type = partial(self.parse_item, field_name, field_schema, schema_path)
            else:
                data_types: list[DataType] = []
                field_schema = None
                for media_type, media_obj in parameter.content.items():
                    if (schema_result := self._get_media_schema(media_obj)) is None:
                        continue
                    schema_path = self._media_schema_path(
                        [*path, name, parameter_name, media_type], from_item_schema=schema_result.from_item_schema
                    )
                    field_schema = self._content_parameter_schema(schema_result, schema_path)
                    data_types.append(self.parse_item(field_name, field_schema, schema_path))
                    field_schemas.append((field_schema, schema_path))
                if not data_types:
                    continue
                if len(data_types) == 1:
                    field_type = partial(getitem, data_types, 0)
                else:
                    field_schema, field_type = None, partial(build_union, self.data_type, data_types)
            effective_default, effective_has_default, use_default_with_required = self._effective_default_state(
                parameter_name,
                field_schema.default if field_schema else None,
                has_default=field_schema.has_default if field_schema else False,
                required=parameter.required,
                scope=ClassScope(class_key("reference-name", reference), output_names),
            )
            fields.append(
                self.get_object_field(
                    field_name=field_name,
                    field=field_schema,
                    field_type=field_type(),
                    original_field_name=parameter_name,
                    required=parameter.required,
                    alias=alias,
                    effective_default=effective_default,
                    effective_has_default=effective_has_default,
                    use_default_with_required=use_default_with_required,
                    class_name=class_key("reference-name", reference),
                    output_names=output_names,
                )
            )

        if OpenAPIScope.Parameters in self.open_api_scopes and fields:
            if self._types_nullable_map_values:
                for field_schema, schema_path in field_schemas:
                    self.parse_ref(field_schema, schema_path)
            update_field_refs_for_variant(self, fields, "Request")
            # Using _create_data_model from parent class JsonSchemaParser
            # This method automatically adds frozen=True for DataClass types
            model = self._create_data_model(
                fields=fields,
                reference=reference,
                custom_base_class=self._resolve_base_class(ClassScope(class_key("predicted", name), output_names)),
                custom_template_dir=self.custom_template_dir,
                extra_template_data=self.extra_template_data,
                keyword_only=self.keyword_only,
                treat_dot_as_module=self.treat_dot_as_module,
                dataclass_arguments=self.dataclass_arguments,
            )
            self._graph_builder.register_model(model)
            self._record_schema_location(reference, location)
            if not self._types_nullable_map_values:
                self._parameter_models.append((model, tuple(self.model_resolver.current_root)))
            return self.data_type(reference=reference)

        return None

    def parse_operation(
        self,
        raw_operation: dict[str, Any],
        path: list[str],
        *,
        location: SchemaLocation | None = None,
    ) -> None:
        """Parse an OpenAPI operation including parameters, request body, and responses.

        ``location`` is the operation object in its document; the operation may be a copy that carries path-level
        parameters or the global security requirement.
        """
        operation = self._validated_object(raw_operation, Operation, path, location)
        path_name, method = path[-2:]
        if self.use_operation_id_as_name:
            if not operation.operationId:
                raise _missing_operation_id(path_name)
            path_name = operation.operationId
            method = ""
        self.parse_all_parameters(
            self._get_model_name(
                path_name, method, suffix="Parameters" if self.include_path_parameters else "ParametersQuery"
            ),
            operation.parameters,
            [*path, "parameters"],
            location=location,
        )
        if operation.requestBody:
            if isinstance(operation.requestBody, ReferenceObject):
                ref_model = self.get_ref_model(operation.requestBody.ref, "requestBody")
                request_body = self._validated_target(ref_model, RequestBodyObject)
            else:
                request_body = operation.requestBody
            self.parse_request_body(
                name=self._get_model_name(path_name, method, suffix="Request"),
                request_body=request_body,
                path=[*path, "requestBody"],
            )
        self.parse_responses(
            name=self._get_model_name(path_name, method, suffix="Response"),
            responses=operation.responses,
            path=[*path, "responses"],
        )
        if OpenAPIScope.Tags in self.open_api_scopes:
            self.parse_tags(
                name=self._get_model_name(path_name, method, suffix="Tags"),
                tags=operation.tags,
                path=[*path, "tags"],
            )

    def parse_raw(self) -> None:
        """Parse OpenAPI specification including schemas, paths, and operations.

        Under ``--open-enums responses`` the sides the operations of the input specifications reach
        (``_read_usage_sides``) are final before the first is parsed. Operations resolve references outside schema
        parsing, so models specialized for a dynamic scope there are parsed once every specification has been read.
        """
        self._discriminator_documents.clear()
        self._discriminator_schemas.clear()
        self._discriminator_subtypes.clear()
        self._string_discriminators.clear()
        self._parameter_models.clear()
        with self._parsing_session(self._resolve_specification_targets):
            self._prepare_input_documents()
            if self.open_enums == "responses":
                self._usage_sides = self._read_usage_sides(self._prepared_input_specifications())
            for source, path_parts in _schema_documents.get_context_source_path_parts(self):
                if self.validation:
                    if self.untrusted_input:
                        msg = (
                            "--validation is refused under --untrusted-input: its validator resolves the $ref of the "
                            "document by itself, reading files and URLs that --untrusted-input does not read."
                        )
                        raise Error(msg)
                    if self.allow_remote_refs is False:
                        msg = (
                            "--validation is refused under --no-allow-remote-refs: its validator resolves the $ref of "
                            "the document by itself and fetches the URLs that --no-allow-remote-refs blocks."
                        )
                        raise Error(msg)
                    warn_deprecated("cli.validation")

                    if source.raw_data is not None and not source.text:
                        warn(
                            "Warning: Validation was skipped for dict input. "
                            "The --validation option only works with file or text input.\n",
                            stacklevel=2,
                        )
                    else:
                        try:
                            from prance import BaseParser  # noqa: PLC0415

                            BaseParser(
                                spec_string=source.text,
                                backend="openapi-spec-validator",
                                encoding=self.encoding,
                            )
                        except ImportError:  # pragma: no cover - the prance extra is not installed
                            warn(
                                "Warning: Validation was skipped for OpenAPI. "
                                "`prance` or `openapi-spec-validator` are not installed.\n"
                                "To use --validation option after datamodel-code-generator 0.24.0, "
                                f"Please run {install_command('validation')}.\n",
                                stacklevel=2,
                            )

                specification = self._prepare_input_specification(source, self._load_source_dict(source), path_parts)
                with self.openapi_self_context(specification):
                    self._parse_specification(specification, path_parts)

    def _prepare_input_specification(
        self, source: Source, specification: dict[str, YamlValue], path_parts: list[str]
    ) -> dict[str, YamlValue]:
        """Return a loaded input specification prepared (L0) as its parse reads it, its body kept for references."""
        _schema_documents.cache_source_ref_body(self, source, specification)
        self.raw_obj = specification
        self.raw_obj = specification = _schema_documents.prepare_schema_resources(self, specification, path_parts)
        self._specification_documents.add(_schema_documents.schema_resource_document(self, path_parts))
        return specification

    def _prepared_input_specifications(self) -> Iterator[dict[str, YamlValue]]:
        """Yield each input specification the run has prepared when the first is parsed, in its context.

        Those of a directory or list input are the documents ``_prepare_input_documents`` read, every one of them (it
        refuses an input that is no mapping), which ``--open-enums responses`` requires there
        (--read-refs-in-their-resources). A single input is read and prepared
        here as its parse prepares it, and its parse is handed the same dictionary (``_input_documents``).
        """
        for source, path_parts in _schema_documents.get_context_source_path_parts(self):
            document = source.path.as_posix()
            if not self.model_resolver.after_load_files:
                self._input_documents[document] = raw = self._load_source_dict(source)
                specification = self._prepare_input_specification(source, raw, path_parts)
            else:
                self.raw_obj = raw = self._input_documents[document]
                specification = _schema_documents.prepare_schema_resources(self, raw, path_parts)
            with self.openapi_self_context(specification):
                yield specification

    def _read_usage_sides(
        self, specifications: Iterable[dict[str, YamlValue]]
    ) -> dict[SchemaLocation, frozenset[Side]]:
        """Return the sides of the operations of every input specification that reach each schema (``_usage_sides``).

        ``specifications`` yields each input specification in its context. One walk from the roots of all of them
        (``_usage_side_roots``) follows what a model types (``typed_children_of_key``) and the members of the union a
        discriminator stands for (``_discriminator_union_refs``: its allOf subtypes, else its mapping), also into the
        schemas of another document. A root on the request side that has no key, below a reference the walk cannot read
        (``_usage_side_target``), leaves every side unknown: no schema is then reached from responses only. So does a
        schema on the request side that the walk cannot read, or whose children it cannot read (a reference in it names
        no schema, which only a parse that reads the schema refuses); each such schema warns once.
        """
        roots: list[tuple[str, Side]] = []
        unknown: set[Side] = set()
        unread: set[str] = set()
        follow = partial(self._usage_side_target, unread)
        for specification in specifications:
            self._collect_discriminator_document(specification)
            for key, side in self._usage_side_roots(specification, follow):
                if key is None:
                    unknown.add(side)
                else:
                    roots.append((key, side))
        if "request" in unknown:
            return {}

        unread_schemas: set[str] = set()
        locations: dict[str, SchemaLocation | None] = {}

        def children(key: str) -> Iterator[str]:
            subtypes, mapped = self._discriminator_union_refs(key)
            yield from (self._ref_path(subtype) for subtype in subtypes) if mapped else subtypes
            found: list[str] = []
            try:
                schema = self._load_inherited_schema_object(key)
                locations[key] = schema.schema_location
                for child in _rw_split.typed_children_of_key(self, schema, key):
                    if (reference := child.reference) is None:
                        continue
                    if child.position == "key":
                        found.append(reference)
                    elif child.position == "ref" and (nested := self._resolve_rw_model_reference(reference, key)):
                        found.append(nested)
            except (Error, OSError) as error:
                self._warn_unread_usage_side(unread, "schema", key, error)
                unread_schemas.add(key)
            yield from found

        reached = reached_sides(roots, children)
        if any("request" in reached[key] for key in unread_schemas):
            return {}
        sides: dict[SchemaLocation, frozenset[Side]] = {}
        for key, found_sides in reached.items():
            if (location := locations.get(key)) is not None:
                sides[location] = sides.get(location, frozenset()) | found_sides
        return sides

    def _usage_side_roots(
        self, specification: dict[str, YamlValue], follow: Follow
    ) -> Iterator[tuple[str | None, Side]]:
        """Yield the key of each schema the operations of an input specification send or receive, with its side.

        The operations are those of the path items of ``paths`` that the paths scope reads (``holds_path_item``, which
        skips an ``x-`` key under ``--skip-path-extension-keys``) and ``--openapi-include-paths`` selects, and those of
        ``webhooks``; the parameters of every path (``PATHS_PARAMETERS``, which the paths scope gives each operation)
        are the request side. A reference to something other than a schema is read where ``follow`` finds it; a root
        below one it cannot read has no key (None). The key of a schema is its own site, also where it is a ``$ref``:
        the walk reads the keywords beside the reference as the parse reads them.
        """
        paths = _as_mapping(specification.get("paths"))
        items: list[tuple[tuple[str, ...], object, bool]] = []
        if isinstance(parameters := paths.get(PATHS_PARAMETERS), list):
            items.append((("paths",), {PATHS_PARAMETERS: parameters}, False))
        row = path_key_row(skip_extension_keys=self.skip_path_extension_keys)
        items.extend(
            (("paths", name), item, False)
            for name, item in paths.items()
            if holds_path_item(name, item, row) and self._matches_path_pattern(name)
        )
        items.extend(
            (("webhooks", name), item, True) for name, item in _as_mapping(specification.get("webhooks")).items()
        )
        for tokens, item, flipped in items:
            yield from path_item_schema_roots(
                item,
                self._ref_path(f"#{join_pointer(tokens)}"),
                flipped=flipped,
                follow=follow,
                operations=self._path_item_operations,
            )

    def _usage_side_target(self, unread: set[str], ref: str, role: str) -> tuple[str, object] | None:
        """Return the key and the object of a role that a ``$ref`` of an operation's objects names, read as parsed.

        The reference is read in the document that holds it, also where that is another document of the input. One
        that cannot be read is None, which the walk of ``--open-enums responses`` takes as unknown; the run warns once
        for each such reference (``unread``).
        """
        try:
            return self._ref_path(ref), self.get_ref_model(ref, role)
        except (Error, OSError) as error:
            self._warn_unread_usage_side(unread, role, ref, error)
            return None

    @staticmethod
    def _warn_unread_usage_side(unread: set[str], role: str, ref: str, error: Exception) -> None:
        """Warn once (``unread``) that the walk of ``--open-enums responses`` cannot read the object of a reference."""
        if ref not in unread:
            unread.add(ref)
            warn_at_parse_caller(
                f"--open-enums responses cannot read the {role} {stable_repr(redact_reference(ref))} ({error}). "
                "The enums it may reach stay closed; where a request may send it, every enum does.",
                DanglingRefWarning,
            )

    def _path_item_operations(self, item: Mapping[str, object], at: str) -> Iterator[tuple[tuple[str, ...], object]]:
        """Return the tokens and the operation of each field of the path item at the key ``at`` that holds one.

        They are read as the API walk reads them (``path_item_operations``): ``query`` and ``additionalOperations``
        from OpenAPI 3.2.
        """
        return path_item_operations(
            item,
            openapi_32=self._features_at(self._raw_location(item)).media_item_schema,
            invalid=lambda message, tokens: SchemaParseError(message, path=[f"{at}{join_pointer(tokens)}"]),
        )

    def _resolve_specification_targets(self) -> None:
        """Parse what the specifications leave: the models specialized for a dynamic scope, then the reserved targets.

        Then the models that parameter models use and nothing else loaded (``_load_references_of_parameter_models``).
        """
        self._parse_dynamic_specializations()
        self._resolve_unparsed_json_pointer()
        if self._parameter_models:
            self._load_references_of_parameter_models()

    def _load_references_of_parameter_models(self) -> None:
        """Load the models parameter models use that nothing else loaded, following only the references types use.

        Without --use-typed-nullable-map-values, parameter schemas load no references, as in 0.83.0, which failed
        when a parameter used a model nothing else loaded. A read/write variant is loaded with the schema it is a
        variant of.
        """
        roots = {"/".join(root): root for _, root in self._parameter_models}
        attempted: set[str] = set()
        while missing := self._missing_references_of_parameter_models() - attempted:
            attempted |= missing
            self._loads_only_used_references = True
            try:
                with _schema_documents.base_path_context(self, self.model_resolver._resolved_base_path()):  # noqa: SLF001
                    for path in sorted({_source_path(path) for path in missing}):
                        if (root := roots.get(document_part(path))) is None:
                            self.resolve_ref(path)
                        else:
                            self.reserved_refs[root].add(path)
                self._resolve_unparsed_json_pointer()
            finally:
                self._loads_only_used_references = False

    def _missing_references_of_parameter_models(self) -> set[str]:
        """Return the paths of the models that parameter models use, directly or through others, but lack."""
        models = {model.path: model for model in self.results}
        parameter_models = [model for model, _ in self._parameter_models]
        walked = {model.path for model in parameter_models}

        def used(*users: DataModel) -> set[str]:
            paths = (user.reference_classes.union(user.additional_properties_reference_classes) for user in users)
            return set().union(*paths) - walked

        reached = reach(used(*parameter_models), lambda path: used(models[path]) if path in models else ())
        return {path for path in reached if path not in models}

    def _get_ref_body(self, resolved_ref: str) -> dict[str, YamlValue]:
        """Index discriminator metadata when the existing loader reads an external document."""
        raw = super()._get_ref_body(resolved_ref)
        if f"{resolved_ref}#" not in self._discriminator_documents:
            with self._inherited_ref_context(resolved_ref):
                self._collect_discriminator_document(raw)
        return raw

    def _collect_discriminator_schemas(self) -> None:
        """Collect discriminator metadata for the current input specification."""
        self._collect_discriminator_document(self.raw_obj)

    def _collect_discriminator_document(self, raw: dict[str, Any]) -> None:
        """Collect discriminator definitions once per document, preserving subtype order.

        The class's ``_discriminator_scan`` says how the document and its component schemas are read.
        """
        scan, resolver = self._discriminator_scan, self.model_resolver
        document = (
            resolver.join_path(tuple(resolver.current_root)) if scan.canonical_keys else f"{resolver.current_document}#"
        )
        if document in self._discriminator_documents:
            return
        self._discriminator_documents.add(document)
        self._note_scanned_document(document, raw)
        if scan.components_only:
            schemas = cast("dict[str, Any]", _as_mapping(_as_mapping(raw.get("components")).get("schemas")))
        else:
            self._register_discriminator_schema("#", raw)
            components = _mapping(raw.get("components", {}), [document, "components"])
            schemas = _mapping(components.get("schemas", {}), [document, "components", "schemas"])
        if scan.canonical_keys:
            self._named_components(schemas, [document, "components", "schemas"])
        kept: Callable[[object], bool] = (lambda ref: isinstance(ref, str)) if scan.string_refs else bool
        potential_subtypes: list[tuple[str, dict[str, Any], list[str]]] = []
        for schema_name, schema in schemas.items():
            match schema:
                case bool():
                    continue
                case dict():
                    pass
                case _ if scan.components_only:
                    continue
                case _:
                    self._validate_member(
                        schema,
                        [document, "components", "schemas", schema_name]
                        if scan.canonical_keys
                        else [*resolver.current_root, "#/components", "schemas", schema_name],
                        self._member_location(schemas, schema_name),
                    )
                    continue
            local_ref = (
                "#" + _pointer_fragment(("components", "schemas", schema_name))
                if scan.canonical_keys
                else f"#/components/schemas/{schema_name}"
            )
            self._register_discriminator_schema(local_ref, schema)
            if isinstance(all_of := schema.get("allOf"), list):
                refs = [ref for item in all_of if isinstance(item, dict) and kept(ref := item.get("$ref"))]
                if refs:
                    potential_subtypes.append((local_ref, schema, refs))
        self._link_discriminator_subtypes(document, potential_subtypes)

    def _note_scanned_document(self, document: str, raw: dict[str, Any]) -> None:
        """Note ``raw``, the document keyed ``document``, before its discriminators are collected; nothing here."""

    def _link_discriminator_subtypes(
        self, document: str, children: list[tuple[str, dict[str, Any], list[str]]]
    ) -> None:
        """Record each child schema of ``document`` as a subtype of the parents its ``allOf`` references.

        A child is its local reference, its schema and those references; a parent counts where its discriminator is
        registered or it is in another document.
        """
        for child, schema, refs in children:
            for ref_in_allof in refs:
                resolved_ref = self._ref_path(ref_in_allof)
                # External parents may be registered after this child document is read.
                if resolved_ref in self._discriminator_schemas or document_part(resolved_ref) != document[:-1]:
                    self._discriminator_subtypes[resolved_ref].append(self._schema_key(schema, child, "allOf"))

    def _register_discriminator_schema(self, ref: str, schema: dict[str, Any]) -> None:
        """Register the discriminator of a schema of a loaded document under its key, if no oneOf or anyOf lists types.

        ``ref`` names the schema from its own document.
        """
        discriminator = schema.get("discriminator")
        if discriminator and not schema.get("oneOf") and not schema.get("anyOf"):
            key = self._schema_key(schema, ref, "discriminator")
            if self._discriminator_scan.string_discriminators and isinstance(discriminator, str):
                discriminator = {"propertyName": discriminator}
                self._string_discriminators.add(key)
            self._discriminator_schemas[key] = discriminator

    def _schema_key(self, schema: object, ref: str, keyword: str) -> str:
        """Return the key of a schema of a loaded document, with the edge of ``ref``, which names it from its document.

        The edge's source is the schema, so the key is the one ``ref`` resolves to in the schema's own document (its
        location, root `$id` and `$self`), the key the references to the schema get; a value the schema graph does
        not locate resolves ``ref`` in the current context.
        """
        derived = _schema_refs.derived_ref(self, ref, self._raw_location(schema), keyword, ref)
        return keep_resolved_ref(derived, self._ref_path(derived))
