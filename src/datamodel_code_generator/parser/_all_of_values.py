"""The allOf value merging of the JSON Schema parser (L1): value parts, their intersection, merged roots and sites.

Each function takes the parser through ``AllOfValuesHost``, which ``JsonSchemaParser`` satisfies structurally. The
methods that tests call or that other parts of the parser call stay on the parser as delegators to these functions
(``parser/jsonschema.py``), and these functions call them through the parser. The methods that a warning names
(``_enforced_value_keywords``, ``_merge_all_of_root_validation_keywords``, ``_satisfiable_all_of_value_parts``) and
``_merge_value_schemas``, which names ``JsonSchemaParser``, stay parser methods.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property, partial, reduce
from itertools import chain, islice
from typing import TYPE_CHECKING, Any, Final, Literal, TypeAlias, cast

from typing_extensions import Protocol, final

from datamodel_code_generator._constraint_applicability import all_of_root_keyword_kinds
from datamodel_code_generator._json_schema import (
    DEFINITION_KEYS,
    INSTANCE_DATA_KEYWORDS,
    SINGLE_SCHEMA_SHAPES,
    json_value_key,
    non_null_types,
    schema_positions,
)
from datamodel_code_generator._model_keys import FIELDLESS_SITE_KEY
from datamodel_code_generator._regex_syntax import (
    is_portable_pattern,
    pattern_engine,
    patterns_conjoin_on_every_engine,
    runs_on_default_engine,
)
from datamodel_code_generator._shared_types import SchemaParseError
from datamodel_code_generator._url_redaction import named_location
from datamodel_code_generator.enums import AllOfClassHierarchy, AllOfMergeMode
from datamodel_code_generator.model._decisions.enum_kind import holds_inherited_member_value, holds_member_value
from datamodel_code_generator.model.enum import Enum, enum_value_base
from datamodel_code_generator.parser import _lightweight_types, _schema_refs, _value_keywords
from datamodel_code_generator.parser._intersection import (
    BRANCH_COMBINATION_LIMIT,
    SCALAR_ITEM_KEYWORDS,
    SCALAR_ITEM_TYPES,
    all_of_member_row,
    branch_combinations,
    common_types,
    concatenating_row,
    declared_types,
    intersect_enum_values,
    intersects_all_of_constraints,
)
from datamodel_code_generator.parser._intersection import json_values_equal as _json_literal_values_equal
from datamodel_code_generator.parser._lightweight_types import LightweightTypesHost, _intersect_constraint
from datamodel_code_generator.parser._null_facts import null_schema, null_sources
from datamodel_code_generator.parser._passes.imports import alias_loop_failure
from datamodel_code_generator.parser._schema_object import (
    _MODELED_POSITIONS,
    JsonSchemaObject,
    _is_false_all_of,
    _located,
    _named_path,
)
from datamodel_code_generator.parser._schema_reading import (
    _LIGHTWEIGHT_MAX_DEPTH,
    _LIGHTWEIGHT_MAX_UNION_ELEMENTS,
    _AllOfItemGroups,
    _constraint_values,
    _declares_key_keywords,
    _enum_without_positions,
    _intersect_parts,
    _is_object_only_type,
    _merges_ref_siblings,
    _numeric_type_domain,
    _schema_dump,
    _schema_implies,
    _with_ref_siblings,
)
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.reference import Reference, _is_special_path
from datamodel_code_generator.types import Types

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
    from contextlib import AbstractContextManager

    from datamodel_code_generator.model import DataModel
    from datamodel_code_generator.parser._null_facts import NullMode
    from datamodel_code_generator.parser._schema_graph import _TargetNode
    from datamodel_code_generator.parser._schema_refs import SchemaRefsHost
    from datamodel_code_generator.parser.schema_version import JsonSchemaFeatures
    from datamodel_code_generator.reference import SchemaLocation
    from datamodel_code_generator.types import DataType

__all__ = [
    "AllOfValuesHost",
    "OneMemberSite",
    "ValueSite",
    "adds_map_keywords",
    "all_of_enum_site_schema",
    "all_of_pattern_conjunction",
    "all_of_reference_value_schema",
    "all_of_root_value_schema",
    "all_of_site_schema",
    "all_of_value_row",
    "all_of_value_union_site",
    "all_of_value_variants",
    "allof_lightweight_items",
    "allof_requires_model_type",
    "array_all_of_site_schema",
    "checks_decoded_text",
    "collect_all_of_value_parts",
    "conjoined_declarations",
    "drops_holder_engine_reference",
    "handle_allof_root_model_with_constraints",
    "holds_union_member",
    "intersect_all_of_value_parts",
    "intersect_typed_value_parts",
    "intersects_value_parts",
    "is_all_of_mapping_item",
    "is_all_of_value_part",
    "is_root_model_schema",
    "layers_on_reference",
    "legacy_site_keywords",
    "merge_all_of_object",
    "merge_all_of_root_schema",
    "merge_all_of_root_value_children",
    "merge_all_of_root_value_nodes",
    "merge_all_of_value_schema",
    "merged_enum_fails",
    "one_member_site",
    "output_enforced_value_keywords",
    "pattern_selects_holder_engine",
    "patterns_need_holder_engine",
    "raise_unsatisfiable_schema",
    "read_false_all_of_array_positions",
    "read_false_all_of_map_schemas",
    "read_false_all_of_values",
    "ref_member_narrows_literals",
    "reference_root",
    "reference_site_schema",
    "reference_site_value",
    "reference_value_parts",
    "schema_has_own_value_keywords",
    "schema_requires_model_type",
    "schema_signature",
    "site_schema",
    "unsatisfiable_value_keywords",
    "without_allof_keywords",
]

_DERIVED_FROM_REF_KEY = "_derived_from_ref"
_SITE_CONSTRAINTS_SCHEMA_KEY = "_site_constraints"
"""The constraints an allOf site adds to its one ``$ref`` target (``reference_site_constraints``), kept on the bare
reference ``merge_all_of_root_schema`` rewrites the site to, which the root type that names the target records."""
_ALL_OF_VALUE_PART_EXCLUDED_EXTRAS = frozenset({
    *schema_positions("applicator", without=(*_MODELED_POSITIONS, "dependencies", "extends")),
    "dependentRequired",
    "x-python-type",
})
"""The extras that keep an allOf member from being a value part: ``dependentRequired``, ``x-python-type`` and the
applicators held in extras, except ``dependencies`` and ``extends`` (legacy)."""
_ALL_OF_PARTS: Final = "its allOf members and its own keywords"
"""The parts the unsatisfiable warning names for an allOf site no value satisfies."""
_ALL_OF_MEMBER_ANNOTATIONS: Final = frozenset({"description", "default", "examples", "deprecated"})
"""The annotations an allOf site takes from its members when it does not write them itself."""
_COMBINATORS: Final = frozenset({"allOf", "anyOf", "oneOf"})
_OBJECT_KEYWORDS: Final = frozenset({*schema_positions("object"), "required", "minProperties", "maxProperties"})
"""The keywords that constrain objects only, which the values beside the object branches of an allOf do not meet."""
_ValueConjunction: TypeAlias = tuple[tuple[JsonSchemaObject, ...], tuple[str, ...]]
"""The value parts of one combination of branches, and the ``$ref`` its members and branches write themselves."""
_PartPatterns: TypeAlias = Literal["inline", "reference", "portable"]
"""How an allOf value part reads its ``pattern`` (``is_all_of_value_part``)."""
_LiteralSiteRow: TypeAlias = Literal["literals-written", "legacy-all-of-literal-keeps-python-re-reference"]
"""How an allOf site that writes an ``enum`` or ``const`` reads the pattern of a type it references
(``_literal_site_row``)."""


def _keeps(parser: AllOfValuesHost, row: str) -> bool:
    """Return whether the parse keeps the ``legacy-*`` row ``row`` of ``parser/_intersection.py:LEGACY_ROWS``."""
    return row in parser._legacy_intersection


def _bare_ref_members(obj: JsonSchemaObject) -> list[str]:
    """Return the references of the ``$ref`` members of an allOf, or none when one of them has sibling keywords.

    A member written with sibling keywords is the site's own inline schema (decision 4), so the site is no reference
    with more assertions.
    """
    members = [item for item in obj.allOf if isinstance(item, JsonSchemaObject) and item.ref]
    if any(member.has_ref_with_schema_keywords for member in members):
        return []
    return [ref for member in members if (ref := member.ref)]


def _derived_site(site: JsonSchemaObject, refs: Sequence[str]) -> JsonSchemaObject:
    """Mark a site schema built from the parts of its one ``$ref`` target without the reference, and return it.

    The model built from it records that target (``JsonSchemaParser._record_derived_from``), so a model-level type
    override of the target applies to it as well.
    """
    if len(refs) == 1 and not site.ref and not site.allOf:
        site.__dict__[_DERIVED_FROM_REF_KEY] = refs[0]
    return site


def _enum_narrowed_by_part_consts(
    intersection: JsonSchemaObject, parts: Sequence[JsonSchemaObject], *, const_support: bool
) -> JsonSchemaObject:
    """Return the intersection of allOf value parts with its enum narrowed to the const of each part without an enum.

    A dialect without ``const`` (draft-04, OpenAPI 3.0) reads it as an unknown keyword, so nothing narrows there.

    Such a const is a part of its own that a value must equal, as the one-value enum --use-single-value-enum-as-const
    reads as that const is, so it narrows the enum the same way and the enum then stands for it. The intersection is
    returned as it is without such a const, and where no enum value equals every such const (no value meets the parts).
    """
    if (
        not const_support
        or not intersection.enum
        or not (consts := [part.extras["const"] for part in parts if _is_enumless_const(part)])
    ):
        return intersection
    excluded = {
        position
        for position, value in enumerate(intersection.enum)
        if not all(_json_literal_values_equal(const, value) for const in consts)
    }
    if not excluded or len(excluded) == len(intersection.enum):
        return intersection
    return _enum_without_positions(intersection, excluded).model_copy(
        update={"extras": {key: value for key, value in intersection.extras.items() if key != "const"}}
    )


def _is_enumless_const(part: JsonSchemaObject) -> bool:
    """Return whether a value part holds a const and no enum."""
    return "const" in part.extras and not part.enum


def _non_null_types(type_: str | list[str] | None) -> str | list[str] | None:
    return non_null_types(type_) if isinstance(type_, list) else type_


def _excludes_objects(type_: str | list[str] | None) -> bool:
    """Return whether a schema type is written and names no object."""
    return type_ is not None and "object" not in declared_types(type_)


_ALL_OF_VALUE_ITEM_KEYWORDS: Final = schema_positions("modeled", "array", shapes=SINGLE_SCHEMA_SHAPES)
"""The item schemas an allOf value part writes, which the intersection of the parts keeps."""
_ALL_OF_VALUE_KEYWORDS: Final = frozenset({
    "type",
    "format",
    "enum",
    "nullable",
    *_ALL_OF_VALUE_ITEM_KEYWORDS,
    *JsonSchemaObject.__constraint_fields__,
})
"""The keywords of an allOf site that its parts' intersection writes, not its own annotations."""
_PATTERN_SCAN_SKIPPED_KEYWORDS: Final = INSTANCE_DATA_KEYWORDS | {"patternProperties", *DEFINITION_KEYS}
"""The keywords whose values hold no subschema a type carries; ``patternProperties`` counts by its keys and values."""


class AllOfValuesHost(LightweightTypesHost, Protocol):
    """The options, run state and hooks of the parser that the allOf value merging reads."""

    _all_of_root_value_ref_stack: set[tuple[_TargetNode, ...]] | None

    @property
    def allof_class_hierarchy(self) -> AllOfClassHierarchy:
        """How allOf members become base classes (``--allof-class-hierarchy``)."""

    @property
    def data_model_type(self) -> type[DataModel]:
        """The model type of the output."""

    @property
    def collapse_root_models(self) -> bool:
        """Whether root models are collapsed into their users."""

    @property
    def data_model_root_type(self) -> type[DataModel]:
        """The root model type of the output."""

    @property
    def _null_mode(self) -> NullMode:
        """The options that change how parse sites read null (``parser/_null_facts.py``)."""

    @property
    def _root_validates_literals(self) -> bool:
        """Whether the root model class validates the literal values of a root (``add_literal_validation``)."""

    def parse_root_type(
        self,
        name: str,
        obj: JsonSchemaObject,
        path: list[str],
    ) -> DataType:
        """Parse a root-level type into a root model."""

    def _drop_incompatible_inherited_constraints(
        self,
        child: dict[str, Any],
        parent_types: frozenset[str],
    ) -> dict[str, Any]:
        """Avoid applying schema constraints to incompatible Python value types."""

    def _enforced_value_keywords(
        self, schema: JsonSchemaObject
    ) -> tuple[frozenset[str], bool, dict[str, Any], dict[str, Any]]:
        """Return what a value schema enforces: its types, null, the constraints its type takes and other keywords."""

    def _enum_site_form(self, obj: JsonSchemaObject, name: str | None) -> Literal["const", "literal", "class"]:
        """Return the form a site writes an enum it reads in: its const, a Literal or an Enum class."""

    def _features_at(self, at: JsonSchemaObject | SchemaLocation | None) -> JsonSchemaFeatures:
        """Return the schema features that read a schema object (``parser/jsonschema.py``)."""

    def _get_enum_model_class(self, type_: Types | None, enum_values: list[Any]) -> tuple[type[Enum], Types | None]:
        """Return the enum model class and the schema type whose value type it also subclasses, else None."""

    def _get_enum_type(self, obj: JsonSchemaObject) -> Types | None:
        """Return the type an enum class of the schema may specialize or subclass."""

    def _get_inherited_property_map(
        self,
        base_classes: list[Reference],
    ) -> Mapping[str, tuple[JsonSchemaObject | bool, str]]:
        """Return the effective raw property map in inherited C3 order, read-only."""

    def _get_schema_type(self, obj: JsonSchemaObject, type_: str, format_: str) -> Types:
        """Get the Types enum for a type and format of ``obj``, applying custom type mappings."""

    def _group_allof_items(
        self,
        allof_items: Sequence[JsonSchemaObject],
        depth: int,
        visited: frozenset[int],
        max_depth: int,
        max_union_elements: int,
    ) -> _AllOfItemGroups | None:
        """Group allOf members by the part of the lightweight type each one gives, or None when one gives none."""

    def _has_pattern_properties_validator(self, obj: JsonSchemaObject) -> bool:
        """Return whether schema runtime validation owns patternProperties dispatch."""

    def _inherited_override_row(self, parent: dict[str, Any], child: dict[str, Any]) -> dict[str, Any]:
        """Return ``parser/_intersection.py:inherited_override_row`` under the merge mode of this parse."""

    def _iter_schema_validation_sources(
        self,
        obj: JsonSchemaObject,
        visited_refs: frozenset[_TargetNode] = frozenset(),
        *,
        include_references: bool = True,
        sibling_yield: Literal["ref-less-copy", "applicator-copy"] = "ref-less-copy",
    ) -> Iterator[JsonSchemaObject]:
        """Yield the schema and its allOf sources, without the document each was read from."""

    def _keeps_schema_validator_model(self, obj: JsonSchemaObject) -> bool:
        """Return whether a schema validator rule keeps a site a model of its own (--generate-schema-validators)."""

    def _merge_all_of_root_validation_keywords(self, merged: dict[str, Any], sources: list[JsonSchemaObject]) -> None:
        """Preserve literal and item intersections while materializing a value reference."""

    def _merge_primitive_schemas_for_allof(self, items: list[JsonSchemaObject]) -> JsonSchemaObject | None:
        """Return the one primitive schema the parts of an allOf merge into, if they merge."""

    def _merge_value_schemas(self, schemas: list[JsonSchemaObject]) -> JsonSchemaObject | None:
        """Merge schemas that constrain one value, unless their types, formats or literals disagree."""

    def _other_keys_schema(self, obj: JsonSchemaObject) -> JsonSchemaObject | None:
        """Return the additionalProperties schema typing the keys no pattern matches (``parser/_object_maps.py``)."""

    def _parse_all_of_merged_root(self, name: str, merged_root: JsonSchemaObject, path: list[str]) -> DataType:
        """Parse the schema an allOf merges into like the same schema written without allOf."""

    def _parse_all_of_root_value(self, name: str, merged_root: JsonSchemaObject, path: list[str]) -> DataType:
        """Keep literal membership alongside the existing scalar or container representation."""

    def _ref_siblings_apply_to(
        self, schema: JsonSchemaObject, *, legacy: Literal["first-read", "parsed-document", "as-written"]
    ) -> bool:
        """Return whether the keywords beside the ``$ref`` of ``schema`` apply with it (``parser/jsonschema.py``)."""

    def _satisfiable_all_of_value_parts(self, site: ValueSite) -> list[JsonSchemaObject] | None:
        """Return the parts of an allOf site whose members each describe one value, references resolved, else None."""

    def _schema_literal_values(self, obj: JsonSchemaObject) -> tuple[object, ...] | None:
        """Return direct const/enum values after their JSON Schema intersection."""

    def _temporarily_enable_field_constraints(self) -> AbstractContextManager[None]:
        """Render an internal annotated alias with Field constraints without bypassing parser hooks."""

    def _temporary_constraint_values(self, obj: JsonSchemaObject, data_type: DataType | None) -> dict[str, Any]:
        """Return the constraint values ``obj`` writes beside ``data_type``, a type built only to read them."""

    def _typed_nullable_map_value_schema(self, obj: JsonSchemaObject) -> JsonSchemaObject | None:
        """Return the value schema of a nullable map when this run types its values (``parser/_object_maps.py``)."""


def schema_requires_model_type(
    parser: AllOfValuesHost,
    item: JsonSchemaObject,
    *,
    resolve_ref: bool = False,
    visited_refs: frozenset[_TargetNode] | None = None,
) -> bool:
    """Return whether a schema describes a model-shaped object."""
    if item.ref:
        if (
            not resolve_ref
            or (target := _schema_refs.unvisited_ref_target(parser, item.ref, visited_refs or frozenset())) is None
        ):
            return True
        return schema_requires_model_type(parser, target[0], resolve_ref=True, visited_refs=target[1])
    return item.has_model_shape


def allof_requires_model_type(
    parser: AllOfValuesHost,
    items: Iterable[JsonSchemaObject | bool],
    *,
    resolve_ref: bool = False,
    visited_refs: frozenset[_TargetNode] | None = None,
) -> bool:
    """Return whether allOf members describe a model-shaped schema."""
    return any(
        isinstance(item, JsonSchemaObject)
        and (
            schema_requires_model_type(parser, item, resolve_ref=resolve_ref, visited_refs=visited_refs)
            or any(
                members and allof_requires_model_type(parser, members, resolve_ref=True, visited_refs=visited_refs)
                for members in (item.allOf, item.anyOf, item.oneOf)
            )
        )
        for item in items
    )


def schema_has_own_value_keywords(parser: AllOfValuesHost, schema: JsonSchemaObject) -> bool:  # noqa: ARG001
    return bool(schema.type or schema.format or schema.enum or schema.has_constraint or "const" in schema.extras)


def without_allof_keywords(parser: AllOfValuesHost, schema: JsonSchemaObject) -> JsonSchemaObject:
    schema_dict = schema.model_dump(exclude_unset=True, by_alias=True)
    schema_dict.pop("allOf", None)
    return schema_of_row(parser, schema_dict)


def is_all_of_value_part(parser: AllOfValuesHost, schema: JsonSchemaObject, *, patterns: _PartPatterns) -> bool:
    """Return whether an allOf member is a schema of one value whose keywords the intersection table reads.

    ``patterns`` tells how its ``pattern`` is read. An ``inline`` part, written at the site, keeps the earlier form
    of the site where its pattern selects a regex engine of the model that holds the field
    (``pattern_selects_holder_engine``), as that engine would apply to the model's other patterns. A ``reference``
    part, a ``$ref`` member merged with its siblings, takes any: the pattern stays in the type it names
    (``drops_holder_engine_reference`` keeps the sites whose value would write it without that type). ``portable``,
    the legacy reading of the branch conjunctions (``_value_conjunctions``), keeps the earlier form for a pattern the
    static scanner cannot certify as portable (``is_portable_pattern``).
    """
    return not (
        schema.ref
        or schema.is_boolean_schema_false
        or schema.anyOf
        or schema.oneOf
        or schema.prefixItems
        or schema.recursiveRef
        or schema.dynamicRef
        or schema.custom_type_path
        or _ALL_OF_VALUE_PART_EXCLUDED_EXTRAS.intersection(schema.extras)
        or schema_requires_model_type(parser, schema)
        or (schema.pattern is not None and not _reads_part_pattern(parser, schema.pattern, patterns))
    )


def _reads_part_pattern(parser: AllOfValuesHost, pattern: str, patterns: _PartPatterns) -> bool:
    """Return whether an allOf value part with ``pattern`` is read as ``patterns`` says (``is_all_of_value_part``)."""
    if patterns == "reference":
        return True
    if patterns == "portable":
        return is_portable_pattern(pattern)
    return not pattern_selects_holder_engine(parser, pattern)


def pattern_selects_holder_engine(parser: AllOfValuesHost, pattern: str) -> bool:
    """Return whether a pattern written into a field selects a regex engine in the config of the model holding it.

    Only an output whose models pick a regex engine (``REGEX_ENGINES`` holds ``rust``) selects one, for a pattern the
    default engine does not run as written (``pattern_engine``, row ``model``).
    """
    return "rust" in parser.data_type_manager.REGEX_ENGINES and not runs_on_default_engine(
        pattern_engine(pattern, row="model")
    )


def _folds_unconjoinable_patterns(parser: AllOfValuesHost, item: JsonSchemaObject, member: JsonSchemaObject) -> bool:
    """Return whether a ``$ref`` member's own ``pattern`` and those of the schema it names do not conjoin as one.

    ``member`` is ``item`` merged with the schema it names. Where the member's pattern differs from those of the
    referenced schema (``reference_value_parts``), the merge folds them into one; the site keeps its earlier form
    where the fold, or a pattern it folds, does not conjoin on every engine (``patterns_conjoin_on_every_engine``).
    """
    if item.pattern is None or item.ref is None:
        return False
    targets = [part.pattern for part in reference_value_parts(parser, item.ref) or () if part.pattern is not None]
    folded = [item.pattern, *targets, *([member.pattern] if member.pattern is not None else [])]
    return targets != [item.pattern] and not patterns_conjoin_on_every_engine(folded)


def collect_all_of_value_parts(
    parser: AllOfValuesHost, schema: JsonSchemaObject, parts: list[JsonSchemaObject], *, resolve_refs: bool = False
) -> bool:
    """Append the parts of an allOf schema to ``parts``: its members in document order, then its own keywords.

    A member that is itself an allOf contributes its parts, and with ``resolve_refs`` a ``$ref`` member contributes
    those of the schema it references, merged with its siblings. The own keywords are a part when they write a
    value keyword or an item schema. Return False when a part is no schema of one value (``is_all_of_value_part``),
    when a ``$ref`` member's own pattern does not conjoin with those of the schema it names
    (``_folds_unconjoinable_patterns``), and when the parts hold two or more patterns that do not conjoin on every
    engine (``patterns_conjoin_on_every_engine``).
    """
    start = len(parts)
    for item in schema.allOf:
        if item is True:
            continue
        if not isinstance(item, JsonSchemaObject):
            return False
        member = (
            parser._merge_ref_with_schema(item, named_location(schema.schema_location, "allOf"))
            if resolve_refs
            else item
        )
        if not is_all_of_value_part(parser, member, patterns="reference" if item.ref else "inline") or (
            item.ref and _folds_unconjoinable_patterns(parser, item, member)
        ):
            return False
        if member.allOf:
            if not collect_all_of_value_parts(parser, member, parts, resolve_refs=resolve_refs):
                return False
        else:
            parts.append(member)
    if _writes_value_part(parser, schema):
        if not is_all_of_value_part(parser, own := without_allof_keywords(parser, schema), patterns="inline"):
            return False
        parts.append(own)
    patterns = list(dict.fromkeys(part.pattern for part in parts[start:] if part.pattern is not None))
    return len(patterns) <= 1 or patterns_conjoin_on_every_engine(patterns)


def _writes_value_part(parser: AllOfValuesHost, schema: JsonSchemaObject) -> bool:
    """Return whether the own keywords of an allOf schema are one of its parts: a value keyword or an item schema."""
    item_schemas = (getattr(schema, keyword) for keyword in _ALL_OF_VALUE_ITEM_KEYWORDS)
    return schema_has_own_value_keywords(parser, schema) or any(item is not None for item in item_schemas)


def all_of_value_row(parser: AllOfValuesHost, obj: JsonSchemaObject) -> dict[str, Any]:
    """Return the schema the lightweight type of an allOf value schema is built from, as a dump.

    It is the merge ``_build_allof_type`` writes for members that are value schemas (the parts of
    ``_collect_all_of_value_parts``): the first typed member with every member's constraints intersected, and
    nothing when it writes no type.
    """
    items = [item for item in allof_lightweight_items(parser, obj) if isinstance(item, JsonSchemaObject)]
    if len(items) == 1:
        return items[0].model_dump(exclude_unset=True, by_alias=True)
    if (
        groups := parser._group_allof_items(
            items, 0, frozenset(), _LIGHTWEIGHT_MAX_DEPTH, _LIGHTWEIGHT_MAX_UNION_ELEMENTS
        )
    ) is None or not groups.primitives:
        return {}
    return _lightweight_types.merge_primitive_schemas(parser, [*groups.primitives, *groups.constraint_only]).model_dump(
        exclude_unset=True, by_alias=True
    )


def intersect_all_of_value_parts(
    parser: AllOfValuesHost, parts: list[JsonSchemaObject], row: dict[str, Any], where: str | None
) -> JsonSchemaObject:
    """Return the intersection of the parts of an allOf value schema, keeping the merge ``row`` where it is exact.

    A keyword the row drops (another member's ``enum``, ``const`` or item schemas, a nested member's bounds, a type
    list) is taken from the first part that has it before the parts are intersected: ``additionalItems`` only with
    the ``items`` of its own part, which it qualifies, and item schemas only where the intersected ``type`` admits
    arrays, since they constrain nothing else. A keyword whose parts have no value
    in common keeps the row's value, with a warning naming ``where`` unless it is None.
    """
    row.pop("allOf", None)
    dumps = [part.model_dump(exclude_unset=True, by_alias=True) for part in parts]
    extras_key = JsonSchemaObject.__extra_key__
    row_extras = row[extras_key] = dict(row.get(extras_key, {}))
    added = {
        keyword: next(dump[keyword] for dump in dumps if keyword in dump)
        for keyword in (
            "type",
            "enum",
            "nullable",
            "items",
            "unevaluatedItems",
            *JsonSchemaObject.__constraint_field_order__,
        )
        if keyword not in row and any(keyword in dump for dump in dumps)
    }
    if "items" in added and "additionalItems" not in row:
        items_part = next(dump for dump in dumps if "items" in dump)
        if "additionalItems" in items_part:
            added["additionalItems"] = items_part["additionalItems"]
    row.update(added)
    if "const" not in row_extras and (
        const_part := next((dump for dump in dumps if "const" in dump.get(extras_key, {})), None)
    ):
        row_extras["const"] = added["const"] = const_part[extras_key]["const"]
    intersection = _intersect_parts(parser, dumps, row, where=where, parts=(_ALL_OF_PARTS,))
    keywords = intersection.keywords
    dropped = set(intersection.unsatisfiable)
    if "array" not in declared_types(keywords.get("type")):
        dropped.update(_ALL_OF_VALUE_ITEM_KEYWORDS)
    for keyword in added.keys() & dropped:
        if keyword == "const":
            keywords[extras_key] = {key: value for key, value in keywords[extras_key].items() if key != "const"}
        else:
            keywords.pop(keyword)
    return parser._schema_object(keywords)


def legacy_site_keywords(parser: AllOfValuesHost, site: ValueSite) -> JsonSchemaObject | None:
    """Return the keywords that the root field of an allOf value site writes where the site keeps its earlier form.

    Under ``legacy-all-of-site-form`` the site is typed by the form it is written in, built from the site schema, which
    declares none of the keywords of its parts; its root field writes the intersection of its parts, as the site does
    without the row, where they are the values of a site that some value meets (``_satisfiable_all_of_value_parts``)
    without references, literals, two item schemas or two formats (``intersects_value_parts``). The intersection
    declares no ``type``, so the type of that earlier form decides which keywords the field takes (``Any`` takes none),
    and the field leaves out those its type enforces itself; nor the patterns of two parts, whose lookaheads under
    ``legacy-lookahead-patterns`` no engine is checked to run: it writes the site's own pattern then, if any, as it did
    up to 0.89.0. None for every other site, whose root writes none.
    """
    obj, parts = site.obj, []
    if (
        not _keeps(parser, "legacy-all-of-site-form")
        or not collect_all_of_value_parts(parser, obj, parts)
        or parser._satisfiable_all_of_value_parts(site) is None
        or not intersects_value_parts(parser, parts, literals=False)
    ):
        return None
    lookaheads = len({part.pattern for part in parts if part.pattern is not None}) > 1
    keywords = intersect_all_of_value_parts(parser, parts, all_of_value_row(parser, obj), None)
    return parser._schema_object(
        {
            keyword: value
            for keyword, value in keywords.model_dump(exclude_unset=True, by_alias=True).items()
            if keyword != "type" and (keyword != "pattern" or not lookaheads)
        }
        | ({"pattern": obj.pattern} if lookaheads and obj.pattern is not None else {})
    )


def intersect_typed_value_parts(
    parser: AllOfValuesHost, parts: list[JsonSchemaObject], where: str | None, *, item_schemas: bool = False
) -> JsonSchemaObject:
    """Return the intersection of value parts whose row is the first typed part with every part's constraints.

    With ``item_schemas``, where several parts declare ``items``, the row's ``items`` is their conjunction
    (``conjoined_item_schemas``); else that of the first typed part.
    """
    row = _lightweight_types.merge_primitive_schemas(parser, parts).model_dump(exclude_unset=True, by_alias=True)
    if item_schemas and (items := conjoined_item_schemas(parser, parts)) is not None:
        row["items"] = items
    return intersect_all_of_value_parts(parser, parts, row, where)


def conjoined_item_schemas(parser: AllOfValuesHost, parts: Sequence[JsonSchemaObject]) -> dict[str, object] | None:
    """Return the schema of every item of value parts of which two or more declare ``items``, as a dump.

    It is their merge as allOf members (``all_of_member_row``), as for the properties several members declare
    (``conjoined_declarations``), where that merge implies each part's item schema (``_schema_implies``). None for
    fewer than two, an ``items`` that is no single schema, item schemas of which one is no scalar schema
    (``_unmergeable_item_schema``: ``SCALAR_ITEM_KEYWORDS``, which holds no ``$ref``), a merge that may admit a
    value one of them rejects, and a merge whose item the writer types by literals that leave out a constraint beside
    them (``literals_drop_constraints``: an ``enum`` of one part beside a ``maximum`` of another keeps every value of
    the enum). It stands at the first item schema. As no item schema writes a reference, the document each is read
    from does not change what it asserts.
    """
    items = [part.items for part in parts if part.items is not None]
    schemas = [item for item in items if isinstance(item, JsonSchemaObject)]
    if len(schemas) <= 1 or len(schemas) < len(items) or any(map(_unmergeable_item_schema, schemas)):
        return None
    dumps = [schema.model_dump(exclude_unset=True, by_alias=True) for schema in schemas]
    merged = reduce(
        partial(all_of_member_row, conjoin_patterns=all_of_pattern_conjunction(parser)), dumps[1:], dumps[0]
    )
    if not all(
        _schema_implies(merged, dump, same_document=True) for dump in dumps
    ) or _value_keywords.literals_drop_constraints(parser, parser.SCHEMA_OBJECT_TYPE.model_validate(merged)):
        return None
    return _located(merged, schemas[0].schema_location)


def _unmergeable_item_schema(schema: JsonSchemaObject) -> bool:
    """Return whether an item schema cannot be merged with the others as allOf members.

    It can be merged where it holds nothing but ``SCALAR_ITEM_KEYWORDS`` and a ``type`` of ``SCALAR_ITEM_TYPES``.
    """
    keywords = schema.model_dump(exclude_unset=True, by_alias=True).keys() - {JsonSchemaObject.__extra_key__}
    types = [schema.type] if isinstance(schema.type, str) else schema.type or []
    return not (keywords | schema.extras.keys()) <= SCALAR_ITEM_KEYWORDS or not SCALAR_ITEM_TYPES.issuperset(types)


def reference_value_parts(parser: AllOfValuesHost, ref: str) -> list[JsonSchemaObject] | None:
    """Return the value parts of the schema ``ref`` names, or None when it is no schema of one value."""
    parts: list[JsonSchemaObject] = []
    return (
        parts
        if collect_all_of_value_parts(
            parser,
            parser._schema_object({"allOf": [{"$ref": ref}]}),
            parts,
            resolve_refs=True,
        )
        else None
    )


def output_enforced_value_keywords(
    parser: AllOfValuesHost, schema: JsonSchemaObject
) -> tuple[frozenset[str], bool, dict[str, Any], dict[str, Any]]:
    """Return what a value schema enforces in this output: its constraints only where the output checks them.

    Types, null, formats, literals and item schemas count in every output (``_enforced_value_keywords``). The
    constraints beside an ``enum`` or ``const`` count in none: its literals are those that meet them.
    """
    types, null, constraints, written = parser._enforced_value_keywords(schema)
    checked = parser._output_model_context.checks_constraints and not (schema.enum or "const" in schema.extras)
    return types, null, constraints if checked else {}, written


def _same_enforced_keywords(
    left: tuple[frozenset[str], bool, Mapping[str, object], Mapping[str, object]],
    right: tuple[frozenset[str], bool, Mapping[str, object], Mapping[str, object]],
) -> bool:
    """Return whether two schemas enforce the same (``_enforced_value_keywords``), their literals by JSON kind.

    Python equality takes ``True`` for ``1`` and ``False`` for ``0``, which JSON equality (``json_values_equal``) does
    not, so a schema whose ``enum`` holds ``[1]`` enforces less than one whose ``enum`` holds ``[true, 1]``. Of two
    values Python equates, a bool and a number are the only ones JSON tells apart, which ``_same_bool_kinds`` compares:
    ``json_values_equal`` itself would take a value outside JSON, such as a date a YAML default holds, as equal to
    nothing, not even to itself.
    """
    return left == right and _same_bool_kinds(left[3], right[3])


def _same_bool_kinds(left: object, right: object) -> bool:
    """Return whether two values Python equates hold a bool in the same places."""
    if isinstance(left, dict) and isinstance(right, dict):
        return all(_same_bool_kinds(value, right[key]) for key, value in left.items())
    if isinstance(left, list) and isinstance(right, list):
        return all(map(_same_bool_kinds, left, right))
    return isinstance(left, bool) is isinstance(right, bool)


def layers_on_reference(parser: AllOfValuesHost, target: JsonSchemaObject, keys: Collection[str]) -> bool:
    """Return whether the output writes constraints ``keys`` beside a reference to the value schema ``target``.

    Only an alias takes them, and an output that rejects a constraint the alias sets as well (msgspec ``Meta``)
    takes only the others; nor where they would check the decoded value of base64 text (``checks_decoded_text``).
    """
    return (
        parser.data_model_root_type.IS_ALIAS
        and (
            parser._output_model_context.layers_repeated_constraints
            or not any(
                getattr(target, keyword) is not None for keyword in target.__constraint_field_order__ if keyword in keys
            )
        )
        and not checks_decoded_text(parser, target, keys)
    )


_TEXT_KEYWORDS: Final = frozenset({"minLength", "maxLength", "pattern"})
"""The keywords JSON Schema checks on the text of a string, base64 text included."""


def checks_decoded_text(parser: AllOfValuesHost, target: JsonSchemaObject, keys: Collection[str]) -> bool:
    """Return whether keywords ``keys`` beside a reference to ``target`` would check its decoded value, not its text.

    They would for a length or ``pattern`` beside base64 text (a string whose format the output types as
    ``Types.byte``) where a field form checks such keywords on the text in front of the decoding (field constraints
    with ``encodes_constrained_base64``): a reference to it decodes first. False under row
    ``legacy-all-of-base64-reference-layered``, which writes them beside the reference.
    """
    return (
        not _keeps(parser, "legacy-all-of-base64-reference-layered")
        and parser.field_constraints
        and parser.data_type_manager.encodes_constrained_base64
        and not _TEXT_KEYWORDS.isdisjoint(keys)
        and target.type == "string"
        and target.format is not None
        and parser._get_schema_type(target, "string", target.format) == Types.byte
    )


def _site_intersection(
    parser: AllOfValuesHost, obj: JsonSchemaObject, parts: list[JsonSchemaObject]
) -> JsonSchemaObject:
    """Return the intersection of the value parts of an allOf site, warned about at the site, its enum narrowed.

    The enum is narrowed to the const of each part without one (``_enum_narrowed_by_part_consts``).
    """
    return _enum_narrowed_by_part_consts(
        intersect_typed_value_parts(parser, parts, named_location(obj.schema_location, "allOf")),
        parts,
        const_support=parser._features_at(obj).const_support,
    )


def reference_site_value(
    parser: AllOfValuesHost, site: ValueSite, *, layered: bool
) -> tuple[list[JsonSchemaObject], dict[str, Any]] | None:
    """Return the parts and the value of an allOf site whose earlier form leaves out what its parts enforce.

    That form is the type of the site's first ``$ref`` member; with ``layered`` it writes the site's own
    constraints beside it, as an output with field constraints does where the site is a model. It fails when the
    reference is a model class or the output rejects a constraint the referenced alias sets as well, unless
    ``--collapse-root-models`` inlines the site into its holders, which merge the constraints; else it enforces the
    target's constraints with the written ones over those of the same keyword. Where it does not fail, the site
    keeps it (None), under ``--use-site-models-for-constrained-refs`` only where it also enforces what the
    intersection of the parts enforces in this output (``_output_enforced_value_keywords``). None also for a site
    with a ``$ref`` member written with siblings, whose parts are no value schemas or are not intersected here
    (``_intersects_value_parts``), and for one whose parts have no value in common (warned about) where that form
    does not fail. The value is the reference alone when the intersection enforces nothing beyond the referenced
    schema, the reference with the intersection's other constraints layered on it where the output writes field
    constraints and takes them exactly, else the intersection; the site keeps its earlier form where the intersection
    would move a pattern that selects a regex engine of the model holding the field out of the referenced type
    (``drops_holder_engine_reference``).
    """
    obj = site.obj
    if (
        not (refs := _bare_ref_members(obj))
        or (parts := site.parts) is None
        or not intersects_value_parts(parser, parts)
        or (target_parts := site.target_parts) is None
    ):
        return None
    satisfiable = parser._satisfiable_all_of_value_parts(site) is not None
    written = parser._temporary_constraint_values(obj, parser.get_ref_data_type(refs[0])) if layered else {}
    target = intersect_typed_value_parts(parser, target_parts, None)
    intersection = _site_intersection(parser, obj, parts)
    target_dump = target.model_dump(exclude_unset=True, by_alias=True)
    decoded = checks_decoded_text(parser, target, _added_constraints(intersection, target_dump))
    fails = decoded or (
        bool(written) and not (parser.collapse_root_models or layers_on_reference(parser, target, written))
    )
    if not fails and (
        not satisfiable
        or not parser.config.use_site_models_for_constrained_refs
        or _same_enforced_keywords(
            output_enforced_value_keywords(
                parser, parser.SCHEMA_OBJECT_TYPE.model_validate({**target_dump, **written})
            ),
            output_enforced_value_keywords(parser, intersection),
        )
    ):
        return None
    enforced = parser._enforced_value_keywords(intersection)
    target_enforced = parser._enforced_value_keywords(target)
    if len(refs) == 1 and _same_enforced_keywords(enforced, target_enforced) and not decoded:
        return parts, {"$ref": refs[0]}
    value = intersection.model_dump(exclude_unset=True, by_alias=True)
    added = _added_constraints(intersection, target_dump)
    if (
        parser.field_constraints
        and len(refs) == 1
        and (enforced[0], enforced[1], enforced[3]) == (target_enforced[0], target_enforced[1], target_enforced[3])
        and _same_bool_kinds(enforced[3], target_enforced[3])
        and layers_on_reference(parser, target, added)
    ):
        return parts, {"allOf": [{"$ref": refs[0]}], **added}
    return None if drops_holder_engine_reference(parser, refs, value) else (parts, value)


def _added_constraints(intersection: JsonSchemaObject, target: Mapping[str, Any]) -> dict[str, Any]:
    """Return the constraint keywords of ``intersection`` whose value differs from that of the dump ``target``."""
    value = intersection.model_dump(exclude_unset=True, by_alias=True)
    return {
        keyword: value[keyword]
        for keyword in intersection.__constraint_field_order__
        if keyword in value and value[keyword] != target.get(keyword)
    }


def reference_site_constraints(parser: AllOfValuesHost, site: ValueSite) -> dict[str, Any]:
    """Return the constraint keywords an allOf site adds to the schema its first ``$ref`` member names, by keyword.

    They are those of the intersection of its parts (that schema, the siblings of its ``$ref``, the inline members
    and the site's own keywords) whose value differs from that schema's own; beside a map (an object of additional
    properties alone), the property counts, keyed as a map field writes them (``minItems``, ``maxItems``). Empty where
    the parts are no value schemas or are not intersected here (``intersects_value_parts``), where no value meets them
    all, where the intersection is a set of literals, whose constraints count in no output, and where the site adds
    nothing. The site has a ``$ref`` member: each caller passes only such a site.
    """
    members = [item for item in site.obj.allOf if isinstance(item, JsonSchemaObject)]
    ref = cast("str", next(member.ref for member in members if member.ref))
    if is_all_of_mapping_item(parser, target := parser._load_ref_schema_object(ref)):
        return _added_map_counts(parser, site.obj, members, target)
    if (
        (parts := site.parts) is None
        or not intersects_value_parts(parser, parts)
        or (target_parts := site.target_parts) is None
        or parser._satisfiable_all_of_value_parts(site) is None
    ):
        return {}
    intersection = intersect_typed_value_parts(parser, parts, None)
    if intersection.enum or "const" in intersection.extras:
        return {}
    target_value = intersect_typed_value_parts(parser, target_parts, None)
    return _added_constraints(intersection, target_value.model_dump(exclude_unset=True, by_alias=True))


def reference_root(obj: JsonSchemaObject, ref: str) -> JsonSchemaObject:
    """Return the allOf site ``obj`` of one ``$ref`` member, which adds no constraint, as a root of that reference.

    It is the form ``merge_all_of_root_schema`` writes for a site of a value target (``_reference_root``), which a
    class that holds only its base takes once that base is a root (``JsonSchemaParser._settle_python_type_roots``).
    """
    return _reference_root(obj, ref, {})


def _reference_root(obj: JsonSchemaObject, ref: str, constraints: dict[str, Any]) -> JsonSchemaObject:
    """Return the allOf site ``obj`` of one ``$ref`` member as a bare ``ref`` beside the site's own keywords.

    It keeps the ``constraints`` the site adds to that target (``reference_site_constraints``,
    ``_SITE_CONSTRAINTS_SCHEMA_KEY``).
    """
    root = obj.model_copy(update={"ref": ref, "allOf": []})
    if constraints:
        root.__dict__[_SITE_CONSTRAINTS_SCHEMA_KEY] = constraints
    return root


def _added_map_counts(
    parser: AllOfValuesHost, obj: JsonSchemaObject, members: Sequence[JsonSchemaObject], target: JsonSchemaObject
) -> dict[str, Any]:
    """Return the property counts an allOf site adds to the map its first ``$ref`` names, as ``minItems``/``maxItems``.

    The counts of the site's own keywords and of its members, each ``$ref`` merged with its siblings, are intersected
    with the map's own: the largest ``minProperties`` and the smallest ``maxProperties``.
    """
    sources = [obj, *(parser._merge_ref_with_schema(member) for member in members)]
    added: dict[str, Any] = {}
    for keyword, written, pick in (("minProperties", "minItems", max), ("maxProperties", "maxItems", min)):
        values = [value for source in sources if (value := getattr(source, keyword)) is not None]
        if values and (count := pick(values)) != getattr(target, keyword):
            added[written] = count
    return added


def all_of_reference_value_schema(parser: AllOfValuesHost, site: ValueSite) -> JsonSchemaObject | None:
    """Return the value schema of an allOf site whose earlier form writes its own constraints beside a reference.

    That form is the type of the first ``$ref`` member with the site's own constraints. Under
    ``--use-site-models-for-constrained-refs`` a site of bare ``$ref`` members keeps it where it enforces what the
    site's parts enforce together and does not fail (``_reference_site_value``). Any other site keeps it wherever
    the output takes the constraints beside the reference, else it takes the reference alone where the intersection
    of its parts enforces nothing beyond it, and else that intersection. None for every other site, which keeps its
    earlier form: a site without own constraints the referenced type takes, members that are no value schemas and
    nested combinators. Under ``legacy-all-of-site-form`` a site leaves its earlier form only where that form
    fails, so it keeps it under ``--collapse-root-models``, whose holders merge the constraints.
    """
    obj = site.obj
    members = [item for item in obj.allOf if isinstance(item, JsonSchemaObject)]
    refs = [member.ref for member in members if member.ref]
    if not refs or not (constraints := parser._temporary_constraint_values(obj, parser.get_ref_data_type(refs[0]))):
        return None
    if parser.config.use_site_models_for_constrained_refs and _bare_ref_members(obj):
        value = reference_site_value(parser, site, layered=True)
        return None if value is None else _derived_site(parser.SCHEMA_OBJECT_TYPE.model_validate(value[1]), refs)
    if (
        (parser.collapse_root_models and _keeps(parser, "legacy-all-of-site-form"))
        or any(member.allOf or member.anyOf or member.oneOf for member in members)
        or (target_parts := site.target_parts) is None
        or (parts := site.parts) is None
    ):
        return None
    target = intersect_typed_value_parts(parser, target_parts, None)
    if layers_on_reference(parser, target, constraints):
        return None
    intersection = intersect_typed_value_parts(parser, parts, named_location(obj.schema_location, "allOf"))
    if len(refs) == 1 and _same_enforced_keywords(
        parser._enforced_value_keywords(intersection), parser._enforced_value_keywords(target)
    ):
        return parser._schema_object({"$ref": refs[0]})
    return intersection


def allof_lightweight_items(parser: AllOfValuesHost, schema: JsonSchemaObject) -> Sequence[JsonSchemaObject | bool]:
    """Return the members ``_build_allof_type`` builds a type from: own keywords first, then allOf."""
    allof_items: Sequence[JsonSchemaObject | bool] = schema.allOf or []
    if schema_has_own_value_keywords(parser, schema):
        return [without_allof_keywords(parser, schema), *allof_items]
    return allof_items


def raise_unsatisfiable_schema(
    parser: AllOfValuesHost,  # noqa: ARG001
    obj: JsonSchemaObject,
    path: list[str],
    keyword: str,
) -> None:
    """Reject the schema ``obj``, whose ``keyword`` branches leave no value it accepts."""
    raise SchemaParseError(
        message=f"{keyword} contains a boolean false schema that makes the schema unsatisfiable",
        path=_named_path(obj.schema_location, path),
    )


def schema_signature(parser: AllOfValuesHost, prop_schema: JsonSchemaObject | bool) -> str | bool:  # noqa: ARG001, FBT001
    """Normalize property schema for comparison across allOf items."""
    if isinstance(prop_schema, bool):
        return prop_schema
    return json.dumps(prop_schema.model_dump(exclude_unset=True, by_alias=True), sort_keys=True, default=repr)


def is_root_model_schema(parser: AllOfValuesHost, obj: JsonSchemaObject) -> bool:
    """Check if schema represents a root model (primitive type with constraints).

    Based on parse_raw_obj() else branch conditions. Returns True when
    the schema would be processed by parse_root_type().
    """
    return not (
        obj.is_array
        or obj.allOf
        or obj.oneOf
        or obj.anyOf
        or obj.properties
        or _declares_key_keywords(obj)
        or obj.type == "object"
    ) and not parser._reads_enum(obj)


def handle_allof_root_model_with_constraints(  # noqa: PLR0911, PLR0912, PLR0915
    parser: AllOfValuesHost,
    name: str,
    site: ValueSite,
    path: list[str],
    members: Sequence[JsonSchemaObject | bool],
) -> DataType | None:
    """Handle allOf that combines a root model $ref with additional constraints.

    This handler is for generating a root model from a root model reference.
    Object inheritance (with properties) is handled by existing _parse_all_of_item() path.
    Only applies to named schema definitions, not inline properties. The merged root is the intersection of the
    site's parts (``_merged_root_intersection``) unless row ``legacy-all-of-root-first-typed-member`` is kept, and is
    parsed as the same schema written without allOf (``_parse_merged_value_root``).
    ``members`` are the members of the allOf as the caller reads them: as ``all_of_members`` reads them under
    --read-allof-parents-as-their-models, so an alias member names the schema the alias names where alias members are
    followed; as written without it (row ``legacy-root-site-members-as-written``), where an alias of an object model
    and a member that adds a type or required names are read as a root model of the type.
    """
    obj = site.obj
    if any(_is_special_path(path_element) for path_element in path):
        return None

    ref_items = [item for item in members if isinstance(item, JsonSchemaObject) and item.ref]

    if len(ref_items) != 1:
        return None

    ref_item = ref_items[0]
    if _merges_ref_siblings(ref_item):
        ref_schema = parser._merge_ref_with_schema(ref_item)
    else:
        ref_schema = parser._load_ref_schema_object(cast("str", ref_item.ref))

    if not is_root_model_schema(parser, ref_schema):
        return None

    constraint_items: list[JsonSchemaObject] = []
    for item in members:
        if not isinstance(item, JsonSchemaObject):  # pragma: no cover - not proven unreachable
            continue
        if item.ref:
            continue
        if item.properties or item.items:
            return None
        if item.has_constraint or item.type or item.format:
            constraint_items.append(item)

    if not constraint_items:
        return None

    site_types: tuple[str, ...] | None = None
    if ref_schema.type and (typed := [item.type for item in constraint_items if item.type]):
        ref_types = declared_types(ref_schema.type)
        if any(_numeric_type_domain(type_) is None for type_ in (ref_schema.type, *typed)):
            applying = [*typed, *([obj.type] if obj.type else [])]
            site_types = reduce(common_types, map(declared_types, applying), ref_types)
            if not site_types:
                return None
            if site_types == ref_types:
                site_types = None

    all_items = [ref_schema, *constraint_items]
    merged_schema = parser._merge_primitive_schemas_for_allof(all_items)
    if merged_schema is None:
        return None
    if (intersection := _merged_root_intersection(parser, site)) is not None:
        merged_schema = intersection
    elif site_types:
        merged_schema = parser._schema_object({
            **merged_schema.model_dump(exclude_unset=True, by_alias=True),
            "type": site_types[0] if len(site_types) == 1 else list(site_types),
        })

    has_literals = (
        parser.generate_schema_validators
        and parser._root_validates_literals
        and ("enum" in obj.model_fields_set or "const" in obj.extras)
    )
    if obj.has_constraint or obj.description or obj.format or has_literals or parser.field_constraints:
        merged_dict = merged_schema.model_dump(exclude_unset=True, by_alias=True)
        if obj.has_constraint:
            parser._merge_schema_constraints(merged_dict, [obj], intersect=True)
        if obj.format and not merged_schema.format:
            merged_dict["format"] = obj.format
        if has_literals:
            parser._merge_all_of_root_validation_keywords(merged_dict, [*all_items, obj])
        if obj.description:
            merged_dict["description"] = obj.description
        if isinstance(schema_type := merged_schema.type, list) and not merged_schema.has_multiple_types:
            schema_type = next(iter(non_null_types(schema_type)), None)
        if isinstance(schema_type, str):
            constraint_types = frozenset({schema_type})
            if (
                (format_ := merged_dict.get("format"))
                and (
                    format_ in parser._data_formats.get(schema_type, {})
                    or (schema_type, format_) in parser.type_mappings
                )
                and (
                    kinds := all_of_root_keyword_kinds(
                        schema_type,
                        (mapped := parser._get_schema_type(merged_schema, schema_type, format_)).name,
                        text=parser.data_type_manager.writes_format_as_text(mapped),
                    )
                )
                is not None
            ):
                constraint_types = kinds
            merged_dict = parser._drop_incompatible_inherited_constraints(merged_dict, constraint_types)
        merged_schema = parser._schema_object(merged_dict)

    merged_schema = merged_schema.with_schema_location(obj.schema_location)
    if has_literals or (obj.format and merged_schema.has_constraint):
        with parser._temporarily_enable_field_constraints():
            if has_literals:
                return parser._parse_all_of_root_value(name, merged_schema, path)
            return _parse_merged_value_root(parser, name, merged_schema, path)
    return _parse_merged_value_root(parser, name, merged_schema, path)


def _merged_root_intersection(parser: AllOfValuesHost, site: ValueSite) -> JsonSchemaObject | None:
    """Return the intersection of the parts of a named allOf of a ``$ref`` and value members, None for its row.

    None under row ``legacy-all-of-root-first-typed-member``, under ``--allof-merge-mode none``, which intersects no
    constraint, and where the parts are no value schemas, are not intersected here (``intersects_value_parts``) or
    have no value in common (warned about, ``_satisfiable_all_of_value_parts``).
    """
    if (
        _keeps(parser, "legacy-all-of-root-first-typed-member")
        or not intersects_all_of_constraints(parser.allof_merge_mode.value)
        or (parts := site.parts) is None
        or not intersects_value_parts(parser, parts)
        or parser._satisfiable_all_of_value_parts(site) is None
    ):
        return None
    return _site_intersection(parser, site.obj, parts)


def _parse_merged_value_root(parser: AllOfValuesHost, name: str, merged: JsonSchemaObject, path: list[str]) -> DataType:
    """Parse the root a named allOf of a ``$ref`` and value members merges into as that schema without allOf.

    An enum written as a class is that enum class (``_parse_all_of_merged_root``); any other root, never an array
    here, is its root type. Row ``legacy-all-of-enum-root-self-alias`` keeps the root type, which names an enum root
    itself, where no output reads its annotations (``alias_loop_failure``): later passes type it ``Any``.
    """
    if _keeps(parser, "legacy-all-of-enum-root-self-alias") and alias_loop_failure(parser.data_model_type) is None:
        return parser.parse_root_type(name, merged, path)
    return parser._parse_all_of_merged_root(name, merged, path)


def all_of_pattern_conjunction(parser: AllOfValuesHost) -> Callable[[Sequence[str]], str] | None:
    """Return how ``all_of_member_row`` conjoins two patterns, or None under ``legacy-lookahead-patterns``."""
    return None if _keeps(parser, "legacy-lookahead-patterns") else partial(parser._conjoined_pattern, where="allOf")


_UNNAMED_PROPERTY_APPLICATORS: Final = frozenset(schema_positions("in-place")) - {"allOf", "anyOf", "oneOf", "not"}
"""The in-place applicators kept in a schema object's extras that may evaluate properties no ``properties`` names."""


def _closes_properties(source: JsonSchemaObject) -> bool:
    """Return whether ``source`` admits no property but its own: additionalProperties false and no patternProperties."""
    return source.additionalProperties is False and not source.patternProperties


def _evaluates_unnamed_properties(source: JsonSchemaObject) -> bool:
    """Return whether ``source`` may evaluate a property no ``properties`` of the object names.

    patternProperties, an additionalProperties or unevaluatedProperties but false, an anyOf, a oneOf, a dynamic
    reference or another in-place applicator (``if``, ``dependentSchemas``) may.
    """
    return bool(
        source.patternProperties
        or (source.additionalProperties is not None and source.additionalProperties is not False)
        or (source.unevaluatedProperties is not None and source.unevaluatedProperties is not False)
        or source.anyOf
        or source.oneOf
        or source.dynamicRef
        or source.recursiveRef
        or not _UNNAMED_PROPERTY_APPLICATORS.isdisjoint(source.extras)
    )


def _closes_unevaluated_properties(parser: AllOfValuesHost, member: JsonSchemaObject) -> bool:
    """Return whether ``member`` admits no property but those it evaluates, which are the fields of its object.

    It says so with unevaluatedProperties false and no additionalProperties, beside a ``$ref`` only where the keywords
    beside it apply, and the schemas it evaluates, the one its ``$ref`` names among them, evaluate no property that no
    ``properties`` names (``_evaluates_unnamed_properties``). The allOf ``$ref`` members it evaluates are read as the
    schema validators read them; without ``--read-ref-siblings-in-closed-allof-members`` (row
    ``legacy-closing-ref-siblings-with-applicators``) the keywords beside such a ``$ref`` are read only where the member
    has an applicator, ``if`` or a map keyword.
    """
    if member.unevaluatedProperties is not False or member.additionalProperties is not None:
        return False
    held = parser.SCHEMA_OBJECT_TYPE.model_construct(allOf=[member])
    sibling_yield = "ref-less-copy" if parser.config.read_ref_siblings_in_closed_allof_members else "applicator-copy"
    return next(
        islice(parser._iter_schema_validation_sources(held, include_references=False), 1, None),
        None,
    ) is not None and not any(
        _evaluates_unnamed_properties(source)
        for source in parser._iter_schema_validation_sources(held, sibling_yield=sibling_yield)
    )


def inline_sources_close(parser: AllOfValuesHost, schemas: Iterable[JsonSchemaObject]) -> bool:
    """Return whether a schema of ``schemas`` or one of their inline allOf members closes the object they combine.

    A member closes it with additionalProperties false and no patternProperties, or with unevaluatedProperties false
    where it evaluates no property but those its ``properties`` and the schemas it applies name
    (``_closes_unevaluated_properties``).
    """
    schemas = tuple(schemas)
    inline_sources = tuple(
        source
        for schema in schemas
        for source in parser._iter_schema_validation_sources(schema, include_references=False)
    )
    return any(_closes_properties(source) for source in inline_sources) or any(
        _closes_unevaluated_properties(parser, member)
        for member in chain(
            schemas,
            (item for source in inline_sources for item in source.allOf if isinstance(item, JsonSchemaObject)),
        )
    )


def conjoined_declarations(
    parser: AllOfValuesHost, name: str, declarations: list[JsonSchemaObject]
) -> JsonSchemaObject:
    """Return the schema of a property several allOf members declare: the intersection of their declarations.

    The row is their merge as allOf members (``all_of_member_row``), and every keyword the intersection reads keeps
    the value all the declarations admit, also under ``legacy-merge-row``, with a warning for keywords without a
    common value. Siblings of a ``$ref`` it keeps are parts of it in every dialect (``_CONJUNCTION_PARTS_KEY``). It
    stands at the first declaration.
    """
    dumps = [declared.model_dump(exclude_unset=True, by_alias=True) for declared in declarations]
    location = declarations[0].schema_location
    intersection = _intersect_parts(
        parser,
        dumps,
        reduce(all_of_member_row, dumps[1:], dumps[0]),
        where=named_location(location, f"property {stable_repr(name)}"),
        parts=("the allOf members that declare it",),
        own_last=False,
    )
    merged = parser._schema_object(intersection.keywords).with_schema_location(location)
    _schema_refs.mark_reported_value_conflict(parser, merged, intersection.unsatisfiable)
    _schema_refs.mark_conjunction_parts(merged)
    return merged


def _with_own_members(
    parser: AllOfValuesHost, items: Sequence[JsonSchemaObject], seen: set[str]
) -> Iterator[JsonSchemaObject]:
    """Yield each of the merged allOf members ``items``, each followed by the allOf members it holds, in that order.

    A ``$ref`` member is the schema it names, read once (``seen`` holds the references read). A held member with an
    ``anyOf`` or ``oneOf`` is left out, as the merge row leaves out the allOf a member holds: the conjunction of
    unions is read where an allOf meets them. The allOf of a member with ``additionalProperties: false`` adds none of
    its properties, which that member forbids unless it names them.
    """
    for item in items:
        yield item
        if _closes_properties(item):
            continue
        held: list[JsonSchemaObject] = []
        for member in item.allOf:
            if not isinstance(member, JsonSchemaObject):
                continue
            if ref := member.ref:
                if (key := _schema_refs.ref_path(parser, ref)) in seen:
                    continue
                seen.add(key)
            schema = parser._load_ref_schema_object(ref) if ref else member
            if not (schema.anyOf or schema.oneOf):
                held.append(schema)
        yield from _with_own_members(parser, held, seen)


def _with_conjoined_properties(
    parser: AllOfValuesHost, merged: JsonSchemaObject, sources: Sequence[JsonSchemaObject]
) -> JsonSchemaObject:
    """Return the merge of allOf members with each property that several of ``sources`` declare as their conjunction.

    Two or more schema declarations are ``conjoined_declarations``; a ``true`` declaration adds nothing and a
    ``false`` one admits nothing. The merge is taken only where some property is declared twice.
    """
    declarations: dict[str, list[JsonSchemaObject | bool]] = {}
    for source in sources:
        for name, declared in (source.properties or {}).items():
            declarations.setdefault(name, []).append(declared)
    conjoined: dict[str, JsonSchemaObject | bool] = {}
    for name, declared in declarations.items():
        if not declared[1:]:
            continue
        schemas = [value for value in declared if isinstance(value, JsonSchemaObject)]
        if any(value is False for value in declared):
            conjoined[name] = False
        elif len(schemas) > 1:
            conjoined[name] = conjoined_declarations(parser, name, schemas)
        else:
            conjoined[name] = schemas[0] if schemas else True
    return merged.model_copy(update={"properties": {**(merged.properties or {}), **conjoined}})


def merge_all_of_object(parser: AllOfValuesHost, obj: JsonSchemaObject) -> JsonSchemaObject | None:
    """Merge allOf items when they share object properties to avoid duplicate models.

    Skip merging when there is exactly one $ref (inheritance with property overrides).
    Continue merging when multiple $refs have conflicting property definitions to avoid MRO issues.
    Child property overrides (obj.properties) are not considered conflicts.
    """
    if parser.allof_class_hierarchy == AllOfClassHierarchy.Always:
        # Skip merging when always inherit from the base classes
        return None

    ref_count = sum(1 for item in obj.allOf if isinstance(item, JsonSchemaObject) and item.ref)
    if ref_count == 1:
        return None

    resolved_items: list[JsonSchemaObject] = []
    property_signatures: dict[str, set[str | bool]] = {}
    for item in obj.allOf:
        if not isinstance(item, JsonSchemaObject):
            continue
        resolved_item = parser._load_ref_schema_object(item.ref) if item.ref else item
        if resolved_item.is_boolean_schema_false:
            raise_unsatisfiable_schema(parser, obj, [], "allOf")
        resolved_items.append(resolved_item)
        if resolved_item.properties:
            for prop_name, prop_schema in resolved_item.properties.items():
                property_signatures.setdefault(prop_name, set()).add(schema_signature(parser, prop_schema))

    if not any(len(signatures) > 1 for signatures in property_signatures.values()):
        return None

    merged_schema: dict[str, Any] = obj.model_dump(exclude={"allOf"}, exclude_unset=True, by_alias=True)
    intersects = parser.allof_merge_mode != AllOfMergeMode.NoMerge and (
        not _keeps(parser, "legacy-all-of-object-merge-row")
    )
    merge_schema = (
        concatenating_row
        if parser.allof_merge_mode == AllOfMergeMode.NoMerge
        else partial(all_of_member_row, conjoin_patterns=all_of_pattern_conjunction(parser))
    )
    members = (
        list(
            _with_own_members(
                parser,
                resolved_items,
                {
                    _schema_refs.ref_path(parser, item.ref)
                    for item in obj.allOf
                    if isinstance(item, JsonSchemaObject) and item.ref
                },
            )
        )
        if intersects
        else resolved_items
    )
    for member in members:
        merged_schema = merge_schema(merged_schema, member.model_dump(exclude_unset=True, by_alias=True))
    if inline_sources_close(parser, (obj, *resolved_items)):
        merged_schema["additionalProperties"] = False

    if "required" in merged_schema and isinstance(merged_schema["required"], list):
        merged_schema["required"] = list(dict.fromkeys(merged_schema["required"]))

    merged_schema.pop("allOf", None)
    merged = parser._schema_object(merged_schema)
    return _with_conjoined_properties(parser, merged, (obj, *members)) if intersects else merged


def merge_all_of_root_value_nodes(
    parser: AllOfValuesHost, nodes: list[JsonSchemaObject | bool]
) -> dict[str, Any] | bool:
    """Intersect schema nodes without dropping constraints on nested properties."""
    first = nodes[0]
    if len(nodes) == 1:
        return _schema_dump(first)
    if False in nodes:
        return False
    references = tuple(
        _schema_refs.key_node(parser, _schema_refs.ref_path(parser, node.ref))
        for node in nodes
        if isinstance(node, JsonSchemaObject) and node.ref
    )
    if not references:
        return merge_all_of_root_value_children(parser, nodes)
    if parser._all_of_root_value_ref_stack is None:
        parser._all_of_root_value_ref_stack = set()
    if references in parser._all_of_root_value_ref_stack:
        return {"allOf": [_schema_dump(node) for node in nodes]}
    parser._all_of_root_value_ref_stack.add(references)
    try:
        return merge_all_of_root_value_children(parser, nodes)
    finally:
        parser._all_of_root_value_ref_stack.remove(references)


def merge_all_of_root_value_children(  # noqa: PLR0912
    parser: AllOfValuesHost, nodes: list[JsonSchemaObject | bool]
) -> dict[str, Any] | bool:
    """Merge acyclic nodes while leaving recursive references for normal reference resolution.

    The merged node stands for the last node, whose keywords win.
    """
    children: list[JsonSchemaObject] = []
    for child in nodes:
        if not isinstance(child, JsonSchemaObject):
            continue
        child_schema = child
        if child.ref:
            resolved = parser._load_ref_schema_object(child.ref).model_dump(exclude_unset=True, by_alias=True)
            children.append(parser._schema_object(resolved))
            child_schema = child.model_copy(update={"ref": None})
        children.append(child_schema)
    merged: dict[str, Any] = {}
    for child in children:
        merged.update(child.model_dump(exclude={"ref"}, exclude_unset=True, by_alias=True))
    if typed := [declared_types(child.type) for child in children if child.type]:
        if not (allowed_types := reduce(common_types, typed, typed[0])):
            return False
        merged["type"] = allowed_types[0] if len(allowed_types) == 1 else sorted(allowed_types)
    parser._merge_schema_constraints(
        merged, children, intersect=intersects_all_of_constraints(parser.allof_merge_mode.value)
    )
    parser._merge_all_of_root_validation_keywords(merged, children)
    for keyword in ("properties", "patternProperties"):
        properties: dict[str, list[JsonSchemaObject | bool]] = {}
        for source in children:
            for name, node in (getattr(source, keyword) or {}).items():
                properties.setdefault(name, []).append(node)
        if properties:
            if keyword == "properties":
                forbidden = set()
                for source in children:
                    if _closes_properties(source):
                        forbidden.update(name for name in properties if name not in (source.properties or {}))
                if forbidden:
                    if any(name in source.required for name in forbidden for source in children):
                        return False
                    for name in forbidden:
                        properties.pop(name)
            merged[keyword] = {name: merge_all_of_root_value_nodes(parser, nodes) for name, nodes in properties.items()}
    if required := list(dict.fromkeys(name for source in children for name in source.required)):
        merged["required"] = required
    return _located(merged, children[-1].schema_location if children else None)


def is_all_of_mapping_item(parser: AllOfValuesHost, schema: JsonSchemaObject) -> bool:
    """Return whether an allOf item is an object map, which a mapping-shaped allOf merges into one root map."""
    return not (
        schema.properties
        or _declares_key_keywords(schema)
        or not _is_object_only_type(
            _non_null_types(schema.type) if parser._null_mode.type_excludes_member_null else schema.type
        )
        or not isinstance(schema.additionalProperties, JsonSchemaObject)
    )


_MAP_KEYWORDS: Final = frozenset({"type", "minProperties", "maxProperties", "propertyNames"})
"""The keywords of an allOf member that adds only property counts or key names to a map member beside it."""
_COUNT_KEYWORDS: Final = ("minProperties", "maxProperties")


def _merges_map_keywords(parser: AllOfValuesHost) -> bool:
    """Return whether the map merge of an allOf takes the members that add counts or key names, and their counts.

    Not under row ``legacy-all-of-map-counts-dropped``, nor under ``--allof-merge-mode none``, which intersects no
    constraint: its merge row is the site's own keywords, so such a member would drop the map it adds to.
    """
    return not _keeps(parser, "legacy-all-of-map-counts-dropped") and intersects_all_of_constraints(
        parser.allof_merge_mode.value
    )


def adds_map_keywords(parser: AllOfValuesHost, schema: JsonSchemaObject) -> bool:
    """Return whether an allOf member adds only property counts or ``propertyNames`` to the map members beside it.

    Its other keywords are metadata (``__metadata_only_fields__``, extras that affect no schema), and its ``type``, if
    any, admits objects only. False where the map merge takes no such member (``_merges_map_keywords``), where the
    allOf keeps its released form.
    """
    return (
        _merges_map_keywords(parser)
        and not schema.ref
        and not (schema.model_fields_set - schema.__metadata_only_fields__ - _MAP_KEYWORDS - {"extras"})
        and not any(key in schema.__schema_affecting_extras__ for key in schema.extras)
        and (schema.minProperties is not None or schema.maxProperties is not None or schema.propertyNames is not None)
        and (schema.type is None or _is_object_only_type(schema.type))
    )


def _is_map_member(parser: AllOfValuesHost, schema: JsonSchemaObject) -> bool:
    """Return whether an allOf member is a map that the map members beside it merge with (``is_all_of_mapping_item``).

    Beside members that add counts or key names (``adds_map_keywords``), also a map whose keys a ``propertyNames`` or
    ``patternProperties`` constrains, where the map merge takes them (``_merges_map_keywords``).
    """
    return is_all_of_mapping_item(parser, schema) or (
        _merges_map_keywords(parser)
        and not schema.properties
        and _declares_key_keywords(schema)
        and _is_object_only_type(schema.type)
    )


def _map_counts(parser: AllOfValuesHost, schemas: Sequence[JsonSchemaObject]) -> dict[str, object]:
    """Return the property counts that the map members of an allOf and its own keywords admit together.

    Each count is the tightest of theirs, as the allOf merges intersect a constraint (``_intersect_constraint``).
    """
    counts: dict[str, object] = {}
    for schema in schemas:
        for keyword, value in _constraint_values(schema, _COUNT_KEYWORDS).items():
            counts[keyword] = (
                value if keyword not in counts else _intersect_constraint(parser, keyword, counts[keyword], value)
            )
    return counts


def merge_all_of_root_schema(parser: AllOfValuesHost, site: ValueSite) -> JsonSchemaObject | None:  # noqa: PLR0912
    """Unwrap one value schema or merge mapping-shaped allOf items into a root schema."""
    obj = site.obj
    if obj.properties or _declares_key_keywords(obj):
        return None

    supports_literal_validation = parser._root_validates_literals
    single_value = len(obj.allOf) == 1 and not schema_requires_model_type(parser, obj)
    mapping_schemas: list[JsonSchemaObject] = []
    maps = 0
    sibling_types: list[str | list[str]] = []
    for item in obj.allOf:
        match item:
            case JsonSchemaObject() as schema:
                if ref := schema.ref:
                    schema = parser._load_ref_schema_object(ref)
                    if item.type and parser._ref_siblings_apply_to(item, legacy="first-read"):
                        sibling_types.append(item.type)
            case _:
                return None
        narrows_literals = bool(
            ref
            and single_value
            and not supports_literal_validation
            and schema.enum
            and ref_member_narrows_literals(parser, item, schema.enum, obj)
        )
        materialize_siblings = bool(
            ref
            and len(item.model_fields_set) > 1
            and parser._ref_siblings_apply_to(item, legacy="first-read")
            and (
                item.has_ref_with_schema_keywords
                if supports_literal_validation
                else item.has_constraint or narrows_literals
            )
        )
        scalar_or_array = (
            schema.type
            and schema.type != "object"
            and not (schema.enum and not (materialize_siblings and (supports_literal_validation or narrows_literals)))
        )
        if (
            single_value
            and scalar_or_array
            and not (schema.allOf or schema.anyOf or schema.oneOf)
            and not schema_requires_model_type(parser, schema)
        ):
            merged_root: JsonSchemaObject | None = None
            if materialize_siblings:
                merged = schema.model_dump(exclude_unset=True, by_alias=True)
                referenced_schema = parser._schema_object(merged)
                merged.update(item.model_dump(exclude={"ref"}, exclude_unset=True, by_alias=True))
                merged.update(obj.model_dump(exclude={"allOf"}, exclude_unset=True, by_alias=True))
                parser._merge_schema_constraints(
                    merged, [schema, item, obj], intersect=intersects_all_of_constraints(parser.allof_merge_mode.value)
                )
                if supports_literal_validation or narrows_literals:
                    parser._merge_all_of_root_validation_keywords(merged, [referenced_schema, item, obj])
                merged_root = parser._schema_object(merged)
            if not merged_root and ref:
                merged_root = reference_site_schema(parser, site, layered=parser.field_constraints)
            return merged_root or (
                _reference_root(obj, ref, reference_site_constraints(parser, site))
                if ref
                else parser._schema_object({
                    **schema.model_dump(exclude_unset=True, by_alias=True),
                    **obj.model_dump(exclude={"allOf"}, exclude_unset=True, by_alias=True),
                })
            )
        if _is_map_member(parser, schema):
            maps += 1
        elif ref or not adds_map_keywords(parser, schema):
            return None
        mapping_schemas.append(schema)
    if not maps:
        return None

    merged: dict[str, Any] = {}
    for schema in mapping_schemas:
        merged = parser._inherited_override_row(merged, schema.model_dump(exclude_unset=True, by_alias=True))
    merged = parser._inherited_override_row(
        merged, obj.model_dump(exclude={"allOf"}, exclude_unset=True, by_alias=True)
    )
    if _merges_map_keywords(parser):
        merged.update(_map_counts(parser, [*mapping_schemas, obj]))
    typed = [
        null_sources(type_)
        for type_ in (*sibling_types, *(schema.type for schema in (*mapping_schemas, obj) if schema.type))
    ]
    if parser._null_mode.type_excludes_member_null and any(part.type_lists_null for part in typed):
        merged["type"] = (
            ["object", "null"] if parser._null_facts(obj, "all-of-map", parts=typed).admits_null else "object"
        )
    elif merged.get("type") == ["object"]:
        merged["type"] = "object"
    else:
        merged.setdefault("type", "object")
    return parser._schema_object(merged)


def merge_all_of_value_schema(
    parser: AllOfValuesHost, obj: JsonSchemaObject, path: list[str], base_classes: list[Reference]
) -> JsonSchemaObject | None:
    """Rewrite a named allOf whose members describe one scalar value as the schema it is without allOf."""
    if (
        any(_is_special_path(element) for element in path)
        or any(
            not (target := parser._load_inherited_schema_object(base.path)).ref
            and schema_requires_model_type(parser, target)
            for base in base_classes
        )
        or (base_classes and parser._get_inherited_property_map(base_classes))
    ):
        return None
    own_schemas: list[JsonSchemaObject] = []
    schemas: list[JsonSchemaObject] = []
    pending = [(obj, False)]
    while pending:
        schema, referenced = pending.pop()
        if schema.ref:
            if not referenced:
                own_schemas.append(schema)
            schema, referenced = parser._merge_ref_with_schema(schema), True
        if schema.allOf:
            pending.append((schema.model_copy(update={"allOf": []}), referenced))
            pending.extend(
                (
                    item if isinstance(item, JsonSchemaObject) else parser._validate_schema_object(item, path),
                    referenced,
                )
                for item in reversed(schema.allOf)
            )
            continue
        if (
            schema_requires_model_type(parser, schema)
            or any((schema.is_boolean_schema_false, schema.is_array, schema.anyOf, schema.oneOf))
            or (referenced and parser._schema_literal_values(schema) is not None)
        ):
            return None
        schemas.append(schema)
        if not referenced:
            own_schemas.append(schema)
    if (
        sum("pattern" in schema.model_fields_set for schema in schemas) > 1
        or (not any(schema.type for schema in schemas) and any(schema.has_constraint for schema in schemas))
        or (merged := parser._merge_value_schemas(schemas)) is None
    ):
        return None
    if (
        sum(bool(schema.ref) for schema in own_schemas) == 1
        and (reference := parser._merge_value_schemas(own_schemas))
        and not _merges_ref_siblings(reference)
    ):
        return reference
    return merged


@final
class ValueSite:
    """The value parts of the allOf site ``obj`` as one parse of the site reads them, each field at its first read.

    The parse of a site builds the record and hands it to every reader of its parts (the gates of this module and
    ``JsonSchemaParser._satisfiable_all_of_value_parts``), which read its fields in their own orders: a field is
    computed where a reader first asks for it, with the warnings and loads of its ``$ref`` merges, and the record is
    dropped with the call. ``parts`` are those of a site whose members each describe one value, references resolved
    (``collect_all_of_value_parts``), else None; ``target_parts`` the parts of the schema the first ``$ref`` member
    names (``reference_value_parts``); ``unsatisfiable`` the keywords of ``parts`` that no value meets in common.
    """

    def __init__(self, parser: AllOfValuesHost, obj: JsonSchemaObject) -> None:
        self.parser = parser
        self.obj = obj

    @cached_property
    def parts(self) -> list[JsonSchemaObject] | None:
        parts: list[JsonSchemaObject] = []
        if (
            schema_requires_model_type(self.parser, self.obj)
            or allof_requires_model_type(self.parser, self.obj.allOf, resolve_ref=True)
            or not collect_all_of_value_parts(self.parser, self.obj, parts, resolve_refs=True)
        ):
            return None
        return parts

    @cached_property
    def target_parts(self) -> list[JsonSchemaObject] | None:
        members = (member for member in self.obj.allOf if isinstance(member, JsonSchemaObject) and member.ref)
        return reference_value_parts(self.parser, cast("str", next(members).ref))

    @cached_property
    def unsatisfiable(self) -> tuple[str, ...]:
        return unsatisfiable_value_keywords(self.parser, self.parts or ())


def intersects_value_parts(
    parser: AllOfValuesHost, parts: Sequence[JsonSchemaObject], *, literals: bool = True, item_schemas: bool = False
) -> bool:
    """Return whether the intersection of value parts is taken here, which needs a value keyword in some part.

    It is not for two parts with ``items``, unless ``item_schemas`` and their conjunction is taken
    (``conjoined_item_schemas``), two different ``format``, and, unless ``literals``, a part with an ``enum`` or
    ``const``.
    """
    return (
        any(schema_has_own_value_keywords(parser, part) for part in parts)
        and (literals or not any(part.enum or "const" in part.extras for part in parts))
        and (
            sum(part.items is not None for part in parts) <= 1
            or (item_schemas and conjoined_item_schemas(parser, parts) is not None)
        )
        and len({part.format for part in parts if part.format}) <= 1
    )


def all_of_site_schema(
    parser: AllOfValuesHost,
    obj: JsonSchemaObject,
    parts: Sequence[JsonSchemaObject],
    value: dict[str, Any],
    *,
    null_member: bool = False,
) -> JsonSchemaObject:
    """Return the schema of an allOf site with the ``value`` of its parts; its own annotations win, the parts' fill.

    The site admits null as its null facts say (``all-of-value``): in the value's type, else as ``nullable``. With
    ``null_member`` a value without a type, such as a lone ``$ref``, takes the null as an ``anyOf`` member instead,
    which the root-model rules read as they read a ``null`` in a type list; ``nullable`` they read only as legacy.
    """
    annotations: dict[str, Any] = {}
    for part in reversed(parts):
        annotations.update(part.model_dump(include=_ALL_OF_MEMBER_ANNOTATIONS, exclude_unset=True, by_alias=True))
    own = obj.model_dump(exclude={"allOf", *_ALL_OF_VALUE_KEYWORDS}, exclude_unset=True, by_alias=True)
    if value.pop("nullable", False) or parser._null_facts(obj, "all-of-value").admits_null:
        if (type_ := value.get("type")) is not None:
            value["type"] = [*non_null_types(declared_types(type_)), "null"]
        elif null_member:
            value = {"anyOf": [value, null_schema()]}
        else:
            value["nullable"] = True
    return parser._schema_object({**value, **annotations, **own})


def all_of_root_value_schema(parser: AllOfValuesHost, site: ValueSite) -> JsonSchemaObject | None:
    """Return the schema of an allOf site of values that would get a model without fields: its parts intersected.

    A single ``$ref`` member stays the type when the intersection enforces nothing beyond the referenced schema.
    The site's own annotations win, the members' fill in (``_all_of_site_schema``). None when no part has a value
    keyword, and where the site keeps its earlier form: a part with an ``enum`` or ``const`` (an allOf of enum
    references is decided by ``_all_of_enum_site_schema``) and the parts ``_intersects_value_parts`` leaves out. Parts
    with ``items`` are taken where their conjunction is (``conjoined_item_schemas``) and the site writes no array
    itself (``is_array``); an array site keeps its form beside the parts with ``items``.
    Under ``legacy-all-of-site-form`` only where that model is the type of the site, not the member an array site
    writes beside its own array, and the intersection names a type without objects, whose values the model would
    all reject; the site schema is then marked as one (``FIELDLESS_SITE_KEY``) and admits null as a JSON Schema
    null (``null_member``). Such a site keeps the model where a pattern of the intersection needs a regex engine of
    the models that use its type (``_patterns_need_holder_engine``): that engine would apply to their other
    patterns. Every site keeps its form where its value would move a pattern that selects a regex engine of the
    model holding the field out of the type that holds it now (``drops_holder_engine_reference``).
    """
    obj, legacy, item_schemas = site.obj, _keeps(parser, "legacy-all-of-site-form"), not site.obj.is_array
    if (
        (obj.is_array and legacy)
        or (parts := parser._satisfiable_all_of_value_parts(site)) is None
        or not intersects_value_parts(parser, parts, literals=False, item_schemas=item_schemas)
        or not (
            _excludes_objects(
                (intersection := intersect_typed_value_parts(parser, parts, None, item_schemas=item_schemas)).type
            )
            or not legacy
        )
    ):
        return None
    if legacy and patterns_need_holder_engine(parser, intersection):
        return None
    refs = tuple(item.ref for item in obj.allOf if isinstance(item, JsonSchemaObject) and item.ref)
    if drops_holder_engine_reference(
        parser, refs, written := _value_or_reference(parser, intersection, refs, item_schemas=item_schemas)
    ):
        return None
    value = all_of_site_schema(parser, obj, parts, written, null_member=legacy)
    if legacy:
        value.__dict__[FIELDLESS_SITE_KEY] = True
    return value


def _value_or_reference(
    parser: AllOfValuesHost, intersection: JsonSchemaObject, refs: Sequence[str], *, item_schemas: bool = False
) -> dict[str, Any]:
    """Return the value of value parts: their one ``$ref`` where ``intersection`` enforces nothing beyond its schema.

    ``item_schemas`` is that of the intersection (``intersect_typed_value_parts``), for the schema of the ``$ref``.
    """
    if (
        len(refs) == 1
        and (target_parts := reference_value_parts(parser, refs[0])) is not None
        and _same_enforced_keywords(
            parser._enforced_value_keywords(intersection),
            parser._enforced_value_keywords(
                intersect_typed_value_parts(parser, target_parts, None, item_schemas=item_schemas)
            ),
        )
    ):
        return {"$ref": refs[0]}
    return intersection.model_dump(exclude_unset=True, by_alias=True)


def unsatisfiable_value_keywords(parser: AllOfValuesHost, parts: Sequence[JsonSchemaObject]) -> tuple[str, ...]:
    """Return the keywords of several value parts that have no value in common, none for a single part."""
    if len(parts) <= 1:
        return ()
    dumps = [part.model_dump(exclude_unset=True, by_alias=True) for part in parts]
    row = {keyword: value for dump in dumps for keyword, value in dump.items()}
    return _intersect_parts(parser, dumps, row).unsatisfiable


def holds_union_member(parser: SchemaRefsHost, schema: JsonSchemaObject) -> bool:
    """Return whether an allOf member of ``schema`` holds an ``anyOf`` or ``oneOf``, also through its allOf members.

    A ``$ref`` member holds what the schema it names holds; a reference the walk has passed holds nothing.
    """
    return next(held_unions(parser, schema), None) is not None


def held_unions(
    parser: SchemaRefsHost, schema: JsonSchemaObject, seen: frozenset[str] = frozenset()
) -> Iterator[JsonSchemaObject]:
    """Yield the schemas holding an ``anyOf`` or ``oneOf`` that the allOf members of ``schema`` hold, in walk order.

    The walk is that of ``holds_union_member``: a member, the schema each ``$ref`` of it names, and their own allOf
    members, a reference passed once.
    """
    for member in schema.allOf:
        target = member
        while isinstance(target, JsonSchemaObject):
            if target.anyOf or target.oneOf:
                yield target
            yield from held_unions(parser, target, seen)
            if not target.ref or (path := _schema_refs.ref_path(parser, target.ref)) in seen:
                break
            seen |= {path}
            target = parser._load_ref_schema_object(target.ref)


def _member_conjunctions(
    parser: AllOfValuesHost,
    item: JsonSchemaObject | bool,  # noqa: FBT001
    where: str,
    *,
    skips_objects: bool,
    branch: bool = False,
    in_branch: bool = False,
) -> list[_ValueConjunction] | None:
    """Return the conjunctions of value parts whose union an allOf member or a branch is (``_value_conjunctions``).

    ``true`` is one conjunction without parts, ``false`` none. A ``$ref`` is the schema it names merged with its
    siblings, which the conjunctions write as that reference; a circular one stays a reference, no value part. With
    ``skips_objects`` a ``branch`` that is no schema of one value is none, as the classes of the branches type it, and
    a member outside the branches (not ``in_branch``) is read without its keywords that constrain objects only.
    """
    if not isinstance(item, JsonSchemaObject):
        return [((), ())] if item else []
    refs: tuple[str, ...] = ()
    if item.ref:
        refs, item = (item.ref,), parser._merge_ref_with_schema(item, where)
    if skips_objects and not (branch or in_branch) and _OBJECT_KEYWORDS.intersection(item.model_fields_set):
        item = parser._schema_object(item.model_dump(exclude=_OBJECT_KEYWORDS, exclude_unset=True, by_alias=True))
    if not (item.allOf or item.anyOf or item.oneOf):
        conjunctions: list[_ValueConjunction] | None = (
            [((item,), refs)] if is_all_of_value_part(parser, item, patterns="portable") else None
        )
    elif (
        conjunctions := _value_conjunctions(
            parser, item, where, skips_objects=skips_objects, in_branch=branch or in_branch
        )
    ) is not None:
        conjunctions = [(parts, refs or inner) for parts, inner in conjunctions]
    return [] if conjunctions is None and skips_objects and branch else conjunctions


def _value_conjunctions(
    parser: AllOfValuesHost,
    schema: JsonSchemaObject,
    where: str,
    *,
    skips_objects: bool = False,
    in_branch: bool = False,
) -> list[_ValueConjunction] | None:
    """Return the conjunctions of value parts whose union ``schema`` is, one per combination of its branches.

    Each allOf member, ``anyOf`` and ``oneOf`` of ``schema`` gives conjunctions of its own (a union those of its
    branches), and the combinations take one of each in document order, the first varying slowest; the own keywords
    are a part of each where they write a value keyword or an item schema, as in ``collect_all_of_value_parts``
    (``_writes_value_part``). None where a part is no schema of one value (``is_all_of_value_part``) or there are more
    combinations than ``BRANCH_COMBINATION_LIMIT``. With ``skips_objects`` the own keywords that constrain objects
    only are no part outside the branches (not ``in_branch``), as an allOf member's (``_member_conjunctions``).
    """
    excluded = _COMBINATORS | _OBJECT_KEYWORDS if skips_objects and not in_branch else _COMBINATORS
    if not is_all_of_value_part(
        parser,
        own := parser._schema_object(schema.model_dump(exclude=excluded, exclude_unset=True, by_alias=True)),
        patterns="portable",
    ):
        return None
    slots: list[list[_ValueConjunction]] = []
    for item in schema.allOf:
        if (
            member := _member_conjunctions(parser, item, where, skips_objects=skips_objects, in_branch=in_branch)
        ) is None:
            return None
        slots.append(member)
    for branches in (schema.anyOf, schema.oneOf):
        if branches:
            union: list[_ValueConjunction] = []
            for branch in branches:
                if (
                    choices := _member_conjunctions(
                        parser, branch, where, skips_objects=skips_objects, branch=True, in_branch=in_branch
                    )
                ) is None:
                    return None
                union.extend(choices)
            slots.append(union)
    if _writes_value_part(parser, own):
        slots.append([((own,), ())])
    if (combinations := branch_combinations(slots, BRANCH_COMBINATION_LIMIT)) is None:
        return None
    return [
        (
            tuple(chain.from_iterable(parts for parts, _ in combination)),
            tuple(chain.from_iterable(refs for _, refs in combination)),
        )
        for combination in combinations
    ]


def _value_variants(
    parser: AllOfValuesHost,
    conjunctions: Sequence[_ValueConjunction],
    *,
    objects_admitted: bool,
    leaves_unread: bool = False,
) -> tuple[list[dict[str, Any]], bool] | None:
    """Return the value of each satisfiable conjunction of value parts, and whether every one excludes objects.

    None where a part is not intersected here (``intersects_value_parts`` without literals; with ``leaves_unread``
    that conjunction is left out instead), where a value admits an object unless ``objects_admitted``, and under
    ``legacy-all-of-site-form`` where a pattern needs a regex engine of the models that use its type
    (``patterns_need_holder_engine``).
    """
    legacy = _keeps(parser, "legacy-all-of-site-form")
    variants: list[dict[str, Any]] = []
    excludes_objects = True
    for parts, refs in conjunctions:
        if not intersects_value_parts(parser, parts, literals=False):
            if leaves_unread:
                continue
            return None
        if unsatisfiable_value_keywords(parser, parts):
            continue
        intersection = intersect_typed_value_parts(parser, list(parts), None)
        admits_objects = not _excludes_objects(intersection.type)
        if (admits_objects and not objects_admitted) or (legacy and patterns_need_holder_engine(parser, intersection)):
            return None
        excludes_objects = excludes_objects and not admits_objects
        variants.append(_value_or_reference(parser, intersection, refs))
    return variants, excludes_objects


def all_of_value_variants(parser: AllOfValuesHost, obj: JsonSchemaObject) -> list[dict[str, Any]]:
    """Return the values an allOf of object and value branches admits beside the classes of its object branches.

    They are the intersections of each combination of value branches with the site's other parts, the object
    branches left out (``_value_conjunctions`` with ``skips_objects``) and so are the keywords of the site and its
    allOf members that constrain objects only, as ``all_of_value_union_site`` writes them; none where its parts leave
    none or are not read here. A combination that is not intersected here, such as one with an ``enum``, is left out,
    as its branch's class, an enum's included, types it. A null is left to the null of the union
    (``JsonSchemaParser._all_of_union_null``).
    """
    conjunctions = _value_conjunctions(parser, obj, named_location(obj.schema_location, "allOf"), skips_objects=True)
    if (
        conjunctions is None
        or (read := _value_variants(parser, conjunctions, objects_admitted=True, leaves_unread=True)) is None
    ):
        return []
    return [value for value in read[0] if value.get("type") != "null"]


def all_of_value_union_site(
    parser: AllOfValuesHost, obj: JsonSchemaObject, *, objects_admitted: bool = False
) -> JsonSchemaObject | None:
    """Return the schema of an allOf site whose ``anyOf`` and ``oneOf`` members hold values: a union of intersections.

    Earlier releases wrote such a site as a model without fields, which rejects every value. The site is the union of
    one intersection per combination of one branch of each ``anyOf`` and ``oneOf`` its members hold
    (``holds_union_member``) with its other parts (``_value_conjunctions``), the combinations no value meets left out;
    a combination's one ``$ref`` stays the type where the intersection enforces nothing beyond it. The site's own
    annotations win, the parts of every combination fill in (``all_of_site_schema``). None where it keeps that model:
    the site writes its own ``anyOf`` or ``oneOf``, a part is no schema of one value or is not intersected here
    (``intersects_value_parts`` without literals), a combination admits an object (unless ``objects_admitted``), or
    none is left. Under ``legacy-all-of-site-form`` it is read as ``all_of_root_value_schema`` reads a site there: not
    for an array site, nor where a pattern needs a regex engine of the models that use its type, admitting null as a
    JSON Schema null, and marked as a model without fields (``FIELDLESS_SITE_KEY``) where no combination admits an
    object.
    """
    legacy = _keeps(parser, "legacy-all-of-site-form")
    if (obj.is_array and legacy) or obj.anyOf or obj.oneOf or not holds_union_member(parser, obj):
        return None
    if (
        (conjunctions := _value_conjunctions(parser, obj, named_location(obj.schema_location, "allOf"))) is None
        or (read := _value_variants(parser, conjunctions, objects_admitted=objects_admitted)) is None
        or not (variants := read[0])
    ):
        return None
    shared = [
        part for part in conjunctions[0][0] if all(any(part is other for other in parts) for parts, _ in conjunctions)
    ]
    site = all_of_site_schema(
        parser, obj, shared, variants[0] if len(variants) == 1 else {"anyOf": variants}, null_member=legacy
    )
    if legacy and read[1]:
        site.__dict__[FIELDLESS_SITE_KEY] = True
    return site


def patterns_need_holder_engine(parser: AllOfValuesHost, schema: JsonSchemaObject) -> bool:
    """Return whether a pattern of a value schema needs a regex engine of the models that use its root type.

    Every pattern its type carries counts: those of its subschemas, the keys of its ``patternProperties`` and those
    of the schemas it names, which the models that use the type reach through it.
    """
    if (needs_engine := parser.data_model_field_type.PATTERN_NEEDS_HOLDER_ENGINE) is None:
        return False
    pending: list[object] = [schema.model_dump(exclude_unset=True, by_alias=True)]
    named: set[str] = set()
    while pending:
        match value := pending.pop():
            case list():
                pending.extend(value)
            case dict():
                pattern_properties: dict[str, object] = value.get("patternProperties", {})
                patterns = [*pattern_properties]
                if isinstance(pattern := value.get("pattern"), str):
                    patterns.append(pattern)
                if any(
                    needs_engine(parser.data_model_root_type, pattern, parser.target_pydantic_version)
                    for pattern in patterns
                ):
                    return True
                if isinstance(ref := value.get("$ref"), str) and ref not in named:
                    named.add(ref)
                    pending.append(
                        parser._merge_ref_with_schema(parser._schema_object({"$ref": ref}), "allOf").model_dump(
                            exclude_unset=True, by_alias=True
                        )
                    )
                pending.extend(pattern_properties.values())
                pending.extend(item for key, item in value.items() if key not in _PATTERN_SCAN_SKIPPED_KEYWORDS)
    return False


def drops_holder_engine_reference(parser: AllOfValuesHost, refs: Sequence[str], value: Mapping[str, object]) -> bool:
    """Return whether the value written for an allOf site leaves out a referenced type whose pattern needs ``re``.

    Such a pattern selects a regex engine of the model that holds the field (``pattern_selects_holder_engine``),
    which would apply to the model's other patterns. ``value`` leaves the type out where it writes no ``$ref``, at its
    top or as an allOf member, while a part of the schema one of ``refs`` names holds such a pattern
    (``reference_value_parts``): the pattern would move from that type into the field. A value that writes an
    ``enum`` or ``const`` counts on every output for such a pattern (``_literal_site_row``).
    """
    members = value.get("allOf")
    if "$ref" in value or (
        isinstance(members, list) and any(isinstance(member, dict) and "$ref" in member for member in members)
    ):
        return False
    literals = "enum" in value or "const" in value
    return any(
        pattern_selects_holder_engine(parser, pattern)
        or (literals and _literal_site_row(pattern) == "legacy-all-of-literal-keeps-python-re-reference")
        for ref in refs
        for part in reference_value_parts(parser, ref) or ()
        if (pattern := part.pattern) is not None
    )


def _literal_site_row(pattern: str) -> _LiteralSiteRow:
    """Return how an allOf site that writes an ``enum`` or ``const`` reads a pattern of the type it references.

    Row ``legacy-all-of-literal-keeps-python-re-reference``: a pattern that needs Python's ``re`` in row ``model``
    (``pattern_engine``) keeps the referenced type rather than the site become an enum of the other values, as
    released, on every output; the same site over a pattern the default engine runs becomes that enum.
    """
    return (
        "legacy-all-of-literal-keeps-python-re-reference"
        if not runs_on_default_engine(pattern_engine(pattern, row="model"))
        else "literals-written"
    )


def reference_site_schema(
    parser: AllOfValuesHost, site: ValueSite, *, layered: bool = False
) -> JsonSchemaObject | None:
    """Return the schema of an allOf site whose earlier form, the type of its first ``$ref`` member, it leaves.

    ``_reference_site_value`` decides; the site's own annotations win, the parts' fill (``_all_of_site_schema``).
    """
    if (value := reference_site_value(parser, site, layered=layered)) is None:
        return None
    return _derived_site(all_of_site_schema(parser, site.obj, *value), _bare_ref_members(site.obj))


def all_of_enum_site_schema(parser: AllOfValuesHost, site: ValueSite) -> JsonSchemaObject | None:
    """Return the schema of an allOf site of enum references whose merged enum leaves out what its parts enforce.

    Such a site gets a model without fields that ``extract_inherited_enum`` writes as one enum of the members of
    every referenced enum, in the class of the first, without the members a class with a value base cannot hold.
    That enum stays where each referenced enum lists exactly the values the parts admit together, and where the
    parts are no value schemas or are not intersected here. Where they admit no value in common (warned about), it
    stays where its class holds every member, else the site takes its first part. Elsewhere, under
    ``--use-site-models-for-constrained-refs``, the site is the intersection of its parts.
    """
    obj = site.obj
    if (
        not (refs := _bare_ref_members(obj))
        or (parts := site.parts) is None
        or not intersects_value_parts(parser, parts)
    ):
        return None
    targets = [
        intersect_typed_value_parts(parser, target_parts, None)
        for ref in refs
        if (target_parts := reference_value_parts(parser, ref)) is not None
    ]
    if not (enums := [target for target in targets if target.enum]):
        return None
    if parser._satisfiable_all_of_value_parts(site) is None:
        return (
            all_of_site_schema(parser, obj, parts, parts[0].model_dump(exclude_unset=True, by_alias=True))
            if merged_enum_fails(parser, enums)
            else None
        )
    if not parser.config.use_site_models_for_constrained_refs:
        return None
    intersection = _site_intersection(parser, obj, parts)
    literals = intersection.enum
    if all(
        len(intersect_enum_values(target.enum, literals)) == len(target.enum)
        and len(intersect_enum_values(literals, target.enum)) == len(literals)
        for target in enums
    ):
        return None
    return _derived_site(
        all_of_site_schema(parser, obj, parts, intersection.model_dump(exclude_unset=True, by_alias=True)), refs
    )


def merged_enum_fails(parser: AllOfValuesHost, enums: Sequence[JsonSchemaObject]) -> bool:
    """Return whether the enum merged from ``enums``, in the class of the first, takes a member it cannot hold.

    A class with a value base (``IntEnum``, ``StrEnum``) cannot hold a member its value type does not hold; a
    ``StrEnum`` holds only a str, as ``extract_inherited_enum`` decides by the class alone (``enum_value_base``, row
    ``legacy-merged-enum-specialized-only``).
    ``extract_inherited_enum`` leaves out the members it cannot construct (``holds_inherited_member_value``), so
    the merge imports; this decides only whether a site whose parts admit no value in common takes its first part,
    as it did when the merge failed at import. A ``None`` member counts unless ``legacy-all-of-null-as-written``. An
    output that writes the first enum as a ``Literal`` or as its const merges no enum class.
    """
    first = enums[0]
    if parser._enum_site_form(first, None) != "class":
        return False
    enum_class = parser._get_enum_model_class(parser._get_enum_type(first), first.enum)[0]
    value_type = enum_value_base(enum_class, row="legacy-merged-enum-specialized-only")
    keep = parser.config.keep_enum_member_values
    return value_type is not None and any(
        parser._null_mode.type_excludes_member_null
        if value is None
        else not (
            holds_inherited_member_value(value_type, value)
            if value_type == "str"
            else holds_member_value(value_type, value, keep_member_values=keep)
        )
        for target in enums
        for value in target.enum
    )


def read_false_all_of_values(
    parser: AllOfValuesHost, obj: JsonSchemaObject, *, lightweight: bool = False
) -> JsonSchemaObject:
    """Return the site ``obj`` with the schema that types its values written ``false`` where it is a false allOf.

    That schema is the additionalProperties of a map that types values with it: an object without properties or
    patternProperties, the keys no pattern matches under --use-single-dict-for-object-maps (``_other_keys_schema``)
    where no patternProperties validator owns them, and a type array of object under
    --use-typed-nullable-map-values (``_typed_nullable_map_value_schema``). It is also the items of an array,
    unless the array is a tuple of no items under --use-tuple-for-fixed-length-arrays
    (``_value_keywords.get_fixed_length_homogeneous_tuple_length``). Where it is ``false`` written as an allOf
    (``_is_false_all_of``), the site is read as the same site with ``false``: the map admits no key it types and the
    array no item past its prefixItems. Where no value is typed with it, it keeps its output. The positions of an
    array (``_read_false_all_of_array_positions``) and the patternProperties and propertyNames of a map
    (``_read_false_all_of_map_schemas``) are read the same way. ``lightweight`` reads the array positions as the
    lightweight type of a TypedDict ``extra_items`` types them (``_build_lightweight_array_type``). A site reads
    none of them while no loaded document holds an ``allOf`` that lists ``false``
    (``SchemaGraphBuilder.holds_false_all_of``).
    """
    if (graph := parser._schema_graph) is None or not graph.holds_false_all_of:
        return obj
    update: dict[str, object] = {}
    if (
        _is_false_all_of(obj.additionalProperties)
        and not obj.properties
        and (
            not parser._has_pattern_properties_validator(obj) and parser._other_keys_schema(obj) is not None
            if obj.patternProperties
            else obj.is_object or parser._typed_nullable_map_value_schema(obj) is not None
        )
    ):
        update["additionalProperties"] = False
    if _is_false_all_of(obj.items) and _value_keywords.get_fixed_length_homogeneous_tuple_length(parser, obj) != 0:
        update["items"] = False
    update |= read_false_all_of_array_positions(parser, obj, lightweight=lightweight) | read_false_all_of_map_schemas(
        parser, obj
    )
    return obj.model_copy(update=update) if update else obj


def read_false_all_of_array_positions(
    parser: AllOfValuesHost, obj: JsonSchemaObject, *, lightweight: bool = False
) -> dict[str, object]:
    """Return the array keywords of ``obj`` whose false allOf the array parse types, with ``false`` in its place.

    Those are the entries of a tuple ``items`` and of ``prefixItems`` that array parsing types, the schemas before the
    first false (``_value_keywords.get_array_item_schemas``), and the ``additionalItems`` or ``unevaluatedItems`` that
    types the items past them. A position it leaves untyped keeps its output. The lightweight type of ``lightweight``
    types the prefixItems and the true tail as well.
    """
    if not obj.is_array or obj.ref:
        return {}
    entries = {"items": obj.items if isinstance(obj.items, list) else [], "prefixItems": obj.prefixItems or []}
    tails = {"additionalItems": obj.additionalItems, "unevaluatedItems": obj.unevaluatedItems}
    if not any(_is_false_all_of(item) for item in (*chain.from_iterable(entries.values()), *tails.values())):
        return {}
    typed = {
        id(item)
        for item in _value_keywords.get_array_item_schemas(
            parser,
            obj,
            include_true_tail_schema=lightweight,
            force_prefix_items=lightweight,
        )[0]
    }

    def reads(item: object) -> bool:
        return id(item) in typed and _is_false_all_of(item)

    return {
        **{
            key: [False if reads(item) else item for item in items]
            for key, items in entries.items()
            if any(map(reads, items))
        },
        **{key: False for key, item in tails.items() if reads(item)},
    }


def read_false_all_of_map_schemas(parser: AllOfValuesHost, obj: JsonSchemaObject) -> dict[str, object]:
    """Return the patternProperties or propertyNames of the map ``obj`` whose false allOf it types, as ``false``.

    An object map without properties (``_parse_object_map``) types each value of its patternProperties; without
    patternProperties it types its propertyNames. A patternProperties validator owns the patterns instead, and
    the other schemas of ``obj`` (properties, items, ``$ref``, combinators) leave both untyped, so they keep their
    output.
    """
    if any((obj.properties, obj.is_array, obj.ref, obj.allOf, obj.anyOf, obj.oneOf)):
        return {}
    if pattern_properties := obj.patternProperties:
        if parser.generate_schema_validators or not any(map(_is_false_all_of, pattern_properties.values())):
            return {}
        return {
            "patternProperties": {
                pattern: False if _is_false_all_of(schema) else schema for pattern, schema in pattern_properties.items()
            }
        }
    return {"propertyNames": False} if _is_false_all_of(obj.propertyNames) else {}


def array_all_of_site_schema(parser: AllOfValuesHost, obj: JsonSchemaObject) -> JsonSchemaObject:
    """Return an array site with ``allOf`` as the intersection of its own keywords and its members, else ``obj``.

    The site is then one value schema, as a site of another type is in ``parse_all_of``, instead of its own array
    beside a model of its members. It keeps its form where the root rule (``_all_of_root_value_schema``) does.
    """
    if not (obj.allOf and obj.is_array) or (value := all_of_root_value_schema(parser, ValueSite(parser, obj))) is None:
        return obj
    return value.with_schema_location(obj.schema_location)


def site_schema(
    parser: AllOfValuesHost, obj: JsonSchemaObject, *, merge_ref_siblings: bool = False
) -> JsonSchemaObject:
    """Return ``obj`` as a site reads it: an array ``allOf`` as one value schema, a false allOf as ``false``.

    A one-member combinator is first read as its member (``one_member_site_schema``). With ``merge_ref_siblings``, a
    ``$ref`` whose sibling keywords are parts of it is merged with them first.
    """
    site = array_all_of_site_schema(parser, one_member_site_schema(parser, obj))
    if merge_ref_siblings:
        site = _with_ref_siblings(parser, site)
    return read_false_all_of_values(parser, site)


@final
@dataclass(frozen=True, eq=False)
class OneMemberSite:
    """The form of the allOf site ``obj`` where one member stands for it, each field at its first read.

    ``lone_member`` is the one schema member the site is parsed as in its place, beside boolean members only;
    ``ref_member`` the member of an allOf of one schema member, and ``member_ref`` its ``$ref``; neither exists where
    the site writes ``properties``. ``class_ref`` is the ``$ref`` the site names as its one class, or None where the
    site may build a model: its one member with a ``$ref``, written with metadata and ``nullable`` only, beside members
    and site keywords that are metadata and ``nullable`` only too, where no schema validator rule keeps the site a
    model of its own. A parse of the site builds the record (``one_member_site``) and drops it with the call.
    """

    parser: AllOfValuesHost
    obj: JsonSchemaObject

    @cached_property
    def lone_member(self) -> JsonSchemaObject | None:
        obj = self.obj
        members = [member for member in obj.allOf if isinstance(member, JsonSchemaObject)]
        return members[0] if len(members) == 1 and len(members) != len(obj.allOf) and not obj.properties else None

    @cached_property
    def ref_member(self) -> JsonSchemaObject | None:
        obj = self.obj
        if len(obj.allOf) != 1 or obj.properties or not isinstance(member := obj.allOf[0], JsonSchemaObject):
            return None
        return member

    @property
    def member_ref(self) -> str | None:
        return member.ref if (member := self.ref_member) is not None else None

    @cached_property
    def class_ref(self) -> str | None:
        obj = self.obj
        if _writes_keywords_besides(obj, {"allOf", "nullable"}) or self.parser._keeps_schema_validator_model(obj):
            return None
        refs: list[str] = []
        for item in obj.allOf:
            if not isinstance(item, JsonSchemaObject) or _writes_keywords_besides(item, {"ref", "nullable"}):
                return None
            if item.ref:
                refs.append(item.ref)
        return refs[0] if len(refs) == 1 else None

    def as_member(self, merged_refs: frozenset[str]) -> tuple[JsonSchemaObject, frozenset[str]] | None:
        """Return the site read as its one combinator member and the ``$ref`` targets merged so far, else None.

        The member is the one schema of an allOf beside ``true`` or members that write only metadata, or of an anyOf
        or oneOf of one member, read with the keywords beside the combinator: a ``$ref`` member beside metadata only
        is that ``$ref`` with the holder's metadata, beside value keywords the conjunction of its target and them (the
        ``$ref`` with the holder's metadata where they are keywords the target writes with the same value); an
        inline member is its keyword-by-keyword intersection with them; ``true``, ``{}`` (also as a ``$ref`` target,
        unless it has an ``x-python-import``: the ``$ref`` then stays, as it types the class it imports) and
        metadata-only members leave the holder alone. None where the site keeps its combinator: no such member, a
        ``$ref`` member to a model (an allOf of it is a subclass), with value keywords beside it, beside ``nullable``
        only, to a false or an already merged target, or kept a site model by --use-site-models-for-constrained-refs,
        to a target with an ``x-python-import`` beside value keywords of the holder, and a ``$dynamicRef`` or
        ``$recursiveRef`` member.
        """
        if (found := self.obj.one_combinator_member) is None:
            return None
        keyword, member = found
        holder = self.obj.model_dump(exclude_unset=True, by_alias=True)
        del holder[keyword]
        if member is None:
            return self._located(holder), merged_refs
        if (ref := member.ref) is None:
            return self._located(self._inline_member_row(keyword, member, holder)), merged_refs
        if ref in merged_refs or (site := self._ref_member_site(keyword, ref, member, holder)) is None:
            return None
        return site, merged_refs | {ref}

    def _located(self, row: Mapping[str, object]) -> JsonSchemaObject:
        """Return ``row`` as a schema at the site's location."""
        return schema_of_row(self.parser, row).with_schema_location(self.obj.schema_location)

    def _ref_member_site(
        self, keyword: str, ref: str, member: JsonSchemaObject, holder: dict[str, object]
    ) -> JsonSchemaObject | None:
        """Return the site of the ``$ref`` member ``member`` read with the keywords ``holder`` beside it, else None."""
        parser = self.parser
        target = _schema_refs.load_ref_schema_object(parser, ref)
        holder_obj = self._located(holder)
        if member.keeps_combinator_as_ref_member(
            holder_obj, target, target_is_model=allof_requires_model_type(parser, [target], resolve_ref=True)
        ):
            return None
        if not _writes_keywords_besides(target, set()) and "x-python-import" not in target.extras:
            return self._located(holder)
        member_dump = member.model_dump(exclude_unset=True, by_alias=True)
        if not _writes_keywords_besides(holder_obj, {"nullable"}):
            return self._located({**member_dump, **holder})
        if parser.config.use_site_models_for_constrained_refs:
            return None if keyword == "allOf" else self._located({**holder, "allOf": [member_dump]})
        if self._adds_no_value_keyword(holder, target):
            metadata = {key: value for key, value in holder.items() if self._is_metadata(key, value)}
            return self._located({**member_dump, **metadata})
        return self._merged_ref_site(ref, holder_obj, target)

    def _merged_ref_site(
        self, ref: str, holder_obj: JsonSchemaObject, target: JsonSchemaObject
    ) -> JsonSchemaObject | None:
        """Return the ``$ref`` ``ref`` merged with the keywords ``holder_obj`` beside it, else None.

        None keeps the combinator: for a target that brings an import (``x-python-import``), whose type a merge would
        lose, and for a merge that still holds a reference.
        """
        if "x-python-import" in target.extras:
            return None
        conjunction = holder_obj.model_copy(update={"ref": ref})
        _schema_refs.mark_conjunction_parts(conjunction)
        merged = _schema_refs.merge_ref_with_schema(self.parser, conjunction)
        return None if merged.ref else merged.with_schema_location(self.obj.schema_location)

    def _adds_no_value_keyword(self, holder: Mapping[str, object], target: JsonSchemaObject) -> bool:
        """Return whether every value keyword of ``holder`` is one the schema ``target`` writes with the same value.

        The ``enum`` values are compared as a set; the holder then narrows nothing, so its site is the ``$ref``.
        """
        row = target.model_dump(exclude_unset=True, by_alias=True)
        return all(
            keyword in row and _same_keyword_value(keyword, value, row[keyword])
            for keyword, value in holder.items()
            if not self._is_metadata(keyword, value)
        )

    def _is_metadata(self, keyword: str, value: object) -> bool:
        """Return whether the keyword ``keyword`` with ``value`` writes metadata only."""
        return not _writes_keywords_besides(self._located({keyword: value}), set())

    def _inline_member_row(
        self, keyword: str, member: JsonSchemaObject, holder: dict[str, object]
    ) -> Mapping[str, object]:
        """Return the inline member ``member`` intersected keyword by keyword with the keywords ``holder`` beside it."""
        member_dump = member.model_dump(exclude_unset=True, by_alias=True)
        if not _writes_keywords_besides(self._located(holder), set()):
            return {**member_dump, **holder}
        return intersected_member_row(
            self.parser, holder, member_dump, named_location(self.obj.schema_location, keyword), keyword
        )


def _same_keyword_value(keyword: str, value: object, other: object) -> bool:
    """Return whether two values of the schema keyword ``keyword`` are equal as JSON, ``enum`` as a set of values.

    JSON equality keeps ``1`` and ``true`` apart, which Python's ``==`` does not.
    """
    if keyword == "enum" and isinstance(value, list) and isinstance(other, list):
        return {json_value_key(item) for item in value} == {json_value_key(item) for item in other}
    return json_value_key(value) == json_value_key(other)


def intersected_member_row(
    parser: AllOfValuesHost, outer: Mapping[str, object], member: Mapping[str, object], where: str, keyword: str
) -> dict[str, object]:
    """Return a member of ``keyword`` read with the keywords ``outer`` beside it: their keyword-by-keyword intersection.

    The intersection is taken over their merge (``all_of_member_row`` without bounds, the member's value of a keyword
    winning), with a warning naming ``where`` for keywords without a common value; neither is the site's own, so a
    ``type`` keeps null only where each of them that has a ``type`` declares it. ``nullable`` is no part of it: the
    merge's value stays, so the union reads the null of a copied ``nullable`` as the null rule does (row
    ``combined-branch`` of ``parser/_null_facts.py``).
    """
    row = all_of_member_row(outer, member, intersect_bounds=False)
    intersection = _intersect_parts(
        parser,
        [_without_nullable(outer), _without_nullable(member)],
        _without_nullable(row),
        where=where,
        parts=(f"the keywords beside its {keyword} and its own keywords",),
        own_last=False,
    )
    return intersection.keywords | ({"nullable": row["nullable"]} if "nullable" in row else {})


def _without_nullable(row: Mapping[str, object]) -> dict[str, object]:
    """Return ``row`` without its ``nullable``, which the intersection of a member and its holder leaves out."""
    return {keyword: value for keyword, value in row.items() if keyword != "nullable"}


def schema_of_row(parser: AllOfValuesHost, row: Mapping[str, object]) -> JsonSchemaObject:
    """Return a dumped schema ``row`` validated as the parser's schema object."""
    return parser._schema_object(row)


OneMemberForm: TypeAlias = Literal["member", "legacy-one-member-site-keeps-its-combinator"]
"""How a one-member combinator site is read: as its member, or with its combinator as in 0.108.0."""


def one_member_site_schema(parser: AllOfValuesHost, obj: JsonSchemaObject) -> JsonSchemaObject:
    """Return ``obj`` with each one-member combinator read as its member (``OneMemberSite.as_member``).

    Under --read-one-member-combinators-as-their-member, step by step until no such site is left; a ``$ref`` target
    merged once is not merged again. Without it the row ``legacy-one-member-site-keeps-its-combinator`` keeps ``obj``.
    """
    form: OneMemberForm = (
        "member"
        if parser.config.read_one_member_combinators_as_their_member
        else "legacy-one-member-site-keeps-its-combinator"
    )
    if form == "legacy-one-member-site-keeps-its-combinator":
        return obj
    merged_refs: frozenset[str] = frozenset()
    while (step := one_member_site(parser, obj).as_member(merged_refs)) is not None:
        obj, merged_refs = step
    return obj


def _writes_keywords_besides(schema: JsonSchemaObject, ignored: set[str]) -> bool:
    """Return whether ``schema`` writes a keyword that affects it besides ``ignored`` and the metadata ones."""
    return schema._writes_schema_keywords_besides(ignored)


def one_member_site(parser: AllOfValuesHost, obj: JsonSchemaObject) -> OneMemberSite:
    """Return the form of the allOf site ``obj`` where one member stands for it: the one home of that form."""
    return OneMemberSite(parser, obj)


def ref_member_narrows_literals(
    parser: AllOfValuesHost, member: JsonSchemaObject, target_literals: object, site: JsonSchemaObject
) -> bool:
    """Return whether the sibling ``enum`` or ``const`` of a ``$ref`` member admits some, not all, target literals.

    Only in a dialect that reads ``$ref`` siblings as parts, and unless ``legacy-all-of-site-form`` is kept;
    siblings that admit none keep the reference.
    """
    if not (
        not _keeps(parser, "legacy-all-of-site-form")
        and parser._ref_siblings_apply_to(member, legacy="first-read")
        and (member.enum or "const" in member.extras)
    ):
        return False
    merged = parser._schema_literal_values(
        parser._merge_ref_with_schema(member, named_location(site.schema_location, "allOf"))
    )
    return (
        isinstance(target_literals, list)
        and bool(merged)
        and len(cast("tuple[object, ...]", merged)) < len(target_literals)
    )
