"""Schema signals for option recommendations: one walk over the loaded schema document."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from contextlib import suppress
from copy import copy
from dataclasses import dataclass, field
from functools import partial
from operator import itemgetter
from typing import TYPE_CHECKING, Any, Literal, Protocol, TypeAlias, cast, get_args

from pydantic import ValidationError

from datamodel_code_generator._constraint_applicability import (
    LENGTH_KEYWORDS,
    NUMBER_BOUND_KEYWORDS,
    NUMBER_KEYWORDS,
    json_number,
)
from datamodel_code_generator._document_reader import (
    CHANNEL_OPERATIONS,
    as_mapping,
    descend,
    held_schema,
    string_key,
    string_keys,
)
from datamodel_code_generator._graph import reach
from datamodel_code_generator._json_pointer import join_pointer, reference_tokens
from datamodel_code_generator._json_schema import (
    DEFINITION_KEYS,
    SCHEMA_VALUE_SHAPES,
    declared_types,
    json_nodes,
    schema_positions,
)
from datamodel_code_generator._openapi_objects import (
    API_DECLARATIONS,
    callback_path_items,
    held_schemas,
    ignored_header_parameter,
    ignores_header,
    item_schema_array,
    media_schema,
    parameter_identity,
    sends_part_headers,
)
from datamodel_code_generator._openapi_paths import (
    OPERATION_METHODS,
    PathKeyRow,
    effective_operation,
    effective_parameters,
    holds_path_item,
    name_selected,
    path_item_operations,
    path_key_row,
    path_selected,
    paths_scope_reads,
)
from datamodel_code_generator._shared_types import SchemaParseError
from datamodel_code_generator._source import YamlValue, is_swagger_2
from datamodel_code_generator.parser.openapi_media import MediaType, encoding_media

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from datamodel_code_generator.parser.jsonschema import JsonSchemaObject
    from datamodel_code_generator.parser.openapi_media import MediaOwner
    from datamodel_code_generator.parser.schema_version import SchemaKind

SignalName: TypeAlias = Literal[
    "components",
    "operations",
    "inline_objects",
    "inline_enums",
    "component_enums",
    "all_enums",
    "max_inline_depth",
    "shared_inline_names",
    "shared_inline_object_names",
    "shared_inline_enum_names",
    "inline_names_equal_component",
    "duplicate_inline_objects",
    "duplicate_inline_shapes",
    "duplicate_inline_enums",
    "duplicate_inline_enum_shapes",
    "parent_copy_union_branches",
    "titled_components",
    "component_title_duplicate_groups",
    "component_titles_in_duplicate_groups",
    "component_titles_equal_own_key",
    "component_titles_equal_other_key",
    "inline_titled_objects",
    "inline_title_max_repeat",
    "unions",
    "discriminated_unions",
    "variants_with_differing_tags",
    "inline_union_variants",
    "inline_object_union_variants",
    "inline_scalar_union_variants",
    "inline_titled_union_variants",
    "inline_tagged_union_branches",
    "tagged_behind_ref",
    "single_key_union_branches",
    "single_key_required_open",
    "single_value_enums",
    "single_value_enum_union_branches",
    "enums_beside_const",
    "untyped_const_roots",
    "dotted_keys",
    "dotted_key_namespaces",
    "dotted_namespace_reference_cycles",
    "root_is_object",
    "root_title_words",
    "estimated_models",
    "unique_items",
    "pattern_properties",
    "unmodeled_pattern_properties",
    "inline_object_bodies",
    "redundant_constraints",
    "multiple_of",
    "nullable_keywords",
    "boolean_exclusive_bounds",
    "coercible_scalars",
    "number_or_boolean_unions",
    "formats",
    "formats_needing_extras",
    "integer_range_formats",
    "decimal_formats",
    "ref_siblings_read_as_draft_07",
    "property_counts_beside_ignored_ref",
    "one_member_sites",
]
FactName: TypeAlias = Literal[
    "schema",
    "shared_inline_name_examples",
    "inline_title_examples",
    "duplicate_title_examples",
    "key_style",
    "root_title",
    "scopes",
    "format_examples",
]
SIGNAL_NAMES: frozenset[str] = frozenset(get_args(SignalName))
_Parameter: TypeAlias = dict[str, YamlValue]


@dataclass(slots=True)
class _Reads:
    """What the OpenAPI scopes read, and the nodes read so far by id (``walked`` keeps them from reuse).

    ``parameter`` accepts parameters; under ``api`` headers too, encodings as the version applies them (``openapi_32``).
    """

    parameter: Callable[[_Parameter], bool]
    api: bool
    openapi_32: bool
    walked: dict[int, object] = field(default_factory=dict)


class _PathsOptions(Protocol):
    """The options of how the paths and webhooks scopes read the keys of ``paths`` and the parameters of operations."""

    skip_path_extension_keys: bool
    include_path_parameters: bool


_SCHEMA_MAP_KEYWORDS = schema_positions("applicator", shapes=("map",), without=("dependencies",))
_LITERAL_CHECKED_KEYWORDS = NUMBER_KEYWORDS | LENGTH_KEYWORDS
_SUBSCHEMA_KEYWORDS = schema_positions("applicator", shapes=SCHEMA_VALUE_SHAPES, without=("extends",))
_SHAPE_IGNORED_KEYWORDS = frozenset({"description", "title", "example", "examples", "$comment"})
_REF_ANNOTATION_KEYWORDS = _SHAPE_IGNORED_KEYWORDS | {
    "$ref",
    "summary",
    "default",
    "deprecated",
    "readOnly",
    "writeOnly",
}
_ROOT_TYPE_KEYWORDS = frozenset({
    "type",
    "$ref",
    "enum",
    "items",
    "prefixItems",
    "anyOf",
    "oneOf",
    "allOf",
    "patternProperties",
    "propertyNames",
    "additionalProperties",
})
"""The keywords whose rows take a root before a const does, or that make it a map."""
_CONSTRAINT_ONLY_KEYWORDS = frozenset({"type", "properties", "required", "description", "title", "$comment"})
_COERCIBLE_TYPES = frozenset({"integer", "number", "boolean"})
_NUMBER_OR_BOOLEAN = frozenset({"number", "boolean"})
_PROPERTY_COUNTS = frozenset({"minProperties", "maxProperties"})
_INTEGER_RANGE_FORMATS = ("int32", "int64")
_FORMATS_NEEDING_EXTRAS = ("email", "idn-email", "ulid", "password")
"""The formats whose Pydantic types need a package Pydantic does not install to import, or dump a mask."""
_NORMALIZE = re.compile(r"[^a-z0-9]")
_EXAMPLE_LIMIT = 4
_TAG_REFERENCE_DEPTH = 5


@dataclass(frozen=True, slots=True)
class Signals:
    """Counts and example texts measured on one schema document, and the normalized names of its schemas."""

    counts: Mapping[str, int]
    facts: Mapping[str, str]
    component_names: frozenset[str] = frozenset()


def normalize_name(name: str) -> str:
    """Return a name reduced to lowercase letters and digits, as class names compare after case conversion."""
    return _NORMALIZE.sub("", name.lower())


def _module(key: str) -> str:
    return key.rpartition(".")[0]


def _is_object(node: Mapping[str, Any]) -> bool:
    return isinstance(properties := node.get("properties"), dict) and bool(properties)


def _is_enum(node: Mapping[str, Any]) -> bool:
    return isinstance(values := node.get("enum"), list) and any(value is not None for value in values)


def _untyped_const_root(node: Mapping[str, object]) -> bool:
    """Return whether a root schema holds a const and no keyword that builds its type first (``_root_type_row``)."""
    return "const" in node and node.keys().isdisjoint(_ROOT_TYPE_KEYWORDS)


def _is_null(node: Mapping[str, Any]) -> bool:
    return node.get("type") in ("null", ["null"]) or node.get("enum") == [None]


def _redundant_constraint(node: Mapping[str, Any], *, at_property: bool) -> bool:
    """Return whether ``--omit-redundant-constraints`` leaves a constraint of a schema out of its field.

    A const or an enum beside a length or number keyword its literal check decides, or exactly one number bound equal
    to 0, which the zero-bound class enforces, outside an object property of no null type (written once there).
    """
    if ("const" in node or _is_enum(node)) and not _LITERAL_CHECKED_KEYWORDS.isdisjoint(node):
        return True
    zero_bounds = [key for key in NUMBER_BOUND_KEYWORDS if json_number(value := node.get(key)) and value == 0]
    return len(zero_bounds) == 1 and (not at_property or "null" in _types(node) or node.get("nullable") is True)


def _single_literal(node: object) -> tuple[str, object] | None:
    """Return the form and value of a schema that allows exactly one value."""
    if not isinstance(node, dict):
        return None
    if "const" in node:
        return "const", node["const"]
    if isinstance(values := node.get("enum"), list) and len(values) == 1:
        return "enum", values[0]
    return None


def _unmodeled_pattern_properties(node: Mapping[str, Any]) -> bool:
    """Return whether a typed map cannot express a schema's patternProperties exactly, while schema validators can.

    A map of pattern-checked keys is exact for one pattern on an object that declares no properties and allows no other
    keys. Next to declared properties, with several patterns, or with other keys allowed, it rejects valid objects or
    leaves values unchecked; next to an additionalProperties schema, schema validators were measured no better.
    """
    if not isinstance(patterns := node.get("patternProperties"), dict) or not patterns:
        return False
    if _is_object(node):
        return True
    if isinstance(additional := node.get("additionalProperties"), dict) and additional:
        return False
    return len(patterns) > 1 or additional is not False


def _types(node: Mapping[str, Any]) -> frozenset[str]:
    """Return the JSON types a schema declares, from a type name or a list of them."""
    return frozenset(declared_types(node.get("type")))


def _member_types(node: Mapping[str, object]) -> frozenset[str]:
    """Return the JSON types the anyOf and oneOf members of a schema declare."""
    return frozenset(
        name
        for keyword in ("anyOf", "oneOf")
        if isinstance(members := node.get(keyword), list)
        for member in members
        if isinstance(member, dict)
        for name in _types(member)
    )


def _title(node: Mapping[str, Any]) -> str:
    """Return a schema's title without surrounding whitespace; empty when it has none or the title is blank."""
    return title.strip() if isinstance(title := node.get("title"), str) else ""


def _subschemas(node: Mapping[str, Any]) -> Iterator[object]:
    """Yield the subschemas of a schema object that are not keyed by a name."""
    for keyword in _SUBSCHEMA_KEYWORDS:
        value = node.get(keyword)
        yield from value if isinstance(value, list) else (value,)


def _key_style(key: str) -> str:
    if "." in key:
        return "dotted"
    if "-" in key:
        return "kebab-case"
    if "_" in key:
        return "snake_case"
    if key[:1].isupper():
        return "PascalCase"
    return "camelCase" if any(char.isupper() for char in key) else "lowercase"


def _example_text(counter: Counter[str]) -> str:
    return ", ".join(f"{name} x{count}" for name, count in counter.most_common(_EXAMPLE_LIMIT))


def _local_tokens(ref: object) -> tuple[str, ...] | None:
    """Return the tokens a local JSON Pointer reference names, its fragment percent-decoded as generation reads it."""
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None
    return reference_tokens(ref[1:])


def _resolve_local(document: Mapping[str, Any], ref: object) -> object:
    """Return the node a local JSON Pointer reference points at, or None."""
    if (tokens := _local_tokens(ref)) is None:
        return None
    return descend(cast("Any", document), tokens, "canonical")


def _dereferenced(document: Mapping[str, Any], node: object) -> object:
    """Return the local object a ``$ref`` node points at, or the node itself when it has no ``$ref``."""
    return _resolve_local(document, node["$ref"]) if isinstance(node, dict) and "$ref" in node else node


def _reference_targets(refs: Mapping[tuple[str, ...], str], node: object) -> list[str]:
    """Return the named schemas that the local references inside a schema name, by the tokens of ``refs``."""
    return [
        target
        for value in json_nodes(node)
        if isinstance(value, dict)
        and (tokens := _local_tokens(value.get("$ref"))) is not None
        and (target := refs.get(tokens)) is not None
    ]


def _content(node: object) -> object:
    """Return a hashable form of a schema's whole content, its documentation and extensions included."""
    if isinstance(node, dict):
        return frozenset((str(name), _content(value)) for name, value in node.items())
    if isinstance(node, list):
        return tuple(map(_content, node))
    return type(node).__name__, repr(node)


class _ConvertedDocument(dict[str, Any]):  # noqa: FURB189
    """A JSON Schema document converted from an AsyncAPI schema in another format, whose references name its schemas."""


def _unwrap(node: object, schema_format: object = None) -> object:
    """Return the schema of an AsyncAPI value as generation reads it: in JSON Schema, from a multi-format object too.

    The format ``held_schema`` reads a multi-format object in, or the inherited one, selects how; generation converts
    an Avro schema to a JSON Schema document of its own, and so does this.
    """
    if (held := held_schema(node, schema_format)) is not None:
        node, schema_format = held
    if node is None or not isinstance(schema_format, str):
        return node
    from datamodel_code_generator.parser.asyncapi import schema_format_kind  # noqa: PLC0415

    if schema_format_kind(schema_format) != "avro":
        return node
    from datamodel_code_generator.parser.avro import convert_avro_schema_data  # noqa: PLC0415

    return _ConvertedDocument(convert_avro_schema_data(cast("Any", node), placeholder_title=False))


def _uses_definitions(kind: SchemaKind) -> bool:
    """Return whether named schemas live in definitions/$defs, as in JSON Schema and Swagger 2.0 read as JSON Schema."""
    return kind == "jsonschema"


def definition_schemas(document: Mapping[str, Any]) -> dict[str, Any]:
    """Return the schemas of ``$defs`` and ``definitions`` by the text of their keys, as generation names them."""
    return {str(key): value for keyword in DEFINITION_KEYS for key, value in as_mapping(document.get(keyword)).items()}


def _components(document: Mapping[str, Any], kind: SchemaKind, *, read: bool = True) -> dict[str, Any]:
    """Return the named schemas of a document: $defs and definitions, or components/schemas.

    A definition is named by the text of its key, as JSON Schema generation names it; the name of an OpenAPI or AsyncAPI
    component generation reads must be a string, and generation ends in an error at a key that is not. Components that
    the selected scopes do not read are named by the text of their key.
    """
    if _uses_definitions(kind):
        return definition_schemas(document)
    schemas = as_mapping(as_mapping(document.get("components")).get("schemas"))
    if read:
        string_keys(schemas, "component name" if kind == "openapi" else "name", _key_path("#/components/schemas"))
    return {str(key): _unwrap(value) if kind == "asyncapi" else value for key, value in schemas.items()}


def _key_path(pointer: str) -> Callable[[object], list[str]]:
    """Return how an error locates a key of the map at a pointer."""
    return lambda key: [pointer, str(key)]


def _component_refs(kind: SchemaKind, components: Iterable[str]) -> dict[tuple[str, ...], str]:
    """Return the component each local reference names, by the tokens of its pointer."""
    prefixes = (("$defs",), ("definitions",)) if _uses_definitions(kind) else (("components", "schemas"),)
    return {(*prefix, key): key for key in components for prefix in prefixes}


def _media_schemas(
    document: Mapping[str, Any], key: str, container: object, *, openapi_32: bool
) -> Iterator[tuple[str, object, object]]:
    """Yield the media type schemas of a request body or response (a local reference too) as generation reads them.

    Each is the node a medium holds (``media_schema``: its ``itemSchema`` from OpenAPI 3.2, ``openapi_32``) and the
    schema generation parses for it: the node, or the array of its items an ``itemSchema`` stands for.
    """
    for media_type, media in as_mapping(as_mapping(_dereferenced(document, container)).get("content")).items():
        medium = as_mapping(media)
        if (picked := media_schema(medium.get("schema"), medium.get("itemSchema"), openapi_32=openapi_32)) is not None:
            held, items = picked
            yield f"{key} {media_type}", held, item_schema_array(held) if items else held


def _path_operations(
    document: Mapping[str, Any],
    sections: Iterable[str],
    include_paths: Sequence[str],
    *,
    row: PathKeyRow,
    openapi_32: bool,
) -> Iterator[tuple[str, str, Any]]:
    """Yield the section, the name and the operation of each operation of the paths and webhooks of the sections.

    The paths ``--openapi-include-paths`` keeps are read, and a path item that is a local reference is the item it
    names, as generation resolves it; remote ones are not read. A key that is no string is an error, as it is in
    generation. The api scope (row ``openapi``) reads the keys of ``paths`` and the fields of a path item as its walk
    does (``holds_path_item``, ``path_item_operations``: ``query`` and ``additionalOperations`` from OpenAPI 3.2).
    The paths and webhooks scopes skip a key of ``paths`` that holds no path item and read the methods before
    OpenAPI 3.2 (row ``legacy-object-extension-paths`` reads an ``x-`` key that holds an object as a path, unless
    ``--skip-path-extension-keys`` skips it: ``path_key_row``). Each operation carries the parameters in effect.
    The api scope also reads the path items of ``components/pathItems`` (section ``pathItems``) and those of the
    callbacks (``callback_path_items``, section ``callbacks``) of ``components/callbacks`` and, depth first, of each
    operation it reads. Under api each path item is read once, as its walk visits it once (two
    references to one path item hold one operation, a callback that reaches itself ends); the other scopes read each
    reference.
    """
    api = row == "openapi"
    read: set[int] = set()

    def callbacks(at: tuple[str, ...], held: object) -> Iterator[tuple[str, str, Any]]:
        for name, callback in as_mapping(held).items():
            for expression, item in callback_path_items(as_mapping(_dereferenced(document, callback))):
                yield from path_item("callbacks", (*at, name, expression), item)

    def path_item(section: str, at: tuple[str, ...], item: object) -> Iterator[tuple[str, str, Any]]:
        operations = as_mapping(_dereferenced(document, item))
        if api and id(operations) in read:
            return
        read.add(id(operations))
        found = (
            path_item_operations(operations, openapi_32=openapi_32, invalid=_invalid_operations(at))
            if api
            else (((method,), operation) for method, operation in operations.items() if method in OPERATION_METHODS)
        )
        inherited = operations.get("parameters")
        for tokens, operation in found:
            yield section, " ".join(map(str, (*at[1:], *tokens))), _in_effect(document, operation, inherited)
            if api:
                yield from callbacks((*at, *tokens, "callbacks"), as_mapping(operation).get("callbacks"))

    for section in sections:
        kind, error_path = ("path" if section == "paths" else "webhook name"), _key_path(f"#/{section}")
        for path, item in as_mapping(document.get(section)).items():
            string_key(path, kind, error_path)
            if section == "paths" and not (holds_path_item(path, item, row) and path_selected(path, include_paths)):
                continue
            yield from path_item(section, (section, path), item)
    if api:
        components = as_mapping(document.get("components"))
        for name, item in as_mapping(components.get("pathItems")).items():
            yield from path_item("pathItems", ("components", "pathItems", name), item)
        yield from callbacks(("components", "callbacks"), components.get("callbacks"))


def _parameter_list(document: Mapping[str, object], parameters: object) -> list[_Parameter]:
    """Return the parameters of a list, each local reference resolved; none unless it is a list."""
    return [as_mapping(_dereferenced(document, found)) for found in parameters] if isinstance(parameters, list) else []


def _in_effect(document: Mapping[str, object], operation: object, inherited: object) -> object:
    """Return an operation with the parameters in effect, as both walks give it (``effective_parameters``).

    The entries stay as written; ``_operation_parts`` resolves each once, as generation does.
    """
    if not isinstance(inherited, list) or not inherited or not isinstance(operation, dict):
        return operation
    own = operation.get("parameters")

    def identity(entry: object) -> tuple[str, str] | None:
        found = as_mapping(_dereferenced(document, entry))
        name, location = found.get("name"), found.get("in")
        return parameter_identity(name, location) if isinstance(name, str) and isinstance(location, str) else None

    return effective_operation(
        operation, effective_parameters(own if isinstance(own, list) else [], inherited, identity), None
    )


def _invalid_operations(at: tuple[str, ...]) -> Callable[[str, tuple[str, ...]], Exception]:
    """Return the error for a field of the path item at ``at`` that the api scope refuses, located by its pointer."""
    return lambda message, tokens: SchemaParseError(message, path=[f"#{join_pointer([*at, *tokens])}"])


def _scope_operations(
    document: Mapping[str, Any],
    scopes: AbstractSet[str],
    include_paths: Sequence[str],
    *,
    openapi_32: bool,
    skip_extension_keys: bool,
) -> list[tuple[str, str, Any]]:
    """Return the section, the name and the operation of each operation the OpenAPI scopes read, in one walk.

    The api scope reads the paths and webhooks as its walk does, the paths and webhooks scopes those they name.
    """
    api = "api" in scopes
    sections = (section for section in ("paths", "webhooks") if api or section in scopes)
    row = "openapi" if api else path_key_row(skip_extension_keys=skip_extension_keys)
    return list(_path_operations(document, sections, include_paths, row=row, openapi_32=openapi_32))


def _operation_schemas(
    document: Mapping[str, Any], scopes: AbstractSet[str], operations: Iterable[tuple[str, str, Any]], reads: _Reads
) -> Iterator[tuple[str, object]]:
    """Yield the request, response, header, parameter, and request body schemas the OpenAPI scopes generate, once each.

    They are those of the operations, and of the component kinds the scope walks but path items and callbacks, whose
    operations are among ``operations``. A schema that several holders name is one loaded node, and generation writes
    its inline models once (``reads.walked``).
    """
    for _, name, operation in operations:
        yield from _operation_parts(document, name, operation, reads)
    components = as_mapping(document.get("components"))
    for kind in API_DECLARATIONS if "api" in scopes else ("requestBodies",) if "requestbodies" in scopes else ():
        for name, holder in as_mapping(components.get(kind)).items():
            key = f"{kind} {name}"
            match kind:
                case "parameters":
                    yield from _parameters_object(key, _parameter_list(document, [holder]), reads)
                case "headers":
                    header = as_mapping(_dereferenced(document, holder))
                    yield from _properties_object(key, [((str(name), "header"), header)], reads)
                case _:
                    yield from _message_parts(
                        document, key, holder, "response" if kind == "responses" else "request_body", reads
                    )


def _schema_object_type() -> type[JsonSchemaObject]:
    """Return the parser's schema object, imported when a signal first reads a schema as the parser does."""
    from datamodel_code_generator.parser.jsonschema import JsonSchemaObject  # noqa: PLC0415

    return JsonSchemaObject


def _is_inline_object_body(schema: object) -> bool:
    """Return whether ``--openapi-as-definitions paths-bodies`` changes the model of a paths or webhooks body."""
    from datamodel_code_generator.parser.openapi import is_inline_object_body, is_object_map_body  # noqa: PLC0415

    try:
        obj = _schema_object_type().model_validate(schema)
        return is_inline_object_body(obj) or is_object_map_body(obj)
    except ValidationError:
        return False


def _inline_object_bodies(
    document: Mapping[str, Any],
    scopes: AbstractSet[str],
    operations: Iterable[tuple[str, str, Any]],
    *,
    openapi_32: bool,
) -> int:
    """Count the request and response bodies whose model ``--openapi-as-definitions paths-bodies`` changes.

    They are the bodies of the operations the paths and webhooks scopes parse; api reads them as definitions. The body
    of an ``itemSchema`` is the array of its items, which is never an inline object.
    """
    return sum(
        _is_inline_object_body(schema)
        for _, _, item in (() if "api" in scopes else operations)
        for operation in (as_mapping(item),)
        for holder in (operation.get("requestBody"), *as_mapping(operation.get("responses")).values())
        for _, _, schema in _media_schemas(document, "", holder, openapi_32=openapi_32)
    )


def _operation_parts(
    document: Mapping[str, Any], key: str, operation: object, reads: _Reads
) -> Iterator[tuple[str, object]]:
    """Yield the request body, response, header, and parameter schemas of one operation (``_message_parts``).

    A request body, a response, a header and a parameter may be a local reference.

    Generation parses the schema of each parameter its scope reads (``reads``), so inline enums and objects of those
    parameters are models whether or not the parameters scope also emits the operation's parameters model.
    """
    operation = as_mapping(operation)
    yield from _message_parts(document, f"{key} request", operation.get("requestBody"), "request_body", reads)
    for status, response in as_mapping(operation.get("responses")).items():
        yield from _message_parts(document, f"{key} {status}", response, "response", reads)
    yield from _parameters_object(f"{key} parameters", _parameter_list(document, operation.get("parameters")), reads)


def _message_parts(
    document: Mapping[str, object], key: str, container: object, owner: MediaOwner, reads: _Reads
) -> Iterator[tuple[str, object]]:
    """Yield the media type schemas of a request body or response, then the headers of it the api scope reads.

    Those are a response's headers and those of the encodings that apply (``encoding_media``) to a multipart medium
    (``sends_part_headers``), but Content-Type (``ignores_header``); each map is one object, as parameters are.
    """
    for at, held, schema in _media_schemas(document, key, container, openapi_32=reads.openapi_32):
        if id(held) not in reads.walked:
            reads.walked[id(held)] = held
            yield at, schema
    if not reads.api:
        return
    message = as_mapping(_dereferenced(document, container))
    headers = [(f"{key} headers", message.get("headers"))]
    for media_type, medium in as_mapping(message.get("content")).items():
        encodings = as_mapping(as_mapping(medium).get("encoding"))
        with suppress(ValueError):
            if (
                encodings
                and isinstance(media := encoding_media(str(media_type), owner, openapi_32=reads.openapi_32), MediaType)
                and sends_part_headers(media.type)
            ):
                headers.extend(
                    (f"{key} {media_type} {name}", as_mapping(part).get("headers")) for name, part in encodings.items()
                )
    for at, held in headers:
        yield from _properties_object(
            at,
            (
                ((str(name), "header"), as_mapping(_dereferenced(document, header)))
                for name, header in as_mapping(held).items()
                if not ignores_header(str(name))
            ),
            reads,
        )


def _parameters_object(key: str, parameters: list[_Parameter], reads: _Reads) -> Iterator[tuple[str, object]]:
    """Yield the parameters ``reads`` accepts as one object (``_properties_object``), each by its identity."""
    return _properties_object(
        key,
        (
            (parameter_identity(name, str(parameter.get("in"))), parameter)
            for parameter in parameters
            if isinstance(name := parameter.get("name"), str) and reads.parameter(parameter)
        ),
        reads,
    )


def _properties_object(
    key: str, holders: Iterable[tuple[tuple[str, str], _Parameter]], reads: _Reads
) -> Iterator[tuple[str, object]]:
    """Yield the schema or content schemas of parameters or headers, each node once.

    The paths scopes read them as the properties of one object, named by the parameter or header. The api scope names
    each one by its path whatever the naming strategy, so each is a member of its own with no property name, under a
    parent of its own that holds the properties of its object.
    """
    fields: dict[tuple[str, str], object] = {}
    for identity, holder in holders:
        for _, schema in held_schemas(holder, "parameter"):
            if id(schema) not in reads.walked:
                reads.walked[id(schema)] = fields[identity] = schema
    if reads.api:
        for (name, location), schema in fields.items():
            yield f"{key}/{name} in {location}", {"type": "object", "properties": {"": schema}}
    elif fields:
        yield (
            key,
            {"type": "object", "properties": {_property_name(key, fields): schema for key, schema in fields.items()}},
        )


def _property_name(key: tuple[str, str], fields: Mapping[tuple[str, str], object]) -> str:
    """Return a parameter's name, with its location when another location of the operation has the name too."""
    name, location = key
    return f"{name} in {location}" if sum(other[0] == name for other in fields) > 1 else name


def _message_schemas(document: Mapping[str, Any]) -> Iterator[tuple[str, object]]:
    """Yield the payload and header schemas of AsyncAPI messages in components and channels."""
    components = as_mapping(document.get("components"))
    messages: list[tuple[str, object]] = list(as_mapping(components.get("messages")).items())
    for name, channel in [
        *as_mapping(document.get("channels")).items(),
        *as_mapping(components.get("channels")).items(),
    ]:
        messages.extend(
            (f"{name} {operation}", _operation_message(channel, operation)) for operation in CHANNEL_OPERATIONS
        )
        messages.extend(
            (f"{name} {key}", message) for key, message in as_mapping(as_mapping(channel).get("messages")).items()
        )
    for name, message in messages:
        variants = as_mapping(message).get("oneOf")
        for index, variant in enumerate(variants if isinstance(variants, list) else [message]):
            parts = as_mapping(variant)
            yield f"{name} {index} payload", _unwrap(parts.get("payload"), parts.get("schemaFormat"))
            yield f"{name} {index} headers", _unwrap(parts.get("headers"))


def _operation_message(channel: object, operation: str) -> object:
    return as_mapping(as_mapping(channel).get(operation)).get("message")


def _count_operations(
    document: Mapping[str, Any],
    kind: SchemaKind,
    scopes: AbstractSet[str],
    operations: Iterable[tuple[str, str, Any]],
) -> int:
    """Count OpenAPI path operations, or AsyncAPI channel and top-level operations.

    The api scope counts the operations of its walk (``operations``) in the ``paths`` that ``--openapi-include-paths``
    selects; the other scopes count the methods of every key of ``paths``, a key that is no string included, for the
    size note.
    """
    if kind == "openapi":
        if "api" in scopes:
            return sum(section == "paths" for section, _, _ in operations)
        return sum(
            method in OPERATION_METHODS
            for item in as_mapping(document.get("paths")).values()
            for method in as_mapping(_dereferenced(document, item))
        )
    return len(as_mapping(document.get("operations"))) + sum(
        isinstance(as_mapping(channel).get(operation), dict)
        for channel in as_mapping(document.get("channels")).values()
        for operation in CHANNEL_OPERATIONS
    )


def _schema_label(document: Mapping[str, Any], kind: SchemaKind) -> str:
    if is_swagger_2(document):
        return f"Swagger {document['swagger']}"
    if kind == "jsonschema":
        schema_uri = document.get("$schema")
        return f"JSON Schema ({schema_uri})" if isinstance(schema_uri, str) else "JSON Schema"
    return f"{'OpenAPI' if kind == 'openapi' else 'AsyncAPI'} {document.get(kind)}"


@dataclass(frozen=True, slots=True)
class _Dialect:
    """How generation reads the schemas of one document: the formats it maps, and the version-dependent keywords.

    ``ref_siblings`` is whether keywords beside ``$ref`` apply, ``nullable_keyword`` whether ``nullable`` is the
    document's keyword for null (OpenAPI 3.0 and AsyncAPI 2), ``openapi_32`` whether a path item may hold a ``query``
    operation and ``additionalOperations`` (OpenAPI 3.2). ``ref_siblings_as_json_schema`` is whether keywords beside
    ``$ref`` apply where the document is read as JSON Schema, as the allOf and validator readers read every document
    without --read-schema-version-per-document.
    """

    data_formats: Mapping[str, Mapping[str, Any]]
    ref_siblings: bool
    nullable_keyword: bool
    openapi_32: bool
    ref_siblings_as_json_schema: bool


def _dialect(document: Mapping[str, Any], kind: SchemaKind) -> _Dialect:
    """Return how generation reads a document, from its declared or detected version, as the parsers decide it."""
    from datamodel_code_generator.parser.schema_version import (  # noqa: PLC0415
        OpenAPISchemaFeatures,
        document_dialect,
        get_data_formats,
    )

    features = document_dialect(dict(document), kind).features
    spec = features if isinstance(features, OpenAPISchemaFeatures) else OpenAPISchemaFeatures()
    return _Dialect(
        get_data_formats(is_openapi=True),
        features.ref_sibling_keywords,
        spec.nullable_keyword,
        spec.media_item_schema,
        document_dialect(dict(document), "jsonschema").features.ref_sibling_keywords,
    )


class _Walker:
    """Collect the counts of one document in a single pass over its named schemas."""

    def __init__(self, document: Mapping[str, Any], refs: Mapping[tuple[str, ...], str], dialect: _Dialect) -> None:
        self.document = document
        self.refs = refs
        self.dialect = dialect
        self.counts: Counter[str] = Counter()
        self.formats: Counter[str] = Counter()
        self.name_parents: defaultdict[str, set[str]] = defaultdict(set)
        self.object_name_parents: defaultdict[str, set[str]] = defaultdict(set)
        self.enum_name_parents: defaultdict[str, set[str]] = defaultdict(set)
        self.inline_titles: Counter[str] = Counter()
        self.shape_ids: dict[object, int] = {}
        self.object_shapes: Counter[int] = Counter()
        self.enum_shapes: Counter[int] = Counter()
        self.references: defaultdict[str, set[str]] = defaultdict(set)
        self.variant_tags: defaultdict[tuple[str, str], set[frozenset[str]]] = defaultdict(set)
        self.component_keys = frozenset(refs.values())
        self.max_depth = 0
        self.converted_components: list[tuple[str, Any]] = []
        self.converted_definitions: Mapping[str, Any] | None = None
        self.converted_contents: set[object] = set()

    def shape(self, node: object) -> int:
        """Return an interned id of a schema's structure, ignoring documentation keywords."""
        key: object = ("v", type(node).__name__, repr(node))
        if isinstance(node, dict):
            key = tuple(
                (name, self.shape(value))
                for name, value in sorted(node.items(), key=lambda item: str(item[0]))
                if (text := str(name)) not in _SHAPE_IGNORED_KEYWORDS and not text.startswith("x-")
            )
        elif isinstance(node, list):
            key = ("l", *(self.shape(value) for value in node))
        return self.shape_ids.setdefault(key, len(self.shape_ids))

    def count_validation_keywords(self, node: Mapping[str, Any]) -> None:
        """Count the uniqueItems, patternProperties and multipleOf keywords of a schema."""
        counts = self.counts
        counts["unique_items"] += node.get("uniqueItems") is True
        counts["pattern_properties"] += isinstance(patterns := node.get("patternProperties"), dict) and bool(patterns)
        counts["unmodeled_pattern_properties"] += _unmodeled_pattern_properties(node)
        counts["multiple_of"] += json_number(node.get("multipleOf"))

    def count_keywords(self, node: Mapping[str, Any], *, at_property: bool = False) -> None:
        """Count a one-value enum, an enum beside a const, the validation keywords, a redundant constraint and a format.

        A format counts when generation maps it to a type for one of the types the schema declares. Every schema is
        counted here: a named one, an inline one, and the root of a JSON Schema document.
        """
        counts = self.counts
        counts["redundant_constraints"] += _redundant_constraint(node, at_property=at_property)
        values = node.get("enum")
        counts["single_value_enums"] += isinstance(values, list) and len(values) == 1 and "const" not in node
        counts["enums_beside_const"] += isinstance(values, list) and "const" in node
        self.count_validation_keywords(node)
        counts["nullable_keywords"] += self.dialect.nullable_keyword and node.get("nullable") is True
        counts["boolean_exclusive_bounds"] += (
            node.get("exclusiveMinimum") is True or node.get("exclusiveMaximum") is True
        )
        types = _types(node)
        counts["coercible_scalars"] += not types.isdisjoint(_COERCIBLE_TYPES)
        counts["number_or_boolean_unions"] += types | _member_types(node) >= _NUMBER_OR_BOOLEAN
        if isinstance(format_ := node.get("format"), str) and any(
            format_ in self.dialect.data_formats.get(name, ()) for name in types
        ):
            self.formats[format_] += 1

    def count_reference(self, node: Mapping[str, Any], component: str) -> bool:
        """Record a reference and count the validation keywords beside it where they apply; return whether it is one."""
        if not self.record_reference(node, component):
            return False
        if self.dialect.ref_siblings:
            self.count_validation_keywords(node)
            self.counts["ref_siblings_read_as_draft_07"] += not self.dialect.ref_siblings_as_json_schema and any(
                str(keyword) not in _REF_ANNOTATION_KEYWORDS and not str(keyword).startswith("x-") for keyword in node
            )
        return True

    def record_reference(self, node: Mapping[str, Any], component: str) -> bool:
        """Record a reference to a named schema; return whether the node is a reference."""
        if not isinstance(ref := node.get("$ref"), str):
            return False
        if (tokens := _local_tokens(ref)) is not None and (target := self.refs.get(tokens)) is not None:
            self.references[component].add(target)
        return True

    def walk_named(self, key: str, node: object) -> bool:
        """Walk one named schema; the schema itself is the first parent model. Return whether it was walked.

        Subschemas reached without a property (array items, union branches, allOf parts) are named after the
        schema itself, so they get an empty name and do not count as names shared with other parents. A named schema
        of a converted document that generation merges into one walked before (``merges_converted``) is not walked.
        """
        if isinstance(node, _ConvertedDocument):
            return self.walk_converted(key, node)
        if self.merges_converted(key, node):
            return False
        if isinstance(node, dict) and not self.count_reference(node, key):
            self.count_keywords(node)
            self.counts["untyped_const_roots"] += _untyped_const_root(node)
            self.walk_children(node, parent=key, name="", depth=0, component=key)
        return True

    def walk_converted(self, key: str, document: _ConvertedDocument) -> bool:
        """Walk a converted document as generation parses it: its root as the named schema, then the schemas it uses.

        Its references are read in the document alone; the definitions walked are named schemas beside the components,
        kept apart from those of the other documents and from components of the same name, as generation names them,
        unless generation merges them (``merges_converted``). Return whether the root was walked.
        """
        definitions = definition_schemas(document)
        walker = copy(self)
        walker.document = document
        walker.refs = _component_refs("jsonschema", definitions)
        walker.component_keys = frozenset(definitions)
        walker.references = defaultdict(set)
        walker.converted_definitions = definitions
        root = {name: value for name, value in document.items() if name not in DEFINITION_KEYS and name != "$schema"}
        if not walker.walk_named(key, root):
            return False
        self.converted_components.extend(_walk_components(walker, definitions, [key]).items())
        self.max_depth = max(self.max_depth, walker.max_depth)
        return True

    def merges_converted(self, key: str, node: object) -> bool:
        """Return whether generation merges a named schema of a converted document into one walked before.

        It does where the earlier one has the same name and content, and the schemas each references, read in its own
        document, have the same names and contents: ``delete_duplicate_models`` merges equal models whose references
        match, so the Avro schemas of two AsyncAPI documents that define a type alike give one class. A schema of no
        converted document is never merged.
        """
        if (definitions := self.converted_definitions) is None:
            return False
        targets = partial(_reference_targets, self.refs)
        names = reach(targets(node), lambda name: targets(definitions[name]))
        content = (key, _content(node), frozenset((name, _content(definitions[name])) for name in names))
        if content in self.converted_contents:
            return True
        self.converted_contents.add(content)
        return False

    def record_name(self, name: str, parent: str, parents: defaultdict[str, set[str]]) -> None:
        """Record the parent of an inline model named after a property."""
        if name:
            self.name_parents[name].add(parent)
            parents[name].add(parent)

    def walk(
        self, node: object, *, parent: str, name: str, depth: int, component: str, at_property: bool = False
    ) -> None:
        """Walk one inline schema reached under a parent model through a property (``at_property``) or keyword."""
        if not isinstance(node, dict) or _is_null(node) or self.count_reference(node, component):
            return
        self.count_keywords(node, at_property=at_property)
        if _is_enum(node):
            self.counts["inline_enums"] += 1
            self.record_name(name, parent, self.enum_name_parents)
            self.enum_shapes[self.shape(node)] += 1
        if _is_object(node):
            self.counts["inline_objects"] += 1
            self.record_name(name, parent, self.object_name_parents)
            self.object_shapes[self.shape(node)] += 1
            if title := _title(node):
                self.counts["inline_titled_objects"] += 1
                self.inline_titles[title] += 1
            depth += 1
            self.max_depth = max(self.max_depth, depth)
            parent = f"{parent}/{name}"
        self.walk_children(node, parent=parent, name=name, depth=depth, component=component)

    def walk_children(self, node: Mapping[str, Any], *, parent: str, name: str, depth: int, component: str) -> None:
        """Walk the subschemas of one schema object."""
        self.counts["one_member_sites"] += self.is_read_as_its_member(node)
        if not self.dialect.ref_siblings and isinstance(members := node.get("allOf"), list):
            self.counts["property_counts_beside_ignored_ref"] += sum(
                isinstance(member, dict) and "$ref" in member and not member.keys().isdisjoint(_PROPERTY_COUNTS)
                for member in members
            )
        for keyword in _SCHEMA_MAP_KEYWORDS:
            for member_name, member in as_mapping(node.get(keyword)).items():
                self.walk(
                    member,
                    parent=parent,
                    name=normalize_name(str(member_name)),
                    depth=depth,
                    component=component,
                    at_property=keyword == "properties",
                )
        for keyword in ("oneOf", "anyOf"):
            if isinstance(branches := node.get(keyword), list):
                self.count_variants(node, [branch for branch in branches if isinstance(branch, dict)])
        for member in _subschemas(node):
            self.walk(member, parent=parent, name=name, depth=depth, component=component)

    def count_variants(self, node: Mapping[str, Any], branches: list[dict[str, Any]]) -> None:
        """Count one oneOf/anyOf: its inline variants, and the literal tags and keys that could name them."""
        real = [branch for branch in branches if not _is_null(branch)]
        if len(real) > 1:
            self.counts["unions"] += 1
            self.counts["discriminated_unions"] += "discriminator" in node
            for branch in real:
                if "$ref" in branch:
                    continue
                self.counts["inline_union_variants"] += 1
                self.counts["parent_copy_union_branches"] += self.copies_parent(node, branch)
                self.counts["inline_titled_union_variants"] += bool(_title(branch))
                is_object = _is_object(branch) or isinstance(branch.get("allOf"), list)
                self.counts["inline_object_union_variants" if is_object else "inline_scalar_union_variants"] += 1
        self.count_tags([branch for branch in branches if "$ref" not in branch])
        self.record_variant_tags(node, branches)

    def record_variant_tags(self, node: Mapping[str, Any], branches: list[dict[str, Any]]) -> None:
        """Record the tags a discriminated union gives each named variant it lists, by variant and tag property.

        A variant takes the keys of the discriminator mapping that name it, or else its schema name.
        """
        discriminator = as_mapping(node.get("discriminator"))
        if not isinstance(tag_property := discriminator.get("propertyName"), str):
            return
        mapped: defaultdict[str, set[str]] = defaultdict(set)
        for tag, target in as_mapping(discriminator.get("mapping")).items():
            if (variant := self.variant_key(target)) is not None:
                mapped[variant].add(str(tag))
        for branch in branches:
            if (variant := self.variant_key(branch.get("$ref"))) is not None:
                self.variant_tags[variant, tag_property].add(frozenset(mapped.get(variant) or {variant}))

    def variant_key(self, target: object) -> str | None:
        """Return the named schema a ``$ref`` or a discriminator mapping value names, a bare schema name too."""
        if (tokens := _local_tokens(target)) is not None:
            return self.refs.get(tokens)
        return target if isinstance(target, str) and target in self.component_keys else None

    def count_tags(self, branches: list[dict[str, Any]]) -> None:
        """Count inline branches named by a distinct literal tag or a single required key, as generation names them."""
        values: defaultdict[str, list[str]] = defaultdict(list)
        for branch in branches:
            for name, (_, value) in self.tags(branch).items():
                values[name].append(json.dumps(value, sort_keys=True))
        distinct = {name for name, items in values.items() if len(set(items)) == len(items)}
        for branch in branches:
            if not isinstance(properties := branch.get("properties"), dict):
                self.counts["tagged_behind_ref"] += self.tagged_behind_ref(branch)
                continue
            if forms := {form for name, (form, _) in self.tags(branch).items() if name in distinct}:
                self.counts["inline_tagged_union_branches"] += 1
                self.counts["single_value_enum_union_branches"] += forms == {"enum"}
            else:
                self.counts["tagged_behind_ref"] += self.tagged_behind_ref(branch)
            if len(properties) == 1 and "oneOf" not in branch and "anyOf" not in branch:
                self.counts["single_key_union_branches"] += 1
                ((key, value),) = properties.items()
                self.counts["single_key_required_open"] += (
                    key in (branch.get("required") or ()) and _single_literal(value) is None
                )

    @staticmethod
    def copies_parent(node: Mapping[str, Any], branch: Mapping[str, Any]) -> bool:
        """Return whether a branch only constrains properties of the object that holds the union.

        Generation copies the holder's properties into a model for each such branch.
        """
        parent_properties = as_mapping(node.get("properties"))
        properties = branch.get("properties", {})
        return (
            _is_object(node)
            and branch.keys() <= _CONSTRAINT_ONLY_KEYWORDS
            and ("required" in branch or "properties" in branch)
            and isinstance(properties, dict)
            and all(value is True or value == {} or name in parent_properties for name, value in properties.items())
        )

    @staticmethod
    def tags(branch: Mapping[str, Any]) -> dict[str, tuple[str, object]]:
        """Return the literal tag properties declared directly on one schema."""
        return {
            name: literal
            for name, value in as_mapping(branch.get("properties")).items()
            if (literal := _single_literal(value)) is not None
        }

    def is_read_as_its_member(self, node: Mapping[str, object]) -> bool:
        """Return whether ``--read-one-member-combinators-as-their-member`` reads the schema as its one member.

        The form is the parser's: ``JsonSchemaObject.one_combinator_member`` names the combinator and its member, and
        a site whose member is a ``$ref`` the option keeps the combinator of
        (``JsonSchemaObject.keeps_combinator_as_ref_member``: a ``false`` or model target, value keywords beside the
        ``$ref``, ``nullable`` only beside the combinator) is not counted. A ``$ref`` that names no local schema is
        counted. A schema that does not validate as a schema object is read as nothing.
        """
        schema_object = _schema_object_type()
        try:
            site = schema_object.model_validate(node)
            if (found := site.one_combinator_member) is None:
                return False
            if (member := found[1]) is None or member.ref is None:
                return True
            if (target := self._local_target(member.ref)) is not False and not isinstance(target, dict):
                return True
            holder = {key: value for key, value in node.items() if key not in {"allOf", "anyOf", "oneOf"}}
            return not member.keeps_combinator_as_ref_member(
                schema_object.model_validate(holder),
                schema_object.model_validate(target)
                if isinstance(target, dict)
                else schema_object(is_boolean_schema_false=True),
                target_is_model=self._requires_model(target),
            )
        except ValidationError:
            return False

    def _local_target(self, ref: object) -> object:
        """Return the node a local reference names, following a reference that names a reference."""
        target = _resolve_local(self.document, ref)
        for _ in range(_TAG_REFERENCE_DEPTH):
            if not (isinstance(target, dict) and "$ref" in target and len(target) == 1):
                break
            target = _resolve_local(self.document, target["$ref"])
        return target

    def _requires_model(self, node: object, depth: int = 0) -> bool:
        """Return whether a schema describes a model-shaped object, as ``allof_requires_model_type`` reads it.

        A local ``$ref`` is read as its target; one that names no local schema is no model here.
        """
        if depth > _TAG_REFERENCE_DEPTH or not isinstance(node, dict):
            return False
        if "$ref" in node:
            return self._requires_shape(_resolve_local(self.document, node["$ref"]), depth + 1)
        return self._requires_shape(node, depth) or any(
            self._requires_model(member, depth + 1)
            for keyword in ("allOf", "anyOf", "oneOf")
            if isinstance(members := node.get(keyword), list)
            for member in members
        )

    def _requires_shape(self, node: object, depth: int) -> bool:
        """Return whether the schema ``node``, read through its references, has the shape of a model."""
        if depth > _TAG_REFERENCE_DEPTH or not isinstance(node, dict):
            return False
        if "$ref" in node:
            return self._requires_shape(_resolve_local(self.document, node["$ref"]), depth + 1)
        try:
            return _schema_object_type().model_validate(node).has_model_shape
        except ValidationError:
            return False

    def tagged_behind_ref(self, branch: Mapping[str, Any], depth: int = 0) -> bool:
        """Return whether a schema the branch references or merges through allOf declares a literal tag."""
        if depth > _TAG_REFERENCE_DEPTH:
            return False
        groups = [branch.get("allOf")]
        if isinstance(target := _resolve_local(self.document, branch.get("$ref")), dict):
            if self.tags(target):
                return True
            groups.append(target.get("allOf"))
        return any(
            isinstance(member, dict) and (bool(self.tags(member)) or self.tagged_behind_ref(member, depth + 1))
            for group in groups
            if isinstance(group, list)
            for member in group
        )


def _reachable(start: str, edges: Mapping[str, set[str]]) -> set[str]:
    return set(reach(edges.get(start, ()), lambda target: edges.get(target, ())))


def _reference_cycles(references: Mapping[str, set[str]]) -> int:
    """Count groups of two or more dotted-key namespaces whose schemas reference each other in a cycle."""
    edges: defaultdict[str, set[str]] = defaultdict(set)
    for source, targets in references.items():
        edges[_module(source)].update(_module(target) for target in targets)
    reach = {module: _reachable(module, edges) for module in edges}
    groups = {
        frozenset({module, *(other for other in reach[module] if module in reach.get(other, ()))}) for module in reach
    }
    return sum(len(group) > 1 for group in groups)


def _count_titles(counts: Counter[str], titles: Sequence[tuple[str, str]], keys: AbstractSet[str]) -> Counter[str]:
    """Count component titles, (key, title) pairs, that collide or repeat the normalized ``keys``; return the shared."""
    groups = Counter(normalize_name(title) for _, title in titles)
    shared = {title: count for title, count in groups.items() if count > 1}
    counts["titled_components"] = len(titles)
    counts["component_title_duplicate_groups"] = len(shared)
    counts["component_titles_in_duplicate_groups"] = sum(shared.values())
    counts["component_titles_equal_own_key"] = sum(
        normalize_name(title) == normalize_name(key) for key, title in titles
    )
    counts["component_titles_equal_other_key"] = sum(
        (normalized := normalize_name(title)) != normalize_name(key) and normalized in keys for key, title in titles
    )
    return Counter({title: shared[normalize_name(title)] for _, title in titles if normalize_name(title) in shared})


def _count_names(counts: Counter[str], walker: _Walker, keys: AbstractSet[str]) -> Counter[str]:
    """Count inline model names shared by parents or taken by the normalized component ``keys``; return the shared."""
    shared = Counter({name: len(parents) for name, parents in walker.name_parents.items() if len(parents) > 1})
    counts["shared_inline_names"] = len(shared)
    counts["shared_inline_object_names"] = sum(len(parents) > 1 for parents in walker.object_name_parents.values())
    counts["shared_inline_enum_names"] = sum(len(parents) > 1 for parents in walker.enum_name_parents.values())
    counts["inline_names_equal_component"] = sum(name in keys for name in walker.name_parents)
    for repeats, shapes, groups in (
        ("duplicate_inline_objects", walker.object_shapes, "duplicate_inline_shapes"),
        ("duplicate_inline_enums", walker.enum_shapes, "duplicate_inline_enum_shapes"),
    ):
        repeated = [count for count in shapes.values() if count > 1]
        counts[repeats] = sum(repeated)
        counts[groups] = len(repeated)
    return shared


def _walk_components(
    walker: _Walker, components: Mapping[str, Any], roots: Iterable[str] | None, selected: Iterable[str] = ()
) -> dict[str, Any]:
    """Walk the named schemas generation emits: all of them, or the selected ones and those the roots reference."""
    pending = (
        sorted(components)
        if roots is None
        else sorted({*selected, *(target for root in roots for target in walker.references[root])})
    )
    walked: dict[str, Any] = {}

    def visit(key: str) -> list[str]:
        if walker.walk_named(key, node := components[key]):
            walked[key] = node
        return sorted(walker.references[key] - walked.keys())

    reach(pending, visit)
    return dict(sorted(walked.items()))


def measure_signals(
    document: Mapping[str, Any],
    kind: SchemaKind,
    *,
    openapi_scopes: AbstractSet[str],
    include: Mapping[str, Sequence[str]],
    paths: _PathsOptions,
) -> Signals:
    """Measure the naming-relevant signals of one OpenAPI, AsyncAPI, or JSON Schema document.

    For OpenAPI, the scopes select what is measured as generation would emit it: component schemas with the schemas
    scope (otherwise only those the operations reference), and request, response, and parameter schemas with the
    path scopes. ``include`` holds the patterns that filter a scope by its name: those of ``--openapi-include-paths``
    under ``paths`` and those of ``--openapi-include-schemas`` under ``schemas``, which keep only the component schemas
    they select and those the operations reference. ``paths`` holds ``--skip-path-extension-keys`` and
    ``--include-path-parameters``; the parameters measured are those the scope's walk reads.
    """
    whole = kind != "openapi" or bool({"schemas", "api"} & openapi_scopes)
    all_components = _components(document, kind, read=whole)
    walker = _Walker(document, _component_refs(kind, all_components), _dialect(document, kind))
    counts = walker.counts
    extra: list[tuple[str, object]] = []
    operations: list[tuple[str, str, Any]] = []
    if kind == "openapi":
        operations = _scope_operations(
            document,
            openapi_scopes,
            include.get("paths", ()),
            openapi_32=walker.dialect.openapi_32,
            skip_extension_keys=paths.skip_path_extension_keys,
        )
        extra = list(
            _operation_schemas(
                document,
                openapi_scopes,
                operations,
                _Reads(
                    (lambda parameter: ignored_header_parameter(parameter) is None)
                    if (api := "api" in openapi_scopes)
                    else lambda parameter: paths_scope_reads(
                        parameter.get("in"),
                        path_parameters=paths.include_path_parameters,
                        querystring=walker.dialect.openapi_32,
                    ),
                    api=api,
                    openapi_32=walker.dialect.openapi_32,
                ),
            )
        )
        counts["inline_object_bodies"] = _inline_object_bodies(
            document, openapi_scopes, operations, openapi_32=walker.dialect.openapi_32
        )
    elif kind == "asyncapi":
        extra = list(_message_schemas(document))
    for key, node in extra:
        walker.walk_named(key, node)
    components = sorted(
        [
            *_walk_components(
                walker,
                all_components,
                None if whole and not (kind == "openapi" and include.get("schemas")) else [key for key, _ in extra],
                [key for key in all_components if whole and name_selected(key, include.get("schemas"))],
            ).items(),
            *walker.converted_components,
        ],
        key=itemgetter(0),
    )
    named = [(key, node) for key, node in components if isinstance(node, dict)]
    counts["component_enums"] = sum(_is_enum(node) for _, node in named)
    titles = [(key, title) for key, node in named if (title := _title(node))]
    root_title = ""
    if kind == "jsonschema":
        root = {key: value for key, value in document.items() if key not in DEFINITION_KEYS}
        walker.count_keywords(root)
        counts["untyped_const_roots"] += _untyped_const_root(root)
        walker.walk_children(root, parent="#", name="", depth=0, component="")
        counts["root_is_object"] = _is_object(root) or root.get("type") == "object"
        root_title = _title(root)
        counts["root_title_words"] = len(root_title.split())
    counts["operations"] = _count_operations(document, kind, openapi_scopes, operations)
    counts["components"] = len(components)
    counts["all_enums"] = counts["inline_enums"] + counts["component_enums"]
    counts["max_inline_depth"] = walker.max_depth
    counts["variants_with_differing_tags"] = len({
        variant for (variant, _), tags in walker.variant_tags.items() if len(tags) > 1
    })
    keys = {normalize_name(key) for key, _ in components}
    shared_names = _count_names(counts, walker, keys)
    shared_titles = _count_titles(counts, titles, keys)
    counts["inline_title_max_repeat"] = max(walker.inline_titles.values(), default=0)
    dotted = [key for key, _ in components if "." in key]
    counts["dotted_keys"] = len(dotted)
    counts["dotted_key_namespaces"] = len({_module(key) for key in dotted})
    counts["dotted_namespace_reference_cycles"] = _reference_cycles(walker.references) if dotted else 0
    counts["formats"] = walker.formats.total()
    counts["integer_range_formats"] = sum(walker.formats[name] for name in _INTEGER_RANGE_FORMATS)
    counts["formats_needing_extras"] = sum(walker.formats[name] for name in _FORMATS_NEEDING_EXTRAS)
    counts["decimal_formats"] = walker.formats["decimal"]
    counts["estimated_models"] = (
        counts["components"] + counts["inline_objects"] + counts["inline_enums"] + counts["inline_union_variants"]
    )
    return Signals(
        counts={name: int(counts[name]) for name in sorted(SIGNAL_NAMES)},
        facts={
            "schema": _schema_label(document, kind),
            "scopes": ", ".join(sorted(openapi_scopes)) if kind == "openapi" else "",
            "shared_inline_name_examples": _example_text(shared_names),
            "inline_title_examples": _example_text(walker.inline_titles),
            "duplicate_title_examples": _example_text(shared_titles),
            "key_style": "".join(
                f"{style} ({count} of {len(components)})"
                for style, count in Counter(_key_style(key) for key, _ in components).most_common(1)
            ),
            "root_title": root_title,
            "format_examples": _example_text(walker.formats),
        },
        component_names=frozenset(
            normalize_name(key) for key in (*all_components, *(key for key, _ in walker.converted_components))
        ),
    )
