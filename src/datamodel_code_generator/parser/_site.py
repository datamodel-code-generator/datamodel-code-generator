"""One reading of a schema site whose keywords, ``$ref``, allOf members and unions apply to one value together.

``plain_site`` reads the parts of a site into the alternatives they leave together, each one row of keywords
(``_alternatives``), and writes them as a plain schema: one alternative is that schema, or the reference it still
equals, and several are an ``anyOf``. The parts of one alternative meet in ``_conjoin`` alone, which leaves their
keywords to the intersection of the parser (``_intersect_dumps``). Two schemas of one position (items, map values, key
names) become an ``allOf`` there, which the reading of that position reads. A site that needs a class built of several
parts, and one whose parts do not combine (``_KeepsSiteError``), stays as it is written.
"""

from __future__ import annotations

from collections import Counter
from contextlib import suppress
from dataclasses import replace
from itertools import chain, groupby
from operator import attrgetter
from typing import TYPE_CHECKING, Any, Final, Literal, Protocol, TypeAlias, TypeGuard, final
from warnings import warn

from datamodel_code_generator._constraint_applicability import (
    ARRAY_KEYWORDS,
    NUMBER_KEYWORDS,
    STRING_KEYWORDS,
    literal_check,
)
from datamodel_code_generator._json_schema import (
    admitted_types,
    declared_types,
    json_type,
    json_value_key,
    non_null_types,
    same_bool_kinds,
    schema_positions,
)
from datamodel_code_generator._records import field, record
from datamodel_code_generator.parser import _schema_refs
from datamodel_code_generator.parser._intersection import (
    BRANCH_COMBINATION_LIMIT,
    ENUM_METADATA_KEYWORDS,
    INTERSECTED_KEYWORDS,
    branch_combinations,
    inherits_keyword,
)
from datamodel_code_generator.parser._null_facts import dump_null_sources, resolve_null_facts
from datamodel_code_generator.parser._schema_object import (
    SCHEMA_AFFECTING_KEYWORDS,
    JsonSchemaObject,
    _dump_location,
    _is_false_all_of,
    _locate_dump,
    _located,
)
from datamodel_code_generator.parser._schema_reading import (
    _enum_without_positions,
    _intersect_dumps,
    _json_value_admitted,
    _schema_implies,
)
from datamodel_code_generator.parser._value_keywords import (
    ValueKeywordsHost,
    _literal_constraints,
)
from datamodel_code_generator.reference import named_location

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from datamodel_code_generator.enums import AllOfMergeMode
    from datamodel_code_generator.parser._schema_graph import _TargetNode
    from datamodel_code_generator.reference import SchemaLocation

AS_WRITTEN_KEY: Final = "_as_written"
"""The mark of a union member that is not read as a site (``as_written``)."""
_Row: TypeAlias = dict[str, Any]
"""The keywords of one alternative, those of the extension fields among them, without annotations."""

OBJECT_KEYWORDS: Final = frozenset({*schema_positions("object"), "required", "minProperties", "maxProperties"})
"""The keywords that constrain objects only, which the values beside the object branches of an allOf do not meet."""
_KIND_KEYWORDS: Final[Mapping[str, frozenset[str]]] = {
    "string": STRING_KEYWORDS | {"contentEncoding", "contentMediaType"},
    "integer": NUMBER_KEYWORDS,
    "array": ARRAY_KEYWORDS.union(schema_positions("array"), ("minContains", "maxContains")),
    "object": OBJECT_KEYWORDS,
}
"""The keywords that constrain the values of one JSON type only; a ``type`` with numbers admits ``integer``."""
_MODEL_KEYWORDS: Final = frozenset({"$ref", "allOf", "anyOf", "oneOf", "properties", "required"})
_NAMES: Final = frozenset({"id", "$id", "$anchor", "$schema", "$comment", "$defs", "definitions"})
"""The annotations that name one schema or hold others: no other schema takes them."""
_HELD: Final = ("items", "additionalProperties", "propertyNames")
"""The positions whose schemas two parts of a site conjoin."""
_SHARED_POSITIONS: Final = (
    frozenset({"prefixItems", "items", "additionalItems"}),
    frozenset({"patternProperties", "additionalProperties"}),
)
"""The positions that cover what the others of the same part leave: parts that write unlike ones do not combine."""
_UNREAD: Final = frozenset({
    *schema_positions("unevaluated"), "dependentSchemas", "dependencies", "dependentRequired", "discriminator",
    "$dynamicRef", "$recursiveRef", "x-python-type", "x-python-import", "customTypePath", "extends",
})  # fmt: skip
"""The keywords that speak about the other parts of their site or name its type: a site with one keeps its form."""
_READ_TOGETHER: Final = INTERSECTED_KEYWORDS | {"const", *ENUM_METADATA_KEYWORDS}
"""The keywords that the intersection of the parser reads from every part."""
_REQUIRED_OF_A_MAP: Final = "the `required`"
"""What a warning calls the names that parts require of a map, whose type checks none."""
_CONDITIONS: Final = frozenset({"not", "if", "then", "else"})
_UNCHECKED: Final = _CONDITIONS | {"contains", "minContains", "maxContains"}
"""The keywords no type checks, which the site names in a warning."""
_VALUE_KEYWORDS: Final = SCHEMA_AFFECTING_KEYWORDS.union(_UNREAD, _UNCHECKED, ENUM_METADATA_KEYWORDS)
"""The keywords that say something about the value; any other one is an annotation, one that no reader knows too."""


@final
class _KeepsSiteError(Exception):
    """The parts of a site do not combine into plain alternatives: the site keeps the form it is written in."""


@final
@record
class Alternative:
    """One way a value meets every part read so far: its keywords, and the schema as written it still equals.

    With ``Key`` an integer or a string, the ``$ref`` in ``{"allOf": [{"$ref": "#/$defs/Key"}, {"maxLength": 9}]}`` has
    two alternatives, whose ``row`` is ``{"type": "integer"}`` and ``{"type": "string"}``. Both are their own
    ``written``, and one of the two of that ``$ref`` (``union``). A length says nothing about an integer, so the first
    one stays as it is. The second one becomes ``{"type": "string", "maxLength": 9}``, which neither part writes. The
    site is the ``anyOf`` of the two. With a ``description`` in place of the length both are unchanged, so the site is
    the ``$ref``.
    """

    row: _Row
    written: _Row | None = None
    """The part that has no less to say than the row, a ``$ref`` or the schema of a member, None for a new schema."""
    union: tuple[_Row, int] | None = None
    """The reference whose alternatives this one belongs to, unchanged, and how many it has."""
    discriminator: object = field(default=None, compare=False)
    """The ``discriminator`` of the union that this one is of, which a union of its classes keeps."""
    adds_null: bool = field(default=False, compare=False)
    """Whether an inline part writes ``nullable`` beside no ``type``: it then adds null to the whole site."""
    notes: _Row = field(default_factory=dict, compare=False)
    """The annotations of the inline parts, the first part's first, which the site takes."""
    target_notes: _Row = field(default_factory=dict, compare=False)
    """Those of the targets of its ``$ref`` parts, ``readOnly`` among them, where the site names none of them."""
    targets: frozenset[str] = field(default=frozenset(), compare=False)
    """The keys of the schemas that its ``$ref`` parts name, of which one may hold itself (``_holds_itself``)."""
    inline: frozenset[str] = field(default=frozenset(), compare=False)
    """The positions of its ``$ref`` target that hold a class or an enum that has no other name."""
    unchecked: tuple[str, ...] = field(default=(), compare=False)
    """What the parts say that no type checks."""
    untaken: tuple[str, ...] = field(default=(), compare=False)
    """The patterns and formats of the parts beside the first one, which is all that the output checks."""
    patterns: tuple[str, ...] = field(default=(), compare=False)
    """The patterns that the one of its row joins: with a further one all are joined again, as a joined one is not."""


_ANYTHING: Final = Alternative({})
_NULL: Final[_Row] = {"type": "null"}


class SitesHost(ValueKeywordsHost, Protocol):
    """The options and hooks of the parser that the reading of a site takes, beside those of its value keywords."""

    @property
    def allof_merge_mode(self) -> AllOfMergeMode:
        """How the constraints of allOf members merge (``--allof-merge-mode``)."""

    _site_targets: dict[str, list[Alternative] | None]
    """The alternatives of each ``$ref`` target by its key, None for one that is read as the reference alone."""

    _conjoined_sites: dict[tuple[int, ...], tuple[tuple[JsonSchemaObject, ...], JsonSchemaObject | None]]
    """The declarations read together by their ids, with the schema they leave (``conjoined_site``)."""

    def _ref_siblings_apply_to(
        self, schema: JsonSchemaObject, *, legacy: Literal["first-read", "parsed-document", "as-written"]
    ) -> bool:
        """Return whether the keywords beside the ``$ref`` of ``schema`` apply with it (``parser/jsonschema.py``)."""


def plain_site(parser: SitesHost, obj: JsonSchemaObject, *, declares: bool = False) -> JsonSchemaObject:
    """Return a site as the plain schema its parts leave together, ``obj`` itself where it has one part or stays.

    A site stays as written where no value meets its parts and where the output does not hold what they leave. The
    unions of values that an output does not decode (``decodes_unions``) are left out where parts stand beside them. Of
    patterns that no expression joins, and of formats, the first one stands and a warning names the others; what stands
    beside a ``$ref`` and the declarations of one property (``declares``) stay as written, as the nearest one counts.
    """
    if not _has_parts(obj) or (obj.ref and not reads_ref_siblings(parser, obj)):
        return obj
    try:
        alternatives = _in_whole_unions(_alternatives(parser, obj))
    except _KeepsSiteError:
        return obj
    untaken = {*chain.from_iterable(item.untaken for item in alternatives)}
    if not alternatives or _lists_values(obj, alternatives) or (untaken and (declares or obj.ref)):
        return obj
    if _output_refuses(parser, obj, alternatives):
        beside = obj.model_copy(update={"anyOf": [], "oneOf": []})
        of_values = not any("object" in _json_types(item.row) for item in alternatives)
        drops_unions = of_values and (obj.anyOf or obj.oneOf) and not decodes_unions(parser)
        return plain_site(parser, beside) if drops_unions and _has_parts(beside) else obj
    if unchecked := untaken.union(*(item.unchecked for item in alternatives)):
        where = named_location(obj.schema_location, "allOf")
        warn(f"{where}: the generated code does not check {', '.join(sorted(unchecked))} of this schema.", stacklevel=2)
    shared = _shared_notes(parser, alternatives)
    written = _written(parser, alternatives, shared, obj.schema_location)
    annotations = _annotations(obj)
    if obj.nullable is False:
        if "$ref" in written[0]:
            return obj
        annotations["nullable"] = False
    union = "oneOf" if obj.oneOf and not obj.anyOf else "anyOf"
    row = _typed_form(written[0]) if len(written) == 1 else _union_row(alternatives, written, union)
    return _site(parser, obj, {**shared, **row, **annotations})


def _union_row(alternatives: Sequence[Alternative], written: list[_Row], union: str = "anyOf") -> _Row:
    """Return the union of the written alternatives, with the ``discriminator`` where all its classes have one.

    The names that parts require of tagged classes stand beside the union then, as a tag without a ``const`` is the name
    of the ``$ref`` that the member is.
    """
    tags = [item.discriminator for item in alternatives if not _is_null(item)]
    names = [member["allOf"][1]["required"] for member in written if _is_subclass(member)]
    if None in tags or any(tag != tags[0] for tag in tags) or any(wanted != names[0] for wanted in names):
        return {union: written}
    members = [member["allOf"][0] if _is_subclass(member) else member for member in written]
    return {union: members, "discriminator": tags[0]} | ({"required": names[0]} if names else {})


def conjoined_site(
    parser: SitesHost, declarations: tuple[JsonSchemaObject, ...], *, inherited: bool = False
) -> JsonSchemaObject | None:
    """Return the schema that several declarations of one property leave together, the last one's annotations first.

    Where the last one overrides the others (``inherited``), it takes the annotations of theirs that it inherits.
    None where every site is not read by its schema, and where the declarations keep their form as one allOf: the
    merge of the caller stands there. What is found is kept with the declarations (``_conjoined_sites``), which each
    subclass of their models asks for again.
    """
    if not reads_sites(parser):
        return None
    key, kept = (inherited, *map(id, declarations)), parser._conjoined_sites
    if key not in kept:
        kept[key] = declarations, _conjoined(parser, declarations, inherited=inherited)
    return kept[key][1]


def _conjoined(
    parser: SitesHost, declarations: tuple[JsonSchemaObject, ...], *, inherited: bool
) -> JsonSchemaObject | None:
    last = declarations[-1]
    declared = _site(parser, last, _together([_flat(_untagged(declaration)) for declaration in declarations]))
    if (site := plain_site(parser, declared, declares=True)) is declared or _has_parts(site):
        return None
    row = _flat(site)
    for declaration in declarations:
        row.update(_annotations(declaration))
    if inherited:
        own, mode = _annotations(last), parser.allof_merge_mode.value
        left_out = {
            keyword for keyword in row.keys() - own.keys() - _VALUE_KEYWORDS if not inherits_keyword(mode, keyword)
        }
        row = {keyword: value for keyword, value in row.items() if keyword not in left_out}
    return _site(parser, last, row)


def members_as_written(parser: SitesHost, obj: JsonSchemaObject) -> frozenset[int]:
    """Return the ids of the union members that keep their form: theirs is a type the output takes once and repeats."""
    if decodes_unions(parser) or obj.discriminator:
        return frozenset()
    types: dict[int, set[str]] = {}
    for member in (*obj.anyOf, *obj.oneOf):
        with suppress(_KeepsSiteError):
            found = _member_alternatives(parser, member)
            types[id(member)] = {kind for alternative in found for kind in _json_types(alternative.row)}
    repeated = _repeated_types(types.values())
    return frozenset(member for member, kinds in types.items() if kinds & repeated)


def counted_map_site(parser: SitesHost, site: JsonSchemaObject) -> JsonSchemaObject:
    """Return a union member that is a map with property counts as the allOf that names their class, marked so.

    The counts have no place in the type of a union, and any other allOf of one schema is that schema.
    """
    if site.allOf or not _is_counted_map(row := _own_row(site)):
        return site
    if row.get("additionalProperties", True) is True:
        row["additionalProperties"] = {}
    return as_written(_site(parser, site, {**_annotations(site), "allOf": [_located(row, site.schema_location)]}))


def as_written(obj: JsonSchemaObject) -> JsonSchemaObject:
    """Return a site marked to keep its form wherever it is read again."""
    kept = obj.model_copy()
    kept.__dict__[AS_WRITTEN_KEY] = True
    return kept


def reads_sites(parser: SitesHost) -> bool:
    """Return whether every site is read by its schema (``--read-allof-sites-by-their-schema``)."""
    return not keeps_row(parser, "legacy-all-of-site-read-by-position")


def keeps_row(parser: SitesHost, row: str) -> bool:
    """Return whether the parse keeps the ``legacy-*`` row ``row`` of ``parser/_intersection.py:LEGACY_ROWS``."""
    return row in parser._legacy_intersection


def schema_of_row(parser: SitesHost, row: Mapping[str, object]) -> JsonSchemaObject:
    """Return a dumped schema ``row`` validated as the parser's schema object."""
    return parser._schema_object(row)


def _typed_form(row: _Row) -> _Row:
    """Return a schema in the form whose type keeps its null: beside an ``enum`` or a map, or in the ``type``."""
    types = non_null_types(declared_types(row.get("type")))
    bare = _located({key: value for key, value in row.items() if key != "nullable"}, _dump_location(row))
    nullable = row.get("nullable") or "null" in declared_types(row.get("type"))
    if nullable and (_is_typed_map(row) or _is_counted_map(row)):
        return {"anyOf": [_located({**bare, "type": "object"}, _dump_location(row)), _NULL]}
    if not row.get("nullable") or None in row.get("enum", ()):
        return row
    if "enum" in row or "const" in row:
        return {"anyOf": [bare, _NULL]}
    return {**bare, "type": [*types, "null"]} if types else row


def _is_map(row: Mapping[str, object]) -> bool:
    return [*non_null_types(declared_types(row.get("type")))] == ["object"] and "properties" not in row


def _is_counted_map(row: Mapping[str, object]) -> bool:
    return _is_map(row) and not row.keys().isdisjoint(("minProperties", "maxProperties"))


def _is_typed_map(row: Mapping[str, object]) -> bool:
    held = isinstance(row.get("additionalProperties"), dict) or row.keys() & {"patternProperties", "propertyNames"}
    return bool(held) and "properties" not in row


def _in_whole_unions(alternatives: list[Alternative]) -> list[Alternative]:
    """Return the alternatives, each as one of its ``union`` only where all that the union has are there."""
    unions = [(union, len([*items])) for union, items in groupby(alternatives, key=attrgetter("union"))]
    whole = [union for union, count in unions if union and union[1] == count]
    return [item if item.union is None or item.union in whole else replace(item, union=None) for item in alternatives]


def _noted(alternative: Alternative) -> _Row:
    is_reference = alternative.union is not None or "$ref" in (alternative.written or {})
    return alternative.notes if is_reference else {**alternative.target_notes, **alternative.notes}


def _same(parser: SitesHost, value: object, other: object) -> bool:
    """Return whether two values of a schema say one thing: ``True`` is no ``1``, and a ``$ref`` is what it names."""
    return value == other and same_bool_kinds(value, other) and _names_same(parser, value, other)


def _names_same(parser: SitesHost, value: object, other: object) -> bool:
    """Return whether the ``$ref``s of equal values name the same schemas: each document has its ``#/$defs/Item``."""
    if isinstance(value, dict) and isinstance(other, dict):
        return all(_names_same(parser, held, other[keyword]) for keyword, held in value.items())
    if isinstance(value, list) and isinstance(other, list):
        return all(_names_same(parser, *pair) for pair in zip(value, other, strict=True))
    if isinstance(value, _schema_refs.ResolvedRef) and isinstance(other, _schema_refs.ResolvedRef):
        return _schema_refs.ref_path(parser, value) == _schema_refs.ref_path(parser, other)
    return True


def _shared_notes(parser: SitesHost, alternatives: Sequence[Alternative]) -> _Row:
    """Return the annotations that every alternative of a site has, but the title, which names one of several."""
    first, *others = map(_noted, alternatives)
    return {
        keyword: value
        for keyword, value in first.items()
        if (keyword != "title" or not others)
        and all(keyword in other and _same(parser, other[keyword], value) for other in others)
    }


def _written(
    parser: SitesHost, alternatives: Sequence[Alternative], shared: _Row, where: SchemaLocation | None = None
) -> list[_Row]:
    """Return the schemas of the alternatives, one reference for those that are together all it has.

    A schema that several parts give together stands at ``where``, their site.
    """
    written: list[_Row] = []
    in_union = len(alternatives) > 1
    for alternative in alternatives:
        null: list[_Row] = []
        if alternative.union:
            schema = alternative.union[0]
        elif in_union and _is_null(alternative):
            schema = _NULL
        elif _is_subclass(alternative.written):
            schema = _located(alternative.written, where)
            null = [_NULL] if alternative.row.get("nullable") else []
        elif alternative.written is not None:
            schema = _declaring(alternative.written)
        else:
            notes = {key: value for key, value in _noted(alternative).items() if key not in shared and key != "title"}
            form = _typed_form(_located(_declaring(alternative.row), where))
            if in_union and "anyOf" in form:
                form, *null = form["anyOf"]
            schema = _located({**notes, **form}, where)
        written.extend(member for member in (schema, *null) if _position(parser, member, written) == len(written))
    return written


def _others_of_class(row: Mapping[str, object]) -> object:
    """Return what the names hold that a class does not declare, False where it has none or a pattern tells them."""
    return "properties" in row and "patternProperties" not in row and row.get("additionalProperties", True)


def _declaring(row: _Row) -> _Row:
    """Return a class with a property for each name it requires and does not declare, which its class has no field for.

    Such a property holds what the other names of the class hold, and says nothing to a reading (``_own_row``).
    """
    names = [name for name in row.get("required", ()) if name not in row.get("properties", {})]
    if not names or (others := _others_of_class(row)) is False:
        return row
    return _located({**row, "properties": {**row["properties"], **dict.fromkeys(names, others)}}, _dump_location(row))


def _is_null(alternative: Alternative) -> bool:
    return _json_types(alternative.row) == {"null"}


def _lists_values(obj: JsonSchemaObject, alternatives: Sequence[Alternative]) -> bool:
    """Return whether a site is a union whose members list values only, which the enum readers read with its names."""
    if obj.allOf or obj.ref or not {"enum", "const"}.isdisjoint(_own_row(obj)) or any(map(_is_null, alternatives)):
        return False
    return all({"type"} != item.row.keys() <= {"type", "enum", "const"} and item.row for item in alternatives)


def _output_refuses(parser: SitesHost, obj: JsonSchemaObject, alternatives: Sequence[Alternative]) -> bool:
    """Return whether the output cannot hold the plain schema of a site, which then keeps its form.

    One that holds itself through a site of its positions would be read without an end, and an output that decodes some
    unions of values only (msgspec) decodes no value that holds itself and takes one member of each JSON type. A site
    written as one reference is that reference, in msgspec where the site names no other definition. An object that is
    left without fields, of which parts require names, would be a class without them at a definition.
    """
    first, *others = alternatives
    if not others and _REQUIRED_OF_A_MAP in first.unchecked and not _is_typed_map(first.row):
        return True
    written = _written(parser, alternatives, {})
    decodes = decodes_unions(parser)
    named = {part.ref for part in obj.allOf if isinstance(part, JsonSchemaObject) and part.ref}
    if len(written) == 1 and "$ref" in written[0] and (decodes or len(named) == 1):
        return False
    if any(
        any(
            not decodes or (item.written is None and not _is_ref(item.row[keyword]))
            for keyword in item.row.keys() & frozenset().union(*_SHARED_POSITIONS)
        )
        and _holds_itself(parser, item.targets)
        for item in alternatives
    ):
        return True
    if decodes or len(written) == 1:
        return False
    repeated = _repeated_types(_json_types(item.row) for item in alternatives)
    return bool(repeated - {"object"}) or (bool(repeated) and "discriminator" not in _union_row(alternatives, written))


def _holds_itself(parser: SitesHost, targets: Iterable[str]) -> bool:
    return any(_schema_refs.is_ref_circular(parser, target) for target in targets)


def _repeated_types(members: Iterable[set[str]]) -> set[str]:
    """Return the JSON types that more than one member of a union has; null beside null is one null."""
    counts = Counter(chain.from_iterable(members))
    return {kind for kind, count in counts.items() if count > 1 and kind != "null"}


def decodes_unions(parser: SitesHost) -> bool:
    """Return whether the output decodes every union of values and every enum class, which msgspec does not."""
    return parser._output_model_context.decodes_value_unions


def _is_ref(schema: object) -> bool:
    return isinstance(schema, dict) and "$ref" in schema


def _json_types(row: _Row) -> set[str]:
    listed = row["enum"] if "enum" in row else [row["const"]] if "const" in row else []
    return set(declared_types(row.get("type"))) or set(map(json_type, listed))


def _site(parser: SitesHost, obj: JsonSchemaObject, row: Mapping[str, object]) -> JsonSchemaObject:
    return schema_of_row(parser, row).with_schema_location(obj.schema_location)


def reads_ref_siblings(
    parser: SitesHost, schema: JsonSchemaObject, *, legacy: Literal["first-read", "parsed-document"] = "first-read"
) -> bool:
    """Return whether the rules read the keywords beside the ``$ref`` of ``schema``: where its draft applies them.

    The draft is the one of the document parsed at the first read (``_ref_siblings_apply_to`` with ``first-read``).
    """
    return parser._ref_siblings_apply_to(schema, legacy=legacy)


def _flat(schema: JsonSchemaObject, fields: AbstractSet[str] | None = None) -> _Row:
    """Return the keywords of ``schema``, those of the extension fields among them, that keep the locations it has."""
    row = _locate_dump(schema, schema.model_dump(exclude_unset=True, by_alias=True, include=fields))
    extras = row.pop(JsonSchemaObject.__extra_key__, {})
    return _located({**extras, **row}, schema.schema_location)


def _own_row(schema: JsonSchemaObject) -> _Row:
    """Return the keywords ``schema`` writes itself, without annotations, and ``nullable`` where it speaks of its type.

    Beside a ``$ref``, an ``allOf`` or a union it speaks of the whole site, and alone beside no ``type``. A property
    that only declares a required name (``_declaring``) is left to the ``required``.
    """
    typed = schema.type is not None and not _combines(schema)
    row = {
        keyword: value
        for keyword, value in _flat(schema, schema.model_fields_set & _OWN_FIELDS).items()
        if (value is not None or keyword == "const")
        and (keyword != "nullable" or (value and typed))
        and keyword in _VALUE_KEYWORDS
        and (schema.enum or keyword not in ENUM_METADATA_KEYWORDS)
    }
    if "required" in row and (others := _others_of_class(row)) is not False:
        properties = row["properties"].items()
        row["properties"] = {name: held for name, held in properties if held != others or name not in row["required"]}
    return row


def _together(schemas: Sequence[_Row]) -> _Row:
    """Return the allOf of the schemas of one property or position: a ``nullable: false`` takes the others' keyword."""
    if any(row.get("nullable") is False for row in schemas):
        bare = [{keyword: value for keyword, value in row.items() if keyword != "nullable"} for row in schemas]
        return {"allOf": [_located(row, _dump_location(held)) for row, held in zip(bare, schemas, strict=True)]}
    return {"allOf": [*schemas]}


def _combines(schema: JsonSchemaObject) -> bool:
    return bool(schema.ref or schema.allOf or schema.anyOf or schema.oneOf)


def _has_parts(schema: JsonSchemaObject) -> bool:
    """Return whether a site is read as the parts a value meets: an allOf, or a ``$ref``, unions and own keywords.

    A union of one member is that member, as an allOf of one is.
    """
    if not _combines(schema):
        return False
    unions = [members for members in (schema.anyOf, schema.oneOf) if members]
    if schema.allOf or bool(schema.ref) + len(unions) > 1 or any(len(members) == 1 for members in unions):
        return True
    return bool(_own_row(schema))


_VALUE_FIELDS: Final = frozenset(
    name for name, field in JsonSchemaObject.model_fields.items() if (field.alias or name) in _VALUE_KEYWORDS
)
"""The fields of a schema that say something about the value."""
_OWN_FIELDS: Final = (_VALUE_FIELDS | {"extras"}) - {"allOf", "anyOf", "oneOf", "ref"}
"""Those that speak for the schema itself, and not by its parts."""


def _annotations(obj: JsonSchemaObject) -> _Row:
    if not (fields := obj.model_fields_set - _VALUE_FIELDS):
        return {}
    return {keyword: value for keyword, value in _flat(obj, fields).items() if keyword not in _VALUE_KEYWORDS}


def _notes(part: JsonSchemaObject) -> _Row:
    return {keyword: value for keyword, value in _annotations(part).items() if keyword not in _NAMES}


def _alternatives(parser: SitesHost, schema: JsonSchemaObject, *, in_union: bool = False) -> list[Alternative]:
    """Return the alternatives of ``schema``: its ``$ref`` target, allOf members, own keywords and unions together.

    One that is a class with names that another part requires keeps its form, unless it is a member of a union.
    """
    own = _own_row(schema)
    if own.keys() & _UNREAD or (parser.generate_schema_validators and own.keys() & _UNCHECKED):
        raise _KeepsSiteError
    parts = [_target_alternatives(parser, schema)] if schema.ref else []
    parts.extend(_member_alternatives(parser, member) for member in schema.allOf)
    if own:
        row = {keyword: value for keyword, value in own.items() if keyword not in _CONDITIONS}
        parts.append([Alternative(row, unchecked=tuple(f"the `{keyword}`" for keyword in own.keys() & _UNCHECKED))])
    found = parts[0] if len(parts) == 1 and not (schema.anyOf or schema.oneOf) else []
    if not found:
        parts.extend(
            [branch for member in members for branch in _member_alternatives(parser, member, in_union=True)]
            for members in (schema.anyOf, schema.oneOf)
            if members
        )
        if (combinations := branch_combinations(parts, BRANCH_COMBINATION_LIMIT)) is None:
            raise _KeepsSiteError
        for combination in _absorbed(parser, parts, combinations):
            alternative = _conjoin(parser, combination, alone=len(combinations) == 1 and not in_union)
            if alternative is not None and not _is_among(parser, alternative, found):
                found.append(alternative)
    if schema.nullable and (schema.type is None or _combines(schema)):
        return [replace(_with_null(alternative), adds_null=schema.type is None) for alternative in found]
    return found


def _position(parser: SitesHost, schema: _Row | list[_Row | None], listed: Sequence[_Row | list[_Row | None]]) -> int:
    """Return the index of the schema in ``listed`` as JSON compares it, or its length."""
    return next((i for i, one in enumerate(listed) if _same(parser, one, schema)), len(listed))


def _is_among(parser: SitesHost, alternative: Alternative, others: Sequence[Alternative]) -> bool:
    return any(alternative == other and _same(parser, alternative.row, other.row) for other in others)


def _absorbed(
    parser: SitesHost, parts: Sequence[Sequence[Alternative]], combinations: Sequence[tuple[Alternative, ...]]
) -> list[tuple[Alternative, ...]]:
    """Return the combinations without those that hold every part of another one: what meets them meets that one.

    A member of a union that admits every value is a part as well, or the fields of the members beside it would go.
    """
    seen: list[_Row | list[_Row | None]] = []
    said: dict[frozenset[int], tuple[Alternative, ...]] = {}
    for combination in combinations:
        held: set[int] = set()
        for part, alternative in zip(parts, combination, strict=True):
            if alternative.row or len(part) > 1:
                held.add(position := _position(parser, one := [alternative.row, alternative.written], seen))
                if position == len(seen):
                    seen.append(one)
        said.setdefault(frozenset(held), combination)
    alike = len({*map(len, said)}) == 1
    return [combination for one, combination in said.items() if alike or not any(other < one for other in said)]


def _member_alternatives(parser: SitesHost, member: object, *, in_union: bool = False) -> list[Alternative]:
    if not isinstance(member, JsonSchemaObject):
        return [_ANYTHING] if member else []
    if _is_false_all_of(member):
        return []
    if member.ref and member.has_ref_with_schema_keywords and not reads_ref_siblings(parser, member):
        raise _KeepsSiteError
    notes = _notes(member)
    alternatives = [
        replace(alternative, notes={**alternative.notes, **notes})
        for alternative in _alternatives(parser, member, in_union=in_union)
    ]
    if len(alternatives) != 1:
        return alternatives
    written = alternatives[0].written if _combines(member) else _flat(member)
    if written is not None and "$ref" not in written:
        written = _located({**written, **notes}, _dump_location(written))
    return [replace(alternatives[0], written=written)]


def _target_alternatives(parser: SitesHost, schema: JsonSchemaObject) -> list[Alternative]:
    """Return the alternatives of the schema a ``$ref`` names; one that is a class, or the only one, keeps the name.

    A target that does not read as alternatives is the reference alone, which takes no keyword of another part. So is
    any target while it is read: each is read once, and kept as what every ``$ref`` to it has (``_site_targets``).
    """
    ref = schema.ref
    assert ref is not None
    if parser._resolve_external_ref_mapping(ref) is not None:
        raise _KeepsSiteError
    written = _located({"$ref": ref}, schema.schema_location)
    path, targets = _schema_refs.ref_path(parser, ref), parser._site_targets
    if path not in targets:
        node = _schema_refs.load_ref_schema_object(parser, ref)
        if node == schema:
            raise _KeepsSiteError
        targets[path] = None
        with suppress(_KeepsSiteError):
            found = [] if node.is_boolean_schema_false else _alternatives(parser, _untagged(node))
            tag = _flat(node, {"discriminator"}).get("discriminator") if len(found) > 1 else None
            notes, inline = _notes(node), {name for name in _HELD if _is_inline_class(getattr(node, name))}
            targets[path] = [
                replace(
                    item,
                    discriminator=item.discriminator or tag,
                    notes={},
                    target_notes={**item.target_notes, **item.notes, **notes},
                    adds_null=False,
                    targets=frozenset({path}),
                    inline=item.inline | inline,
                )
                for item in found
            ]
    if (alternatives := targets[path]) is None:
        return [Alternative({**_own_row(_schema_refs.load_ref_schema_object(parser, ref)), "$ref": path}, written)]
    union = None if len(alternatives) == 1 else (written, len(alternatives))
    return [replace(item, written=item.written if union else written, union=union) for item in alternatives]


def _is_inline_class(position: object) -> bool:
    return isinstance(position, JsonSchemaObject) and bool(position.properties or position.enum)


def _untagged(target: JsonSchemaObject) -> JsonSchemaObject:
    """Return a union without its ``discriminator``, which says nothing about a value that its members do not."""
    return target.model_copy(update={"discriminator": None}) if target.anyOf or target.oneOf else target


def _with_null(alternative: Alternative) -> Alternative:
    """Return an alternative of a site whose ``nullable`` stands beside no ``type``: it adds null to what they admit.

    An ``enum`` that does not list null does not take it from the ``nullable`` beside itself.
    """
    if alternative.row.get("nullable") and (alternative.adds_null or None in alternative.row.get("enum", (None,))):
        return alternative
    written, union = alternative.written, alternative.union
    return replace(
        alternative,
        row={**alternative.row, "nullable": True},
        written=written if _is_subclass(written) else _or_null(written) if written and "$ref" in written else None,
        union=union and (_or_null(union[0]), union[1]),
    )


def without_site_null(parser: SitesHost, obj: JsonSchemaObject, site: JsonSchemaObject) -> JsonSchemaObject | None:
    """Return the ``$ref`` of a site ``obj`` that is read as that ``$ref`` or null, else None.

    The null is the one the site adds (``_or_null``) or that of a ``nullable`` target, which a ``$ref`` gives neither a
    union nor a definition.
    """
    if site is obj:
        return None
    if site.ref:
        return site if _schema_refs.load_ref_schema_object(parser, site.ref).nullable else None
    match site.anyOf:
        case [JsonSchemaObject(ref=str()) as member, JsonSchemaObject(type="null")]:
            return None if _own_row(site) else member
    return None


def names_model(
    parser: SitesHost,
    schema: JsonSchemaObject,
    visited: frozenset[_TargetNode] = frozenset(),
    *,
    in_union: bool = False,
) -> bool:
    """Return whether a schema is a class with fields: no map, union, array or value, by its ``$ref`` or allOf too.

    With ``in_union`` a union that has such a member is one.
    """
    site = plain_site(parser, schema)
    if site.ref:
        target = _schema_refs.unvisited_ref_target(parser, site.ref, visited)
        return target is not None and names_model(parser, *target, in_union=in_union)
    if site.properties or (site.is_object and not _is_typed_map(_own_row(site))):
        return True
    members = (*site.allOf, *site.anyOf, *site.oneOf) if in_union else site.allOf
    return any(
        isinstance(member, JsonSchemaObject) and names_model(parser, member, visited, in_union=in_union)
        for member in members
    )


def _or_null(schema: Mapping[str, object]) -> _Row:
    """Return a ``$ref`` with the null of its site, which also a required property or an item admits."""
    return {"anyOf": [schema, _NULL]}


def _admits_null(row: Mapping[str, object]) -> bool:
    """Return whether the keywords of a row admit null; a class does where its ``type`` lists it."""
    if row.get("nullable"):
        return True
    if "const" in row:
        return row["const"] is None
    if "$ref" in row or "properties" in row:
        return "null" in declared_types(row.get("type"))
    return bool(resolve_null_facts(dump_null_sources(row), "all-of-union").admits_null)


def _conjoin(parser: SitesHost, parts: Sequence[Alternative], *, alone: bool) -> Alternative | None:
    """Return the alternative that meets every part, None where no value does: the one place parts of a site meet.

    An untyped inline part that writes ``nullable`` adds null to the site, as one beside the allOf does. The names that
    a part without properties requires are met last, by the class that the others leave (``_requiring``).
    """
    notes: _Row = {}
    target_notes: _Row = {}
    said: list[Alternative] = []
    targets = frozenset().union(*(part.targets for part in parts))
    for part in parts:
        notes = {**part.notes, **notes}
        target_notes = {**part.target_notes, **target_notes}
        if part.row and not _is_among(parser, part, said) and part.row.keys() != {"nullable"}:
            said.append(part)
    names: dict[str, None] = {}
    if len(said) > 1:
        names = dict.fromkeys(name for part in said if _only_requires(part.row) for name in part.row["required"])
        said = [part for part in map(_without_names, said) if part.row]
    alternative = said[0] if said else next(filter(_is_named, parts), _ANYTHING)
    if len(said) > 1:
        if (met := _intersection(parser, said, targets)) is None:
            return None
        whole = [part for part in said if _adds_nothing(met.row, part)]
        named = [*filter(_is_named, whole)]
        names_class = any("$ref" in (part.written or {}) for part in said)
        if not named and (names_class or not whole) and (_keeps_inline(said) or met.row.keys() & _MODEL_KEYWORDS):
            raise _KeepsSiteError
        alternative = replace((*named, *whole, met)[0], untaken=met.untaken)
    if names:
        alternative = _requiring(parser, alternative, [*names], alone=alone)
    adds_null = any(part.adds_null for part in parts)
    if adds_null:
        alternative = _with_null(alternative)
    return replace(
        alternative,
        notes=notes,
        target_notes=target_notes,
        adds_null=adds_null,
        targets=targets,
        unchecked=(*chain.from_iterable(part.unchecked for part in parts), *alternative.unchecked),
        untaken=(*chain.from_iterable(part.untaken for part in parts), *alternative.untaken),
    )


def _keeps_inline(parts: Sequence[Alternative]) -> bool:
    """Return whether an inline class of a position belongs to its definition alone.

    A site that says nothing about it would write the class again, and a closed one takes no name of another part.
    """
    return any(
        sum(keyword in other.row for other in parts) == 1 or part.row[keyword].get("additionalProperties") is False
        for part in parts
        for keyword in part.inline & part.row.keys()
    )


def _only_requires(row: _Row) -> bool:
    """Return whether a part requires names of the class that another part is."""
    return row.keys() & _MODEL_KEYWORDS == {"required"}


def _without_names(part: Alternative) -> Alternative:
    if not _only_requires(part.row):
        return part
    row = {keyword: value for keyword, value in part.row.items() if keyword != "required"}
    return replace(part, row=row, written=None, union=None)


def _requiring(parser: SitesHost, part: Alternative, names: list[str], *, alone: bool) -> Alternative:
    """Return what a part is with names that other parts require: a class takes them, and any other value has none.

    No type checks those of a map. A site that is no union (``alone``) keeps its form, which is a subclass already.
    """
    row, types = part.row, _json_types(part.row)
    if (types and "object" not in types) or {*names} <= {*row.get("required", ())}:
        return part
    if _is_typed_map(row) or (_is_map(row) and not alone):
        return replace(part, unchecked=(_REQUIRED_OF_A_MAP,))
    is_class = "properties" in row or names_model(parser, schema_of_row(parser, part.written or row))
    if alone or not is_class or _is_subclass(part.written):
        raise _KeepsSiteError
    required = {"required": [*dict.fromkeys((*row.get("required", ()), *names))]}
    is_inline = "properties" in row and "$ref" not in (part.written or {})
    written = None if is_inline else {"allOf": [part.written, {"required": names}]}
    return replace(part, row={**row, **required}, written=written, union=None)


def _is_subclass(written: _Row | None) -> TypeGuard[_Row]:
    """Return whether a part is written as a class with names that another part requires (``_requiring``)."""
    match written:
        case {"allOf": [dict(), {"required": list(), **rest}]} if not rest and len(written) == 1:
            return True
    return False


def _adds_nothing(row: _Row, part: Alternative) -> bool:
    """Return whether a part meets every keyword of ``row``. The ``enum`` a ``$ref`` names says its type too."""
    own = part.row
    if "enum" in own and _is_named(part) and len(types := _json_types(own)) == 1:
        own = {**own, "type": next(iter(types))}
    return _schema_implies(own, row, same_document=True)


def _is_named(part: Alternative) -> bool:
    """Return whether a part is what a ``$ref`` names, which it stays where the other parts add nothing to it."""
    return part.union is not None or "$ref" in (part.written or {}) or _is_subclass(part.written)


def _intersection(parser: SitesHost, parts: Sequence[Alternative], targets: frozenset[str]) -> Alternative | None:
    """Return what the rows of the parts imply together, with what it leaves unchecked, None where no value does."""
    rows: list[_Row] = []
    for part in parts:
        rows.append(part.row | {"pattern": part.patterns[0]} if part.patterns else part.row)
        rows += [{"pattern": pattern} for pattern in part.patterns[1:]]
    for positions in _SHARED_POSITIONS:
        if len({frozenset(row.keys() & positions) for row in rows} - {frozenset()}) > 1:
            raise _KeepsSiteError
    merged: _Row = {}
    for row in reversed(rows):
        merged |= row
    shared = {
        keyword: _conjoined_keyword(parser, keyword, rows, targets)
        for keyword in merged
        if keyword not in _READ_TOGETHER and sum(keyword in row for row in rows) > 1
    }
    extras = JsonSchemaObject.__extra_key__
    intersection = _intersect_dumps(
        [
            {key: value for key, value in row.items() if key not in shared}
            | ({extras: {"const": row["const"]}} if "const" in row else {})
            for row in rows
        ],
        merged | shared,
        own_last=False,
    )
    admits_null = all(map(_admits_null, rows))
    if unmet := set(intersection.unsatisfiable):
        if unmet <= {"type", "enum", "const"}:
            return Alternative(_NULL) if admits_null else None
        raise _KeepsSiteError
    if (row := _met(parser, intersection.keywords, admits_null=admits_null)) is None:
        return None
    formats = {part["format"]: None for part in rows if "format" in part and "enum" not in row}
    untaken = [("pattern", pattern) for pattern in intersection.untaken_patterns]
    untaken += [("format", name) for name in formats if name != row.get("format")]
    names = tuple(f"the `{keyword}` `{value}`" for keyword, value in untaken)
    patterns = tuple(dict.fromkeys(part["pattern"] for part in rows if "pattern" in part and "pattern" in row))
    return Alternative(row, untaken=names, patterns=() if intersection.untaken_patterns else patterns)


def _met(parser: SitesHost, row: _Row, *, admits_null: bool) -> _Row | None:
    """Return a row without the null, the listed values and the keywords that its other keywords refuse or decide.

    A listed value stays where the ``type``, the bounds, the ``pattern`` and the null of the row admit it, with its
    x-enum entries, and a keyword that every value left meets says nothing beside them; nor does one that constrains
    another type than those of the row. A ``float`` whose ``const`` the output does not check decides nothing. The null
    stands apart for msgspec, which decodes no enum class that lists it.
    None where no value is left.
    """
    types = declared_types(row.get("type"))
    if not admits_null:
        row = {keyword: value for keyword, value in row.items() if keyword != "nullable"}
        if "null" in types:
            types = tuple(type_ for type_ in types if type_ != "null")
            if not types:
                return None
            row["type"] = types[0] if len(types) == 1 else [*types]
    if kinds := admitted_types(types):
        others = {keyword for kind, keywords in _KIND_KEYWORDS.items() if kind not in kinds for keyword in keywords}
        row = {keyword: value for keyword, value in row.items() if keyword not in others}
    if "const" not in row and "enum" not in row:
        return row
    listed = row["enum"] if "enum" in row else [row["const"]]
    if "const" not in row and any(isinstance(value, list | dict) for value in listed):
        raise _KeepsSiteError
    if admits_null and None in listed and not decodes_unions(parser):
        apart = _met(parser, row, admits_null=False)
        return _NULL if apart is None else {**apart, "nullable": True}
    schema = schema_of_row(parser, row)
    decided, meets = literal_check(listed, _literal_constraints(schema))
    refused = {
        index
        for index, value in enumerate(listed)
        if (value is None and not admits_null)
        or (value is not None and not (meets[index] and (not kinds or _json_value_admitted(kinds, value))))
        or ("const" in row and json_value_key(value) != json_value_key(row["const"]))
    }
    if len(refused) == len(listed):
        return None
    unread = isinstance(row.get("const"), float) and not parser.use_bounds_for_float_const
    if "enum" in row and (unread or "const" not in row):
        decided = {*decided, "format", "const"}
        row = _own_row(_enum_without_positions(schema, refused))
    else:
        decided = set() if unread else {*decided, "enum", *ENUM_METADATA_KEYWORDS}
    return {keyword: value for keyword, value in row.items() if keyword not in decided}


def _held_key(parser: SitesHost, schema: _Row) -> str | int:
    """Return what tells the schemas of a position apart: the key that a ``$ref`` alone names, or the schema itself.

    One ``$ref`` that two parts write there is said once, so that a list of such items stays the definition it names.
    """
    ref = schema_of_row(parser, schema).ref if schema.keys() == {"$ref"} else None
    return _schema_refs.ref_path(parser, ref) if ref else id(schema)


def _conjoined_keyword(parser: SitesHost, keyword: str, rows: Sequence[_Row], targets: frozenset[str]) -> object:
    """Return the one value of a keyword that several parts write and the intersection of the parser does not read.

    The schemas of a position that no value meets together are ``false``. The parts of a value that holds itself are not
    read that far, which would not end, and neither is a pattern, whose value the output cannot refuse. A site keeps its
    form with a position that holds itself and keeps its own, which would be a class that msgspec does not decode.
    """
    values = [row[keyword] for row in rows if keyword in row]
    if keyword in _HELD and not any(isinstance(value, list) for value in values):
        if any(value is False for value in values):
            return False
        schemas = [*{_held_key(parser, value): value for value in values if value is not True}.values()]
        if len(schemas) <= 1:
            return schemas[0] if schemas else True
        together = _located(_together(schemas), _dump_location(schemas[0]))
        if _holds_itself(parser, targets):
            return together
        position = schema_of_row(parser, together)
        try:
            alternatives = _alternatives(parser, position)
        except _KeepsSiteError:
            return together
        held = frozenset().union(*(item.targets for item in alternatives))
        if _holds_itself(parser, held) and _output_refuses(parser, position, alternatives):
            raise _KeepsSiteError
        return together if alternatives else False
    if keyword == "format" or keyword in _UNCHECKED or all(_same(parser, value, values[0]) for value in values):
        return values[0]
    raise _KeepsSiteError
