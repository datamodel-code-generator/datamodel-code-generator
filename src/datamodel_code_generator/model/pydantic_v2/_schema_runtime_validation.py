"""Small Python renderers for Pydantic v2 schema runtime validation extensions."""

from __future__ import annotations

from itertools import zip_longest
from typing import TYPE_CHECKING, TypeAlias, TypeVar

from datamodel_code_generator._records import record
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from datamodel_code_generator.model.runtime_validation import (
        ConditionalGroupRules,
        SchemaRuntimeValidation,
    )

_Model = TypeVar("_Model")
SchemaRuntimeValidationCapabilities: TypeAlias = tuple[bool, ...]


@record
class SchemaRuntimeValidationModulePlan:
    """Small module-level plan reused by the final helper renderer."""

    base_class_name: str
    plans_capabilities: bool
    helper_base_class_names: tuple[tuple[SchemaRuntimeValidationCapabilities, str], ...] = ()


def plan_schema_runtime_validation_bases(
    models: list[_Model],
    runtime_validation_by_model: dict[int, SchemaRuntimeValidation],
    *,
    get_base_models: Callable[[_Model], Iterable[_Model]],
    get_external_capabilities: Callable[[_Model], SchemaRuntimeValidationCapabilities],
    get_model_requirements: Callable[[_Model, SchemaRuntimeValidation], SchemaRuntimeValidationCapabilities],
) -> dict[int, SchemaRuntimeValidationCapabilities]:
    effective_capabilities_by_model: dict[int, SchemaRuntimeValidationCapabilities] = {}
    missing_capabilities_by_model: dict[int, SchemaRuntimeValidationCapabilities] = {}
    resolving_model_ids: set[int] = set()

    def effective_capabilities(model: _Model) -> SchemaRuntimeValidationCapabilities:
        model_id = id(model)
        if (capabilities := effective_capabilities_by_model.get(model_id)) is not None:
            return capabilities
        if model_id in resolving_model_ids:
            return ()

        resolving_model_ids.add(model_id)
        try:
            inherited_capabilities = _merge_capabilities(
                effective_capabilities(base_model) for base_model in get_base_models(model)
            )
            if (runtime_validation := runtime_validation_by_model.get(model_id)) is None:
                capabilities = _merge_capabilities((inherited_capabilities, get_external_capabilities(model)))
            else:
                missing_capabilities = _get_missing_capabilities(
                    get_model_requirements(model, runtime_validation),
                    inherited_capabilities,
                )
                missing_capabilities_by_model[model_id] = missing_capabilities
                capabilities = _merge_capabilities((inherited_capabilities, missing_capabilities))
        finally:
            resolving_model_ids.remove(model_id)
        effective_capabilities_by_model[model_id] = capabilities
        return capabilities

    for model in models:
        effective_capabilities(model)
    return missing_capabilities_by_model


def _merge_capabilities(
    capabilities: Iterable[SchemaRuntimeValidationCapabilities],
) -> SchemaRuntimeValidationCapabilities:
    """Return the capabilities any of ``capabilities`` has; ``()`` (a model on a cycle) has none."""
    merged: tuple[bool, ...] = ()
    for current in capabilities:
        merged = tuple(map(any, zip_longest(merged, current, fillvalue=False)))
    return merged


def _get_missing_capabilities(
    requirements: SchemaRuntimeValidationCapabilities,
    inherited_capabilities: SchemaRuntimeValidationCapabilities,
) -> SchemaRuntimeValidationCapabilities:
    return tuple(
        required and not inherited
        for required, inherited in zip_longest(requirements, inherited_capabilities, fillvalue=False)
    )


def render_rule_tables(rules: SchemaRuntimeValidation) -> tuple[str, ...]:
    """Render the tables of a class that its ``class_body_lines`` write; the template writes the other tables.

    A row is the raw path or the condition of a rule and what is checked there. An if/then/else of group rules is
    written as the conditional required rows are, with the group rules of each branch (``then_group_rules``,
    ``else_group_rules``) that the group evaluator of the core helper reads.
    """
    tables: tuple[tuple[str, bool, list[tuple[object, ...]]], ...] = (
        ("unique_items", rules.replace_unique_items, [rule.path for rule in rules.unique_items]),
        ("constant_types", rules.replace_constant_types, [(rule.path, rule.values) for rule in rules.constant_types]),
        (
            "conditional_bounds",
            False,
            [(rule.condition, rule.then_bounds, rule.else_bounds) for rule in rules.conditional_bounds],
        ),
        (
            "contains",
            rules.replace_contains,
            [(rule.path, (rule.matcher, rule.min_contains, rule.max_contains, rule.refs)) for rule in rules.contains],
        ),
        (
            "required_groups_paths",
            False,
            [
                (rule.path, (rule.group_rules, tuple(map(_conditional_group_row, rule.conditional_rules))))
                for rule in rules.required_group_paths
            ],
        ),
    )
    lines = [
        line
        for name, replaces, rows in tables
        if rows or replaces
        for line in (
            f"__json_schema_{name}__: ClassVar[tuple[tuple[object, ...], ...]] = (",
            *(f"    {stable_repr(row)}," for row in rows),
            ")\n",
        )
    ]
    if (count := rules.property_count) is None:
        return (*lines,)
    limits = f"({stable_repr(count.min_properties)}, {stable_repr(count.max_properties)})"
    return (f"__json_schema_property_count_rule__: ClassVar[tuple[Any, ...]] = {limits}", *lines)


def _conditional_group_row(rule: ConditionalGroupRules) -> dict[str, object]:
    return {
        "condition": rule.condition,
        "then_required_groups": (),
        "else_required_groups": (),
        "then_group_rules": rule.then_rules,
        "else_group_rules": rule.else_rules,
    }


def render_property_count_validation_base(class_name: str, base_class_name: str) -> str:
    return f"""class {class_name}({base_class_name}):
    __json_schema_property_count_rule__: ClassVar[tuple[Any, ...]] = ()

    @model_validator(mode='before')
    @classmethod
    def _validate_json_schema_property_count(cls, data: Any) -> Any:
        if not (rule := cls.__json_schema_property_count_rule__):
            return data
        if not (isinstance(data, dict) or isinstance(data, _Mapping)):
            return data
        property_count = len(data)
        min_properties, max_properties = rule
        if min_properties is not None and property_count < min_properties:
            raise ValueError(f'Expected at least {{min_properties}} properties')
        if max_properties is not None and property_count > max_properties:
            raise ValueError(f'Expected at most {{max_properties}} properties')
        return data"""


def render_constant_types_validation_base(
    class_name: str, base_class_name: str, *, matches_with_pydantic_core: bool = False
) -> str:
    """Render the shared validator base that rejects the other JSON type for the constants on raw paths.

    A path takes the steps of the uniqueItems paths; the value at its end is rejected where it is a boolean equal
    only to numbers of the constants, or a number equal only to booleans of them.
    """
    return _render_path_validation_base(
        f"class {class_name}({base_class_name}):",
        "constant_types",
        "values",
        """            if (
                isinstance(value, (int, float))
                and value in values
                and not any(
                    isinstance(value, bool) is isinstance(expected, bool) and value == expected
                    for expected in values
                )
            ):
                raise ValueError('Expected the JSON type of the schema constant')""",
        matches_with_pydantic_core=matches_with_pydantic_core,
    )


_CONTAINS_REF_CASE = """
            case '$ref':
                return cls._json_schema_contains_match(item, refs[expected], refs)"""
_CONTAINS_UNION_CASES = """
            case '$ref':
                answers, key = refs[-1], (id(item), expected)
                if key not in answers:
                    answers[key] = None
                    answers[key] = cls._json_schema_contains_match(item, refs[expected], refs)
                return answers[key]
            case 'anyOf' | 'oneOf' | 'not':
                matches = [cls._json_schema_contains_match(item, schema, refs) for schema in expected]
                answers = {
                    count == 1 if keyword == 'oneOf' else (count > 0) is (keyword == 'anyOf')
                    for count in range(matches.count(True), len(matches) - matches.count(False) + 1)
                }
                return answers.pop() if len(answers) == 1 else None"""
"""The cases of a module with unions; ``not`` has one member, and an answer is sure where every possible count gives it.

A value in an item is read once per ``$ref`` target (``refs`` ends with the answers) and is not known while it is read.
"""


_CONDITIONAL_CHECK = """            if counts[1] is counts[2] is None:
                matcher, _, _, refs = counts
                aliased = {name for name, field in cls.model_fields.items() if field.alias not in (None, name)}
                if isinstance(value, dict) and not aliased.isdisjoint(value):
                    return
                if cls._json_schema_contains_matches(cls._json_schema_open_nulls(value), matcher, refs) is False:
                    raise ValueError('Expected the input to match the then or else that its if selects')
                return
"""
_OPEN_NULLS_HELPER = """

    @classmethod
    def _json_schema_open_nulls(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return [item if item is None else cls._json_schema_open_nulls(item) for item in value]
        if isinstance(value, dict) or isinstance(value, _Mapping):
            return {
                name.value if isinstance(name, _Enum) else name: cls._json_schema_open_nulls(item)
                for name, item in value.items()
            }
        return ... if value is None or type(value).__name__.lower() == 'sentinel' else value"""
_OPEN_NULL_MATCH = """
        if item is ...:
            return cls._json_schema_contains_match(None, matcher, refs) or None"""
_OPEN_NULL_CASE = """
            case 'required' | 'properties' if mapping and not all(isinstance(name, str) for name in item):
                return None
            case 'required' | 'minProperties' | 'maxProperties' if (
                mapping and any(value is ... for value in item.values())
            ):
                answers = {
                    cls._json_schema_contains_keyword(names, keyword, expected, refs)
                    for names in (dict.fromkeys(item), {name: 0 for name, value in item.items() if value is not ...})
                }
                return answers.pop() if len(answers) == 1 else None"""
"""The check of a rule without counts, on an input whose nulls are open (``...``): a null, or a field that is not set.

A dump writes None for such a field, and an assignment the ``MISSING`` of ``--use-missing-sentinel``, so an answer is
sure where both readings give it. An input with the field name of an aliased property is not read: an assignment, or a
class that takes both names, has names the schema does not write. A key that is an enum member is its value, and a
mapping with a key that is still no string (a date, a UUID) may have any name.
"""


def render_contains_validation_base(
    class_name: str,
    base_class_name: str,
    *,
    matches_with_pydantic_core: bool = False,
    reads_unions: bool = False,
    reads_conditions: bool = False,
) -> str:
    """Render the shared validator base that counts the items of the arrays on raw paths that a matcher accepts.

    A path takes the steps of the uniqueItems paths. The matcher holds the keywords of the ``contains`` schema and
    reads them as JSON Schema does: a boolean is no number, ``1.0`` is an integer, a string keyword applies to a string
    only, a numeric one to a number only and an object one to an object only; ``const`` and ``enum`` use the JSON
    equality of the core helper this layer is then rendered on (``_json_schema_conditional_equal``). A subschema is a
    matcher or a boolean, and ``('$ref', index)`` reads the matcher ``refs[index]``. An item that is not a JSON value
    once enum members are read as their values (a model instance, a ``Decimal``) is not known to match: it counts
    toward the most matches but not the fewest, so that no such item gets a list rejected.
    ``reads_unions``: the matchers of the module have anyOf, oneOf or not (``_CONTAINS_UNION_CASES``).
    ``reads_conditions``: a class has if/then/elses (``_CONDITIONAL_CHECK``).
    """
    search = _pattern_search(matches_with_pydantic_core=matches_with_pydantic_core)
    walk = _render_path_validation_base(
        f"class {class_name}({base_class_name}):",
        "contains",
        "counts",
        (_CONDITIONAL_CHECK if reads_conditions else "")
        + """            if not isinstance(value, (list, tuple)):
                return
            matcher, min_contains, max_contains, refs = counts
            matches = [cls._json_schema_contains_matches(item, matcher, refs) for item in value]
            if min_contains is not None and len(matches) - matches.count(False) < min_contains:
                raise ValueError(f'Expected at least {min_contains} items to match contains')
            if max_contains is not None and matches.count(True) > max_contains:
                raise ValueError(f'Expected at most {max_contains} items to match contains')""",
        matches_with_pydantic_core=matches_with_pydantic_core,
    )
    cases = (_OPEN_NULL_CASE if reads_conditions else "") + (
        _CONTAINS_UNION_CASES if reads_unions else _CONTAINS_REF_CASE
    )
    open_match = _OPEN_NULL_MATCH if reads_conditions else ""
    return f"""{walk}{_OPEN_NULLS_HELPER if reads_conditions else ""}

    @classmethod
    def _json_schema_contains_matches(
        cls, item: Any, matcher: tuple[tuple[str, Any], ...], refs: tuple[Any, ...]
    ) -> bool | None:
        item = cls._json_schema_json_value(item)
        if not cls._json_schema_contains_has_kind(item):
            return None
        return cls._json_schema_contains_match(item, matcher, {"(*refs, {})" if reads_unions else "refs"})

    @classmethod
    def _json_schema_contains_has_kind(cls, value: Any) -> bool:
        return value is None or isinstance(value, (bool, int, float, str, list, tuple, dict, _Mapping))

    @classmethod
    def _json_schema_contains_is_json(cls, value: Any) -> bool:
        if value is None or isinstance(value, (bool, int, float, str)):
            return True
        if isinstance(value, list):
            return all(cls._json_schema_contains_is_json(item) for item in value)
        if isinstance(value, dict):
            return all(
                isinstance(name, str) and cls._json_schema_contains_is_json(item) for name, item in value.items()
            )
        return False

    @classmethod
    def _json_schema_contains_all(cls, outcomes: list[bool | None]) -> bool | None:
        if False in outcomes:
            return False
        return None if None in outcomes else True

    @classmethod
    def _json_schema_contains_match(cls, item: Any, matcher: Any, refs: tuple[Any, ...]) -> bool | None:{open_match}
        if isinstance(matcher, bool):
            return matcher
        return cls._json_schema_contains_all(
            [cls._json_schema_contains_keyword(item, keyword, expected, refs) for keyword, expected in matcher]
        )

    @classmethod
    def _json_schema_contains_keyword(
        cls, item: Any, keyword: str, expected: Any, refs: tuple[Any, ...]
    ) -> bool | None:
        number = isinstance(item, (int, float)) and not isinstance(item, bool)
        string = isinstance(item, str)
        mapping = isinstance(item, dict)
        match keyword:{cases}
            case 'allOf':
                return cls._json_schema_contains_all(
                    [cls._json_schema_contains_match(item, schema, refs) for schema in expected]
                )
            case _ if not cls._json_schema_contains_has_kind(item):
                return None
            case 'type':
                return any(
                    (name == 'null' and item is None)
                    or (name == 'boolean' and isinstance(item, bool))
                    or (name == 'integer' and number and (isinstance(item, int) or item.is_integer()))
                    or (name == 'number' and number)
                    or (name == 'string' and string)
                    or (name == 'array' and isinstance(item, (list, tuple)))
                    or (name == 'object' and (isinstance(item, dict) or isinstance(item, _Mapping)))
                    for name in expected
                )
            case 'const' | 'enum' if not cls._json_schema_contains_is_json(item):
                return None
            case 'const':
                return cls._json_schema_conditional_equal(item, expected)
            case 'enum':
                return any(cls._json_schema_conditional_equal(item, value) for value in expected)
            case 'pattern' | 'minLength' | 'maxLength' if string:
                return not (
                    (keyword == 'pattern' and not {search}(expected, item))
                    or (keyword == 'minLength' and len(item) < expected)
                    or (keyword == 'maxLength' and len(item) > expected)
                )
            case 'minimum' | 'exclusiveMinimum' | 'maximum' | 'exclusiveMaximum' | 'multipleOf' if number:
                return not (
                    (keyword == 'minimum' and item < expected)
                    or (keyword == 'exclusiveMinimum' and item <= expected)
                    or (keyword == 'maximum' and item > expected)
                    or (keyword == 'exclusiveMaximum' and item >= expected)
                    or (
                        keyword == 'multipleOf'
                        and (
                            not (item / expected).is_integer()
                            if isinstance(expected, float)
                            else item % expected != 0
                        )
                    )
                )
            case 'required' if mapping:
                return all(name in item for name in expected)
            case 'properties' if mapping:
                return cls._json_schema_contains_all(
                    [
                        cls._json_schema_contains_match(item[name], schema, refs)
                        for name, schema in expected
                        if name in item
                    ]
                )
            case 'additionalProperties' if mapping:
                declared_names, schema = expected
                return cls._json_schema_contains_all(
                    [
                        cls._json_schema_contains_match(value, schema, refs) if isinstance(name, str) else None
                        for name, value in item.items()
                        if name not in declared_names
                    ]
                )
            case 'minProperties' | 'maxProperties' if mapping:
                return not (
                    (keyword == 'minProperties' and len(item) < expected)
                    or (keyword == 'maxProperties' and len(item) > expected)
                )
        return True"""


def _render_path_validation_base(
    class_line: str,
    stem: str,
    rule_argument: str,
    end_check: str,
    *,
    matches_with_pydantic_core: bool,
) -> str:
    """Render a shared validator base that walks each rule's raw path and runs ``end_check`` on the value at its end.

    ``class_line`` is the line that opens the class. The steps are those of the uniqueItems paths; a rule is a
    ``path`` and the ``rule_argument`` that ``end_check`` reads. A step selects the names of a mapping by pattern
    with ``re.search``, or with pydantic-core's engine where ``matches_with_pydantic_core``
    (``_PATTERN_SEARCH_HELPER``, written in the class).
    """
    method = f"_validate_json_schema_{stem}_path"
    call = f"cls.{method}({{}}, path, position + 1, {rule_argument})"
    search = _pattern_search(matches_with_pydantic_core=matches_with_pydantic_core)
    helper = f"\n\n{_PATTERN_SEARCH_HELPER}" if matches_with_pydantic_core else ""
    return f"""{class_line}
    __json_schema_{stem}__: ClassVar[tuple[tuple[object, ...], ...]] = (){helper}

    @model_validator(mode='before')
    @classmethod
    def _validate_json_schema_{stem}(cls, data: Any) -> Any:
        for path, {rule_argument} in cls.__json_schema_{stem}__:
            cls.{method}(data, path, 0, {rule_argument})
        return data

    @classmethod
    def {method}(
        cls,
        value: Any,
        path: tuple[object, ...],
        position: int,
        {rule_argument}: tuple[object, ...],
    ) -> None:
        if position == len(path):
{end_check}
            return

        match path[position]:
            case None:
                if not isinstance(value, (list, tuple)):
                    return
                for item in value:
                    {call.format("item")}
            case ('__json_schema_array_tail__', int() as start):
                if not isinstance(value, (list, tuple)):
                    return
                for item in value[start:]:
                    {call.format("item")}
            case int() as index:
                if isinstance(value, (list, tuple)) and index < len(value):
                    {call.format("value[index]")}
            case '__json_schema_mapping_values__':
                if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                    return
                for item in value.values():
                    {call.format("item")}
            case ('__json_schema_mapping_pattern_values__', str() as pattern, None):
                if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                    return
                for name, item in value.items():
                    if {search}(pattern, name):
                        {call.format("item")}
            case ('__json_schema_mapping_additional_values__', tuple() as declared_name_groups, tuple() as patterns):
                if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                    return
                declared_names = {{
                    next((name for name in names if name in value), None)
                    for names in declared_name_groups
                }}
                for name, item in value.items():
                    if name in declared_names or any({search}(pattern, name) for pattern in patterns):
                        continue
                    {call.format("item")}
            case tuple() as input_names:
                if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                    return
                for name in input_names:
                    if name in value:
                        {call.format("value[name]")}
                        return"""


_PATTERN_SEARCH_HELPER = """    __json_schema_pattern_matchers__: ClassVar[dict[str, Any]] = {}

    @classmethod
    def _json_schema_pattern_search(cls, pattern: str, text: str) -> bool:
        if (matcher := cls.__json_schema_pattern_matchers__.get(pattern)) is None:
            matcher = cls.__json_schema_pattern_matchers__[pattern] = _SchemaValidator(
                _core_schema.str_schema(pattern=pattern, strict=True)
            ).isinstance_python
        return matcher(text)"""
"""The class members that find a pattern in a string with pydantic-core's engine, as ``re.search`` finds it.

pydantic-core searches a ``str`` pattern anywhere in the text, in time linear in its length; its engine builds each
pattern once, and the validator built from it answers whether a string, a subclass or a ``str`` enum member included,
holds a match. Only the patterns it finds where ``re.search`` does reach it (``searches_alike``,
``patterns_matched_with_python_re``).
"""


def _pattern_search(*, matches_with_pydantic_core: bool) -> str:
    return "cls._json_schema_pattern_search" if matches_with_pydantic_core else "re.search"


_GROUP_ROWS: tuple[tuple[str, str, str], ...] = (
    ("has_required_groups", "oneOf", "one_of"),
    ("has_required_groups", "anyOf", "any_of"),
    ("has_not_required_groups", "not", "not"),
)
_GROUP_RULES_HELPER = """    @classmethod
    def _validate_json_schema_group_rules(
        cls,
        data: Any,
        group_rules: tuple[Any, ...],
        conditional_rules: tuple[Any, ...],
    ) -> None:
        if not (isinstance(data, dict) or isinstance(data, _Mapping)):
            return
        for keyword, groups in group_rules:
            present = sum(all(any(name in data for name in names) for names in group) for group in groups)
            if keyword == 'oneOf' and present != 1:
                raise ValueError('Expected exactly one required property group to be present')
            if keyword == 'anyOf' and not present:
                raise ValueError('Expected at least one required property group to be present')
            if keyword == 'not' and present:
                raise ValueError('Expected required property group to be absent')
            if keyword == 'required' and present != len(groups):
                raise ValueError('Required properties are missing')
            if keyword == 'conditional' and present != len(groups):
                raise ValueError('Conditional required properties are missing')
        for rule in conditional_rules:
            branch = 'then' if cls._json_schema_condition_matches(data, rule['condition']) else 'else'
            cls._validate_json_schema_group_rules(
                data,
                (('conditional', rule[f'{branch}_required_groups']), *rule.get(f'{branch}_group_rules', ())),
                (),
            )"""
_CONDITION_HELPER = """    @classmethod
    def _json_schema_condition_matches(cls, data: Any, condition: tuple[Any, ...]) -> bool:
        return all(
            next(
                (
                    not expected
                    or cls._json_schema_conditional_any(data[name], expected)
                    for name in names
                    if name in data
                ),
                False,
            )
            for names, expected in condition
        )"""
_JSON_VALUE_HELPER = """    @classmethod
    def _json_schema_json_value(cls, value: Any) -> Any:
        if isinstance(value, _Enum):
            return cls._json_schema_json_value(value.value)
        if isinstance(value, (list, tuple)):
            return type(value)(cls._json_schema_json_value(item) for item in value)
        if isinstance(value, dict) or isinstance(value, _Mapping):
            return {key: cls._json_schema_json_value(item) for key, item in value.items()}
        return value"""
_ANY_LIST = ("type(value)(", "(list if isinstance(value, list) else tuple)(")
"""What ``_JSON_VALUE_HELPER`` builds, and what also reads a list or tuple class with a constructor of its own."""
_JSON_EQUALITY_HELPER = """    @classmethod
    def _json_schema_conditional_any(cls, value: Any, expected: Any) -> bool:
        value = cls._json_schema_json_value(value)
        return any(cls._json_schema_conditional_equal(value, item) for item in expected)

    @classmethod
    def _json_schema_conditional_equal(cls, value: Any, expected: Any) -> bool:
        match expected:
            case bool():
                return isinstance(value, bool) and value == expected
            case int() | float():
                return not isinstance(value, bool) and value == expected
            case dict():
                return (
                    (isinstance(value, dict) or isinstance(value, _Mapping))
                    and len(value) == len(expected)
                    and all(
                        key in value
                        and cls._json_schema_conditional_equal(value[key], item)
                        for key, item in expected.items()
                    )
                )
            case list():
                return (
                    isinstance(value, list)
                    and len(value) == len(expected)
                    and all(
                        cls._json_schema_conditional_equal(item, other)
                        for item, other in zip(value, expected, strict=True)
                    )
                )
        return value == expected"""


INSTANCES_HELPER = """    @model_validator(mode='before')
    @classmethod
    def _validate_json_schema_instances(cls, data: Any) -> Any:
        if hasattr(data, 'model_dump') and not cls.__pydantic_root_model__:
            return data
        rules = ('required_group_rules', 'conditional_bounds', 'unique_items', 'contains', 'required_groups_paths')
        errors: list[ValueError] = []
        for form in range(1, 8):
            if (written := cls._json_schema_written(data, form)) is data:
                return data
            try:
                for rule in rules:
                    if (validate := getattr(cls, f'_validate_json_schema_{rule}', None)) is not None:
                        validate(written)
                return data
            except ValueError as error:
                errors.append(error)
        raise errors[0]

    @classmethod
    def _json_schema_written(cls, value: Any, form: int) -> Any:
        if value is None or isinstance(value, (str, int, float)):
            return value
        if hasattr(value, 'model_dump'):
            unset, none, defaults = bool(form & 1), bool(form & 2), bool(form & 4)
            left_out = {'exclude_unset': unset, 'exclude_none': none, 'exclude_defaults': defaults}
            try:
                written = value.model_dump(mode='json', by_alias=True, warnings=False, **left_out)
            except Exception:  # noqa: BLE001
                return value
            return written if isinstance(written, dict) or getattr(value, '__pydantic_root_model__', False) else value
        if isinstance(value, (list, tuple)):
            items = [cls._json_schema_written(item, form) for item in value]
            return value if all(item is held for item, held in zip(items, value, strict=True)) else items
        if isinstance(value, dict) or isinstance(value, _Mapping):
            members = {name: cls._json_schema_written(item, form) for name, item in value.items()}
            return value if all(members[name] is item for name, item in value.items()) else members
        return value"""
"""The members of the core helper that run a model's rules once more on an input that holds model instances, each as
its own ``model_dump`` writes it as JSON (``--schema-validator-check-instances``).

An instance has no one JSON form, so the rules refuse the input only where they refuse each of the forms 1 to 7: a set
of what is left out, the members that were not given (1), the null ones (2) and the ones equal to their default (4).
Form 0 is not read: it holds every optional member, so no rule that asks for one would refuse. An input that is itself
an instance (``from_attributes``) stays unread, except a root model's, whose value it is; so does an instance whose
``model_dump`` fails (bytes that are no text) or writes no object. The rules on patternProperties, property counts and
constant types need no second run. Written last in its class, the validator runs before the patternProperties rules
turn values into instances.
"""


def render_core_rule_helpers(facts: Mapping[str, bool]) -> str:
    """Render the part of the core helper that checks the required-property groups and reads JSON values.

    One evaluator (``_validate_json_schema_group_rules``) checks every group rule: the ``oneOf``, ``anyOf`` and
    ``not`` rows of a model, the ``required`` groups of the branch an if/then/else selects and the rule sets of
    the raw paths; it reads a property by any of its input names. One condition evaluator
    (``_json_schema_condition_matches``) reads an if condition, for this part and for the conditional bounds layer:
    a property by the first of its input names the input holds, the one the field's value comes from, with JSON
    equality (a boolean is no number). Where the template selects names by pattern with pydantic-core's engine
    (``matches_with_pydantic_core``), the members that do it (``_PATTERN_SEARCH_HELPER``). ``facts`` are those of the
    module's rules; each piece is written where a rule reads it.
    """
    rows = [
        f"    __json_schema_{stem}_required_groups__: ClassVar[tuple[Any, ...]] = ()"
        for fact, _keyword, stem in _GROUP_ROWS
        if facts.get(fact)
    ]
    if facts.get("has_conditional_required"):
        rows.append("    __json_schema_conditional_required__: ClassVar[tuple[Any, ...]] = ()")
    parts: list[str] = []
    if rows:
        group_rules = "".join(
            f"\n                *(('{keyword}', groups) for groups in cls.__json_schema_{stem}_required_groups__),"
            for fact, keyword, stem in _GROUP_ROWS
            if facts.get(fact)
        )
        group_rules = f"({group_rules}\n            )" if group_rules else "()"
        conditional_rules = (
            "cls.__json_schema_conditional_required__" if facts.get("has_conditional_required") else "()"
        )
        parts.append(
            "\n".join(rows)
            + f"""

    @model_validator(mode='before')
    @classmethod
    def _validate_json_schema_required_group_rules(cls, data: Any) -> Any:
        cls._validate_json_schema_group_rules(
            data,
            {group_rules},
            {conditional_rules},
        )
        return data"""
        )
    if rows or facts.get("has_required_group_paths"):
        parts.append(_GROUP_RULES_HELPER)
    if facts.get("has_conditions"):
        parts.append(_CONDITION_HELPER)
    if facts.get("has_json_value"):
        parts.append(_JSON_VALUE_HELPER.replace(*_ANY_LIST) if facts.get("has_contains_unions") else _JSON_VALUE_HELPER)
    if facts.get("has_conditional_json_equality"):
        parts.append(_JSON_EQUALITY_HELPER)
    if facts.get("matches_with_pydantic_core") and (
        facts.get("has_pattern_properties") or facts.get("has_unique_items_regex_paths")
    ):
        parts.append(_PATTERN_SEARCH_HELPER)
    return "\n\n".join(parts)


def render_required_group_paths_validation_base(
    class_name: str, base_class_name: str, *, matches_with_pydantic_core: bool = False
) -> str:
    """Render the shared validator base that checks the group rule sets of the objects on raw paths.

    A path takes the steps of the uniqueItems paths; the object at its end is checked by the group evaluator of the
    core helper this layer is rendered on (``_validate_json_schema_group_rules``), which leaves a value that is not a
    mapping unchecked.
    """
    return _render_path_validation_base(
        f"class {class_name}({base_class_name}):",
        "required_groups_paths",
        "rules",
        "            cls._validate_json_schema_group_rules(value, *rules)",
        matches_with_pydantic_core=matches_with_pydantic_core,
    )


_RELEASED_CONDITION_MATCHES = """all(
                next(
                    (
                        not expected
                        or cls._json_schema_conditional_any(data[name], expected)
                        for name in names
                        if name in data
                    ),
                    False,
                )
                for names, expected in condition
            )"""
"""The condition check of 0.106.0, which reads the condition with the ``_json_schema_conditional_any`` of the core
helper a user's template writes."""


def render_conditional_bounds_validation_base(
    class_name: str, base_class_name: str, *, released_condition: bool = False
) -> str:
    """Render the shared validator base that checks the numeric bounds of the branch an if/then/else selects.

    The condition is read by the condition evaluator of the core helper this layer is rendered on
    (``_json_schema_condition_matches``), or, with ``released_condition``, by the check 0.106.0 wrote, which the core
    helper a user's template overrides serves; a bound reads a property by the first of its input names the input
    holds, the one the field's value comes from. A bound applies to a JSON number only.
    """
    condition_matches = (
        _RELEASED_CONDITION_MATCHES if released_condition else "cls._json_schema_condition_matches(data, condition)"
    )
    return f"""class {class_name}({base_class_name}):
    __json_schema_conditional_bounds__: ClassVar[tuple[tuple[object, ...], ...]] = ()

    @model_validator(mode='before')
    @classmethod
    def _validate_json_schema_conditional_bounds(cls, data: Any) -> Any:
        if not (isinstance(data, dict) or isinstance(data, _Mapping)):
            return data
        for condition, then_bounds, else_bounds in cls.__json_schema_conditional_bounds__:
            condition_matches = {condition_matches}
            for names, keyword, limit in then_bounds if condition_matches else else_bounds:
                value = cls._json_schema_json_value(next((data[name] for name in names if name in data), None))
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    continue
                if (
                    (keyword == 'minimum' and value < limit)
                    or (keyword == 'exclusiveMinimum' and value <= limit)
                    or (keyword == 'maximum' and value > limit)
                    or (keyword == 'exclusiveMaximum' and value >= limit)
                ):
                    raise ValueError(f'Expected {{keyword}} {{limit}}')
        return data"""
