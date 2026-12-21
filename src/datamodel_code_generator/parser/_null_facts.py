"""Where a schema object's null comes from, and how each parse site reads it.

A schema object admits null through its own keywords: a ``type`` of null or a ``type`` list holding null, an
``anyOf`` or ``oneOf`` member typed null, ``nullable`` (OpenAPI 3.0 and many JSON Schema documents), or a null in its
``enum``. :class:`NullSources` records them as written, and :func:`resolve_null_facts` returns what one site of
``parser/jsonschema.py`` reads from them, with the row of :data:`NullRule` the answer comes from. Every input is an
immutable fact, so the function reads nothing else; the adapters that read the facts and the options from the live
objects are listed in ``docs/architecture.md``. The converters write null in the forms of
:data:`NullForm` (:func:`with_null`, :func:`null_schema`), which the sites then read as written.

The sites disagree today on which sources count and whether ``nullable`` needs ``--strict-nullable``. The rows named
``legacy-*`` keep that output; the fix of each (the null decision of the allOf intersection) deletes its row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, TypeAlias, final

from datamodel_code_generator._records import record

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


NullSite: TypeAlias = Literal[
    "schema-type",
    "field",
    "scalar",
    "object-model",
    "root-model",
    "ref-target",
    "ref-nullable-only",
    "type-union",
    "object-map",
    "all-of-map",
    "all-of-value",
    "all-of-parts",
    "all-of-union",
    "root-type",
    "multiple-types-root",
    "array-field",
    "item",
    "enum",
    "enum-literal",
    "combined-branch",
    "inherited-child",
    "inherited-types",
    "enforced-value",
    "const-enum",
    "enum-as-const",
    "graphql-field",
]
"""The parse sites that read where null comes from.

* ``schema-type``: ``JsonSchemaObject.type_has_null``, which fields and models record.
* ``field``: the ``nullable`` of a property field (``JsonSchemaParser.get_object_field``).
* ``scalar``: the null beside one scalar ``type`` (``JsonSchemaParser._get_data_type``).
* ``object-model``: the ``nullable`` of an object model (``JsonSchemaParser._object_nullable``).
* ``root-model``: the ``nullable`` of a root model (``JsonSchemaParser._create_registered_root_model``).
* ``ref-target``: the null a referenced schema gives every reference to it (``JsonSchemaParser.get_ref_data_type``).
* ``ref-nullable-only``: a ``$ref`` beside only ``nullable: true`` (``JsonSchemaParser._parse_ref_nullable_only_item``).
* ``type-union``: the union of the types of a ``type`` list (``JsonSchemaParser._build_constrained_type_union``,
  ``JsonSchemaParser.parse_array_fields``).
* ``object-map``: the dict of an object map (``parser/_object_maps.py:object_map_admits_null``).
* ``all-of-map``, ``all-of-value``: the map or the value an ``allOf`` merges its parts into
  (``parser/_all_of_values.py``: ``merge_all_of_root_schema``, ``all_of_root_value_schema``).
* ``all-of-parts``: the intersection of the dumped parts of an ``allOf``, a ``$ref`` with siblings or an inherited
  override, whose last part is the site's own keywords (``parser/_intersection.py:intersect_keywords``, which
  :func:`dump_parts_admit_null` answers).
* ``all-of-union``: one schema object among the parts of an ``allOf`` whose members give a union of variants, by its
  own keywords; the union admits null when every part does, its ``$ref`` targets, ``anyOf`` or ``oneOf`` branches and
  nested ``allOf`` members read the same way (``JsonSchemaParser._all_of_part_admits_null``).
* ``root-type``: the root field of a root model (``JsonSchemaParser._parse_root_type_with_context``).
* ``multiple-types-root``: the root field of a ``type`` list holding an object with properties
  (``JsonSchemaParser._parse_multiple_types_with_properties``).
* ``array-field``: the field of an array (``parser/_value_keywords.py:resolve_array_field_required_nullable``).
* ``item``: the type an array item, a tuple item or a map value is built as
  (``parser/_object_maps.py:with_item_null``), a type of an array, a map or an ``allOf`` that no field
  holds the null of; a scalar type and an object model have written it by their own rows.
* ``enum``: a null in the ``enum`` of an Enum class (``JsonSchemaParser.parse_enum``, ``_enum_entries_skip_null``).
* ``enum-literal``: a null among the values of an enum written as a ``Literal``
  (``JsonSchemaParser._literal_values_type``).
* ``combined-branch``: an ``anyOf`` or ``oneOf`` member that is ``nullable``
  (``JsonSchemaParser._add_nullable_combined_schema_branches``).
* ``inherited-child``: a property that overrides an inherited one, which drops the null of the inherited type unless
  it admits null itself (``parser/_inherited_schemas.py``: ``merge_inherited_type_shape_dict``,
  ``mark_partial_inherited_fields``; the presentation row of an override reads it from the dump's own ``type`` and
  ``nullable``, :func:`dump_drops_inherited_null`).
* ``inherited-types``: the null among the JSON types an inherited schema accepts, beside the types it collects
  (``parser/_inherited_schemas.py:get_inherited_schema_types``).
* ``enforced-value``: the null a value schema enforces, beside its types
  (``JsonSchemaParser._enforced_value_keywords``).
* ``const-enum``: the enum a ``oneOf`` or ``anyOf`` of consts gives, whose ``parts`` are its branches typed null
  without a const; the parent's and the branches' ``type`` are read as written, without the mark of
  ``legacy-nullable-as-type-list`` (row ``as-written``; ``parser/_value_keywords.py:extract_const_enum_from_combined``).
* ``enum-as-const``: a one-value enum, or the value a const narrows an enum to, read as that const: ``enum_null`` is
  whether that value is null (:func:`dump_enum_as_const`, ``JsonSchemaParser._reads_enum_as_const``).
* ``graphql-field``: a GraphQL field, whose type's ``nullable`` is false under a non-null wrapper
  (``parser/graphql.py:GraphQLParser.parse_field``).
"""

NullRule: TypeAlias = Literal[
    "type-or-member-null",
    "type-excludes-member-null",
    "field-declared",
    "field-strict-not-null",
    "field-undecided",
    "strict-nullable-wrapper",
    "legacy-nullable-as-type-list",
    "scalar-not-null",
    "object-type-or-strict-nullable",
    "legacy-root-model-type-only",
    "legacy-ref-target-null-type-only",
    "strict-nullable-ref",
    "type-union-null",
    "map-type-list",
    "map-strict-nullable",
    "legacy-map-copied-nullable",
    "all-of-own-null",
    "all-of-every-part-null",
    "all-of-not-null",
    "all-of-own-declares-null",
    "all-of-every-part-declares-null",
    "all-of-part-excludes-null",
    "all-of-union-part-admits-null",
    "all-of-union-part-excludes-null",
    "force-optional",
    "legacy-root-type-nullable-ungated",
    "root-type-not-nullable",
    "legacy-multiple-types-nullable-not-recorded",
    "multiple-types-root-declared",
    "array-force-optional",
    "array-strict",
    "legacy-array-nullable-ungated",
    "array-not-nullable",
    "strict-nullable-item",
    "legacy-item-null-by-form",
    "enum-null-as-nullable",
    "enum-null-member",
    "enum-without-null",
    "legacy-enum-literal-value-only",
    "nullable-branch-adds-null",
    "branch-keeps",
    "inherited-typed-without-null",
    "inherited-declared-not-null",
    "inherited-keeps-null",
    "nullable-beside-types",
    "const-enum-null",
    "nullable-enum-not-const",
    "enum-as-const",
    "graphql-defaulted-non-null",
    "graphql-non-null",
    "graphql-nullable",
]
"""The rows of :func:`resolve_null_facts`.

* ``type-or-member-null``: a ``type`` list holding null, or a direct ``anyOf``/``oneOf`` member typed null or with a
  ``type`` list holding null; ``nullable`` and ``enum`` do not count (``schema-type``).
* ``type-excludes-member-null``: with ``--intersect-allof-keywords`` (``NullMode.type_excludes_member_null``), except
  a member beside a ``type`` that is neither null nor a list holding null, without ``nullable: true``: that ``type``
  excludes null, so the combined schema drops its members typed only null (``null`` or ``["null"]``) and, when every
  member is one, is rejected as unsatisfiable (``JsonSchemaParser.parse_combined_schema``).
* ``field-declared``: under ``--strict-nullable`` or ``--use-missing-sentinel`` a field writes the ``nullable`` its
  schema declares.
* ``field-strict-not-null``: under ``--strict-nullable`` a required or defaulted field without ``nullable`` is not
  nullable.
* ``field-undecided``: otherwise the field leaves its nullability to its type and required state.
* ``strict-nullable-wrapper``: ``nullable`` under ``--strict-nullable`` adds null beside a scalar type.
* ``legacy-nullable-as-type-list``: OpenAPI reads the type as a ``type`` list holding null instead, from the moment
  ``JsonSchemaParser._get_data_type`` first builds the type of the schema object: the sites that read the schema
  object afterwards see the null of a ``type`` list, those before see none, and ``JsonSchemaObject.type_has_null``
  keeps the answer of its first read. The step that writes rendered nullability once deletes the row with rows
  ``legacy-root-model-type-only`` and
  ``legacy-ref-target-null-type-only``: a use writes the null of its target once, at render preparation.
* ``scalar-not-null``: a scalar type adds no null.
* ``object-type-or-strict-nullable``: an object model is nullable by ``type-or-member-null`` or by ``nullable: true``
  under ``--strict-nullable``.
* ``legacy-root-model-type-only``: a root model is nullable by ``type-or-member-null`` only; ``nullable`` does not
  count. That step deletes the row (see ``legacy-nullable-as-type-list``).
* ``legacy-ref-target-null-type-only``: a referenced schema makes its references nullable when its ``type`` is the one
  string null, or by ``nullable: true`` under ``--strict-nullable``; a ``type`` list holding null does not count.
  That step deletes the row (see ``legacy-nullable-as-type-list``).
* ``strict-nullable-ref``: a ``$ref`` beside only ``nullable: true`` admits null under ``--strict-nullable``.
* ``type-union-null``: the union of a ``type`` list admits null by ``type-or-member-null``.
* ``map-type-list``: an object map whose ``type`` list holds object and null admits null.
* ``map-strict-nullable``: an object map without a ``type`` list admits null by ``nullable`` under
  ``--strict-nullable``.
* ``legacy-map-copied-nullable``: except a ``nullable`` that a combined schema copied into its branch, whose union
  admits it.
* ``all-of-own-null``: the schema an ``allOf`` merges admits null by its own ``nullable`` or its own ``type`` list
  holding null, also without ``--strict-nullable``, as root types read it (``legacy-root-type-nullable-ungated``).
* ``all-of-every-part-null``: a merged map also admits null when every typed part lists null (the allOf intersection's
  null rule).
* ``all-of-not-null``: neither holds.
* ``all-of-own-declares-null``: the intersection of parts admits null when the last part declares it: ``nullable:
  true``, a ``type`` of null or a ``type`` list holding null.
* ``all-of-every-part-declares-null``: also when every typed part declares it so; ``all-of-every-part-null`` of a
  merged map counts only ``type`` lists.
* ``all-of-part-excludes-null``: otherwise a typed part excludes null.
* ``all-of-union-part-admits-null``: a part of an allOf union admits null by its own keywords: a ``type`` that
  declares null (``nullable: true``, a null ``type`` or list), an ``enum`` listing null and a ``const`` of null, each
  where set; a part that sets none of them constrains no type.
* ``all-of-union-part-excludes-null``: otherwise one of them excludes null.
* ``force-optional``: ``--force-optional`` makes a root field optional and leaves its nullability undecided.
* ``legacy-root-type-nullable-ungated``: a root field is optional and nullable by its ``nullable``, also without
  ``--strict-nullable``; ``type`` lists do not count.
* ``root-type-not-nullable``: otherwise its default decides.
* ``legacy-multiple-types-nullable-not-recorded``: the root field of a ``type`` list with an object is optional by
  ``nullable`` or ``type-or-member-null``, but records only the latter, under ``--strict-nullable`` or
  ``--use-missing-sentinel``.
* ``multiple-types-root-declared``: with ``--read-nullable-beside-type-list``
  (``NullMode.read_nullable_beside_type_list``), it writes that null under ``--strict-nullable`` or
  ``--use-missing-sentinel`` instead, as ``field-declared`` does.
* ``array-force-optional``: ``--force-optional`` makes an array field optional with undecided nullability.
* ``array-strict``: under ``--strict-nullable`` an array field is required without a default and writes the
  ``nullable`` its schema declares.
* ``legacy-array-nullable-ungated``: without it, ``nullable`` makes an array field optional and nullable.
* ``array-not-nullable``: otherwise an array field with a default is not nullable, one without is undecided.
* ``strict-nullable-item``: with ``--keep-null-of-nullable-items`` (``NullMode.keep_null_of_nullable_items``),
  ``nullable: true`` under ``--strict-nullable`` adds null to the type of an item or a value of any form, unless the
  schema lists an ``enum`` or sets a ``const``, which keep rejecting null as OpenAPI 3.0.3 reads them, or the
  ``nullable`` is one a combined schema copied into its branch, whose union admits it (``legacy-map-copied-nullable``).
* ``legacy-item-null-by-form``: otherwise a scalar type and an object model write their own null and an array, a map
  or an ``allOf`` of one ``$ref`` write none, so such an item or value rejects null.
* ``enum-null-as-nullable``: the null of a string or ``nullable`` enum makes its class nullable instead of a member.
* ``enum-null-member``: the null of another enum is a member unless the class decides otherwise.
* ``enum-without-null``: the enum lists no null.
* ``legacy-enum-literal-value-only``: an enum written as a ``Literal`` admits null by a null value alone, where an
  Enum class also needs a string type or ``nullable`` (``enum-null-as-nullable``).
* ``nullable-branch-adds-null``: a ``nullable`` member of a combined schema that does not admit null by its type adds a
  null member beside it, whatever ``--strict-nullable`` says.
* ``branch-keeps``: otherwise the member stays as written.
* ``inherited-typed-without-null``: a ``type`` without null, unless ``nullable: true``, drops the inherited null.
* ``inherited-declared-not-null``: so does ``nullable: false`` beside no such ``type``.
* ``inherited-keeps-null``: otherwise the inherited type keeps its null.
* ``nullable-beside-types``: a site that collects the types itself, a ``type`` list holding null among them, adds null
  for ``nullable: true``, also without ``--strict-nullable`` (``inherited-types``, ``enforced-value``).
* ``const-enum-null``: the enum of consts lists null for a branch typed null without a const, or for the parent's
  ``type`` list holding null; ``nullable`` does not count, as an Enum's ``nullable`` beside no null value adds none
  (``enum-without-null``).
* ``nullable-enum-not-const``: a one-value enum beside ``nullable: true`` and a value other than null stays an enum,
  since a const does not carry ``nullable``.
* ``enum-as-const``: otherwise the enum is read as its const, which holds its null value.
* ``graphql-defaulted-non-null``: a non-null field with a default is optional and not nullable.
* ``graphql-non-null``: a non-null field without one is required unless ``--force-optional``, with undecided
  nullability.
* ``graphql-nullable``: a nullable field is optional, with undecided nullability.
"""


NullForm: TypeAlias = Literal["member", "type-list"]
"""How a converter writes that a schema admits null (:func:`with_null`).

* ``member``: an ``anyOf`` member typed null after the schema's own ``anyOf`` members, or beside the schema in a new
  ``anyOf`` (protobuf wrapper types); avro writes the null of its unions so too (:func:`null_schema`).
* ``type-list``: null appended to the schema's ``type`` when that is one string, else ``member`` (xmlschema
  ``nillable``).
"""


@final
@record
class NullSources:
    """The keywords of one schema object that can admit null, as written.

    ``type_has_null``: the answer of the ``schema-type`` row that the schema object recorded when it was first asked
    (``JsonSchemaObject.type_has_null``), which the sites reading it keep. ``type_null``: ``type`` is the string
    null. ``type_list``: ``type`` is a list; ``type_lists_null``: one holding null; ``type_lists_object``: one holding
    object. ``typed``: ``type`` is set; ``type_string``: it is the string string. ``member_null``: a direct ``anyOf``
    or ``oneOf`` member is typed null or has a ``type`` list holding null. ``nullable``: the keyword's value, None
    when unset; ``copied_nullable``: a combined schema copied it into this branch. ``enum_null``: the ``enum`` lists
    null; ``enum_set``: an ``enum`` is set. ``const_set``: a ``const`` is set; ``const_null``: it is null. The
    ``type`` facts are those of the ``type`` list OpenAPI reads once ``legacy-nullable-as-type-list`` applied.
    """

    type_has_null: bool = False
    type_null: bool = False
    type_list: bool = False
    type_lists_null: bool = False
    type_lists_object: bool = False
    typed: bool = False
    type_string: bool = False
    member_null: bool = False
    nullable: bool | None = None
    copied_nullable: bool = False
    enum_null: bool = False
    enum_set: bool = False
    const_set: bool = False
    const_null: bool = False


@final
@record
class NullMode:
    """The options that change how sites read null.

    ``nullable_as_type_list``: OpenAPI reads ``nullable`` beside one scalar ``type`` under ``--strict-nullable`` as a
    ``type`` list holding null. ``type_excludes_member_null``: ``--intersect-allof-keywords``, under which a ``type``
    that excludes null drops the null of the ``anyOf`` or ``oneOf`` members beside it (row
    ``type-excludes-member-null``). ``read_nullable_beside_type_list``: ``--read-nullable-beside-type-list``, under
    which the root of a ``type`` list with an object writes the null its ``nullable`` declares (row
    ``multiple-types-root-declared``). ``keep_null_of_nullable_items``: ``--keep-null-of-nullable-items``, under which
    the type of an item or a value writes the null its ``nullable`` declares under ``--strict-nullable`` (row
    ``strict-nullable-item``).
    """

    strict_nullable: bool = False
    use_missing_sentinel: bool = False
    force_optional: bool = False
    nullable_as_type_list: bool = False
    type_excludes_member_null: bool = False
    read_nullable_beside_type_list: bool = False
    keep_null_of_nullable_items: bool = False


NO_NULL_MODE: NullMode = NullMode()
"""The mode of sites that no option changes."""


def null_schema() -> dict[str, Any]:
    """Return the schema of null that converters and the null members of parse sites write: a ``type`` of null."""
    return {"type": "null"}


def with_null(schema: dict[str, Any], form: NullForm) -> dict[str, Any]:
    """Return a converted schema that also admits null, written in ``form``; nested values are shared with it."""
    if form == "type-list" and isinstance(type_ := schema.get("type"), str):
        return {**schema, "type": [type_, "null"]}
    if "anyOf" in schema:
        return {**schema, "anyOf": [*schema["anyOf"], null_schema()]}
    return {"anyOf": [schema, null_schema()]}


def null_sources(
    type_: object,
    *,
    nullable: bool | None = None,
    type_has_null: bool | None = None,
    member_types: Sequence[object] = (),
    copied_nullable: bool = False,
    enum: Sequence[Any] | None = None,
    const: tuple[()] | tuple[Any] = (),
) -> NullSources:
    """Return the null sources of one schema: the one place that reads which ``type`` values and keywords admit null.

    ``type_`` is the ``type`` as the site reads it: ``_read_type`` of a schema object (row
    ``legacy-nullable-as-type-list``), as written for a dump and for the parent and branches of ``const-enum`` (row
    ``as-written``). ``type_has_null`` is the answer the schema object
    recorded (``JsonSchemaObject.type_has_null``); None: the ``schema-type`` answer of ``type_`` itself, a dump's own.
    ``member_types`` are the ``type`` values of the direct ``anyOf`` and ``oneOf`` members, ``enum`` the values the
    ``enum`` is read as, ``const`` the ``const`` as a one-tuple, empty when unset or not read by the dialect.
    """
    is_list = isinstance(type_, list)
    lists_null = is_list and "null" in type_
    return NullSources(
        type_has_null=lists_null if type_has_null is None else type_has_null,
        type_null=type_ == "null",
        type_list=is_list,
        type_lists_null=lists_null,
        type_lists_object=is_list and "object" in type_,
        typed=type_ is not None,
        type_string=type_ == "string",
        member_null=bool(member_types)
        and any(item == "null" or (isinstance(item, list) and "null" in item) for item in member_types),
        nullable=nullable,
        copied_nullable=copied_nullable,
        enum_null=bool(enum) and None in enum,
        enum_set=bool(enum),
        const_set=bool(const),
        const_null=bool(const) and const[0] is None,
    )


def dump_null_sources(dump: Mapping[str, Any]) -> NullSources:
    """Return the null sources of a dumped schema's own ``type``, ``nullable`` and ``enum``, not its members' or const.

    ``type_has_null`` is the ``schema-type`` answer of its own ``type`` list.
    """
    return null_sources(dump.get("type"), nullable=dump.get("nullable"), enum=dump.get("enum"))


@final
@record
class NullFacts:
    """What a site reads, and the row of :data:`NullRule` the answer comes from.

    ``admits_null`` is None when the site leaves it undecided, ``required`` when the site does not decide it.
    """

    rule: NullRule
    admits_null: bool | None = None
    required: bool | None = None


def resolve_null_facts(  # noqa: PLR0911, PLR0912, PLR0915
    sources: NullSources,
    site: NullSite,
    mode: NullMode = NO_NULL_MODE,
    *,
    required: bool = False,
    has_default: bool = False,
    parts: Sequence[NullSources] = (),
) -> NullFacts:
    """Return what ``site`` reads from the null ``sources`` of one schema object under ``mode``.

    The match returns for every site but ``inherited-child``, whose rows follow it. ``required`` and ``has_default``
    are the required state and default of the field a site builds (``field``, ``array-field``, ``has_default`` also
    ``graphql-field``); ``parts`` are the sources of the typed parts an ``allOf`` merges (``all-of-map``,
    ``all-of-parts``) or of the null branches of a ``const-enum``.
    """
    type_null = sources.type_has_null
    match site:
        case "schema-type":
            if mode.type_excludes_member_null and sources.member_null and _type_excludes_null(sources):
                return NullFacts("type-excludes-member-null", admits_null=False)
            return NullFacts("type-or-member-null", admits_null=sources.type_lists_null or sources.member_null)
        case "field":
            if (mode.strict_nullable or mode.use_missing_sentinel) and sources.nullable is not None:
                return NullFacts("field-declared", admits_null=sources.nullable)
            if mode.strict_nullable and (has_default or required):
                return NullFacts("field-strict-not-null", admits_null=False)
            return NullFacts("field-undecided")
        case "scalar":
            if not (mode.strict_nullable and sources.nullable):
                return NullFacts("scalar-not-null", admits_null=False)
            if mode.nullable_as_type_list and sources.typed and not sources.type_list:
                return NullFacts("legacy-nullable-as-type-list", admits_null=True)
            return NullFacts("strict-nullable-wrapper", admits_null=True)
        case "object-model":
            return NullFacts(
                "object-type-or-strict-nullable",
                admits_null=type_null or (mode.strict_nullable and sources.nullable is True),
            )
        case "root-model":
            return NullFacts("legacy-root-model-type-only", admits_null=type_null)
        case "ref-target":
            return NullFacts(
                "legacy-ref-target-null-type-only",
                admits_null=sources.type_null or (mode.strict_nullable and sources.nullable is True),
            )
        case "ref-nullable-only":
            return NullFacts("strict-nullable-ref", admits_null=mode.strict_nullable)
        case "type-union":
            return NullFacts("type-union-null", admits_null=sources.type_list and type_null)
        case "object-map":
            if sources.type_list:
                return NullFacts("map-type-list", admits_null=sources.type_lists_object and sources.type_lists_null)
            if sources.copied_nullable:
                return NullFacts("legacy-map-copied-nullable", admits_null=False)
            return NullFacts("map-strict-nullable", admits_null=bool(mode.strict_nullable and sources.nullable))
        case "all-of-map" | "all-of-value":
            if sources.nullable or sources.type_lists_null:
                return NullFacts("all-of-own-null", admits_null=True)
            if site == "all-of-map" and all(part.type_lists_null for part in parts):
                return NullFacts("all-of-every-part-null", admits_null=True)
            return NullFacts("all-of-not-null", admits_null=False)
        case "all-of-union":
            return _all_of_union_part_facts(sources)
        case "all-of-parts":
            if _declares_null(sources):
                return NullFacts("all-of-own-declares-null", admits_null=True)
            if all(map(_declares_null, parts)):
                return NullFacts("all-of-every-part-declares-null", admits_null=True)
            return NullFacts("all-of-part-excludes-null", admits_null=False)
        case "root-type":
            if mode.force_optional:
                return NullFacts("force-optional", admits_null=None, required=False)
            if sources.nullable:
                return NullFacts("legacy-root-type-nullable-ungated", admits_null=True, required=False)
            return NullFacts("root-type-not-nullable")
        case "multiple-types-root":
            declared = bool(sources.nullable) or type_null
            reads_nullable = mode.read_nullable_beside_type_list
            return NullFacts(
                "multiple-types-root-declared" if reads_nullable else "legacy-multiple-types-nullable-not-recorded",
                admits_null=(declared if reads_nullable else type_null)
                if (mode.strict_nullable or mode.use_missing_sentinel)
                else None,
                required=not (mode.force_optional or declared),
            )
        case "array-field":
            if mode.force_optional:
                return NullFacts("array-force-optional", admits_null=None, required=False)
            if mode.strict_nullable:
                return NullFacts("array-strict", admits_null=sources.nullable, required=not has_default)
            if sources.nullable:
                return NullFacts("legacy-array-nullable-ungated", admits_null=True, required=False)
            return NullFacts("array-not-nullable", admits_null=False if has_default else None, required=not has_default)
        case "item":
            if (
                mode.strict_nullable
                and mode.keep_null_of_nullable_items
                and sources.nullable is True
                and not (sources.enum_set or sources.const_set or sources.copied_nullable)
            ):
                return NullFacts("strict-nullable-item", admits_null=True)
            return NullFacts("legacy-item-null-by-form", admits_null=False)
        case "enum":
            if not sources.enum_null:
                return NullFacts("enum-without-null", admits_null=False)
            if sources.type_string or sources.nullable:
                return NullFacts("enum-null-as-nullable", admits_null=True)
            return NullFacts("enum-null-member")
        case "enum-literal":
            return NullFacts("legacy-enum-literal-value-only", admits_null=sources.enum_null)
        case "combined-branch":
            if sources.nullable and not type_null:
                return NullFacts("nullable-branch-adds-null", admits_null=True)
            return NullFacts("branch-keeps")
        case "inherited-types" | "enforced-value":
            return NullFacts("nullable-beside-types", admits_null=sources.nullable is True)
        case "const-enum":
            return NullFacts(
                "const-enum-null", admits_null=sources.type_lists_null or any(part.type_null for part in parts)
            )
        case "enum-as-const":
            if sources.nullable is True and not sources.enum_null:
                return NullFacts("nullable-enum-not-const", admits_null=True)
            return NullFacts("enum-as-const", admits_null=sources.enum_null)
        case "graphql-field":
            if sources.nullable is not False:
                return NullFacts("graphql-nullable", required=False)
            if has_default:
                return NullFacts("graphql-defaulted-non-null", admits_null=False, required=False)
            return NullFacts("graphql-non-null", required=not mode.force_optional)
    if sources.typed and not type_null and sources.nullable is not True:
        return NullFacts("inherited-typed-without-null", admits_null=False)
    if sources.nullable is False:
        return NullFacts("inherited-declared-not-null", admits_null=False)
    return NullFacts("inherited-keeps-null")


def dump_parts_admit_null(parts: Sequence[Mapping[str, object]], *, own_last: bool = True) -> bool:
    """Return whether the dumped parts of an intersection admit null (site ``all-of-parts``); the last is its own.

    Without ``own_last`` none of them is the site's own: each part with a ``type`` must declare null.
    """
    return bool(
        resolve_null_facts(
            dump_null_sources(parts[-1] if own_last else {}),
            "all-of-parts",
            parts=[dump_null_sources(part) for part in parts if "type" in part],
        ).admits_null
    )


def enum_entries_skip_null(sources: NullSources | Mapping[str, object]) -> bool:
    """Return whether the ``x-enum-*`` entries of a schema or dump leave out the null of its enum (site ``enum``)."""
    resolved = sources if isinstance(sources, NullSources) else dump_null_sources(sources)
    return resolve_null_facts(resolved, "enum").rule == "enum-null-as-nullable"


def dump_enum_as_const(dump: Mapping[str, object]) -> bool:
    """Return whether a dumped single-value enum can be read as a ``const`` (site ``enum-as-const``)."""
    return resolve_null_facts(dump_null_sources(dump), "enum-as-const").rule != "nullable-enum-not-const"


def dump_drops_inherited_null(dump: Mapping[str, object]) -> bool:
    """Return whether a dumped override drops the inherited null (row ``inherited-typed-without-null``)."""
    return resolve_null_facts(dump_null_sources(dump), "inherited-child").rule == "inherited-typed-without-null"


def _all_of_union_part_facts(sources: NullSources) -> NullFacts:
    """Return whether the own keywords of one part of an allOf union admit null (site ``all-of-union``)."""
    type_excludes = _type_excludes_null(sources)
    enum_excludes = sources.enum_set and not sources.enum_null
    if type_excludes or enum_excludes or (sources.const_set and not sources.const_null):
        return NullFacts("all-of-union-part-excludes-null", admits_null=False)
    return NullFacts("all-of-union-part-admits-null", admits_null=True)


def _declares_null(sources: NullSources) -> bool:
    """Return whether a schema object's own keywords declare null: ``nullable: true``, a null ``type`` or list."""
    return sources.nullable is True or sources.type_null or sources.type_lists_null


def _type_excludes_null(sources: NullSources) -> bool:
    """Return whether the schema object's own ``type`` excludes null: set, and its own keywords declare no null."""
    return sources.typed and not _declares_null(sources)
