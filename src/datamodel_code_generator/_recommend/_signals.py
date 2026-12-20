"""Schema signals for option recommendations: one walk over the loaded schema document."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass, replace
from functools import partial
from operator import itemgetter
from typing import TYPE_CHECKING, Any, Literal, TypeAlias, cast, get_args

from pydantic import ValidationError

from datamodel_code_generator._constraint_applicability import (
    LENGTH_KEYWORDS,
    NUMBER_BOUND_KEYWORDS,
    NUMBER_KEYWORDS,
    json_number,
)
from datamodel_code_generator._document_reader import CHANNEL_OPERATIONS, as_mapping, descend, string_keys
from datamodel_code_generator._graph import reach
from datamodel_code_generator._json_pointer import reference_tokens
from datamodel_code_generator._json_schema import (
    DEFINITION_KEYS,
    SCHEMA_VALUE_SHAPES,
    declared_types,
    json_nodes,
    schema_positions,
)
from datamodel_code_generator._openapi_objects import item_schema_array
from datamodel_code_generator._openapi_paths import OPERATION_METHODS
from datamodel_code_generator._source import is_swagger_2

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from datamodel_code_generator._parsed_roots import ParsedRoot
    from datamodel_code_generator._source import YamlValue
    from datamodel_code_generator.parser.jsonschema import JsonSchemaObject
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
_ParsedSchemas: TypeAlias = tuple[
    list[tuple[str, object, bool]], dict[str, Any], list[tuple[tuple[str, ...], object]], dict[tuple[str, ...], str]
]
SIGNAL_NAMES: frozenset[str] = frozenset(get_args(SignalName))
FACT_NAMES: frozenset[str] = frozenset(get_args(FactName))
_COMPONENT_SCHEMAS = ("components", "schemas")
_DECLARED_ROLES = frozenset({"declared", "avro"})
_COMPONENT_ROLES = _DECLARED_ROLES | {"schema", "target"}
_PATH_OPERATION_TOKENS = 4
"""The most tokens of an operation of a path item ``paths`` holds: the path, additionalOperations and the name."""
_SCHEMA_MAP_KEYWORDS = schema_positions("applicator", shapes=("map",), without=("dependencies",))
_SUBSCHEMA_KEYWORDS = schema_positions("applicator", shapes=SCHEMA_VALUE_SHAPES, without=("extends",))
_WALKED_KEYWORDS = frozenset({*_SCHEMA_MAP_KEYWORDS, *_SUBSCHEMA_KEYWORDS})
_LITERAL_CHECKED_KEYWORDS = NUMBER_KEYWORDS | LENGTH_KEYWORDS
_SHAPE_IGNORED_KEYWORDS = frozenset({"description", "title", "example", "examples", "$comment"})
_REF_ANNOTATION_KEYWORDS = _SHAPE_IGNORED_KEYWORDS | {
    "$ref",
    "summary",
    "default",
    "deprecated",
    "readOnly",
    "writeOnly",
}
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
    """Counts and example texts measured on one schema document, and the normalized names of its schemas.

    ``error`` is why the generation of the configuration failed, empty when it ran. The counts are then those of the
    generation with ``preset``, or, where that is empty, the ones that read the parser's record of a generation are
    missing from ``counts``.
    """

    counts: Mapping[str, int]
    facts: Mapping[str, str]
    component_names: frozenset[str] = frozenset()
    error: str = ""
    preset: str = ""


def normalize_name(name: str) -> str:
    return _NORMALIZE.sub("", name.lower())


def _module(key: str) -> str:
    return key.rpartition(".")[0]


def _is_object(node: Mapping[str, Any]) -> bool:
    return isinstance(properties := node.get("properties"), dict) and bool(properties)


def _holds_model(node: object) -> bool:
    """Return whether the schema is a reference or an object, or combines any."""
    part = as_mapping(node)
    members = (part.get(keyword) for keyword in ("allOf", "anyOf", "oneOf"))
    return "$ref" in part or _is_object(part) or any(isinstance(m, list) and any(map(_holds_model, m)) for m in members)


def _merges_models(node: object) -> bool:
    """Return whether the schema is an allOf of two or more members with a model, which gets a model of its own."""
    return isinstance(members := as_mapping(node).get("allOf"), list) and sum(map(_holds_model, members)) > 1


def _is_enum(node: Mapping[str, Any]) -> bool:
    return isinstance(values := node.get("enum"), list) and any(value is not None for value in values)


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
    return frozenset(declared_types(node.get("type")))


def _member_types(node: Mapping[str, object]) -> frozenset[str]:
    return frozenset(
        name
        for keyword in ("anyOf", "oneOf")
        if isinstance(members := node.get(keyword), list)
        for member in members
        if isinstance(member, dict)
        for name in _types(member)
    )


def _title(node: Mapping[str, Any]) -> str:
    return title.strip() if isinstance(title := node.get("title"), str) else ""


def _subschemas(node: Mapping[str, Any]) -> Iterator[object]:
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
    return reference_tokens(ref[1:]) if isinstance(ref, str) and (ref == "#" or ref.startswith("#/")) else None


def _resolve_local(document: Mapping[str, Any], ref: object) -> object:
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
    if isinstance(node, dict):
        ref = {"$ref": value.rpartition("/")[2]} if isinstance(value := node.get("$ref"), str) else {}
        return frozenset((str(name), _content(value)) for name, value in {**node, **ref}.items())
    if isinstance(node, list):
        return tuple(map(_content, node))
    return type(node).__name__, repr(node)


class _ConvertedDocument(dict[str, Any]):  # noqa: FURB189
    """A JSON Schema converted from an AsyncAPI schema in another format, whose references name its schemas."""

    home: tuple[str, ...] = ()
    """The pointer tokens the parser keeps it at in the AsyncAPI document, which its references start with."""


def definition_schemas(document: Mapping[str, Any]) -> dict[str, Any]:
    """Return the schemas of ``$defs`` and ``definitions`` by the text of their keys, as generation names them."""
    return {str(key): value for keyword in DEFINITION_KEYS for key, value in as_mapping(document.get(keyword)).items()}


def _components(document: Mapping[str, Any], kind: SchemaKind) -> dict[str, Any]:
    """Return the named schemas of a document: $defs and definitions, or components/schemas.

    A definition or an OpenAPI component is named by the text of its key, as generation names it (OpenAPI generation
    refuses a key that is no string where it reads the component); the name of an AsyncAPI component must be a string,
    and generation ends in an error at a key that is not.
    """
    if kind == "jsonschema":
        return definition_schemas(document)
    schemas = as_mapping(as_mapping(document.get("components")).get("schemas"))
    if kind == "asyncapi":
        string_keys(schemas, "name", lambda key: ["#/components/schemas", str(key)])
    return {str(key): value for key, value in schemas.items()}


def _component_refs(kind: SchemaKind, components: Iterable[str]) -> dict[tuple[str, ...], str]:
    prefixes = (("$defs",), ("definitions",)) if kind == "jsonschema" else (("components", "schemas"),)
    return {(*prefix, key): key for key in components for prefix in prefixes}


def _recorded_nodes(
    document: Mapping[str, Any], parsed: Iterable[ParsedRoot]
) -> Iterator[tuple[str, tuple[str, ...], tuple[str, ...], YamlValue]]:
    """Yield the role, tokens, model key and node of each schema of the document the parser recorded.

    A schema of another document is left out, and so is the parse of one that the AsyncAPI walk declares. The schema the
    walk declares inside a component, as its Multi Format Schema Object holds it, is that component; a reference to a
    `schema` member of any other component names a schema of its own.
    """
    main = next(location.document for role, location, *_ in parsed if role == "document")
    declared = {location for role, location, *_ in parsed if role in _DECLARED_ROLES}
    for role, location, key, converted in parsed:
        if location.document != main or (role == "schema" and location in declared):
            continue
        tokens = location.tokens
        node = descend(cast("Any", document), tokens, "canonical") if converted is None else converted
        if location in declared and tokens[:2] == _COMPONENT_SCHEMAS and tokens[3:] == ("schema",):
            tokens = tokens[:3]
        if role == "avro":
            node = _ConvertedDocument(as_mapping(node))
            node.home = key[-2].removeprefix("#/"), key[-1]
        yield role, tokens, key, node


def _parsed_schemas(
    document: Mapping[str, Any], parsed: Iterable[ParsedRoot], kind: SchemaKind, *, api: bool, parameter_models: bool
) -> tuple[_ParsedSchemas, int, int]:
    """Return what a generation parses, by the parser's record (``parsed_roots_recorded``).

    The schemas beside the components come first, as the walk reads them, each place once (the places a YAML alias gives
    one schema are places of their own), in the order generation first parses it. An ``itemSchema`` is the array of its
    items generation parses (``item_schema_array``). The paths scope reads the parameters of an operation as the
    properties of one object, named by the parameter, which is a model with ``parameter_models``; the api scope names
    each parameter or header by its path whatever the naming strategy, so each is a member of its own with no property
    name. Then come the components generation
    parses, each as first recorded, since a reference to a Multi Format Schema Object names that object, not the schema
    it holds; the schemas it names like a component, by the last of their tokens: the target of a reference such as
    ``#/x-value`` and a definition of an XML Schema or Protocol Buffers schema; the paths and webhooks bodies whose
    model ``--openapi-as-definitions paths-bodies`` changes; and the operations of the api scope's walk held by
    ``paths``: a path item there, then a method or an additional operation and its name. Last, each place beside the
    components with the name of its model, the last of its tokens.
    """
    roots: list[tuple[str, object, bool]] = []
    parameters: dict[tuple[str, ...], dict[str, object]] = {}
    emitted: dict[str, Any] = {}
    named: list[tuple[tuple[str, ...], object]] = []
    places: dict[tuple[str, ...], str] = {}
    bodies = operations = 0
    for role, tokens, key, node in _recorded_nodes(document, parsed):
        bodies += role == "body" and isinstance(node, dict) and _is_inline_object_body(node)
        operations += role == "operation" and tokens[:1] == ("paths",) and len(tokens) <= _PATH_OPERATION_TOKENS
        if role in {"document", "operation", "const-root"} or node is None:
            continue
        if kind != "jsonschema" and role in _COMPONENT_ROLES and tokens[:-1] == _COMPONENT_SCHEMAS:
            emitted.setdefault(tokens[-1], node)
            continue
        if tokens in places:
            continue
        places[tokens] = "".join(tokens[-1:])
        if role == "target" or (role == "declared" and tokens[-3:-1] == _COMPONENT_SCHEMAS):
            named.append((tokens, node))
        elif role != "parameter" or api:
            written = role in _COMPONENT_ROLES or "$ref" not in as_mapping(node)
            roots.append((f"{role} {len(roots)}", _as_walked(role, node), written))
        elif (model := tuple(key[:-1])) in parameters:
            parameters[model][key[-1]] = node
        else:
            parameters[model] = {key[-1]: node}
            schema = {"type": "object", "properties": parameters[model]}
            roots.append((f"parameters {len(roots)}", schema, parameter_models))
    return (roots, emitted, named, places), bodies, operations


def _as_walked(role: str, node: YamlValue) -> object:
    if role == "item":
        return item_schema_array(node)
    return (
        node
        if role in {*_COMPONENT_ROLES, "body", "request_body", "response_body"}
        else {"type": "object", "properties": {"": node}}
    )


def _schema_object_type() -> type[JsonSchemaObject]:
    from datamodel_code_generator.parser.jsonschema import JsonSchemaObject  # noqa: PLC0415

    return JsonSchemaObject


def _is_inline_object_body(schema: object) -> bool:
    """Return whether ``--openapi-as-definitions paths-bodies`` changes the model of a paths or webhooks body.

    The body is one generation parsed, so it is a valid schema.
    """
    from datamodel_code_generator.parser.openapi import is_inline_object_body, is_object_map_body  # noqa: PLC0415

    obj = _schema_object_type().model_validate(schema)
    return is_inline_object_body(obj) or is_object_map_body(obj)


def _count_operations(document: Mapping[str, Any], kind: SchemaKind) -> int:
    """Count the methods of every key of OpenAPI ``paths``, a key that is no string included, or AsyncAPI operations.

    AsyncAPI counts its channel and top-level operations.
    """
    if kind == "openapi":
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
        self.walked: set[int] = set()
        self.inline_models: set[int] = set()
        self.other_components: list[tuple[str, Any]] = []
        self.converted_definitions: Mapping[str, Any] | None = None
        self.converted_contents: set[object] = set()

    def shape(self, node: object) -> int:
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
        if not self.record_reference(node, component):
            return False
        if self.dialect.ref_siblings:
            self.count_validation_keywords(node)
            self.counts["ref_siblings_read_as_draft_07"] += not self.dialect.ref_siblings_as_json_schema and any(
                str(keyword) not in _REF_ANNOTATION_KEYWORDS and not str(keyword).startswith("x-") for keyword in node
            )
        return True

    def record_reference(self, node: Mapping[str, Any], component: str) -> bool:
        if not isinstance(ref := node.get("$ref"), str):
            return False
        if (tokens := _local_tokens(ref)) is not None and (target := self.refs.get(tokens)) is not None:
            self.references[component].add(target)
        return True

    def walk_named(self, key: str, node: object, *, name: str = "") -> bool:
        """Walk one named schema; the schema itself is the first parent model. Return whether it was walked.

        Subschemas reached without a property (array items, union branches, allOf parts) are named after the
        schema itself, so they get an empty name and do not count as names shared with other parents. A named schema
        of a converted document that generation merges into one walked before (``merges_converted``) is not walked.
        Its references are those of ``name``, the name of its model, where that is not the key.
        """
        if isinstance(node, _ConvertedDocument):
            return self.walk_converted(key, node)
        if self.merges_converted(key, node):
            return False
        if isinstance(node, dict) and not self.count_reference(node, component := name or key):
            self.count_keywords(node)
            self.walk_children(node, parent=key, name="", depth=0, component=component)
        return True

    def walk_converted(self, key: str, document: _ConvertedDocument) -> bool:
        """Walk a converted document as generation parses it: its root as the named schema, then the schemas it uses.

        Its references are read in the document alone; the definitions walked are named schemas beside the components,
        kept apart from those of the other documents and from components of the same name, as generation names them,
        unless generation merges them (``merges_converted``). Return whether the root was walked.
        """
        definitions = as_mapping(as_mapping(document.get("components")).get("schemas"))
        container, mount = document.home
        walker = copy(self)
        walker.document = {container: {mount: document}}
        walker.refs = {(container, mount, *_COMPONENT_SCHEMAS, name): name for name in definitions}
        walker.component_keys = frozenset(definitions)
        walker.references = defaultdict(set)
        walker.converted_definitions = definitions
        root = {name: value for name, value in document.items() if name not in {"components", "$schema"}}
        if not walker.walk_named(key, root):
            return False
        self.other_components.extend(_walk_components(walker, definitions, [key]).items())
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
        if name:
            self.name_parents[name].add(parent)
            parents[name].add(parent)

    def walk(
        self, node: object, *, parent: str, name: str, depth: int, component: str, at_property: bool = False
    ) -> None:
        """Walk one inline schema reached under a parent model through a property (``at_property``) or keyword."""
        self.walked.add(id(node))
        if not isinstance(node, dict) or _is_null(node) or self.count_reference(node, component):
            return
        self.count_keywords(node, at_property=at_property)
        if _is_enum(node) or _is_object(node):
            self.inline_models.add(id(node))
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


def _walk_components(walker: _Walker, components: Mapping[str, Any], roots: Iterable[str] | None) -> dict[str, Any]:
    pending = (
        sorted(components)
        if roots is None
        else sorted({target for root in roots for target in walker.references[root]})
    )
    walked: dict[str, Any] = {}

    def visit(key: str) -> list[str]:
        if walker.walk_named(key, node := components[key]):
            walked[key] = node
        return sorted(walker.references[key] & components.keys() - walked.keys())

    reach(pending, visit)
    return dict(sorted(walked.items()))


def _walk_parsed(walker: _Walker, schemas: _ParsedSchemas, document_root: Mapping[str, Any]) -> list[tuple[str, Any]]:
    """Walk the schemas generation parses and return the components among them and those ``named`` like one, by name.

    A root that is an enum counts as an inline one, as generation writes an enum for it, and one generation writes no
    model for, such as a body that is a ``$ref``, leaves only the references of the models written for its subschemas.
    A named schema the walk already met inside the schema that holds its place, which may be a named one or the
    ``document_root`` too, is not walked again: an inline object or enum counts as that inline one, any other as a
    component. Its references still count as those of the model generation gives its name. ``places`` are the reference
    targets beside the components, and ``document_root`` is a JSON Schema document without its definitions, else empty.
    """
    roots, components, named, places = schemas
    targets = sorted((schema for schema in named if schema[0] not in walker.refs), key=lambda schema: len(schema[0]))
    walker.refs = {**walker.refs, **places}
    for key, node, written in roots:
        if isinstance(node, dict) and _is_enum(node):
            walker.walk(node, parent=key, name="", depth=0, component=key)
        else:
            walker.walk_named(key, node)
        if not written:
            models = [value for value in json_nodes(node) if id(value) in walker.inline_models or _merges_models(value)]
            walker.references[key] = {target for model in models for target in _reference_targets(walker.refs, model)}
    walked = _walk_components(walker, components, None)
    walker.count_keywords(document_root)
    walker.walk_children(document_root, parent="#", name="", depth=0, component="")
    for tokens, node in targets:
        if held := id(node) in walker.walked and (
            tokens[0] in _WALKED_KEYWORDS or any(tokens[:end] in walker.refs for end in range(1, len(tokens)))
        ):
            walker.references[tokens[-1]].update(_reference_targets(walker.refs, node))
        else:
            walker.walk_named("/".join(tokens), node, name=tokens[-1])
        if not held or id(node) not in walker.inline_models:
            walker.other_components.append((tokens[-1], node))
    return sorted([*walked.items(), *walker.other_components], key=itemgetter(0))


def _unmeasured_left_out(
    signals: Signals, parsed: Sequence[ParsedRoot] | str, kind: SchemaKind, openapi_scopes: AbstractSet[str]
) -> Signals:
    """Return the signals without the counts and facts read from the parser's record where there is none.

    That is the count of the roots whose type their const decides and, of an API document, whose walk reads only what
    generation parses, every count and fact but those of the document itself: its label, scopes and root title, and
    its operations outside the api scope.
    """
    if not isinstance(parsed, str):
        return signals
    document = {"schema", "scopes", "root_title", *(() if "api" in openapi_scopes else ("operations",))}
    unmeasured = {"untyped_const_roots"} if kind == "jsonschema" else (SIGNAL_NAMES | FACT_NAMES) - document
    return replace(
        signals,
        counts={name: count for name, count in signals.counts.items() if name not in unmeasured},
        facts={name: text for name, text in signals.facts.items() if name not in unmeasured},
    )


def measure_signals(
    document: Mapping[str, Any],
    kind: SchemaKind,
    *,
    openapi_scopes: AbstractSet[str],
    parsed: Sequence[ParsedRoot] | str,
) -> Signals:
    """Measure the naming-relevant signals of one OpenAPI, AsyncAPI, or JSON Schema document.

    ``parsed`` is the parser's record of what a generation of the configuration parses, or the generation's error.
    The roots whose type their const decides are counted from it, whether the configuration reads the const or not.
    For OpenAPI and AsyncAPI, what is measured is what the generation parses (``_parsed_schemas``): the component
    schemas, and the request, response, parameter and header schemas of the scopes, or those of the messages, traits,
    bindings and parameters. Without a record, every count read from it is left out of the counts and facts. For JSON
    Schema it is the definitions and the root, and the other schemas the record has as the target of a reference.
    """
    all_components = _components(document, kind)
    walker = _Walker(document, _component_refs(kind, all_components), _dialect(document, kind))
    counts = walker.counts
    schemas: _ParsedSchemas = [], all_components if kind == "jsonschema" else {}, [], {}
    counts["operations"] = _count_operations(document, kind)
    if not isinstance(parsed, str):
        counts["untyped_const_roots"] = len({key for role, _, key, _ in parsed if role == "const-root"})
        api = kind == "openapi" and "api" in openapi_scopes
        schemas, counts["inline_object_bodies"], operations = _parsed_schemas(
            document, parsed, kind, api=api, parameter_models="parameters" in openapi_scopes
        )
        counts["operations"] = operations if api else counts["operations"]
        if kind == "jsonschema":
            schemas = [], all_components, *schemas[2:]
    root = {key: value for key, value in document.items() if key not in DEFINITION_KEYS} if kind == "jsonschema" else {}
    components = _walk_parsed(walker, schemas, root)
    named = [(key, node) for key, node in components if isinstance(node, dict)]
    counts["component_enums"] = sum(_is_enum(node) for _, node in named)
    titles = [(key, title) for key, node in named if (title := _title(node))]
    root_title = ""
    if kind == "jsonschema":
        counts["root_is_object"] = _is_object(root) or root.get("type") == "object"
        root_title = _title(root)
        counts["root_title_words"] = len(root_title.split())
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
    return _unmeasured_left_out(
        Signals(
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
                normalize_name(key) for key in (*all_components, *(key for key, _ in walker.other_components))
            ),
        ),
        parsed,
        kind,
        openapi_scopes,
    )
