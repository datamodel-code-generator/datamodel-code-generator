"""The reference reading of the JSON Schema parser (L0/L1): reference keys, `$ref` siblings, cycles and dynamic scope.

These functions resolve what a reference names (the key of its edge in the schema graph, its spelling in the current
document and the node it reaches), load and share the schema objects references name, merge a `$ref` with its sibling
keywords into their intersection (``parser/_intersection.py``), tell whether a referenced schema reaches itself, and
resolve `$recursiveRef` and `$dynamicRef` against the dynamic scope of the model being parsed (rule DS), parsing a
referenced schema again for each scope that binds its `$dynamicAnchor` names differently.

Each function takes the parser through ``SchemaRefsHost``, which ``JsonSchemaParser`` satisfies structurally; the
concern modules above this one list it among the bases of their hosts and call these functions directly. The
methods that tests call or that other parts of the parser call stay on the parser as delegators to these functions
(``parser/jsonschema.py``), and these functions call them through the parser. Parser methods too: ``resolve_ref`` and
``_add_ref``, since functions named ``resolve_ref`` and ``add_ref`` would add to the calls the generation observer
counts; ``_warn_unsatisfiable``, ``_warn_untaken_patterns``,
``_warn_intersection`` and ``_conjoined_pattern``, frames a warning names; ``_uses_builtin_false_ref_facts`` and
``_walk_schema_objects``, which read names of ``parser/jsonschema.py``; the extension hook ``_document_self_context``;
and the context managers ``_home_context``, ``_ref_document_context``, ``_schema_location_context``,
``_dynamic_target_ref``, ``_dynamic_scope_context`` and ``_ref_file_context``, which ``--debug`` traces as parser
methods. They read a loaded document by JSON pointer with the walk of ``parser/_schema_reading.py``, which the
document reading (``parser/_schema_documents.py``) shares.
"""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from dataclasses import replace
from functools import partial
from itertools import chain
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, TypeVar, cast
from urllib.parse import unquote

from typing_extensions import Protocol, final

from datamodel_code_generator._graph import reach
from datamodel_code_generator._json_pointer import document_part, join_pointer, split_reference
from datamodel_code_generator._json_schema import REF_PRE_PASS_FIELDS, REF_PRE_PASS_POSITIONS, subschema_entries
from datamodel_code_generator._records import mutable_record, record
from datamodel_code_generator._scc import find_circular_sccs, strongly_connected_components
from datamodel_code_generator._shared_types import Error
from datamodel_code_generator._url_redaction import named_location
from datamodel_code_generator.enums import ReadOnlyWriteOnlyModelType
from datamodel_code_generator.parser._intersection import concatenating_row
from datamodel_code_generator.parser._schema_dispatch import SchemaSite
from datamodel_code_generator.parser._schema_documents import (
    SchemaResourcesHost,
    base_path_context,
    current_document,
    definition_entries,
    document_key,
    first_definitions,
    held_resource_location,
    iter_schema_resource_children,
    lenient_ref,
    located_document,
    note_plain_name,
    plain_name_ref,
    ref_pointer_parts,
    ref_value_in,
    reference_uri,
    resolve_schema_resource_ref,
    schema_resource_document,
    unread_resource_location,
)
from datamodel_code_generator.parser._schema_graph import (
    RefEdge,
    RefKey,
    RefReading,
    ResolvedRef,
    _TargetNode,
    canonical_ref_spelling,
)
from datamodel_code_generator.parser._schema_object import JSONReference, JsonSchemaObject, _locate, get_ref_type
from datamodel_code_generator.parser._schema_reading import (
    _INHERITED_ARRAY_EXTRA_CONSTRAINT_FIELDS,
    _MISSING_JSON_POINTER,
    _get_model_by_decoded_path,
    _intersect_parts,
    _is_plain_name_fragment,
    _ref_edge_child_entries,
    _without_contains_keywords,
    is_same_site,
)
from datamodel_code_generator.parser.base import get_special_path
from datamodel_code_generator.reference import Reference, SchemaLocation, _refuse_urls_above, context_variable, is_url

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
    from contextlib import AbstractContextManager
    from pathlib import Path

    from datamodel_code_generator._source import YamlValue
    from datamodel_code_generator.parser._intersection import KeywordIntersection
    from datamodel_code_generator.parser._schema_reading import PointerReading
    from datamodel_code_generator.types import DataType

_MERGED_REF_TARGET_KEY = "_merged_ref_target"
_CONJUNCTION_PARTS_KEY = "_conjunction_parts"
"""Marks a schema whose keywords beside its ``$ref`` are parts of a conjunction the document writes around it, such as
the value keywords beside an ``anyOf`` read into its ``$ref`` branch: they meet the referenced schema as their
intersection in every dialect, also under ``legacy-merge-row`` (``merge_ref_with_schema``)."""
_REPORTED_VALUE_CONFLICT_KEY = "_reported_value_conflict"
_VALUE_CONFLICT_KEYWORDS = frozenset({"enum", "const"})
_ValidatedT = TypeVar("_ValidatedT")
_REF_PRE_PASS_KEYWORDS = frozenset(REF_PRE_PASS_POSITIONS)


def _ref_path_parts(file_part: str) -> list[str]:
    if is_url(file_part):
        return [file_part]
    return file_part.split("/") if file_part else []


def _nearest_recursive_anchor(anchors: Iterable[str], current_ref: str) -> str:
    nearest = "#"
    for anchor in anchors:
        if (
            len(anchor) > len(nearest)
            and current_ref.startswith(anchor)
            and current_ref[len(anchor) : len(anchor) + 1] in {"", "/"}
        ):
            nearest = anchor
    return nearest


@final
@record
class _DynamicEdges:
    """What the `$dynamicRef` analysis reads of a referenced schema (``JsonSchemaParser._dynamic_ref_edges``)."""

    node: _TargetNode
    """The schema graph node of the schema, or its key when the graph does not locate it."""
    anchors: frozenset[str]
    """The `$dynamicAnchor` names its `$dynamicRef` initially resolve to."""
    targets: tuple[str, ...]
    """The keys of the schemas its `$ref` and those `$dynamicAnchor` name."""


class _RefSite(NamedTuple):
    """A `$ref` with sibling keywords whose one model is parsed from the worklist, in the context it was met in."""

    site: SchemaSite[JsonSchemaObject]
    """The field site, its schema merged with the target, at the path of the site's model."""
    root: tuple[str, ...]
    base_path: Path | None
    base_url: str | None
    dynamic: tuple[str | None, tuple[str, ...], str, dict[str, str]]
    """The document, path, pointer and bindings of the dynamic scope (``_dynamic_scope_context``)."""
    raw_obj: dict[str, YamlValue]


@final
@mutable_record(slots=True)
class AllOfSite:
    """An allOf field site that is being built or led to a copy of a site, and its model (``all_of_site``)."""

    obj: JsonSchemaObject
    state: tuple[object, ...]
    """The document and the dynamic scope the site is read in, and the keys whose temporary parse is in progress."""
    unowned: bool
    model: Reference | None = None
    recursive: bool = False
    built: bool = False


class _DynamicSpecialization(NamedTuple):
    """A referenced schema to parse again with the $dynamicAnchor bindings of its dynamic scope."""

    target: str
    bindings: dict[str, str]
    reference: Reference
    path: tuple[str, ...]


class _Worklist:
    """The items met while parsing that are parsed later, in the order met, each once."""

    __slots__ = ("draining", "pending")

    def __init__(self) -> None:
        self.pending: deque[Any] = deque()
        self.draining = False

    def drain(self, handle: Callable[[Any], None]) -> None:
        if self.draining or not self.pending:
            return
        self.draining = True
        try:
            while self.pending:
                handle(self.pending.popleft())
        finally:
            self.draining = False


@final
@record
class _DynamicTarget:
    """Where rule DS (``JsonSchemaParser._dynamic_scope_target``) resolves a reference in the dynamic scope."""

    ref: str = "#"
    """The reference to resolve from the current document, a plain string: it has no edge."""
    location: str | None = None
    """The registry location of the `$dynamicAnchor` the dynamic scope binds the reference to, which is resolved
    instead of ``ref`` (``_schema_location_context``)."""


def _pointer_ref(parts: Sequence[str]) -> str:
    return "#" + join_pointer(parts)


def _unanchored_resource_ref(raw: dict[str, Any], parts: Sequence[str]) -> str | None:
    """Return the nearest schema along a pointer that declares an $id resource, when it has no $recursiveAnchor.

    A $recursiveRef initially resolves to the root of its schema resource, and stays there without one.
    """
    for index in range(len(parts), 0, -1):
        match _get_model_by_decoded_path(raw, list(parts[:index]), or_missing=True):
            case {"$id": str() as identifier} as schema if not identifier.startswith("#"):
                return None if schema.get("$recursiveAnchor") is True else _pointer_ref(parts[:index])
    return None


class SchemaRefsHost(SchemaResourcesHost, Protocol):
    """The options, caches and hooks of the parser that the reference reading reads."""

    strict_refs: bool
    _external_ref_mapping: dict[str, str]
    _unread_mapped_documents: set[str]
    _circular_ref_cache: dict[str, bool]
    _dynamic_anchor_index: dict[tuple[str, ...], dict[str, str]]
    _dynamic_anchor_usage: dict[_TargetNode, frozenset[str]]
    _dynamic_bindings: dict[str, str]
    _dynamic_document: str | None
    _dynamic_ref_graph: dict[_TargetNode, _DynamicEdges]
    _dynamic_scope_path: tuple[str, ...]
    _dynamic_scope_pointer: str
    _dynamic_specialization_paths: set[tuple[str, ...]]
    _dynamic_specializations: dict[tuple[_TargetNode, frozenset[tuple[str, str]]], Reference]
    _false_schema_refs: set[str] | None
    _dynamic_specialization_worklist: _Worklist
    _ref_site_models: dict[tuple[SchemaLocation, frozenset[tuple[str, str]]], tuple[Reference, dict[str, Any]]]
    _parses_unowned_fields: bool
    _recursive_anchor_index: dict[tuple[str, ...], list[str]]
    _ref_data_type_facts: dict[str, tuple[Any, bool]]
    _ref_site_worklist: _Worklist
    _ref_target_dumps: dict[tuple[_TargetNode, str], tuple[dict[str, Any], str]]
    _roles_recorded_after_preparation: bool

    @property
    def read_only_write_only_model_type(self) -> ReadOnlyWriteOnlyModelType | None:
        """Whether, and how, models are split by readOnly/writeOnly (``--read-only-write-only-model-type``)."""

    @property
    def generate_schema_validators(self) -> bool:
        """Whether the models validate the schema rules their fields cannot express."""

    def _schema_paths_at(self, at: SchemaLocation | None) -> list[tuple[str, list[str]]]:
        """Return the schema paths for definitions and defs of the document a location is in, None: the parsed one."""

    @property
    def _legacy_intersection(self) -> frozenset[str]:
        """The rows of ``parser/_intersection.py:LEGACY_ROWS`` kept: those of each of its options that is off."""

    def get_ref_data_type(self, ref: str) -> DataType:
        """Return the data type a reference names."""

    def resolve_ref(self, object_ref: str) -> Reference:
        """Resolve a reference by loading and parsing the referenced schema."""

    def _add_ref(self, ref: str) -> Reference:
        """Return the Reference at the key of a reference's edge, named after the edge's spelling if it is new."""

    def _dynamic_scope_context(
        self,
        path: Sequence[str],
        bindings: dict[str, str],
        pointer: str | None = None,
        document: str | None = None,
    ) -> AbstractContextManager[None]:
        """Track the model root being parsed and the $dynamicAnchor bindings of its dynamic scope."""

    def _dynamic_target_ref(self, target: _DynamicTarget) -> AbstractContextManager[str]:
        """Yield the reference to a target of rule DS that resolves from the current document."""

    @classmethod
    def _get_array_items_constraints(cls, obj: JsonSchemaObject) -> dict[str, int]:
        """Return array length constraints derived from boolean items."""

    def _get_ref_raw_schema(self, resolved_ref: str) -> dict[str, YamlValue] | YamlValue:
        """Return the value of a loaded document at a reference key, with the references it holds as a schema."""

    def _home_context(self, document: str) -> AbstractContextManager[None]:
        """Resolve references as a loaded document resolves its own: from its location, its root `$id` and `$self`."""

    def _inherited_ref_context(self, resolved_ref: str) -> AbstractContextManager[None]:
        """Resolve nested references relative to the inherited schema's own file and schema resource."""

    def _load_ref_schema_object(self, ref: str) -> JsonSchemaObject:
        """Return the schema object a reference names."""

    def _merge_ref_with_schema(self, obj: JsonSchemaObject, where: str | None = None) -> JsonSchemaObject:
        """Return the schema a ``$ref`` names merged with the sibling keywords of the reference."""

    def _merge_schema_constraints(
        self,
        base_dict: dict[str, Any],
        items: list[JsonSchemaObject],
        *,
        intersect: bool,
    ) -> None:
        """Merge the constraints of ``items`` into ``base_dict``, intersecting them when ``intersect`` is set."""

    def _normalize_external_ref(self, ref: str) -> str:
        """Resolve an external anchor before falling back to legacy shorthand pointers."""

    def _read_schema_key(self, key: str) -> str:
        """Return the key of the schema that the value a reference key names is read as."""

    def _parse_schema_obj(
        self,
        name: str,
        obj: JsonSchemaObject,
        path: list[str],
    ) -> None:
        """Dispatch a JsonSchemaObject to the parse method for its schema shape (``_DEFINITION_TABLE``)."""

    def _merge_field_ref(self, site: SchemaSite[JsonSchemaObject]) -> SchemaSite[JsonSchemaObject]:
        """Merge the `$ref` of a field site with its sibling keywords, in the dynamic scope the merged schema names."""

    def _apply_title_as_name(self, name: str, obj: JsonSchemaObject) -> str:
        """Apply title as name if use_title_as_name is enabled."""

    def parse_object(
        self,
        name: str,
        obj: JsonSchemaObject,
        path: list[str],
        singular_name: bool = False,  # noqa: FBT001, FBT002
        unique: bool = True,  # noqa: FBT001, FBT002
    ) -> DataType:
        """Parse object schema into a data model."""

    def _ref_document_context(self, file_part: str) -> AbstractContextManager[tuple[str, dict[str, Any]]]:
        """Enter the resolution context of the document that a resolved reference points into."""

    def _ref_file_context(self, file_part: str) -> AbstractContextManager[None]:
        """Resolve references relative to the file or URL a reference key names, or to the current one without it."""

    def _ref_reading(self, root: Literal["root", "object"]) -> RefReading:
        """Return how ``SchemaGraphBuilder.with_ref_edges`` reads a document (``root``) or a schema (``object``)."""

    def _ref_siblings_are_parts_of(self, schema: JsonSchemaObject) -> bool:
        """Return whether the keywords beside the ``$ref`` of ``schema`` are parts of it."""

    def _resolve_external_ref_mapping(self, ref: str) -> tuple[str, str] | None:
        """Return the package and fragment ``--external-ref-mapping`` maps a reference to, if any."""

    def _schema_object(self, raw: object) -> JsonSchemaObject:
        """Validate a raw schema into a schema object."""

    def _validate_schema_object(
        self,
        raw: dict[str, YamlValue] | YamlValue,
        path: list[str],
    ) -> JsonSchemaObject:
        """Validate raw data as JsonSchemaObject with path context in errors; a too deep nesting stops the parse."""

    def _walk_schema_objects(
        self,
        obj: JsonSchemaObject,
        path: list[str],
        callback: Callable[[JsonSchemaObject, list[str]], None],
    ) -> None:
        """Apply callback to a schema object and traverse its child schemas at ``REF_PRE_PASS_POSITIONS``."""

    def _warn_intersection(self, where: str, intersection: KeywordIntersection, *parts: str) -> None:
        """Warn about the keywords of an intersection whose parts have no value in common, and its untaken patterns."""


def hold_document_root(parser: SchemaRefsHost, file_part: str, role: str) -> None:
    """Record that a reference names the root of the document at ``file_part`` as an OpenAPI object of ``role``.

    The root holds the object the reference's position expects (OpenAPI: "a document containing a referenceable
    Object at its root based on the expected type of the reference"), so the schemas of that object are resources of
    the document (``_schema_documents.implicit_schema_resources``). The reference records it where it is followed,
    before it loads the document. A document that a pointer into it loaded first was prepared without the role, whose
    resources a reference may then not find: the run notes it, and a run that fails parses again with every role known
    from the start (``document_roles_to_seed``).
    """
    document = schema_resource_document(parser, [file_part])
    roles = parser._document_roles.setdefault(document, {})
    if role not in roles and parser._graph.known(document).tree is not None:
        parser._roles_recorded_after_preparation = True
    roles[role] = None


def ref_file_document(parser: SchemaRefsHost, file_part: str, role: str | None = None) -> dict[str, YamlValue]:
    """Return the loaded document the file part of a reference key names: the document being parsed when it is empty.

    A reference that names the root of another document as an OpenAPI object passes its ``role``
    (``hold_document_root``).
    """
    if not file_part:
        return parser.raw_obj
    if role is not None:
        hold_document_root(parser, file_part, role)
    return parser._get_ref_body(file_part)


def read_ref_value(
    parser: SchemaRefsHost,
    resolved_ref: str,
    *,
    reading: PointerReading | None = None,
    role: str | None = None,
    or_missing: bool = False,
    as_schema: bool = False,
) -> YamlValue:
    """Return the value of the loaded document a reference key names at its fragment, as ``ref_value_in`` reads it.

    The document is that of ``ref_file_document``, with ``role`` for a key that names its root; the fragment is read by
    ``reading``, by default the parser's. ``as_schema`` reads the value with the references it holds as a schema
    (``read_as_schema``), and a document that ``--external-ref-mapping`` maps describes the classes the mapping
    imports, which need no document: when it does not exist, every value in it reads as an object without properties
    (``UNREAD_MAPPED_SCHEMA``), so a model that inherits such a class is written from its own keywords, and the run
    warns once per document (an error under --strict-refs, as before).
    """
    file_part, fragment = split_reference(resolved_ref)
    try:
        document = ref_file_document(parser, file_part, None if fragment else role)
    except RefDocumentNotFoundError as exc:
        if not as_schema or not reads_as_unread_mapped_document(parser, exc):
            raise
        return dict(UNREAD_MAPPED_SCHEMA)
    value = ref_value_in(parser, document, resolved_ref, reading=reading, or_missing=or_missing)
    return read_as_schema(parser, value) if as_schema else value


def read_as_schema(parser: SchemaRefsHost, raw: YamlValue) -> YamlValue:
    if (
        (graph := parser._schema_graph) is None
        or not isinstance(raw, dict)
        or (location := graph.locations.get(id(raw))) is None
    ):
        return raw
    document = located_document(parser, location)
    return graph.read_as_schema(raw, location, document, parser._ref_reading("object"))


def ref_reading(parser: SchemaRefsHost, root: Literal["root", "object"]) -> RefReading:
    """Return how ``SchemaGraphBuilder.with_ref_edges`` reads a document (``root``) or a schema (``object``)."""
    return RefReading(partial(_ref_edge_child_entries, named_entry_maps=parser._named_entry_maps), "object", root)


def ref_schema_exists(parser: SchemaRefsHost, resolved_ref: str) -> bool:
    return read_ref_value(parser, resolved_ref, or_missing=True) is not _MISSING_JSON_POINTER


UNREAD_MAPPED_SCHEMA: Final = MappingProxyType({"type": "object"})
"""The schema of a class ``--external-ref-mapping`` maps whose document does not exist: an object, no property known."""


class RefDocumentNotFoundError(Error):
    """The local document a reference names does not exist."""

    def __init__(self, path: Path, document: str) -> None:
        """Name the missing ``path`` as the error of a missing ``$ref`` file always has.

        ``document`` is the key ``--external-ref-mapping`` gives the document: its ``file`` URI as written, else its
        path.
        """
        super().__init__(f"$ref file not found: {path}")
        self.path = path
        self.document = document


def reads_as_unread_mapped_document(parser: SchemaRefsHost, error: RefDocumentNotFoundError) -> bool:
    """Return whether a missing document is one ``--external-ref-mapping`` maps, read as classes, and note it.

    Under --strict-refs it is an error, as before.
    """
    if parser.strict_refs or (document := error.document) not in parser._external_ref_mapping:
        return False
    parser._unread_mapped_documents.add(document)
    return True


def load_ref_schema_object(parser: SchemaRefsHost, ref: str) -> JsonSchemaObject:
    resolved_ref = ref_path(parser, ref)
    return shared_schema_object(parser, parser._get_ref_raw_schema(resolved_ref), [resolved_ref])


def key_node(parser: SchemaRefsHost, resolved_ref: str) -> _TargetNode:
    """Return the schema graph node at a reference key, or the key when the graph does not locate its value.

    The value is read as ``_load_ref_schema_object`` reads it, without validating it.
    """
    return parser._graph.node(read_ref_value(parser, resolved_ref, as_schema=True)) or resolved_ref


def unvisited_ref_target(
    parser: SchemaRefsHost, ref: str, visited_refs: frozenset[_TargetNode]
) -> tuple[JsonSchemaObject, frozenset[_TargetNode]] | None:
    """Return the schema ``ref`` names with ``visited_refs`` and its node, or None when its node was visited."""
    if (node := key_node(parser, ref_path(parser, ref))) in visited_refs:
        return None
    return parser._load_ref_schema_object(ref), visited_refs | {node}


def unmapped_ref_target(
    parser: SchemaRefsHost, ref: str, visited_refs: frozenset[_TargetNode]
) -> tuple[JsonSchemaObject, frozenset[_TargetNode]] | None:
    """Return the schema a fact walk reads at ``ref`` (``unvisited_ref_target``), or None where it reads none.

    It reads none where the node of ``ref`` was visited or ``--external-ref-mapping`` maps ``ref``: a mapped reference
    is the class its mapping imports and has no document to read, so a fact of the referring schema reads it as an
    opaque class, as a visited node.
    """
    if parser._resolve_external_ref_mapping(ref) is not None:
        return None
    return unvisited_ref_target(parser, ref, visited_refs)


def shared_schema_object(
    parser: SchemaRefsHost, raw: dict[str, YamlValue] | YamlValue, path: list[str]
) -> JsonSchemaObject:
    """Return the schema object a value of a loaded document validates to, validated once and shared by its readers.

    ``path`` names the reference in the error of a value that does not validate.
    """
    return shared_object(parser, raw, parser.SCHEMA_OBJECT_TYPE, partial(parser._validate_schema_object, raw, path))


def shared_object(
    parser: SchemaRefsHost, raw: object, kind: type[_ValidatedT], validate: Callable[[], _ValidatedT]
) -> _ValidatedT:
    """Return the ``kind`` object a value of a loaded document validates to, validated once by the schema graph."""
    return parser._graph.schema(raw, kind, validate)


def derived_ref(parser: SchemaRefsHost, value: str, source: SchemaLocation | None, keyword: str, ref: str) -> str:
    """Return ``value``, a reference the parser derives from the JSON object at ``source`` of a loaded document.

    It carries the edge of ``ref``, the reference under ``keyword`` of that object that names the same target from
    its document. An object the schema graph does not locate gives no edge; a ``ResolvedRef`` keeps its own.
    """
    if source is None or isinstance(value, ResolvedRef):
        return value
    document = located_document(parser, source)
    return ResolvedRef(value, RefEdge(source, keyword, document, ref, canonical_ref_spelling(str(ref))))


def compute_edge_key(parser: SchemaRefsHost, edge: RefEdge, *, loads: bool = True) -> RefKey:
    """Resolve the reference of an edge as the document that holds it resolves it (``_compute_ref_key``).

    A plain name resolves in the schema resource enclosing the edge's source.
    """
    with parser._home_context(edge.source.document):
        return compute_ref_key(parser, edge.spelling, embedded=True, pointer=edge.source.pointer, loads=loads)


def compute_ref_key(
    parser: SchemaRefsHost, ref: str, *, embedded: bool, pointer: str = "", loads: bool = True
) -> RefKey:
    """Resolve a reference in the current context: its mapping, embedded resource, normalized spelling and key.

    ``embedded`` resolves a reference through the schema resource an `$id` of the current document embeds first. A
    plain name left after that names the anchor of its schema resource (``plain_name_ref``), the one enclosing
    ``pointer`` of the current document, where the reference is written. Without ``loads``, one into a document that is
    not loaded yet keeps the key of the value it names (``_read_schema_key``).
    """
    if (mapping := parser._resolve_external_ref_mapping(ref)) is not None:
        return RefKey(parser.model_resolver.resolve_ref(ref), ref, mapping)
    graph = parser._graph
    if embedded and (registry := graph.registry).embeds:
        document = current_document(parser)
        ref = resolve_schema_resource_ref(
            parser, ref, registry.root_bases.get(document, document), document, nested_scope=False
        )
        if not ref.startswith("#") and graph.known(document_part(ref)).path_parts is not None:
            return RefKey(location_ref(parser, ref), ref)
    ref = parser._normalize_external_ref(ref)
    if _is_plain_name_fragment(ref):
        ref = plain_name_ref(parser, ref, pointer)
    key = parser.model_resolver.resolve_ref(ref)
    if (location := held_resource_location(parser, key, ref, loads=loads)) is not None:
        return RefKey(location_ref(parser, location), location)
    if loads or graph.known(schema_resource_document(parser, [document_part(key)])).tree is not None:
        key = parser._read_schema_key(key)
    return RefKey(key, ref)


def ref_key(parser: SchemaRefsHost, ref: str, *, embedded: bool = True) -> RefKey:
    """Return what a reference resolves to: the key of its edge, the same at every site and in every context.

    A plain string has no edge: it resolves in the current context (``_compute_ref_key``).
    """
    if isinstance(ref, ResolvedRef):
        return parser._graph.edge_key(ref.edge, partial(compute_edge_key, parser))
    return compute_ref_key(parser, ref, embedded=embedded)


def ref_path(parser: SchemaRefsHost, ref: str) -> str:
    """Return the reference key a reference names: its edge's key, or a plain string's ``resolve_ref``."""
    return ref_key(parser, ref).key if isinstance(ref, ResolvedRef) else parser.model_resolver.resolve_ref(ref)


def loaded_ref_path(parser: SchemaRefsHost, ref: str) -> str:
    """Return the reference key a reference names, as ``ref_path`` does, without loading a document to read it."""
    resolve = parser.model_resolver.resolve_ref
    return compute_edge_key(parser, ref.edge, loads=False).key if isinstance(ref, ResolvedRef) else resolve(ref)


def outside_home(parser: SchemaRefsHost, ref: str) -> bool:
    """Return whether a reference with an edge is read outside the document that holds it, the one parsed now."""
    return isinstance(ref, ResolvedRef) and ref.edge.document != current_document(parser)


def is_local_ref(parser: SchemaRefsHost, ref: str) -> bool:
    return get_ref_type(ref) == JSONReference.LOCAL and not outside_home(parser, ref)


def is_local_ref_false_schema(
    parser: SchemaRefsHost,
    ref: str,
    *,
    use_builtin_facts: bool,
) -> bool:
    if not use_builtin_facts:
        return parser._load_ref_schema_object(ref).is_boolean_schema_false

    resolved_ref = ref_path(parser, ref)
    if (false_schema_refs := parser._false_schema_refs) is not None and resolved_ref in false_schema_refs:
        return True
    if resolved_ref in parser._ref_data_type_facts:
        return False
    return parser._load_ref_schema_object(ref).is_boolean_schema_false


def anchor_ref_path(parser: SchemaRefsHost, root_key: tuple[str, ...], path: list[str]) -> str:  # noqa: ARG001
    root_len = len(root_key)
    if root_len >= len(path):
        return "#"
    suffix_parts = path[root_len:]
    first = suffix_parts[0]
    if first.startswith("#"):
        suffix_parts = [first[1:].lstrip("/"), *suffix_parts[1:]]
    return "#" + (join_pointer(part for part in suffix_parts if part) or "/")


def build_anchor_indexes(parser: SchemaRefsHost, obj: JsonSchemaObject, path: list[str]) -> None:
    root_key = tuple(parser.model_resolver.current_root)
    ref_path = anchor_ref_path(parser, root_key, path)
    if obj.recursiveAnchor:
        anchors = parser._recursive_anchor_index.setdefault(root_key, [])
        if ref_path not in anchors:
            anchors.append(ref_path)
    if obj.dynamicAnchor:
        parser._dynamic_anchor_index.setdefault(root_key, {}).setdefault(obj.dynamicAnchor, ref_path)


def enclosing_unanchored_resource_ref(parser: SchemaRefsHost) -> str | None:
    if (
        not parser._schema_resource_registry.embeds
        or (raw := parser._graph.known(current_dynamic_document(parser)).tree) is None
    ):
        return None
    return _unanchored_resource_ref(
        raw,
        ref_pointer_parts(parser, raw, f"#{parser._dynamic_scope_pointer}")[0],
    )


def resolve_recursive_ref(parser: SchemaRefsHost, item: JsonSchemaObject, path: list[str]) -> str | None:
    """Resolve $recursiveRef to an equivalent $ref.

    Per JSON Schema 2019-09, $recursiveRef only allows "#" as value.
    Resolves to the root of the nearest enclosing $id resource when it has no $recursiveAnchor,
    and otherwise to the nearest enclosing schema with $recursiveAnchor: true.
    For standalone JSON Schema files, this is the root "#".
    For OpenAPI, this is the component schema definition path.
    """
    if item.recursiveRef != "#":
        return None
    if (resource := enclosing_unanchored_resource_ref(parser)) is not None:
        return resource
    root_key = tuple(parser.model_resolver.current_root)
    current_ref = anchor_ref_path(parser, root_key, path)
    return _nearest_recursive_anchor(parser._recursive_anchor_index.get(root_key, ()), current_ref)


def resolve_dynamic_ref(parser: SchemaRefsHost, item: JsonSchemaObject) -> str | None:
    """Return the first $dynamicAnchor of the name of a fragment $dynamicRef in the document being parsed, if any.

    Per JSON Schema 2020-12, a $dynamicRef first resolves like a $ref, and an anchor of its name in the dynamic
    scope then overrides that target. In code generation, the dynamic scope is resolved statically via index lookup:
    the first anchor of the name that the parse has registered so far (row ``legacy-dynamic-anchor-parse-index``),
    unless --read-dynamic-anchors-in-document-order reads the document (``document_dynamic_anchor``).
    """
    if not (ref := item.dynamicRef) or not ref.startswith("#"):
        return None
    return parser._dynamic_anchor_index.get(tuple(parser.model_resolver.current_root), {}).get(ref[1:])


def document_dynamic_anchor(parser: SchemaRefsHost, ref: str) -> str | None:
    """Return the location of the first $dynamicAnchor in document order that a plain-name $dynamicRef names.

    The document is that of the dynamic scope (``_current_dynamic_document``), read as loaded (L0), so the answer does
    not depend on the order the parse meets its schemas in.
    """
    anchors = parser._schema_resource_registry.first_dynamic_anchors.get(current_dynamic_document(parser), {})
    return anchors.get(ref[1:]) if ref.startswith("#") else None


def lexical_dynamic_anchor(parser: SchemaRefsHost, document: str, pointer: str, ref: str) -> str | None:
    """Return the $dynamicAnchor location a plain-name $dynamicRef at a location initially resolves to.

    Plain-name fragments resolve within the enclosing schema resource, so embedded resources
    that reuse an anchor name keep their own targets.
    """
    if not ref.startswith("#"):
        return None
    registry = parser._schema_resource_registry
    return registry.resource_entries(registry.dynamic_anchors, document, pointer, {}).get(ref[1:])


def dynamic_anchor_bindings(
    parser: SchemaRefsHost, document: str, pointer: str, outer: dict[str, str]
) -> dict[str, str]:
    """Bind each $dynamicAnchor name to its outermost declaration in a dynamic scope.

    Outer bindings come from the schemas that referenced the model being parsed, which entered the
    dynamic scope first; the schema resource enclosing the location declares the others.
    """
    registry = parser._schema_resource_registry
    return {**registry.resource_entries(registry.dynamic_anchors, document, pointer, {}), **outer}


def current_dynamic_document(parser: SchemaRefsHost) -> str:
    if (document := parser._dynamic_document) is not None:
        return document
    return current_document(parser)


def current_dynamic_scope(parser: SchemaRefsHost) -> dict[str, str]:
    return dynamic_anchor_bindings(
        parser,
        current_dynamic_document(parser),
        parser._dynamic_scope_pointer,
        parser._dynamic_bindings,
    )


def bound_dynamic_anchor(parser: SchemaRefsHost, ref: str) -> str | None:
    """Return the location a plain-name $dynamicRef resolves to in the current dynamic scope.

    A fragment that initially resolves to a $dynamicAnchor binds to the outermost schema resource
    in the dynamic scope that declares the same anchor name.
    """
    document = current_dynamic_document(parser)
    if (location := lexical_dynamic_anchor(parser, document, parser._dynamic_scope_pointer, ref)) is None:
        return None
    return parser._dynamic_bindings.get(ref[1:], location)


def schema_location(parser: SchemaRefsHost, resolved_ref: str) -> str:
    file_part, pointer = split_reference(resolved_ref)
    return f"{schema_resource_document(parser, _ref_path_parts(file_part))}#{pointer}"


def location_ref(parser: SchemaRefsHost, location: str) -> str:
    document, pointer = split_reference(location)
    path_parts = cast("list[str]", parser._graph.known(document).path_parts)
    return f"{document_key(parser, path_parts)}#{pointer}"


def readable_ref(parser: SchemaRefsHost, key: str, ref: str) -> str:
    """Return the key the schema that ``ref`` names is read at: ``key``, its resolved key, where a document is there.

    Otherwise it is the schema a document of the run declares under the URI of ``ref``, if any.
    """
    edge = ref.edge if isinstance(ref, ResolvedRef) else None
    with parser._home_context(edge.source.document) if edge else nullcontext():
        location = unread_resource_location(parser, parser._graph, key, edge.spelling if edge else ref)
    return key if location is None else location_ref(parser, location)


def dynamic_target_bindings(parser: SchemaRefsHost, resolved_ref: str) -> dict[str, str]:
    """Return the bindings under which a referenced schema resolves $dynamicRef differently.

    The referenced schema sees the current dynamic scope plus its own schema resource. Anchors
    count when a $dynamicRef reachable from it resolves to them, following each bound anchor to the
    schema it names, and a binding that matches the schema's own resource keeps the shared model.
    """
    if not parser._schema_resource_registry.dynamic_anchors or not (scope := current_dynamic_scope(parser)):
        return {}
    if not (used := dynamic_anchors_used(parser, resolved_ref)):
        return {}
    target_document, target_pointer = split_reference(schema_location(parser, resolved_ref))
    defaults = dynamic_anchor_bindings(parser, target_document, target_pointer, {})
    bindings = {**defaults, **scope}

    def used_by_binding(anchor: str) -> Iterable[str]:
        return dynamic_anchors_used(parser, location_ref(parser, bindings[anchor])) if anchor in bindings else ()

    return {
        anchor: bindings[anchor]
        for anchor in sorted(reach(used, used_by_binding))
        if anchor in bindings and bindings[anchor] != defaults.get(anchor)
    }


def dynamic_ref_edges(parser: SchemaRefsHost, resolved_ref: str) -> _DynamicEdges:
    """Return the node at a reference key, the anchors its $dynamicRef initially resolve to and what it references.

    The schema is read from the prepared tree of its document, whose record keeps it; a key whose value the graph does
    not locate is its own node, and the first key that reaches a node gives the node its analysis.
    """
    file_part, fragment = split_reference(resolved_ref)
    document, raw = prepared_ref_document(parser, file_part)
    schema = ref_value_in(parser, raw, resolved_ref, or_missing=True)
    if (edges := parser._dynamic_ref_graph.get(node := parser._graph.node(schema) or resolved_ref)) is not None:
        return edges
    anchors: set[str] = set()
    targets: list[str] = []
    for pointer, subschema in iter_referencing_schemas(parser, schema, fragment):
        match subschema:
            case {"$ref": str() as ref}:
                if (target := analysis_ref_target(parser, document, file_part, ref)) is not None:
                    targets.append(target)
            case {"$dynamicRef": str() as dynamic_ref} if location := lexical_dynamic_anchor(
                parser, document, pointer, dynamic_ref
            ):
                anchors.add(dynamic_ref[1:])
                targets.append(location_ref(parser, location))
    return parser._dynamic_ref_graph.setdefault(node, _DynamicEdges(node, frozenset(anchors), tuple(targets)))


def dynamic_anchors_used(parser: SchemaRefsHost, resolved_ref: str) -> frozenset[str]:
    """Return the $dynamicAnchor names that $dynamicRef reachable from a referenced schema resolve to.

    Results are memoized per schema graph node and computed per strongly connected component of the reference
    graph, so each schema is analyzed once however many references, under whichever key, reach it.
    """
    start = dynamic_ref_edges(parser, resolved_ref)
    if (cached := parser._dynamic_anchor_usage.get(start.node)) is not None:
        return cached
    successors: dict[_TargetNode, set[_TargetNode]] = {start.node: set()}
    work = [(start.node, iter(start.targets))]
    while work:
        node, targets = work[-1]
        for target in targets:
            if (successor := dynamic_ref_edges(parser, target).node) in parser._dynamic_anchor_usage:
                continue
            successors[node].add(successor)
            if successor not in successors:
                successors[successor] = set()
                work.append((successor, iter(parser._dynamic_ref_graph[successor].targets)))
                break
        else:
            work.pop()
    nodes = list(successors)
    position = {node: index for index, node in enumerate(nodes)}
    graph = {position[node]: {position[successor] for successor in adjacent} for node, adjacent in successors.items()}
    for component in strongly_connected_components(graph):
        members = {nodes[index] for index in component}
        anchors: set[str] = set()
        for node in members:
            edges = parser._dynamic_ref_graph[node]
            anchors |= edges.anchors
            anchors.update(
                *(
                    parser._dynamic_anchor_usage[successor]
                    for target in edges.targets
                    if (successor := dynamic_ref_edges(parser, target).node) not in members
                )
            )
        parser._dynamic_anchor_usage.update(dict.fromkeys(members, frozenset(anchors)))
    return parser._dynamic_anchor_usage[start.node]


def prepared_ref_document(parser: SchemaRefsHost, file_part: str) -> tuple[str, dict[str, Any]]:
    document = schema_resource_document(parser, _ref_path_parts(file_part))
    if (tree := parser._graph.known(document).tree) is not None:
        return document, tree
    with parser._ref_document_context(file_part) as prepared:
        return prepared


def iter_referencing_schemas(
    parser: SchemaRefsHost, schema: object, pointer: str
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Visit the raw subschemas that the parser follows, with their JSON pointers.

    It reads the view of the reference pre-pass (``REF_PRE_PASS_FIELDS``, and ``REF_PRE_PASS_POSITIONS`` under
    --generate-schema-validators) and the additionalItems of tuple-style arrays, which array parsing appends as the
    tail item. References under keywords the parser ignores and definitions that apply only through references are
    not analyzed.
    """
    keywords = _REF_PRE_PASS_KEYWORDS if parser.generate_schema_validators else REF_PRE_PASS_FIELDS
    stack = [(pointer, cast("dict[str, Any]", schema))] if isinstance(schema, dict) else []
    while stack:
        current_pointer, current = stack.pop()
        yield current_pointer, current
        tuple_items = isinstance(current.get("items"), list)
        stack.extend(
            (
                current_pointer + join_pointer(path),
                child,
            )
            for path, child in iter_schema_resource_children(parser, current)
            if path[0] in keywords or (tuple_items and path[0] == "additionalItems")
        )


def analysis_ref_target(parser: SchemaRefsHost, document: str, file_part: str, ref: str) -> str | None:
    """Resolve a $ref met while analyzing $dynamicRef reachability, without loading its target.

    Pointers into the same document need no resolution. Plain-name anchors come from the resource
    registry, so the result does not depend on which documents were parsed first, and references
    mapped to Python packages are not followed.
    """
    if ref.startswith("#") and not _is_plain_name_fragment(ref):
        return f"{file_part}{ref}"
    if parser._resolve_external_ref_mapping(ref) is not None:
        return None
    registry = parser._schema_resource_registry
    if location := registry.locations.get(reference_uri(registry, registry.root_bases[document], ref)):
        return location_ref(parser, location)
    with parser._ref_document_context(file_part):
        return ref_key(parser, ref, embedded=False).key


def schema_document_directory(parser: SchemaRefsHost, document: str) -> Path | None:
    """Return the directory references from ``document``, named as reference paths do, resolve from; None for a URL."""
    if is_url(document):
        return None
    resolve = partial(parser.model_resolver.document_directory, document)
    return parser._graph.document_directory(document, resolve)


@contextmanager
def schema_document_context(
    parser: SchemaRefsHost, path_parts: list[str], *, root: Sequence[str] | None = None
) -> Generator[None, None, None]:
    """Resolve references relative to the document identified by model resolver root parts.

    ``root`` keeps another current root. A local document resolves from its own location, also where a remote
    document's reference enters it, as when it is an input (``ModelResolver.document_context``).
    """
    resolver = parser.model_resolver
    document = document_key(parser, path_parts)
    directory = schema_document_directory(parser, document)
    with resolver.document_context(document, path_parts if root is None else root, directory):
        yield


def dynamic_specialization_reference(parser: SchemaRefsHost, ref: str, resolved_ref: str) -> Reference | None:
    """Return a model of the referenced schema specialized for the current dynamic scope, if it differs.

    The shared model is registered first so it keeps naming priority. The specialized model is
    registered under the referencing model and named like the shared model before parsing, so
    parsing names both the same way once the referencing model is named.
    """
    if not (bindings := dynamic_target_bindings(parser, resolved_ref)):
        return None
    key = (dynamic_ref_edges(parser, resolved_ref).node, frozenset(bindings.items()))
    if (reference := parser._dynamic_specializations.get(key)) is not None:
        return reference
    shared = parser._add_ref(ref)
    path = get_special_path(f"dynamic-scope-{len(parser._dynamic_specializations)}", list(parser._dynamic_scope_path))
    reference = parser.model_resolver.add(
        path, parser.model_resolver.ref_original_name(ref, resolved_ref) or shared.original_name, class_name=True
    )
    parser._dynamic_specializations[key] = reference
    parser._dynamic_specialization_paths.add(tuple(path))
    parser._dynamic_specialization_worklist.pending.append(
        _DynamicSpecialization(resolved_ref, bindings, reference, tuple(path))
    )
    return reference


def ref_site_reference(parser: SchemaRefsHost, site: SchemaSite[JsonSchemaObject]) -> Reference | None:
    """Return the one model of the `$ref` with sibling keywords that a field site merged, under the option.

    Under --use-one-model-per-ref-site a site is the object that holds the `$ref`, with the `$dynamicAnchor` bindings
    of its dynamic scope; every copy of it that a merged target holds unchanged names the same model. The first meeting
    adds the model at the path the parse in place would give it there and leaves its parse to the worklist
    (``parse_ref_sites``), so a chain of such sites is parsed without nesting a frame per hop; where request and
    response models are split, it parses the model there, as the variants of the model that holds the site are decided
    from the fields of the site's model. A copy that holds another
    value at the location, which a merge changed, is no site: it is parsed in place, as without the option (None), and
    so is a site met by the parse of inherited fields at no owner's path (row ``legacy-rw-unowned-parent-fields``),
    whose models no other parse names.
    """
    if parser._parses_unowned_fields:
        return None
    obj = site.obj
    location = cast("SchemaLocation", obj.schema_location)
    dump = obj.model_dump(exclude_unset=True, by_alias=True)
    key = (location, frozenset(current_dynamic_scope(parser).items()))
    if (known := parser._ref_site_models.get(key)) is None:
        _, document = prepared_ref_document(parser, location.document)
        holder = shared_schema_object(parser, _get_model_by_decoded_path(document, location.tokens), [str(location)])
        if (
            parser._merge_field_ref(SchemaSite(site.name, holder, site.path)).obj.model_dump(
                exclude_unset=True, by_alias=True
            )
            != dump
        ):
            return None
        path = get_special_path("object", site.path)
        reference = parser.model_resolver.add(
            path,
            parser._apply_title_as_name(site.name, obj),
            class_name=True,
            singular_name=site.singular_name,
        )
        known = parser._ref_site_models[key] = reference, dump
        if parser.read_only_write_only_model_type == ReadOnlyWriteOnlyModelType.RequestResponse:
            parser.parse_object(site.name, obj, path, singular_name=site.singular_name)
            return reference
        resolver = parser.model_resolver
        parser._ref_site_worklist.pending.append(
            _RefSite(
                replace(site, path=path, scope=None),
                tuple(resolver.current_root),
                resolver.current_base_path,
                resolver.base_url,
                (
                    parser._dynamic_document,
                    parser._dynamic_scope_path,
                    parser._dynamic_scope_pointer,
                    parser._dynamic_bindings,
                ),
                parser.raw_obj,
            )
        )
    return known[0] if known[1] == dump else None


def alias_target(parser: SchemaRefsHost, ref: str) -> str:
    """Return the reference a chain of aliases from ``ref`` ends at, ``ref`` itself when it names no alias.

    An alias is a schema that is a ``$ref`` beside annotations only (``has_ref_with_schema_keywords`` false): it is
    the same schema as its target in every output form, unless an ``x-python-import`` types its references by the
    class it imports. A reference the chain has passed stops it.
    """
    seen = {ref_path(parser, ref)}
    while (
        (target := load_ref_schema_object(parser, ref)).ref
        and not target.has_ref_with_schema_keywords
        and "x-python-import" not in target.extras
        and (path := ref_path(parser, target.ref)) not in seen
    ):
        seen.add(path)
        ref = target.ref
    return ref


@contextmanager
def all_of_site(
    parser: SchemaRefsHost, sites: list[AllOfSite], obj: JsonSchemaObject, in_progress: set[str], *, unowned: bool
) -> Generator[AllOfSite, None, None]:
    """Give the site an allOf field is a copy of, with its ``model``, or a new one for the ``with`` block to build.

    Where a ``$ref`` member leads back to the site, the merged schema holds a copy of it (``is_same_site``), which would
    lead to the next one without end: every copy met in the same state names the model of the site. The parse of one
    more key ``in_progress`` ends by itself (``get_parsed_ref_schema_rw_model_field_facts``). A site that leads to no
    copy, or whose parse an exception ends, leaves ``sites``. No other parse names a model that the parse of inherited
    fields builds at no owner's path (``unowned``).
    """
    state = tuple(parser.model_resolver.current_root), current_dynamic_scope(parser), frozenset(in_progress)
    for old in sites:
        if old.model and old.state == state and old.unowned <= unowned and is_same_site(old.obj, obj, built=old.built):
            for holder in sites:
                holder.recursive = True
            yield old
            return
    index = len(sites)
    sites.append(site := AllOfSite(obj, state, unowned))
    try:
        yield site
        if site.recursive:
            index, site.built = len(sites), True
    finally:
        del sites[index:]


def parse_ref_sites(parser: SchemaRefsHost) -> None:
    """Parse the models of the `$ref` sites met so far, from the worklist, in the context each was met in."""
    resolver = parser.model_resolver

    def parse(pending: _RefSite) -> None:
        site, (document, path, pointer, bindings) = pending.site, pending.dynamic
        with (
            resolver.current_root_context(pending.root),
            base_path_context(parser, pending.base_path),
            resolver.base_url_context(pending.base_url),
            parser._dynamic_scope_context(path, bindings, pointer, document),
            context_variable(partial(setattr, parser, "raw_obj"), parser.raw_obj, pending.raw_obj),
        ):
            parser.parse_object(site.name, site.obj, site.path, singular_name=site.singular_name)

    parser._ref_site_worklist.drain(parse)


def parse_dynamic_specializations(parser: SchemaRefsHost) -> None:
    parser._dynamic_specialization_worklist.drain(partial(parse_dynamic_specialization, parser))


def parse_dynamic_specialization(parser: SchemaRefsHost, specialization: _DynamicSpecialization) -> None:
    file_part, fragment = split_reference(specialization.target)
    with parser._ref_document_context(file_part) as (_, raw):
        value = ref_value_in(parser, raw, specialization.target)
        obj = parser._validate_schema_object(value, list(specialization.path))
        with parser._dynamic_scope_context(specialization.path, specialization.bindings, fragment):
            parser._parse_schema_obj(specialization.reference.name, obj, list(specialization.path))


def dynamic_scope_target(parser: SchemaRefsHost, item: JsonSchemaObject, path: list[str]) -> _DynamicTarget | None:
    """Return where rule DS resolves the `$recursiveRef` or `$dynamicRef` of a schema; None resolves its edge.

    Rule DS: a `$recursiveRef`, and a plain-name `$dynamicRef`, resolve against the dynamic scope of the model
    being parsed, not against their own document; every other reference resolves through its edge. A
    `$recursiveRef` names the root of its enclosing `$id` resource without `$recursiveAnchor`, else the innermost
    `$recursiveAnchor` that encloses it, else `#` (``resolve_recursive_ref``). A `$dynamicRef` names the
    `$dynamicAnchor` the dynamic scope binds its name to (``_bound_dynamic_anchor``), else the first
    `$dynamicAnchor` of its name in the document being parsed (``_resolve_dynamic_ref``; in document order under
    --read-dynamic-anchors-in-document-order, ``document_dynamic_anchor``, where a name several schemas declare, an
    `$anchor` among them, names the first declaration, as a `$ref` to it does), else its target through its edge. In
    code generation, the dynamic scope is the chain of schema resources that referenced the model being parsed;
    schemas reached under a different scope are parsed again for it.
    """
    if item.recursiveRef:
        return _DynamicTarget(resolve_recursive_ref(parser, item, path) or "#")
    if not (dynamic_ref := item.dynamicRef):
        return None
    first = note_plain_name(parser, current_dynamic_document(parser), parser._dynamic_scope_pointer, dynamic_ref)
    if (location := bound_dynamic_anchor(parser, dynamic_ref)) is not None:
        return _DynamicTarget(location=location)
    if parser.config.read_dynamic_anchors_in_document_order:
        location = first or document_dynamic_anchor(parser, dynamic_ref)
        return None if location is None else _DynamicTarget(location=location)
    if (anchor := resolve_dynamic_ref(parser, item)) is not None:
        return _DynamicTarget(anchor)
    return None


def get_dynamic_scope_data_type(parser: SchemaRefsHost, item: JsonSchemaObject, path: list[str]) -> DataType:
    """Return the data type of a `$recursiveRef` or `$dynamicRef` (rule DS, ``_dynamic_scope_target``)."""
    if (target := dynamic_scope_target(parser, item, path)) is None:
        return parser.get_ref_data_type(cast("str", item.dynamicRef))
    with parser._dynamic_target_ref(target) as ref:
        return parser.get_ref_data_type(ref)


NO_SCOPE: Final = nullcontext()
"""The scope a schema object enters when it declares none: one shared instance, as ``nullcontext`` holds no state."""


def subschema_scope(parser: SchemaRefsHost, obj: JsonSchemaObject) -> AbstractContextManager[None] | None:
    """Return the dynamic scope of a subschema that stands for another schema resource, if any.

    A $ref merged with its sibling keywords is parsed in place of the schema it names, and an inline
    subschema with its own $id is an embedded schema resource. The $dynamicRef in either initially
    resolve within that resource, while the $dynamicAnchor bindings of the enclosing resources and the
    referencing schemas stay in effect, so the outermost declaration wins.
    """
    registry = parser._schema_resource_registry
    if type(obj) is JsonSchemaObject and not registry.dynamic_anchors and not registry.embedded:
        return None
    if (resolved_ref := obj.__dict__.get(_MERGED_REF_TARGET_KEY)) is not None:
        if not registry.dynamic_anchors:
            return None
        document, pointer = split_reference(schema_location(parser, resolved_ref))
        pointer = unquote(pointer)
    elif (identifier := obj.id) and registry.embedded:
        document = current_dynamic_document(parser)
        embedded = registry.resource_entries(registry.embedded, document, parser._dynamic_scope_pointer, {})
        if (pointer := embedded.get(identifier)) is None:
            return None
    else:
        return None
    return parser._dynamic_scope_context(parser._dynamic_scope_path, current_dynamic_scope(parser), pointer, document)


def get_contains_bounds(parser: SchemaRefsHost, obj: JsonSchemaObject) -> JsonSchemaObject | None:
    if not (keys := _INHERITED_ARRAY_EXTRA_CONSTRAINT_FIELDS & obj.extras.keys()):
        return None
    contains = parser._schema_object({key: obj.extras[key] for key in keys})
    return parser._schema_object(type(parser)._get_array_items_constraints(contains))


def ref_target_dump(parser: SchemaRefsHost, ref: str, resolved_ref: str) -> tuple[dict[str, Any], str]:
    """Return a fresh dump of a referenced schema for the current document, and the reference it ends at.

    A $recursiveRef inside a schema from another document is pinned to its target there (``_pin_recursive_refs``),
    and a referenced schema that is itself a $ref is merged with its own target. The dump depends only on the schema
    graph node the reference names and the current document, so each parse computes it once per pair and hands out
    copies. A chain of such aliases is loaded first and merged from its far end, so each merge finds the dump of the
    next alias computed.
    """
    document = current_document(parser)
    key = node, _ = key_node(parser, resolved_ref), document
    chain: list[tuple[str, _TargetNode, dict[str, Any], JsonSchemaObject | None]] = []
    while (node, document) not in parser._ref_target_dumps:
        ref_dict = parser._load_ref_schema_object(ref).model_dump(exclude_unset=True, by_alias=True)
        if document_part(schema_location(parser, resolved_ref)) != document:
            pin_recursive_refs(parser, ref_dict, resolved_ref)
        alias = parser._schema_object(ref_dict) if isinstance(ref_dict.get("$ref"), str) else None
        chain.append((resolved_ref, node, ref_dict, alias))
        if (
            alias is None
            or not alias.ref
            or is_ref_circular(parser, resolved_ref := ref_path(parser, ref := lenient_ref(parser, alias.ref)))
        ):
            break
        node = key_node(parser, resolved_ref)
    for chain_ref, chain_node, ref_dict, alias in reversed(chain):
        dump, target_ref = ref_dict, chain_ref
        if alias is not None:
            target = parser._merge_ref_with_schema(alias)
            dump = target.model_dump(exclude_unset=True, by_alias=True)
            target_ref = target.__dict__.get(_MERGED_REF_TARGET_KEY, chain_ref)
        parser._ref_target_dumps[chain_node, document] = dump, target_ref
    cached = parser._ref_target_dumps[key]
    return deepcopy(cached[0]), cached[1]


def intersect_ref_siblings(
    parser: SchemaRefsHost,
    target: dict[str, Any],
    siblings: dict[str, Any],
    where: str,
    *,
    siblings_are_parts: bool,
    conjunction: bool = False,
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Merge the dump of a referenced schema with the sibling keywords of its $ref into their intersection.

    The earlier merge (``concatenating_row``: lists concatenated, a sibling's value winning) stays wherever it
    enforces what the intersection enforces; ``intersect_keywords`` replaces the keywords where it does not. A
    keyword whose parts have no value in common keeps the earlier merge's value, with a warning. Returns the merged
    keywords and the keywords with no value in common. Under ``legacy-merge-row`` the earlier merge alone, unless the
    siblings are parts of a ``conjunction`` the document writes around the $ref (``_CONJUNCTION_PARTS_KEY``).
    """
    legacy_rows = parser._legacy_intersection
    intersection = _intersect_parts(
        parser,
        [target, siblings],
        concatenating_row(target, siblings),
        where=where,
        ref_siblings_are_parts=siblings_are_parts,
        legacy_rows=legacy_rows - {"legacy-merge-row"} if conjunction else legacy_rows,
    )
    return intersection.keywords, intersection.unsatisfiable


def intersect_ref_siblings_schema(
    parser: SchemaRefsHost,
    target: dict[str, Any],
    siblings: dict[str, Any],
    where: str,
    *,
    siblings_are_parts: bool,
    holder: JsonSchemaObject | None = None,
    target_ref: str | None = None,
) -> JsonSchemaObject:
    """Return the schema of the intersection of a referenced schema's dump and the sibling keywords of its $ref.

    A ``holder`` of the ``$ref`` that has a ``contains`` of its own does not replace the referenced one: both apply,
    so the item bounds the referenced contains keywords imply intersect with the holder's. The schema keeps the
    reference ``target_ref`` it ends at, when given, for the dynamic scope of its anchors. A ``holder`` marked
    ``_CONJUNCTION_PARTS_KEY`` is the intersection also under ``legacy-merge-row``.
    """
    merged, unsatisfiable = intersect_ref_siblings(
        parser,
        target,
        siblings,
        where,
        siblings_are_parts=siblings_are_parts,
        conjunction=holder is not None and _CONJUNCTION_PARTS_KEY in holder.__dict__,
    )
    merged.pop("$ref", None)
    if (
        holder is not None
        and "contains" in holder.extras
        and (contains_bounds := get_contains_bounds(parser, parser._schema_object(target))) is not None
    ):
        extras_key = JsonSchemaObject.__extra_key__
        merged[extras_key] = {
            **_without_contains_keywords(merged[extras_key]),
            **{key: value for key, value in holder.extras.items() if key in _INHERITED_ARRAY_EXTRA_CONSTRAINT_FIELDS},
        }
        parser._merge_schema_constraints(merged, [contains_bounds], intersect=True)
    merged_schema = parser._schema_object(merged)
    mark_reported_value_conflict(parser, merged_schema, unsatisfiable)
    if target_ref is not None:
        merged_schema.__dict__[_MERGED_REF_TARGET_KEY] = target_ref
    return merged_schema


def mark_conjunction_parts(schema: JsonSchemaObject) -> None:
    """Mark ``schema`` as parts of a conjunction the document writes, which a merge intersects in every dialect."""
    schema.__dict__[_CONJUNCTION_PARTS_KEY] = True


def mark_reported_value_conflict(
    parser: SchemaRefsHost,  # noqa: ARG001
    schema: JsonSchemaObject,
    keywords: Sequence[str],
) -> None:
    """Mark a merged schema whose ``enum`` or ``const`` conflict the intersection warning already reports."""
    if _VALUE_CONFLICT_KEYWORDS.intersection(keywords):
        schema.__dict__[_REPORTED_VALUE_CONFLICT_KEY] = True


def has_reported_value_conflict(schema: JsonSchemaObject) -> bool:
    """Return whether ``mark_reported_value_conflict`` marked ``schema``."""
    return _REPORTED_VALUE_CONFLICT_KEY in schema.__dict__


def merge_ref_with_schema(parser: SchemaRefsHost, obj: JsonSchemaObject, where: str | None = None) -> JsonSchemaObject:
    """Merge $ref schema with current schema's additional keywords.

    JSON Schema 2020-12 allows $ref alongside other keywords, which apply together with the referenced schema:
    the merged schema is their intersection, keyword by keyword (``_intersect_ref_siblings``).

    A local contains does not replace the referenced one: both contains then apply, so the referenced contains
    keywords become the item bounds they imply and intersect with the local bounds. A referenced schema that is
    itself a $ref is merged with its own target, so aliases keep the definition they name. A warning for literals
    no value meets names ``where``, by default the location of ``obj``.
    """
    if not obj.ref:
        return obj

    resolved_ref = ref_path(parser, ref := lenient_ref(parser, obj.ref))
    if is_ref_circular(parser, resolved_ref):
        return obj

    ref_dict, resolved_ref = ref_target_dump(parser, ref, resolved_ref)
    current_dict = obj.model_dump(exclude={"ref"}, exclude_unset=True, by_alias=True)
    merged_obj = intersect_ref_siblings_schema(
        parser,
        ref_dict,
        current_dict,
        where or named_location(obj.schema_location, obj.ref),
        siblings_are_parts=parser._ref_siblings_are_parts_of(obj),
        holder=obj,
        target_ref=resolved_ref,
    )
    return _locate(merged_obj, obj.schema_location)


def recursive_ref_target(parser: SchemaRefsHost, defining_ref: str, path: tuple[str | int, ...]) -> str | None:
    """Return the location a $recursiveRef in a schema dumped from another document names there.

    It resolves as it does when that document is parsed, see resolve_recursive_ref. The outermost
    $recursiveAnchor of the dynamic scope extends an anchored target, so the reference is left to it
    when the document the schema is merged into declares $recursiveAnchor.
    """
    file_part = document_part(defining_ref)
    _, document = prepared_ref_document(parser, file_part)
    parts = [*ref_pointer_parts(parser, document, defining_ref)[0], *map(str, path)]
    if (target := _unanchored_resource_ref(document, parts)) is None:
        anchors = document_recursive_anchors(parser, document, SchemaLocation(file_part, ()) if file_part else None)
        current_ref = _pointer_ref(parts)
        target = _nearest_recursive_anchor(anchors, current_ref)
        if (target != "#" or "#" in anchors) and declares_recursive_anchor(parser):
            return None
    with parser._inherited_ref_context(defining_ref):
        location = schema_location(parser, parser.model_resolver.resolve_ref(target))
    return derived_ref(parser, location, SchemaLocation(file_part, tuple(parts)), "$recursiveRef", target)


def pin_recursive_refs(parser: SchemaRefsHost, schema: dict[str, Any], defining_ref: str) -> None:
    """Rewrite in place each $recursiveRef of a schema dumped from another document that has a fixed target there.

    It becomes a $ref to that target in the defining document. The other references keep their edges, which
    resolve them in their own document wherever the schema is read.
    """
    stack: list[tuple[dict[str, Any], tuple[str | int, ...], tuple[str | int, ...]]] = [(schema, (), ())]
    while stack:
        node, path, at = stack.pop()
        match node:
            case {"$recursiveRef": "#"} if "$ref" not in node and (
                target := recursive_ref_target(parser, defining_ref, path)
            ):
                del node["$recursiveRef"]
                node["$ref"] = target
        stack.extend(
            (child, (*path, *child_path), child_path)
            for child_path, child in iter_schema_resource_children(parser, node, at=at)
        )


def declares_recursive_anchor(parser: SchemaRefsHost) -> bool:
    """Return whether the document being parsed has registered a `$recursiveAnchor` so far."""
    return bool(parser._recursive_anchor_index.get(tuple(parser.model_resolver.current_root)))


def document_recursive_anchors(
    parser: SchemaRefsHost, raw: dict[str, Any], location: SchemaLocation | None
) -> list[str]:
    """Return the $recursiveAnchor references a document registers when parsed: its root and definitions.

    The definitions are those of the schema paths of the document at ``location`` (None: the document being parsed),
    which under --read-schema-version-per-document are those of its own version (``_schema_paths_at``).
    """
    anchors = ["#"] if raw.get("$recursiveAnchor") is True else []
    schema_path, definitions = first_definitions(parser, raw, location)
    if definitions:
        anchors.extend(
            anchor_ref_path(parser, (), path)
            for _, model, path in definition_entries(parser, definitions, [schema_path])
            if isinstance(model, dict) and model.get("$recursiveAnchor") is True
        )
    return anchors


def is_ref_circular(parser: SchemaRefsHost, resolved_ref: str) -> bool:
    """Check if a resolved $ref target contains a circular reference (cached).

    A target whose references reach a document or pointer that cannot be loaded counts as circular.
    """
    if resolved_ref in parser._circular_ref_cache:
        return parser._circular_ref_cache[resolved_ref]
    result = has_ref_cycle(parser, resolved_ref)
    parser._circular_ref_cache[resolved_ref] = result
    return result


def ref_cycle_document(parser: SchemaRefsHost, ref_to_check: str) -> Generator[object, None, None]:
    with parser._ref_file_context(document_part(ref_to_check)):
        yield read_ref_value(parser, ref_to_check, reading="legacy-cycle-through-scalar")


@mutable_record(slots=True)
class _RefCycleFrame:
    """A reference the cycle walk follows: the resolution context of its document and the schemas left to walk there."""

    ref: str
    document: Generator[object, None, None]
    nodes: list[dict[str, Any] | list[Any]]


def has_ref_cycle(parser: SchemaRefsHost, target: str) -> bool:
    """Check if the schema at target reaches a reference back to target, and record what the walk learned.

    Reaching a boolean, number or null schema counts as a cycle, since it has no keywords to merge, and so does
    reaching a document or pointer that cannot be loaded. Every reference on the stack at that point reaches it, so
    each is circular. A walk that ends without finding one followed a graph with no such schema: there a reference
    is circular exactly when it lies on a cycle. Both are recorded in ``_circular_ref_cache``, so a chain of aliases
    is walked once instead of once per alias, and a reference recorded as not circular is not walked again.
    """
    edges: dict[str, set[str]] = {}
    frames: list[_RefCycleFrame] = []
    try:
        with _refuse_urls_above():
            circular = walk_ref_cycle(parser, target, edges, frames)
    except (Error, NotImplementedError, OSError, ValueError):
        circular = True
    finally:
        stack = [frame.ref for frame in frames]
        while frames:
            frames.pop().document.close()
    cache = parser._circular_ref_cache
    if circular:
        cache.update(dict.fromkeys(stack, True))
    else:
        cache.update(dict.fromkeys(edges, False))
        cache.update(dict.fromkeys(chain.from_iterable(find_circular_sccs(edges)), True))
    return circular


def walk_ref_cycle(
    parser: SchemaRefsHost, target: str, edges: dict[str, set[str]], frames: list[_RefCycleFrame]
) -> bool:
    """Follow the references from target depth first, each one once, and return whether the walk met a cycle.

    A frame per followed reference sits on an explicit stack, so any chain length works. ``edges`` collects the
    references each followed reference holds, except those recorded as not circular, which no cycle passes through.
    """
    cache = parser._circular_ref_cache
    if push_ref_cycle_frame(parser, target, edges, frames):
        return True
    while frames:
        if not (nodes := frames[-1].nodes):
            frames.pop().document.close()
            continue
        if isinstance(node := nodes.pop(), list):
            nodes.extend(item for item in reversed(node) if isinstance(item, (dict, list)))
            continue
        nodes.extend(
            reversed([child for key, value in node.items() for _, child in subschema_entries(key, value, whole=True)])
        )
        if isinstance(ref_value := node.get("$ref"), str):
            try:
                resolved = ref_path(parser, ref_value)
            except (Error, ValueError):
                resolved = ref_value
            if resolved == target:
                return True
            if cache.get(resolved) is False:
                continue
            edges[frames[-1].ref].add(resolved)
            if resolved not in edges and push_ref_cycle_frame(parser, resolved, edges, frames):
                return True
    return False


def push_ref_cycle_frame(
    parser: SchemaRefsHost,
    ref_to_check: str,
    edges: dict[str, set[str]],
    frames: list[_RefCycleFrame],
) -> bool:
    """Enter the resolution context of ref_to_check and push a frame with the schema it names.

    Returns whether that schema is a boolean, number or null, which has no keywords to walk.
    """
    edges[ref_to_check] = set()
    document = ref_cycle_document(parser, ref_to_check)
    raw_obj = next(document)
    frames.append(_RefCycleFrame(ref_to_check, document, [raw_obj] if isinstance(raw_obj, (dict, list)) else []))
    return not isinstance(raw_obj, (dict, list, str))


def traverse_schema_objects(
    parser: SchemaRefsHost,
    obj: JsonSchemaObject,
    path: list[str],
    callback: Callable[[JsonSchemaObject, list[str]], None],
) -> None:

    def walk() -> None:
        parser._walk_schema_objects(obj, path, callback)

    if (scope := subschema_scope(parser, obj)) is None:
        walk()
        return
    with scope:
        walk()


def resolve_ref_callback(parser: SchemaRefsHost, obj: JsonSchemaObject, path: list[str]) -> None:
    """Resolve $ref in schema object, and the targets of $dynamicRef and $recursiveRef as their data types do.

    A plain-name $dynamicRef that rule DS leaves to its edge resolves as a $ref does (``get_dynamic_scope_data_type``).
    """
    if obj.ref:
        parser.resolve_ref(obj.ref)
        return
    if type(obj) is JsonSchemaObject and not obj.recursiveRef and not obj.dynamicRef:
        return
    if not obj.recursiveRef and (dynamic_ref := obj.dynamicRef) and not _is_plain_name_fragment(dynamic_ref):
        parser.resolve_ref(dynamic_ref)
    elif (target := dynamic_scope_target(parser, obj, path)) is None:
        if obj.dynamicRef:
            parser.resolve_ref(obj.dynamicRef)
    elif obj.recursiveRef or target.location is not None:
        with parser._dynamic_target_ref(target) as ref:
            parser.resolve_ref(ref)
