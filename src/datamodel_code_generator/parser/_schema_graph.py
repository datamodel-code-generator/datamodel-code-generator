"""The schema graph (L0): the documents a parse loads, the location of each of their JSON objects, and their resources.

A document enters the graph when it loads, in the order L1 asks for it; the graph never loads one by itself.
``SchemaGraphBuilder.index_document`` makes the document a tree and indexes each of its JSON objects by identity in the
location table, which ``JsonSchemaObject`` reads through ``SCHEMA_GRAPH`` while ``Parser.parse`` runs. The same walk
makes each `$ref` and `$dynamicRef` keyword of the document a ``ResolvedRef``, the string as written that also carries
its ``RefEdge`` (``SchemaGraphBuilder.with_ref_edges`` does it alone for a schema a reference names that the walk read
as data). ``walk_schema_resources`` finds which absolute URI names which schema of the document (its root, every schema
with an `$id` or draft-04 `id`, the implicit resources of OpenAPI, `$anchor` and `$dynamicAnchor`), and
``ResourceRegistry.register`` fills the registry dicts L1 resolves references through from that record, which the
document's ``DocumentRecord`` keeps with every declaration in walk order.
``SchemaGraphBuilder.edge_key`` keeps the ``RefKey`` each edge resolves to in its own document, and
``SchemaGraphBuilder.schema`` the object each JSON object of a loaded document validates to, which every reader of that
object shares, and ``SchemaGraphBuilder.pointer_value`` the value each pointer names in a prepared tree, in the record
of its document. ``SchemaGraphBuilder.node`` names a JSON object of a loaded document as the node walks visit once
(``SchemaNodeId``), and a ``ReservedTarget`` the node a reference a document reserves names in it.
``SchemaGraphBuilder.mount_root`` gives a document a root of the graph's own, under which
``SchemaGraphBuilder.mount_in`` mounts the schemas the parser converts from values of the document, so the document
itself is never written.
"""

from __future__ import annotations

from contextvars import ContextVar
from copy import copy
from dataclasses import field
from operator import is_not
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, NewType, Protocol, TypeAlias, TypeVar, cast
from urllib.parse import urljoin

from typing_extensions import ReadOnly, Self, TypedDict, final, override

from datamodel_code_generator._json_pointer import (
    document_part,
    fragment_text,
    is_pointer_fragment,
    join_pointer,
    partition_reference,
    pointer_opening,
    pointer_tokens,
    uri_entry,
)
from datamodel_code_generator._records import mutable_record, record
from datamodel_code_generator.reference import SchemaLocation

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from pathlib import Path

__all__ = [
    "SCHEMA_GRAPH",
    "ConvertedRefs",
    "Declaration",
    "DocumentId",
    "DocumentResources",
    "RefEdge",
    "RefKey",
    "RefReading",
    "ReservedTarget",
    "ResolvedRef",
    "ResourceRegistry",
    "SchemaGraphBuilder",
    "SchemaGraphView",
    "SchemaNodeId",
    "canonical_ref_spelling",
    "keep_resolved_ref",
    "pointer_ref_spelling",
    "stack_position",
    "validate_resolved_ref",
    "walk_schema_resources",
]

DocumentId = NewType("DocumentId", str)
"""A loaded document as the resource registry names it: an absolute POSIX path or a URL, empty for unnamed input."""

SchemaNodeId = NewType("SchemaNodeId", SchemaLocation)
"""A JSON object of a loaded document as a node of the graph: its location, which names one object per parse."""
_TargetNode: TypeAlias = "SchemaNodeId | str"  # noqa: PYI047, TC008  # A string, as it was in parser/jsonschema.py.
"""The schema a walk reaches through a reference: its graph node, or its key when the graph does not locate it."""


class ReservedTarget(TypedDict):
    """A reference a source document reserves, to parse its target from the document after the models it holds."""

    document: ReadOnly[DocumentId]
    """The source document, whose prepared tree holds the target."""
    key: ReadOnly[str]
    """The reference key the parser reserves (``reserved_refs``), which names the model of the target."""
    node: ReadOnly[SchemaNodeId | None]
    """The node the key names in the prepared tree, or None when no JSON object of it is there."""


SchemaPath: TypeAlias = tuple[str | int, ...]
"""The keys and indexes from a schema to a schema-valued keyword below it."""

REF_KEYWORDS: Final = ("$ref", "$dynamicRef")
"""The keywords whose values become ``ResolvedRef``s."""

SchemaT = TypeVar("SchemaT")
_T = TypeVar("_T")


@final
@record
class RefReading:
    """How ``SchemaGraphBuilder.with_ref_edges`` reads the objects of a document, each reading named by a string."""

    child: Callable[[Any, object], str | None]
    """Says how the value under a key of a JSON object read as an entry is read, or None when it holds no schemas."""
    objects: str
    """How a schema or document object is read: array items and the objects where keys are keywords, not names."""
    root: str
    """How the root is read."""


@final
@record
class RefEdge:
    """A reference of a loaded document: a `$ref` or `$dynamicRef` keyword, or a reference the parser derives.

    ``ref`` resolves against the base URI of the root of ``document``; for a keyword it is the value the prepared
    document holds.
    """

    source: SchemaLocation
    """The location of the object that holds the keyword."""
    keyword: str
    document: DocumentId
    ref: str
    spelling: str
    """The reference the parser resolves in ``document`` (``canonical_ref_spelling``): the value it reads there, which
    for a schema converted from another format is the path it keeps the schema at, not ``ref``."""
    home: str | None = None
    """The document, by reference-path name, that ``spelling`` resolves in when it is not the one holding ``source``:
    the parser keeps a schema converted from another format in a document of its own."""


@final
@record
class RefKey:
    """What a reference resolves to: the reference key of its target, or the Python package a mapping names."""

    key: str
    """The reference key of the target (``ModelResolver.resolve_ref``)."""
    spelling: str
    """The reference the key resolves from, after the parser normalized it; models are named after it."""
    mapping: tuple[str, str] | None = None
    """The package and fragment ``--external-ref-mapping`` maps the reference to; the key then only names it."""


@final
@record
class ConvertedRefs:
    """How the references of a schema converted from another format name their targets."""

    mounted: Callable[[str], str]
    """Gives the reference to the location a target is mounted at, which an edge carries for a reference."""
    home: str | None
    """The document, by reference-path name, the parser resolves the references in when it is not the one holding the
    schema's value: the parser keeps the schema in a document of its own."""


def pointer_ref_spelling(value: str) -> str:
    """Return a reference whose fragment opens its pointer with ``/``, also where the octet ``%2F`` opens it.

    RFC 6901 reads a fragment after percent-decoding it, so `x#%2Fa` names the pointer `x#/a`. A fragment that opens
    no pointer is a plain name, which names an anchor.
    """
    document, separator, fragment = partition_reference(value)
    if not separator or (opening := pointer_opening(fragment)) in {None, 1}:
        return value
    return f"{document}#/{fragment[opening:]}"


def canonical_ref_spelling(value: str) -> str:
    """Return a reference as the parser reads it: an empty pointer after a document (`x#/`) names its root (`x#`).

    The fragment opens its pointer with ``/`` (``pointer_ref_spelling``).
    """
    value = pointer_ref_spelling(value)
    return value[:-1] if "#" in value and value.endswith("#/") else value


@final
class ResolvedRef(str):  # noqa: FURB189 - it must be a str wherever the parser reads one
    """A `$ref` or `$dynamicRef` value of a loaded document, carrying its edge.

    It equals, hashes, prints and dumps as the string it holds; a deep copy is itself; it pickles as a plain ``str``.
    """

    __slots__ = ("edge",)
    edge: RefEdge

    def __new__(cls, value: str, edge: RefEdge) -> Self:
        """Return ``value`` carrying ``edge``."""
        resolved = super().__new__(cls, value)
        resolved.edge = edge
        return resolved

    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        """Return this value: it is immutable."""
        return self

    @override
    def __reduce__(self) -> tuple[type[str], tuple[str]]:
        """Pickle as the plain string."""
        return str, (str(self),)


def _keyword_ref(
    ref: str, source: SchemaLocation, keyword: str, document: DocumentId, converted: ConvertedRefs | None
) -> ResolvedRef:
    """Return the reference keyword ``ref`` of ``source`` carrying its edge, read as ``converted`` says if given.

    The keyword holds the reference with its pointer opened by ``/`` (``pointer_ref_spelling``).
    """
    ref = pointer_ref_spelling(ref)
    mounted, home = (converted.mounted(ref), converted.home) if converted is not None else (ref, None)
    return ResolvedRef(ref, RefEdge(source, keyword, document, mounted, canonical_ref_spelling(ref), home=home))


def keep_resolved_ref(value: object, result: str) -> str:
    """Return ``result``, the validated form of the reference keyword ``value``, with the edge of ``value``."""
    if not isinstance(value, ResolvedRef):
        return result
    return value if result == value else ResolvedRef(result, value.edge)


def validate_resolved_ref(value: object, handler: Callable[[object], Any]) -> Any:
    r"""Validate the reference keyword ``value`` with ``handler``, keeping the edge of a ``ResolvedRef``.

    The handler reads the plain string the value holds: pydantic-core reads a ``str`` subclass as UTF-8, which a
    reference with a lone surrogate (the JSON escape ``\ud800``) is not.
    """
    if not isinstance(value, ResolvedRef):
        return handler(value)
    return keep_resolved_ref(value, handler(str.__str__(value)))  # noqa: PLC2801 - the plain string it holds


class ResourceChildren(Protocol):
    """The schema-valued keywords of a schema, by their path from it; examples, defaults and extensions are not."""

    def __call__(
        self, schema: dict[str, Any], /, *, at: SchemaPath, passed: Callable[[SchemaPath, str], None]
    ) -> Iterable[tuple[SchemaPath, dict[str, Any]]]:
        """Yield each schema-valued keyword below the schema with its path; ``at`` is the schema's path in its holder.

        Each `$anchor` on a schema it passes over (a namespace of definitions, read for its entries alone, and each
        subschema the namespace holds outside its definitions) goes to ``passed`` with its path, as written.
        """


class ResourceIdentifier(Protocol):
    """The identifier keyword in force below a schema (from its `$schema`), and the identifier the schema declares."""

    def __call__(self, schema: dict[str, Any], id_field: str | None, /, *, is_root: bool) -> tuple[str | None, object]:
        """Return the identifier keyword in force and the identifier the schema declares."""


@final
@record
class Declaration:
    """One URI a schema of a loaded document declares: by its identifier, its `$anchor` or its `$dynamicAnchor`."""

    keyword: str
    """``identifier`` (the keyword in force, `$id` or draft-04 `id`), ``$anchor`` or ``$dynamicAnchor``."""
    written: str
    """The value as the schema writes it."""
    uri: str
    """The absolute URI it declares, against the base URI of the resource around the schema."""
    pointer: str
    """Where the schema is in the document."""


@final
@record
class DocumentResources:
    """The schema resources of one loaded document and the absolute URIs that name its schemas.

    A location is ``document#pointer``, the form the registry keeps.
    """

    document: DocumentId
    root_base: str
    """The base URI of the document root, after its identifier."""
    names: Mapping[str, str]
    """Each URI an identifier, `$anchor` or `$dynamicAnchor` declares, and the root base, to the location it names.

    A later declaration of a URI replaces an earlier one.
    """
    duplicate_names: Mapping[str, tuple[str, ...]]
    """Each plain-name URI (an `$anchor`, a `$dynamicAnchor` or an identifier that is a fragment) that more than one
    schema declares, to their locations in document order (``_document_position``); JSON Schema leaves a reference to
    it undefined."""
    defaults: frozenset[str]
    """The URIs that only the root base names; a document registered earlier keeps such a URI."""
    resources: frozenset[str]
    """The pointer of each resource root: the document root, each schema below it that declares an identifier other
    than a fragment, and each implicit resource."""
    bases: Mapping[str, str]
    """The base URI of each resource root, by its pointer, which a plain name in the resource is resolved against."""
    embedded: Mapping[str, Mapping[str, str]]
    """The identifiers, as written, of the resources each resource embeds, to their pointers; the first one wins."""
    dynamic_anchors: Mapping[str, Mapping[str, str]]
    """The `$dynamicAnchor` names of each resource to their locations; the first one wins."""
    first_dynamic_anchors: Mapping[str, str]
    """Each `$dynamicAnchor` name of the document to the location of its first declaration in document order
    (``_document_position``)."""
    implicit_resources: bool
    """Whether the document evaluates schemas as resources without an identifier, as OpenAPI component schemas."""
    embeds_resources: bool
    """Whether a schema below the root, or an implicit resource, declares an identifier other than a fragment."""
    declarations: tuple[Declaration, ...]
    """Every declaration of the document in walk order (the root's schemas, then the implicit resources), the
    identifiers whose fragment is empty included."""
    passed_anchors: tuple[tuple[str, str], ...]
    """The `$anchor` of each schema the walk passes over, as written, with its pointer: a namespace of definitions,
    which it reads for its entries alone, and each subschema the namespace holds outside its definitions. They declare
    nothing the registry reads; row ``legacy-external-anchor-search`` reads them."""


def walk_schema_resources(
    raw: dict[str, Any],
    implicit: Sequence[tuple[SchemaPath, dict[str, Any]]],
    *,
    document: DocumentId,
    base: str,
    id_field: str | None,
    children: ResourceChildren,
    identifier: ResourceIdentifier,
) -> DocumentResources:
    """Find the schema resources of a document and the URIs that name its schemas, root first, in document order.

    ``base`` is the URI of the document itself and ``id_field`` the identifier keyword a configured schema version
    fixes (None to read it from `$schema`). The walk descends into the keywords ``children`` yields and then visits
    each ``implicit`` resource with the document's base and ``id_field``. An identifier other than a fragment, below
    the root, declares a resource whose base URI applies below it. The walk meets the schemas of the root in document
    order and the implicit resources after them, so the declarations that ``duplicate_names`` and
    ``first_dynamic_anchors`` order are put in document order by where they are written (``_document_position``).
    The `$anchor` declarations ``children`` reads on the schemas it passes over, a namespace of definitions and the
    subschemas it holds outside its definitions, are listed (``passed_anchors``) and register nothing.
    """
    names: dict[str, str] = {}
    declared: set[str] = set()
    declarations: dict[str, dict[str, str]] = {}
    resources: set[str] = set()
    bases: dict[str, str] = {}
    embedded: dict[str, dict[str, str]] = {}
    dynamic_anchors: dict[str, dict[str, str]] = {}
    dynamic_declarations: dict[str, dict[str, str]] = {}
    root_base = base
    listed: list[Declaration] = []
    passed_anchors: list[tuple[str, str]] = []

    def name(uri: str, location: str, pointer: str, keyword: str, written: str) -> None:
        listed.append(Declaration(keyword, written, uri, pointer))
        names[uri] = location
        declared.add(uri)
        if not is_pointer_fragment(fragment_text(uri)):
            declarations.setdefault(uri, {})[location] = pointer

    def in_document_order(locations: dict[str, str]) -> list[str]:
        if not implicit or len(locations) == 1:
            return list(locations)
        return sorted(locations, key=lambda location: _document_position(raw, locations[location]))

    def visit(
        held: tuple[SchemaPath, dict[str, Any]], pointer: str, base: str, id_field: str | None, resource: str
    ) -> bool:
        nonlocal root_base
        at, schema = held
        id_field, identifier_value = identifier(schema, id_field, is_root=not pointer)
        location = f"{document}#{pointer}"
        embeds = False
        if isinstance(identifier_value, str):
            name(absolute := urljoin(base, identifier_value), location, pointer, "identifier", identifier_value)
            base = document_part(absolute)
            if embeds := bool(pointer) and not identifier_value.startswith("#"):
                embedded.setdefault(resource, {}).setdefault(identifier_value, pointer)
        if not pointer:
            root_base = base
            names.setdefault(base, location)
        if embeds or not pointer:
            resources.add(resource := pointer)
            bases[pointer] = base
        for keyword in ("$anchor", "$dynamicAnchor"):
            if isinstance(anchor := schema.get(keyword), str):
                name(urljoin(base, f"#{anchor}"), location, pointer, keyword, anchor)
                if keyword == "$dynamicAnchor":
                    dynamic_anchors.setdefault(resource, {}).setdefault(anchor, location)
                    dynamic_declarations.setdefault(anchor, {}).setdefault(location, pointer)

        def passed(path: SchemaPath, written: str) -> None:
            passed_anchors.append((written, pointer + join_pointer(path)))

        for child in children(schema, at=at, passed=passed):
            embeds |= visit(child, pointer + join_pointer(child[0]), base, id_field, resource)
        return embeds

    embeds_resources = visit(((), raw), "", base, id_field, "")
    for held in implicit:
        resources.add(pointer := join_pointer(held[0]))
        bases[pointer] = base
        embeds_resources |= visit(held, pointer, base, id_field, pointer)
    return DocumentResources(
        document=document,
        root_base=root_base,
        names=MappingProxyType(names),
        duplicate_names=MappingProxyType({
            uri: tuple(in_document_order(locations)) for uri, locations in declarations.items() if len(locations) > 1
        }),
        defaults=frozenset(names.keys() - declared),
        resources=frozenset(resources),
        bases=MappingProxyType(bases),
        embedded=MappingProxyType({key: MappingProxyType(value) for key, value in embedded.items()}),
        dynamic_anchors=MappingProxyType({key: MappingProxyType(value) for key, value in dynamic_anchors.items()}),
        first_dynamic_anchors=MappingProxyType({
            anchor: in_document_order(locations)[0] for anchor, locations in dynamic_declarations.items()
        }),
        implicit_resources=bool(implicit),
        embeds_resources=embeds_resources,
        declarations=tuple(listed),
        passed_anchors=tuple(passed_anchors),
    )


def stack_position(raw: object, pointer: str) -> tuple[int, ...]:
    """Return where a search on a stack meets the schema at a pointer of a loaded document: the least first.

    An ancestor comes before what it holds, else the member written later first: ``_document_position`` with every
    index negated.
    """
    return tuple(-index for index in _document_position(raw, pointer))


def _document_position(raw: Any, pointer: str) -> tuple[int, ...]:
    """Return where the schema at a pointer of a loaded document is written: the index of each member it lies in.

    Positions compare in document order, the order the members of the document are written in.
    """
    position: list[int] = []
    node = raw
    for token in pointer_tokens(pointer):
        keys = node if isinstance(node, dict) else range(len(node))
        index, key = next((index, key) for index, key in enumerate(keys) if str(key) == token)
        position.append(index)
        node = node[key]
    return tuple(position)


@final
@mutable_record(slots=True)
class ResourceRegistry:
    """The registry dicts L1 resolves references through, keyed by document; filled from the schema graph.

    ``embeds`` is whether a registered document embeds a schema resource an identifier declares; a later registration
    of the document keeps it.
    """

    locations: dict[str, str] = field(default_factory=dict)
    """Absolute URI to the location it names, over every registered document."""
    root_bases: dict[str, str] = field(default_factory=dict)
    resources: dict[str, set[str]] = field(default_factory=dict)
    bases: dict[tuple[str, str], str] = field(default_factory=dict)
    """The base URI of each resource root of a document, by the document and the root's pointer."""
    dynamic_anchors: dict[tuple[str, str], dict[str, str]] = field(default_factory=dict)
    embedded: dict[tuple[str, str], dict[str, str]] = field(default_factory=dict)
    first_dynamic_anchors: dict[str, Mapping[str, str]] = field(default_factory=dict)
    """The first declaration of each `$dynamicAnchor` name of a document, by the document
    (``DocumentResources.first_dynamic_anchors``)."""
    duplicate_names: dict[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)
    """The plain-name URIs that more than one schema of a document declares, by the document
    (``DocumentResources.duplicate_names``)."""
    duplicate_ids: dict[str, list[str]] = field(default_factory=dict)
    """The URIs (an `$id` URL, an anchor below it) that more than one document of the run declares, to the location
    each declares them at, in the order the documents were registered; the last is the one ``locations`` names."""
    keys: dict[str, set[str]] = field(default_factory=dict)
    """The URIs each document registered, which a later registration of the document drops while they name it."""
    loaded: dict[str, Mapping[str, object]] = field(default_factory=dict)
    """Each registered document as it was loaded, where the schema a location of ``duplicate_ids`` names is read."""
    embeds: bool = False

    def forget(self, document: str) -> None:
        """Drop what an earlier registration of a document left, before it is registered again."""
        for key in self.keys.get(document, ()):
            if document_part(self.locations.get(key, "")) == document:
                self.locations.pop(key, None)
        for resource in self.resources.pop(document, ()):
            self.bases.pop((document, resource), None)
            self.dynamic_anchors.pop((document, resource), None)
            self.embedded.pop((document, resource), None)
        self.first_dynamic_anchors.pop(document, None)
        self.duplicate_names.pop(document, None)
        self.loaded.pop(document, None)
        remaining = {
            uri: [at for at in declared if document_part(at) != document]
            for uri, declared in self.duplicate_ids.items()
        }
        self.duplicate_ids = {uri: declared for uri, declared in remaining.items() if len(declared) > 1}

    def register(self, resources: DocumentResources, loaded: Mapping[str, object]) -> None:
        """Register the resources of a document, as the walk over the document registered them before the graph.

        ``loaded`` is the document the walk read.
        """
        document = resources.document
        self.loaded[document] = loaded
        for uri, location in resources.names.items():
            if uri in resources.defaults:
                self.locations.setdefault(uri, location)
                continue
            earlier = self.locations.get(uri)
            if earlier is not None and document_part(earlier) != document:
                self.duplicate_ids.setdefault(uri, [earlier]).append(location)
            self.locations[uri] = location
        self.root_bases[document] = resources.root_base
        self.resources[document] = set(resources.resources)
        for resource, base in resources.bases.items():
            self.bases[document, resource] = base
        self.first_dynamic_anchors[document] = resources.first_dynamic_anchors
        self.duplicate_names[document] = resources.duplicate_names
        for resource, anchors in resources.dynamic_anchors.items():
            self.dynamic_anchors[document, resource] = dict(anchors)
        for resource, identifiers in resources.embedded.items():
            self.embedded[document, resource] = dict(identifiers)
        self.keys[document] = set(resources.names)
        self.embeds |= resources.embeds_resources

    def resource_entries(self, entries: Mapping[tuple[str, str], _T], document: str, pointer: str, default: _T) -> _T:
        """Return what a map of the registry holds for the schema resource enclosing a location, else ``default``.

        The enclosing resource is rooted at the location or its nearest ancestor that roots one. Every document a parser
        reads schemas from is registered when it is loaded (``prepare_schema_resources``); one that is not would root
        no resource, and no map holds an entry for it.
        """
        resources = self.resources.get(document, ())
        while pointer and pointer not in resources:
            pointer = pointer.rpartition("/")[0]
        return entries.get((document, pointer), default)

    def plain_name_uri(self, document: str, pointer: str, ref: str) -> str:
        """Return the URI a plain-name fragment at a location in a document names.

        A plain name resolves against the base URI of the schema resource enclosing the location; in a document that
        is not registered it stays as written.
        """
        return urljoin(self.resource_entries(self.bases, document, pointer, ""), ref)

    def location(self, absolute: str) -> str | None:
        """Return the location an absolute reference names in a registered schema resource, if any."""
        return None if (found := uri_entry(self.locations, absolute)) is None else f"{found[0]}{found[1]}"


class SchemaGraphView(Protocol):
    """What L1 reads of the schema graph."""

    @property
    def locations(self) -> Mapping[int, SchemaLocation]:
        """The location of every JSON object of the loaded documents, by identity."""


@final
@mutable_record(slots=True)
class DocumentRecord:
    """What the parse knows of a loaded document (L0), which ``SchemaGraphBuilder.documents`` holds by registry name.

    ``path_parts`` are the root parts the document was first prepared at (``JsonSchemaParser._parse_file`` sets them
    again); ``dialect`` is the ``DocumentDialect`` it is read by (``_schema_documents.record_document_dialect``);
    ``loaded`` and ``tree`` are the document as the loader read it and its prepared tree, and ``resources`` the
    record of its schema resources and declarations (``walk_schema_resources``), all from the end of its last
    preparation (None: no preparation ended); ``implicit`` is whether it evaluates schemas as resources without an
    identifier, as OpenAPI component schemas, and ``lenient`` the loaded document when it also embeds resources, as it
    then resolves references against itself; ``converted`` holds the locations of its schemas converted from another
    format, each with those below, under the reference-path name they were converted at; ``values`` the value each
    fragment names in ``tree``, by fragment and reading (``SchemaGraphBuilder.pointer_value``), which a new tree starts
    anew. The record ``SchemaGraphBuilder.known`` reads for a document the parse never met is ``_NO_RECORD``, which
    nothing writes.
    """

    path_parts: list[str] | None = None
    dialect: Any = None
    loaded: dict[str, Any] | None = None
    tree: dict[str, Any] | None = None
    implicit: bool = False
    lenient: dict[str, Any] | None = None
    resources: DocumentResources | None = None
    converted: set[SchemaLocation] = field(default_factory=set)
    values: dict[tuple[str, str], object] = field(default_factory=dict)


_NO_RECORD: Final = DocumentRecord()
_UNREAD: Final = object()
"""The value ``SchemaGraphBuilder.pointer_value`` has not read for a fragment yet."""


SCHEMA_GRAPH: Final[ContextVar[SchemaGraphView | None]] = ContextVar("schema_graph", default=None)
"""The schema graph of the parse that runs, which ``Parser.parse`` sets and resets around the whole run."""


@final
class SchemaGraphBuilder:
    """The schema graph of one parse, built as its documents load (L0); the parser that owns it is its only writer.

    The graph keeps the documents alive, so an identity in the location table stays valid for the whole parse.
    ``documents`` holds the record of each document the parse met, by registry name, in the order it first met them;
    ``names`` the registry name of each reference-path name (``_schema_documents.schema_resource_document``);
    ``holds_false_all_of`` whether a document indexed so far holds a JSON object whose ``allOf`` lists ``false``: only
    such a document gives a schema object an ``allOf`` member that is ``false``, the parser writes none.
    """

    __slots__ = (
        "_base_directory",
        "_directories",
        "_documents",
        "_edge_keys",
        "_mount_containers",
        "_mount_roots",
        "_mounted",
        "_schema_reads",
        "_schemas",
        "documents",
        "holds_false_all_of",
        "locations",
        "names",
        "registry",
    )

    def __init__(self) -> None:
        """Start an empty graph."""
        self.locations: dict[int, SchemaLocation] = {}
        self.registry = ResourceRegistry()
        self.documents: dict[str, DocumentRecord] = {}
        self.names: dict[str, str] = {}
        self.holds_false_all_of = False
        self._documents: list[object] = []
        self._mounted: set[int] = set()
        self._mount_roots: set[int] = set()
        self._mount_containers: dict[int, Any] = {}
        self._edge_keys: dict[RefEdge, RefKey] = {}
        self._directories: dict[str, Path] = {}
        self._base_directory: Path | None = None
        self._schema_reads: dict[int, Any] = {}
        self._schemas: dict[tuple[int, type[Any]], Any] = {}

    def record(self, document: str) -> DocumentRecord:
        """Return the record of a document by its registry name, which starts empty the first time it is asked for."""
        return self.documents.setdefault(document, DocumentRecord())

    def known(self, document: str) -> DocumentRecord:
        """Return what the parse knows of a document by its registry name: an empty record for one it never met."""
        return self.documents.get(document, _NO_RECORD)

    def is_converted(self, location: SchemaLocation) -> bool:
        """Return whether the schema at a location is part of a schema converted from another format.

        A root is read under the reference-path name it was converted at, also where the document has several.
        """
        return any(
            root.document == location.document and location.tokens[: len(root.tokens)] == root.tokens
            for root in self.known(self.names.get(location.document, "")).converted
        )

    def edge_key(self, edge: RefEdge, compute: Callable[[RefEdge], RefKey]) -> RefKey:
        """Return the key of an edge, which ``compute`` resolves in the edge's document once, at its first call.

        A ``compute`` that raises records nothing, so the next call raises again.
        """
        if (key := self._edge_keys.get(edge)) is None:
            key = self._edge_keys[edge] = compute(edge)
        return key

    def document_directory(self, document: str, resolve: Callable[[], Path]) -> Path:
        """Return the directory of a local document, which ``resolve`` reads from the file system at the first call.

        ``document`` names the document as reference paths do. The directory is a fact of the document as it loads.
        """
        if (directory := self._directories.get(document)) is None:
            directory = self._directories[document] = resolve()
        return directory

    def base_directory(self, resolve: Callable[[], Path]) -> Path:
        """Return the directory entering the resolver's base path sets, which ``resolve`` reads at the first call."""
        if (directory := self._base_directory) is None:
            directory = self._base_directory = resolve()
        return directory

    def schema(self, raw: object, kind: type[SchemaT], validate: Callable[[], SchemaT]) -> SchemaT:
        """Return the ``kind`` object a JSON object of a loaded document validates to, which ``validate`` makes once.

        Every reader shares it, so none writes it. A value the graph does not locate is validated at every read.
        A ``validate`` that raises records nothing, so the next read raises again.
        """
        if not isinstance(raw, dict) or id(raw) not in self.locations:
            return validate()
        if (schema := self._schemas.get(key := (id(raw), kind))) is None:
            schema = self._schemas[key] = validate()
        return schema

    def pointer_value(self, tree: object, fragment: str, reading: str, read: Callable[[], object]) -> object:
        """Return the value a fragment names in a prepared tree by a reading, which ``read`` walks at the first ask.

        The record of the document whose tree it is keeps it (``DocumentRecord.values``), a missing target too. Any
        other tree, and a root ``mount_in`` may mount into (``mount_root``), which a mount writes, keeps nothing. A
        ``read`` that raises keeps nothing, so the next ask raises again.
        """
        if (
            (location := self.locations.get(id(tree))) is None
            or (document := self.names.get(location.document)) is None
            or (owner := self.documents.get(document)) is None
            or owner.tree is not tree
            or self._mounts_into(tree)
        ):
            return read()
        if (value := (values := owner.values).get(entry := (fragment, reading), _UNREAD)) is _UNREAD:
            value = values[entry] = read()
        return value

    def node(self, raw: object) -> SchemaNodeId | None:
        """Return the node a JSON object of a loaded document is, or None for a value the graph does not locate."""
        location = self.locations.get(id(raw)) if isinstance(raw, dict) else None
        return None if location is None else SchemaNodeId(location)

    @staticmethod
    def with_ref_edges(
        raw: Any,
        root: SchemaLocation,
        document: DocumentId,
        reading: RefReading,
        converted: ConvertedRefs | None = None,
    ) -> Any:
        """Return a loaded document whose `$ref` and `$dynamicRef` keywords are ``ResolvedRef``s, copied on write.

        ``reading`` says how the root, array items and the value under each key are read, and which of these hold
        keywords rather than names; instance data and extensions hold no schemas. ``converted`` says how the
        references of a schema converted from another format name their targets; the value itself is the reference an
        edge carries otherwise.
        A container that is its own ancestor is not descended again. A value that is already a ``ResolvedRef`` stays.
        A copied container keeps its type and attributes, as ``index_document`` copies them.
        """
        active: set[int] = set()

        def visit(value: Any, tokens: tuple[str, ...], entries: str) -> Any:
            if not isinstance(value, (dict, list)) or (value_id := id(value)) in active:
                return value
            active.add(value_id)
            if isinstance(value, list):
                items: list[Any] = []
                for index, item in enumerate(value):
                    items.append(visit(item, (*tokens, str(index)), reading.objects))
                active.discard(value_id)
                if not any(map(is_not, items, value)):
                    return value
                copied = copy(value)
                copied[:] = items
                return copied
            changed: dict[str, Any] = {}
            for key, child in value.items():
                if (child_kind := reading.child(entries, key)) is not None and (
                    updated := visit(child, (*tokens, str(key)), child_kind)
                ) is not child:
                    changed[key] = updated
            if entries in {reading.objects, reading.root}:
                source = SchemaLocation(root.document, tokens)
                for keyword in REF_KEYWORDS:
                    if type(ref := changed.get(keyword, value.get(keyword))) is str:
                        changed[keyword] = _keyword_ref(ref, source, keyword, document, converted)
            active.discard(value_id)
            if not changed:
                return value
            copied = copy(value)
            copied.update(changed)
            return copied

        return visit(raw, root.tokens, reading.root)

    def read_as_schema(
        self, raw: dict[str, Any], location: SchemaLocation, document: DocumentId, reading: RefReading
    ) -> dict[str, Any]:
        """Return the JSON object at ``location`` of a loaded document that a reference names, read as a schema.

        Its `$ref` and `$dynamicRef` keywords, and those of the schemas below it, are ``ResolvedRef``s also where the
        walk of the whole document read it as names or data, as a key of a nested definitions container; ``reading``
        reads the object itself as a schema. A changed object is copied once, at its location.
        """
        if (read := self._schema_reads.get(id(raw))) is None:
            edged = self.with_ref_edges(raw, location, document, reading)
            read = self._schema_reads[id(raw)] = raw if edged is raw else self.mount(edged, location)
        return read

    def is_mounted(self, value: object) -> bool:
        """Return whether a converted schema was indexed at the location of the value it was converted from."""
        return id(value) in self._mounted

    def index_document(
        self,
        raw: Any,
        root: SchemaLocation,
        document: DocumentId | None = None,
        reading: RefReading | None = None,
        converted: ConvertedRefs | None = None,
    ) -> Any:
        """Return a loaded document as a tree and index each of its JSON objects by identity.

        An object that already has another location (a YAML alias, an object the caller shares, a document served
        under several names) is copied for this position, and its holders are copied on write up to the root, so
        neither the loader's nor the caller's objects are written and each object has one location. A container that
        is its own ancestor is a cycle: it is copied once, the back edge points to the copy and is not descended.
        Arrays are not indexed: an array shared between positions is copied when an object in it is. A document with
        a JSON object whose ``allOf`` lists ``false`` is recorded for ``holds_false_all_of``.

        With ``reading``, the same walk makes the `$ref` and `$dynamicRef` keywords of the schemas it reads
        ``ResolvedRef``s of ``document``, as ``with_ref_edges`` reads them, and copies their objects on write.
        """
        locations = self.locations
        ancestors: dict[int, Any] = {}
        reads_refs = set() if reading is None else {reading.objects, reading.root}

        def write(value: dict[Any, Any] | list[Any], value_id: int, key: Any, updated: Any) -> None:
            if (node := ancestors[value_id]) is value:
                ancestors[value_id] = node = copy(value)
            node[key] = updated

        def visit(value: dict[Any, Any] | list[Any], tokens: tuple[str, ...], entries: str | None) -> Any:
            if (ancestor := ancestors.get(value_id := id(value))) is not None:
                if ancestor is value:
                    ancestors[value_id] = ancestor = copy(value)
                return ancestor
            location: SchemaLocation | None = None
            children: Iterable[tuple[Any, Any]]
            if isinstance(value, dict):
                location = SchemaLocation(root.document, tokens)
                seen = locations.get(value_id)
                ancestors[value_id] = copy(value) if seen is not None and seen != location else value
                if (
                    (all_of := value.get("allOf")) is not None
                    and isinstance(all_of, (list, tuple))
                    and any(item is False for item in all_of)
                ):
                    self.holds_false_all_of = True
                children = value.items()
            else:
                ancestors[value_id] = value
                children = enumerate(value)
            for key, child in children:
                if isinstance(child, (dict, list)):
                    kind = (
                        None
                        if reading is None or entries is None
                        else reading.child(entries, key)
                        if location is not None
                        else reading.objects
                    )
                    token = key if type(key) is str else str(key)
                    if (updated := visit(child, (*tokens, token), kind)) is not child:
                        write(value, value_id, key, updated)
            if location is None:
                return ancestors.pop(value_id)
            if entries in reads_refs:
                for keyword in REF_KEYWORDS:
                    if type(ref := ancestors[value_id].get(keyword)) is str:
                        resolved = _keyword_ref(ref, location, keyword, cast("DocumentId", document), converted)
                        write(value, value_id, keyword, resolved)
            node = ancestors.pop(value_id)
            locations[id(node)] = location
            return node

        result = visit(raw, root.tokens, None if reading is None else reading.root)
        self._documents.append(result)
        return result

    def mount(
        self,
        converted: dict[str, Any],
        location: SchemaLocation,
        document: DocumentId | None = None,
        reading: RefReading | None = None,
        refs: ConvertedRefs | None = None,
    ) -> dict[str, Any]:
        """Index a schema converted from a value of a loaded document at the location of that value.

        With ``reading``, its references become ``ResolvedRef``s in the same walk (``index_document``).
        """
        mounted = self.index_document(converted, location, document, reading, refs)
        self._mounted.add(id(mounted))
        return mounted

    def mount_root(self, document: dict[str, Any]) -> dict[str, Any]:
        """Return the root that ``mount_in`` mounts converted schemas under for a loaded document.

        It is a copy of the document's root, located as that root, which the graph owns; a converted schema and a root
        the graph already owns are their own.
        """
        if self._mounts_into(document):
            return document
        root = copy(document)
        self.locations[id(root)] = self.locations[id(document)]
        self._documents.append(root)
        self._mount_roots.add(id(root))
        return root

    def _mounts_into(self, root: object) -> bool:
        """Return whether a root is one the graph owns, which ``mount_root`` gives itself and ``mount_in`` writes."""
        return id(root) in self._mounted or id(root) in self._mount_roots

    def mount_in(self, root: dict[str, Any], container: str, key: str, converted: dict[str, Any]) -> None:
        """Mount a converted schema at ``key`` of ``container`` under a root from ``mount_root``.

        The first mount copies the container the document holds, or starts an empty one, so the document is not
        written; a container that is not a JSON object cannot hold the schema.
        """
        if (mounts := self._mount_containers.get(id(root))) is None:
            mounts = self._mount_containers[id(root)] = root[container] = copy(root.get(container, {}))
        mounts[key] = converted
