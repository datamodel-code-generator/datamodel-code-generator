"""The schema validator rules that ``--generate-schema-validators`` records for a model of the JSON Schema parser.

The functions read a schema object and its allOf sources and register the runtime validation rules of a model
(required-property groups, if/then/else, property counts, ``uniqueItems`` paths and patternProperties) in the template
data of its reference path. They take the parser through ``SchemaValidatorsHost``; ``JsonSchemaParser`` keeps a
method for each one that tests or other parser code call.
"""

from __future__ import annotations

import dataclasses
import math
import re
import sys
from collections import ChainMap, UserDict
from functools import partial
from itertools import chain
from typing import TYPE_CHECKING, Any, ClassVar, Literal, TypeAlias, TypeVar, cast
from warnings import warn

from typing_extensions import Protocol, override

from datamodel_code_generator._alias_generators import generate_alias
from datamodel_code_generator._constraint_applicability import (
    NUMBER_KEYWORDS,
    PROPERTY_COUNT_KEYWORDS,
    STRING_KEYWORD_ORDER,
    STRING_KEYWORDS,
    constrained_type_keyword_order,
)
from datamodel_code_generator._container_kinds import ARRAYS, ITEM_CONTAINERS, MAPPINGS
from datamodel_code_generator._json_pointer import document_part
from datamodel_code_generator._json_schema import (
    admitted_types,
    json_value_key,
    json_values_equal,
    schema_positions,
)
from datamodel_code_generator._message_text import listed_with_more
from datamodel_code_generator._regex_syntax import python_rejects, schema_pattern_finds
from datamodel_code_generator._url_redaction import named_location
from datamodel_code_generator.enums import AliasGenerator
from datamodel_code_generator.imports import IMPORT_ANY
from datamodel_code_generator.model import DataModel
from datamodel_code_generator.model.base import (
    _SCHEMA_RUNTIME_VALIDATION_HELPERS_TEMPLATE_FILE_PATH,
    _field_source_name,
    _find_base_classes,
    _model_key_of_model,
    _overrides_runtime_validation_helper,
    _walk_bases_first,
    linearize_data_models,
)
from datamodel_code_generator.model.imports import IMPORT_CLASSVAR
from datamodel_code_generator.model.runtime_validation import (
    _CONTAINS_UNION_KEYWORDS,
    _CORE_TABLES,
    UNIQUE_ITEMS_ARRAY_TAIL_PATH_STEP,
    UNIQUE_ITEMS_MAPPING_ADDITIONAL_VALUES_PATH_STEP,
    UNIQUE_ITEMS_MAPPING_PATTERN_VALUES_PATH_STEP,
    UNIQUE_ITEMS_MAPPING_VALUES_PATH_STEP,
    ConditionalBoundsRule,
    ConditionalGroupRules,
    ConditionalRequiredRule,
    ConstantTypesRule,
    ContainsRule,
    IndependentDeclaredPatternPropertiesRule,
    IndependentModelPatternPropertiesRule,
    InputNames,
    PatternPropertiesRule,
    PropertyCountRule,
    RequiredGroupsPathRule,
    RequiredGroupsRule,
    SchemaRuntimeValidation,
    UniqueItemsRule,
    _is_internal_schema_runtime_validation,
    _make_internal_schema_runtime_validation,
    _record_pattern_matcher,
    _RuleTable,
    _with_tables,
    _written_tables,
    conditional_value_uses_json_equality,
)
from datamodel_code_generator.parser import _inherited_schemas, _schema_refs, _value_keywords
from datamodel_code_generator.parser._all_of_values import LEFT_OUT_RULES_KEY, left_out_rules
from datamodel_code_generator.parser._inherited_schemas import InheritedSchemasHost
from datamodel_code_generator.parser._intersection import (
    RULE_PARTS,
    declared_types,
    intersect_enum_values,
)
from datamodel_code_generator.parser._naming import composed_name
from datamodel_code_generator.parser._object_maps import (
    ObjectMapsHost,
    held_value_site,
    is_direct_key_schema,
    typed_extra_field_schema,
    with_item_null,
)
from datamodel_code_generator.parser._passes._shared import (
    CollapseRootModelsHost,
    DataModelTypeHost,
    TargetPythonVersionHost,
)
from datamodel_code_generator.parser._schema_object import (
    JsonSchemaObject,
    _dump_location,
    _is_false_all_of,
    _located,
)
from datamodel_code_generator.parser._schema_reading import (
    _constraint_values,
    _is_object_only_type,
    _json_value_admitted,
    _schema_dump,
    _schema_implies,
)
from datamodel_code_generator.parser._site import reads_ref_siblings
from datamodel_code_generator.parser._type_overrides import _held_model
from datamodel_code_generator.parser.base import get_special_path
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.reference import SchemaLocation, location_of
from datamodel_code_generator.types import DataType, Types

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
    from collections.abc import Set as AbstractSet
    from pathlib import Path

    from typing_extensions import TypeIs

    from datamodel_code_generator.config import JSONSchemaParserConfig
    from datamodel_code_generator.model import DataModelFieldBase
    from datamodel_code_generator.model.runtime_validation import (
        BoundKeyword,
        Condition,
        ConditionalBounds,
        ContainsMatcher,
        GroupKeyword,
        UniqueItemsPath,
        UniqueItemsPathStep,
    )
    from datamodel_code_generator.parser._schema_graph import _TargetNode
    from datamodel_code_generator.reference import ModelKey, Reference


class SchemaValidatorsHost(
    InheritedSchemasHost, ObjectMapsHost, CollapseRootModelsHost, DataModelTypeHost, TargetPythonVersionHost, Protocol
):
    """The members of ``JsonSchemaParser`` the schema validator rules read: options, state and the methods they call."""

    CONDITIONAL_SCHEMA_ALLOWED_FIELDS: ClassVar[frozenset[str]]
    REQUIRED_ONLY_SCHEMA_ALLOWED_FIELDS: ClassVar[frozenset[str]]
    _pattern_validation_document_root: JsonSchemaObject | None
    ignore_enum_constraints: bool
    custom_template_dir: Path | None
    untrusted_input: bool
    _ref_constant_values_cache: dict[int, tuple[JsonSchemaObject, tuple[object, ...] | None]]
    _root_pattern_string_constraints: JsonSchemaObject | None
    _rule_checks: dict[SchemaLocation, bool]

    def _plain_pattern_root_annotations(self, obj: JsonSchemaObject, patterns: list[tuple[str, DataType]]) -> bool:
        """Recognize inert root annotations only in the standard generation context."""

    def _schema_runtime_validation(self, reference_path: str) -> SchemaRuntimeValidation:
        """Return the runtime validation rules of ``reference_path``, created on first use."""


_CONSTANT_TYPES = frozenset({"boolean", "integer", "number"})
_PathRule: TypeAlias = UniqueItemsRule | ConstantTypesRule | ContainsRule | RequiredGroupsPathRule
_Rule = TypeVar("_Rule")
_Groups: TypeAlias = tuple[tuple[str, ...], ...]
"""Required-property groups by property names, each group the names all present together."""
RULE_KEYWORDS = frozenset({
    *schema_positions("applicator", without=(*schema_positions("modeled"), "then", "else", "extends")),
    "dependentRequired",
})
"""The rule keywords no type reads: a generated validator checks each, or nothing does (``warn_unchecked_rules``)."""
_BOUND_KEYWORDS: tuple[BoundKeyword, ...] = ("minimum", "exclusiveMinimum", "maximum", "exclusiveMaximum")
_BRANCH_PROPERTY_KEYWORDS = frozenset({"ref", "allOf", *_BOUND_KEYWORDS})
_BRANCH_KEYWORDS = frozenset({"type", "ref", "allOf", "required", "properties"})
"""The keywords a then or else branch may write beside its groups for its readers to check all of it."""
_RULE_KEYWORDS: dict[str, frozenset[str]] = {
    "contains": frozenset({
        *STRING_KEYWORDS,
        *NUMBER_KEYWORDS,
        *PROPERTY_COUNT_KEYWORDS,
        "type",
        "const",
        "enum",
        "ref",
        "required",
        "properties",
        "additionalProperties",
        "allOf",
    }),
}
"""The keywords that the schemas of each kind of rule may write beside metadata (``_SchemaMatchers``)."""
_CHECKED, _PASSED = "contains checked", "contains passed"
"""What ``note_rules`` has beside a ``contains`` with a union: that a class checks it, and that one can pass it over."""
_Noted: TypeAlias = JsonSchemaObject | ContainsRule


def note_rules(
    parser: SchemaValidatorsHost, schema: _Noted, *, read: Iterable[str] = (), unread: Iterable[str] = ()
) -> None:
    """Record the keywords of ``schema`` a reader has read whole and those none has; ``""`` is ``schema``, a branch."""
    if (location := schema.schema_location) is not None:
        checks = parser._rule_checks
        checks.update(dict.fromkeys(map(location.child, read), True))
        for keyword in unread:
            checks.setdefault(location.child(keyword) if keyword else location, False)


def warn_unchecked_rules(rule_checks: dict[SchemaLocation, bool]) -> None:
    """Name in one warning the rules ``note_rules`` recorded that no generated validator checks, or checks in part.

    It has a part per keyword with its first places in parse order, without a rule inside another one, which is read
    whole or named, and a ``contains`` with a union that each class with it checks.
    """
    notes = {(place.document, *place.tokens): checked for place, checked in rule_checks.items()}
    unions = {(*at, "contains") for *at, note in notes if note == _CHECKED and (*at, _PASSED) not in notes}
    unchecked = [path for path, read in notes.items() if not read and path not in unions]
    places: dict[str, list[str]] = {}
    for path in unchecked:
        if not any(path[:end] in notes for end in range(2, len(path))):
            document, *holder, keyword = path
            places.setdefault(keyword, []).append(named_location(SchemaLocation(document, tuple(holder)), ""))
    if places:
        named = "; ".join(f"{keyword} at {listed_with_more(at[:3], len(at))}" for keyword, at in places.items())
        warn(
            "The validators of --generate-schema-validators do not check these rules of the schema, or only a part of "
            f"them, so the models can accept values that the rules refuse: {named}.",
            stacklevel=1,
        )


def object_rules(
    parser: SchemaValidatorsHost, source: JsonSchemaObject
) -> tuple[SchemaLocation | None, dict[str, int]]:
    """Return where a schema is, with its property counts and, as a count no closed class passes, its key patterns.

    A pattern counts where a validator reads its schema and the type of the extra values does not imply it, and as a
    count every class passes where the schema of a property it matches does not: the field reads that one alone.
    """
    limits = {"minProperties": source.minProperties, "maxProperties": source.maxProperties}
    extras = _schema_dump(typed_extra_field_schema(parser, source) or True)
    for pattern, schema in (source.patternProperties or {}).items():
        if isinstance(schema, JsonSchemaObject) and all(
            _is_empty_property_schema(
                part,
                allowed_keywords=frozenset(part.extras) - RULE_KEYWORDS - {"const"}
                | {"ref", "allOf"}
                | {name for name in ("additionalProperties", "additionalItems") if getattr(part, name, None) is True},
            )
            for part in iter_property_count_validation_sources(parser, schema, chained=True)
        ):
            continue
        implies = partial(_schema_implies, other=_schema_dump(schema), same_document=True)
        fields = [
            _schema_dump(field) for name, field in (source.properties or {}).items() if _searches_any(pattern, (name,))
        ]
        if not all(map(implies, fields)):
            limits["patternProperties"] = -1
        elif not implies(extras):
            limits.setdefault("patternProperties", sys.maxsize)
    return source.schema_location, {keyword: limit for keyword, limit in limits.items() if limit is not None}


def customizes_models(config: JSONSchemaParserConfig) -> bool:
    """Return whether the run customizes the models: a base class, a base class map, custom templates or template data.

    The validators that rewrite a model's rules keep the generic helpers then.
    """
    return (
        any((config.base_class, config.base_class_map, config.custom_template_dir))
        or config.extra_template_data is not None
    )


def _searches_any(pattern: str, names: Iterable[str]) -> bool:
    """Return whether ``pattern`` searches one of ``names`` as the generated validator does; an invalid one, none.

    ``schema_pattern_finds`` decides: under ``--untrusted-input`` a name it leaves undecided counts as found.
    """
    return any(schema_pattern_finds(pattern, name, uncompiled=False) for name in names)


def _is_empty_property_schema(item: JsonSchemaObject, *, allowed_keywords: frozenset[str] = frozenset()) -> bool:
    if item.dynamicRef is not None or item.recursiveRef is not None:
        return False
    other_fields = item.model_fields_set - item.__metadata_only_fields__ - {"extras"} - allowed_keywords
    if other_fields:
        return False
    return not any(
        key not in item.__metadata_only_fields__ and key not in allowed_keywords and not key.startswith("x-")
        for key in item.extras
    )


def _get_conditional_property_values(item: JsonSchemaObject | bool | None) -> tuple[object, ...] | None:  # noqa: FBT001
    """Extract a presence predicate or literals without discarding property constraints.

    The literals are the values that ``const``, ``enum`` and ``type`` all admit: a ``const`` beside an ``enum`` is the
    value when the enum holds it. A property that admits no value never matches, so the predicate has none (None).
    """
    if item is None or item is True:
        return ()
    if not isinstance(item, JsonSchemaObject):
        return None
    declared = {
        keyword: values
        for keyword, values in (
            ("const", (item.extras["const"],) if "const" in item.extras else ()),
            ("enum", tuple(item.enum or ())),
        )
        if values
    }
    if not declared:
        return () if _is_empty_property_schema(item) else None
    if not _is_empty_property_schema(item, allowed_keywords=frozenset({"type", *declared})):
        return None
    first, *others = declared.values()
    values = tuple(intersect_enum_values(first, others[0]) if others else first)
    if item.type is not None:
        schema_types = admitted_types(declared_types(item.type))
        values = tuple(value for value in values if _json_value_admitted(schema_types, value))
    return values or None


class _PropertyNames(InputNames):
    """The raw input names of a property in the class that holds a rule; a class that joins the rule writes its own."""

    property_name: str

    @classmethod
    def of(cls, property_name: str, names: Iterable[str]) -> _PropertyNames:
        (made := cls(names)).property_name = property_name
        return made

    @override
    def __repr__(self) -> str:
        return stable_repr(tuple(self))


class _HolderNames(UserDict[str, InputNames]):
    """The raw input names of each property of the class that holds a rule, marked with the property."""


def _input_names(names_by_property: Mapping[str, tuple[str, ...]] | None, name: str) -> tuple[str, ...]:
    """Return the raw input names of a property, the property name itself where ``names_by_property`` has none."""
    if isinstance(names_by_property, _HolderNames):
        return names_by_property.get(name, _PropertyNames.of(name, (name,)))
    return (name,) if names_by_property is None else names_by_property.get(name, (name,))


def get_required_groups(
    parser: SchemaValidatorsHost, items: Sequence[JsonSchemaObject | bool]
) -> tuple[tuple[str, ...], ...]:
    if not items:
        return ()

    groups: list[tuple[str, ...]] = []
    for item in items:
        if not is_required_only_schema(item, parser):
            return ()
        groups.append(tuple(item.required))
    return tuple(groups)


def get_not_required_groups(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> tuple[tuple[str, ...], ...]:
    """Return the required-only property group `not` forbids, or an empty tuple."""
    not_schema = get_conditional_schema(parser, obj, "not")
    if not_schema is None or not is_required_only_schema(not_schema, parser, allow_empty=True):
        return ()
    return (tuple(not_schema.required),)


def _custom_helper_drops(parser: SchemaValidatorsHost, rule: object) -> bool:
    """Return whether ``rule``, a required-group check this release adds, is left out of the run, which warns.

    A run that writes its own schema runtime validation helper template (``--custom-template-dir``) gets what 0.106.0
    wrote: the template is written for those checks, which the generated part of the built-in helper cannot join. The
    warning names this line for every rule, so the parse shows it once (``parse_warnings_shown_once``).
    """
    if not rule or not _overrides_runtime_validation_helper(parser.custom_template_dir):
        return False
    warn(
        "The required-group checks of oneOf, anyOf and not inside if/then/else, of a site without a model of its own "
        "and of not with anyOf are not generated with a custom schema runtime validation helper template "
        f"({_SCHEMA_RUNTIME_VALIDATION_HELPERS_TEMPLATE_FILE_PATH} in --custom-template-dir): the template writes the "
        "checks of 0.106.0. Remove it to generate them.",
        stacklevel=1,
    )
    return True


def _not_groups(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> tuple[tuple[str, ...], ...]:
    """Return the property groups `not` forbids: its required-only group, or each member of its required-only anyOf.

    ``not: {anyOf: [{required: [a]}, {required: [b]}]}`` forbids ``a`` and forbids ``b``. Any other ``not`` gives none.
    """
    if groups := get_not_required_groups(parser, obj):
        return groups
    not_schema = get_conditional_schema(parser, obj, "not")
    if not isinstance(not_schema, JsonSchemaObject) or not _is_empty_property_schema(
        not_schema, allowed_keywords=frozenset({"anyOf", "type"})
    ):
        return ()
    groups = get_required_groups(parser, not_schema.anyOf) if _is_object_only_type(not_schema.type) else ()
    return () if _custom_helper_drops(parser, groups) else groups


def _group_rules(
    parser: SchemaValidatorsHost, source: JsonSchemaObject
) -> tuple[tuple[Literal["anyOf", "oneOf", "not"], _Groups], ...]:
    """Return the required-property group rules of the oneOf, anyOf and not of ``source``, by property names.

    An applicator is read whole or not at all: one member that is not a presence rule leaves it unchecked. One that
    joins the rules of several parts is read by its parts (``left_out_rules``).
    """
    return tuple(
        (keyword, groups)
        for keyword, groups in (
            ("oneOf", get_required_groups(parser, source.oneOf)),
            ("anyOf", get_required_groups(parser, source.anyOf)),
            ("not", _not_groups(parser, source)),
        )
        if groups and RULE_PARTS[keyword] not in source.extras
    )


def _branch_group_rules(
    parser: SchemaValidatorsHost, branch: JsonSchemaObject, *, reads_bounds: bool
) -> tuple[tuple[GroupKeyword, _Groups], ...]:
    """Return the group rules a then or else branch puts beside its own ``required``, by property names.

    They are the group rules of the branch and of the schemas that apply to its instance (``_bound_sources``: its allOf
    members, what a ``$ref`` names and the keywords beside one where they apply), and the ``required`` of those
    schemas. An if/then/else inside a branch is not read.
    """
    rules: list[tuple[GroupKeyword, _Groups]] = []
    for source in _bound_sources(parser, branch):
        if source is not branch and source.required:
            rules.append(("required", (tuple(source.required),)))
        rules.extend(groups := _group_rules(parser, source))
        note_rules(parser, source, read=dict(groups))
        if not _is_object_only_type(source.type) or not _is_empty_property_schema(
            source, allowed_keywords=_BRANCH_KEYWORDS.union(dict(groups)) - (set() if reads_bounds else {"properties"})
        ):
            note_rules(parser, branch, unread=("",))
    return tuple(dict.fromkeys(rules))


def has_required_group_validators(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> bool:
    return bool(
        get_required_groups(parser, obj.oneOf)
        or get_required_groups(parser, obj.anyOf)
        or get_not_required_groups(parser, obj)
    )


def get_conditional_schema(
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
    keyword: str,
) -> JsonSchemaObject | bool | None:
    """Return the schema of an applicator kept in extras, such as ``if``, which the schema graph validates once."""
    item = obj.extras.get(keyword)
    if isinstance(item, (JsonSchemaObject, bool)):
        return item
    if isinstance(item, dict):
        return _schema_refs.shared_object(parser, item, parser.SCHEMA_OBJECT_TYPE, partial(parser._schema_object, item))
    return None


def iter_conditional_branches(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> Iterator[JsonSchemaObject]:
    """Yield the ``then`` and ``else`` branches of ``obj`` that are schema objects."""
    for keyword in ("then", "else"):
        branch = get_conditional_schema(parser, obj, keyword)
        if isinstance(branch, JsonSchemaObject):
            yield branch


def has_conditional_validator(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> bool:
    """Return whether ``obj`` has a supported ``if`` and a ``then`` or ``else`` that requires properties."""
    return get_conditional_predicate(parser, obj) is not None and any(
        branch.required for branch in iter_conditional_branches(parser, obj)
    )


def has_schema_validator_constraints(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> bool:
    """Return whether ``obj`` has a required group, conditional, patternProperties or property-count rule."""
    return bool(
        has_required_group_validators(parser, obj)
        or has_conditional_validator(parser, obj)
        or parser._has_pattern_properties_validator(obj)
        or has_property_count_validator(parser, obj)
    )


def has_pattern_properties_validator(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> bool:
    return parser.generate_schema_validators and any(
        source.patternProperties for source in iter_schema_validation_sources(parser, obj)
    )


def has_core_schema_runtime_rules(runtime_validation: SchemaRuntimeValidation) -> bool:
    return bool(
        runtime_validation.pattern_properties
        or runtime_validation.required_groups
        or runtime_validation.conditional_required
        or runtime_validation.unique_items
        or runtime_validation.required_group_paths
    )


def has_property_count_validator(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> bool:
    sources = iter_property_count_validation_sources(parser, obj)
    return any(source.minProperties or source.maxProperties is not None for source in sources)


def get_property_count_rule(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> PropertyCountRule | None:
    cache_key = id(obj)
    if (cached := parser._property_count_rule_cache.get(cache_key)) is not None and cached[0] is obj:
        return cached[1]

    min_properties: int | None = None
    max_properties: int | None = None
    for source in iter_property_count_validation_sources(parser, obj, chained=True):
        match source.minProperties:
            case int() as source_minimum if source_minimum > 0:
                min_properties = source_minimum if min_properties is None else max(min_properties, source_minimum)
            case _:
                pass
        if (source_maximum := source.maxProperties) is not None:
            max_properties = source_maximum if max_properties is None else min(max_properties, source_maximum)
    rule = (
        PropertyCountRule(min_properties=min_properties, max_properties=max_properties)
        if min_properties is not None or max_properties is not None
        else None
    )
    parser._property_count_rule_cache[cache_key] = obj, rule
    return rule


def iter_property_count_validation_sources(
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
    visited_refs: frozenset[_TargetNode] = frozenset(),
    *,
    chained: bool = False,
) -> Iterator[JsonSchemaObject]:
    """Yield count constraints from allOf, preserving JSON Schema $ref siblings.

    A ``$ref`` member yields its own count keywords where its schema version applies the keywords beside a ``$ref``
    (``_ref_siblings_apply_to``), as the other source walkers do; without --read-schema-version-per-document in every
    version (row ``legacy-count-ref-member-as-written``). They are the sources of
    ``iter_scoped_schema_validation_sources`` under that row, with each such member yielded as written.
    """
    for source, _ in iter_scoped_schema_validation_sources(
        parser, obj, visited_refs, ref_siblings="as-written", sibling_yield="member", track_scope=False, chained=chained
    ):
        yield source


def should_parse_object_with_schema_validators(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> bool:
    """Return whether ``obj`` is parsed as an object model that carries schema validator rules."""
    if not parser.generate_schema_validators:
        return False
    if obj.patternProperties:
        return True
    if obj.properties and (has_required_group_validators(parser, obj) or has_property_count_validator(parser, obj)):
        return True
    has_conditional_properties = any(
        branch.properties or branch.patternProperties for branch in iter_conditional_branches(parser, obj)
    )
    return bool((obj.properties or has_conditional_properties) and has_conditional_validator(parser, obj))


def field_input_names(parser: SchemaValidatorsHost, field: DataModelFieldBase) -> tuple[str, ...]:
    names: list[str] = []

    def append_name(value: str | None) -> None:
        if value is not None and value not in names:
            names.append(value)

    if field.validation_aliases:
        for alias in field.validation_aliases:
            append_name(alias)
    elif field.use_serialization_alias:
        append_name(field_alias_generator_input_name(parser, field))
    else:
        append_name(field.alias)
        if field.alias is None:
            append_name(field_alias_generator_input_name(parser, field))
    if (
        field.use_serialization_alias
        or field.alias is None
        or parser.config.allow_population_by_field_name
        or parser.config.alias_generator
    ):
        append_name(field.name)
    return tuple(names)


def field_alias_generator_input_name(parser: SchemaValidatorsHost, field: DataModelFieldBase) -> str | None:
    if field.name is None or not isinstance(generator := parser.config.alias_generator, AliasGenerator):
        return None
    return generate_alias(generator.value, field.name, parser.target_python_version)


def get_input_names_by_property(
    parser: SchemaValidatorsHost,
    fields: Sequence[DataModelFieldBase],
    base_classes: Sequence[Reference],
) -> _HolderNames:
    extra_name = parser.data_model_type.TYPED_EXTRA_FIELD_NAME
    names_by_property = {
        property_name: field_input_names(parser, field)
        for field in fields
        if field.name != extra_name and (property_name := _field_source_name(field)) is not None
    }
    for base_class in base_classes:
        if isinstance(data_model := base_class.source, DataModel):
            for field in data_model.iter_all_fields():
                if field.name != extra_name and (property_name := _field_source_name(field)) is not None:
                    names_by_property.setdefault(property_name, field_input_names(parser, field))
            continue
        for schema, _, _ in _inherited_schemas.iter_inherited_schema_objects(parser, [base_class], frozenset()):
            for property_name in schema.properties or ():
                names_by_property.setdefault(property_name, (property_name,))
    return _HolderNames({name: _PropertyNames.of(name, names) for name, names in names_by_property.items()})


def required_group_input_names(
    groups: Sequence[Sequence[str]], names_by_property: Mapping[str, tuple[str, ...]]
) -> tuple[tuple[tuple[str, ...], ...], ...]:
    return tuple(tuple(_input_names(names_by_property, property_name) for property_name in group) for group in groups)


def iter_schema_validation_sources(
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
    visited_refs: frozenset[_TargetNode] = frozenset(),
    *,
    include_references: bool = True,
    sibling_yield: Literal["ref-less-copy", "applicator-copy"] = "ref-less-copy",
) -> Iterator[JsonSchemaObject]:
    for source, _ in iter_scoped_schema_validation_sources(
        parser, obj, visited_refs, include_references=include_references, sibling_yield=sibling_yield
    ):
        yield source


def _iter_all_of_reads(
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
    visited_refs: frozenset[_TargetNode],
    scope: str | None,
    *,
    include_references: bool,
    ref_siblings: Literal["as-written", "first-read"] | None,
    track_scope: bool,
) -> Iterator[tuple[JsonSchemaObject, frozenset[_TargetNode], str | None, bool]]:
    """Yield what the validator rules of ``obj`` read in its allOf, as (schema, visited refs, scope, is a target).

    In document order, each schema-object member, a ``$ref`` member only where ``ref_siblings`` reads the keywords
    beside its ``$ref`` (``_ref_siblings_apply_to`` with that row; None: always, its reader decides), then, with
    ``include_references``, the schema the ``$ref`` names unless the reference is mapped or visited
    (``unmapped_ref_target``); last, the rules the reading of the site left out (``left_out_rules``). A target is read
    after the reader consumed the member before it. With ``track_scope`` a target's scope is that of
    ``iter_scoped_schema_validation_sources``; without it a target keeps ``scope``.
    """
    for item in chain(obj.allOf, left_out_rules(obj)):
        if not isinstance(item, JsonSchemaObject):
            continue
        if not item.ref:
            yield item, visited_refs, scope, False
            continue
        if ref_siblings is None or parser._ref_siblings_apply_to(item, legacy=ref_siblings):
            yield item, visited_refs, scope, False
        if not include_references:
            continue
        target_scope = scope
        if track_scope:
            file_part = document_part(_schema_refs.ref_path(parser, item.ref))
            root_file = document_part(parser.model_resolver.resolve_ref("#"))
            target_scope = None if scope is None or scope else ("" if file_part == root_file else file_part)
        if (target := _schema_refs.unmapped_ref_target(parser, item.ref, visited_refs)) is not None:
            yield *target, target_scope, True


def iter_scoped_schema_validation_sources(
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
    visited_refs: frozenset[_TargetNode] = frozenset(),
    scope: str | None = "",
    *,
    include_references: bool = True,
    ref_siblings: Literal["as-written", "first-read"] = "first-read",
    sibling_yield: Literal["member", "ref-less-copy", "applicator-copy"] = "ref-less-copy",
    track_scope: bool = True,
    chained: bool = False,
) -> Iterator[tuple[JsonSchemaObject, str | None]]:
    """Yield the schema and its allOf sources with the document each was read from.

    The scope of a source is the file part of its resolved reference, ``""`` for the schema itself, and None
    when the document is not known: a reference followed inside another document resolves against the current
    one.

    The keywords beside an allOf ``$ref`` are read where ``ref_siblings`` applies them (``_iter_all_of_reads``), as
    ``sibling_yield`` says: ``ref-less-copy`` walks a copy of the member without its ``$ref`` and without following
    references where it has a keyword beside its ``$ref``; ``member`` yields the member as written (the property
    counts); row ``legacy-closing-ref-siblings-with-applicators`` (``applicator-copy``, what closes an allOf in
    ``parser/_all_of_values.py`` without ``--read-ref-siblings-in-closed-allof-members``) walks the copy only where the
    member has an applicator, ``if`` or a map keyword.
    Without ``track_scope`` every source keeps ``scope``.
    With ``chained`` the ``$ref`` of the schema itself, and of each schema a ``$ref`` names, counts as an allOf member:
    for the branches of an if, for patterns and for counts, which ``join_base_rules`` does not take from the bases.
    """
    yield obj, scope
    if chained and include_references and obj.ref:
        obj = obj.model_copy(update={"allOf": [parser._schema_object({"$ref": obj.ref}), *obj.allOf]})
    for node, node_visited_refs, node_scope, is_target in _iter_all_of_reads(
        parser,
        obj,
        visited_refs,
        scope,
        include_references=include_references,
        ref_siblings=ref_siblings,
        track_scope=track_scope,
    ):
        source, follows_references = node, include_references
        if node.ref and not is_target:
            if sibling_yield == "member":
                yield node, node_scope
                continue
            if node.model_fields_set == {"ref"}:
                continue
            has_sibling_constraints = (
                node.patternProperties
                or node.additionalProperties is not None
                or node.unevaluatedProperties is not None
            )
            if sibling_yield == "applicator-copy" and not (
                node.allOf or node.oneOf or node.anyOf or "if" in node.extras or has_sibling_constraints
            ):
                continue
            source, follows_references = node.model_copy(update={"ref": None}), False
        yield from iter_scoped_schema_validation_sources(
            parser,
            source,
            node_visited_refs,
            node_scope,
            include_references=follows_references,
            ref_siblings=ref_siblings,
            sibling_yield=sibling_yield,
            track_scope=track_scope,
            chained=chained,
        )


def schema_item_may_accept_container(
    parser: SchemaValidatorsHost,
    item: JsonSchemaObject | bool,  # noqa: FBT001
    container_type: Literal["array", "object"],
    visited_refs: frozenset[_TargetNode],
) -> bool:
    if isinstance(item, JsonSchemaObject):
        return schema_may_accept_container(parser, item, container_type, visited_refs)
    return item


def schema_literal_values(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> tuple[object, ...] | None:
    has_const = "const" in obj.extras and parser._features_at(obj).const_support
    const = obj.extras.get("const") if has_const else None
    has_enum = "enum" in obj.model_fields_set
    if not has_const and not has_enum:
        return None
    if not has_const:
        return tuple(obj.enum)
    if not has_enum or intersect_enum_values([const], obj.enum):
        return (const,)
    return ()


def schema_may_accept_container(
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
    container_type: Literal["array", "object"],
    visited_refs: frozenset[_TargetNode],
) -> bool:
    if obj.is_boolean_schema_false:
        return False
    if obj.ref:
        accepts = (target := _schema_refs.unmapped_ref_target(parser, obj.ref, visited_refs)) is None or (
            schema_may_accept_container(parser, target[0], container_type, target[1])
        )
        if not (accepts and reads_ref_siblings(parser, obj)):
            return accepts
    if (values := parser._schema_literal_values(obj)) is not None and not any(
        isinstance(value, list if container_type == "array" else dict) for value in values
    ):
        return False
    if obj.type is not None and container_type not in declared_types(obj.type):
        return False

    if any(not schema_item_may_accept_container(parser, item, container_type, visited_refs) for item in obj.allOf):
        return False
    return all(
        not items or any(schema_item_may_accept_container(parser, item, container_type, visited_refs) for item in items)
        for items in (obj.anyOf, obj.oneOf)
    )


def unique_items_path_container_type(path: UniqueItemsPath) -> Literal["array", "object"]:
    if not path:
        return "array"
    match path[0]:
        case None | int():
            return "array"
        case (marker, int()) if marker == UNIQUE_ITEMS_ARRAY_TAIL_PATH_STEP:
            return "array"
    return "object"


@dataclasses.dataclass(frozen=True)
class RuleScope:
    """What ``iter_path_rules`` reads of the holder besides the schema: its property input names and site owners.

    ``site_owners`` is None where the holder does not type the schema itself (a part of an allOf, a referenced schema,
    a property of an object model), else the objects whose map values the walk entered, which must not be models of
    their own either. ``holds_models`` is whether the type of the holder's field refers to a class; ``at_root`` that
    the holder is a root model, whose own input is a site too; ``type_only`` that its own holder may write its type in
    its place (``root_readings``), so it takes no rules of the sites type aliases stand for.
    """

    property_input_names: Mapping[str, tuple[str, ...]] | None = None
    site_owners: tuple[JsonSchemaObject, ...] | None = ()
    holds_models: bool = False
    at_root: bool = False
    type_only: bool = False

    def without_sites(self) -> RuleScope:
        return RuleScope(self.property_input_names, None)

    def entering(self, site_owners: tuple[JsonSchemaObject, ...] | None) -> RuleScope:
        return RuleScope(site_owners=site_owners, holds_models=self.holds_models, type_only=self.type_only)


HOLDER_SCOPE = RuleScope()
"""The scope of a schema the holder types itself, with no property input names."""


def get_union_path_branch_rules(
    parser: SchemaValidatorsHost,
    items: Sequence[JsonSchemaObject | bool],
    path: UniqueItemsPath,
    visited_refs: frozenset[_TargetNode],
    scope: RuleScope,
) -> tuple[list[tuple[JsonSchemaObject | bool, tuple[_PathRule, ...]]], list[_PathRule]]:
    """Collect ordered path rules produced by each union branch; ``scope`` as for ``iter_path_rules``."""
    branch_rules: list[tuple[JsonSchemaObject | bool, tuple[_PathRule, ...]]] = []
    candidates: list[_PathRule] = []
    for item in items:
        if item is False:
            continue
        if item is True:
            branch_rules.append((item, ()))
            continue
        branch = item
        rules = tuple(iter_path_rules(parser, branch, path, visited_refs, scope, include_properties=True))
        if (
            branch.ref
            and not parser.collapse_root_models
            and (target := _schema_refs.unmapped_ref_target(parser, branch.ref, visited_refs))
        ):
            rules = (
                *rules,
                *iter_path_rules(parser, target[0], path, target[1], scope.without_sites(), include_properties=True),
            )
        branch_rules.append((branch, rules))
        candidates.extend(rule for rule in rules if rule not in candidates)
    return branch_rules, candidates


def iter_union_path_rules(
    parser: SchemaValidatorsHost,
    items: Sequence[JsonSchemaObject | bool],
    path: UniqueItemsPath,
    visited_refs: frozenset[_TargetNode],
    scope: RuleScope = HOLDER_SCOPE,
) -> Iterator[_PathRule]:
    """Yield paths unconditionally required by every shape-compatible union branch.

    The constants of the union itself are one rule over the values of every branch (``_union_constant_values``). A
    group rule set at the union's own path checks an object, so every branch that may accept an object must hold it.
    """
    branch_rules, candidates = get_union_path_branch_rules(parser, items, path, visited_refs, scope)

    for candidate in candidates:
        relative_path = candidate.path[len(path) :]
        if isinstance(candidate, ConstantTypesRule) and not relative_path:
            continue
        container_type = (
            "object"
            if isinstance(candidate, RequiredGroupsPathRule) and not relative_path
            else unique_items_path_container_type(relative_path)
        )
        for branch, rules in branch_rules:
            if not schema_item_may_accept_container(parser, branch, container_type, visited_refs):
                continue
            if candidate not in rules:
                break
        else:
            yield candidate
    if rule := _constant_types_rule(path, _union_constant_values(parser, items, visited_refs)):
        yield rule


def _rule_literal_values(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> tuple[object, ...] | None:
    """Return the const or enum values a constant rule checks; ``--ignore-enum-constraints`` leaves out the enum."""
    if not parser.ignore_enum_constraints:
        return parser._schema_literal_values(obj)
    if "const" in obj.extras and parser._features_at(obj).const_support:
        return (obj.extras["const"],)
    return None


def _ref_constant_values(
    parser: SchemaValidatorsHost, obj: JsonSchemaObject, visited_refs: frozenset[_TargetNode]
) -> tuple[object, ...] | None:
    """Return the const or enum values of the schema ``obj`` references, through references to references.

    Each referring schema object is read once in a parse (``_ref_constant_values_cache``).
    """
    if not obj.ref:
        return None
    if (cached := parser._ref_constant_values_cache.get(id(obj))) is not None and cached[0] is obj:
        return cached[1]
    values = None
    if (target := _schema_refs.unmapped_ref_target(parser, obj.ref, visited_refs)) is not None:
        values = _rule_literal_values(parser, target[0])
        if values is None:
            values = _ref_constant_values(parser, target[0], target[1])
    parser._ref_constant_values_cache[id(obj)] = obj, values
    return values


def _union_constant_values(
    parser: SchemaValidatorsHost, items: Sequence[JsonSchemaObject | bool], visited_refs: frozenset[_TargetNode]
) -> tuple[object, ...]:
    """Return the const and enum values of a union's branches, none where a branch may hold any boolean or number.

    A branch whose ``type`` admits neither a boolean nor a number, such as ``null``, holds none of them.
    """
    values: list[object] = []
    for item in items:
        if item is False:
            continue
        if item is True:
            return ()
        if (item_values := _rule_literal_values(parser, item)) is not None or (
            item_values := _ref_constant_values(parser, item, visited_refs)
        ) is not None:
            values.extend(item_values)
        elif item.ref or item.type is None or admitted_types(declared_types(item.type)) & _CONSTANT_TYPES:
            return ()
    return tuple(values)


def _same_json_value(value: object, other: object) -> bool:
    return isinstance(value, bool) is isinstance(other, bool) and value == other


def _constant_types_rule(path: UniqueItemsPath, values: Iterable[object]) -> ConstantTypesRule | None:
    """Return the rule that rejects the other JSON type for ``values``, None where Python conflates none of them.

    It keeps the booleans and the numbers equal to one (``conditional_value_uses_json_equality``) and is written only
    where one of them has no value of the other type equal to it: ``[1, true]`` admits both ``1`` and ``true``.
    """
    kept: list[bool | float] = []
    for value in values:
        if (
            isinstance(value, int | float)
            and conditional_value_uses_json_equality(value)
            and not any(_same_json_value(value, other) for other in kept)
        ):
            kept.append(value)
    if all(any(value == other and not _same_json_value(value, other) for other in kept) for value in kept):
        return None
    return ConstantTypesRule(path=path, values=tuple(kept))


def get_common_executable_unique_items_paths(
    parser: SchemaValidatorsHost,
    data_types: Sequence[DataType],
    path: UniqueItemsPath,
    *,
    filter_array_branches: bool = True,
) -> set[UniqueItemsPath]:
    executable_data_types = (
        tuple(data_type for data_type in data_types if data_type_may_accept_array(parser, data_type))
        if filter_array_branches
        else data_types
    )
    if not executable_data_types:
        return set()
    common_paths = get_executable_unique_items_paths(parser, executable_data_types[0], path)
    for data_type in executable_data_types[1:]:
        common_paths.intersection_update(get_executable_unique_items_paths(parser, data_type, path))
        if not common_paths:
            return common_paths
    return common_paths


def data_type_may_accept_array(
    parser: SchemaValidatorsHost,
    data_type: DataType,
    visited: frozenset[int] = frozenset(),
) -> bool:
    data_type_id = id(data_type)
    if data_type_id in visited:
        return False
    visited |= {data_type_id}

    match data_type:
        case DataType() if data_type in ARRAYS:
            return True
        case DataType(reference=reference) if reference is not None and isinstance(reference.source, DataModel):
            source = reference.source
            return bool(
                source.IS_ROOT_MODEL
                and source.fields
                and data_type_may_accept_array(parser, source.fields[0].data_type, visited)
            )
        case DataType(data_types=data_types) if data_types:
            return any(data_type_may_accept_array(parser, child, visited) for child in data_types)
        case DataType(type="None" | "str" | "int" | "float" | "bool" | "bytes"):
            return False
        case _:
            pass
    return True


def get_executable_unique_items_paths(  # noqa: PLR0911
    parser: SchemaValidatorsHost,
    data_type: DataType,
    path: UniqueItemsPath,
) -> set[UniqueItemsPath]:
    if data_type.reference and isinstance(data_type.reference.source, DataModel):
        source = data_type.reference.source
        runtime_validation = source.schema_runtime_validation
        if not _is_internal_schema_runtime_validation(runtime_validation):
            runtime_validation = parser.extra_template_data[data_type.reference.path].get("schema_runtime_validation")
        if (
            not source.is_alias
            and source.SUPPORTS_SCHEMA_RUNTIME_VALIDATION
            and isinstance(runtime_validation, SchemaRuntimeValidation)
            and _is_internal_schema_runtime_validation(runtime_validation)
        ):
            if parser.collapse_root_models and source.IS_ROOT_MODEL:
                return set()
            return {(*path, *rule.path) for rule in runtime_validation.unique_items}

    match data_type:
        case DataType() if data_type in ITEM_CONTAINERS:
            return get_common_executable_unique_items_paths(
                parser, data_type.data_types, (*path, None), filter_array_branches=False
            )
        case DataType(is_tuple=True, tuple_item_count=int() as item_count):
            owned_paths = cast("set[UniqueItemsPath]", set())
            for index, child in enumerate(data_type.data_types[:item_count]):
                owned_paths.update(get_executable_unique_items_paths(parser, child, (*path, index)))
            return owned_paths
        case DataType(is_tuple=True):
            return get_common_executable_unique_items_paths(
                parser, data_type.data_types, (*path, None), filter_array_branches=False
            )
        case DataType() if data_type in MAPPINGS:
            return get_common_executable_unique_items_paths(
                parser,
                data_type.data_types,
                (*path, UNIQUE_ITEMS_MAPPING_VALUES_PATH_STEP),
                filter_array_branches=False,
            )
        case _:
            pass
    return get_common_executable_unique_items_paths(parser, data_type.data_types, path)


def _model_input_names(parser: SchemaValidatorsHost, model: DataModel) -> dict[str, tuple[str, ...]]:
    """Return the raw input names of each property the fields of ``model`` and its bases declare."""
    return {
        property_name: field_input_names(parser, field)
        for field in {field.name: field for field in model.iter_all_fields()}.values()
        if (property_name := _field_source_name(field)) is not None
    }


def _with_input_names(part: object, names: Mapping[str, tuple[str, ...]]) -> object:
    """Return a rule, or a part of one, with the input names of its properties in ``names`` before those it has."""
    if isinstance(part, _PropertyNames):
        return _PropertyNames.of(part.property_name, dict.fromkeys((*names.get(part.property_name, ()), *part)))
    if isinstance(part, tuple):
        return tuple(_with_input_names(item, names) for item in part)
    if not dataclasses.is_dataclass(part) or isinstance(part, type):
        return part
    fields = [field.name for field in dataclasses.fields(part) if field.init]
    return dataclasses.replace(part, **{name: _with_input_names(getattr(part, name), names) for name in fields})


def join_base_rules(parser: SchemaValidatorsHost, modules: Sequence[Sequence[DataModel]]) -> None:
    """Make each class check the rules its bases check, by the input names the class takes.

    The rules the parse derives from an allOf stay: a variant and a class split from a union have no base for them.
    A class reads the first table of a kind in its method order by the first validator of the kind, that of a core
    helper, which stands behind the last class of its module and holds the tables it knows empty. So a class writes a
    table where the one it reads lacks a row of a base or names a property otherwise, and where that helper hides it
    or does not know it (``taught``). The helper of a base learns to read a union in a ``contains`` too, since it may be
    the one that reads the table. It brings no helper or validator, and the classes under one with a base outside the
    run get no table of a kind they have none of (``kept``): each could hide a table. patternProperties know the names
    of one class only.
    """
    walked = _walk_bases_first(chain.from_iterable(modules))
    own = {_model_key_of_model(model): _written_tables(model.schema_runtime_validation) for model in walked}
    if not any(own.values()):
        return
    module_of = {_model_key_of_model(model): index for index, models in enumerate(modules) for model in models}
    helpers: dict[ModelKey, int | None] = {}
    known: dict[tuple[int | None, str | None], set[_RuleTable]] = {}
    for key, tables in own.items():
        for table in tables:
            known.setdefault((module_of.get(key), _CORE_TABLES.get(table[0])), set()).add(table)
            if table[0] != "constant_types":
                helpers[key] = module_of.get(key)
    orders = [linearize_data_models([model]) for model in walked]
    kept = {
        _model_key_of_model(model)
        for order in orders
        if len({tuple(base.import_ for base in item.base_classes if base.import_) for item in order} - {()}) > 1
        for model in order
    }
    written, taught, wanted = ({key: dict(tables) for key, tables in own.items()} for _ in range(3))

    def join(model: DataModel, keys: list[ModelKey]) -> None:
        read = ChainMap(*(written[key] for key in keys))
        names = _model_input_names(parser, model) if read else {}
        for table in (table for table in read if table[0] != "pattern_properties"):
            replaces = getattr(model.schema_runtime_validation, f"replace_{table[0]}", False)
            bases = [] if replaces else map(_model_key_of_model, _find_base_classes(model))
            by_key: dict[object, object] = {}
            for row in chain(read[table], *(wanted[base].get(table, ()) for base in bases)):
                by_key.setdefault(_rule_key(row), _with_input_names(row, names))
            rows = wanted[keys[0]][table] = [*by_key.values()]
            unions = [row for row in rows if isinstance(row, ContainsRule) and row.has_unions]
            for key in (key for key in keys[1:] if unions and table in own[key]):
                taught[key][table] = [*taught[key][table], *unions]
            validator = _CORE_TABLES.get(table[0])
            last = {helpers[key]: key for key in keys if validator and known.get((helpers.get(key, -1), validator))}
            reader = min(last.values(), key=keys.index, default=keys[-1])
            tables = known[helpers[reader], validator] if validator else {table}
            before = ChainMap(*(written[key] for key in keys[: keys.index(reader) + 1]))
            if (keys[0] in kept and table not in own[keys[0]]) or (table in tables and rows == before.get(table)):
                continue
            written[keys[0]][table] = rows
            if validator:
                tables.add(table)
                taught[reader][table] = [*taught[reader].get(table, ()), *rows]

    for order in orders:
        join(order[0], [*map(_model_key_of_model, order)])
    store = parser._graph_builder
    for model in walked:
        key = _model_key_of_model(model)
        if written[key] == own[key] == taught[key]:
            continue
        rules = model.schema_runtime_validation or _record_pattern_matcher(
            _make_internal_schema_runtime_validation(), matches_with_pydantic_core=parser.untrusted_input
        )
        store.set_schema_rules(model, _with_tables(rules, written[key]), _with_tables(rules, taught[key]))
        store.add_model_import(model, IMPORT_ANY)
        store.add_model_import(model, IMPORT_CLASSVAR)


def _holds_models(parser: SchemaValidatorsHost, data_type: DataType | None, seen: frozenset[int] = frozenset()) -> bool:
    """Return whether ``data_type``, the type of a holder's field, refers to a class, whatever composed it.

    A type alias or root model counts as one, but ``--keep-constraints-of-items-and-map-values``, which writes some for
    the values of a map, reads the type it holds: a string or a map takes no field names.
    """
    return data_type is not None and any(
        not parser.config.keep_constraints_of_items_and_map_values
        or (held := _held_model(member)) is None
        or (id(held) not in seen and _holds_models(parser, held.fields[0].data_type, seen | {id(held)}))
        for member in data_type.all_data_types
        if member.reference
    )


def _map_owners(
    site_owners: tuple[JsonSchemaObject, ...] | None, obj: JsonSchemaObject, path: UniqueItemsPath
) -> tuple[JsonSchemaObject, ...] | None:
    """Return the site owners of the map values of ``obj``, which ``obj`` joins unless it is the holder's own input."""
    return site_owners if site_owners is None or not path else (*site_owners, obj)


def _site_group_rules(
    parser: SchemaValidatorsHost,
    site: JsonSchemaObject,
    path: UniqueItemsPath,
    site_owners: tuple[JsonSchemaObject, ...],
    scope: RuleScope,
) -> RequiredGroupsPathRule | None:
    """Return the group rules a site of which no model is built hands its holder at ``path``, None for none.

    No model is built of the site (a schema validator rule or a field of its own keeps a site a model, which checks
    its rules itself), nor of an object whose map values hold it. The site is a ``$ref`` beside keywords its draft
    applies, an allOf whose ``$ref`` members name one schema, or a schema with no ``$ref`` that declares no
    properties or patternProperties (written as a mapping, ``Any`` or a root model of either). The rules are those of
    its parts besides the ``$ref`` (``iter_schema_validation_sources`` without references): their ``required`` names
    the referenced schema does not require already, their oneOf, anyOf and not groups and their if/then/else group
    rules, by the input names of the class where its model is built already, else by JSON names; for a ``$ref`` site,
    or one whose holder field refers to classes (``holds_models``: a union of models, however composed), none then
    where an option lets a class take its field names (--allow-population-by-field-name, an alias generator,
    serialization aliases: ``field_input_names``).
    """
    refs = (site.ref,) if site.ref else tuple(_inherited_schemas.iter_allof_refs(parser, site)) if site.allOf else ()
    if (site.ref and not reads_ref_siblings(parser, site)) or len(
        ref_paths := {_schema_refs.ref_path(parser, ref) for ref in refs}
    ) > 1:
        return None
    sources = list(iter_schema_validation_sources(parser, site, include_references=False))
    if not any(
        source.required or _group_rules(parser, source) or get_conditional_predicate(parser, source)
        for source in sources
    ) or any(_builds_model(parser, schema, aliases=scope.type_only) for schema in (site, *site_owners)):
        return None
    ref_path = ref_paths.pop() if ref_paths else None
    if ref_path is None and any(source.properties or source.patternProperties for source in sources):
        return None
    if (
        ref_path is not None
        and (reference := parser.model_resolver.references.get(ref_path)) is not None
        and isinstance(model := reference.source, DataModel)
    ):
        names_by_property = _model_input_names(parser, model)
    elif (ref_path is not None or scope.holds_models) and (
        parser.config.allow_population_by_field_name
        or parser.config.alias_generator
        or parser.config.use_serialization_alias
    ):
        warn(
            f"The required-group checks of the site at {site.schema_location or 'the root'} are not generated with "
            "--allow-population-by-field-name, an alias generator or --use-serialization-alias: the classes of its "
            "type take field names the check could not tell from the schema's.",
            stacklevel=1,
        )
        return None
    else:
        names_by_property = {}
    base_required = (
        frozenset()
        if ref_path is None or parser._resolve_external_ref_mapping(refs[0]) is not None
        else _inherited_schemas.required_names_at(parser, ref_path)
    )
    group_rules: list[tuple[GroupKeyword, _Groups]] = []
    conditional_rules: list[ConditionalGroupRules] = []
    for source in sources:
        if not parser.force_optional_for_required_fields and (
            required := tuple(name for name in source.required if name not in base_required)
        ):
            group_rules.append(("required", (required,)))
        group_rules.extend(groups := _group_rules(parser, source))
        note_rules(parser, source, read=dict(groups))
        if conditional := _conditional_group_rules(parser, source, names_by_property, own_required=True):
            _add_rule(parser, conditional_rules, conditional)
    if not group_rules and not conditional_rules:
        return None
    return RequiredGroupsPathRule(
        path=path,
        group_rules=tuple(
            (keyword, required_group_input_names(groups, names_by_property))
            for keyword, groups in dict.fromkeys(group_rules)
        ),
        conditional_rules=tuple(conditional_rules),
    )


def _builds_model(parser: SchemaValidatorsHost, schema: JsonSchemaObject, *, aliases: bool) -> bool:
    """Return whether a model is built from ``schema``: one records its location; True where it has none.

    A type alias checks nothing, so it is no such model unless ``aliases`` counts it.
    """
    return (location := schema.schema_location) is None or any(
        location_of(model.reference) == location and (aliases or not model.is_alias) for model in parser.results
    )


def iter_path_rules(  # noqa: PLR0912
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
    path: UniqueItemsPath,
    visited_refs: frozenset[_TargetNode] = frozenset(),
    scope: RuleScope = HOLDER_SCOPE,
    *,
    include_properties: bool = False,
) -> Iterator[_PathRule]:
    """Yield the compact path rules required by all applicable union branches.

    A ``uniqueItems`` array yields a ``UniqueItemsRule``, a ``contains`` the matcher reads a ``ContainsRule``
    (``_contains_rule``), and a const or enum a ``ConstantTypesRule``, also that of a schema it references: an Enum
    class cannot check it. At a path other than the holder's own input, a site of which no model is built yields
    its group rules (``_site_group_rules``) while the ``scope`` has site owners.
    """
    if (
        (site_owners := scope.site_owners) is not None
        and (path or scope.at_root)
        and (site_rule := _site_group_rules(parser, obj, path, site_owners, scope))
        and not _custom_helper_drops(parser, site_rule)
    ):
        yield site_rule
    if obj.ref:
        if parser.collapse_root_models and (target := _schema_refs.unmapped_ref_target(parser, obj.ref, visited_refs)):
            yield from iter_path_rules(
                parser, target[0], path, target[1], scope.without_sites(), include_properties=include_properties
            )
        elif (values := _ref_constant_values(parser, obj, visited_refs)) and (
            rule := _constant_types_rule(path, values)
        ):
            yield rule
        if not reads_ref_siblings(parser, obj):
            for left_out in left_out_rules(obj):
                yield from iter_path_rules(parser, left_out, path, visited_refs, scope.without_sites())
            return
    if obj.uniqueItems is True:
        yield UniqueItemsRule(path=path)
    if "contains" in obj.extras and (contains_rule := _contains_rule(parser, obj, path)) is not None:
        yield contains_rule
    if (
        (obj.enum or "const" in obj.extras)
        and (values := _rule_literal_values(parser, obj))
        and (rule := _constant_types_rule(path, values))
    ):
        yield rule

    for node, node_visited_refs, _, _ in _iter_all_of_reads(
        parser, obj, visited_refs, "", include_references=True, ref_siblings=None, track_scope=False
    ):
        yield from iter_path_rules(
            parser, node, path, node_visited_refs, scope.without_sites(), include_properties=include_properties
        )

    for members in (obj.anyOf, obj.oneOf):
        if members:
            yield from iter_union_path_rules(parser, members, path, visited_refs, scope)

    if include_properties:
        for property_name, property_schema in (obj.properties or {}).items():
            if isinstance(property_schema, JsonSchemaObject):
                yield from iter_path_rules(
                    parser,
                    property_schema,
                    (*path, _input_names(scope.property_input_names, property_name)),
                    visited_refs,
                    RuleScope(site_owners=None),
                    include_properties=True,
                )

    def descend(
        child: JsonSchemaObject, step: UniqueItemsPathStep, owners: tuple[JsonSchemaObject, ...] | None
    ) -> Iterator[_PathRule]:
        return iter_path_rules(
            parser, child, (*path, step), visited_refs, scope.entering(owners), include_properties=include_properties
        )

    map_owners = _map_owners(site_owners, obj, path)
    prefix_items = parser._features_at(obj).prefix_items
    if isinstance(obj.items, JsonSchemaObject):
        items_path_step: UniqueItemsPathStep = (
            (UNIQUE_ITEMS_ARRAY_TAIL_PATH_STEP, len(obj.prefixItems)) if prefix_items and obj.prefixItems else None
        )
        yield from descend(obj.items, items_path_step, site_owners)
    for index, item in chain(
        enumerate(obj.items if isinstance(obj.items, list) else ()),
        enumerate((obj.prefixItems or ()) if prefix_items else ()),
    ):
        if isinstance(item, JsonSchemaObject):
            yield from descend(item, index, site_owners)

    if not prefix_items and isinstance(obj.additionalItems, JsonSchemaObject) and isinstance(obj.items, list):
        yield from descend(obj.additionalItems, (UNIQUE_ITEMS_ARRAY_TAIL_PATH_STEP, len(obj.items)), map_owners)

    for pattern, item in (obj.patternProperties or {}).items():
        if isinstance(item, JsonSchemaObject):
            yield from descend(item, (UNIQUE_ITEMS_MAPPING_PATTERN_VALUES_PATH_STEP, pattern, None), map_owners)

    if isinstance(obj.additionalProperties, JsonSchemaObject):
        additional_path_step: UniqueItemsPathStep = (
            (
                UNIQUE_ITEMS_MAPPING_ADDITIONAL_VALUES_PATH_STEP,
                tuple(_input_names(scope.property_input_names, name) for name in obj.properties or {}),
                tuple(obj.patternProperties or {}),
            )
            if obj.properties or obj.patternProperties
            else UNIQUE_ITEMS_MAPPING_VALUES_PATH_STEP
        )
        yield from descend(obj.additionalProperties, additional_path_step, map_owners)


def _contains_rule(parser: SchemaValidatorsHost, obj: JsonSchemaObject, path: UniqueItemsPath) -> ContainsRule | None:
    """Return the count check of the ``contains`` of ``obj``, None where no count is set or the matcher reads none.

    A boolean ``contains`` and one that matches every item give item counts instead
    (``_get_array_items_constraints``); the counts are read by the one reader (``get_contains_count_constraints``,
    in the version ``_features_at`` reads). One that joins those of several parts is read by its parts. The matcher
    reads no anyOf, oneOf and not under --no-alias and --use-serialization-alias, where a class takes names a path does
    not hold, nor with a helper of the user or, for the bases of --external-ref-mapping, of another run, nor beside a
    ``$ref`` whose keywords the draft drops (``drops_siblings``): a missing part of a ``not`` refuses allowed lists.
    """
    if RULE_PARTS["contains"] in obj.extras:
        return None
    matchers = _SchemaMatchers(parser, obj, _RULE_KEYWORDS["contains"])
    min_contains, max_contains = _value_keywords.get_contains_count_constraints(
        obj, counts_defined=matchers.features.contains_counts
    )
    if (
        _value_keywords.contains_matches_every_item(parser, obj)
        or (min_contains is None and max_contains is None)
        or (contains := get_conditional_schema(parser, obj, "contains")) is None
    ):
        note_rules(parser, obj, read=("contains",))
        return None
    config = parser.config
    unread = config.no_alias or config.use_serialization_alias or config.external_ref_mapping
    if not unread and not _overrides_runtime_validation_helper(parser.custom_template_dir):
        matchers.keywords |= _CONTAINS_UNION_KEYWORDS
    if not isinstance(matcher := matchers.read(schema=contains), tuple):
        return None
    rule = ContainsRule(
        path=path,
        matcher=matcher,
        min_contains=min_contains,
        max_contains=max_contains,
        refs=tuple(matchers.targets),
        schema_location=obj.schema_location,
    )
    if not rule.has_unions:
        note_rules(parser, obj, read=("contains",))
    return None if rule.has_unions and matchers.drops_siblings else rule


def _holds_names(value: object) -> bool:
    """Return whether a constant in ``value`` is or holds an object with a key."""
    if isinstance(value, dict):
        return bool(value)
    return isinstance(value, (list, tuple)) and any(map(_holds_names, value))


class _SchemaMatchers:
    """Reads the schemas of one rule as the matchers its generated check runs: nested (keyword, value) pairs.

    ``keywords`` are those the rule may read (``_RULE_KEYWORDS``) and ``features`` those of the draft of ``holder``. A
    ``("$ref", index)`` pair names ``targets[index]``, the matcher of a ``$ref`` target, in the order they are first
    read; ``indexes`` finds it by schema graph node, so that a target read twice, or by itself, is built once.
    ``drops_siblings``: the keywords beside a ``$ref`` apply in the parsed document, but not in the draft that reads it.
    With ``whole``, as for the conditions of a class, no such ``$ref`` is read. The ``names`` of a reader are the
    property names that key the value also under ``--allow-population-by-field-name``: the input of a class has the
    names of its fields without another name, a value inside a property none, so a target may be read once for each.
    """

    def __init__(self, parser: SchemaValidatorsHost, holder: JsonSchemaObject, keywords: frozenset[str]) -> None:
        self.parser = parser
        self.features = parser._features_at(holder)
        self.keywords = keywords
        self.targets: list[ContainsMatcher | bool] = []
        self.indexes: dict[tuple[_TargetNode, bool], int] = {}
        self.drops_siblings = False
        self.whole = False

    def read(
        self, *, schema: JsonSchemaObject | bool, in_resource: bool = False, names: AbstractSet[str] = frozenset()
    ) -> ContainsMatcher | bool | None:
        """Return the matcher of ``schema``, None where the rule cannot check it, or a schema in it, exactly.

        That is so where it writes a keyword beyond ``keywords`` or a value no pair holds. A boolean schema is itself,
        also the ``false`` a ``$ref`` loads; the ``true`` it loads is an empty schema, whose matcher has no pair and
        matches every value. The keywords beside a ``$ref`` join it where the draft applies them. ``in_resource``: the
        schema is in a subschema with its own ``$id``.
        """
        if isinstance(schema, bool):
            return schema
        if schema.is_boolean_schema_false:
            return False
        in_resource = in_resource or schema.id is not None
        target: ContainsMatcher = ()
        if schema.ref:
            if (index := self._target_index(schema.ref, in_resource=in_resource, names=names)) is None:
                return None
            target = (("$ref", index),)
            if not reads_ref_siblings(self.parser, schema):
                drops_siblings = reads_ref_siblings(
                    self.parser, schema, legacy="parsed-document"
                ) and not _is_empty_property_schema(schema, allowed_keywords=frozenset({"ref"}))
                self.drops_siblings |= drops_siblings
                return None if drops_siblings and self.whole else target
        if (
            not _is_empty_property_schema(schema, allowed_keywords=self.keywords)
            or (values := self._value_pairs(schema)) is None
            or (objects := self._object_pairs(schema, in_resource=in_resource, names=names)) is None
        ):
            return None
        return (*target, *values, *objects)

    def _value_pairs(self, schema: JsonSchemaObject) -> ContainsMatcher | None:
        """Return the pairs of the keywords without subschemas, None where one has no exact pair.

        Those are a const the draft does not define, an enum that ``--ignore-enum-constraints`` drops, a pattern
        Python's ``re`` rejects and a ``multipleOf`` that is no integer (float division and the mathematical multiple
        disagree). An integral ``multipleOf`` is the integer it spells. With ``whole``, a constant that holds the names
        of an object has none under ``--allow-population-by-field-name``, which lets the value spell them otherwise.
        """
        matcher: list[tuple[str, object]] = []
        if schema.type is not None:
            matcher.append(("type", declared_types(schema.type)))
        if "const" in schema.extras:
            if not self.features.const_support:
                return None
            matcher.append(("const", schema.extras["const"]))
        if "enum" in schema.model_fields_set:
            if self.parser.ignore_enum_constraints:
                return None
            matcher.append(("enum", tuple(schema.enum)))
        if schema.pattern is not None and python_rejects(schema.pattern):
            return None
        for keyword, value in _constraint_values(
            schema, (*STRING_KEYWORD_ORDER, *_BOUND_KEYWORDS, "multipleOf"), as_numbers=True
        ).items():
            if keyword == "multipleOf" and isinstance(value, float):
                if not value.is_integer():
                    return None
                matcher.append((keyword, int(value)))
            else:
                matcher.append((keyword, value))
        by_field_name = self.whole and self.parser.config.allow_population_by_field_name
        return None if by_field_name and _holds_names(matcher) else tuple(matcher)

    def _object_pairs(
        self, schema: JsonSchemaObject, *, in_resource: bool, names: AbstractSet[str]
    ) -> ContainsMatcher | None:
        """Return the pairs of the object keywords and ``allOf``, None where a subschema has no exact matcher.

        ``properties`` has a matcher per name, ``additionalProperties`` the names of the same schema's ``properties``
        and the matcher of the other keys, and ``allOf``, ``anyOf``, ``oneOf`` and ``not`` a matcher per member. Under
        ``--allow-population-by-field-name`` a value may be keyed by field names, so a schema that reads property names
        (``required``, ``properties``) beyond ``names`` gives None.
        """
        written = {*schema.required, *(schema.properties or ())}
        if self.parser.config.allow_population_by_field_name and not written <= names:
            return None
        inside = partial(self.read, in_resource=in_resource)
        read = partial(inside, names=names)
        properties = tuple((name, inside(schema=subschema)) for name, subschema in (schema.properties or {}).items())
        additional = True if schema.additionalProperties is None else inside(schema=schema.additionalProperties)
        negated = get_conditional_schema(self.parser, schema, "not")
        groups = {"allOf": schema.allOf, "anyOf": schema.anyOf, "oneOf": schema.oneOf, "not": [negated]}
        members = {key: tuple(read(schema=item) for item in group if item is not None) for key, group in groups.items()}
        if any(matcher is None for matcher in chain(dict(properties).values(), [additional], *members.values())):
            return None
        return tuple(
            (keyword, value)
            for keyword, value, present in (
                ("required", tuple(schema.required), bool(schema.required)),
                ("properties", properties, bool(properties)),
                ("additionalProperties", (tuple(schema.properties or ()), additional), additional is not True),
                ("minProperties", schema.minProperties, schema.minProperties is not None),
                ("maxProperties", schema.maxProperties, schema.maxProperties is not None),
                *((keyword, matchers, bool(matchers)) for keyword, matchers in members.items()),
            )
            if present
        )

    def _target_index(self, ref: str, *, in_resource: bool, names: AbstractSet[str]) -> int | None:
        """Return the index in ``targets`` of the target of a local ``ref``, None where it has no exact matcher.

        Nor has a target in a document other than that of ``ref``, or a ``ref`` in a subschema with its own ``$id``,
        which names that resource. The index is taken before the target is read: a reference inside itself takes it.
        """
        parser = self.parser
        if in_resource or _schema_refs.get_ref_type(ref) != _schema_refs.JSONReference.LOCAL:
            return None
        key = _schema_refs.key_node(parser, _schema_refs.ref_path(parser, ref)), bool(names)
        if (index := self.indexes.get(key)) is None:
            index = self.indexes[key] = len(self.targets)
            self.targets.append(())
            if (matcher := self.read(schema=_schema_refs.load_ref_schema_object(parser, ref), names=names)) is None:
                del self.targets[index:]
                self.indexes = {key: at for key, at in self.indexes.items() if at < index}
                return None
            self.targets[index] = matcher
        return index


def add_path_rules_validator(
    parser: SchemaValidatorsHost,
    reference_path: str,
    obj: JsonSchemaObject,
    fields: Sequence[DataModelFieldBase],
    base_classes: Sequence[Reference],
    *,
    is_root_model: bool,
    type_only: bool = False,
) -> None:
    """Register the ``uniqueItems`` and the constant checks as compact paths through raw input data.

    The constant checks are not left to the models a path reaches, as uniqueItems checks are: an Enum class has none.
    ``type_only`` is that of the ``RuleScope``.
    """
    rules: list[_PathRule] = []
    replaced_kinds: set[type[_PathRule]] = set()

    def is_owned_path(unique_items_path: UniqueItemsPath, owned_paths: set[UniqueItemsPath]) -> bool:
        if unique_items_path in owned_paths:
            return True
        for owned_path in owned_paths:
            if len(unique_items_path) != len(owned_path):
                continue
            for path_step, owned_step in zip(unique_items_path, owned_path, strict=True):
                if path_step == owned_step:
                    continue
                match path_step, owned_step:
                    case (
                        (marker, tuple(), tuple() as patterns),
                        (owned_marker, tuple(), tuple() as owned_patterns),
                    ) if (
                        marker == UNIQUE_ITEMS_MAPPING_ADDITIONAL_VALUES_PATH_STEP
                        and owned_marker == UNIQUE_ITEMS_MAPPING_ADDITIONAL_VALUES_PATH_STEP
                        and patterns == owned_patterns
                    ):
                        continue
                break
            else:
                return True
        return False

    def get_data_type_property_input_names(data_type: DataType) -> dict[str, tuple[str, ...]] | None:
        if data_type.reference and isinstance(data_type.reference.source, DataModel):
            return _model_input_names(parser, data_type.reference.source)
        return None

    def add_rules(
        schema: JsonSchemaObject,
        path: UniqueItemsPath,
        owned_paths: set[UniqueItemsPath] | None = None,
        scope: RuleScope = HOLDER_SCOPE,
    ) -> None:
        for rule in iter_path_rules(parser, schema, path, scope=scope):
            if owned_paths is not None and isinstance(rule, UniqueItemsRule) and is_owned_path(rule.path, owned_paths):
                continue
            if _takes_rule(parser, rule, type_only=type_only) and rule not in rules:
                rules.append(rule)

    if is_root_model:
        root_type = fields[0].data_type if fields else None
        owned_paths = get_executable_unique_items_paths(parser, root_type, ()) if root_type is not None else None
        add_rules(
            obj,
            (),
            owned_paths,
            RuleScope(
                get_input_names_by_property(parser, fields, base_classes),
                holds_models=_holds_models(parser, root_type),
                at_root=True,
                type_only=type_only,
            ),
        )
    else:
        names_by_property = get_input_names_by_property(parser, fields, base_classes)
        fields_by_property = {
            property_name: field for field in fields if (property_name := _field_source_name(field)) is not None
        }
        add_rules(obj, (), scope=RuleScope(names_by_property, type_only=type_only))
        overridden_properties: set[str] = set()
        for source in iter_schema_validation_sources(parser, obj):
            if not source.properties:
                continue
            for property_name, property_schema in source.properties.items():
                if not isinstance(property_schema, JsonSchemaObject):
                    continue
                if property_name in overridden_properties:
                    replaced_kinds.update(type(rule) for rule in iter_path_rules(parser, property_schema, ()))
                    continue
                if (input_names := names_by_property.get(property_name)) is not None:
                    field = fields_by_property.get(property_name)
                    owned_paths = (
                        get_executable_unique_items_paths(parser, field.data_type, (input_names,))
                        if field is not None
                        and any(data_type.reference for data_type in field.data_type.all_data_types)
                        else None
                    )
                    add_rules(
                        property_schema,
                        (input_names,),
                        owned_paths,
                        RuleScope(
                            get_data_type_property_input_names(field.data_type) if field is not None else None,
                            holds_models=_holds_models(parser, field.data_type if field is not None else None),
                        ),
                    )
            if overrides := source.python_field_overrides:
                overridden_properties.update(overrides)
                overridden_properties.update(overrides.values())

    _register_path_rules(parser, reference_path, rules, replaced_kinds)


def _takes_rule(parser: SchemaValidatorsHost, rule: _PathRule, *, type_only: bool) -> bool:
    """Return whether a class takes ``rule``: a ``contains`` with a union not in a tuple, nor in a type (``type_only``).

    A merge joins the positions of two tuples, and the second of two patterns that find one key cannot read a class made
    of the type. Note whether it is checked for a property: a type can replace a root model or, overridden, any class.
    """
    if not isinstance(rule, ContainsRule) or not rule.has_unions:
        return True
    in_tuple = any(isinstance(at, int) or (at and at[0] == UNIQUE_ITEMS_ARRAY_TAIL_PATH_STEP) for at in rule.path)
    passed = in_tuple or parser.config.type_overrides or not isinstance(next(iter(rule.path), None), _PropertyNames)
    note_rules(parser, rule, read=(_PASSED if passed else _CHECKED,))
    return not in_tuple and not type_only


def _register_path_rules(
    parser: SchemaValidatorsHost,
    reference_path: str,
    rules: list[_PathRule],
    replaced_kinds: AbstractSet[type[_PathRule]],
) -> None:
    if not rules and not replaced_kinds:
        return
    runtime_validation = parser._schema_runtime_validation(reference_path)
    unique_items = [rule for rule in rules if isinstance(rule, UniqueItemsRule)]
    constant_types = [rule for rule in rules if isinstance(rule, ConstantTypesRule)]
    contains = [rule for rule in rules if isinstance(rule, ContainsRule)]
    for rule in rules:
        if isinstance(rule, RequiredGroupsPathRule):
            _add_rule(parser, runtime_validation.required_group_paths, rule)
    if unique_items or UniqueItemsRule in replaced_kinds:
        runtime_validation.unique_items.extend(unique_items)
        runtime_validation.replace_unique_items = UniqueItemsRule in replaced_kinds
    if constant_types or ConstantTypesRule in replaced_kinds:
        runtime_validation.constant_types.extend(constant_types)
        runtime_validation.replace_constant_types = ConstantTypesRule in replaced_kinds
    if contains or ContainsRule in replaced_kinds:
        runtime_validation.contains.extend(contains)
        runtime_validation.replace_contains = ContainsRule in replaced_kinds


def pattern_rule_additional_properties(
    parser: SchemaValidatorsHost, obj: JsonSchemaObject
) -> tuple[int, JsonSchemaObject, JsonSchemaObject] | Literal[False] | None:
    """Return what the patternProperties rules of ``obj`` do with the keys no pattern matches.

    They type them by the first schema-valued additionalProperties of ``obj`` and then its allOf sources, those behind
    a ``$ref`` included, as ``(index, source, value)``; ``False`` where that value is false written as an allOf
    (``_is_false_all_of``): the rules forbid the keys; None where no source has one: the keys stay open.
    """
    for index, (source, _) in enumerate(iter_scoped_schema_validation_sources(parser, obj, chained=True)):
        if isinstance(additional_properties := source.additionalProperties, JsonSchemaObject):
            return False if _is_false_all_of(additional_properties) else (index, source, additional_properties)
    return None


def rule_rejects_pattern(value: object) -> bool:
    return value is False or _is_false_all_of(value)


def plain_pattern_value_type(schema: object, *, allow_minimum: bool = False) -> str | None:
    if not isinstance(schema, JsonSchemaObject) or schema.extras:
        return None
    if schema.model_fields_set <= {"type", "default", "title", "description"}:
        return schema.type if isinstance(schema.type, str) and schema.type in {"string", "integer", "boolean"} else None
    if not allow_minimum or schema.type != "integer" or schema.model_fields_set != {"type", "minimum"}:
        return None
    if schema.minimum is not None and (isinstance(schema.minimum.value, int) or math.isfinite(schema.minimum.value)):
        return "integer"
    return None


def plain_pattern_object(schema: object) -> dict[str, str] | None:
    if not isinstance(schema, JsonSchemaObject):
        return None
    if (
        schema.type != "object"
        or schema.additionalProperties is not True
        or schema.extras
        or not schema.model_fields_set <= {"type", "properties", "required", "additionalProperties"}
        or not schema.properties
    ):
        return None
    if not set(schema.required or ()) <= schema.properties.keys():
        return None
    properties = {}
    for name, field in schema.properties.items():
        if (field_type := plain_pattern_value_type(field, allow_minimum=True)) is None:
            return None
        properties[name] = field_type
    return properties


def declared_pattern_rejects_value(declared: object, pattern: object) -> bool:
    declared_type = plain_pattern_value_type(declared)
    if declared_type is not None:
        if rule_rejects_pattern(pattern):
            return True
        return (
            declared_type == "integer"
            and isinstance(pattern, JsonSchemaObject)
            and pattern.model_fields_set == {"type", "minimum"}
            and plain_pattern_value_type(pattern, allow_minimum=True) == "integer"
        )
    pattern_properties = plain_pattern_object(pattern)
    if declared is True:
        return pattern_properties is not None and bool(cast("JsonSchemaObject", pattern).required)
    declared_properties = plain_pattern_object(declared)
    return (
        declared_properties is not None
        and pattern_properties is not None
        and bool(
            set(cast("JsonSchemaObject", pattern).required or ())
            - set(cast("JsonSchemaObject", declared).required or ())
        )
    )


def pattern_rejects_declared_value(
    pattern_properties: dict[str, JsonSchemaObject | bool], declared_properties: dict[str, Any]
) -> bool:
    """Return whether a pattern matches a declared key and rejects a value of its simple declared schema.

    ``schema_pattern_finds`` decides whether it matches: an invalid pattern matches no key, and under
    ``--untrusted-input`` a key it leaves undecided counts as matched.
    """
    return any(
        schema_pattern_finds(pattern, name, uncompiled=False) and declared_pattern_rejects_value(declared, schema)
        for pattern, schema in pattern_properties.items()
        for name, declared in declared_properties.items()
    )


def pattern_validation_loses_raw_value(
    obj: JsonSchemaObject, pattern_value_types: Sequence[tuple[str, DataType]], *, declared_witness: bool = False
) -> Literal["declared", "models"] | None:
    """Limit changed helpers to incompatible model instances, or skipped constraints (``declared_witness``)."""
    if not obj.extras.keys() <= {"title", "description"}:
        return None
    return pattern_validation_intersection(obj, pattern_value_types, declared_witness=declared_witness)


def pattern_validation_intersection(
    obj: JsonSchemaObject, pattern_value_types: Sequence[tuple[str, DataType]], *, declared_witness: bool = False
) -> Literal["declared", "models"] | None:
    """Prove the same bounded intersection after root annotation eligibility.

    With ``declared_witness``, the check of 0.86.0 without ``--check-pattern-maps-strictly``, a pattern that
    matches a declared key and rejects a value of its simple declared schema gives ``declared``.
    """
    if (
        obj.type != "object"
        or not obj.model_fields_set
        <= {
            "type",
            "properties",
            "required",
            "patternProperties",
            "additionalProperties",
            "title",
            "description",
            "extras",
        }
        or not obj.patternProperties
    ):
        return None
    declared_properties = obj.properties or {}
    if not set(obj.required or ()) <= declared_properties.keys() or any(
        field is not True and plain_pattern_value_type(field) is None and plain_pattern_object(field) is None
        for field in declared_properties.values()
    ):
        return None
    if declared_witness and pattern_rejects_declared_value(obj.patternProperties, declared_properties):
        return "declared"
    pair_size = 2
    if len(obj.patternProperties) != pair_size or len(pattern_value_types) != pair_size:
        return None
    # A literal prefix followed by a literal suffix supplies an explicit common key.
    witness = None
    patterns = tuple(obj.patternProperties)
    for prefix, suffix in (patterns, patterns[::-1]):
        if (start := re.fullmatch(r"\^([A-Za-z0-9_ -]+)", prefix)) and (
            end := re.fullmatch(r"([A-Za-z0-9_ -]+)\$", suffix)
        ):
            witness = start[1] + end[1] if start[1] != end[1] else None
            break
    literal_models: dict[str, list[tuple[str, dict[str, str]]]] = {}
    for pattern, data_type in pattern_value_types:
        if (
            data_type.reference is None
            or (match := re.fullmatch(r"\^?([A-Za-z0-9_ -]+)\$?", pattern)) is None
            or (witness or match[1]) in declared_properties
            or (properties := plain_pattern_object(obj.patternProperties.get(pattern, False))) is None
        ):
            continue
        previous = literal_models.setdefault(witness or match[1], [])
        if any(
            reference != data_type.reference.path
            and all(properties[name] == field_type for name, field_type in fields.items() if name in properties)
            for reference, fields in previous
        ):
            return "models"
        previous.append((data_type.reference.path, properties))
    return None


def pattern_validation_with_undeclared_required(
    obj: JsonSchemaObject, pattern_value_types: Sequence[tuple[str, DataType]], *, declared_witness: bool = False
) -> Literal["models"] | None:
    pair_size = 2
    if not obj.patternProperties or len(obj.patternProperties) != pair_size:
        return None
    patterns = {}
    for pattern, schema in obj.patternProperties.items():
        if (
            isinstance(schema, JsonSchemaObject)
            and schema.properties
            and not set(schema.required) <= schema.properties.keys()
        ):
            patterns[pattern] = schema.model_copy(
                update={"required": [name for name in schema.required if name in schema.properties]}
            )
    if (
        patterns
        and pattern_validation_loses_raw_value(
            obj.model_copy(update={"patternProperties": {**obj.patternProperties, **patterns}}),
            pattern_value_types,
            declared_witness=declared_witness,
        )
        == "models"
    ):
        return "models"
    return None


def add_pattern_properties_validator(
    parser: SchemaValidatorsHost,
    reference_path: str,
    obj: JsonSchemaObject,
    pattern_validators: tuple[list[tuple[str, DataType]], list[str], DataType | None, bool],
    names_by_property: Mapping[str, tuple[str, ...]],
) -> None:
    """Register the patternProperties rule of ``obj`` and its allOf sources.

    ``pattern_validators`` is what ``collect_pattern_property_validators`` collected for ``obj``.
    """
    pattern_value_types, rejected_patterns, additional_property_type, allow_unmatched = pattern_validators
    if not pattern_value_types and not rejected_patterns:
        return

    declared_names = tuple(sorted({name for names in names_by_property.values() for name in names}))
    rule_type = PatternPropertiesRule
    helpers_kept = customizes_models(parser.config)
    declared_witness = "legacy-validated-pattern-maps" in parser._legacy_object_maps
    intersection = (
        None
        if helpers_kept
        else pattern_validation_loses_raw_value(obj, pattern_value_types, declared_witness=declared_witness)
    )
    if obj is parser._pattern_validation_document_root:
        if intersection is None and not parser.force_optional_for_required_fields:
            intersection = pattern_validation_with_undeclared_required(
                obj, pattern_value_types, declared_witness=declared_witness
            )
        if (
            intersection is None
            and not obj.extras.keys() <= {"title", "description"}
            and parser._plain_pattern_root_annotations(obj, pattern_value_types)
        ):
            intersection = pattern_validation_intersection(obj, pattern_value_types, declared_witness=declared_witness)
    if intersection == "declared" or (
        not declared_witness and not helpers_kept and pattern_checks_declared_key(parser, obj, names_by_property)
    ):
        rule_type = IndependentDeclaredPatternPropertiesRule
    elif intersection == "models":
        rule_type = IndependentModelPatternPropertiesRule
    parser._schema_runtime_validation(reference_path).pattern_properties.append(
        rule_type(
            declared_properties=declared_names,
            pattern_properties=tuple(pattern_value_types),
            rejected_patterns=tuple(rejected_patterns),
            additional_property_type=additional_property_type,
            allow_unmatched=allow_unmatched,
        )
    )
    if obj is parser._pattern_validation_document_root:
        parser._pattern_validation_document_root = None


def add_required_groups_validator(
    parser: SchemaValidatorsHost,
    reference_path: str,
    keyword: Literal["anyOf", "oneOf", "not"],
    groups: Sequence[Sequence[str]],
    names_by_property: Mapping[str, tuple[str, ...]],
) -> None:
    """Register a required-property group runtime rule for keyword, deduplicated by what it writes (``_add_rule``)."""
    rule = RequiredGroupsRule(
        keyword=keyword,
        groups=required_group_input_names(groups, names_by_property),
    )
    _add_rule(parser, parser._schema_runtime_validation(reference_path).required_groups, rule)


def _rule_key(value: object) -> object:
    """Return the key two runtime rules share exactly when they write the same check.

    A JSON value is keyed under JSON equality (``json_value_key``: a boolean is no number, ``1`` is ``1.0``), a tuple
    by its items, a rule by its fields and the input names of a property of the class that holds it by the property.
    """
    if isinstance(value, _PropertyNames):
        return value.property_name
    if isinstance(value, tuple):
        return tuple(map(_rule_key, value))
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = [field.name for field in dataclasses.fields(value) if field.compare]
        return type(value), tuple(_rule_key(getattr(value, name)) for name in fields)
    return json_value_key(value)


def _add_rule(
    parser: SchemaValidatorsHost,
    rules: list[_Rule],
    rule: _Rule,
    released_key: Callable[[_Rule], object] = lambda rule: rule,
) -> None:
    """Append ``rule`` unless ``rules`` holds one with the same key (``_rule_key``).

    A run that writes its own schema runtime validation helper template keeps the rows of 0.106.0, which told rules
    apart by ``released_key`` (the rule itself, or what it writes).
    """
    key = released_key if _overrides_runtime_validation_helper(parser.custom_template_dir) else _rule_key
    if all(key(rule) != key(existing) for existing in rules):
        rules.append(rule)


def add_property_count_validator(parser: SchemaValidatorsHost, reference_path: str, obj: JsonSchemaObject) -> None:
    if (property_count_rule := get_property_count_rule(parser, obj)) is None:
        return
    parser._schema_runtime_validation(reference_path).property_count = property_count_rule


def _conditional_pair(
    parser: SchemaValidatorsHost,
    source: JsonSchemaObject,
    names_by_property: Mapping[str, tuple[str, ...]],
    extract: Callable[[JsonSchemaObject], tuple[_Rule, ...]],
) -> tuple[Condition, tuple[_Rule, ...], tuple[_Rule, ...]] | None:
    if RULE_PARTS["if"] in source.extras or (predicate := get_conditional_predicate(parser, source)) is None:
        return None
    note_rules(parser, source, read=("if",))
    values: list[tuple[_Rule, ...]] = []
    for keyword in ("then", "else"):
        if (branch := get_conditional_schema(parser, source, keyword)) is False:
            note_rules(parser, source, unread=(keyword,))
        place = source.schema_location and source.schema_location.child(keyword)
        values.append(extract(branch.with_schema_location(place)) if isinstance(branch, JsonSchemaObject) else ())
    then_value, else_value = values
    return (
        (_condition_input_names(predicate, names_by_property), then_value, else_value)
        if then_value or else_value
        else None
    )


def add_conditional_validator(
    parser: SchemaValidatorsHost,
    reference_path: str,
    obj: JsonSchemaObject,
    names_by_property: Mapping[str, tuple[str, ...]],
) -> None:
    """Register the if/then/else required-property rule of ``obj``, deduplicated by what it writes (``_add_rule``)."""
    pair = _conditional_pair(
        parser,
        obj,
        names_by_property,
        lambda b: required_group_input_names((tuple(b.required),), names_by_property) if b.required else (),
    )
    if pair is not None:
        _add_rule(
            parser,
            parser._schema_runtime_validation(reference_path).conditional_required,
            ConditionalRequiredRule(*pair),
        )


def add_conditional_group_rules_validator(
    parser: SchemaValidatorsHost,
    reference_path: str,
    obj: JsonSchemaObject,
    names_by_property: Mapping[str, tuple[str, ...]],
) -> None:
    """Register the group rules the then and else of each if/then/else of ``obj`` and its allOf sources put.

    They are the rules of each branch besides its own ``required``, which the conditional required rule checks
    (``_branch_group_rules``), on the model's own input (the empty raw path). The sources include the references, as
    for the conditional bounds: a model whose own rules replace those of its base class still checks the base's.
    """
    for source in iter_schema_validation_sources(parser, obj):
        conditional = _conditional_group_rules(parser, source, names_by_property, own_required=False)
        if conditional is None or _custom_helper_drops(parser, conditional):
            continue
        _add_rule(
            parser,
            parser._schema_runtime_validation(reference_path).required_group_paths,
            RequiredGroupsPathRule(path=(), group_rules=(), conditional_rules=(conditional,)),
        )


def _conditional_group_rules(
    parser: SchemaValidatorsHost,
    source: JsonSchemaObject,
    names_by_property: Mapping[str, tuple[str, ...]],
    *,
    own_required: bool,
) -> ConditionalGroupRules | None:
    """Return the group rules the then and else of the if/then/else of ``source`` put, None where they put none.

    They are the rules of each branch besides its own ``required`` (``_branch_group_rules``), and with
    ``own_required`` that ``required`` too, which a model's conditional required rule checks otherwise.
    """
    pair = _conditional_pair(
        parser,
        source,
        names_by_property,
        lambda branch: tuple(
            (keyword, required_group_input_names(groups, names_by_property))
            for keyword, groups in (
                *((("required", (tuple(branch.required),)),) if own_required and branch.required else ()),
                *_branch_group_rules(parser, branch, reads_bounds=not own_required),
            )
        ),
    )
    return ConditionalGroupRules(*pair) if pair is not None else None


def root_readings(
    parser: SchemaValidatorsHost, reference_path: str, obj: JsonSchemaObject, root_type: type[DataModel] | None
) -> Iterator[tuple[JsonSchemaObject, bool]]:
    """Yield ``obj`` as the rules of its model are read, and whether as those of a type only (``RuleScope``).

    A rule makes a type alias a class, and an object rule keeps a root model from being collapsed. What the reading of
    ``obj`` left out (``left_out_rules``) and the sites type aliases stand for change no type: a ``root_type`` that is
    an alias has their rules only where another rule makes it a class, and under --collapse-root-models a root model
    has only the ``contains`` left out. ``root_type`` is None for a model with fields.
    """
    collapses = root_type is not None and parser.collapse_root_models
    is_alias = root_type is not None and root_type.IS_ALIAS
    if collapses or (is_alias and not parser.extra_template_data[reference_path].get("schema_runtime_validation")):
        (site := obj.model_copy()).__dict__[LEFT_OUT_RULES_KEY] = tuple(
            rule for rule in left_out_rules(obj) if not is_alias and "contains" in rule.extras
        )
        yield site, True
        if collapses or not parser.extra_template_data[reference_path].pop("schema_runtime_validation", None):
            return
    yield obj, False


def add_schema_validators(  # noqa: PLR0917
    parser: SchemaValidatorsHost,
    reference_path: str,
    name: str,
    obj: JsonSchemaObject,
    path: list[str],
    fields: Sequence[DataModelFieldBase],
    base_classes: Sequence[Reference],
    *,
    root_type: type[DataModel] | None = None,
) -> None:
    """Add the validators of a class; one that stands for a branch of a union does not note the union as unread."""
    pattern_validators = collect_pattern_property_validators(parser, name, obj, path)
    names_by_property = get_input_names_by_property(parser, fields, base_classes)
    add_pattern_properties_validator(parser, reference_path, obj, pattern_validators, names_by_property)
    for site, type_only in root_readings(parser, reference_path, obj, root_type):
        if (
            not parser.force_optional_for_required_fields
            and not site.custom_base_path
            and not customizes_models(parser.config)
            and (missing_required := [name for name in site.required if name not in names_by_property])
        ):
            add_required_groups_validator(parser, reference_path, "anyOf", [missing_required], names_by_property)
        add_group_validators(parser, reference_path, site, names_by_property)
        add_conditional_bounds_validator(parser, reference_path, site, names_by_property)
        add_conditional_group_rules_validator(parser, reference_path, site, names_by_property)
        if root_type is None:
            add_conditional_matcher_validator(parser, reference_path, site, fields)
            add_property_count_validator(parser, reference_path, site)
            branches = {getattr(member, "schema_location", None) for member in (*site.anyOf, *site.oneOf)}
            if site.schema_location not in branches:
                note_rules(parser, site, unread=[keyword for keyword in ("anyOf", "oneOf") if getattr(site, keyword)])
            if (
                isinstance(names := site.propertyNames, JsonSchemaObject)
                and not _is_empty_property_schema(names, allowed_keywords=frozenset({"type"}))
                and not (is_direct_key_schema(parser, names) and typed_extra_field_schema(parser, site) is not None)
            ):
                note_rules(parser, site, unread=("propertyNames",))
        add_path_rules_validator(
            parser, reference_path, site, fields, base_classes, is_root_model=False, type_only=type_only
        )
        if not (site.allOf or left_out_rules(site)):
            continue
        # Inline rules belong to this model even when it has no other runtime rules.
        # Once it defines core rules, also merge those shadowed on referenced bases.
        for include_references in (False, True):
            runtime_validation = parser.extra_template_data[reference_path].get("schema_runtime_validation")
            has_core_rules = _is_internal_schema_runtime_validation(
                runtime_validation
            ) and has_core_schema_runtime_rules(runtime_validation)
            if include_references == has_core_rules:
                for source in iter_schema_validation_sources(parser, site, include_references=include_references):
                    if source is not site:
                        add_group_validators(parser, reference_path, source, names_by_property)


def add_group_validators(
    parser: SchemaValidatorsHost,
    reference_path: str,
    source: JsonSchemaObject,
    names_by_property: Mapping[str, tuple[str, ...]],
) -> None:
    """Register the required-property groups of the oneOf, anyOf and not of ``source``, then its if/then/else."""
    for keyword, groups in _group_rules(parser, source):
        note_rules(parser, source, read=(keyword,))
        add_required_groups_validator(parser, reference_path, keyword, groups, names_by_property)
    add_conditional_validator(parser, reference_path, source, names_by_property)


def is_required_only_schema(
    item: JsonSchemaObject | bool,  # noqa: FBT001
    parser: SchemaValidatorsHost,
    *,
    allow_empty: bool = False,
) -> TypeIs[JsonSchemaObject]:
    if not isinstance(item, JsonSchemaObject):
        return False
    if not item.required and not (allow_empty and "required" in item.model_fields_set):
        return False

    return _is_object_only_type(item.type) and _is_empty_property_schema(
        item, allowed_keywords=parser.REQUIRED_ONLY_SCHEMA_ALLOWED_FIELDS
    )


def merge_conditional_properties(parser: SchemaValidatorsHost, obj: JsonSchemaObject) -> JsonSchemaObject:
    """Return ``obj`` with the properties its then and else declare, each typed by what either outcome allows.

    A property of ``obj`` keeps its schema. An outcome is read as the branch as written plus every schema that applies
    to it (``_bound_sources``: its allOf members and what a ``$ref`` names; not an anyOf, oneOf or if inside it); the
    keys to merge are those these schemas declare in ``properties``. An outcome allows no value where the branch is
    ``false`` and any value where there is no branch or a ``true`` one. Otherwise it allows a key what those schemas
    allow, as ``_branch_group_rules`` reads them: the schema each declares the key by, else the schemas of all its
    patternProperties whose pattern the generated validator finds in the key (``schema_pattern_finds``), else its
    additionalProperties (absent: any value). The property is the anyOf of the distinct allowed schemas
    (``json_values_equal``), followed by ``{}`` when an outcome is unconstrained.
    """
    merged_properties: dict[str, Any] = {key: _schema_dump(value) for key, value in (obj.properties or {}).items()}
    outcomes = [get_conditional_schema(parser, obj, keyword) for keyword in ("then", "else")]
    sources = [
        [outcome, *(item for item in _bound_sources(parser, outcome) if item is not outcome)]
        if isinstance(outcome, JsonSchemaObject)
        else []
        for outcome in outcomes
    ]
    keys = dict.fromkeys(key for group in sources for item in group for key in item.properties or {})
    for key in [key for key in keys if key not in merged_properties]:
        allowed: list[object] = []
        unconstrained = False
        for outcome, group in zip(outcomes, sources, strict=True):
            if not isinstance(outcome, JsonSchemaObject):
                schema: object = outcome is not False
            else:
                governing: list[object] = []
                for source in group:
                    additional = True if source.additionalProperties is None else source.additionalProperties
                    governing += (
                        [_schema_dump(properties[key])]
                        if key in (properties := source.properties or {})
                        else [
                            _schema_dump(value)
                            for pattern, value in (source.patternProperties or {}).items()
                            if schema_pattern_finds(pattern, key, uncompiled=False)
                        ]
                        or [_schema_dump(additional)]
                    )
                members = list(
                    {json_value_key(value): value for value in governing if value is not True and value != {}}.values()
                )
                schema = (
                    False
                    if False in governing
                    else _located({"allOf": members}, _dump_location(members[0]))
                    if len(members) > 1
                    else next(iter(members), True)
                )
            if schema is True or schema == {}:
                unconstrained = True
            elif schema is not False and not any(json_values_equal(schema, known) for known in allowed):
                allowed.append(schema)
        allowed += [{}] if unconstrained else []
        merged_properties[key] = (
            allowed[0]
            if len(allowed) == 1
            else _located({"anyOf": allowed}, _dump_location(allowed[0]))
            if allowed
            else False
        )

    if not merged_properties or set(merged_properties) == set(obj.properties or {}):
        return obj

    schema_dict = obj.model_dump(exclude_unset=True, by_alias=True)
    schema_dict["properties"] = merged_properties
    return parser._schema_object(schema_dict)


def collect_pattern_property_validators(
    parser: SchemaValidatorsHost,
    name: str,
    obj: JsonSchemaObject,
    path: list[str],
) -> tuple[list[tuple[str, DataType]], list[str], DataType | None, bool]:
    """Collect the rules; those behind a ``$ref`` only beside others, as the table of a base knows more properties."""
    pattern_value_types: list[tuple[str, DataType]] = []
    rejected_patterns: list[str] = []
    allow_unmatched = True

    sources = iter_scoped_schema_validation_sources(parser, obj, chained=has_pattern_properties_validator(parser, obj))
    for source_index, (source, _) in enumerate(sources):
        if source.additionalProperties is False or source.unevaluatedProperties is False:
            allow_unmatched = False
        if not source.patternProperties:
            continue
        for pattern_index, (pattern, schema) in enumerate(source.patternProperties.items()):
            match schema:
                case True:
                    pattern_value_types.append((pattern, parser.data_type_manager.get_data_type(Types.any)))
                case JsonSchemaObject() if not rule_rejects_pattern(schema):
                    if schema is parser._root_pattern_string_constraints:
                        value_type = parser.data_type_manager.get_data_type(
                            Types.string,
                            field_constraints=False,
                            **_constraint_values(schema, constrained_type_keyword_order("string"), as_numbers=True),
                        )
                    else:
                        value_path = get_special_path(
                            f"schemaValidators/patternProperties/{source_index}/{pattern_index}", path
                        )
                        site = held_value_site(parser, schema)
                        value_type = with_item_null(parser, site, parser.parse_item(name, site, value_path))
                        value_type = parser._pattern_value_alias(name, schema, value_type, value_path)
                    pattern_value_types.append((pattern, value_type))
                case _:
                    rejected_patterns.append(pattern)

    if not pattern_value_types and not rejected_patterns:
        return pattern_value_types, rejected_patterns, None, allow_unmatched
    if (rule := pattern_rule_additional_properties(parser, obj)) is None:
        return pattern_value_types, rejected_patterns, None, allow_unmatched
    if rule is False:
        return pattern_value_types, rejected_patterns, None, False
    source_index, source, additional_properties = rule
    additional_property_name = composed_name(name, "additional-property")
    additional_property_type = parser._parse_additional_properties_value(
        additional_property_name,
        get_special_path(f"schemaValidators/additionalProperties/{source_index}", path),
        source,
        additional_properties=additional_properties,
        constrained_name=additional_property_name,
    )
    return pattern_value_types, rejected_patterns, additional_property_type, allow_unmatched


def pattern_checks_declared_key(
    parser: SchemaValidatorsHost, obj: JsonSchemaObject, names_by_property: Mapping[str, tuple[str, ...]]
) -> bool:
    """Return whether a pattern matches a declared key and its schema adds an assertion to the declared schema.

    A key declared by several sources skips a pattern whose schema one of the declarations implies; a key with no
    declared schema among the sources is checked.
    """
    declared: dict[str, list[tuple[object, str | None]]] = {}
    patterns: list[tuple[str, object, str | None]] = []
    for source, scope in iter_scoped_schema_validation_sources(parser, obj, chained=True):
        for property_name, schema in (source.properties or {}).items():
            declared.setdefault(property_name, []).append((_schema_dump(schema), scope))
        patterns.extend(
            (pattern, _schema_dump(schema), scope) for pattern, schema in (source.patternProperties or {}).items()
        )
    return any(
        _searches_any(pattern, input_names)
        and not any(
            _schema_implies(schema, pattern_schema, same_document=scope is not None and scope == pattern_scope)
            for schema, scope in declared.get(property_name, ())
        )
        for property_name, input_names in names_by_property.items()
        for pattern, pattern_schema, pattern_scope in patterns
    )


def _condition_input_names(
    predicate: tuple[tuple[str, tuple[object, ...]], ...], names_by_property: Mapping[str, tuple[str, ...]]
) -> Condition:
    """Return the condition of an if/then/else rule: each property of ``predicate`` by its raw input names."""
    return tuple((_input_names(names_by_property, property_name), values) for property_name, values in predicate)


def add_conditional_bounds_validator(
    parser: SchemaValidatorsHost,
    reference_path: str,
    obj: JsonSchemaObject,
    names_by_property: Mapping[str, tuple[str, ...]],
) -> None:
    """Register the numeric bounds the then and else of each if/then/else of ``obj`` and its allOf sources put.

    The sources include the references, as for the path rules: a model whose own rules replace those of its base
    class still checks the base's. The condition is that of the conditional required rule; rules are told apart by
    what they write (``_add_rule``), where a boolean is no number.
    """
    extract = partial(_branch_bounds, parser, names_by_property=names_by_property)
    for source in iter_schema_validation_sources(parser, obj):
        if (pair := _conditional_pair(parser, source, names_by_property, extract)) is not None:
            _add_rule(
                parser,
                parser._schema_runtime_validation(reference_path).conditional_bounds,
                ConditionalBoundsRule(*pair),
                stable_repr,
            )


def _branch_bounds(
    parser: SchemaValidatorsHost, branch: JsonSchemaObject, names_by_property: Mapping[str, tuple[str, ...]]
) -> ConditionalBounds:
    bounds: list[tuple[tuple[str, ...], BoundKeyword, int | float]] = []
    if _narrows_property(parser, branch, {}):
        note_rules(parser, branch, unread=("",))
    for source in _bound_sources(parser, branch):
        for property_name, property_schema in (source.properties or {}).items():
            if not isinstance(property_schema, JsonSchemaObject):
                continue
            input_names = _input_names(names_by_property, property_name)
            for property_source in _bound_sources(parser, property_schema):
                limits = _constraint_values(property_source, _BOUND_KEYWORDS, as_numbers=True)
                for keyword in _BOUND_KEYWORDS:
                    if keyword in limits and (bound := (input_names, keyword, limits[keyword])) not in bounds:
                        bounds.append(bound)
    return tuple(bounds)


def _narrows_property(
    parser: SchemaValidatorsHost, branch: JsonSchemaObject, declared: Mapping[str, JsonSchemaObject | bool]
) -> bool:
    """Return whether ``branch`` gives a property more than bounds and the ``type`` it has in ``declared``."""

    def is_checked(name: str, part: JsonSchemaObject) -> bool:
        is_typed = part.type == getattr(declared.get(name), "type", None)
        return _is_empty_property_schema(
            part, allowed_keywords=_BRANCH_PROPERTY_KEYWORDS | ({"type"} if is_typed else set())
        )

    return any(
        schema is False or not all(is_checked(name, part) for part in _bound_sources(parser, schema))
        for source in _bound_sources(parser, branch)
        for name, schema in (source.properties or {}).items()
        if schema is not True
    )


def add_conditional_matcher_validator(
    parser: SchemaValidatorsHost, reference_path: str, obj: JsonSchemaObject, fields: Sequence[DataModelFieldBase]
) -> None:
    """Register each if/then/else of ``obj`` that narrows a property as one matcher of the input of its class.

    It is a rule of the ``contains`` table without counts: a ``then`` is the anyOf of the branch and the ``not`` of its
    ``if``, an ``else`` that of the branch and the ``if``. The warning names what the matcher does not read, and each
    such branch where a class takes other names or types than the schema writes, lacks members (Request, Response) or
    stands on a helper of another run. A base in another document brings its own rule (``join_base_rules``).
    """
    config = parser.config
    if (
        any((config.no_alias, config.alias_generator, config.use_serialization_alias, config.external_ref_mapping))
        or any((config.type_overrides, config.read_only_write_only_model_type))
        or any(isinstance(alias, list) for alias in (config.aliases or {}).values())
        or _overrides_runtime_validation_helper(parser.custom_template_dir)
    ):
        return
    matchers = _SchemaMatchers(parser, obj, _RULE_KEYWORDS["contains"] | _CONTAINS_UNION_KEYWORDS)
    matchers.whole = True
    names = {
        name
        for field in (fields if config.allow_population_by_field_name else ())
        if (name := _field_source_name(field)) and field_input_names(parser, field) == (name,)
    }
    rules: list[tuple[str, object]] = []
    for source, scope in iter_scoped_schema_validation_sources(parser, obj):
        if scope is None or scope or RULE_PARTS["if"] in source.extras or not matchers.features.if_then_else:
            continue
        condition = get_conditional_schema(parser, source, "if")
        if (
            condition is None
            or not any(
                _narrows_property(parser, branch, obj.properties or {})
                for branch in iter_conditional_branches(parser, source)
            )
            or (selects := matchers.read(schema=condition, names=names)) is None
        ):
            continue
        others = {"then": (("not", (selects,)),), "else": selects}
        asked = {
            keyword: matchers.read(schema=branch, names=names)
            for keyword in others
            if (branch := get_conditional_schema(parser, source, keyword)) is not None
        }
        if read := [keyword for keyword, matcher in asked.items() if matcher is not None]:
            rules += [("anyOf", (others[keyword], asked[keyword])) for keyword in read]
            note_rules(parser, source, read=("if", *read), unread=asked)
    if rules:
        rule = ContainsRule((), tuple(rules), min_contains=None, max_contains=None, refs=tuple(matchers.targets))
        _register_path_rules(parser, reference_path, [rule], frozenset())


def _bound_sources(
    parser: SchemaValidatorsHost, schema: JsonSchemaObject, visited_refs: frozenset[_TargetNode] = frozenset()
) -> Iterator[JsonSchemaObject]:
    """Yield the schemas whose keywords apply to the instance of ``schema``: its allOf sources and what a $ref names.

    The keywords beside a ``$ref`` count where they apply to it (``_ref_siblings_apply_to``).
    """
    for source, _ in iter_scoped_schema_validation_sources(parser, schema, visited_refs, chained=True):
        if not source.ref or reads_ref_siblings(parser, source):
            yield source


def get_conditional_predicate(
    parser: SchemaValidatorsHost,
    obj: JsonSchemaObject,
) -> tuple[tuple[str, tuple[object, ...]], ...] | None:
    if_schema = get_conditional_schema(parser, obj, "if")
    if not isinstance(if_schema, JsonSchemaObject) or not if_schema.required:
        return None
    if not _is_object_only_type(if_schema.type) or not _is_empty_property_schema(
        if_schema, allowed_keywords=parser.CONDITIONAL_SCHEMA_ALLOWED_FIELDS
    ):
        return None

    properties = if_schema.properties or {}
    if any(
        property_name not in if_schema.required
        and property_schema is not True
        and not (isinstance(property_schema, JsonSchemaObject) and _is_empty_property_schema(property_schema))
        for property_name, property_schema in properties.items()
    ):
        return None
    predicates: list[tuple[str, tuple[object, ...]]] = []
    for property_name in if_schema.required:
        if (values := _get_conditional_property_values(properties.get(property_name))) is None:
            return None
        predicates.append((property_name, values))
    return tuple(predicates)
