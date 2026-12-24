"""What the concern modules of the JSON Schema parser read alike from schema objects, their dumps and JSON documents.

A module-level helper of ``parser/jsonschema.py`` that the functions of two or more concern modules
(``parser/_<concern>.py``) use lives here, below them all, so that no concern module imports another or the public
module. None of them reads the parser. ``parser/jsonschema.py`` imports them too, and keeps the public names of the
JSON pointer walk (``get_model_by_path``, ``split_json_pointer``, ``unescape_json_pointer_segment``) importable.
"""

from __future__ import annotations

from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from typing_extensions import Protocol, Sentinel

from datamodel_code_generator._document_reader import ArrayIndexOutOfRangeError, member, member_key
from datamodel_code_generator._json_pointer import decode_token, fragment_pointer, is_pointer_fragment
from datamodel_code_generator._json_schema import (
    EXTRAS_KEY,
    INSTANCE_DATA_KEYWORDS,
    MODELED_SCHEMA_MAPS,
    REFERENCE_KEYWORDS,
    SCHEMA_MAP_KEYS,
    SCHEMA_POSITIONS,
    admitted_types,
    json_value_type,
    schema_positions,
)
from datamodel_code_generator._openapi_objects import OBJECT_MEMBERS
from datamodel_code_generator._source import YamlValue  # noqa: TC001 - Public annotations support get_type_hints().
from datamodel_code_generator.parser._intersection import (
    ENUM_ENTRY_NAMES,
    INTERSECTED_KEYWORDS,
    JOINT_EXTRAS,
    RULE_PARTS,
    bounds_admit_no_value,
    intersect_keywords,
    kept_enum_entries,
)
from datamodel_code_generator.parser._intersection import json_values_equal as _json_literal_values_equal
from datamodel_code_generator.parser._null_facts import dump_parts_admit_null, enum_entries_skip_null
from datamodel_code_generator.parser._schema_object import _ANNOTATION_KEYWORDS, JsonSchemaObject, _type_null_sources
from datamodel_code_generator.types import DataType, UnionIntFloat

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from datamodel_code_generator.parser._intersection import KeywordIntersection


def _merges_ref_siblings(obj: JsonSchemaObject) -> bool:
    """Return whether a definition reads the sibling keywords of its `$ref` with the schema it names."""
    return obj.has_ref_with_schema_keywords and not obj.is_ref_with_nullable_only


class _RefSiblingsMergerHost(Protocol):
    """What ``with_ref_siblings`` reads of the parser."""

    def _merge_ref_with_schema(self, obj: JsonSchemaObject, where: str | None = None) -> JsonSchemaObject:
        """Return the schema a ``$ref`` names merged with the sibling keywords of the reference."""


def _with_ref_siblings(parser: _RefSiblingsMergerHost, schema: JsonSchemaObject) -> JsonSchemaObject:
    """Return ``schema`` merged with the keywords beside its `$ref` where they are parts of it, else itself."""
    return parser._merge_ref_with_schema(schema) if _merges_ref_siblings(schema) else schema


def _schema_dump(schema: JsonSchemaObject | bool) -> dict[str, Any] | bool:  # ruff: ignore[boolean-annotated-positional-parameter]
    return schema.model_dump(exclude_unset=True, by_alias=True) if isinstance(schema, JsonSchemaObject) else schema


def is_same_site(known: JsonSchemaObject, obj: JsonSchemaObject, *, built: bool = False) -> bool:
    """Return whether two schemas are copies of one site, which stand for one location and hold the same.

    A merge of equal parts repeats their list entries, and the last one counts. In the parse of the site it repeats
    instance data and tuple items at every level; a copy met when the site is ``built`` is another if it holds others.
    """
    exact = {*INSTANCE_DATA_KEYWORDS, "prefixItems"} if built else set()
    return known.schema_location == obj.schema_location and (
        _without_repeated_entries(_without_parts(_schema_dump(known)), exact)
        == _without_repeated_entries(_without_parts(_schema_dump(obj)), exact)
    )


def _without_parts(value: object) -> object:
    """Return a dumped value without the rules its rows keep apart (``RULE_PARTS``), to compare it with another."""
    if not isinstance(value, dict):
        return value
    rest = {key: _without_parts(item) for key, item in value.items() if key not in RULE_PARTS.values()}
    return {key: item for key, item in rest.items() if item or key != EXTRAS_KEY}


def _without_repeated_entries(value: object, exact: AbstractSet[str]) -> object:
    match value:
        case dict():
            kept = exact | {"items"} if exact and isinstance(value.get("items"), list) else exact
            return {key: v if key in kept else _without_repeated_entries(v, exact) for key, v in value.items()}
        case list():
            return [item for index, item in enumerate(value, start=1) if item not in value[index:]]
    return value


def _get_json_value_type(value: object) -> str:
    """Return a JSON Schema primitive type name for a concrete value, ``""`` for a value outside JSON."""
    return json_value_type(value) or ""


def _json_value_admitted(schema_types: AbstractSet[str], value: object) -> bool:
    """Return whether the JSON types ``schema_types`` (``admitted_types`` of a ``type``) admit a value.

    A float without a fraction is an integer too.
    """
    return _get_json_value_type(value) in schema_types or (
        isinstance(value, float) and value.is_integer() and "integer" in schema_types
    )


def _constraint_values(obj: JsonSchemaObject, keys: Iterable[str], *, as_numbers: bool = False) -> dict[str, Any]:
    """Return the value of each of ``keys`` that a schema sets, in their order; ``as_numbers`` unwraps a number."""
    return {
        key: value.value if as_numbers and isinstance(value, UnionIntFloat) else value
        for key in keys
        if (value := getattr(obj, key, None)) is not None
    }


def _intersect_dumps(
    parts: Sequence[Mapping[str, Any]],
    row: dict[str, Any],
    *,
    ref_siblings_are_parts: bool = True,
    legacy_rows: Collection[str] = (),
    removes_enum_outside_type: bool = False,
    own_last: bool = True,
) -> KeywordIntersection:
    """Return ``parser/_intersection.py:intersect_keywords`` of dumped schema objects, null by ``all-of-parts``.

    ``removes_enum_outside_type`` removes the ``enum`` values the merged ``type`` rejects (``_json_value_admitted``).
    Without ``own_last`` no part is the site's own keywords, whose declared null the null rule would take.
    """
    return intersect_keywords(
        parts,
        row,
        extras_key=JsonSchemaObject.__extra_key__,
        parts_admit_null=dump_parts_admit_null if own_last else partial(dump_parts_admit_null, own_last=False),
        enum_entries_skip_null=enum_entries_skip_null,
        ref_siblings_are_parts=ref_siblings_are_parts,
        legacy_rows=legacy_rows,
        admits_value=_json_value_admitted if removes_enum_outside_type else None,
    )


_IMPLIED_SUBSCHEMA_KEYWORDS = frozenset({"items", "propertyNames"})
_UNMATCHED_SCHEMA_KEYWORDS = frozenset(schema_positions("unmatched"))


def _schema_keywords(schema: object) -> dict[str, Any] | None:
    """Return the dumped keywords of a schema that assert something (``true`` as ``{}``), or None for ``false``."""
    if schema is True:
        return {}
    if not isinstance(schema, dict):
        return None
    return {key: value for key, value in schema.items() if key not in _ANNOTATION_KEYWORDS}


def _writes_reference(keywords: dict[str, Any]) -> bool:
    return any(keyword in keywords for keyword in REFERENCE_KEYWORDS)


def _schema_implies(declared: object, other: object, *, same_document: bool) -> bool:
    """Return whether every value the dumped schema ``declared`` accepts is shown to meet the dumped schema ``other``.

    ``intersect_keywords`` decides the keywords it intersects (bounds, ``multipleOf``, ``uniqueItems``, ``required``,
    ``pattern``, ``type``, null and ``enum``): ``other`` adds nothing there when the intersection is ``declared``'s
    own value. ``items``, ``propertyNames`` and the schemas of ``properties`` and ``patternProperties`` follow this rule
    recursively, and ``additionalProperties`` where both name the same properties and patterns. ``other`` adds
    nothing with any other keyword applied to the values the others leave (``additionalItems``,
    ``unevaluatedItems``, ``unevaluatedProperties``) only when it is ``true``, and with every other keyword only
    when ``declared`` writes the same value. A schema whose own bounds admit no value adds that to ``declared``,
    and a ``$ref`` of ``other`` is the same reference only when both schemas are read from one document
    (``same_document``).
    """
    if (other_keywords := _schema_keywords(other)) == {} or declared is False:
        return True
    if other_keywords is None or (declared_keywords := _schema_keywords(declared)) is None:
        return False
    if (not same_document and _writes_reference(other_keywords)) or (
        bounds_admit_no_value(other_keywords) and not bounds_admit_no_value(declared_keywords)
    ):
        return False
    intersection = _intersect_dumps([declared_keywords, other_keywords], {**other_keywords, **declared_keywords})
    return (
        not intersection.unsatisfiable
        and not intersection.untaken_patterns
        and intersection.keywords == declared_keywords
        and all(
            _keyword_implies(keyword, declared_keywords, other_keywords, same_document=same_document)
            for keyword in other_keywords
            if keyword not in INTERSECTED_KEYWORDS
        )
    )


def _keyword_implies(keyword: str, declared: dict[str, Any], other: dict[str, Any], *, same_document: bool) -> bool:
    """Return whether the value of one keyword of ``other``, which ``declared`` also writes, adds no assertion."""
    declared_value = declared[keyword]
    other_value = other[keyword]
    if keyword in SCHEMA_MAP_KEYS and isinstance(other_value, dict):
        return isinstance(declared_value, dict) and all(
            _schema_implies(declared_value[name], schema, same_document=same_document)
            if name in declared_value
            else _schema_keywords(schema) == {}
            for name, schema in other_value.items()
        )
    if keyword in _IMPLIED_SUBSCHEMA_KEYWORDS and not isinstance(other_value, list):
        return _schema_implies(declared_value, other_value, same_document=same_document)
    if keyword in _UNMATCHED_SCHEMA_KEYWORDS:
        return _schema_keywords(other_value) == {} or (
            keyword == "additionalProperties"
            and all(set(declared.get(names) or ()) == set(other.get(names) or ()) for names in MODELED_SCHEMA_MAPS)
            and _schema_implies(declared_value, other_value, same_document=same_document)
        )
    if keyword == JsonSchemaObject.__extra_key__ and isinstance(other_value, dict):
        return isinstance(declared_value, dict) and all(
            key in declared_value and _json_literal_values_equal(declared_value[key], value)
            for key, value in other_value.items()
        )
    return _json_literal_values_equal(declared_value, other_value)


class _IntersectionReaderHost(Protocol):
    """What ``_intersect_parts`` reads of the parser."""

    @property
    def _legacy_intersection(self) -> frozenset[str]:
        """The ``legacy-*`` rows of the schema intersection the run keeps."""

    def _warn_intersection(self, where: str, intersection: KeywordIntersection, *parts: str) -> None:
        """Warn about the keywords of an intersection whose parts have no value in common, and its untaken patterns."""


def _intersect_parts(
    parser: _IntersectionReaderHost,
    dumps: Sequence[Mapping[str, Any]],
    row: dict[str, Any],
    *,
    where: str | None = None,
    parts: tuple[str, ...] = (),
    ref_siblings_are_parts: bool = True,
    legacy_rows: Collection[str] = (),
    own_last: bool = True,
) -> KeywordIntersection:
    """Return the intersection of dumped schemas (``_intersect_dumps``), warned about at ``where`` where given.

    The ``enum`` values the merged ``type`` rejects go unless ``legacy-enum-outside-type-kept`` is kept; ``parts``
    names the parts in the warning.
    """
    intersection = _intersect_dumps(
        dumps,
        row,
        ref_siblings_are_parts=ref_siblings_are_parts,
        legacy_rows=legacy_rows,
        removes_enum_outside_type="legacy-enum-outside-type-kept" not in parser._legacy_intersection,
        own_last=own_last,
    )
    if where is not None:
        parser._warn_intersection(where, intersection, *parts)
    return intersection


def _declares_key_keywords(obj: JsonSchemaObject) -> bool:
    """Return whether a schema declares the keywords of a map's keys: patternProperties or any propertyNames.

    A ``propertyNames: false`` counts too; ``_schema_object._has_map_key_keywords`` leaves it out.
    """
    return bool(obj.patternProperties) or obj.propertyNames is not None


def _is_object_only_type(type_: str | list[str] | None) -> bool:
    match type_:
        case None | "object" | ["object"]:
            return True
    return False


def _object_map_other_types(obj: JsonSchemaObject) -> list[str] | None:
    match obj.type:
        case list() as types if "object" in types and not set(types) <= {"object", "null"}:
            return types
    return None


_ARRAY_ITEMS_CONSTRAINT_FIELDS = frozenset(schema_positions("modeled", "array"))


def _enum_without_positions(obj: JsonSchemaObject, excluded: Collection[int]) -> JsonSchemaObject:
    """Return a copy of an enum schema without the values at the ``excluded`` positions, with their x-enum entries.

    Each entry stays with its value, matched as ``parse_enum`` matches them.
    """
    skip_null = _enum_entries_skip_null(obj)
    return obj.model_copy(
        update={
            "enum": [value for position, value in enumerate(obj.enum) if position not in excluded],
            **{
                field: kept_enum_entries(
                    obj.enum, entries, lambda position: position not in excluded, skips_null=skip_null, keeps_extra=True
                )
                for _, field in ENUM_ENTRY_NAMES
                if (entries := getattr(obj, field))
            },
        }
    )


def _enum_entries_skip_null(obj: JsonSchemaObject) -> bool:
    """Return whether the x-enum entries of a schema are matched to its enum values without null.

    The class of a string or nullable enum leaves out the null the enum lists, and its entries skip it too.
    """
    return enum_entries_skip_null(_type_null_sources(obj))


_LIGHTWEIGHT_MAX_DEPTH: Final = 3
_LIGHTWEIGHT_MAX_UNION_ELEMENTS: Final = 5


class _AllOfItemGroups(NamedTuple):
    """The allOf members of one schema by the part of its lightweight type each one gives."""

    refs: list[JsonSchemaObject]
    ref_data_types: list[DataType]
    primitives: list[JsonSchemaObject]
    constraint_only: list[JsonSchemaObject]
    objects: list[JsonSchemaObject]


_NUMERIC_TYPE_DOMAIN: Final = frozenset({"integer", "number", "null"})


def _numeric_type_domain(schema_type: str | list[str]) -> frozenset[str] | None:
    """Return the types a ``type`` of numeric and null types admits (``admitted_types``), or None for another type."""
    types = frozenset((schema_type,) if isinstance(schema_type, str) else schema_type)
    return admitted_types(types) if types <= _NUMERIC_TYPE_DOMAIN else None


_INHERITED_ARRAY_EXTRA_CONSTRAINT_FIELDS = JOINT_EXTRAS["contains"]


def _without_contains_keywords(extras: Mapping[str, Any]) -> dict[str, Any]:
    """Return extension keywords without ``contains`` and its bounds (``_INHERITED_ARRAY_EXTRA_CONSTRAINT_FIELDS``)."""
    return {key: value for key, value in extras.items() if key not in _INHERITED_ARRAY_EXTRA_CONSTRAINT_FIELDS}


def unescape_json_pointer_segment(segment: str) -> str:
    return decode_token(segment)


_MISSING_JSON_POINTER = Sentinel("_MISSING_JSON_POINTER")


def get_model_by_path(
    schema: dict[str, YamlValue] | list[YamlValue], keys: list[str] | list[int], *, refuse_scalar: bool = False
) -> YamlValue:
    """Retrieve a model from schema by traversing raw JSON Pointer keys (``_get_model_by_decoded_path``)."""
    return _get_model_by_decoded_path(
        schema,
        [unescape_json_pointer_segment(key) if isinstance(key, str) else key for key in keys],
        refuse_scalar=refuse_scalar,
    )


def _get_model_by_decoded_path(
    schema: dict[str, YamlValue] | list[YamlValue],
    keys: Sequence[str | int],
    *,
    or_missing: bool = False,
    refuse_scalar: bool = False,
) -> Any:
    """Retrieve a model after JSON Pointer tokens have already been decoded.

    Each key's member is read by row ``refusing`` (``_document_reader.member``). A key a dict lacks, and any key below
    a value that is no container, reads as ``{}``, and an index a list lacks raises; under ``or_missing`` they are the
    sentinel. Row ``legacy-cycle-through-scalar`` (``refuse_scalar``): the check for a reference cycle counts a walk
    through a value that is no container as a target that cannot be loaded, so it raises ``NotImplementedError``.
    """
    if not keys:
        if isinstance(schema, dict):
            return schema
        msg = (  # pragma: no cover - not proven unreachable
            f"Does not support json pointer to array. schema={schema}, key={keys}"
        )
        raise NotImplementedError(msg)  # pragma: no cover - not proven unreachable
    current: YamlValue = schema
    for index, key in enumerate(keys):
        try:
            value = member(current, str(key), "refusing")
        except KeyError:
            value = _MISSING_JSON_POINTER if or_missing else {}
        except ArrayIndexOutOfRangeError:
            if not or_missing:
                raise
            value = _MISSING_JSON_POINTER
        if value is _MISSING_JSON_POINTER or index == len(keys) - 1:
            return value
        if not isinstance(value, (dict, list)):
            if refuse_scalar:
                msg = f"Cannot traverse non-container value. schema={current}, key={keys[index:]}"
                raise NotImplementedError(msg)
            return _MISSING_JSON_POINTER if or_missing else {}
        current = value
    raise AssertionError


def unescaped_slash_pointer(document: object, tokens: Sequence[str | int]) -> str | None:
    """Return the pointer of a key holding ``/`` that the unescaped ``/`` of ``tokens`` splits, or None.

    ``tokens`` name no node. Where the tokens from one onward, joined by ``/``, are a key of the dict the tokens before
    them reach, the pointer of that key is returned with its ``/`` escaped (``/definitions/user~1created``).
    """
    node = document
    for index, token in enumerate(tokens):
        if not isinstance(node, dict):
            return None
        if index < len(tokens) - 1 and (key := "/".join(map(str, tokens[index:]))) in node:
            return fragment_pointer((*tokens[:index], key))
        if (node := node.get(str(token), _MISSING_JSON_POINTER)) is _MISSING_JSON_POINTER:
            return None
    raise AssertionError


SlashNames = Literal["joined", "uri"]
"""How a JSON pointer reads a ``/`` it writes unescaped inside a name: row ``joined`` joins the parts from a part that
names no member, the most first, into a key the object holds; row ``uri``, that of --read-escaped-ref-pointers, joins
them only into a name that holds ``://``, as JSON Pointer reads every other unescaped ``/`` as a separator."""
PointerReading = (
    SlashNames | Literal["legacy-split-pointer-tokens", "legacy-drop-empty-tokens", "legacy-cycle-through-scalar"]
)
"""How a reader of a reference splits its fragment (``ref_fragment_tokens``): the parser's ``SlashNames``, or the legacy
row of its call site; ``legacy-cycle-through-scalar`` also refuses a walk through a value that is no container."""


def ref_fragment_tokens(document: Any, fragment: str, reading: PointerReading) -> list[str]:
    """Return the decoded tokens a reference fragment names in a loaded document, as ``reading`` splits it."""
    match reading:
        case "joined" | "uri":
            return split_json_pointer(document, fragment, names=reading)
        case "legacy-split-pointer-tokens":
            tokens = fragment.split("/")[1:]
        case _:
            tokens = [token for token in fragment.split("/") if token]
    return list(map(unescape_json_pointer_segment, tokens))


def split_json_pointer(
    schema: dict[str, YamlValue] | list[YamlValue], pointer: str, *, names: SlashNames = "joined"
) -> list[str]:
    """Split a JSON pointer into path parts, preserving slash-containing dict keys (``SlashNames``)."""
    return _split_json_pointer(schema, pointer, names=names)[0]


def _split_json_pointer(
    schema: dict[str, YamlValue] | list[YamlValue], pointer: str, *, names: SlashNames = "joined"
) -> tuple[list[str], list[str]]:
    """Split a JSON pointer into lookup and reference path parts, reading an unescaped ``/`` by ``names``."""
    raw_parts = pointer.removeprefix("/").split("/") if pointer else []
    if "://" not in pointer and "~1" not in pointer:
        return [unescape_json_pointer_segment(part) for part in raw_parts], raw_parts

    parts: list[str] = []
    reference_parts: list[str] = []
    current: YamlValue = schema
    index = 0
    while index < len(raw_parts):
        if isinstance(current, dict):
            direct_key = unescape_json_pointer_segment(raw_parts[index])
            if (held_key := member_key(current, direct_key)) in current:
                parts.append(direct_key)
                reference_parts.append(raw_parts[index])
                current = current[held_key]
                index += 1
                continue

            matched_key: str | None = None
            matched_end = index
            for end in range(len(raw_parts), index, -1):
                key = unescape_json_pointer_segment("/".join(raw_parts[index:end]))
                if key in current and (names == "joined" or "://" in key):
                    matched_key = key
                    matched_end = end
                    break
            if matched_key is None:
                matched_key = unescape_json_pointer_segment(raw_parts[index])
                matched_end = index + 1
            parts.append(matched_key)
            reference_parts.append("/".join(raw_parts[index:matched_end]))
            current = current.get(matched_key, {})
            index = matched_end
            continue
        part = unescape_json_pointer_segment(raw_parts[index])
        parts.append(part)
        reference_parts.append(raw_parts[index])
        if isinstance(current, list):  # pragma: no branch
            try:
                current = member(current, part, "refusing")
            except ArrayIndexOutOfRangeError:
                parts.extend(unescape_json_pointer_segment(part) for part in raw_parts[index + 1 :])
                reference_parts.extend(raw_parts[index + 1 :])
                return parts, reference_parts
        index += 1
    return parts, reference_parts


_DOCUMENT_KEYWORDS: Final[Mapping[str, Literal["data", "entries", "edge-entries", "holder"]]] = MappingProxyType({
    **dict.fromkeys((name for members in OBJECT_MEMBERS.values() for name in members), "holder"),
    **dict.fromkeys(
        (*INSTANCE_DATA_KEYWORDS, "discriminator", "links", "security", "server", "serverVariables", "servers"), "data"
    ),
    **dict.fromkeys(
        (
            *("callbacks", "channels", "content", "encoding", "messages"),
            *("operations", "parameters", "responses", "webhooks"),
        ),
        "entries",
    ),
    **dict.fromkeys(("bindings", "paths"), "edge-entries"),
    **dict.fromkeys(
        (
            *("channel", "components", "message", "messageTraits", "operationTraits", "payload", "pathItems"),
            *("publish", "reply", "requestBodies", "schemas", "subscribe", "traits", "x-propertyNames"),
        ),
        "holder",
    ),
})
"""The keywords of a document object beside the subschema keywords (``SCHEMA_POSITIONS``), by what their value holds.

``data``: instance data, discriminator objects, links, security requirements and servers, which hold no schemas.
``entries``: a map of named entries, whose keys are names. ``edge-entries``: one that only `$ref` edges read as names.
``holder``: schemas or the objects around them: every member of ``OBJECT_MEMBERS`` that a later group does not list as
data or entries (later groups win), and the keywords listed last. An extension (``x-``) is data unless listed. Each walk
reads it through its view.
"""
_NON_SCHEMA_KEYWORDS: Final = frozenset(key for key, role in _DOCUMENT_KEYWORDS.items() if role == "data")
"""The keywords whose values hold no schemas (data); the read of a whole document reads every other key (row
``legacy-read-document-every-key``), `$ref` edges below the root only those of ``_REF_EDGE_KEYWORDS``."""
_DocumentEntries = Literal["object", "names", "maps"]


def _document_child_entries(
    entries: _DocumentEntries, key: object, named_entry_maps: frozenset[str]
) -> _DocumentEntries | None:
    if entries == "names":
        return "object"
    if key in _NON_SCHEMA_KEYWORDS or (isinstance(key, str) and key.startswith("x-") and key not in _DOCUMENT_KEYWORDS):
        return None
    child: _DocumentEntries = "object"
    match entries, key:
        case "maps", _:
            child = "names"
        case "object", "components":
            child = "maps"
        case "object", str() if key in named_entry_maps:
            child = "names"
    return child


_RefEdgeEntries = Literal["root", "object", "names", "maps"]
_REF_EDGE_NAME_MAPS: Final = frozenset(key for key, role in _DOCUMENT_KEYWORDS.items() if role == "edge-entries")
_REF_EDGE_KEYWORDS: Final = frozenset(SCHEMA_POSITIONS).union(_DOCUMENT_KEYWORDS.keys() - _NON_SCHEMA_KEYWORDS)
"""The view of `$ref` edges: the keywords of a schema, path item, operation or message object under which another such
object is read, the subschema keywords and every keyword of the table that holds no data."""


def _ref_edge_child_entries(
    entries: _RefEdgeEntries, key: object, named_entry_maps: frozenset[str]
) -> _DocumentEntries | None:
    """Return how the value under a key of a document object is read for `$ref` edges, or None for data.

    Below the root, only the keywords that hold schemas or the objects around them are read; names of OAuth scopes,
    discriminator mappings and unknown keywords are data, so a `$ref` key there is not a reference. The keys of the
    root are read as written, since a referenced document names its schemas there.
    """
    if entries == "object" and key not in _REF_EDGE_KEYWORDS:
        return None
    read: _DocumentEntries = "object" if entries == "root" else entries
    return _document_child_entries(read, key, named_entry_maps | _REF_EDGE_NAME_MAPS)


def _is_plain_name_fragment(ref: str) -> bool:
    return ref.startswith("#") and not is_pointer_fragment(ref[1:])
