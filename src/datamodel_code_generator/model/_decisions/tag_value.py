"""Discriminator tag values: which value tags a union variant, which field holds it, which schemas a mapping names.

The functions read only their arguments and change none of them (a mapping passed in is read, never copied).
``field_tag`` and ``variant_tags`` ask read-only views (``FieldTagFacts``, ``VariantTagFacts``) for the facts their
rows need, in their order, as an Enum lookup or a variant's mapped tags cost more than the decision. The adapters
that read the facts from the live objects are listed in ``docs/architecture.md``.

The rows named ``legacy-*`` keep today's output where passes or backends disagree on a tag; the fix of each deletes
its row (the tag decision for a variant that several unions share): ``legacy-literal-only`` and
``legacy-nested-root-model-tag`` (``FieldTagSite``),
``legacy-python-equality`` (``TagIdentity``), ``legacy-any-key`` (``MappingPathRule``) and the rows in the docstrings
of ``redeclared_tag_field``, ``tagged_union_discriminator`` and ``struct_tag_field``.
"""

from __future__ import annotations

import re
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, TypeAlias, final

from typing_extensions import Self, assert_never

from datamodel_code_generator import _constraint_applicability as _applicability
from datamodel_code_generator._json_pointer import document_part
from datamodel_code_generator._records import record
from datamodel_code_generator.model._decisions.enum_kind import is_literal_kind, is_tag_kind, literal_value_kind

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet
    from typing import Protocol

    class FieldTagFacts(Protocol):
        """The facts of a field or schema that ``field_tag`` reads, each computed when it is asked for."""

        def has_const(self) -> bool:
            """Return whether it has a ``const``."""

        def const(self) -> Any:
            """Return its ``const``."""

        def literals(self) -> Sequence[TagValue]:
            """Return the values of the ``Literal`` its type is, if any."""

        def enum_member(self) -> tuple[int, Any]:
            """Return how many members its Enum has (0 for none) and the first one's value (None for none).

            At the L5 sites a member whose value is null is none, as a null tags no variant; at ``schema`` it counts.
            """

        def referenced_tag(self) -> FieldTag | None:
            """Return the tag of the schema its ``$ref`` names, or None."""

    class VariantTagFacts(Protocol):
        """The facts of a variant that ``variant_tags`` reads, each computed when it is asked for."""

        def merged_tags(self) -> Sequence[Any] | None:
            """Return every tag the unions listing the variant give it, where it is read with them, or None."""

        def own_tag(self) -> Any:
            """Return the tag of the variant's own tag field (``field_tag``), or None."""

        def reused_tag(self) -> Any:
            """Return the tag of the model reuse replaced with the variant, or None."""

        def inherited_tag(self) -> Any:
            """Return the tag of a tag field the variant inherits, or None."""

        def inherited_schema_tag(self) -> Any:
            """Return the tag an ancestor's schema fixes for the tag property, or None (``inherited-schema-field``)."""

        def inline_tag(self) -> Any:
            """Return the tag an inline variant inherits, or None where it is no inline variant or may not take it."""

        def mapped_tags(self) -> Sequence[Any]:
            """Return the tags of the mapping keys naming the variant or its bases (``mapping_key_tag``)."""

        def own_values(self) -> Sequence[TagValue]:
            """Return every value the variant's tag field admits where it admits two or more, else none."""

        def mapping_keys(self) -> tuple[Sequence[str], Container[str]]:
            """Return the mapping keys naming the variant or its bases (``mapped_tags``), and every mapping key."""

        def other_values(self) -> Iterable[TagValue]:
            """Return the values the tag fields of the union's other variants admit before the union writes any."""

        def every_value(self) -> bool:
            """Return whether a variant a mapping names takes its unmapped values too (``own-field-values``)."""

        def takes_one_tag(self) -> bool:
            """Return whether the variant's class takes exactly one tag (a msgspec Struct)."""

        def named(self) -> bool:
            """Return whether the variant has a name to be tagged by: its schema path ends in no internal marker."""

        def enum_member_tag_field(self) -> bool:
            """Return whether the variant's tag field holds the members of an Enum written as tags (``nested``)."""

        def path_segment(self) -> str:
            """Return the last segment of the variant's schema path."""


__all__ = [
    "PYDANTIC_SCALAR_KINDS",
    "SCALAR_TAG_TYPES",
    "EnumTagMembers",
    "EnumTagRule",
    "FieldTag",
    "FieldTagRule",
    "FieldTagSite",
    "MappingPath",
    "MappingPathKey",
    "MappingPathRule",
    "ScalarTagKind",
    "StructTagClash",
    "TagFieldMatch",
    "TagIdentity",
    "TagValue",
    "VariantTagRule",
    "VariantTagSource",
    "VariantTags",
    "distinct_tags",
    "enum_tag_as_values",
    "enum_tag_literal",
    "enum_tag_members",
    "field_source_name",
    "field_tag",
    "is_tag_value",
    "mapped_tags",
    "mapping_key_tag",
    "mapping_path_keys",
    "redeclared_tag_field",
    "same_tag",
    "same_tags",
    "schema_path_keys",
    "struct_discriminator_tag",
    "struct_tag_clash",
    "struct_tag_conflicts",
    "struct_tag_field",
    "struct_tag_options",
    "struct_tag_refused",
    "struct_union_refusal",
    "tag_field_kept",
    "tag_field_matches",
    "tag_key",
    "tagged_union_discriminator",
    "union_tag_values",
    "variant_tags",
]

TagValue: TypeAlias = str | int | bool
"""A value a ``Literal`` tag holds."""

TagFieldMatch: TypeAlias = Literal[
    "source-name",
    "python-name",
    "python-or-original-name",
    "original-or-unaliased-python-name",
]
"""How a field is found to hold the discriminator's property (``tag_field_matches``).

* ``source-name``: the name the document gives the field (``field_source_name``) is the property name.
* ``python-name``: the field's Python name is the Python name the property resolves to; for outputs that write the
  discriminator by Python name, as a resolved name can equal another property's name.
* ``python-or-original-name``: the field's Python name or its original name is the Python name the property resolves
  to; for outputs without a ``discriminator`` argument.
* ``original-or-unaliased-python-name``: the field's original name is the property name, or a field without one has
  the Python name the property resolves to by default; it finds the Python name the variants of a union share.
"""

FieldTagSite: TypeAlias = Literal["schema", "variant-field", "legacy-nested-root-model-tag", "legacy-literal-only"]
"""Where ``field_tag`` asks for the tag of a field.

* ``schema``: L1, the property schema of a union branch (``_union_tags.get_single_literal_value``): its
  ``const``, else the one value of its ``enum``, else the schema its ``$ref`` names; a value no ``Literal`` holds is no
  tag, and such a ``const`` ends the search.
* ``variant-field``: L5, the tag field of a variant a union lists (``_get_discriminator_field_value``): its ``const``,
  its one ``Literal`` or the one member of its Enum that is no null, of any kind (``value-of-another-kind``), else the
  tag of the root model or type alias its type names, as ``--enum-field-as-literal`` writes a one-value enum the field
  references.
* ``legacy-nested-root-model-tag``: L5, the tag field of a variant a nested choice gives a union, and of an inline
  variant, read as ``variant-field`` but without the root model its type names: such a variant gives no tag there,
  so its union stays a plain union, which accepts a payload of a variant whose tag is optional (#6044).
* ``legacy-literal-only``: L6, a field of a msgspec Struct that redeclares the tag field of a tagged base
  (``iter_struct_tag_decisions``): only its one ``Literal``, so a ``const``, a one-member Enum or a ``Literal``
  msgspec refuses as a tag (``struct_tag_refused``) there opts the Struct out of the inherited tag instead of
  tagging it.
"""

FieldTagRule: TypeAlias = Literal[
    "const", "one-literal", "one-member-enum", "referenced-schema", "value-of-another-kind"
]
"""The rows of ``field_tag``.

* ``const``: the ``const``, a value a ``Literal`` holds (str, int or bool).
* ``one-literal``: the type is a ``Literal`` of one value.
* ``one-member-enum``: the type is an Enum of one member, or the ``enum`` holds one value, a value a ``Literal`` holds.
* ``referenced-schema``: the tag of the schema the ``$ref`` names (``schema``), or of the root model or type alias the
  type names (``variant-field``).
* ``value-of-another-kind``: a ``const`` or one-member Enum value of another kind (a float, an array or an object)
  is the variant's tag too (not at ``schema``), so no other row tags it; no ``Literal`` holds it
  (``is_tag_value``), so its union is not discriminated.
"""

VariantTagSource: TypeAlias = Literal["variant", "union", "nested"]
"""Which tags of a variant ``variant_tags`` returns.

* ``variant``: the tags a union it lists gives the variant.
* ``union``: the tags the union's mapping or the variant's schema gives it before its own tag field, which an earlier
  union may have written.
* ``nested``: the tag of a variant a nested choice gives the union, which keeps the tag it declares or inherits, or
  the values its tag field admits (``own-field-values``).
"""

VariantTagRule: TypeAlias = Literal[
    "merged-shared-tags",
    "own-field",
    "reused-schema-field",
    "inherited-field",
    "inherited-schema-field",
    "mapping",
    "own-field-values",
    "inline-inherited-field",
    "path-segment",
    "none",
]
"""The rows of ``variant_tags``.

* ``merged-shared-tags``: under ``--merge-shared-variant-tags``, every tag the discriminated unions listing the
  variant give it, where they give it different tags and no union listing it, or nesting a union that lists it, would
  read one of them on another of its variants (``parser/_tag_plan.py:TagPlan.merged_variant_tags``), also for a nested
  variant, whose tag field a union listing it writes as a ``Literal`` of them all, so a union nesting that union reads
  every one of them as its tags.
* ``own-field``: the variant's own tag field (``field_tag``).
* ``reused-schema-field``: the tag field of the model that reuse replaced with the variant, an empty subclass whose
  base can carry the tag another union wrote.
* ``inherited-field``: a tag field the variant inherits (``nested`` only), which may hold a tag an earlier union wrote
  (row ``legacy-tag-from-earlier-union`` of ``parser/_tag_plan.py``).
* ``inherited-schema-field``: the one value the schema of an ancestor fixes for the tag property (``field_tag``), the
  nearest first, as an allOf parent fixes it for every payload of the variant; never a tag a union wrote into an
  ancestor. Not for an inline variant, which takes ``inline-inherited-field`` with its clash rule (#4829).
* ``mapping``: the mapping keys that name the variant or, failing that, its bases (``mapped_tags``). Row
  ``legacy-mapped-tags-only``: without ``--use-unmapped-variant-tag-values`` they are its tags even where its tag field
  admits other values that nothing else claims, so the union refuses those.
* ``own-field-values`` (``variant`` and ``nested``): every value the variant's tag field, or else the nearest one it
  inherits from a schema, admits where it admits two or more (``Cat.kind: enum [cat, kitty]``), as a payload may
  carry any of them, but those that a mapping key or another variant of the union claims. Without a mapping key
  naming the variant it applies where it leaves a value and none of the tags of the rows below is one of those
  values, as a variant tagged by its schema name ``Cat`` otherwise refuses every payload its schema accepts; with
  one, under ``--use-unmapped-variant-tag-values``, where one of its mapping keys names one of them, and the variant
  takes its mapping keys (``mapping``) and then those values, so the option only adds tags. A nested variant takes
  them where it has no tag of its own: the union nesting its union reads the tags that union wrote into its tag
  field. Row ``legacy-nested-enum-members-untagged``: under ``--use-enum-values-in-discriminator`` a nested variant
  whose tag field holds the members of an Enum takes no tag, as in 0.97.0, so its union stays a plain union.
  A class that takes one tag, a msgspec Struct, takes them only where they are one, or where it has no name to be
  tagged by (an inline variant, whose schema path ends in an internal marker); it is then untagged.
* ``inline-inherited-field``: the tag field an inline variant inherits, for a variant that has no name to be tagged by
  (#4829): the last segment of its schema path is an internal marker, and no union it belongs to lists another variant
  with that tag.
* ``path-segment``: the last segment of the variant's schema path: its name for a named schema.
* ``none``: a nested variant without a tag.
"""

EnumTagRule: TypeAlias = Literal["named-members", "all-members"]
"""The rows of ``enum_tag_members``.

* ``named-members``: the members its tags name.
* ``all-members``: no tag names a member (the schema name of the variant, a mapping key its Enum lacks), so the variant
  takes every member of its Enum, which are the only values its tag field can hold.
"""

TagIdentity: TypeAlias = Literal["type-and-value", "legacy-python-equality"]
"""How tags are told apart (``tag_key``).

* ``type-and-value``: by type and value, so ``1`` and ``true`` are two tags (L1: variant names, tagged unions).
* ``legacy-python-equality``: by Python's ``==``, so ``1 == True`` share a tag (L5: whether a union's variants have
  distinct tags, whether a variant's literal is its tag, which tags of a variant two unions disagree on; L6: which
  tags msgspec Structs share).
"""

MappingPathRule: TypeAlias = Literal["selects", "legacy-any-key"]
"""Which keys a discriminator mapping path is matched by (``mapping_path_keys``).

* ``selects``: a path that knows the location it names (``MappingPath.located``) only by that location, so an entry
  names the file it resolves to and no other; a bare name only by the schema name; any other path by the part after
  ``#/``, by a file name unless the path starts with ``#/``, or by a path relative to the document, as written without
  its first segment and, unless it starts with ``#``, with its dot segments removed (``_without_dot_segments``).
* ``legacy-any-key``: by all of them, the bare name included, which can name more schemas; the layout prediction of
  msgspec base flattening (``parser/_passes/plans.py:find_possible_tag_names``) reads it until a tag plan replaces the
  prediction.
"""

MappingPathKey: TypeAlias = tuple[Literal["name", "schema", "file", "relative", "located"], str]
"""A key a mapping path and a schema path are matched by."""

ScalarTagKind: TypeAlias = Literal["integer", "number", "boolean"]
"""The JSON type of a tag property's scalar type, which a mapping key is read as (``mapping_key_tag``)."""

PYDANTIC_SCALAR_KINDS: Final[Mapping[str, ScalarTagKind]] = MappingProxyType({
    **dict.fromkeys(("StrictInt", "PositiveInt", "NegativeInt", "NonNegativeInt", "NonPositiveInt"), "integer"),
    **dict.fromkeys(
        ("StrictFloat", "PositiveFloat", "NegativeFloat", "NonNegativeFloat", "NonPositiveFloat"), "number"
    ),
    "StrictBool": "boolean",
})
"""The kind of each strict or constrained Pydantic scalar type, by its name in ``pydantic``: a bool's, a float's or an
int's, as its text and its JSON value both read."""
SCALAR_TAG_TYPES: Final[Mapping[str, ScalarTagKind]] = MappingProxyType({
    **dict.fromkeys(("int", "conint"), "integer"),
    **dict.fromkeys(("float", "confloat", "Decimal", "condecimal"), "number"),
    "bool": "boolean",
    **PYDANTIC_SCALAR_KINDS,
})
"""The kind of each type the builtin type managers write for an integer, a number and a boolean schema."""

_INTEGER_TEXT: Final = re.compile(r"-?(?:0|[1-9][0-9]*)")
_NUMBER_TEXT: Final = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_BOOLEAN_TEXT: Final[Mapping[str, bool]] = MappingProxyType({"true": True, "false": False})

StructTagClash: TypeAlias = Literal["tag-fields", "tag-types", "shared-tags"]
"""How the tags of a union's tagged msgspec Structs clash (``struct_tag_clash``): by different tag fields, by tags
of different types, or by tags more than one Struct takes."""


@final
@record
class FieldTag:
    """The tag a field holds, and the row of ``FieldTagRule`` it comes from."""

    value: Any
    rule: FieldTagRule


@final
@record
class VariantTags:
    """The tags of a variant, and the row of ``VariantTagRule`` they come from."""

    values: tuple[Any, ...]
    rule: VariantTagRule


@final
@record
class EnumTagMembers:
    """The members of an Enum that tag a variant, and the row of ``EnumTagRule`` they come from."""

    members: tuple[Any, ...]
    rule: EnumTagRule


def field_source_name(*, name: str | None, original_name: str | None, alias: str | None) -> str | None:
    """Return the name the document gives a field: its original name, else its alias, else its Python name."""
    return original_name if original_name is not None else alias or name


def tag_field_matches(
    mode: TagFieldMatch,
    wanted: str,
    /,
    *,
    name: str | None,
    original_name: str | None,
    alias: str | None = None,
    python_name: str | None = None,
) -> bool:
    """Return whether a field holds the discriminator's property ``wanted`` (``TagFieldMatch`` names the modes).

    ``wanted`` is the property name for ``source-name`` and ``original-or-unaliased-python-name``, which also reads the
    default Python name ``python_name``, and the resolved Python name for the others.
    """
    match mode:
        case "source-name":
            return field_source_name(name=name, original_name=original_name, alias=alias) == wanted
        case "python-name":
            return name == wanted
        case "python-or-original-name":
            return wanted in {name, original_name}
        case "original-or-unaliased-python-name":
            return original_name == wanted or (original_name is None and name == python_name)
    assert_never(mode)


def tag_field_kept(
    source_name: str, /, *, is_class_var: bool, name: str | None, original_name: str | None, alias: str | None
) -> bool:
    """Return whether a field is an instance field that the document names ``source_name``, which msgspec refuses.

    msgspec refuses a tag field that a struct or one of its bases declares as a field. A class variable is none, as the
    field of a tagged struct is, and the field is found by the name the document gives it (``tag_field_matches``).
    """
    return not is_class_var and tag_field_matches(
        "source-name", source_name, name=name, original_name=original_name, alias=alias
    )


def redeclared_tag_field(
    tag_fields: AbstractSet[str], /, *, name: str | None, original_name: str | None, alias: str | None
) -> str | None:
    """Return the tag field of a tagged base that a field redeclares, by its Python or its source name, or None.

    Row ``legacy-hash-order``: when both names are tag fields of its bases, it is the one a set intersection yields
    first, which follows string hashing.
    """
    return next(iter({name, field_source_name(name=name, original_name=original_name, alias=alias)} & tag_fields), None)


def field_tag(site: FieldTagSite, facts: FieldTagFacts, /) -> FieldTag | None:
    """Return the one tag a field or a schema holds, or None (``FieldTagSite``, ``FieldTagRule``).

    It holds its ``const``, else the value of its one ``Literal``, else that of its one Enum member, else the tag of
    the schema its ``$ref`` names (not at ``legacy-nested-root-model-tag``).
    """
    if site != "legacy-literal-only" and facts.has_const():
        return _value_tag(site, facts.const(), "const")
    if len(literals := facts.literals()) == 1:
        if site == "legacy-literal-only" and struct_tag_refused(literals[0]):
            return None
        return FieldTag(literals[0], "one-literal")
    if site == "legacy-literal-only":
        return None
    members, value = facts.enum_member()
    if members == 1 and (tag := _value_tag(site, value, "one-member-enum")) is not None:
        return tag
    return None if site == "legacy-nested-root-model-tag" else facts.referenced_tag()


def _value_tag(site: FieldTagSite, value: Any, rule: Literal["const", "one-member-enum"]) -> FieldTag | None:
    """Return the tag a ``const`` or one-member Enum value gives: the value where a ``Literal`` holds it.

    At a variant's field a value of any other kind is its tag too (``value-of-another-kind``).
    """
    if is_tag_value(value, bool_literals=True):
        return FieldTag(value, rule)
    return None if site == "schema" else FieldTag(value, "value-of-another-kind")


def variant_tags(source: VariantTagSource, facts: VariantTagFacts, /) -> VariantTags:  # noqa: PLR0911
    """Return the tags of a variant (``VariantTagSource``, ``VariantTagRule``).

    A variant whose tags are merged takes them all. A variant takes its own tag, else that of the model it replaces;
    a nested one then the tag it inherits, if any.
    Otherwise, and for ``union``, the tag the schema of an ancestor fixes decides, else the mapping keys, else the
    replaced model's tag, else the tag an inline variant inherits, else the path segment; a variant whose tag field
    admits several values takes them in place of the mapping keys or of the rest (``own-field-values``).
    """
    if (merged := facts.merged_tags()) is not None:
        return VariantTags(tuple(merged), "merged-shared-tags")
    if source != "union":
        if (own := facts.own_tag()) is not None:
            return VariantTags((own,), "own-field")
        if (reused := facts.reused_tag()) is not None:
            return VariantTags((reused,), "reused-schema-field")
        if source == "nested":
            if (inherited := facts.inherited_tag()) is not None:
                return VariantTags((inherited,), "inherited-field")
            if (
                (values := facts.own_values())
                and not facts.enum_member_tag_field()
                and (selected := _own_field_values(values, facts))
            ):
                return VariantTags(selected, "own-field-values")
            return VariantTags((), "none")
    if (inherited := facts.inherited_schema_tag()) is not None:
        return VariantTags((inherited,), "inherited-schema-field")
    own = facts.own_values() if source == "variant" else ()
    if mapped := facts.mapped_tags():
        named = facts.mapping_keys()[0]
        if (
            own
            and facts.every_value()
            and not {_json_text(value) for value in own}.isdisjoint(named)
            and len(selected := _own_field_values(own, facts, mapped)) > len(mapped)
        ):
            return VariantTags(selected, "own-field-values")
        return VariantTags(tuple(mapped), "mapping")
    tags = _named_tags(facts)
    if own and (selected := _own_field_values(own, facts)) and not any(_is_one_of(tag, own) for tag in tags.values):
        return VariantTags(selected, "own-field-values")
    return tags


def _named_tags(facts: VariantTagFacts) -> VariantTags:
    """Return the tag of the model reuse replaced, else the one an inline variant inherits, else the path segment."""
    if (reused := facts.reused_tag()) is not None:
        return VariantTags((reused,), "reused-schema-field")
    if (inline := facts.inline_tag()) is not None:
        return VariantTags((inline,), "inline-inherited-field")
    return VariantTags((facts.path_segment(),), "path-segment")


def _is_one_of(tag: object, values: Iterable[TagValue], /) -> bool:
    """Return whether a tag is one of the values, by type and value (``type-and-value``)."""
    return any(same_tag(tag, value, "type-and-value") for value in values)


def _own_field_values(
    own: Sequence[TagValue], facts: VariantTagFacts, mapped: Sequence[TagValue] = (), /
) -> tuple[TagValue, ...]:
    """Return the values of ``own-field-values``: the mapped tags, then the values of the field nothing claims.

    A value is claimed by a mapping key whose JSON text it is (``mapping_key_tag``) or by another variant of the union
    whose tag field admits it (``type-and-value``). A class that takes one tag takes them only where they are one or
    where the variant has no name (a msgspec Struct with several tags stays untagged).
    """
    keys = facts.mapping_keys()[1]
    held = {tag_key(value, "type-and-value") for value in facts.other_values()}
    values = (
        *mapped,
        *(value for value in own if _json_text(value) not in keys and tag_key(value, "type-and-value") not in held),
    )
    return values[:0] if len(values) > 1 and facts.takes_one_tag() and facts.named() else values


def mapping_path_keys(path: str, /, *, rule: MappingPathRule = "selects") -> tuple[MappingPathKey, ...]:
    """Return the keys a discriminator mapping path names a schema by (``MappingPathRule`` names the rules).

    The keys are its name, the part after ``#/``, its file name and its path relative to the document, or, where it
    knows the location it names (``MappingPath``), that location alone; ``legacy-any-key`` adds it to the others.
    """
    location: tuple[MappingPathKey, ...] = (
        (("located", path.located.removesuffix("#")),)
        if isinstance(path, MappingPath) and path.located is not None
        else ()
    )
    if rule == "selects" and location:
        return location
    if rule == "selects" and "/" not in path and "#" not in path:
        return (("name", path),)
    relative: MappingPathKey = ("relative", path[path.find("/") + 1 :])
    schema: MappingPathKey = ("schema", path.rsplit("#/", maxsplit=1)[-1])
    file: MappingPathKey = ("file", path.rsplit("/", maxsplit=1)[-1])
    if rule == "legacy-any-key":
        keys: tuple[MappingPathKey, ...] = (("name", path), schema, file, relative)
    else:
        keys = (schema, relative) if path.startswith("#/") else (schema, file, relative)
    if path.startswith("#"):
        return keys
    resolved: MappingPathKey = ("relative", _without_dot_segments(path))
    return (*keys, *(() if resolved == relative else (resolved,)), *location)


@final
class MappingPath(str):  # noqa: FURB189 - it must be a str wherever a mapping path is read
    """A discriminator mapping path with the location it names, relative to the base of the parse (``located``).

    The parser sets it where it reads the mapping, to the key of the reference the path names from the document that
    declares the mapping (``parser/_union_tags.py:located_mapping_paths``), as it resolves every reference: a path
    through a symlinked directory names the file the link leads to, and a mapping another document declares is read
    against that document's directory wherever the union is held. It is None for a path that names no local file.
    """

    __slots__ = ("located",)

    located: str | None

    def __new__(cls, path: str, located: str | None = None) -> Self:
        """Return the path, text as written, with the location it names."""
        self = super().__new__(cls, path)
        self.located = located
        return self


def _without_dot_segments(path: str) -> str:
    """Return a path with its dot segments removed (RFC 3986, section 5.2.4) and without a leading ``/``.

    The path is read segment by segment: ``.`` goes, ``..`` takes the segment before it, or nothing at the start, so
    ``../x``, ``./x`` and ``x`` read alike, while a name starting with a dot, ``.defs``, is a segment like any other.
    """
    segments: list[str] = []
    for segment in path.split("/"):
        if segment == "..":
            if segments:
                segments.pop()
        elif segment != "." and (segment or segments):
            segments.append(segment)
    return "/".join(segments)


def schema_path_keys(schema_path: str, /) -> tuple[MappingPathKey, ...]:
    """Return the keys the schema path of a model is named by in a discriminator mapping (``mapping_path_keys``).

    Its path relative to the document is that of its file with the dot segments removed (``_without_dot_segments``),
    also without its first segment; its location is the schema path itself, which is relative to the base of the parse.
    """
    relative = _without_dot_segments(document_part(schema_path))
    return (
        ("name", schema_path.rsplit("/", 1)[-1]),
        ("schema", schema_path.rsplit("#/", maxsplit=1)[-1]),
        ("file", schema_path[:-1]),
        ("relative", relative),
        ("relative", "/".join(relative.split("/")[1:])),
        ("located", schema_path.removesuffix("#")),
    )


def mapped_tags(mapping: Mapping[str, str], /, *, schema_path: str, base_schema_paths: Iterable[str] = ()) -> list[str]:
    """Return the keys of a discriminator mapping whose paths select a model, else those selecting its bases.

    A path selects the schema path it shares a key with (``mapping_path_keys``). Keys follow the mapping order, and the
    bases' keys the base order; ``base_schema_paths`` is read only when no path selects the model.
    """

    def selected(schema_path: str) -> list[str]:
        keys = set(schema_path_keys(schema_path))
        return [tag for tag, path in mapping.items() if not keys.isdisjoint(mapping_path_keys(path))]

    return selected(schema_path) or [
        tag for base_schema_path in base_schema_paths for tag in selected(base_schema_path)
    ]


def mapping_key_tag(
    key: str, /, *, member_value: Any = None, literals: Sequence[TagValue] = (), scalar: ScalarTagKind | None = None
) -> Any:
    """Return the tag a discriminator mapping key names: the value of the tag property's type whose JSON text it is.

    A mapping key is text, so it names the value of the Enum member it names (``member_value``, of any kind, None
    where there is none), else the ``Literal`` value of the tag field's type whose JSON text it is, else the value of
    its scalar kind: ``'1'`` of an integer is ``1``, ``'1.5'`` of a number ``1.5`` and ``'true'`` of a boolean
    ``True``. A key that is no such value, and any key of another type, stays the text it is.
    """
    if member_value is not None:
        return member_value
    if literals:
        return next((value for value in literals if _json_text(value) == key), key)
    match scalar:
        case "integer" | "number" if _INTEGER_TEXT.fullmatch(key):
            return int(key)
        case "number":
            return float(key) if _NUMBER_TEXT.fullmatch(key) else key
        case "boolean":
            return _BOOLEAN_TEXT.get(key, key)
    return key


def _json_text(value: TagValue) -> str:
    """Return the JSON text of a ``Literal`` value: a string itself, ``true`` or ``false``, or the digits of an int."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return value if isinstance(value, str) else str(value)


def is_tag_value(value: Any, /, *, bool_literals: bool) -> bool:
    """Return whether a variant's tag is a value its ``Literal`` holds, which a discriminated union needs.

    ``bool_literals`` tells that the output writes bool literals (msgspec does not, and takes no bool tag).
    """
    return is_literal_kind(literal_value_kind(value), bool_literals=bool_literals)


def enum_tag_literal(value: TagValue, member_value: Any, /) -> TagValue:
    """Return the tag a value naming an Enum member writes: the member's value where a ``Literal`` holds it.

    A mapping key ``"1"`` naming the member ``1`` of an integer Enum so becomes ``Literal[1]``.
    """
    return member_value if is_tag_value(member_value, bool_literals=True) else value


def enum_tag_as_values(values: Iterable[Any], /, *, bool_literals: bool) -> bool:
    """Return whether the members that tag a variant are written as their values, ``Literal['v1']``.

    An output whose ``Literal`` holds no enum member (msgspec) writes the values when its ``Literal`` holds each of them
    (``is_literal_kind``); a tag with any other value keeps its members, as an enum of floats stays one that no msgspec
    decodes.
    """
    return all(is_tag_value(value, bool_literals=bool_literals) for value in values)


def enum_tag_members(named: Iterable[Any], members: Callable[[], Iterable[Any]], /) -> EnumTagMembers:
    """Return the members of an Enum that tag a variant, written as members (``EnumTagRule``).

    ``named`` holds, for each tag of the variant, the member it names or None, and ``members`` yields every member of
    the Enum, which it is asked for only when no tag names one.
    """
    if found := tuple(member for member in named if member is not None):
        return EnumTagMembers(found, "named-members")
    return EnumTagMembers(tuple(members()), "all-members")


def tag_key(value: Any, /, identity: TagIdentity) -> object:
    """Return the key that tells a tag apart from others (``TagIdentity`` names the rules)."""
    return (type(value), value) if identity == "type-and-value" else value


def same_tag(left: Any, right: Any, /, identity: TagIdentity) -> bool:
    """Return whether two values are the same tag (``tag_key``)."""
    return tag_key(left, identity) == tag_key(right, identity)


def distinct_tags(values: Iterable[Any], /, identity: TagIdentity) -> bool:
    """Return whether no two of the tags are the same tag (``tag_key``)."""
    keys = [tag_key(value, identity) for value in values]
    return len(set(keys)) == len(keys)


def same_tags(left: Iterable[Any], right: Iterable[Any], /, identity: TagIdentity) -> bool:
    """Return whether two lists of tags hold the same tags (``tag_key``), in any order and number."""
    return {tag_key(value, identity) for value in left} == {tag_key(value, identity) for value in right}


def union_tag_values(
    literals: Mapping[int, Any], /, *, branch_count: int, required: Container[int]
) -> dict[int, Any] | None:
    """Return the msgspec tag of every branch of a union by branch index, or None when the property tags no union.

    ``literals`` are the property's literals by branch index and ``required`` the indexes of the branches requiring the
    property. It tags the union when every one of the ``branch_count`` branches holds a literal for it, requires it and
    holds a str or an int, which msgspec takes as a tag (``is_tag_kind``).
    """
    if len(literals) != branch_count or not all(
        index in required and is_tag_kind(literal_value_kind(literal)) for index, literal in literals.items()
    ):
        return None
    return dict(literals)


def tagged_union_discriminator(declared: object, /, *, literal_property: str) -> dict[str, Any]:
    """Return the discriminator a union of msgspec Structs is captured with: by the property tagging every branch.

    ``declared`` is the discriminator in the schema object's extras, whose other keys stay. The property replaces the
    one the schema's discriminator names, and its ``mapping`` goes with the property it names, as its keys are values
    of that property, not tags of the other (row ``legacy-literal-property-replaces-declared``: L5 then tags the
    variants by their literals, never by the declared property).
    """
    if not isinstance(declared, dict):
        return {"propertyName": literal_property}
    if declared.get("propertyName") == literal_property:
        return {**declared, "propertyName": literal_property}
    return {key: value for key, value in declared.items() if key != "mapping"} | {"propertyName": literal_property}


def struct_tag_field(*, property_name: str, field_name: str, by_payload_name: bool) -> str:
    """Return the ``tag_field`` a union's msgspec Structs are tagged with.

    Row ``legacy-python-name``: unless ``--tag-msgspec-by-payload-name`` or ``--use-msgspec-tagged-unions`` is given,
    the Structs whose tag fields hold one literal each take the Python name the property resolves to, which msgspec
    looks for in the payload instead, so a property named ``pet-kind`` (``pet_kind``) decodes nothing. With either
    option the tag field is the property name the payload carries.
    """
    return property_name if by_payload_name else field_name


def struct_tag_refused(value: object, /) -> bool:
    """Return whether msgspec refuses a value as a Struct tag: an int beyond the 64-bit range (``int_values``).

    A bool is no int (``literal_value_kind``).
    """
    return literal_value_kind(value) == "int" and _applicability.int_beyond_values(_applicability.MSGSPEC_OUTPUT, value)


def struct_tag_conflicts(value: TagValue | None, mapped: Iterable[str], /) -> bool:
    """Return whether a variant cannot take ``value`` as its msgspec tag: none, a refused one or a differing key.

    msgspec refuses an int beyond the 64-bit range (``struct_tag_refused``). A mapping key is a string, so it names the
    tag whose text it is, as ``Enum.find_member`` reads keys: the key ``"1"`` names the tag ``1`` an integer Enum
    member gives it (``enum_tag_literal``), as for ``Literal[1]``.
    """
    return value is None or struct_tag_refused(value) or any(key != str(value) for key in mapped)


def struct_tag_clash(
    tags: Sequence[tuple[Any, Any]], /, identity: TagIdentity
) -> tuple[StructTagClash, list[Any]] | None:
    """Return how the ``(tag_field, tag)`` pairs of a union's tagged msgspec Structs clash, and the values that do.

    msgspec tells them apart only by one tag field (else ``tag-fields`` with the fields in order), with tags of one
    type (``tag-types``) that are distinct (else ``shared-tags`` with the tags more than one takes, by ``tag_key``).
    """
    if len(tag_fields := [*dict.fromkeys(tag_field for tag_field, _ in tags)]) > 1:
        return "tag-fields", tag_fields
    if len({type(tag) for _, tag in tags}) > 1:
        return "tag-types", []
    by_key: dict[object, list[Any]] = {}
    for _, tag in tags:
        by_key.setdefault(tag_key(tag, identity), []).append(tag)
    if shared := [same[0] for same in by_key.values() if len(same) > 1]:
        return "shared-tags", shared
    return None


def struct_union_refusal(
    tags: Sequence[tuple[Any, Any] | None], /
) -> tuple[StructTagClash | Literal["untagged"], list[Any]] | None:
    """Return why msgspec refuses a union of distinct Structs with these tags (``None``: untagged), or None.

    msgspec decodes a union of several Struct types only if all are tagged (else ``untagged``) and their tags do not
    clash (``struct_tag_clash``); a union of one Struct needs no tag.
    """
    if len(tags) < 2:  # noqa: PLR2004
        return None
    if len(tagged := [tag for tag in tags if tag is not None]) < len(tags):
        return "untagged", []
    return struct_tag_clash(tagged, "legacy-python-equality")


def struct_tag_options(*, own_tag: Any, own_tag_field: Any, bases: Sequence[tuple[Any, Any]]) -> tuple[Any, Any]:
    """Return the ``tag`` and ``tag_field`` of a msgspec Struct, inheriting those of its bases as msgspec does.

    ``bases`` are the options of its generated Struct bases in base order; the first base setting an option wins, and
    the Struct's own options win over its bases'. ``tag=False`` clears both, so the Structs inheriting from it are
    untagged too.
    """
    tag = tag_field = None
    for base_tag, base_tag_field in reversed(bases):
        tag = tag if base_tag is None else base_tag
        tag_field = tag_field if base_tag_field is None else base_tag_field
    if (tag := tag if own_tag is None else own_tag) is False:
        return None, None
    return tag, tag_field if own_tag_field is None else own_tag_field


def struct_discriminator_tag(tag: Any, tag_field: Any, /, *, class_name: str) -> tuple[Any, Any] | None:
    """Return the tag field and the tag msgspec tells a Struct apart by in a union, or None if it is untagged.

    msgspec defaults the tag field to ``type`` and the tag (also for ``tag=True``) to the class name.
    """
    if tag is None and tag_field is None:
        return None
    return "type" if tag_field is None else tag_field, class_name if tag is None or tag is True else tag
