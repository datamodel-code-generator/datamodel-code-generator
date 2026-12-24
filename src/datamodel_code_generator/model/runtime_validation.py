"""Structured runtime validation rules derived from source schemas."""

from __future__ import annotations

from copy import copy
from dataclasses import field
from functools import partial
from itertools import chain
from typing import TYPE_CHECKING, Any, Final, Literal, Protocol, TypeAlias, cast

from typing_extensions import Sentinel

from datamodel_code_generator._python_syntax import holds_lone_surrogate
from datamodel_code_generator._records import mutable_record, record
from datamodel_code_generator._regex_syntax import pattern_engine, runs_on_default_engine, selects_python_engine
from datamodel_code_generator._requirements import pydantic_target_meets
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping

    from datamodel_code_generator._regex_syntax import PatternEngine
    from datamodel_code_generator.enums import TargetPydanticVersion
    from datamodel_code_generator.reference import SchemaLocation
    from datamodel_code_generator.types import DataType


class _AliasModel(Protocol):
    """The members of a type-alias model (``IS_ALIAS``) that its pattern engine depends on."""

    extra_template_data: dict[str, Any]
    fields: list[Any]


InputNames: TypeAlias = tuple[str, ...]
InputNameGroups: TypeAlias = tuple[InputNames, ...]
RequiredGroup: TypeAlias = tuple[InputNames, ...]
RequiredGroups: TypeAlias = tuple[RequiredGroup, ...]
Condition: TypeAlias = tuple[tuple[InputNames, tuple[object, ...]], ...]
UNIQUE_ITEMS_MAPPING_VALUES_PATH_STEP: Final = "__json_schema_mapping_values__"
UNIQUE_ITEMS_ARRAY_TAIL_PATH_STEP: Final = "__json_schema_array_tail__"
UNIQUE_ITEMS_MAPPING_PATTERN_VALUES_PATH_STEP: Final = "__json_schema_mapping_pattern_values__"
UNIQUE_ITEMS_MAPPING_ADDITIONAL_VALUES_PATH_STEP: Final = "__json_schema_mapping_additional_values__"
UniqueItemsArrayTailPathStep: TypeAlias = tuple[Literal["__json_schema_array_tail__"], int]
UniqueItemsMappingPatternPathStep: TypeAlias = tuple[Literal["__json_schema_mapping_pattern_values__"], str, None]
UniqueItemsMappingAdditionalPathStep: TypeAlias = tuple[
    Literal["__json_schema_mapping_additional_values__"], InputNameGroups, tuple[str, ...]
]
UniqueItemsPathStep: TypeAlias = (
    InputNames
    | UniqueItemsArrayTailPathStep
    | UniqueItemsMappingPatternPathStep
    | UniqueItemsMappingAdditionalPathStep
    | int
    | Literal["__json_schema_mapping_values__"]
    | None
)
UniqueItemsPath: TypeAlias = tuple[UniqueItemsPathStep, ...]
_INTERNAL_SCHEMA_RUNTIME_VALIDATION_TOKEN = Sentinel("_INTERNAL_SCHEMA_RUNTIME_VALIDATION_TOKEN")
_INTERNAL_SCHEMA_RUNTIME_VALIDATION_ERROR = "internal schema runtime validation must be created by the parser"


@record(slots=False)
class PatternPropertiesRule:
    """Runtime rule for JSON Schema patternProperties."""

    declared_properties: tuple[str, ...]
    pattern_properties: tuple[tuple[str, DataType], ...]
    rejected_patterns: tuple[str, ...] = ()
    additional_property_type: DataType | None = None
    allow_unmatched: bool = True

    @property
    def data_types(self) -> tuple[DataType, ...]:
        """Return all generated data types referenced by this rule."""
        data_types = tuple(data_type for _, data_type in self.pattern_properties)
        if self.additional_property_type is None:
            return data_types
        return (*data_types, self.additional_property_type)

    @property
    def python_regex_types(self) -> tuple[int, ...]:
        """Return the positions in ``data_types`` whose patterns need the ``python-re`` engine of an adapter.

        A pattern of a type the rule names is checked by the adapter the helper builds for it, which has no model
        config; the adapter row of ``pattern_engine`` decides there (a model's row keeps the default engine for a
        verbose pattern that Rust accepts), over the patterns of the type (``selects_python_engine``). A type alias has
        no config either, so the string patterns of the aliases a type names count as its own.
        """
        return tuple(
            index
            for index, data_type in enumerate(self.data_types)
            if selects_python_engine(engine for _, engine, _ in _adapter_patterns(data_type, set()))
        )


def alias_keeps_string_pattern(pattern: str, target: TargetPydanticVersion | None) -> bool:
    """Return whether a type alias keeps ``pattern`` a string, so that the models that use the alias select its engine.

    A target that predates compiled patterns keeps every pattern a string, and no target compiles one that holds a
    lone surrogate (``holds_lone_surrogate``); a later target compiles every other pattern that needs Python's engine.
    """
    return not pydantic_target_meets("pydantic.compiled_pattern", target) or holds_lone_surrogate(pattern)


def _counts_every_pattern(_pattern: str) -> bool:
    """Count every pattern: those outside the body of a type alias."""
    return True


def _counted_engine(engine: PatternEngine | None, pattern: str, counts: Callable[[str], bool]) -> PatternEngine | None:
    """Return ``engine``, what a string pattern asks of the config or adapter that builds it, where it counts.

    A pattern ``counts`` leaves out asks for no engine, but still runs on the engine of that config or adapter: one
    that the default engine runs as written counts.
    """
    return engine if engine is not None and (counts(pattern) or runs_on_default_engine(engine)) else None


def alias_pattern_counter(alias: _AliasModel) -> Callable[[str], bool]:
    """Return the test that counts the string patterns a type alias keeps strings (``alias_keeps_string_pattern``)."""
    return partial(alias_keeps_string_pattern, target=alias.extra_template_data.get("target_pydantic_version"))


def _adapter_patterns(
    data_type: DataType, visited: set[int], counts: Callable[[str], bool] = _counts_every_pattern
) -> Iterator[tuple[str, PatternEngine | None, DataType]]:
    """Yield each pattern of ``data_type`` and each string pattern of an alias it names, with what it asks and its type.

    What it asks of ``python-re``: ``counts`` selects the patterns that ask for an engine: those an alias keeps strings
    (``alias_keeps_string_pattern``) inside the body of an alias (``_counted_engine``).
    """
    for nested in data_type.all_data_types:
        if isinstance(pattern := (nested.kwargs or {}).get("pattern"), str):
            yield pattern, _counted_engine(pattern_engine(pattern, row="adapter"), pattern, counts), nested
        if (
            (reference := nested.reference) is None
            or not getattr(source := reference.source, "IS_ALIAS", False)
            or id(source) in visited
        ):
            continue
        visited.add(id(source))
        alias = cast("_AliasModel", source)
        kept = alias_pattern_counter(alias)
        for alias_field in alias.fields:
            if isinstance(pattern := getattr(alias_field.constraints, "pattern", None), str):
                yield (
                    pattern,
                    _counted_engine(pattern_engine(pattern, row="adapter"), pattern, kept),
                    alias_field.data_type,
                )
            yield from _adapter_patterns(alias_field.data_type, visited, kept)


def _python_re_adapter_patterns(rule: PatternPropertiesRule) -> Iterator[tuple[str, DataType]]:
    """Yield the patterns that the adapters of a rule's types build with ``python-re``, with the types that hold them.

    The adapter of a type ``python_regex_types`` names builds every pattern of the type that asks for an engine with
    Python's ``re``.
    """
    data_types = rule.data_types
    for index in rule.python_regex_types:
        yield from (
            (pattern, holder)
            for pattern, engine, holder in _adapter_patterns(data_types[index], set())
            if engine is not None
        )


class IndependentDeclaredPatternPropertiesRule(PatternPropertiesRule):
    """Pattern validation must preserve the input for a declared field."""


class IndependentModelPatternPropertiesRule(PatternPropertiesRule):
    """Distinct pattern models must validate the same original input."""


@record(slots=False)
class RequiredGroupsRule:
    """Runtime rule for required-property oneOf/anyOf groups and not-required groups."""

    keyword: Literal["anyOf", "oneOf", "not"]
    groups: RequiredGroups


@record(slots=False)
class ConditionalRequiredRule:
    """Runtime rule for if/then/else required-property conditions."""

    condition: Condition
    then_groups: RequiredGroups
    else_groups: RequiredGroups


GroupKeyword: TypeAlias = Literal["anyOf", "oneOf", "not", "required"]
GroupRules: TypeAlias = tuple[tuple[GroupKeyword, RequiredGroups], ...]


@record(slots=False)
class ConditionalGroupRules:
    """Runtime rule for the group rules the ``then`` and ``else`` of an if/then/else put beside their own ``required``.

    Each group rule is a keyword (``oneOf``, ``anyOf``, ``not``, or ``required`` for all groups present) and its
    groups; the condition is that of ``ConditionalRequiredRule``.
    """

    condition: Condition
    then_rules: GroupRules
    else_rules: GroupRules


@record(slots=False)
class RequiredGroupsPathRule:
    """Runtime rule for the group rules and the if/then/else group rules of the object at a raw path.

    The path takes the steps of the uniqueItems paths; the empty path is the model's own input. A value at the path
    that is not a mapping, such as a model instance, is not checked.
    """

    path: UniqueItemsPath
    group_rules: GroupRules
    conditional_rules: tuple[ConditionalGroupRules, ...]


BoundKeyword: TypeAlias = Literal["minimum", "exclusiveMinimum", "maximum", "exclusiveMaximum"]
ConditionalBounds: TypeAlias = tuple[tuple[InputNames, BoundKeyword, int | float], ...]


@record(slots=False)
class ConditionalBoundsRule:
    """Runtime rule for the numeric bounds the ``then`` and ``else`` of an if/then/else put on properties.

    Each bound is (input names, keyword, limit); the condition is that of ``ConditionalRequiredRule``.
    """

    condition: Condition
    then_bounds: ConditionalBounds
    else_bounds: ConditionalBounds


def conditional_value_uses_json_equality(value: object) -> bool:
    """Identify condition literals for which Python conflates booleans and numbers."""
    match value:
        case bool():
            return True
        case int() | float():
            return value in {0, 1}
        case list() as array:
            return any(conditional_value_uses_json_equality(item) for item in array)
        case dict() as object_:
            return any(conditional_value_uses_json_equality(item) for item in object_.values())
    return False


@record
class PropertyCountRule:
    """Runtime rule for JSON Schema object property-count bounds."""

    min_properties: int | None = None
    max_properties: int | None = None


@record
class UniqueItemsRule:
    """Runtime rule for an array's JSON Schema ``uniqueItems`` constraint."""

    path: UniqueItemsPath


@record
class ConstantTypesRule:
    """Runtime rule that rejects a JSON boolean for a numeric const or enum value equal to it, and the reverse.

    ``values`` are the bool and number values of the const or enum that Python's ``True == 1`` conflates. ``booleans``
    marks the booleans among them, so that a rule over ``(1,)`` never equals or hashes as one over ``(True,)``.
    """

    path: UniqueItemsPath
    values: tuple[bool | int | float, ...]
    booleans: tuple[bool, ...] = field(init=False)

    def __post_init__(self) -> None:
        """Derive ``booleans`` from ``values``."""
        object.__setattr__(self, "booleans", tuple(isinstance(value, bool) for value in self.values))


ContainsMatcher: TypeAlias = tuple[tuple[str, object], ...]
CONTAINS_EQUALITY_KEYWORDS: Final = frozenset({"const", "enum"})
_CONTAINS_UNION_KEYWORDS: Final = frozenset({"anyOf", "oneOf", "not"})


@record
class ContainsRule:
    """Runtime rule that counts the items of the array at ``path`` that ``matcher`` accepts.

    Without counts it is the rule of the if/then/elses of a class: the value at ``path`` itself must match.
    ``matcher`` holds the keywords of the ``contains`` schema as (keyword, value) pairs; the count must be at least
    ``min_contains`` and at most ``max_contains`` where each is set. A subschema of an object keyword is a matcher or a
    boolean, and a ``("$ref", index)`` pair names ``refs[index]``, the matcher or boolean of its target. ``key`` writes
    the matcher and the targets, so that a rule whose const is ``1`` never equals or hashes as one whose const is
    ``true``. ``schema_location`` is that of the array.
    """

    path: UniqueItemsPath
    matcher: ContainsMatcher = field(compare=False)
    min_contains: int | None
    max_contains: int | None
    refs: tuple[ContainsMatcher | bool, ...] = field(default=(), compare=False)
    schema_location: SchemaLocation | None = field(default=None, compare=False, repr=False)
    key: str = field(init=False)

    def __post_init__(self) -> None:
        """Derive ``key`` from ``matcher`` and ``refs``."""
        object.__setattr__(self, "key", stable_repr((self.matcher, self.refs)))

    @property
    def has_unions(self) -> bool:
        """Return whether a matcher, also one nested in a keyword or of a target, has anyOf, oneOf or not."""
        keywords = chain.from_iterable(map(_matcher_keywords, (self.matcher, *self.refs)))
        return any(keyword in _CONTAINS_UNION_KEYWORDS for keyword, _ in keywords)

    @property
    def uses_json_equality(self) -> bool:
        """Return whether a matcher, also one nested in a keyword or of a target, compares items with JSON values."""
        return any(_matcher_uses_json_equality(matcher) for matcher in (self.matcher, *self.refs))


def _matcher_uses_json_equality(matcher: object) -> bool:
    """Return whether a contains matcher, or one its object keywords nest, has ``const`` or ``enum``."""
    return any(keyword in CONTAINS_EQUALITY_KEYWORDS for keyword, _ in _matcher_keywords(matcher))


def _matcher_keywords(matcher: object) -> Iterator[tuple[object, object]]:
    """Yield each (keyword, value) pair of a contains matcher and of the matchers its keywords nest.

    ``properties`` holds (name, matcher) pairs, ``additionalProperties`` (declared names, matcher) and ``allOf``,
    ``anyOf``, ``oneOf`` and ``not`` matchers; a ``$ref`` names a matcher of the rule's ``refs``, read on its own.
    """
    if not isinstance(matcher, tuple):
        return
    for keyword, value in (pair for pair in matcher if isinstance(pair, tuple)):
        yield keyword, value
        if not isinstance(value, tuple):
            continue
        match keyword:
            case "properties":
                yield from chain.from_iterable(
                    _matcher_keywords(entry[-1]) for entry in value if isinstance(entry, tuple)
                )
            case "additionalProperties":
                yield from _matcher_keywords(value[-1])
            case "allOf" | "anyOf" | "oneOf" | "not":
                yield from chain.from_iterable(map(_matcher_keywords, value))


def unique_items_path_uses_regex(path: UniqueItemsPath) -> bool:
    """Return whether a compact uniqueItems path needs regex key selection."""
    for step in path:
        match step:
            case (marker, str(), None) if marker == UNIQUE_ITEMS_MAPPING_PATTERN_VALUES_PATH_STEP:
                return True
            case (marker, tuple(), tuple()) if marker == UNIQUE_ITEMS_MAPPING_ADDITIONAL_VALUES_PATH_STEP:
                return True
    return False


def _path_patterns(path: UniqueItemsPath) -> Iterator[str]:
    """Yield the patterns that the steps of a compact path select the names of a mapping with.

    A pattern step selects the names its pattern finds; an additional-values step the names no declared property and
    none of its patterns take.
    """
    for step in path:
        match step:
            case (marker, str() as pattern, None) if marker == UNIQUE_ITEMS_MAPPING_PATTERN_VALUES_PATH_STEP:
                yield pattern
            case (marker, tuple(), tuple() as patterns) if marker == UNIQUE_ITEMS_MAPPING_ADDITIONAL_VALUES_PATH_STEP:
                yield from patterns


@mutable_record
class SchemaRuntimeValidation:
    """Schema-derived runtime validation rules for a generated model."""

    pattern_properties: list[PatternPropertiesRule] = field(default_factory=list)
    required_groups: list[RequiredGroupsRule] = field(default_factory=list)
    conditional_required: list[ConditionalRequiredRule] = field(default_factory=list)
    property_count: PropertyCountRule | None = None
    unique_items: list[UniqueItemsRule] = field(default_factory=list)
    replace_unique_items: bool = False
    constant_types: list[ConstantTypesRule] = field(default_factory=list, init=False)
    replace_constant_types: bool = field(default=False, init=False)
    conditional_bounds: list[ConditionalBoundsRule] = field(default_factory=list, init=False)
    contains: list[ContainsRule] = field(default_factory=list, init=False)
    replace_contains: bool = field(default=False, init=False)
    required_group_paths: list[RequiredGroupsPathRule] = field(default_factory=list, init=False)

    def __bool__(self) -> bool:
        """Return whether any runtime validation rule is registered."""
        return bool(
            self.pattern_properties
            or self.required_groups
            or self.conditional_required
            or self.property_count
            or self.unique_items
            or self.replace_unique_items
            or self.constant_types
            or self.replace_constant_types
            or self.conditional_bounds
            or self.contains
            or self.replace_contains
            or self.required_group_paths
        )

    @property
    def data_types(self) -> tuple[DataType, ...]:
        """Return all generated data types referenced by runtime rules."""
        return tuple(data_type for rule in self.pattern_properties for data_type in rule.data_types)

    def _written_form(self) -> tuple[object, ...]:
        """Return what the rules write, hashable, so that two holders of rules compare by the rules they write."""
        return (
            tuple(
                (
                    type(rule).__name__,
                    rule.declared_properties,
                    rule.rejected_patterns,
                    tuple((pattern, data_type.type_hint) for pattern, data_type in rule.pattern_properties),
                    None if rule.additional_property_type is None else rule.additional_property_type.type_hint,
                    rule.allow_unmatched,
                )
                for rule in self.pattern_properties
            ),
            stable_repr(self.required_groups),
            stable_repr(self.conditional_required),
            stable_repr(self.property_count),
            stable_repr(self.unique_items),
            self.replace_unique_items,
            stable_repr(self.constant_types),
            self.replace_constant_types,
            stable_repr(self.conditional_bounds),
            stable_repr(self.contains),
            self.replace_contains,
            stable_repr(self.required_group_paths),
        )

    def _replace_pattern_properties(self, pattern_properties: list[PatternPropertiesRule]) -> SchemaRuntimeValidation:
        """Return a copy that holds ``pattern_properties``, so another holder of this value keeps its rules."""
        replaced = copy(self)
        replaced.pattern_properties = pattern_properties
        return replaced


_RuleTable: TypeAlias = tuple[str, str | None]
"""A table of a class: the list of ``SchemaRuntimeValidation`` that holds its rules and the keyword of a group rule."""
_CORE_TABLES: Final = {
    "pattern_properties": "values",
    "required_groups": "groups",
    "conditional_required": "groups",
    "unique_items": "values",
}
"""The tables that the core helper of a module holds empty and, for each, which of its two validators reads it."""
_LAYER_TABLES: Final = ("constant_types", "conditional_bounds", "contains", "required_group_paths")


def _written_tables(rules: SchemaRuntimeValidation | None) -> dict[_RuleTable, list[object]]:
    """Return the rows of each table that a class with ``rules`` writes."""
    tables: dict[_RuleTable, list[object]] = {}
    for name in (*_CORE_TABLES, *_LAYER_TABLES) if rules else ():
        if getattr(rules, f"replace_{name}", False):
            tables[name, None] = []
        for row in getattr(rules, name):
            tables.setdefault((name, getattr(row, "keyword", None)), []).append(row)
    return tables


def _with_tables(rules: SchemaRuntimeValidation, tables: Mapping[_RuleTable, list[object]]) -> SchemaRuntimeValidation:
    """Return a copy of ``rules`` with the rows of ``tables``, which hold every table that ``rules`` writes."""
    joined = copy(rules)
    for name in {name for name, _ in tables}:
        setattr(joined, name, [row for (kind, _), rows in tables.items() if kind == name for row in rows])
    return joined


class _InternalSchemaRuntimeValidation(SchemaRuntimeValidation):
    """A parser-owned runtime-validation value safe for built-in templates.

    ``matches_with_pydantic_core`` records that the validators find patterns in names and items with pydantic-core's
    engine instead of ``re.search``: the parser records it from ``--untrusted-input``, which is final from the start,
    where it builds the rules (``_record_pattern_matcher``).
    """

    __slots__ = ("matches_with_pydantic_core",)

    def __init__(
        self,
        token: object,
        *,
        pattern_properties: list[PatternPropertiesRule] | None = None,
        required_groups: list[RequiredGroupsRule] | None = None,
        conditional_required: list[ConditionalRequiredRule] | None = None,
        property_count: PropertyCountRule | None = None,
        unique_items: list[UniqueItemsRule] | None = None,
    ) -> None:
        if token is not _INTERNAL_SCHEMA_RUNTIME_VALIDATION_TOKEN:
            raise TypeError(_INTERNAL_SCHEMA_RUNTIME_VALIDATION_ERROR)
        super().__init__(
            pattern_properties=[] if pattern_properties is None else pattern_properties,
            required_groups=[] if required_groups is None else required_groups,
            conditional_required=[] if conditional_required is None else conditional_required,
            property_count=property_count,
            unique_items=[] if unique_items is None else unique_items,
        )
        self.matches_with_pydantic_core = False


def _make_internal_schema_runtime_validation(
    *,
    pattern_properties: list[PatternPropertiesRule] | None = None,
    required_groups: list[RequiredGroupsRule] | None = None,
    conditional_required: list[ConditionalRequiredRule] | None = None,
    property_count: PropertyCountRule | None = None,
    unique_items: list[UniqueItemsRule] | None = None,
) -> _InternalSchemaRuntimeValidation:
    """Create parser-owned runtime validation metadata for built-in rendering."""
    return _InternalSchemaRuntimeValidation(
        _INTERNAL_SCHEMA_RUNTIME_VALIDATION_TOKEN,
        pattern_properties=pattern_properties,
        required_groups=required_groups,
        conditional_required=conditional_required,
        property_count=property_count,
        unique_items=unique_items,
    )


def _is_internal_schema_runtime_validation(value: object) -> bool:
    """Return whether a value was created by the parser-owned factory."""
    return isinstance(value, _InternalSchemaRuntimeValidation)


def _record_pattern_matcher(
    validation: _InternalSchemaRuntimeValidation, *, matches_with_pydantic_core: bool
) -> _InternalSchemaRuntimeValidation:
    """Record on parser-owned rules whether their validators find patterns with pydantic-core's engine; return them."""
    validation.matches_with_pydantic_core = matches_with_pydantic_core
    return validation


def _matches_with_pydantic_core(validation: SchemaRuntimeValidation) -> bool:
    """Return whether the parser recorded that the validators of these rules match by pattern with pydantic-core."""
    return isinstance(validation, _InternalSchemaRuntimeValidation) and validation.matches_with_pydantic_core


def _searched_patterns(validation: SchemaRuntimeValidation) -> Iterator[str]:
    """Yield each pattern the schema validators of the rules match names or items with.

    The ``patternProperties`` keys and the keys no property may take, those the steps of the rules' raw paths select
    names with (``_path_patterns``), and the ``pattern`` of a ``contains`` matcher, of one it nests or of its targets.
    """
    for rule in validation.pattern_properties:
        yield from rule.rejected_patterns
        yield from (pattern for pattern, _ in rule.pattern_properties)
    for path_rule in (
        *validation.unique_items,
        *validation.constant_types,
        *validation.contains,
        *validation.required_group_paths,
    ):
        yield from _path_patterns(path_rule.path)
    for contains in validation.contains:
        for matcher in (contains.matcher, *contains.refs):
            yield from (
                value
                for keyword, value in _matcher_keywords(matcher)
                if keyword == "pattern" and isinstance(value, str)
            )
