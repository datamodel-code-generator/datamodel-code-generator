"""Base classes for data model generation.

Provides ConstraintsBase for field constraints, DataModelFieldBase for field
representation, and DataModel as the abstract base for all model types.
"""

from __future__ import annotations

import ast as ast
import operator
import re
import sys
from abc import ABC, abstractmethod
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass as dataclass
from functools import cached_property, lru_cache
from hashlib import sha256
from itertools import accumulate as accumulate
from itertools import (
    chain,
    takewhile,
)
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from threading import RLock
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Final,
    Literal,
    NamedTuple,
    Optional,
    Protocol,
    TypeAlias,
    TypedDict,
    TypeVar,
    cast,
)
from warnings import warn

from pydantic import ConfigDict, Field
from typing_extensions import Required, Self, Sentinel, deprecated, final, override

from datamodel_code_generator import _mro
from datamodel_code_generator._caches import BoundedLru, cached_path_exists
from datamodel_code_generator._constraint_applicability import (
    UNION_SIBLING_CONSTRAINTS_KEY,
    VALUES_AS_WRITTEN_KEY,
    render_drop,
)
from datamodel_code_generator._context_scope import context_values
from datamodel_code_generator._format_types import (
    NEWEST_TARGET,
    PythonVersion,
)
from datamodel_code_generator._free_names import numbered_class as _numbered_class
from datamodel_code_generator._graph_links import add_child, base_owners, chain_root, data_type_children, nearest_field
from datamodel_code_generator._internal_utils import get_most_of_parent as get_most_of_parent
from datamodel_code_generator._internal_utils import (
    to_hashable,
)
from datamodel_code_generator._message_text import for_count, require_extra
from datamodel_code_generator._model_keys import FieldKey, ModelKey, model_key_of, names_by_path
from datamodel_code_generator._module_paths import flat_name, written_name
from datamodel_code_generator._parse_memo import (
    MemoTable,
    bump_deep,
    bump_field,
    bump_model,
    forget,
    memoized,
    note_reads,
)
from datamodel_code_generator._paths import absolute_form
from datamodel_code_generator._python_syntax import (
    _normalize_string,
    _single_line_docstring,
    call_text,
    escape_docstring,
    format_docstring,
    inline_comment_safe,
    keyword_argument,
)
from datamodel_code_generator._python_syntax import comment_safe as comment_safe
from datamodel_code_generator._records import record
from datamodel_code_generator._reference_graph import EdgeKind, GraphSnapshot, walk_graph
from datamodel_code_generator._requirements import REQUIREMENTS, backport_path, python_target_meets
from datamodel_code_generator._shared_types import Error
from datamodel_code_generator._target_unicode import host_identifiers as host_identifiers
from datamodel_code_generator._target_unicode import host_parsable as host_parsable
from datamodel_code_generator._target_unicode import (
    is_importable_part,
)
from datamodel_code_generator._user_keys import template_data_keys
from datamodel_code_generator.enums import DataclassArguments
from datamodel_code_generator.imports import IMPORT_ANNOTATED as IMPORT_ANNOTATED
from datamodel_code_generator.imports import IMPORT_ANY as IMPORT_ANY
from datamodel_code_generator.imports import IMPORT_OPTIONAL as IMPORT_OPTIONAL
from datamodel_code_generator.imports import IMPORT_UNION as IMPORT_UNION
from datamodel_code_generator.imports import (
    Import,
)
from datamodel_code_generator.model import _field_imports
from datamodel_code_generator.model._decisions.assignment import (
    AssignmentInputs,
    DataclassVisibility,
    ModelWritten,
    PydanticDataclassWritten,
    classify_assignment,
    excluded_from_init,
    participates_in_constructor,
    requires_value,
)
from datamodel_code_generator.model._decisions.hashability import (
    HashClassFacts,
    SetItemHash,
    class_set_item_hash,
    dict_key_takes_root_type,
    keeps_builtin_hash,
    set_items_may_keep_builtin_hash,
)
from datamodel_code_generator.model._decisions.literal_default import const_type, decide_literal_default
from datamodel_code_generator.model._field_imports import (
    _TypingImportNames as _TypingImportNames,
)
from datamodel_code_generator.model._render_plan import (
    DEFAULT_VALUE,
    PLAIN_ANNOTATION,
    RENDER_READY,
    AssignmentFacts,
    FieldDefault,
    FieldRenderPlan,
    Kwarg,
    RuleId,
    Why,
    frozen_field_hint,
    visible_nested_factories,
)
from datamodel_code_generator.model._rendered_names import (
    FieldNameBindings,
    _bind_bare_loads,
    _bind_field_expressions,
    _class_body_assignments,
    _ClassAttributeKind,
    _composed_aliases,
)
from datamodel_code_generator.python_literal import (
    PythonRuntimeExpression,
    _make_internal_type_expression,
    _make_referencing_type_expression,
    _ValueCall,
    message_repr,
    represent_python_value,
    stable_pformat,
    stable_repr,
)
from datamodel_code_generator.reference import FIELD_ORIGIN_KEY, FieldOrigin, Reference, _BaseModel
from datamodel_code_generator.types import (
    ANY,
    NONE,
    DataType,
    Nullable,
    _annotated_alias_value,
    _copy_data_type,
    _hint_null,
    _hints_in_one_string,
    _uses_default_attr,
    _value_members,
    chain_as_tuple,
    merge_normalized_constraint,
    strict_number_constraint,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Generator, Hashable, Iterable, Iterator, Mapping, Sequence
    from os import DirEntry

    from jinja2 import Environment, Template

    from datamodel_code_generator import types as _types
    from datamodel_code_generator._constraint_applicability import ConstraintOptions, OutputKeywords, RenderDrop
    from datamodel_code_generator._reference_graph import ReachedModels
    from datamodel_code_generator._requirements import PydanticConstruct
    from datamodel_code_generator.enums import TargetPydanticVersion
    from datamodel_code_generator.imports import Imports
    from datamodel_code_generator.model import runtime_validation as _runtime_validation
    from datamodel_code_generator.model._decisions.assignment import AssignmentRow, DefaultState, WrittenAssignment
    from datamodel_code_generator.model._decisions.literal_default import LiteralDefault
    from datamodel_code_generator.model._decisions.nullability import FieldNullSource
    from datamodel_code_generator.model._render_plan import (
        NestedFactoryMetadata,
        Omitted,
        PlannedField,
        RenderInputs,
        RenderReady,
    )
    from datamodel_code_generator.reference import FieldOriginKind, SchemaLocation
    from datamodel_code_generator.types import ModelForm

TEMPLATE_DIR: Path = Path(__file__).parents[0] / "template"


def overrides_builtin_templates(directory: Path) -> bool:
    """Return whether a custom template directory overrides the builtin templates: any directory but the builtin one."""
    return directory.resolve() != TEMPLATE_DIR.resolve()


_SCHEMA_RUNTIME_VALIDATION_HELPERS_TEMPLATE_FILE_PATH = "pydantic_v2/schema_runtime_validation_helpers.jinja2"
"""The helper template of ``BaseModel.SCHEMA_RUNTIME_VALIDATION_HELPERS_TEMPLATE_FILE_PATH``, which the parser reads."""


def _overrides_runtime_validation_helper(directory: Path | None) -> bool:
    """Return whether a custom template directory writes its own schema runtime validation helper template."""
    return (
        directory is not None
        and overrides_builtin_templates(directory)
        and (directory / _SCHEMA_RUNTIME_VALIDATION_HELPERS_TEMPLATE_FILE_PATH).is_file()
    )


_ADDITIONAL_PROPERTIES_REFERENCE_CLASSES_TEMPLATE_DATA_KEY = "additionalPropertiesReferenceClasses"
_ADDITIONAL_PROPERTIES_TEMPLATE_DATA_KEY = "additionalProperties"
_ADDITIONAL_PROPERTIES_TYPE_TEMPLATE_DATA_KEY = "additionalPropertiesType"
_FORBID_UNKNOWN_FIELDS_TEMPLATE_DATA_KEY = "_forbid_unknown_fields"
"""Set under --use-msgspec-forbid-unknown-fields on a model whose schema admits no property but its own, and on every
model with --extra-fields forbid."""
_REDECLARED_FIELDS_KEY: Final = "redeclared_python_rejected_fields"
"""The copies of inherited fields a Pydantic dataclass writes without a pattern its engine cannot build (#7452)."""
_HINT_BODY_TYPES_KEY: Final = "_hint_body_types"
"""The copy a field keeps of each type naming a model that its hint writes from a type alias body, beside the type, by
the ``id`` of the type (``GenerationStore.record_hint_body_types``)."""
_DEFAULT_NAMED_TYPES_KEY: Final = "_default_named_types"
"""The copy a field keeps of each type of another field's type that names a model its default builds or an enum its
default holds a member of, by the ``id`` of the type (``GenerationStore.record_default_named_types``)."""
_BUILT_DEFAULT_KEY: Final = "_built_default"
"""The call that builds the dataclass of a field's object default as released, which the built-in renderer writes in
place of the object (``GenerationStore.record_built_default``)."""
_UNBUILT_DEFAULT_KEY: Final = "_unbuilt_default"
"""Whether the runtime would build the models of a field's default without end, so the field keeps the JSON value and
the runtime builds none of it (``GenerationStore.withdraw_default_build``)."""
_HINT_ALIAS_VALUES_KEY: Final = "_hint_alias_values"
"""The values of the evaluated type aliases that the hint of a field writes in their place, by the ``id`` of the
reference to the alias (``GenerationStore.record_hint_alias_values``)."""
# This key remains part of the legacy template contract, including custom outputs.
_USE_TYPED_DICT_BACKPORT_TEMPLATE_DATA_KEY = "use_typeddict_backport"
_USE_CLOSED_TYPED_DICT_TEMPLATE_DATA_KEY = "use_closed_typed_dict"
_KEEP_FALSE_DATACLASS_ARGUMENTS_TEMPLATE_DATA_KEY = "keep_false_dataclass_arguments"
_KEEP_INHERITED_DATACLASS_CONFIG_TEMPLATE_DATA_KEY = "keep_inherited_dataclass_config"
_MERGE_CONFIG_OF_GENERATED_BASES_TEMPLATE_DATA_KEY = "merge_config_of_generated_bases"
_MODULE_NAME_INVALID_CHAR_PATTERN = re.compile(r"[^0-9a-zA-Z_]")
_MODULE_NAME_INVALID_CHAR_WITH_DOTS_PATTERN = re.compile(r"[^0-9a-zA-Z_.]")
_MAX_MISSING_CUSTOM_TEMPLATE_SUBDIRS = 128
_MAX_CUSTOM_TEMPLATE_SIGNATURES = 128
_MAX_CUSTOM_TEMPLATE_DEPENDENCIES = 128
_ORIGINAL_TEMPLATE_LOADER_MARKER = "__datamodel_code_generator_original_template_loader__"
_COMPILED_PATTERN_KEY = "_compiled_python_pattern"
_NESTED_MODEL_DEFAULT_FACTORY_ORDER_KEY = "_nested_model_default_factory_order"
_NESTED_MODEL_DEFAULT_FACTORY_RECURSIVE_KEYS_KEY = "_nested_model_default_factory_recursive_keys"
_PATH_PARTNER_KEY = "_path_partner_model_key"
_REQUIRED_INHERITED_DEFAULT_FACTORY_KEY = "_required_inherited_default_factory"
_REUSE_PATH_SUFFIX: Final = "/reuse"
"""The suffix of the path of the empty subclass reuse makes of a model (``DataModel.create_reuse_model``): no resolver
key holds it, and the target binding takes it off to find the schema and the model it replaced."""
_UNTAKEN_CONSTRAINTS_KEY = "_untaken_constraints"
_MEMBER_UNTAKEN_CONSTRAINTS_KEY = "_member_untaken_constraints"
_OVERRIDDEN_CONSTRAINTS_KEY = "_overridden_constraints"
_HELPER_RULES_KEY = "_schema_rules_of_helper"
_RUNTIME_EXPRESSION_IMPORTS_FIELD_KEY = "_runtime_expression_imports"
_EXTRA_TEMPLATE_DATA_MAPPING_ERROR = "extra template data must be a dictionary"
_EXTRA_TEMPLATE_DATA_KEY_ERROR = "extra template data keys must be strings"
_DATACLASS_ARGUMENTS_MAPPING_ERROR = "dataclass_arguments must be a dictionary"
_DATACLASS_ARGUMENTS_KEY_ERROR = "dataclass_arguments keys must be strings"
_TEMPLATE_DATA_MODEL_VALUE_ERRORS: dict[str, str] = {
    "dataclass_arguments": _DATACLASS_ARGUMENTS_MAPPING_ERROR,
    "description": "description must be a string",
    "decorators": "decorators must be a list of strings",
    "methods": "methods must be a list of strings",
}
_TEMPLATE_DATA_OVERRIDABLE_KEYS: frozenset[str] = frozenset({*_TEMPLATE_DATA_MODEL_VALUE_ERRORS, "base_class"})
_TEMPLATE_DATA_RENAME_HINT = "; rename a model with --model-name-map or --class-name"
_DATACLASS_ARGUMENT_NAMES: frozenset[str] = frozenset(DataclassArguments.__annotations__)
_BUILTIN_TEMPLATE_INTERNAL_DATA_KEYS: frozenset[str] = frozenset({
    "class_body_lines",
    "config_items",
    "schema_runtime_validation",
    "schema_runtime_validation_base_class_name",
    "schema_runtime_validation_use_base",
    "sequence_base_class",
    "sequence_item_type",
    "sequence_slice_type",
    "_safe_config_items",
    "typed_dict_kwargs",
    "typed_dict_kwargs_suffix",
})
_RESOLVE_REFERENCE_ACTION_CAPABILITIES_MARKER = "__datamodel_code_generator_resolve_reference_action_capabilities__"
MroT = TypeVar("MroT")
_ModelT = TypeVar("_ModelT", bound="DataModel")
_BuiltT = TypeVar("_BuiltT")
_CustomTemplateSignature = bytes


@record
class ResolveReferenceActionCapabilities:
    """Output-owned behavior used by parser resolve-action fast paths."""

    filter_forward_references: bool = False
    generated_formatter_safe: bool = False


_DEFAULT_RESOLVE_REFERENCE_ACTION_CAPABILITIES = ResolveReferenceActionCapabilities()


def _compiled_patterns(field: DataModelFieldBase) -> Iterator[tuple[str, DataType]]:
    """Yield each pattern a field writes compiled with ``re.compile``, with the type that holds it.

    The pattern of its ``Field()`` call (``_COMPILED_PATTERN_KEY``) and those of its constrained types; Pydantic matches
    a compiled pattern with Python's ``re`` whatever the config selects.
    """
    if isinstance(compiled := field.extras.get(_COMPILED_PATTERN_KEY), PythonRuntimeExpression):
        yield str(compiled), field.data_type
    for data_type in field.data_type.all_data_types:
        if isinstance(pattern := (data_type.kwargs or {}).get("pattern"), PythonRuntimeExpression):
            yield str(pattern), data_type


def declare_resolve_reference_action_capabilities(
    action: Callable[[Iterable[str]], str],
    *,
    filter_forward_references: bool = False,
    generated_formatter_safe: bool = False,
) -> Callable[[Iterable[str]], str]:
    """Attach immutable output-owned capabilities to a resolve action."""
    action.__dict__[_RESOLVE_REFERENCE_ACTION_CAPABILITIES_MARKER] = ResolveReferenceActionCapabilities(
        filter_forward_references=filter_forward_references,
        generated_formatter_safe=generated_formatter_safe,
    )
    return action


def get_resolve_reference_action_capabilities(action: object) -> ResolveReferenceActionCapabilities:
    """Return immutable output capabilities, failing closed for custom callables."""
    capabilities = getattr(action, _RESOLVE_REFERENCE_ACTION_CAPABILITIES_MARKER, None)
    return (
        capabilities
        if isinstance(capabilities, ResolveReferenceActionCapabilities)
        else _DEFAULT_RESOLVE_REFERENCE_ACTION_CAPABILITIES
    )


class _CustomTemplateDependencies:
    """Bounded file metadata observed by one custom-template loader tree."""

    __slots__ = ("directories", "incomplete", "overflow", "paths")

    def __init__(self) -> None:
        self.paths: dict[Path, tuple[int, ...] | None] = {}
        self.directories: dict[Path, _CustomTemplateSignature | None] = {}
        self.overflow = False
        self.incomplete = False

    def require_full_scan(self) -> None:
        """Capture external baselines before the first unobserved dependency is read."""
        if self.overflow:
            return
        self.overflow = True
        for directory in self.directories:
            self.directories[directory] = _get_custom_template_signature(directory)

    @property
    def needs_full_scan(self) -> bool:
        """Check the complete root when no bounded file inventory is available."""
        return self.overflow or not self.paths


class _MissingCustomTemplateState:
    """Bounded bookkeeping for mutable custom-template directories."""

    __slots__ = ("count", "dependencies", "lock", "overflow", "paths", "signatures")

    def __init__(self) -> None:
        self.lock = RLock()
        self.reset()

    def reset(self) -> None:
        """Forget every remembered missing path, signature and dependency."""
        self.paths: dict[Path, tuple[Path, ...]] = {}
        self.signatures: BoundedLru[Path, _CustomTemplateSignature] = BoundedLru()
        self.dependencies: dict[Path, _CustomTemplateDependencies] = {}
        self.count = 0
        self.overflow = False


_missing_custom_template_state = _MissingCustomTemplateState()


def _safe_extra_template_data(
    extra_template_data: dict[str, Any],
    internal_template_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return built-in template context without user-controlled Python fragments.

    ``extra_template_data`` remains deliberately unrestricted for custom Jinja
    templates. Built-in templates, however, have a small set of values that
    are rendered as Python syntax rather than data. Project code places those
    values in ``internal_template_data`` so user JSON cannot turn an extension
    value into generated code. Rejecting a reserved user key is intentional:
    silently ignoring a requested code-generation change would be surprising.
    """
    normalized_template_data = _normalize_template_data_keys(extra_template_data)
    if not normalized_template_data and not internal_template_data:
        return normalized_template_data
    internal_template_data = internal_template_data or {}
    comment = normalized_template_data.get("comment")
    if unsafe_keys := _BUILTIN_TEMPLATE_INTERNAL_DATA_KEYS.intersection(normalized_template_data):
        keys = ", ".join(sorted(unsafe_keys))
        msg = (
            f"{keys} is reserved for generator-owned built-in template data. "
            "Use --custom-template-dir to render trusted custom template data instead."
        )
        raise Error(msg)
    if isinstance(comment, str):
        comment = _normalize_string(comment)
    elif comment is not None:
        comment = _normalize_string(str(comment))
    if comment is None and not internal_template_data:
        return normalized_template_data

    safe_template_data = normalized_template_data
    if comment is not None:
        safe_template_data["comment"] = inline_comment_safe(comment)
    safe_template_data.update(internal_template_data)
    return safe_template_data


def _normalize_template_data_keys(extra_template_data: dict[str, Any]) -> dict[str, Any]:
    """Canonicalize public template keys before inspecting or forwarding them.

    A ``str`` subclass may give a mapping a stateful ``__hash__`` implementation.
    Never use such a key for the reserved-key check or for ``**kwargs`` rendering:
    either could observe a different hash value.  Always return an ordinary
    dictionary, including for an empty subclass whose truthiness or ``items``
    protocol might lie to the renderer.
    """
    if not isinstance(extra_template_data, dict):
        raise Error(_EXTRA_TEMPLATE_DATA_MAPPING_ERROR)

    normalized_template_data: dict[str, Any] = {}
    for key, value in dict.items(extra_template_data):
        if not isinstance(key, str):
            raise Error(_EXTRA_TEMPLATE_DATA_KEY_ERROR)
        normalized_key = _normalize_string(key)
        if normalized_key in normalized_template_data:
            msg = f"extra template data contains duplicate key {message_repr(normalized_key)}"
            raise Error(msg)
        normalized_template_data[normalized_key] = value
    return normalized_template_data


def _written_dataclass_arguments(arguments: Mapping[str, Any], *, keep_false: bool) -> dict[str, Any]:
    """Return the decorator arguments a dataclass writes: those set, and those set to False when ``keep_false``.

    The built-in templates write them by the same rule, reading ``keep_false_dataclass_arguments`` of the template
    data (``--keep-false-dataclass-arguments``). An argument the decorator leaves out takes its default, so ``eq=False``
    left out compares by value, as ``eq`` does by default.
    """
    return {
        name: value for name, value in arguments.items() if value is not None and (keep_false or value is not False)
    }


def _mark_forbids_unknown_fields(template_data: dict[str, Any]) -> None:
    """Mark the template data of a model whose schema admits no property but its own.

    The parser marks it under --use-msgspec-forbid-unknown-fields, and a msgspec Struct reads it.
    """
    template_data[_FORBID_UNKNOWN_FIELDS_TEMPLATE_DATA_KEY] = True


def _forbids_unknown_fields_marked(template_data: Mapping[str, Any]) -> bool:
    """Return whether ``_mark_forbids_unknown_fields`` marked the template data of a model."""
    return bool(template_data.get(_FORBID_UNKNOWN_FIELDS_TEMPLATE_DATA_KEY))


def _order_refusals(arguments: Mapping[str, bool]) -> list[str]:
    """Return why ``dataclass()`` refuses ``order=True`` beside ``eq=False``: it raises ``ValueError``."""
    return ["order=True needs eq=True"] if arguments.get("order") and arguments.get("eq") is False else []


def _safe_dataclass_arguments(dataclass_arguments: Any) -> dict[str, bool]:
    """Snapshot and validate decorator arguments consumed as Python syntax."""
    if not isinstance(dataclass_arguments, dict):
        raise Error(_DATACLASS_ARGUMENTS_MAPPING_ERROR)

    safe_arguments: dict[str, bool] = {}
    for key, value in dict.items(dataclass_arguments):
        if not isinstance(key, str):
            raise Error(_DATACLASS_ARGUMENTS_KEY_ERROR)
        normalized_key = _normalize_string(key)
        if normalized_key not in _DATACLASS_ARGUMENT_NAMES:
            msg = f"invalid dataclass argument {message_repr(normalized_key)}"
            raise Error(msg)
        if type(value) is not bool:
            msg = f"dataclass argument {message_repr(normalized_key)} must be a bool"
            raise Error(msg)
        if normalized_key in safe_arguments:
            msg = f"dataclass_arguments contains duplicate key {message_repr(normalized_key)}"
            raise Error(msg)
        safe_arguments[normalized_key] = value
    return safe_arguments


class _RenderedDataModelField:
    """Proxy a field with a pre-rendered docstring for built-in templates."""

    def __init__(self, field: DataModelFieldBase, docstring: str) -> None:
        field_values = self.__dict__
        field_values["_field"] = field
        field_values["docstring"] = docstring

    def __getattr__(self, name: str) -> Any:
        field_values = self.__dict__
        field = field_values["_field"]
        if (
            name in {"annotated", "field"}
            and (rendered_field_values := getattr(field, "_rendered_field_values", None)) is not None
        ):
            rendered_field, annotated = rendered_field_values()
            field_values["field"] = rendered_field
            field_values["annotated"] = annotated
            return field_values[name]
        value = getattr(field, name)
        field_values[name] = value
        return value


ALL_MODEL: str = "#all#"
GENERIC_BASE_CLASS_PATH: str = "#/__datamodel_code_generator__/generic_base_class__"
GENERIC_BASE_CLASS_NAME: str = "__generic_base_class__"


def _copy_all_model_data(source: dict[str, Any], target: dict[str, Any]) -> None:
    """Copy ALL_MODEL data to target dict, deep copying mutable containers only."""
    for key, value in source.items():
        target[key] = deepcopy(value) if isinstance(value, (dict, list, set)) else value


ConstraintsBaseT = TypeVar("ConstraintsBaseT", bound="ConstraintsBase")
DataModelFieldBaseT = TypeVar("DataModelFieldBaseT", bound="DataModelFieldBase")


class ConstraintsBase(_BaseModel):
    """Base class for field constraints (min/max, patterns, etc.)."""

    unique_items: Optional[bool] = Field(None, alias="uniqueItems")
    _exclude_fields: ClassVar[set[str]] = {"has_constraints", "_exclude_unset_dump"}
    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        ignored_types=(cached_property,),
        defer_build=True,
    )

    @cached_property
    def has_constraints(self) -> bool:
        """Check if any constraint values are set."""
        return bool(self.set_values())

    @cached_property
    def _exclude_unset_dump(self) -> dict[str, Any]:
        """Cached model_dump(exclude_unset=True); constraints are immutable after creation. Read-only."""
        return self.model_dump(exclude_unset=True)

    def set_values(self, *, exclude: set[str] | None = None) -> dict[str, Any]:
        """Return the constraint values set (not None), by their keywords, without the fields named in ``exclude``."""
        return self.model_dump(by_alias=True, exclude_none=True, exclude=exclude)

    @staticmethod
    def merge_constraints(a: ConstraintsBaseT | None, b: ConstraintsBaseT | None) -> ConstraintsBaseT | None:
        """Merge two constraint objects, with b taking precedence over a."""
        return _overlay_constraints(a, b, class_from="first-constraints")


_ConstraintsClassRow: TypeAlias = Literal["first-given", "first-constraints"]
"""Which argument of ``_overlay_constraints`` gives the class of the result."""


def _overlay_constraints(
    base: ConstraintsBaseT | None, overriding: ConstraintsBaseT | None, *, class_from: _ConstraintsClassRow
) -> ConstraintsBaseT | None:
    """Overlay the constraint values ``overriding`` sets on those ``base`` sets; a value left unset keeps the other's.

    The result takes the class of an argument by row: ``first-given`` that of the first argument given (an inherited
    field copy), ``first-constraints`` that of the first ``ConstraintsBase`` (collapsing a root model, and the public
    ``ConstraintsBase.merge_constraints``). A class that is no ``ConstraintsBase`` gives no constraints.
    """
    if class_from == "first-given":
        constraints_class = type(base or overriding)
    else:
        constraints_class = type(base) if isinstance(base, ConstraintsBase) else type(overriding)
    values = {
        key: value
        for constraints in (base, overriding)
        if isinstance(constraints, ConstraintsBase)
        for key, value in constraints.set_values().items()
    }
    return constraints_class.model_validate(values) if issubclass(constraints_class, ConstraintsBase) else None


def _normalized_constraint_kwargs(
    constraints: Mapping[str, Any],
    omitted: list[Omitted],
    output: OutputKeywords,
    rule: RuleId,
    drop: Callable[[str, str, Any, tuple[str, Any] | None], Omitted | None],
    *,
    is_float_type: bool,
    is_int_type: bool,
) -> dict[str, Kwarg]:
    """Return the constraint arguments a call writes, normalized for the field's numeric type, merging collisions.

    A constraint that ``drop`` returns an entry for, given its item, keyword, value and normalized form (None where
    ``strict_number_constraint`` leaves it out), goes to ``omitted`` as that entry.
    """
    values: dict[str, Any] = {}
    sources: dict[str, tuple[str, ...]] = {}
    for k, v in constraints.items():
        item = f"constraint:{k}"
        normalized = strict_number_constraint(output, k, v, is_float_type=is_float_type, is_int_type=is_int_type)
        if (dropped := drop(item, k, v, normalized)) is not None:
            omitted.append(dropped)
            continue
        key, value = cast("tuple[str, Any]", normalized)
        merge_normalized_constraint(values, key, value)
        sources[key] = (*sources.get(key, ()), item)
    return {
        key: Kwarg(key, value, Why(rule, sources[key][0].removeprefix("constraint:")), sources[key])
        for key, value in values.items()
    }


NULLABLE_WITHOUT_DEFAULT_KEY: Final = "_nullable_without_default"
"""The ``nullable`` a property field reads without its default, where it differs (``nullable_without_default``)."""
TYPENAME_PROPERTY_KEY: Final = "typename_property"
"""The internal template data key marking a GraphQL object type, whose class also writes a ``__typename`` property."""


def _constraint_owner(field: DataModelFieldBase) -> str:
    """Return the model and field that a constraint warning names; the field of a root model is its model."""
    owner = getattr(field.parent, "class_name", "")
    return f"{owner}.{field.name}" if field.name and not getattr(field.parent, "IS_ROOT_MODEL", False) else owner


class DataModelFieldBase(_BaseModel):  # noqa: PLR0904
    """Base class for model field representation and rendering; ``validation_aliases`` are Pydantic v2 AliasChoices."""

    PARSER_CONSTRUCTOR: ClassVar[Callable[..., DataModelFieldBase] | None] = None
    PREPARE_PYTHON_PATTERNS: ClassVar[
        Callable[[DataModelFieldBase, str, dict[str, PythonRuntimeExpression]], None] | None
    ] = None
    PREPARE_TYPE_ALIAS_FIELD: ClassVar[
        Callable[
            [DataModelFieldBase, dict[str, PythonRuntimeExpression], Callable[[DataModelFieldBase, DataType], None]],
            bool,
        ]
        | None
    ] = None
    WRITES_NO_CALL_WITHOUT_PLAN: ClassVar[Callable[[DataModelFieldBase], bool] | None] = None
    """Return whether a field is known to write no call before its render plan is built (`_FieldRender.writes_no_call`).

    Only a class whose imports then read no plan has it (the Pydantic v2 field); the others build the plan.
    """
    NEEDS_MODEL_REGEX_ENGINE: ClassVar[Callable[[list[DataModelFieldBase]], bool] | None] = None
    """Return whether a pattern of the fields selects a regex engine in the config of the model that holds them."""
    PATTERN_NEEDS_HOLDER_ENGINE: ClassVar[
        Callable[[type[DataModel], str, TargetPydanticVersion | None], bool] | None
    ] = None
    """Return whether a pattern in a model of the given root type needs a regex engine of the models that use it.

    It takes the root type, the pattern and the target Pydantic version.
    """
    SUPPORTS_FIELD_CONSTRAINTS: ClassVar[bool] = False
    SUPPORTS_ANNOTATED_CONSTRAINTS: ClassVar[bool] = False
    ANNOTATED_CONSTRAINTS_CONTEXT: ClassVar[object | None] = None
    SUPPORTS_DISCRIMINATOR: ClassVar[bool] = False
    _FIELD_ASSIGNMENT_ROW: ClassVar[AssignmentRow] = "model"
    _FREEZES_RENDER_PLAN: ClassVar[bool] = False
    """Whether the field renders from a plan that the parse freezes at B2 (``_build_frozen_render_plan``)."""
    VALIDATES_STRUCTURED_DEFAULTS: ClassVar[bool] = False
    """Whether the output validates or converts an object default into its model, rejecting an incomplete one."""

    if TYPE_CHECKING:

        def _pydantic_constructs(self) -> tuple[PydanticConstruct, ...]:
            """Return the Pydantic constructs that this field's rendering writes; only Pydantic fields define it.

            A generation collects them only for a model type that Pydantic reads, whose fields are Pydantic fields.
            """

        def _writes_bytes_pattern_rust_rejects(self) -> bool:
            """Return whether the field writes a ``bytes`` pattern Pydantic's default engine rejects; Pydantic only."""

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        defer_build=True,
    )

    name: Optional[str] = None
    default: Optional[Any] = None
    required: bool = False
    alias: Optional[str] = None
    validation_aliases: Optional[list[str]] = None
    serialization_alias: Optional[str] = None
    data_type: DataType
    constraints: Any = None
    strip_default_none: bool = False
    order_constructor_fields_by_written_defaults: bool = False
    nullable: Optional[bool] = None
    parent: Optional[DataModel] = None
    extras: dict[str, Any] = Field(default_factory=dict)
    use_annotated: bool = False
    use_serialize_as_any: bool = False
    has_default: bool = False
    use_field_description: bool = False
    use_field_description_example: bool = False
    use_inline_field_description: bool = False
    const: bool = False
    original_name: Optional[str] = None
    use_default_kwarg: bool = False
    use_missing_sentinel: bool = False
    use_one_literal_as_default: bool = False
    target_python_version: Optional[PythonVersion] = None
    _exclude_fields: ClassVar[set[str]] = {"parent"}
    _pass_fields: ClassVar[set[str]] = {"parent", "data_type"}
    can_have_extra_keys: ClassVar[bool] = True
    type_has_null: Optional[bool] = None
    read_only: bool = False
    write_only: bool = False
    use_frozen_field: bool = False
    use_serialization_alias: bool = False
    use_default_factory_for_optional_nested_models: bool = False
    use_default_with_required: bool = False

    if not TYPE_CHECKING:  # pragma: no branch

        def __init__(self, **data: Any) -> None:
            """Initialize the field and set up parent relationships."""
            super().__init__(**data)
            if self.data_type.reference or self.data_type.data_types:
                self.data_type.parent = self
            self.process_const()

    def process_const(self) -> None:
        """Process const fields in subclasses."""

    def target_version_key(self, data_type: DataType) -> tuple[int, int]:
        """Return the target Python of a decision on ``data_type``: the parser's target, else the one the type carries.

        The parser sets the target on every field it builds, so a field built without one keeps the type's version.
        """
        return (data_type.python_version if (target := self.target_python_version) is None else target).version_key

    @property
    def dropped_constraints_warning(self) -> str | None:
        """Return a warning naming the constraints the output model leaves out on this field's type, if any."""
        return None

    def _generated_without_constraints(self, reason: str, count: int) -> str:
        """Return the dropped constraints warning for ``reason``, naming the model and field that leave them out."""
        return (
            f"{reason}; {_constraint_owner(self)} is generated without "
            f"{for_count(count, 'this constraint', 'these constraints')}."
        )

    @property
    def written_constraints(self) -> Mapping[str, Any]:
        """The constraint values the field writes as ``Field()`` arguments, by schema keyword: none here."""
        return {}

    @property
    def union_sibling_constraints(self) -> Mapping[str, Any] | None:
        """Return the constraints the field writes from the keywords a schema declares beside a union, by keyword."""
        return self.__dict__.get(UNION_SIBLING_CONSTRAINTS_KEY)

    @property
    def untaken_constraints(self) -> tuple[dict[str, Any], dict[str, str]]:
        """Return the declared constraints the field is generated without, and the target taking some of them.

        They are the field's own and those of the members, items and values that collapsing inlines into its type. The
        second mapping names, for a constraint an explicit later target model version takes, that version.
        """
        own = self.__dict__.get(_UNTAKEN_CONSTRAINTS_KEY) or ({}, {})
        if (member := self.__dict__.get(_MEMBER_UNTAKEN_CONSTRAINTS_KEY)) is None:
            return own
        return {**member[0], **own[0]}, {**member[1], **own[1]}

    def record_untaken_constraints(self, untaken: dict[str, Any], minimums: dict[str, str]) -> None:
        """Remember the declared constraints of this field that its type does not take, to warn about them."""
        self.__dict__[_UNTAKEN_CONSTRAINTS_KEY] = (untaken, minimums)

    def pop_untaken_constraints(self) -> dict[str, Any]:
        """Forget the remembered untaken constraints, and return those this field declares itself."""
        self.__dict__.pop(_MEMBER_UNTAKEN_CONSTRAINTS_KEY, None)
        return own[0] if (own := self.__dict__.pop(_UNTAKEN_CONSTRAINTS_KEY, None)) else {}

    def inherit_untaken_constraints(self, source: DataModelFieldBase, *, whole_type: bool) -> None:
        """Take over the untaken constraints of a root field that collapsing inlines into this field's type.

        A root inlined as the ``whole_type`` declares this field's own constraints; one inlined as a member, an item or
        a value of the type declares those of that part, which this field only warns about.
        """
        if whole_type:
            self._merge_untaken_constraints(_UNTAKEN_CONSTRAINTS_KEY, source.__dict__.get(_UNTAKEN_CONSTRAINTS_KEY))
            inherited = source.__dict__.get(_MEMBER_UNTAKEN_CONSTRAINTS_KEY)
        else:
            inherited = source.untaken_constraints
        self._merge_untaken_constraints(_MEMBER_UNTAKEN_CONSTRAINTS_KEY, inherited)

    def _merge_untaken_constraints(self, key: str, inherited: tuple[dict[str, Any], dict[str, str]] | None) -> None:
        """Add ``inherited`` untaken constraints under ``key``, keeping those this field already remembers there."""
        if inherited and inherited[0]:
            untaken, minimums = self.__dict__.get(key) or ({}, {})
            self.__dict__[key] = ({**inherited[0], **untaken}, {**inherited[1], **minimums})

    @property
    def overridden_constraints(self) -> tuple[str, int] | None:
        """Return the type ``--type-overrides`` replaces on the field and how many constraints leave with it, if any."""
        return self.__dict__.get(_OVERRIDDEN_CONSTRAINTS_KEY)

    def record_overridden_constraints(self, replaced: str, count: int) -> None:
        """Remember that ``--type-overrides`` replaces the type hint ``replaced`` and ``count`` constraints with it."""
        self.__dict__[_OVERRIDDEN_CONSTRAINTS_KEY] = (replaced, count)

    def unconstrain_union_members(self, options: ConstraintOptions | None = None) -> bool | None:
        """Write union members without the constraints the output model cannot check on one member alone.

        ``options`` are the constraint options of the run (``DataTypeManager.constraint_options``), given only under
        ``--read-msgspec-union-bounds-exactly``. Return False when the field stayed as it was; None, which an override
        that returns nothing gives, counts as a change.
        """

    def inherit_unconstrained_union_members(self, source: DataModelFieldBase) -> None:
        """Take over the union members written without constraints from a field whose type this field inlines."""

    @property
    def requires_immediate_forward_reference_resolution(self) -> bool:
        """Return whether this field's annotation is evaluated in the class body."""
        return bool(getattr(self, "is_pydantic_extra_field", False))

    def _process_const_as_literal(self) -> None:
        """Type a const as ``const_type`` decides and write its default and nullability (``decide_literal_default``).

        The ``process_const`` hook of the subclasses calls it.
        """
        if (const := self.extras.get("const", UNDEFINED)) is UNDEFINED:
            return
        self.const = True
        match const_type(const):
            case "none":
                self.replace_data_type(self.data_type.__class__(type=NONE), clear_old_parent=False)
            case "literal":
                self.replace_data_type(self.data_type.__class__(literals=[const]), clear_old_parent=False)
        _apply_literal_default(
            self,
            decide_literal_default(
                "const",
                const,
                required=self.required,
                has_default=self.has_default,
                default=self.default,
                nullable=self.nullable,
                type_has_null=self.type_has_null,
            ),
        )

    def should_strip_default_none(self, *, keep_optional: bool = False) -> bool:
        """Return whether an actual None default should be omitted."""
        match (self.strip_default_none, keep_optional and self.data_type._optional_before_render_preparation()):  # noqa: SLF001
            case (False, _) | (_, True):
                return False

        return self.default is None

    def self_reference(self) -> bool:
        """Check if field references its parent model.

        The parse's memo keeps the result until a GenerationStore-managed semantic mutation.
        """
        if self.parent is None or not self.parent.reference:
            return False
        parent = self.parent
        return memoized(
            MemoTable.SELF_REFERENCE,
            FieldKey(id(self)),
            self,
            None,
            lambda: any(
                _reference_names_model(d.reference, parent) for d in self.data_type.all_data_types if d.reference
            ),
        )

    def _constraints_blocked_by(self, *, anyurl_outside_container: bool = False) -> RenderDrop | None:
        """Return why the field's call cannot write its constraints, or None when it can (``render_drop``)."""
        return render_drop(
            self_reference_outside_container=self.self_reference() and self._self_reference_outside_container(),
            strict_arguments=bool(self.data_type.strict and self.data_type.kwargs),
            anyurl_outside_container=anyurl_outside_container,
        )

    def _self_reference_outside_container(self) -> bool:
        """Return whether the field's type names its model outside a container, through single-member wrappers."""
        data_type = self.data_type
        while not data_type._is_container:  # noqa: SLF001
            if not data_type._writes_nothing_of_its_own or len(data_type.data_types) != 1:  # noqa: SLF001
                return True
            data_type = data_type.data_types[0]
        return False

    @property
    def _use_union_operator(self) -> bool:
        """Get effective use_union_operator considering parent model's forward reference."""
        if self.parent and self.parent.has_forward_reference:
            return False
        return self.data_type.use_union_operator

    @property
    def type_hint(self) -> str:
        """Get the type hint string for this field, including nullability.

        From B2 it renders the expression of the hint that the parse kept for the field (``frozen_field_hint``), unless
        the hint writes a copy of the field's type (``_hint_data_type``).
        """
        if (written := self._hint_data_type()) is not self.data_type:
            return self._type_hint_from_data_type(written)
        return self._type_hint_from_data_type(self.data_type, expression=frozen_field_hint(self))

    def _type_hint_from_data_type(self, data_type: DataType, *, base: bool = False, expression: object = None) -> str:
        """Get the type hint string, or with ``base`` the base hint, for a field data type, including nullability.

        ``expression`` is the type's expression (``types.type_expr_of``) when it is built already.
        """
        if base:
            type_hint, hint_has_none = data_type.base_type_hint, None
        else:
            type_hint, hint_null = data_type._type_hint_and_null(expression)  # noqa: SLF001
            hint_has_none = hint_null is not None

        if not type_hint:
            return NONE
        if self._field_null_source(data_type, hint_has_none=hint_has_none) is None:
            return type_hint
        return data_type._optional_hint(type_hint, use_union_operator=self._use_union_operator)  # noqa: SLF001

    def _field_null_source(
        self,
        data_type: DataType,
        *,
        pending_reference_null: bool = False,
        hint_has_none: bool | None = None,
    ) -> FieldNullSource | None:
        """Return why the field writes None around the hint of ``data_type`` (``field_renders_none``).

        Whether the hint writes None is the answer of ``types._hint_null``, which ``hint_has_none`` gives when the
        caller rendered the hint; with ``pending_reference_null``, imports collected without a hint leave the None of
        the type's model out of it and pass that None on.
        """
        if hint_has_none is None:
            hint_has_none = _hint_null(data_type, reference=not pending_reference_null) is not None
        return _field_imports.field_none_source(
            self, hint_has_none=hint_has_none and data_type.type != ANY, pending_reference_null=pending_reference_null
        )

    @property
    def base_type_hint(self) -> str:
        """Get the base type hint without constrained type kwargs.

        This returns the type without kwargs (e.g., 'str' instead of 'constr(pattern=...)').
        Used in RootModel generics when regex_engine config is needed for lookaround patterns.
        """
        return self._type_hint_from_data_type(self.data_type, base=True)

    @property
    def imports(self) -> tuple[Import, ...]:
        """Get all imports required for this field: those of its type hint, then those its call needs."""
        plan = self._render_plan()
        return (*self._hint_imports(plan), *self._call_imports(plan))

    def _hint_imports(self, plan: FieldRenderPlan) -> tuple[Import, ...]:  # noqa: ARG002
        return self._collect_field_imports(needs_annotated=self.use_annotated and self.needs_annotated_import)

    def _call_imports(self, plan: FieldRenderPlan) -> tuple[Import, ...]:  # noqa: PLR6301
        """Return the imports the field's call needs: the ``symbol_imports`` of its render plan."""
        return tuple(import_ for import_, _ in plan.symbol_imports) if plan.symbol_imports else ()

    @property
    def runtime_expression_imports(self) -> tuple[Import, ...]:
        """Return parser-registered nested runtime expression imports without scanning defaults."""
        return self.__dict__.get(_RUNTIME_EXPRESSION_IMPORTS_FIELD_KEY, ())

    def _set_runtime_expression_imports(self, imports: tuple[Import, ...]) -> None:
        """Register parser-owned nested default imports once at their producer boundary."""
        if imports:
            self.__dict__[_RUNTIME_EXPRESSION_IMPORTS_FIELD_KEY] = imports
            return
        self.__dict__.pop(_RUNTIME_EXPRESSION_IMPORTS_FIELD_KEY, None)

    def _collect_field_imports(
        self,
        *,
        needs_annotated: bool,
        data_type: DataType | None = None,
    ) -> tuple[Import, ...]:
        """Collect type-hint imports, of the type the hint writes by default, reading rendered nullability.

        ``needs_annotated`` is passed in so subclasses can precompute it.
        """
        return _field_imports.collect_field_imports(
            self, needs_annotated=needs_annotated, data_type=data_type or self._hint_data_type()
        )

    def _import_state_data_type(self) -> DataType | None:
        """Return the data type ``imports`` collects from, or None when it collects without a type hint."""
        return _field_imports.import_state_data_type(self)

    def _hint_data_type(self) -> DataType:
        """Return the type the field's hint writes: its own, unless it writes the values of aliases in their place.

        Those are the evaluated aliases of other modules whose values quote a name (``_hint_alias_values``).
        """
        return _alias_values_written(self.data_type, self, None)

    @property
    def _joined_alias_end(self) -> DataType | None:
        """Return the type the hint writes in place of an alias chain whose constraints the field joins: none here."""
        return None

    @property
    def _alias_body_named_types(self) -> list[DataType]:
        """The types naming a model that the hint writes from the values of aliases (``_hint_alias_values``)."""
        named: list[DataType] = []
        _alias_values_written(self.data_type, self, named)
        return named

    def _write_own_pre_render_nullability(self) -> None:
        """Write the pre-render nullability of the field's own type when its hint renders that type."""
        if self._hint_renders_own_type():
            _field_imports.write_pre_render_nullability(self, self.data_type)

    def _hint_renders_own_type(self) -> bool:  # noqa: PLR6301
        """Return whether the type hint renders the field's own data type rather than a copy of it."""
        return True

    def _import_state_target(self, *, needs_annotated: bool, data_type: DataType) -> DataType | None:
        return _field_imports.import_state_target(self, needs_annotated=needs_annotated, data_type=data_type)

    def _data_type_renders_none(self, data_type: DataType) -> bool:  # noqa: PLR6301
        return data_type._renders_none  # noqa: SLF001

    @property
    def docstring(self) -> str | None:
        """Get the docstring for this field from its description and/or example."""
        if type(self.extras) is dict and not (
            self.use_field_description or self.use_field_description_example or self.use_inline_field_description
        ):
            return None
        parts = []
        description = self.extras.get("description")
        if self.use_field_description:
            if description is not None:
                parts.append(description)
        elif (
            self.use_inline_field_description
            and self.use_field_description_example
            and description is not None
            and "\n" in description
        ):
            parts.append(description)

        if self.use_field_description_example:
            example = self.extras.get("example")
            examples = self.extras.get("examples")

            if examples and isinstance(examples, list) and len(examples) > 1:
                examples_str = "\n".join(f"- {stable_repr(e)}" for e in examples)
                parts.append(f"Examples:\n{examples_str}")
            elif example is not None:
                parts.append(f"Example: {stable_repr(example)}")
            elif examples and isinstance(examples, list) and len(examples) == 1:  # pragma: no branch
                parts.append(f"Example: {stable_repr(examples[0])}")

        if parts:
            return "\n\n".join(parts)

        if self.use_inline_field_description and description is not None and "\n" in description:
            return description
        return None

    @property
    def inline_field_docstring(self) -> str | None:
        """Get the inline docstring for this field if single-line."""
        if self.use_inline_field_description:
            description = self.extras.get("description", None)
            if description is not None and "\n" not in description:
                return _single_line_docstring(escape_docstring(description) or "")

        return None

    @property
    def unresolved_types(self) -> frozenset[str]:
        """Get the set of unresolved type references."""
        return self.data_type.unresolved_types

    @property
    def field(self) -> str | None:
        """For backwards compatibility."""
        return None

    def force_field_assignment(self) -> None:
        """Render an explicit required-field assignment without changing its semantics."""
        if self.__dict__.get("_forced_field_assignment") is True:
            return
        self.__dict__["_forced_field_assignment"] = True
        self._invalidate_parent_render_caches()

    def _invalidate_parent_render_caches(self) -> None:
        if (parent := self.parent) is None:
            return
        parent.invalidate_render_caches()

    def mark_as_keyword_only(self) -> None:
        """Exclude this field from positional constructor ordering."""
        self.extras["kw_only"] = True

    @property
    def constructor_keyword_only(self) -> bool | None:
        """Return the field-level keyword-only policy, if explicitly configured."""
        return self.extras.get("kw_only")

    @property
    def is_class_var(self) -> bool:
        """Return whether this output field is a class variable."""
        return self.extras.get("is_classvar") is True

    def enable_structured_default_validation(self) -> bool:  # noqa: PLR6301
        """Return whether the field's structured default needs output-specific validation it does not have yet.

        The parse then writes ``validate_default`` into the field's extras through the store. The neutral field
        policy needs none; output backends that require validation at construction time override this hook.
        """
        return False

    def _get_constructor_default_info(self) -> tuple[bool, bool]:
        """Return the constructor default of the field, as its own written assignment gives it."""
        return _classify_field_assignment(self, self._FIELD_ASSIGNMENT_ROW).default_info

    def _build_frozen_render_plan(self) -> FieldRenderPlan | None:
        """Build the render plan the parse freezes for this field at B2, or return None when it renders without one.

        A field that renders from a plan (``_FREEZES_RENDER_PLAN``) builds it from its facts, final at B2, reusing a
        live plan already kept in the parse's memo when its revisions still hold and no custom template can mutate the
        field, and rebuilding anew while ``RenderReady`` compares or refreshes a frozen plan.
        """
        if not self._FREEZES_RENDER_PLAN:
            return None
        if (self.parent is None or self.parent.custom_template_dir is None) and (
            type(self.data_type) is DataType or _model_package_class(type(self.data_type))
        ):
            return live_render_plan(self)
        return self._build_render_plan()

    def _render_inputs(self) -> RenderInputs:
        """Return what the field's render plan reads from the field, to compare when it renders (``RenderReady``)."""
        return _render_inputs_of(self)

    def _render_plan(self) -> FieldRenderPlan:
        """Return the render plan the field reads now (`_FieldRender.plan`)."""
        return _field_render(self).plan()

    def _build_render_plan(self) -> FieldRenderPlan:
        """Build the field's render plan from its facts as they are now: its type alone, nothing after it."""
        return FieldRenderPlan(
            annotation_form="plain",
            call=None,
            default=FieldDefault(self.default, missing_sentinel=False, why=DEFAULT_VALUE),
            has_default_factory_in_field=False,
            omitted=(),
            symbol_imports=(),
            why=PLAIN_ANNOTATION,
        )

    def _written_assignment(self) -> WrittenAssignment:
        """Return what the field's backend writes after its annotation, as assignment classification reads it."""
        return _model_written(self)

    def _construction_written_assignment(self) -> WrittenAssignment:
        """Return the written assignment the L1 construction key reads: ``_written_assignment``.

        A backend that decides what its field writes without building the field's render plan answers from that.
        """
        return self._written_assignment()

    def _dataclass_visibility(self) -> DataclassVisibility:
        """Return what the Pydantic dataclass template needs to see of the field as an assignment.

        Constructor ordering that counts defaults as the construction key gives them reads no type as admitting None.
        """
        return DataclassVisibility(
            metadata_assignment=self.use_annotated and getattr(self, "requires_dataclass_field_assignment", False),
            factory_in_field=getattr(self, "has_default_factory_in_field", False),
            admits_none=not _ORDERS_BY_CONSTRUCTION_DEFAULTS.get() and self.data_type.admits_none,
        )

    def constrained_value_type(self, data_type: DataType, seen: frozenset[int] = frozenset()) -> DataType | None:
        """Return the type a constraint written beside ``data_type`` checks, or None where that type takes none.

        A referenced type alias stands for its type, and takes none where the output says its type admits null
        (``_alias_value_admits_null``); any other referenced model takes none. A chain of aliases that comes back to an
        alias of its own, and an alias without a field, stand for themselves; a type whose shape decides its keywords
        itself (``_stops_constraint_walk``) stands for itself.
        """
        return self._constraint_chain(data_type, seen)[0]

    def _constraint_chain(
        self, data_type: DataType, seen: frozenset[int] = frozenset()
    ) -> tuple[DataType | None, tuple[DataModelFieldBase, ...]]:
        """Return ``constrained_value_type`` of ``data_type`` and the root fields of the aliases it passes."""
        if self._stops_constraint_walk(data_type):
            return data_type, ()
        if (
            (reference := data_type.reference) is not None
            and (source := reference.source) is not None
            and id(source) not in seen
        ):
            is_alias = isinstance(source, DataModel) and source.form == "alias"
            if source.fields or not is_alias:
                alias_field = source.fields[0] if is_alias else None
                if alias_field is None or self._alias_value_admits_null(alias_field):
                    return None, ()
                end, passed = self._constraint_chain(alias_field.data_type, seen | {id(source)})
                return end, (alias_field, *passed)
        if len(data_type.data_types) == 1 and not (
            data_type.type or data_type.reference or data_type.python_type or data_type._is_container  # noqa: SLF001
        ):
            return self._constraint_chain(data_type.data_types[0], seen)
        return data_type, ()

    def _stops_constraint_walk(self, data_type: DataType) -> bool:  # noqa: ARG002, PLR6301
        """Return whether ``constrained_value_type`` takes ``data_type`` as it is: none here."""
        return False

    def _alias_value_admits_null(self, alias_field: DataModelFieldBase) -> bool:  # noqa: ARG002, PLR6301
        """Return whether a constraint beside an alias whose root is ``alias_field`` checks no value: none here."""
        return False

    def _has_numeric_data_type(self, type_name: str, strict_import_part: str | None = None) -> bool:
        """Return whether a field data type is ``type_name``, or a strict import naming ``strict_import_part``.

        A type that names a type alias is the type the alias stands for (``constrained_value_type``).
        """
        value_type = self.constrained_value_type(self.data_type) or self.data_type
        return any(
            data_type.type == type_name
            or (
                strict_import_part is not None
                and data_type.strict
                and data_type.import_
                and strict_import_part in data_type.import_.import_
            )
            for data_type in (
                self.data_type.all_data_types
                if value_type is self.data_type
                else chain(self.data_type.all_data_types, value_type.all_data_types)
            )
        )

    def _takes_nested_model_factory(self) -> bool:
        """Return whether the field may write its nested model's factory: optional, defaulting to None, option on."""
        return (
            self.use_default_factory_for_optional_nested_models
            and not self.required
            and _default_state(self.default) != "value"
        )

    def _has_default_for_nested_model_factory(self) -> bool:
        """Return whether the emitted constructor supplies this field's default.

        Row ``legacy-nested-factory-order-before-nullability`` counts a Pydantic dataclass field's default as its
        construction key gives it.
        """
        if _COUNTS_CONSTRUCTION_DEFAULTS.get() and self._FIELD_ASSIGNMENT_ROW == "pydantic-dataclass":
            return (
                not self.is_class_var
                and not requires_value(self)
                and _classify_field_assignment(self, "pydantic-dataclass").construction_assigned
            )
        return self._get_constructor_default_info()[0]

    @property
    def _has_forced_field_assignment(self) -> bool:
        """Return whether an explicit required-field assignment must be rendered."""
        return self.__dict__.get("_forced_field_assignment", False)

    @property
    def method(self) -> str | None:
        """Get the method string for this field, if any."""
        return None

    @property
    def represented_default(self) -> str:
        """Get the repr() string of the default value."""
        return represent_python_value(self.default)

    @property
    def annotated(self) -> str | None:
        """Get the Annotated type hint content, if any."""
        return None

    def alias_whole_value(self) -> DataType | None:
        """Return the whole ``Annotated[...]`` value written in place of an alias of another module, or None.

        TypeAliasAnnotation.jinja2 writes the field's ``annotated`` where it has one, else ``Annotated[<hint>,
        <field>]`` where it writes a ``field``; the value holds a copy of the type (``_annotated_alias_value``). A field
        of this class writes no ``annotated``.
        """
        if not (field := self.field):
            return None
        return _annotated_alias_value(self.data_type, field, self._call_imports(self._render_plan()))

    @property
    def needs_annotated_import(self) -> bool:
        """Check if this field requires the Annotated import."""
        return bool(self.annotated)

    @property
    def has_default_factory(self) -> bool:
        """Check if this field has a default_factory."""
        return "default_factory" in self.extras

    def runtime_build(self) -> _RuntimeBuild | None:
        """Return how the runtime builds the models of the default when a call leaves the field out, None for none.

        A model whose defaults ``build_default_values`` writes as the values that build them gives none: the values
        written are what it builds.
        """

    @property
    def fall_back_to_nullable(self) -> bool:
        """Check if optional fields should be nullable by default."""
        return True

    @property
    def nullable_without_default(self) -> bool | None:
        """The ``nullable`` the field has as one without its default, which ``--strict-nullable`` reads as not null.

        Under ``--omit-incomplete-model-defaults`` a property field built with a default records it where it differs
        (``GenerationStore.record_nullable_without_default``), and a copy that takes another ``nullable`` drops it.
        """
        values = self.__dict__
        return values.get(NULLABLE_WITHOUT_DEFAULT_KEY, self.nullable)

    def copy_deep(self) -> Self:
        """Create a copy that owns its type tree, extras, validation aliases and default (``copy_owning``)."""
        copied = self.copy_owning()
        copied.invalidate_semantic_caches()
        return copied

    def copy_owning(
        self, *, data_type: DataType | None = None, register_references: bool = True, **values: Any
    ) -> Self:
        """Copy the field with its own type tree (``data_type`` when given), extras, validation aliases and default.

        The copy shares the references its types name, registered with them unless ``register_references`` is false,
        and takes every field value in ``values`` when it is made, so no caller finishes it by hand. A copy given
        ``extras`` or ``default`` owns those instead of a copy of this field's.
        """
        copied_data_type = data_type or _copy_data_type(self.data_type, register_references=register_references)
        update: dict[str, Any] = {"data_type": copied_data_type, "parent": None}
        if "extras" not in values:
            update["extras"] = deepcopy(self.extras)
        if self.validation_aliases is not None:
            update["validation_aliases"] = list(self.validation_aliases)
        if "default" not in values:
            match self.default:
                case dict() | list() | set():
                    update["default"] = deepcopy(self.default)
        update.update(values)
        copied = self.model_copy(update=update)
        copied_data_type.parent = copied
        return copied

    def alias_form(self, *, inherits: bool = False) -> dict[str, Any]:  # noqa: PLR6301, ARG002
        """Return the aliases this field class writes in place of the ones it holds; none when it writes them as held.

        A field takes its aliases when it is built and when the names of a field built earlier change
        (``GenerationStore.set_field_identity``, ``rename_field``): both write this form. ``inherits`` tells whether
        the class that holds the field has a generated base class; a field built before its class is made has none.
        """
        return {}

    def invalidate_semantic_caches(self, *, invalidate_parent: bool = True) -> None:
        """Clear field caches derived from mutable type and parent semantics, and move the field's revision."""
        forget(MemoTable.SELF_REFERENCE, FieldKey(id(self)), self)
        bump_field(self)
        if not invalidate_parent:
            return
        self._invalidate_parent_render_caches()

    def replace_data_type(self, new_data_type: DataType, *, clear_old_parent: bool = True) -> None:
        """Replace data_type and update parent relationships.

        Args:
            new_data_type: The new DataType to set.
            clear_old_parent: If True, clear the old data_type's parent reference.
                Set to False when the old data_type may be referenced elsewhere.
        """
        if self.data_type.parent is self and clear_old_parent:
            self.data_type.swap_with(new_data_type)
        else:
            self.data_type = new_data_type
            new_data_type.parent = self
        self.invalidate_semantic_caches()


def _with_field_origin(
    field: DataModelFieldBase, kind: FieldOriginKind, location: SchemaLocation | None
) -> DataModelFieldBase:
    """Record that ``field`` is built as ``kind`` from the schema object at ``location``, replacing a record.

    The parser's builders record it when they build the field (FIELD_ORIGIN, ``reference.py:field_origin_of``).
    """
    field.__dict__[FIELD_ORIGIN_KEY] = FieldOrigin(kind, location)
    return field


def _apply_literal_default(field: DataModelFieldBase, decision: LiteralDefault) -> None:
    """Write what ``decide_literal_default`` decides for a field fixed to one value; the field keeps the rest."""
    if decision.writes_default:
        field.default = decision.default
    if decision.required is not None:
        field.required = decision.required
    if decision.not_null:
        field.nullable = False


_LOOKING_UP_REQUIRED_FIELDS: Final[ContextVar[frozenset[ModelKey]]] = ContextVar(
    "looking_up_required_fields", default=frozenset()
)
"""The models whose required constructor fields are being looked up; a field holding one leads back to it."""


def _nested_model_required_fields(source: DataModel, key: ModelKey) -> bool:
    """Look up whether ``source`` has required constructor fields, with ``source`` marked as being looked up."""
    with context_values({_LOOKING_UP_REQUIRED_FIELDS: _LOOKING_UP_REQUIRED_FIELDS.get() | {key}}):
        return _nested_model_has_required_constructor_fields(source)


def _has_opaque_custom_base(model: DataModel, base_class: str) -> bool:
    """Return whether a model's configured base other than ``base_class`` hides what it inherits: no generated model."""
    return (
        (custom_base_class := model.custom_base_class) is not None
        and custom_base_class not in (base_class, [base_class])
        and any(not base.reference for base in model.base_classes)
    )


def _nested_model_has_required_constructor_fields(source: DataModel) -> bool:
    """Identify required constructor fields without executing opaque custom model code."""
    inherited = any(base.reference for base in source.base_classes)
    models = linearize_data_models([source]) if inherited else (source,)
    for model in models:
        if (
            model.decorators
            or (model._custom_template_dir is not None and model._uses_custom_root_template)  # noqa: SLF001
            or _has_opaque_custom_base(model, model.BASE_CLASS)
        ):
            return False
    fields = (
        [field for _, field in _effective_field_owners(source, models[1:]).values()] if inherited else source.fields
    )
    return any(
        (field.required or field.should_strip_default_none())
        and (source.USES_DATACLASS_ARGUMENTS or not field.is_class_var)
        and source.FIELD_PARTICIPATES_IN_CONSTRUCTOR(field)
        and (
            requires_value(field)
            or (
                _default_state(field.default) != "value" and not field._has_default_for_nested_model_factory()  # noqa: SLF001  # output-owned default policy
            )
        )
        for field in fields
    )


def _takes_empty_list(field: DataModelFieldBase) -> bool:
    """Return whether Pydantic takes ``[]`` for ``field``: its own type has a list, and it writes no ``min_length``."""
    call = _field_render(field).plan().call
    return any(member.is_list for member in _value_members(field.data_type)) and (
        call is None or all(argument.name != "min_length" for argument in call.kwargs)
    )


def _builds_without_arguments(source: DataModel) -> bool:
    """Return whether calling the class of ``source`` without arguments builds it, by what the generator writes.

    Each field has a factory whose class builds so, or a default Pydantic does not validate, or an empty list it takes,
    and no schema validator checks the given properties. A custom base class, decorator or template is not read.
    """
    note_reads(models := linearize_data_models([source]))
    return not any(
        model.has_runtime_object_validation or getattr(model.schema_runtime_validation, "property_count", None)
        for model in models
    ) and all(
        getattr(call.factory.value, "buildable", True)
        if (call := _field_render(field).plan().call) is not None and call.factory is not None
        else (not (field.required or field.strip_default_none) or _has_field_assignment(field))
        and (not field.extras.get("validate_default") or (field.default == [] and _takes_empty_list(field)))
        for _, field in _effective_field_owners(source, models[1:]).values()
        if not (field.is_class_var or field.requires_immediate_forward_reference_resolution)
    )


def _written_name(data_type: DataType, reference: Reference) -> str:
    """Return the name the annotation of ``data_type`` writes for the type ``reference``: its alias, else short name."""
    return data_type.alias or reference.short_name


def _default_factory_type_name(data_type: DataType) -> str:
    """Return the name a default factory uses for the referenced type.

    The factory runs once the module defines the type, so a quoted forward reference is named directly.
    """
    if (alias := data_type.alias) and not data_type._is_quoted_reference:  # noqa: SLF001
        return alias
    return cast("DataModel", cast("Reference", data_type.reference).source).class_name


_ASSIGNMENT_HOOK_NAMES = frozenset({
    "FIELD_ASSIGNMENT_CHECKER",
    "FIELD_DEFAULT_CLASSIFIER",
    "FIELD_PARTICIPATES_IN_CONSTRUCTOR",
    "FIELD_CONSTRUCTION_ORDER_KEY",
})
"""The ``DataModel`` hooks that are views of an assignment row."""


def _is_hidden_by_earlier_field(field: DataModelFieldBase, name: str) -> bool:
    """Return whether an earlier field of the class has bound ``name`` when the field's value is evaluated.

    Only an output that keeps a field named like a type and writes that type as a string can meet this. The derived
    value being computed reads the class's other fields (`note_reads`).
    """
    if (parent := field.parent) is None or not parent.RESOLVES_STRING_ANNOTATIONS_FROM_MODULE:
        return False
    note_reads((parent,))
    return any(
        earlier.name == name and parent.field_binds_class_attribute(earlier)
        for earlier in takewhile(lambda earlier: earlier is not field, parent.fields)
    )


_IMMUTABLE: Final = frozenset({str, bool, int, float, bytes, type(None)})
_HOLDERS: Final = (_BaseModel, dict, list, tuple, set, frozenset)


def _render_inputs_of(value: _BaseModel | dict[Any, Any] | Collection[Any]) -> RenderInputs:
    """Return what a render plan reads from ``value``: its keys, its values and the inputs of the values that hold more.

    A field, a type or constraints (``_BaseModel``) give their attributes, a dict its items, a list, a tuple or a set
    its items. Those that hold more (``_holds_render_inputs``) give their own inputs, so a change inside them counts,
    but not the back-references a model leaves out of its dumps (``_exclude_fields``).
    """
    if isinstance(value, _BaseModel):
        attributes = vars(value)
        excluded = value._exclude_fields  # noqa: SLF001
        return (
            attributes,
            tuple(attributes),
            tuple(attributes.values()),
            tuple([
                _render_inputs_of(item)
                for name, item in attributes.items()
                if type(item) not in _IMMUTABLE and name not in excluded and _holds_render_inputs(item)
            ]),
        )
    if isinstance(value, dict):
        items = tuple(value.values())
        return value, tuple(value), items, _nested_render_inputs(items)
    items = tuple(value)
    return value, None, items, _nested_render_inputs(items)


def _nested_render_inputs(items: tuple[Any, ...]) -> tuple[RenderInputs, ...]:
    """Return the inputs of the items that hold more."""
    return tuple([
        _render_inputs_of(item) for item in items if type(item) not in _IMMUTABLE and _holds_render_inputs(item)
    ])


def _holds_render_inputs(value: object) -> bool:
    """Return whether a render plan reads inside ``value``: a container, or a type or constraints, not a reference."""
    return isinstance(value, _HOLDERS) and not isinstance(value, Reference)


_IMPORT_CAST: Final = Import.from_full_path("typing.cast")
"""``typing.cast``, which a written default calls to give its value the field's type (``_cast_text``)."""
_UNBUILT_CAST: Final = Why(RuleId("D4.default.unbuilt-cast"))
"""A default whose build ``build_default_values`` withdrew is written cast to the type (``_unbuilt_default``)."""


def _cast_text(field: DataModelFieldBase, value: object) -> str:
    """Return ``cast('<type hint>', <value>)``: the value as it is, which a type checker reads as the field's type.

    A default the runtime validates or converts into the field's models (Pydantic's ``validate_default``) and a default
    whose build ``build_default_values`` withdrew (``_unbuilt_default``) hold JSON objects where the type names models.
    The string holds the field's hint as one forward reference, so the names in it are not quoted again
    (``_hints_in_one_string``).
    """
    with _hints_in_one_string():
        type_hint = field.type_hint
    return call_text("cast", (represent_python_value(type_hint), represent_python_value(value)))


@final
@record(eq=False)
class _ValueFactory:
    """The default factory of a mutable default: ``lambda: <value>``, or the type of an empty container.

    ``always_lambda`` writes the lambda for an empty or false value too (a field the class body leaves unbound).
    ``cast_to`` is the field whose default ``build_default_values`` withdrew (``_unbuilt_default``): the lambda casts
    the value to the field's type as the module finally writes it (``_cast_text``), an empty container too.
    """

    value: object
    always_lambda: bool = False
    cast_to: DataModelFieldBase | None = None

    @override
    def __str__(self) -> str:
        """Return the factory as the field's call writes it."""
        if self.cast_to is not None:
            return f"lambda: {_cast_text(self.cast_to, self.value)}"
        if self.value or self.always_lambda:
            return f"lambda: {represent_python_value(self.value)}"
        return type(self.value).__name__


@final
@record(eq=False)
class _NestedModelFactory:
    """The default factory of an optional field holding a nested model: the model's class, or a lambda building it.

    Its text names the model as the module finally names it, so a plan that holds it keeps it across renames.
    ``buildable`` tells that ``_builds_without_arguments`` holds, False where nobody asks.
    """

    data_type: DataType
    source: DataModel
    builds_by_name: bool
    buildable: bool = False

    @override
    def __str__(self) -> str:
        """Return the factory as the field's call writes it."""
        if self.builds_by_name:
            return f"lambda: {self.source.class_name}()"
        return _default_factory_type_name(self.data_type)


def _nested_factory_decision(model: DataModel) -> tuple[tuple[int, int, bool] | None, Collection[ModelKey]]:
    """Return the order of ``model`` and the models of its reference cycle, for its nested factories.

    While the parse freezes the render plans they come from the decision of render preparation; otherwise from what
    ``Parser`` published on the models, which is nothing before it publishes (row ``legacy.L-NF`` of
    ``model/_render_plan.py``).
    """
    if (metadata := visible_nested_factories()) is not None:
        return metadata.order.get(id(model)), metadata.recursive.get(model_key_of(model.reference), ())
    return (
        model.__dict__.get(_NESTED_MODEL_DEFAULT_FACTORY_ORDER_KEY),
        model.__dict__.get(_NESTED_MODEL_DEFAULT_FACTORY_RECURSIVE_KEYS_KEY, ()),
    )


_MODEL_TARGET: Final[ContextVar[PythonVersion | None]] = ContextVar("model_target", default=None)
"""The target Python of the models ``_build_for_target`` builds, which ``DataModel.__init__`` gives each of them."""


def _build_for_target(target: PythonVersion, factory: Callable[..., _BuiltT], /, **kwargs: Any) -> _BuiltT:
    """Build with ``factory``, a model class or a model factory, every model it builds taking ``target``.

    The target is set while the models are constructed, so the decisions their constructors make read it and a model
    class whose ``__init__`` names its own arguments needs no argument for it.
    """
    with context_values({_MODEL_TARGET: target}):
        return factory(**kwargs)


_ORDERS_BEFORE_NULLABILITY: Final[ContextVar[bool]] = ContextVar("orders_before_nullability", default=False)
"""Whether the nested factories read row ``legacy-nested-factory-order-before-nullability``: in constructor ordering,
and in the row's own required check."""
_COUNTS_CONSTRUCTION_DEFAULTS: Final[ContextVar[bool]] = ContextVar("counts_construction_defaults", default=False)
"""Whether a field's default counts as its construction key gives it, as that row's required check counts it."""
_ORDERS_BY_CONSTRUCTION_DEFAULTS: Final[ContextVar[bool]] = ContextVar("orders_by_construction_defaults", default=False)
"""Whether constructor ordering counts a ``None`` default that ``--strip-default-none`` strips as no default, as the
construction key does, also where a Pydantic dataclass keeps it for a type rendered with None."""
_ORDERS_CONSTRUCTOR_FIELDS: Final[ContextVar[bool]] = ContextVar("orders_constructor_fields", default=False)
"""Whether constructor ordering runs, which leaves out under ``--order-constructor-fields-by written-defaults`` the
nested factories render preparation has not decided yet."""
_WITHOUT_PLAN: Final = "without plan"
"""The first part of the view the memo keeps the imports of a field under when its class knows it writes no call, and
None for the other fields of such a class, beside those read with its plan (`_FieldRender.imports`)."""


@contextmanager
def ordering_constructor_fields(
    *, before_nullability: bool = False, construction_defaults: bool = False
) -> Generator[None, None, None]:
    """Let the nested factories answer constructor ordering while the block runs.

    Under ``--order-constructor-fields-by written-defaults`` a field holds no nested factory until render preparation
    decides them, and the ordering after that decision orders by the decided ones. ``before_nullability`` reads row
    ``legacy-nested-factory-order-before-nullability`` otherwise. ``construction_defaults`` counts the defaults as the
    construction key gives them, for an ordering that runs before the rendered nullability is final.
    """
    with context_values({
        _ORDERS_CONSTRUCTOR_FIELDS: True,
        _ORDERS_BEFORE_NULLABILITY: before_nullability,
        _ORDERS_BY_CONSTRUCTION_DEFAULTS: construction_defaults,
    }):
        yield


def _counting_construction_defaults(compute: Callable[[], bool], *, counts: bool) -> bool:
    """Return ``compute()``, a required check, with defaults counted by the construction key or the written assignment.

    A required check is no constructor ordering: the nested factories it reads are those it would answer anywhere.
    """
    with context_values({
        _ORDERS_CONSTRUCTOR_FIELDS: False,
        _ORDERS_BEFORE_NULLABILITY: counts,
        _ORDERS_BY_CONSTRUCTION_DEFAULTS: False,
        _COUNTS_CONSTRUCTION_DEFAULTS: counts,
    }):
        return compute()


def _plan_view(field: DataModelFieldBase, ready: RenderReady) -> Hashable:
    """Return what a field's plan reads besides its facts: whether the nested-factory decision answers.

    Under ``--use-default-factory-for-optional-nested-models`` also how constructor ordering asks for nested factories.
    """
    deciding = ready.deciding_nested_factories() is not None
    if not field.use_default_factory_for_optional_nested_models:
        return deciding
    return (
        deciding,
        _ORDERS_CONSTRUCTOR_FIELDS.get(),
        _ORDERS_BEFORE_NULLABILITY.get(),
        _COUNTS_CONSTRUCTION_DEFAULTS.get(),
        _LOOKING_UP_REQUIRED_FIELDS.get(),
    )


@final
@record(eq=False)
class _FieldRender:
    """What a field reads now in the running parse (`_field_render`): its render plan and its imports.

    ``ready`` is the parse's ``RenderReady``, or None outside a parse. Each part is computed when it is read, so a read
    of the plan builds no imports and a read of the imports where the parse keeps nothing for the field builds no plan.
    """

    field: DataModelFieldBase
    ready: RenderReady | None

    def plan(self) -> FieldRenderPlan:
        """Return the plan the parse froze for the field in the current view, else the live one (`live_render_plan`)."""
        if (ready := self.ready) is None or (plan := ready.plan_of(self.field)) is None:
            return live_render_plan(self.field)
        return plan

    def writes_no_call(self) -> bool:
        """Return whether the field is known to write no call without building a plan.

        The plan the parse froze for the field says it, neither after the annotation nor inside it (``annotated_call``),
        else its class knows it (``WRITES_NO_CALL_WITHOUT_PLAN``).
        """
        field = self.field
        if (ready := self.ready) is not None and (plan := ready.plan_of(field)) is not None:
            return plan.call is None and plan.annotated_call is None
        return (known := field.WRITES_NO_CALL_WITHOUT_PLAN) is not None and known(field)

    @property
    def imports(self) -> tuple[Import, ...]:
        """The field's imports, kept in the parse's memo with ``plan`` while the revisions they read hold.

        They are kept for the view the plan is kept for (`_plan_view`); where the memo keeps nothing for the field they
        are computed at each read. Those of a field whose class knows it writes no call before building a plan read
        none: they are kept without one (``_WITHOUT_PLAN``), as the answer, None for the other fields, is kept; both
        read the field's facts alone, so they hold under the same revisions, also once the plans are frozen.
        """
        field, ready = self.field, self.ready
        if ready is None or (memo := ready.derived_from(field)) is None:
            return field.imports
        view = _plan_view(field, ready)
        if (known := field.WRITES_NO_CALL_WITHOUT_PLAN) is not None and (
            kept := memo.derived(
                MemoTable.FIELD_IMPORTS,
                field,
                (_WITHOUT_PLAN, view),
                lambda: field.imports if known(field) else None,
            )
        ) is not None:
            return kept
        return memo.derived(MemoTable.FIELD_IMPORTS, field, view, lambda: field.imports, source=self.plan())


def _field_render(field: DataModelFieldBase) -> _FieldRender:
    """Return what ``field`` reads now in the running parse: the one resolution of its render plan and its imports."""
    return _FieldRender(field, RENDER_READY.get())


def live_render_plan(field: DataModelFieldBase) -> FieldRenderPlan:
    """Return the plan of ``field`` built from its facts as they are now, kept in the parse's memo while they hold.

    The memo keeps one plan for each view (`_plan_view`); a plan rebuilt to compare with a frozen one, and a plan
    outside a parse, is built at each read.
    """
    if (ready := RENDER_READY.get()) is None or (memo := ready.derived_from(field)) is None:
        return field._build_render_plan()  # noqa: SLF001
    return memo.derived(MemoTable.FIELD_RENDER_PLAN, field, _plan_view(field, ready), field._build_render_plan)  # noqa: SLF001


def field_imports(field: DataModelFieldBase) -> tuple[Import, ...]:
    """Return the imports of ``field``, kept in the parse's memo with the plan it reads now (`_FieldRender.imports`)."""
    return _field_render(field).imports


def _keeps_order_before_nullability(field: DataModelFieldBase) -> bool:
    """Return whether the field's nested factory comes under row ``legacy-nested-factory-order-before-nullability``."""
    return (
        field._FIELD_ASSIGNMENT_ROW == "pydantic-dataclass"  # noqa: SLF001
        and field.strip_default_none
        and not field.order_constructor_fields_by_written_defaults
    )


def _nested_model_has_required_fields(field: DataModelFieldBase, source: DataModel, source_key: ModelKey) -> bool:
    """Return whether ``source`` has required constructor fields, which keeps the field from building it by factory.

    Under row ``legacy-nested-factory-order-before-nullability`` the answer kept from the first read, with defaults
    counted by the construction key, is the one constructor ordering reads.
    """
    if _keeps_order_before_nullability(field):
        before_nullability = _required_before_nullability(source, source_key)
        if _ORDERS_BEFORE_NULLABILITY.get():
            return before_nullability
    return _counting_construction_defaults(lambda: _nested_model_required_fields(source, source_key), counts=False)


def _required_before_nullability(source: DataModel, source_key: ModelKey) -> bool:
    """Return whether ``source`` had required constructor fields when row ``legacy-nested-factory-...`` first read it.

    The row is ``legacy-nested-factory-order-before-nullability``; defaults count as the construction key gives them.
    """
    return memoized(
        MemoTable.NESTED_MODEL_REQUIRED_FIELDS_BEFORE_NULLABILITY,
        source_key,
        source,
        None,
        lambda: _counting_construction_defaults(lambda: _nested_model_required_fields(source, source_key), counts=True),
    )


def remember_nested_factory_order_before_nullability(model: DataModel) -> None:
    """Read row ``legacy-nested-factory-order-before-nullability`` for the nested models the model's fields build.

    0.86.0 read it where collecting a module's imports wrote each model's nullability, model by model, so a nested
    model later in the module answered with the nullability its fields were parsed with.
    """
    for field in model.fields:
        if not (_keeps_order_before_nullability(field) and field._takes_nested_model_factory()):  # noqa: SLF001
            continue
        for source in [
            data_type.reference.source
            for data_type in field.data_type.data_types or (field.data_type,)
            if data_type.reference and isinstance(data_type.reference.source, DataModel)
        ]:
            _required_before_nullability(source, model_key_of(source.reference))


def _defers_nested_factory(field: DataModelFieldBase) -> bool:
    """Return whether constructor ordering runs before render preparation decides the field's nested factory.

    Under ``--order-constructor-fields-by written-defaults`` the field then holds none.
    """
    return (
        field.order_constructor_fields_by_written_defaults
        and _ORDERS_CONSTRUCTOR_FIELDS.get()
        and visible_nested_factories() is None
    )


def _nested_model_factory(
    field: DataModelFieldBase, model_cls: type[DataModel], *, assigns: bool = False
) -> _NestedModelFactory | None:
    """Return the factory of the nested model an optional field holds, or None when it cannot have one.

    A nested model that leads back to the field's model, by the decided reference cycles or by its required
    constructor fields being looked up already, has none: its factory would build the field's model again. ``assigns``
    tells that the class body may assign the factory of a class that ``_builds_without_arguments``.
    """
    for data_type in () if _defers_nested_factory(field) else field.data_type.data_types or (field.data_type,):
        if data_type.is_dict:
            continue
        if data_type.reference and isinstance(source := data_type.reference.source, model_cls):
            parent_order, parent_cycle = (
                (None, ()) if (parent := field.parent) is None else _nested_factory_decision(parent)
            )
            if (source_key := model_key_of(source.reference)) in parent_cycle or (
                source_key in _LOOKING_UP_REQUIRED_FIELDS.get()
            ):
                return None
            if _nested_model_has_required_fields(field, source, source_key):
                return None
            if _is_hidden_by_earlier_field(field, source.class_name):
                return _NestedModelFactory(data_type, source, builds_by_name=True)
            match (parent_order, _nested_factory_decision(source)[0]):
                case ((parent_module, parent_index, deferred), (source_module, source_index, _)):
                    by_name = parent_module == source_module and source_index >= parent_index
                    buildable = assigns and deferred and _builds_without_arguments(source)
                    return _NestedModelFactory(data_type, source, by_name, buildable)
                case _:
                    return _NestedModelFactory(data_type, source, builds_by_name=False)
    return None


def _keep_inherited_dataclass_config(extra_template_data: defaultdict[str, dict[str, object]]) -> None:
    """Record ``--keep-inherited-dataclass-config`` for every model, which a Pydantic dataclass reads."""
    extra_template_data[ALL_MODEL][_KEEP_INHERITED_DATACLASS_CONFIG_TEMPLATE_DATA_KEY] = True


def _merge_config_of_generated_bases(extra_template_data: defaultdict[str, dict[str, object]]) -> None:
    """Record ``--merge-config-of-generated-bases`` for every model, which a Pydantic v2 model reads."""
    extra_template_data[ALL_MODEL][_MERGE_CONFIG_OF_GENERATED_BASES_TEMPLATE_DATA_KEY] = True


def _set_nested_model_default_factory_order(models: Sequence[DataModel], metadata: NestedFactoryMetadata) -> None:
    """Publish the declaration order and the reference cycle of each model for the nested model factories."""
    for model in models:
        model.__dict__[_NESTED_MODEL_DEFAULT_FACTORY_ORDER_KEY] = metadata.order[id(model)]
        if recursive_keys := metadata.recursive.get(model_key_of(model.reference)):
            model.__dict__[_NESTED_MODEL_DEFAULT_FACTORY_RECURSIVE_KEYS_KEY] = recursive_keys


def _require_jinja2() -> None:
    """Raise the error naming the jinja2 extra when Jinja2, which renders custom templates, is not installed."""
    require_extra("jinja2", "render custom templates")


def _build_environment(loader: Any, *, auto_reload: bool = True) -> Environment:
    """Build a Jinja environment with built-in filters."""
    from jinja2 import Environment, select_autoescape  # noqa: PLC0415

    env = Environment(
        loader=loader,
        autoescape=select_autoescape(["html", "xml"]),
        auto_reload=auto_reload,
    )
    env.filters["escape_docstring"] = escape_docstring  # For old custom templates
    env.filters["format_docstring"] = format_docstring
    env.filters["repr"] = stable_repr
    env.filters["pprint"] = stable_pformat
    return env


@lru_cache(maxsize=16)
def _get_environment(template_subdir: Path, custom_template_dir: Path | None) -> Environment:
    """Get or create a cached Jinja2 Environment for the given directories."""
    _require_jinja2()
    from jinja2 import ChoiceLoader, FileSystemLoader  # noqa: PLC0415

    loaders: list[FileSystemLoader] = []
    has_custom_loader = False

    if custom_template_dir is not None:
        custom_dir = custom_template_dir / template_subdir
        if cached_path_exists(custom_dir):
            loaders.append(_custom_template_loader(custom_template_dir, custom_dir))
            has_custom_loader = True
        else:
            _remember_missing_custom_template_subdir(custom_template_dir, custom_dir)

    loaders.append(FileSystemLoader(str(TEMPLATE_DIR / template_subdir)))

    loader: ChoiceLoader | FileSystemLoader = ChoiceLoader(loaders) if len(loaders) > 1 else loaders[0]
    return _build_environment(loader, auto_reload=has_custom_loader)


@lru_cache
def _get_template_with_custom_dir(
    template_file_path: Path,
    custom_template_dir: Path | None,
    template_adapter: Callable[[Template], Template] | None = None,
) -> Template:
    """Load and cache a Jinja2 template with optional custom directory support.

    When custom_template_dir is provided, templates are searched in this order:
    1. custom_template_dir/<template_subdir>/
    2. TEMPLATE_DIR/<template_subdir>/ (fallback)

    This allows users to override individual templates (including included ones)
    while keeping other templates from the default directory.
    """
    environment = _get_environment(template_file_path.parent, custom_template_dir)
    return _adapted_template(environment, template_file_path.name, template_adapter, custom_template_dir)


def _adapted_template(
    environment: Environment,
    name: str,
    adapter: Callable[[Template], Template] | None,
    custom_template_dir: Path | None,
) -> Template:
    """Load the template ``name`` from ``environment``, through ``adapter`` when there is one."""
    template = environment.get_template(name)
    return template if adapter is None else _apply_custom_template_adapter(template, adapter, custom_template_dir)


def _uses_original_template_loader(adapter: Callable[[Template], Template]) -> Callable[[Template], Template]:
    """Declare that an internal adapter preserves the observed Jinja loader."""
    adapter.__dict__[_ORIGINAL_TEMPLATE_LOADER_MARKER] = True
    return adapter


def _apply_custom_template_adapter(
    template: Template, adapter: Callable[[Template], Template], custom_template_dir: Path | None
) -> Template:
    """Use the full-root fallback for adapters with unobserved dependencies."""
    if custom_template_dir is not None and not getattr(adapter, _ORIGINAL_TEMPLATE_LOADER_MARKER, False):
        with _missing_custom_template_state.lock:
            if dependencies := _missing_custom_template_state.dependencies.get(custom_template_dir):
                dependencies.require_full_scan()
    return adapter(template)


def _clear_custom_template_render_caches() -> None:
    """Clear cached loaders, environments, and templates after a source change."""
    cached_path_exists.cache_clear()
    _get_environment.cache_clear()
    _get_template_with_custom_dir.cache_clear()
    _get_environment_with_absolute_path.cache_clear()
    _get_template_with_absolute_path.cache_clear()


def _clear_custom_template_caches() -> None:
    """Clear mutable custom-template path, environment, and template caches."""
    with _missing_custom_template_state.lock:
        _clear_custom_template_render_caches()
        _missing_custom_template_state.reset()


def _remember_missing_custom_template_subdir(custom_template_dir: Path, custom_subdir: Path) -> None:
    """Track a missing custom subdirectory while keeping retained state bounded."""
    _remember_custom_template_dependency(custom_template_dir, custom_subdir)
    with _missing_custom_template_state.lock:
        if _missing_custom_template_state.overflow:
            return
        missing_subdirs = _missing_custom_template_state.paths.get(custom_template_dir, ())
        if custom_subdir in missing_subdirs:
            return
        if _missing_custom_template_state.count >= _MAX_MISSING_CUSTOM_TEMPLATE_SUBDIRS:
            _missing_custom_template_state.overflow = True
            return
        _missing_custom_template_state.paths[custom_template_dir] = (*missing_subdirs, custom_subdir)
        _missing_custom_template_state.count += 1


def _visit_custom_template_directory(
    directory_path: Path,
    relative_directory: str,
    entries: list[tuple[str, ...]],
    visited_directories: set[tuple[int, int]],
) -> bool:
    try:
        if directory_path.is_symlink():
            link_target = directory_path.readlink()
            entries.append(("directory-link", relative_directory or ".", link_target.as_posix()))
        directory_stat = directory_path.stat()
    except OSError:
        return False
    directory_identity = (directory_stat.st_dev, directory_stat.st_ino)
    if directory_identity in visited_directories:
        return False
    visited_directories.add(directory_identity)
    return True


def _scan_custom_template_directory(
    directory_path: Path,
    relative_directory: str,
    entries: list[tuple[str, ...]],
    pending_directories: list[tuple[Path, str]],
) -> None:
    from os import scandir  # noqa: PLC0415

    mode_checks = (S_ISDIR, S_ISREG)
    try:
        with scandir(directory_path) as directory_entries:
            for entry in directory_entries:
                relative_path = f"{relative_directory}/{entry.name}" if relative_directory else entry.name
                _scan_custom_template_entry(entry, relative_path, entries, pending_directories, mode_checks)
    except OSError:
        return


def _scan_custom_template_entry(
    entry: DirEntry[str],
    relative_path: str,
    entries: list[tuple[str, ...]],
    pending_directories: list[tuple[Path, str]],
    mode_checks: tuple[Callable[[int], bool], Callable[[int], bool]],
) -> None:
    is_directory, is_regular = mode_checks
    if entry.is_symlink():
        try:
            link_target = Path(entry.path).readlink()
            if entry.is_dir():
                pending_directories.append((Path(entry.path), relative_path))
                return
        except OSError:
            return
        entries.append(("file-link", relative_path, link_target.as_posix()))
    try:
        stat_result = entry.stat()
    except OSError:
        return
    if is_directory(stat_result.st_mode):
        pending_directories.append((Path(entry.path), relative_path))
    elif is_regular(stat_result.st_mode):
        entries.append((
            relative_path,
            str(stat_result.st_mtime_ns),
            str(stat_result.st_ctime_ns),
            str(stat_result.st_size),
        ))


def _get_custom_template_signature(custom_template_dir: Path) -> _CustomTemplateSignature:
    """Return a stable metadata signature for all files a custom template can include."""
    entries: list[tuple[str, ...]] = []
    visited_directories: set[tuple[int, int]] = set()
    pending_directories = [(custom_template_dir, "")]
    while pending_directories:
        directory_path, relative_directory = pending_directories.pop()
        if _visit_custom_template_directory(directory_path, relative_directory, entries, visited_directories):
            _scan_custom_template_directory(directory_path, relative_directory, entries, pending_directories)
    digest = sha256()
    for entry in sorted(entries):
        for value in entry:
            digest.update(value.encode("utf-8", "surrogateescape"))
            digest.update(b"\0")
    return digest.digest()


def _custom_template_path_signature(path: Path) -> tuple[int, ...] | None:
    """Check file identity as well as timestamps, including resolved symlink targets."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size


def _remember_custom_template_dependency(custom_template_dir: Path, path: Path) -> None:
    """Record successful and failed lookups without growing with unused files."""
    with _missing_custom_template_state.lock:
        dependencies = _missing_custom_template_state.dependencies.get(custom_template_dir)
        if dependencies is None or dependencies.overflow or path in dependencies.paths:
            return
        if len(dependencies.paths) >= _MAX_CUSTOM_TEMPLATE_DEPENDENCIES:
            dependencies.require_full_scan()
            return
        dependencies.paths[path] = _custom_template_path_signature(path)


def _remember_custom_template_directory(custom_template_dir: Path, directory: Path) -> None:
    """Include resolved legacy loader roots in the bounded full-scan fallback."""
    with _missing_custom_template_state.lock:
        dependencies = _missing_custom_template_state.dependencies.get(custom_template_dir)
        if dependencies is None or dependencies.incomplete or directory in dependencies.directories:
            return
        if directory.resolve().is_relative_to(custom_template_dir.resolve()):
            return
        if len(dependencies.directories) >= _MAX_CUSTOM_TEMPLATE_DEPENDENCIES:
            dependencies.incomplete = True
            return
        dependencies.directories[directory] = (
            _get_custom_template_signature(directory) if dependencies.overflow else None
        )


def _custom_template_loader(custom_template_dir: Path, directory: Path) -> Any:
    from datamodel_code_generator.model._template_dependencies import DependencyTrackingLoader  # noqa: PLC0415

    _remember_custom_template_directory(custom_template_dir, directory)
    return DependencyTrackingLoader(
        directory, lambda path: _remember_custom_template_dependency(custom_template_dir, path)
    )


def _refresh_custom_template_paths(custom_template_dir: Path) -> None:
    """Check observed dependencies, retaining the full scan when tracking is incomplete."""
    with _missing_custom_template_state.lock:
        if _missing_custom_template_state.overflow:
            _clear_custom_template_caches()
        dependencies = _missing_custom_template_state.dependencies.get(custom_template_dir)
        if dependencies is not None and dependencies.incomplete:
            # Re-read untracked loaders without repeatedly rebuilding an unusable inventory.
            _clear_custom_template_render_caches()
            _missing_custom_template_state.signatures.move_to_end(custom_template_dir)
            return
        if (
            dependencies is not None
            and not dependencies.needs_full_scan
            and all(_custom_template_path_signature(path) == value for path, value in dependencies.paths.items())
        ):
            _missing_custom_template_state.signatures.move_to_end(custom_template_dir)
            return
        signature = _get_custom_template_signature(custom_template_dir)
        if (
            dependencies is not None
            and dependencies.needs_full_scan
            and _missing_custom_template_state.signatures.get(custom_template_dir) == signature
            and all(_get_custom_template_signature(path) == value for path, value in dependencies.directories.items())
        ):
            _missing_custom_template_state.signatures.move_to_end(custom_template_dir)
            return
        _clear_custom_template_render_caches()
        for evicted, _ in _missing_custom_template_state.signatures.put(
            custom_template_dir, signature, _MAX_CUSTOM_TEMPLATE_SIGNATURES
        ):
            _missing_custom_template_state.dependencies.pop(evicted, None)
        _missing_custom_template_state.dependencies[custom_template_dir] = _CustomTemplateDependencies()


@lru_cache(maxsize=16)
def _get_environment_with_absolute_path(
    absolute_template_dir: Path, builtin_subdir: Path, custom_template_dir: Path | None = None
) -> Environment:
    """Get or create a cached Jinja2 Environment for absolute path templates."""
    _require_jinja2()
    from jinja2 import ChoiceLoader, FileSystemLoader  # noqa: PLC0415

    loaders: list[FileSystemLoader] = [
        _custom_template_loader(custom_template_dir, absolute_template_dir)
        if custom_template_dir is not None
        else FileSystemLoader(str(absolute_template_dir)),
        FileSystemLoader(str(TEMPLATE_DIR / builtin_subdir)),
    ]
    return _build_environment(ChoiceLoader(loaders))


@lru_cache
def _get_template_with_absolute_path(
    absolute_template_path: Path,
    builtin_subdir: Path,
    template_adapter: Callable[[Template], Template] | None = None,
    custom_template_dir: Path | None = None,
) -> Template:
    """Load a Jinja2 template from an absolute path with fallback to built-in directory.

    This handles backward compatibility for custom templates found at absolute paths.
    Includes are searched in this order:
    1. The directory containing the absolute template path
    2. TEMPLATE_DIR/<builtin_subdir>/ (fallback for includes not in custom dir)
    """
    environment = _get_environment_with_absolute_path(
        absolute_template_path.parent, builtin_subdir, custom_template_dir
    )
    return _adapted_template(environment, absolute_template_path.name, template_adapter, custom_template_dir)


@lru_cache
def get_template(template_file_path: Path) -> Template:
    """Load and cache a Jinja2 template from the template directory."""
    return _get_template_with_custom_dir(template_file_path, None)


def sanitize_module_name(name: str, *, treat_dot_as_module: bool | None) -> str:
    """Sanitize a module name by replacing invalid characters.

    If treat_dot_as_module is True, dots are preserved in the name.
    If treat_dot_as_module is False or None (default), dots are replaced with underscores.
    """
    pattern = _MODULE_NAME_INVALID_CHAR_WITH_DOTS_PATTERN if treat_dot_as_module else _MODULE_NAME_INVALID_CHAR_PATTERN
    sanitized = pattern.sub("_", name)
    if sanitized and sanitized[0].isdigit():
        sanitized = f"_{sanitized}"
    return sanitized


def _directory_module_name(name: str, *, keep_dots: bool) -> str:
    """Return the name of a directory in a module path: its own when Python imports it by that name, else a file's.

    A directory whose every part is an identifier of the oldest target once its ``-`` is ``_`` as the output writes it
    (``ユーザー``, ``café-models``) keeps its name, a keyword too (row ``legacy-keyword-directory-kept``); any other
    (``my dir``, ``1.0``) is sanitized as the name of a file is. Unless ``keep_dots``, the dots of the name are ``_``.
    """
    name = written_name(name if keep_dots else flat_name(name))
    if all(is_importable_part(part, None, row="legacy-keyword-directory-kept") for part in name.split(".")):
        return name
    return sanitize_module_name(name, treat_dot_as_module=keep_dots)


def get_module_path(name: str, file_path: Path | None, *, treat_dot_as_module: bool | None) -> list[str]:
    """Get the module path components from a name and file path.

    The treat_dot_as_module flag controls behavior:
    - None (default): Split names on dots (backward compat), but sanitize directory and file names (replace dots)
    - True: Split names on dots AND keep dots in directory and file names (for modular output)
    - False: Don't split names on dots AND sanitize directory and file names (new feature for flat output)
    A directory that is not named as Python imports it is sanitized as a file is (``_directory_module_name``).
    """
    should_split_names = treat_dot_as_module is not False
    should_keep_dots = treat_dot_as_module is True
    if file_path:
        sanitized_stem = sanitize_module_name(file_path.stem, treat_dot_as_module=should_keep_dots)
        module_parts = name.split(".")[:-1] if should_split_names else []
        return [
            *(_directory_module_name(part, keep_dots=should_keep_dots) for part in file_path.parts[:-1]),
            sanitized_stem,
            *module_parts,
        ]
    return name.split(".")[:-1] if should_split_names else []


def get_module_name(name: str, file_path: Path | None, *, treat_dot_as_module: bool | None) -> str:
    """Get the full module name from a name and file path."""
    return ".".join(get_module_path(name, file_path, treat_dot_as_module=treat_dot_as_module))


class TemplateBase(ABC):
    """Abstract base class for template-based code generation."""

    @cached_property
    @abstractmethod
    def template_file_path(self) -> Path:
        """Name the Jinja2 file of the subclass; `template` loads it once per instance."""
        raise NotImplementedError

    @cached_property
    def template(self) -> Template:
        """Get the cached Jinja2 template instance."""
        return get_template(self.template_file_path)

    @abstractmethod
    def render(self) -> str:
        """Render the Jinja2 template with subclass-supplied context variables."""
        raise NotImplementedError

    def _render(self, *args: Any, **kwargs: Any) -> str:
        return self.template.render(*args, **kwargs)

    @override
    def __str__(self) -> str:
        """Return the rendered template as a string."""
        return self.render()


class BaseClassDataType(DataType):
    """DataType subclass for base class references."""

    @property
    @override
    def adds_reference_null(self) -> bool:
        """Keep nullable model references out of class inheritance clauses."""
        return False


def _library_base_class(library_base: Import, alias: str) -> tuple[BaseClassDataType, Import]:
    """Return the base of the generated base class and its import: ``library_base``, which it stands for, as ``alias``.

    The base carries the import it names, as a configured base does, so the aliases of a module's imports keep one
    binding for the base, the fields that name the same class and the import line.
    """
    base_import = Import(from_=library_base.from_, import_=library_base.import_, alias=alias)
    return BaseClassDataType(type=alias, import_=base_import), base_import


UNDEFINED: Any = Sentinel("UNDEFINED")
"""The default of a field that declares none; a copy, a deep copy and a pickle of it are itself."""


def _default_state(default: object) -> DefaultState:
    """Return what a field's default is: none given (``UNDEFINED``), ``None``, or another value."""
    return "undefined" if default is UNDEFINED else "none" if default is None else "value"


class BaseLayoutView(NamedTuple):
    """How the layouts of generated bases look before the processing of each module changes them.

    ``is_slot`` accepts the fields that keep a slot whatever that processing does, ``layout_model`` gives the model
    whose layout a model may take from it, and ``is_opaque`` tells the models that are, or hold beside their generated
    bases, a class whose layout the generator does not read. ``is_replaced``, where given, tells the models that the
    output replaces whole by an imported class: their generated bases are not read, they stay unread leaves.
    """

    is_slot: Callable[[DataModelFieldBase], bool]
    layout_model: Callable[[DataModel], DataModel]
    is_opaque: Callable[[DataModel], bool]
    is_replaced: Callable[[DataModel], bool] | None = None


def _is_instance_field(field: DataModelFieldBase) -> bool:
    """Return whether a field takes a slot of its struct, unlike the class variable a msgspec tag field becomes."""
    return not field.is_class_var


def _same_model(model: DataModel) -> DataModel:
    """Return the model itself as the model whose layout it has."""
    return model


def _model_written(field: DataModelFieldBase, *, keeps_none: bool = False) -> ModelWritten:
    """Return the written assignment of a field as the neutral rule reads it: its call, declared factory and default."""
    return ModelWritten(
        text=bool(field.field),
        declared_factory=field.has_default_factory,
        default=_default_state(field.default),
        keeps_none=keeps_none,
    )


def _assignment_inputs(
    field: DataModelFieldBase, row: AssignmentRow, written: WrittenAssignment | None = None
) -> AssignmentInputs:
    """Read the facts ``classify_assignment`` decides on from a live field, with its own written assignment by default.

    The written assignment is read as the field renders it now, nested-model default factories included, before L6
    records the recursive paths that drop them (row ``legacy-nested-factory-at-read`` of
    ``model/_decisions/assignment.py``).
    """
    written = field._written_assignment() if written is None else written  # noqa: SLF001
    return AssignmentInputs(
        row=row,
        written=written,
        required=requires_value(field),
        strips_none=field.should_strip_default_none(),
        annotated=field.use_annotated,
        class_var=field.is_class_var,
        init_excluded=excluded_from_init(field),
        visibility=(
            field._dataclass_visibility()  # noqa: SLF001
            if row == "pydantic-dataclass" or isinstance(written, PydanticDataclassWritten)
            else None
        ),
        keeps_stripped_place=row in {"msgspec", "pydantic-dataclass"} and _keeps_stripped_place(field),
    )


def _keeps_stripped_place(field: DataModelFieldBase) -> bool:
    """Return whether the field takes its constructor place among those without a default, as in 0.86.0.

    ``--strip-default-none`` strips the field's ``None`` default, which a msgspec Struct writes as ``UNSET`` and a
    Pydantic dataclass as ``None`` for a type that admits None all the same, and neither
    ``--order-constructor-fields-by written-defaults`` nor ``--use-default-with-required`` is given.
    """
    return (
        not (field.order_constructor_fields_by_written_defaults or field.use_default_with_required)
        and field.should_strip_default_none()
    )


def _classify_field_assignment(
    field: DataModelFieldBase, row: AssignmentRow, written: WrittenAssignment | None = None
) -> AssignmentFacts:
    """Return the assignment facts of a field under an output model's row."""
    return classify_assignment(_assignment_inputs(field, row, written))


def _model_of_reference(reference: Reference) -> DataModel | None:
    """Return the model a reference names, as the written output holds it, or None when it names no model."""
    return source if isinstance(source := reference.source, DataModel) else None


def _field_source_name(field: DataModelFieldBase) -> str | None:
    """Return the name the schema gives the field: its original name, else its name."""
    return field.original_name if field.original_name is not None else field.name


def _has_field_assignment(field: DataModelFieldBase) -> bool:
    """Return whether a standard model field renders with an assignment."""
    return _classify_field_assignment(field, "model").assigned


def _get_field_default_info(field: DataModelFieldBase) -> tuple[bool, bool]:
    """Return neutral constructor-default semantics for output fields."""
    return _classify_field_assignment(field, "model", _model_written(field)).default_info


def _field_participates_in_constructor(field: DataModelFieldBase) -> bool:
    return participates_in_constructor("model", init_excluded=excluded_from_init(field), class_var=field.is_class_var)


class DataModelArgumentsWithoutMethods(TypedDict, total=False):
    """The keyword arguments of ``DataModel.__init__`` but ``methods``, for subclasses that pass them on."""

    reference: Required[Reference]
    fields: Required[list[DataModelFieldBase]]
    decorators: list[str] | None
    base_classes: list[Reference] | None
    custom_base_class: str | list[str] | None
    custom_template_dir: Path | None
    extra_template_data: defaultdict[str, dict[str, Any]] | None
    path: Path | None
    description: str | None
    default: Any
    nullable: bool
    keyword_only: bool
    frozen: bool
    treat_dot_as_module: bool | None
    dataclass_arguments: DataclassArguments | None


class DataModelArguments(DataModelArgumentsWithoutMethods, total=False):
    """The keyword arguments of ``DataModel.__init__``, for subclasses that pass them on."""

    methods: list[str] | None


class DataModel(TemplateBase, Nullable, ABC):  # noqa: PLR0904
    """Abstract base class for all data model types.

    Handles template rendering, import collection, and model relationships.
    """

    _field_name_bindings: FieldNameBindings | None = None
    _builtin_name_bindings: Mapping[str, str] | None = None
    class_alias: str | None = None
    """The name the module binds beside the class, which the models before its end write."""
    target_python_version: PythonVersion = NEWEST_TARGET
    """The target Python whose names the model writes from template data: the newest unless it was built for one."""
    reused_reference: Reference | None = None
    """The reference of the model that reuse replaced with this empty subclass of an equal model."""

    TEMPLATE_FILE_PATH: ClassVar[str] = ""
    BASE_CLASS: ClassVar[str] = ""
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = ()
    ONE_CLASS_IMPORTS: ClassVar[tuple[tuple[Import, ...], ...]] = ()
    """Groups of imports that bind one class for the output, the one a module keeps first: no import takes an alias
    beside another of its group, and the output's ``resolve_module_import_conflicts`` keeps one of them."""
    IS_ALIAS: ClassVar[bool] = False
    IS_ROOT_MODEL: ClassVar[bool] = False
    DEFERS_RECURSIVE_TYPE_HINT: ClassVar[bool] = False
    SUPPORTS_GENERIC_BASE_CLASS: ClassVar[bool] = True
    FIRST_BASE_CONFIGURES: ClassVar[bool] = False
    """Whether the first base of a class gives an option its bases set differently, not the last (msgspec)."""
    EVALUATES_ANNOTATIONS_IN_BASES: ClassVar[bool] = False
    """Whether the library evaluates a field's string annotation in the namespace of each base declaring it too."""
    _INHERITED_ATTRIBUTE_REGIMES: ClassVar[tuple[_InheritedRegime, ...]] = ()
    """How the library binds the inherited names a base's field declaration gives the class, where it evaluates the
    annotations of a subclass in the namespace of its bases (``EVALUATES_ANNOTATIONS_IN_BASES``): the regimes
    (``_InheritedRegime``) of its releases, of which ``_inherited_attribute_regimes`` keeps those the target admits."""
    _SETS_INHERITED_DEFAULTS: ClassVar[bool] = False
    """Whether a release of the library sets the defaults of inherited fields on the class before it evaluates its
    annotations, which ``_inherited_default_bindings`` keeps where the target admits that release."""
    _EVALUATES_COLLECTED_ANNOTATIONS: ClassVar[bool] = False
    """Whether the library evaluates the annotations of the inherited fields too in the namespace of the class."""
    FIELD_ASSIGNMENT_CHECKER: ClassVar[Callable[[DataModelFieldBase], bool]] = staticmethod(_has_field_assignment)
    FIELD_DEFAULT_CLASSIFIER: ClassVar[Callable[[DataModelFieldBase], tuple[bool, bool]]] = staticmethod(
        _get_field_default_info
    )
    FIELD_PARTICIPATES_IN_CONSTRUCTOR: ClassVar[Callable[[DataModelFieldBase], bool]] = staticmethod(
        _field_participates_in_constructor
    )
    FIELD_CONSTRUCTION_ORDER_KEY: ClassVar[Callable[[DataModelFieldBase], bool] | None] = None
    """Order key of the fields when the model is built: True for a field whose class-body default is known then.

    None for a model that keeps its fields in schema order when it is built.
    """
    _ASSIGNMENT_ROW: ClassVar[AssignmentRow | None] = "model"
    """The row of ``classify_assignment`` that the hooks above are views of.

    None for a class that brings its own assignment hooks without naming a row, whose hooks then answer.
    """
    SUPPORTS_TREE_SCOPE_REUSE_MODEL_INHERITANCE: ClassVar[bool] = False
    # Kept opaque so this generic layer does not import reference-layer policy.
    FIELD_NAME_MODEL_TYPE: ClassVar[Any] = None
    FIELD_NAME_RESOLVER_CLASS: ClassVar[Any] = None
    EXPLICIT_ALIAS_CONFLICT_CHECKER: ClassVar[Callable[[DataModelFieldBase, str], bool] | None] = None
    USES_DATACLASS_ARGUMENTS: ClassVar[bool] = False
    SUPPORTS_REQUIRED_INHERITED_FIELD_ASSIGNMENT: ClassVar[bool] = False
    REQUIRES_EXPLICIT_INHERITED_FACTORY_OVERRIDE: ClassVar[bool] = False
    REQUIRED_ASSIGNMENT_COUNTS_AS_CONSTRUCTOR_DEFAULT: ClassVar[bool] = False
    SUPPORTS_DISCRIMINATOR: ClassVar[bool] = False
    SUPPORTS_INHERITED_DISCRIMINATOR_ENUM: ClassVar[bool] = False
    SUPPORTS_FIELD_RENAMING: ClassVar[bool] = False
    SUPPORTS_FIELD_TYPE_RENAMING: ClassVar[bool] = False
    HIDING_FIELD_RESOLUTION: ClassVar[Literal["field", "type"] | None] = None
    """How a type checker is told a field that the class body assigns from the type its name hides, if it is.

    ``"field"`` renames the field and keeps its wire name as an alias, ``"type"`` renames the type where the field has
    no alias to keep it by; None leaves the field (the class body does not assign it)."""
    NORMALIZES_FIELD_NAMES: ClassVar[bool] = False
    RESOLVES_STRING_ANNOTATIONS_FROM_MODULE: ClassVar[bool] = False
    WRITES_QUOTED_NAMES_IN_TYPING_GENERICS: ClassVar[bool] = False
    SUPPORTS_KW_ONLY: ClassVar[bool] = False
    REQUIRES_MODEL_LEVEL_KW_ONLY: ClassVar[bool] = False
    SUPPORTS_BOOLEAN_LITERAL: ClassVar[bool] = True
    SUPPORTS_NULL_ENUM_MEMBER: ClassVar[bool] = True
    _DECODES_MIXED_ENUM_VALUES: ClassVar[bool] = True
    """Whether the output decodes an Enum whose values are not all str or all int (msgspec does not)."""
    _DECODES_VALUE_UNIONS: ClassVar[bool] = True
    """Whether the output decodes a union of any value types (msgspec decodes unions of some kinds only)."""
    _HOLDS_PROPERTIES: ClassVar[bool] = True
    """Whether the class can define a property (a TypedDict cannot)."""
    _READ_BY_PYDANTIC: ClassVar[bool] = False
    """Whether Pydantic builds the output, so that a run states the Pydantic release its constructs need."""
    _READ_BY_MSGSPEC: ClassVar[bool] = False
    """Whether msgspec decodes data by the output's annotations, which it resolves at the first decode."""
    _PYDANTIC_FORM: ClassVar[PydanticConstruct | None] = None
    """The construct that the model's own form writes where Pydantic reads it, such as a ``type`` statement."""
    _LITERAL_HOLDS_ENUM_MEMBERS: ClassVar[bool] = True
    """Whether the output validates a ``Literal`` of enum members (msgspec does not)."""
    _LAYERS_REPEATED_CONSTRAINTS: ClassVar[bool] = True
    """Whether the output checks a constraint written on an alias whose type sets the same one (msgspec raises)."""
    _CHECKS_CONSTRAINTS: ClassVar[bool] = False
    """Whether the output checks the constraints of a value (bounds, lengths, patterns) when it reads data."""
    _FIELD_VALUE_HASHES: ClassVar[Callable[[DataModelFieldBase], bool] | None] = None
    """Whether the values the output validates for a field hash as builtin values (``field_value_hashes``), where a
    set item model of a parse whose models the class writes may keep its builtin hash; None where none may."""
    _DICT_KEYS_TAKE_ROOT_TYPE: ClassVar[bool] = False
    """Whether a dict key that names a model of the class may take its root type (hashability): the class wraps one
    root value, and its instances can be dict keys only when frozen."""
    _BASE_FIELDS: ClassVar[_mro.MemberRule] = "collected"
    """How a model of the class takes the fields it does not declare from its bases (`_mro.collect_members`): as
    dataclasses, Pydantic and msgspec collect them; TypedDict output keeps the nearest declaration."""
    _PYTHON_CHECKS_BASES: ClassVar[bool] = True
    """Whether Python creates the class from its bases, refusing a base listed twice and bases whose orders C3 cannot
    merge; a TypedDict merges the keys of its bases itself."""
    _KEEPS_INHERITED_FIELD_TYPES: ClassVar[bool] = False
    """Whether a subclass must declare an inherited field as its bases declare it, as type checkers hold a TypedDict
    key: a model whose field narrows one declares the fields of its bases itself (`_declares_inherited_fields`)."""
    REQUIRES_FIELD_DEPENDENCY_ORDERING: ClassVar[bool] = False
    REQUIRES_TAGGED_UNION_DISCRIMINATOR: ClassVar[bool] = False
    REQUIRES_UNIQUE_FIELD_ALIASES: ClassVar[bool] = False
    FLATTENS_CONFLICTING_BASE_LAYOUTS: ClassVar[bool] = False
    REQUIRES_ADDITIONAL_PROPERTIES_REFERENCE_CLASSES: ClassVar[bool] = False
    SUPPORTS_TYPED_DICT_TOTAL_FALSE: ClassVar[bool] = False
    SUPPORTS_DESERIALIZED_DEFAULT_VALUES: ClassVar[bool] = True
    SUPPORTS_ANNOTATED_CONSTRAINTS: ClassVar[bool] = False
    ANNOTATED_CONSTRAINTS_CONTEXT: ClassVar[object | None] = None
    TYPED_EXTRA_FIELD_NAME: ClassVar[str | None] = None
    TYPED_EXTRA_PLAIN_ANNOTATION_TEMPLATE_DATA_KEY: ClassVar[str | None] = None
    REQUIRES_RUNTIME_IMPORTS_WITH_RUFF_CHECK: ClassVar[bool] = False
    REQUIRES_EXPLICIT_DEFERRED_ANNOTATIONS_FOR_FORWARD_REFS: ClassVar[bool] = False
    _FREEZES_FIELD_RENDER_PLANS: ClassVar[bool] = False
    """Whether the parse freezes a render plan for each field at B2 (``model/_render_plan.py``)."""
    SUPPORTS_SCHEMA_RUNTIME_VALIDATION: ClassVar[bool] = False
    WRITES_CLOSED_ADDITIONAL_PROPERTIES: ClassVar[bool] = False
    """Whether ``additionalProperties: false`` is written as closedness (``extra='forbid'``, ``closed=True``)."""
    ROOT_MODEL_CONSTRAINTS_FALLBACK: ClassVar[
        Callable[[Path | None], Callable[[list[DataModelFieldBase]], type[DataModel] | None] | None] | None
    ] = None
    # Retain the original extension hook; the backend interprets its result.
    PLAIN_PATTERN_ROOT_TYPES: ClassVar[
        Callable[[], tuple[type[DataModel], type[DataModel], type[DataModelFieldBase], type[_types.DataTypeManager]]]
        | None
    ] = None
    PLAIN_PATTERN_ROOT_CHECKER: ClassVar[
        Callable[
            [
                type[DataModel],
                type[DataModel],
                type[DataModelFieldBase],
                type[_types.DataTypeManager],
                Iterable[DataType],
            ],
            bool,
        ]
        | None
    ] = None
    SCHEMA_RUNTIME_VALIDATION_ROOT_MODEL: ClassVar[Callable[[], type[DataModel]] | None] = None
    DOCSTRING_INDENT: ClassVar[int] = 4
    FIELD_DOCSTRING_INDENT: ClassVar[int] = 4
    FORMAT_DESCRIPTION_AS_DOCSTRING: ClassVar[bool] = True
    CUSTOM_TEMPLATE_ADAPTER: ClassVar[Callable[[Template], Template] | None] = None
    # A static callable avoids allocating bound methods on dependency-index cache misses.
    _INCLUDE_DICT_KEY_REFERENCE_CLASSES: ClassVar[Callable[[DataModel], bool] | None] = None
    _TYPED_EXTRA_DICT_KEY_CAPABILITY: ClassVar[Callable[[DataType], bool] | None] = None
    has_forward_reference: bool = False
    serialized_as_any: bool | None = None
    """Whether ``--use-serialize-as-any`` wraps a type naming the model, as the final class hierarchy decides under
    --use-serialize-as-any-for-every-subclass; None where nothing decided it (``_writes_serialize_as_any``)."""
    discriminator_tag: tuple[Any, Any] | None = None

    @classmethod
    def _default_construction(cls, selected: _SelectedValues) -> _DefaultConstruction | None:
        """Return how the runtime builds the models the defaults of the model's fields hold, None where it builds none.

        ``selected`` gives the values the selected ``--deserialize-default-values`` give; ``build_default_values``
        reads and writes the defaults with what this returns.
        """

    def default_construction(self, selected: _SelectedValues) -> _DefaultConstruction | None:
        """Return how the runtime builds the models the defaults of this model's fields hold, None for none."""
        return self._default_construction(selected)

    @classmethod
    def resolve_module_import_conflicts(
        cls,
        models: Iterable[DataModel],
        model_imports: Mapping[DataModel, tuple[Import, ...]],
        imports: Imports,
    ) -> None:
        """Resolve output-owned conflicts after module imports are finalized."""

    @classmethod
    def create_typed_extra_field(
        cls,
        *,
        field_model: type[DataModelFieldBase],  # noqa: ARG003
        data_type: DataType,  # noqa: ARG003
    ) -> DataModelFieldBase | None:
        """Create a model-specific typed extra field when supported."""
        return None

    @classmethod
    def order_fields_for_construction(cls, fields: Iterable[DataModelFieldBase]) -> list[DataModelFieldBase]:
        """Return the fields sorted by ``FIELD_CONSTRUCTION_ORDER_KEY``, or as given when the model has no such key."""
        with ordering_constructor_fields():
            return list(fields) if (key := cls.FIELD_CONSTRUCTION_ORDER_KEY) is None else sorted(fields, key=key)

    def apply_discriminator_tag(  # noqa: PLR6301
        self,
        field: DataModelFieldBase,  # noqa: ARG002
        field_name: str,  # noqa: ARG002
        value: Any,  # noqa: ARG002
    ) -> bool:
        """Apply an output-specific tagged-union discriminator when supported.

        Return whether the discriminator ``field`` leaves the instance fields as a class variable, which the parse
        writes into its extras (``is_classvar``) through the store.
        """
        return False

    def opt_out_of_inherited_tag(self) -> None:
        """Clear an output-specific tagged-union discriminator of the model or inherited from a base, when supported."""

    def has_keyword_only_definition(self) -> bool:  # noqa: PLR6301
        """Return whether the model already makes inherited fields keyword-only."""
        return False

    @property
    def refuses_other_keys(self) -> bool:
        """Whether the class refuses a key none of its fields takes; the outputs that check constraints answer it."""
        raise NotImplementedError

    def flatten_conflicting_base_layouts(self, view: BaseLayoutView, flatten: Callable[[DataModel], None]) -> None:
        """Flatten the model where the output cannot combine the layouts of its generated bases, as msgspec cannot."""

    def _declares_inherited_fields(self) -> bool:  # noqa: PLR6301
        """Return whether the model declares the fields of its bases itself (`_KEEPS_INHERITED_FIELD_TYPES`)."""
        return False

    def keeps_inherited_field_types(self) -> bool:
        """Return whether a subclass declares an inherited field as its bases do (`_KEEPS_INHERITED_FIELD_TYPES`)."""
        return self._KEEPS_INHERITED_FIELD_TYPES

    @staticmethod
    def _base_layout_key(field: DataModelFieldBase) -> object:
        """Return the name that ``flatten_base_layouts`` merges the declarations of a field by: its Python name."""
        return id(field) if field.name is None else field.name

    def adopt_base_options(self) -> None:
        """Make the options the generated bases give the model its own, before it drops them (``flatten_base_layouts``).

        Only msgspec Structs take options from their bases; other models have none to take.
        """

    def mark_root_model_subclass(self) -> None:
        """Make the model a root model class, as the subclass of one it adds nothing to (``keeps_root_model_base``).

        Only Pydantic v2 models write a config item a root model class refuses; other models have none to drop.
        """

    def flatten_base_layouts(
        self, adopt_field: Callable[[DataModelFieldBase, bool], DataModelFieldBase]
    ) -> list[DataModelFieldBase]:
        """Return the fields that declare the model without its generated bases.

        Each base gives its fields after those of its own bases, in declaration order, and the model its fields last.
        A name (``_base_layout_key``) keeps its first position and the field declared last, and is required where any
        declaration requires it, as allOf merges the properties of its parts. ``adopt_field`` makes a field one of the
        model, required or not.
        """
        fields: dict[object, DataModelFieldBase] = {}
        required: dict[object, bool] = {}
        for field in self.iter_all_fields():
            key = self._base_layout_key(field)
            fields[key] = field
            required[key] = required.get(key, False) or field.required
        return [adopt_field(field, required[key]) for key, field in fields.items()]

    def orders_required_assignments_before_defaults(self) -> bool:  # noqa: PLR6301
        """Return whether required fields written as assignments must precede the fields with defaults."""
        return False

    def keeps_assignment_with_required_fields(self, field: DataModelFieldBase) -> bool:  # noqa: ARG002, PLR6301
        """Return whether a field written as an assignment stays among the required fields without one."""
        return False

    @classmethod
    def configure_annotations(
        cls,
        extra_template_data: defaultdict[str, dict[str, Any]],
        *,
        target_python_version: PythonVersion,
        use_deferred_annotations: bool,
    ) -> None:
        """Prepare the output's annotation representation for the target runtime."""
        if key := cls.TYPED_EXTRA_PLAIN_ANNOTATION_TEMPLATE_DATA_KEY:
            extra_template_data.setdefault(ALL_MODEL, {})[key] = (
                python_target_meets("python.deferred_annotations", target_python_version.version_key)
                or not use_deferred_annotations
            )

    @classmethod
    def configure_required_fields(
        cls,
        extra_template_data: defaultdict[str, dict[str, Any]],
        *,
        target_python_version: PythonVersion,
        use_total_false: bool,
    ) -> None:
        """Preserve the declared total=False capability for custom output classes."""
        if use_total_false and cls.SUPPORTS_TYPED_DICT_TOTAL_FALSE:
            data = extra_template_data[ALL_MODEL]
            data["use_total_false_for_typed_dict"] = True
            if not python_target_meets("python.typed_dict_required", target_python_version.version_key):
                data["use_total_false_typeddict_backport"] = True

    @classmethod
    def configure_closed_typed_dict(
        cls,
        extra_template_data: defaultdict[str, dict[str, Any]],
        *,
        use_closed_typed_dict: bool,
    ) -> None:
        """Record ``--no-use-closed-typed-dict``, which only a TypedDict reads: no PEP 728 ``closed``.

        The ``additionalProperties`` a schema states stays in the template data of every output, which reads it as
        its own closedness (``extra='forbid'`` of a Pydantic model).
        """
        if not use_closed_typed_dict:
            extra_template_data[ALL_MODEL][_USE_CLOSED_TYPED_DICT_TEMPLATE_DATA_KEY] = False

    @classmethod
    def configure_dataclass_arguments(
        cls,
        extra_template_data: defaultdict[str, dict[str, Any]],
        *,
        keep_false_dataclass_arguments: bool,
    ) -> None:
        """Record ``--keep-false-dataclass-arguments``, which an output that writes dataclass arguments reads."""
        if keep_false_dataclass_arguments and cls.USES_DATACLASS_ARGUMENTS:
            extra_template_data[ALL_MODEL][_KEEP_FALSE_DATACLASS_ARGUMENTS_TEMPLATE_DATA_KEY] = True

    @property
    def written_dataclass_arguments(self) -> dict[str, Any]:
        """Return the dataclass arguments the decorator writes (``_written_dataclass_arguments``)."""
        return _written_dataclass_arguments(
            self.dataclass_arguments,
            keep_false=self._keeps_false_dataclass_arguments,
        )

    @property
    def _keeps_false_dataclass_arguments(self) -> bool:
        """Return whether the decorator writes the dataclass arguments set False (--keep-false-dataclass-arguments)."""
        return bool(self.extra_template_data.get(_KEEP_FALSE_DATACLASS_ARGUMENTS_TEMPLATE_DATA_KEY))

    def _refused_dataclass_arguments(self, arguments: Mapping[str, bool]) -> list[str]:
        """Return why ``dataclasses.dataclass`` refuses these written arguments at import, one reason each.

        It does on every Python from 3.10: ``order`` needs ``eq``; ``weakref_slot`` needs ``slots`` and Python 3.11,
        which added it.
        """
        refused = _order_refusals(arguments)
        if arguments.get("weakref_slot") and not arguments.get("slots"):
            refused.append("weakref_slot=True needs slots=True")
        if "weakref_slot" in arguments and not python_target_meets(
            "python.dataclass_weakref_slot", self.target_python_version.version_key
        ):
            minimum = REQUIREMENTS["python.dataclass_weakref_slot"].minimum
            refused.append(f"weakref_slot needs --target-python-version {minimum} or higher")
        return refused

    def _checked_dataclass_arguments(self, class_name: str) -> dict[str, bool]:
        """Return the decorator arguments the built-in template reads (``_safe_dataclass_arguments``).

        The generation stops on those it writes (``written_dataclass_arguments``) that the decorator refuses
        (``_refused_dataclass_arguments``), instead of writing a module that fails to import.
        """
        arguments = _safe_dataclass_arguments(self.dataclass_arguments)
        written = _written_dataclass_arguments(arguments, keep_false=self._keeps_false_dataclass_arguments)
        if refused := self._refused_dataclass_arguments(written):
            decorator = ", ".join(f"{name}={value}" for name, value in written.items())
            msg = f"model {stable_repr(class_name)} cannot write @dataclass({decorator}): {'; '.join(refused)}"
            raise Error(msg)
        return arguments

    @staticmethod
    def requires_extra_items_backport(target_python_version: PythonVersion) -> bool:
        """Preserve the historic extra-item template flag for custom output metadata."""
        return not python_target_meets("python.typed_dict_closed", target_python_version.version_key)

    @staticmethod
    def resolve_dataclass_arguments(
        arguments: DataclassArguments | None, *, frozen: bool, keyword_only: bool
    ) -> DataclassArguments:
        """Preserve explicit decorator arguments ahead of the legacy flags."""
        if arguments is not None:
            return arguments
        arguments = {}
        if frozen:
            arguments["frozen"] = True
        if keyword_only:
            arguments["kw_only"] = True
        return arguments

    @classmethod
    def prepare_constructor_arguments(
        cls,
        arguments: dict[str, Any],
        *,
        dataclass_arguments: DataclassArguments | None,
        frozen: bool,
        keyword_only: bool,
    ) -> None:
        """Adapt shared model creation options to the selected output constructor."""
        if not cls.USES_DATACLASS_ARGUMENTS:
            arguments.pop("dataclass_arguments", None)
            return
        if (explicit_arguments := arguments.pop("dataclass_arguments", None)) is None:
            explicit_arguments = dataclass_arguments
        arguments["dataclass_arguments"] = cls.resolve_dataclass_arguments(
            explicit_arguments, frozen=frozen, keyword_only=keyword_only
        )
        arguments.pop("frozen", None)
        arguments.pop("keyword_only", None)

    def enable_model_keyword_only(self) -> None:
        """Enable output-specific model-level keyword-only behavior when supported."""

    @classmethod
    def prepare_required_inherited_field(
        cls,
        field: DataModelFieldBase,
        inherited_field: DataModelFieldBase,
        *,
        explicit_extras: Collection[str] = (),
    ) -> None:
        """Preserve output-specific inherited state until requiredness is final."""
        if inherited_field.has_default_factory and "default_factory" not in explicit_extras:
            field.__dict__[_REQUIRED_INHERITED_DEFAULT_FACTORY_KEY] = True
        cls.finalize_required_inherited_field(field)

    @staticmethod
    def finalize_required_inherited_field(field: DataModelFieldBase) -> None:
        """Remove an inherited factory once the child field is known to be required."""
        if field.required and field.__dict__.pop(_REQUIRED_INHERITED_DEFAULT_FACTORY_KEY, False):
            field.extras.pop("default_factory", None)

    @classmethod
    def restore_required_inherited_field_state(cls, field: DataModelFieldBase) -> bool:  # noqa: ARG003
        """Restore output-specific inherited state after requiredness is final."""
        return False

    @classmethod
    def resolve_nested_constrained_model_type(
        cls,
        configured_root_model_type: type[DataModel],
    ) -> type[DataModel]:
        """Return the model type used for nested constrained values."""
        return configured_root_model_type

    @classmethod
    def resolve_type_alias_model_type(
        cls,
        configured_root_model_type: type[DataModel],
        target_python_version: PythonVersion,  # noqa: ARG003
    ) -> type[DataModel]:
        """Return the model type that --use-type-alias selects for a root value."""
        return configured_root_model_type

    @staticmethod
    def store_additional_properties_value(
        extra_template_data: dict[str, Any],
        *,
        value: bool,
        use_backport: bool = False,
    ) -> None:
        """Store an additional-properties constraint in model-owned metadata."""
        extra_template_data[_ADDITIONAL_PROPERTIES_TEMPLATE_DATA_KEY] = value
        if use_backport:
            extra_template_data[_USE_TYPED_DICT_BACKPORT_TEMPLATE_DATA_KEY] = True

    @staticmethod
    def has_additional_properties_type(extra_template_data: dict[str, Any]) -> bool:
        """Return whether model metadata contains a typed additional-properties entry."""
        return _ADDITIONAL_PROPERTIES_TYPE_TEMPLATE_DATA_KEY in extra_template_data

    @classmethod
    def store_additional_properties_type(
        cls,
        extra_template_data: dict[str, Any],
        type_hint: str,
        reference_classes: set[str] | None = None,
        *,
        root_model_type: type[DataModel] | None = None,
        imports: tuple[Import, ...] = (),
        use_backport: bool = False,
    ) -> None:
        """Store typed additional-properties metadata and its dependencies."""
        del imports
        expression = stable_repr(str(type_hint)) if reference_classes else type_hint
        extra_template_data[_ADDITIONAL_PROPERTIES_TYPE_TEMPLATE_DATA_KEY] = _make_internal_type_expression(
            type_hint,
            expression,
        )
        if use_backport:
            extra_template_data[_USE_TYPED_DICT_BACKPORT_TEMPLATE_DATA_KEY] = True
        if reference_classes is not None:
            cls.store_additional_properties_reference_classes(
                extra_template_data,
                reference_classes,
                root_model_type=root_model_type,
            )

    @classmethod
    def store_additional_properties_reference_classes(
        cls,
        extra_template_data: dict[str, Any],
        reference_classes: set[str],
        *,
        root_model_type: type[DataModel] | None = None,
    ) -> None:
        """Store dependency metadata for every configured output model shape."""
        store_data_model_metadata = cls._store_additional_properties_reference_classes
        store_data_model_metadata(extra_template_data, reference_classes)
        if root_model_type is None or root_model_type is cls:
            return
        # Keep legacy custom output hooks working without exposing them to parsers.
        store_root_model_metadata = root_model_type._store_additional_properties_reference_classes  # noqa: SLF001
        if store_root_model_metadata is store_data_model_metadata:
            return
        store_root_model_metadata(extra_template_data, reference_classes)

    @staticmethod
    def _store_additional_properties_reference_classes(
        extra_template_data: dict[str, Any],
        reference_classes: set[str],
    ) -> None:
        """Store parse-time additional-properties dependencies in model-owned metadata."""
        extra_template_data[_ADDITIONAL_PROPERTIES_REFERENCE_CLASSES_TEMPLATE_DATA_KEY] = reference_classes

    @property
    def _additional_properties_reference_classes(self) -> Collection[str]:
        """Return model-owned dependencies contributed by additional properties."""
        return self.extra_template_data.get(_ADDITIONAL_PROPERTIES_REFERENCE_CLASSES_TEMPLATE_DATA_KEY, ())

    @property
    def additional_properties_reference_classes(self) -> Collection[str]:
        """Return dependencies contributed by model-owned additional properties."""
        return self._additional_properties_reference_classes

    def __init__(
        self,
        *,
        reference: Reference,
        fields: list[DataModelFieldBase],
        decorators: list[str] | None = None,
        base_classes: list[Reference] | None = None,
        custom_base_class: str | list[str] | None = None,
        custom_template_dir: Path | None = None,
        extra_template_data: defaultdict[str, dict[str, Any]] | None = None,
        methods: list[str] | None = None,
        path: Path | None = None,
        description: str | None = None,
        default: Any = UNDEFINED,
        nullable: bool = False,
        keyword_only: bool = False,
        frozen: bool = False,
        treat_dot_as_module: bool | None = None,
        dataclass_arguments: DataclassArguments | None = None,
    ) -> None:
        """Initialize a data model with fields, base classes, and configuration.

        A model built inside ``_build_for_target`` takes its target Python.
        """
        if (target_python_version := _MODEL_TARGET.get()) is not None:
            self.target_python_version = target_python_version
        self.keyword_only = keyword_only
        self.frozen = frozen
        if not self.TEMPLATE_FILE_PATH:
            msg = "TEMPLATE_FILE_PATH is undefined"
            raise Exception(msg)  # noqa: TRY002

        self._custom_template_dir: Path | None = custom_template_dir
        self._additional_imports: list[Import] = []
        self.custom_base_class = custom_base_class
        if base_classes:
            self.base_classes: list[BaseClassDataType] = [BaseClassDataType(reference=b) for b in base_classes]
        else:
            self.set_base_class()
        self._schema_base_count: int = len(base_classes) if base_classes else 0

        self.file_path: Path | None = path
        self.reference: Reference = reference

        self.reference.source = self
        bump_model(self)

        # Keep raw Python fragments owned by the generator separate from
        # user-supplied template data.  Custom templates continue to receive
        # ``extra_template_data`` unchanged; built-in templates receive this
        # private mapping in ``_builtin_template_data`` below.
        self._internal_template_data: dict[str, Any] = {}
        self.extra_template_data: dict[str, Any]
        if extra_template_data is not None:
            # The supplied defaultdict will either create a new entry,
            # or already contain a predefined entry for this type
            path_key, name_key = template_data_keys(self.reference)
            self.extra_template_data = extra_template_data[path_key]
            self.extra_template_data.update(extra_template_data[name_key])
        else:
            self.extra_template_data = defaultdict(dict)

        self.fields = self._validate_fields(fields) if fields else []

        for base_class in self.base_classes:
            if base_class.reference:
                add_child(base_class.reference, self)

        if extra_template_data is not None:
            all_model_extra_template_data = extra_template_data.get(ALL_MODEL)
            if all_model_extra_template_data:
                _copy_all_model_data(all_model_extra_template_data, self.extra_template_data)
        self.dataclass_arguments: DataclassArguments = self._with_template_value(
            "dataclass_arguments", dataclass_arguments if dataclass_arguments is not None else {}
        )
        self.decorators: list[str] = self._with_template_value("decorators", decorators or [])
        self.methods: list[str] = self._with_template_value("methods", methods or [])
        self.description: str | None = self._with_template_value("description", description)
        for field in self.fields:
            field.parent = self
            field.invalidate_semantic_caches(invalidate_parent=False)

        self._additional_imports.extend(self._default_imports())
        self.default: Any = default
        self._nullable: bool = nullable
        self._treat_dot_as_module: bool | None = treat_dot_as_module

    def _default_imports(self) -> tuple[Import, ...]:
        """Return the imports every model of the class takes (``DEFAULT_IMPORTS``)."""
        return self.DEFAULT_IMPORTS

    def _with_template_value(self, key: str, value: Any) -> Any:
        """Return the value the options give the model with the one of the template data over it.

        The ``dataclass_arguments`` merge key by key, the ``description``, ``decorators`` and ``methods`` replace.
        """
        if (template_value := self.extra_template_data.get(key)) is None:
            return value
        match key:
            case "dataclass_arguments" if isinstance(template_value, dict):
                return {**value, **template_value}
            case "description" if isinstance(template_value, str):
                return template_value
            case "decorators" | "methods" if isinstance(template_value, list) and all(
                isinstance(item, str) for item in template_value
            ):
                return list(template_value)
        raise Error(_TEMPLATE_DATA_MODEL_VALUE_ERRORS[key])

    def _validate_fields(self, fields: list[DataModelFieldBase]) -> list[DataModelFieldBase]:
        names: set[str] = set()
        unique_fields: list[DataModelFieldBase] = []
        for field in fields:
            if field.name:
                if field.name in names:
                    warn(f"Field name `{field.name}` is duplicated on {self.name}", stacklevel=2)
                    continue
                names.add(field.name)
            unique_fields.append(field)
        return unique_fields

    def iter_all_fields(self, visited: set[ModelKey] | None = None) -> Iterator[DataModelFieldBase]:
        """Yield all fields including those from base classes (parent fields first), each model once by model key.

        The models of ``visited`` are left out, with the bases reached only through them; every model yielded from is
        added to it.
        """
        for model in _walk_bases_first((self,), set() if visited is None else visited):
            yield from model.fields

    def get_dedup_key(self, class_name: str | None = None, *, use_default: bool = True) -> tuple[Any, ...]:
        """Generate hashable key for model deduplication.

        The parse's memo keeps the key per (class_name, use_default) combination, since the key computation involves
        expensive render() and imports calls.
        """
        render_class_name = self._dedup_key_class_name(class_name, use_default=use_default)
        return memoized(
            MemoTable.DEDUP_KEYS,
            model_key_of(self.reference),
            self,
            (class_name, use_default),
            lambda: self._fresh_dedup_key(render_class_name),
        )

    @staticmethod
    def _dedup_key_class_name(class_name: str | None, *, use_default: bool) -> str | None:
        """Return the class name a dedup key renders the model under: ``M`` stands in for its own one by default."""
        return class_name if class_name is not None or not use_default else "M"

    def _fresh_dedup_key(self, class_name: str | None) -> tuple[Any, ...]:
        """Write what rendering the dedup key decides (``_prepare_dedup_key``), then render it under a class name."""
        self._prepare_dedup_key()
        return self._render_dedup_key(class_name)

    def _prepare_dedup_key(self) -> None:
        """Write what rendering the dedup key decides, so rendering it writes nothing.

        A root model decides its sequence interface, and every field whose hint renders its own type writes the None
        that rendering the key wrote at L3 (``legacy-l3-import-nullability``): a type keeps the None of the nullable
        model it names when duplicate deletion then points it at a model without one.
        """
        if self.IS_ROOT_MODEL:
            self.finalize_sequence_interface()
        for field in self.fields:
            field._write_own_pre_render_nullability()  # noqa: SLF001

    def _write_pre_render_nullability(self) -> None:
        """Write the nullability that collecting the model's imports wrote at L3 (``legacy-l3-import-nullability``).

        Type overrides copy it as the type's own and constructor ordering reads it before render preparation writes
        rendered nullability; the row goes when ordering reads the plans of render preparation (RP14).
        """
        for field in self.fields:
            if (data_type := field._import_state_data_type()) is not None:  # noqa: SLF001
                _field_imports.write_pre_render_nullability(field, data_type)

    def _render_dedup_key(self, class_name: str | None) -> tuple[Any, ...]:
        """Render the hashable deduplication key for a class name without caching it.

        The key ends with the values as written of the enum or the Literals the model holds only some values of
        (``GenerationStore.record_values_as_written``), so models stay apart as their schemas were written. A root
        model decides its sequence interface first (``_prepare_dedup_key``).
        """
        key = tuple(to_hashable(v) for v in (self.render(class_name=class_name), self.imports))
        if written := self._written_values_by_position():
            key = (*key, to_hashable(written))
        if (rules := self._unwritable_runtime_rules) is not None:
            key = (*key, ("schema-runtime-validation", rules._written_form()))  # noqa: SLF001
        return (*key, ("target-null", target_null)) if (target_null := self._target_null_positions()) else key

    def _target_null_positions(self) -> tuple[int, ...]:
        """Return the positions of the types whose None is the one the schema they reference admits.

        Only ``--omit-redundant-reference-null`` marks them (``GenerationStore.mark_target_null``); it drops such a
        None later, so models whose types render alike today stay apart when their None comes from different places.
        """
        return tuple(
            position for position, data_type in enumerate(self._field_type_nodes()) if data_type.has_target_null
        )

    def _written_values_by_position(self) -> tuple[tuple[int, tuple[Any, ...]], ...]:
        """Return the values as written that the model and the types of its fields keep, by their position."""
        holders = chain((self,), self._field_type_nodes())
        return tuple(
            (position, values)
            for position, holder in enumerate(holders)
            if (values := holder.__dict__.get(VALUES_AS_WRITTEN_KEY)) is not None
        )

    def _builds_patterns_with_python_engine(self) -> bool:  # noqa: PLR6301
        """Return whether the config the model applies selects ``python-re``: a model with no config does not."""
        return False

    def patterns_matched_with_python_re(self) -> Iterator[tuple[str, DataModelFieldBase | None, DataType | None]]:
        """Yield each pattern that validating the model matches with Python's ``re``, with its field and type.

        Python's ``re`` backtracks, so a payload can make one match take exponential time; ``--untrusted-input``
        refuses such output. Here the patterns the fields compile with ``re.compile`` (``_compiled_patterns``); a model
        with a config also yields the patterns that config builds where it selects ``python-re``, and one with schema
        validators the patterns their adapters build with ``python-re``. The field is None for a pattern
        of the model itself, and the type None for one no type holds.
        """
        for field in self.fields:
            for pattern, data_type in _compiled_patterns(field):
                yield pattern, field, data_type

    def _pydantic_constructs(self) -> Iterator[tuple[PydanticConstruct, str | None]]:
        """Yield the Pydantic constructs that the model's rendering writes, each with the field that writes it.

        The field is None for a construct of the model itself, and for the fields of a root model or an alias.
        """
        if self._PYDANTIC_FORM is not None:
            yield self._PYDANTIC_FORM, None
        names_fields = not self.IS_ROOT_MODEL and not self.IS_ALIAS
        for field in self.fields:
            for construct in field._pydantic_constructs():  # noqa: SLF001
                yield construct, field.name if names_fields else None

    def create_reuse_model(self, base_ref: Reference) -> Self:
        """Create inherited model with empty fields pointing to base reference."""
        reuse_model = self._derive(
            reference=Reference(name=self.name, path=self.reference.path + _REUSE_PATH_SUFFIX),
            fields=[],
            base_classes=[base_ref],
            description=self.description,
        )
        reuse_model.reused_reference = self.reference
        return reuse_model

    def _derive(
        self,
        *,
        reference: Reference,
        fields: list[DataModelFieldBase],
        base_classes: list[Reference] | None = None,
        description: str | None = None,
    ) -> Self:
        """Build a model of this class from ``reference``, ``fields`` and the rest, carrying over this model's options.

        The options are those ``_derived_options`` returns, and the model takes this model's target Python; a model
        built from another one goes through here.
        """
        return _build_for_target(
            self.target_python_version,
            self.__class__,
            reference=reference,
            fields=fields,
            base_classes=base_classes,
            description=description,
            **self._derived_options(),
        )

    def _derived_options(self) -> dict[str, Any]:
        """Return the constructor options a model built from this one carries over."""
        return {
            "custom_template_dir": self._custom_template_dir,
            "custom_base_class": self.custom_base_class,
            "keyword_only": self.keyword_only,
            "treat_dot_as_module": self._treat_dot_as_module,
        }

    def _set_deprecated_decorator(self) -> None:
        """Add a class-level deprecated decorator when schema metadata requires it.

        Every target imports the decorator from its backport.
        """
        if not self.extra_template_data.get("deprecated"):
            return
        from datamodel_code_generator._python_decorator import is_named_python_decorator  # noqa: PLC0415

        if not any(is_named_python_decorator(decorator, "deprecated") for decorator in self.decorators):
            message = f"{self.class_name} is deprecated."
            self.decorators = [*self.decorators, f"@deprecated({stable_repr(message)})"]
        self._additional_imports.append(Import.from_full_path(backport_path("python.deprecated_decorator")))

    def replace_children_in_models(self, models: list[DataModel], new_ref: Reference) -> None:
        """Replace reference children if their parent model is in models list."""
        for child in data_type_children(self.reference):
            field = nearest_field(child)
            if isinstance(owner_model := chain_root(child), DataModel):
                if owner_model not in models:
                    continue
                owner_models = (owner_model,)
            else:
                owner_models = base_owners(child, models)
            if not owner_models:
                continue
            child.replace_reference(new_ref)
            if field is not None:
                field.invalidate_semantic_caches(invalidate_parent=False)
            for owner_model in owner_models:
                owner_model.invalidate_render_caches()

    def _configured_base_classes(self) -> list[str]:
        """Return the base classes the model takes without generated bases: the configured ones, else ``BASE_CLASS``."""
        if (custom_base_class := self.custom_base_class) is None:
            return [self.BASE_CLASS] if self.BASE_CLASS else []
        return custom_base_class if isinstance(custom_base_class, list) else [custom_base_class]

    def set_base_class(self) -> None:
        """Set up the base class(es) for this model."""
        if not (base_class_list := self._configured_base_classes()):
            self.base_classes = []
            self.invalidate_render_caches()
            return

        result = []
        for base_class in base_class_list:
            base_class_import = Import.from_full_path(base_class)
            self._additional_imports.append(base_class_import)
            result.append(BaseClassDataType.from_import(base_class_import))
        self.base_classes = result
        self.invalidate_render_caches()

    @cached_property
    @override
    def template_file_path(self) -> Path:
        """Get the path to the template file, checking custom directory first."""
        template_file_path = Path(self.TEMPLATE_FILE_PATH)
        return self._custom_template_path(template_file_path) or template_file_path

    def _custom_template_path(self, template_path: Path | str) -> Path | None:
        """Return the template at ``template_path`` in the custom template directory, if it is there.

        The path counts as a dependency of the generation whether it is there or not.
        """
        if (custom_template_dir := self._custom_template_dir) is None:
            return None
        custom_template_file_path = custom_template_dir / template_path
        _remember_custom_template_dependency(custom_template_dir, custom_template_file_path)
        return custom_template_file_path if cached_path_exists(custom_template_file_path) else None

    @cached_property
    def _uses_custom_root_template(self) -> bool:
        """Return whether this model's root template, rather than an include, is custom."""
        template_file_path = self.template_file_path
        canonical_template_path = Path(self.TEMPLATE_FILE_PATH)
        if template_file_path.is_absolute():
            return True
        return self._custom_template_dir is not None and cached_path_exists(
            self._custom_template_dir / canonical_template_path
        )

    @override
    def _render(self, *args: Any, **kwargs: Any) -> str:
        """Render the template, writing the bare names that the module imports under aliases through the aliases.

        The aliases are those of the builtins a submodule hides and of the imports a field name hides, which the module
        binds only under the alias, so every model of the module writes them.
        """
        rendered = self._render_template(*args, **kwargs) + self._typename_property()
        if self.class_alias is not None:
            rendered += f"\n\n\n{self.class_alias} = {self.class_name}"
        field_loads = {} if self._field_name_bindings is None else self._field_name_bindings.loads
        if not (bindings := {**field_loads, **(self._builtin_name_bindings or {})}):
            return rendered
        return _bind_bare_loads(rendered, bindings, field_loads)

    def _typename_property(self) -> str:
        """Return the ``__typename`` property of a GraphQL object type, which returns its ``__typename`` field.

        graphql-core resolves the object type of a union or interface value from its name-mangled
        ``_<Class>__typename`` attribute. A custom template writes the class body itself.
        """
        if not (
            self._HOLDS_PROPERTIES
            and self._internal_template_data.get(TYPENAME_PROPERTY_KEY)
            and not self._uses_custom_root_template
        ):
            return ""
        field = next(field for field in self.fields if field.alias == "__typename")
        return f"\n\n    @property\n    def __typename(self) -> {field.type_hint}:\n        return self.{field.name}"

    def _render_template(self, *args: Any, **kwargs: Any) -> str:
        """Render project-owned built-ins without loading Jinja."""
        if not args and (renderer := _builtin_renderer(type(self), self.TEMPLATE_FILE_PATH, self._custom_template_dir)):
            return renderer(**kwargs)
        return super()._render(*args, **kwargs)

    @cached_property
    @override
    def template(self) -> Template:
        """Get the Jinja2 template with custom directory support for includes."""
        resolved_path = self.template_file_path
        template_adapter = self.CUSTOM_TEMPLATE_ADAPTER if self._custom_template_dir is not None else None
        if self._uses_custom_root_template:
            return _get_template_with_absolute_path(
                absolute_form(resolved_path),
                Path(self.TEMPLATE_FILE_PATH).parent,
                template_adapter,
                self._custom_template_dir,
            )
        return _get_template_with_custom_dir(Path(self.TEMPLATE_FILE_PATH), self._custom_template_dir, template_adapter)

    @property
    def imports(self) -> tuple[Import, ...]:
        """Get all imports required by this model and its fields: the fields' kept imports, then the model's own."""
        return chain_as_tuple(
            (i for f in _class_body_fields(self) for i in field_imports(f)),
            self._additional_imports,
        )

    def _unrendered_imports(self) -> tuple[Import, ...]:  # ruff: ignore[unused-self]
        """Return the part of ``imports`` that the class statement does not render.

        The module binds their names, so names and reuse decisions read them, but its import block leaves them out.
        """
        return ()

    def _field_assignment_facts(self, field: DataModelFieldBase) -> AssignmentFacts:
        """Return what the class body writes for the field and what the field is in the model's constructor.

        Constructor ordering, keyword-only fixes, the hidden-type checks and the signature warning read the field
        through this, classified once by the model's row, or by its own hooks (rule ``hook``).
        """
        cls = type(self)
        owner = next(base for base in cls.__mro__ if "_ASSIGNMENT_ROW" in vars(base))
        if (
            (row := getattr(owner, "_ASSIGNMENT_ROW")) is not None  # noqa: B009
            and type(field)._get_constructor_default_info is DataModelFieldBase._get_constructor_default_info  # noqa: SLF001
            and all(getattr(cls, name) is getattr(owner, name) for name in _ASSIGNMENT_HOOK_NAMES)
        ):
            return _classify_field_assignment(field, row)
        assigned = cls.FIELD_ASSIGNMENT_CHECKER(field)
        has_default, has_value = cls.FIELD_DEFAULT_CLASSIFIER(field)
        return AssignmentFacts(
            assigned=assigned,
            construction_assigned=(cls.FIELD_CONSTRUCTION_ORDER_KEY or cls.FIELD_ASSIGNMENT_CHECKER)(field),
            binds_class_attribute=bool(field.field) or assigned,
            constructor_default="value" if has_value else "factory" if has_default else "none",
            participates_in_constructor=cls.FIELD_PARTICIPATES_IN_CONSTRUCTOR(field),
            rule="hook",
            place_assigned=assigned,
        )

    def field_binds_class_attribute(self, field: DataModelFieldBase) -> bool:
        """Return whether the class body assigns a field call or a default to the field's name."""
        return self._field_assignment_facts(field).binds_class_attribute

    def field_name_hides_types(self, field: DataModelFieldBase) -> bool:  # noqa: PLR6301, ARG002
        """Return whether the field's name hides a type of that name from annotations that are not strings."""
        return True

    def unbind_fields(self, names: Collection[str | None]) -> bool:  # noqa: PLR6301, ARG002
        """Keep the finished class from binding the fields of these names, which hide types its annotations name.

        The result tells whether a field changed. The neutral model policy leaves the fields bound.
        """
        return False

    def resolves_hidden_types_from_strings(self) -> bool:  # noqa: PLR6301
        """Return whether a type hidden by a field of the class needs string annotations on native deferred targets."""
        return True

    @property
    def _evaluates_root_type(self) -> bool:
        """Whether a base of the class names its root type, which the class statement then evaluates."""
        return False

    def fields_evaluated_at_definition(self) -> Sequence[DataModelFieldBase]:  # noqa: PLR6301
        """Return the fields whose types the statement that defines the model evaluates as it runs.

        Deferred annotations do not defer these types, so a model the module defines at or after this one is quoted
        in them. The neutral model annotates its fields, which deferred annotations leave unevaluated.
        """
        return ()

    def class_attribute_hides_named_type(  # noqa: PLR6301
        self,
        field: DataModelFieldBase,  # noqa: ARG002
        *,
        assigned: bool,
        resolved_late: bool,  # noqa: ARG002
        as_string: bool,  # noqa: ARG002
    ) -> bool:
        """Return whether a class attribute named like the field hides the type that its annotation names.

        ``assigned`` tells that the finished class body assigns a value to the field's name, ``resolved_late``
        that the annotation is resolved once the class exists instead of right after that assignment, and
        ``as_string`` that the library resolves it from a string.
        """
        return assigned

    def annotation_namespaces(self) -> dict[str, list[DataModel]]:
        """Return, by field name, the generated bases whose namespace evaluates the annotation of a class body field.

        Where the library evaluates a string annotation in the namespace of each base declaring the field too
        (``EVALUATES_ANNOTATIONS_IN_BASES``, Pydantic dataclasses): the module of the base and its class body, failing
        the class on any error but ``NameError``. The other libraries do not.
        """
        if not (self.EVALUATES_ANNOTATIONS_IN_BASES and self.base_classes):
            return {}
        walk = _base_walk((self,))
        bases: list[DataModel] = [
            base
            for key in walk.graph.preorder(walk.starts[0], EdgeKind.BASE)
            if (base := walk.node_of[key]) is not self and base.EVALUATES_ANNOTATIONS_IN_BASES
        ]
        declared = {base: {field.name for field in _class_body_fields(base)} for base in bases}
        return {
            field.name: declaring
            for field in _class_body_fields(self)
            if field.name is not None and (declaring := [base for base in bases if field.name in declared[base]])
        }

    def inherited_namespace_bindings(self) -> dict[str, Literal["none", "object"]]:
        """Return the inherited names that the library binds on the class before it evaluates its own annotations.

        By the name of each inherited field whose value the namespace of the class then holds beside its class body:
        ``none`` for ``None``, ``object`` for any other value. These are the defaults the library sets on the class
        (``_inherited_default_bindings``), the inherited names it binds where a base's attribute is a field declaration
        and the slots the class holds for the fields of its bases (``_inherited_attribute_bindings``). A library with
        none of them binds none.
        """
        return _merged_bindings(self._inherited_default_bindings(), self._inherited_attribute_bindings())

    def _inherited_default_bindings(self) -> dict[str, Literal["none", "object"]]:
        """Return the inherited defaults that the library sets on the class before it evaluates its own annotations.

        Where the library sets the defaults of the fields it collects on the class (``_SETS_INHERITED_DEFAULTS``), those
        are the fields of the class with its bases (``get_effective_fields``) that its body does not declare and that
        its constructor takes with a value. The other libraries set none.
        """
        if not (self._SETS_INHERITED_DEFAULTS and self.base_classes):
            return {}
        body = {field.name for field in _class_body_fields(self)}
        return {
            name: "none" if field.default is None else "object"
            for field in get_effective_fields(self)
            if (name := field.name) is not None
            and name not in body
            and (facts := self._field_assignment_facts(field)).constructor_default == "value"
            and facts.participates_in_constructor
        }

    def collected_annotation_owners(self) -> dict[str, DataModel]:
        """Return the base declaring each inherited field whose annotation the library evaluates in this class.

        By the name of the field: where the library evaluates the annotation of every field it collects while it
        builds the class, in the namespace of the class (``_EVALUATES_COLLECTED_ANNOTATIONS``), the base whose class
        body writes the annotation of each inherited field, as the stdlib collects them (``_effective_field_owners``).
        The other libraries evaluate none.
        """
        if not (self._EVALUATES_COLLECTED_ANNOTATIONS and self.base_classes):
            return {}
        return {
            name: owner
            for name, (owner, _) in _effective_field_owners(self, linearize_data_models([self])[1:]).items()
            if owner is not self
        }

    def _class_attribute_kinds(self) -> dict[str, _ClassAttributeKind]:
        """Return what the class holds, once the library has built it, under the name of each field its body binds.

        ``field`` for an assignment the library keeps as the attribute, one from which the constructor takes no value
        default (Pydantic leaves its ``FieldInfo``), ``none`` for ``None`` and ``object`` for any other value. A field
        that stays an attribute of the class without an assignment (``class_attribute_hides_named_type``: the
        ``member_descriptor`` of a dataclass with slots) is an ``object`` too.

        The field facts give the assignments the builtin template writes. A custom root template writes the class body
        itself (``_uses_custom_root_template``), so its rendered body gives them (``_class_body_assignments``).
        """
        body = _class_body_fields(self)
        kinds: dict[str, _ClassAttributeKind] = (
            _class_body_assignments(self.render(), self.class_name)
            if self._uses_custom_root_template
            else {
                name: "field" if facts.constructor_default != "value" else "none" if field.default is None else "object"
                for field in body
                if (name := field.name) and (facts := self._field_assignment_facts(field)).binds_class_attribute
            }
        )
        kinds.update(
            (name, "object")
            for field in body
            if (name := field.name)
            and self.class_attribute_hides_named_type(field, assigned=False, resolved_late=True, as_string=False)
        )
        return kinds

    def class_namespace_bindings(self) -> dict[str, Literal["none", "object"]]:
        """Return what the namespace of the class holds where the library evaluates a subclass's annotations in it.

        By the name of each field its body binds, what the class holds once the library has built it
        (``_class_attribute_kinds``, a field's declaration kept as the attribute being an ``object``), beside the
        inherited names the library binds on it (``_inherited_attribute_bindings``): ``none`` for ``None``, ``object``
        for any other value.
        """
        return {
            **self._inherited_attribute_bindings(),
            **{name: "none" if kind == "none" else "object" for name, kind in self._class_attribute_kinds().items()},
        }

    def _inherited_attribute_regimes(self) -> tuple[_InheritedRegime, ...]:
        """Return the regimes of ``_INHERITED_ATTRIBUTE_REGIMES`` that the releases the target admits follow: all."""
        return self._INHERITED_ATTRIBUTE_REGIMES

    def _inherited_attribute_bindings(self) -> dict[str, Literal["none", "object"]]:
        """Return what the library binds on the class under the names it inherits, as the namespace of a base.

        By the name of each field the class body does not declare that the class holds once the library has built it
        (``none`` for ``None``, ``object`` for any other value) in a regime the target admits
        (``_inherited_attribute_regimes``), a declaration kept as the attribute being an ``object``, and each slot the
        class holds for a field of its bases (``_inherited_slot_bindings``). The detection of a quoted alias that a
        class reads (``write_aliases_read_by_class_namespaces_after_their_classes``) reads these as the namespace of a
        base.
        """
        return _merged_bindings(
            *(
                {
                    name: "object" if kind == "field" else kind
                    for name, kind in self._inherited_attributes(regime, {}).items()
                }
                for regime in self._inherited_attribute_regimes()
            ),
            self._inherited_slot_bindings(),
        )

    def _holds_slots(self) -> bool:
        """Return whether the class is a dataclass with slots (``slots`` among its dataclass arguments)."""
        return self.USES_DATACLASS_ARGUMENTS and bool(self.dataclass_arguments.get("slots"))

    def _inherited_slot_bindings(self) -> dict[str, Literal["object"]]:
        """Return the inherited names that the class binds to a slot of its own, on every release of the library.

        A dataclass with slots (``_holds_slots``) writes a slot for every field it collects, those of its bases too,
        but from Python 3.11 none for a name that a class of its method resolution order already holds a slot of
        (``python.dataclass_slots_skip_base_slots``). A base with slots holds a slot of every field it collects, as
        the farthest base with slots that collects the field writes one. A slot stays an attribute of the class once
        it exists (``class_attribute_hides_named_type``). By the name of each field the class body does not declare.
        """
        if not (self.base_classes and self._holds_slots()):
            return {}

        def slots_of(base: DataModel) -> Iterable[str]:
            if not base._holds_slots():
                return ()
            owners = _effective_field_owners(base, linearize_data_models([base])[1:])
            return (name for name, (_, field) in owners.items() if not field.is_class_var)

        ancestors = linearize_data_models([self])[1:]
        held = (
            {name for base in ancestors for name in slots_of(base)}
            if python_target_meets("python.dataclass_slots_skip_base_slots", self.target_python_version.version_key)
            else set()
        )
        body = {field.name for field in _class_body_fields(self)}
        return {
            name: "object"
            for name, (_, field) in _effective_field_owners(self, ancestors).items()
            if name not in body
            and name not in held
            and self.class_attribute_hides_named_type(field, assigned=False, resolved_late=True, as_string=False)
        }

    def _inherited_attributes(
        self, regime: _InheritedRegime, known: dict[int, dict[str, _ClassAttributeKind]]
    ) -> dict[str, _ClassAttributeKind]:
        """Return what the library binds on the class under the inherited names its body does not declare.

        A name whose attribute is a field declaration where Python's lookup finds it (``nearest``: the first base in the
        method resolution order whose built class holds the name, a name the library bound on that base included) takes
        the declaration in ``wraps-inherited``, and in ``sets-collected`` the default of the collected field
        (``collected``, `get_effective_fields`) where the constructor takes that with a value. ``known`` holds the bases
        already read, each before its own bases are, so an inheritance cycle ends.
        """
        if (found := known.get(id(self))) is not None:
            return found
        known[id(self)] = found = {}
        if not self.base_classes:
            return found

        def held(base: DataModel) -> Iterable[tuple[str, _ClassAttributeKind]]:
            return {**base._inherited_attributes(regime, known), **base._class_attribute_kinds()}.items()

        ancestors = linearize_data_models([self])[1:]
        nearest = _mro.resolve_members(ancestors, held, operator.itemgetter(0))
        body = {field.name for field in _class_body_fields(self)}
        for name, (_, field) in _effective_field_owners(self, ancestors).items():
            if name in body or (resolved := nearest.get(name)) is None or resolved[1][1] != "field":
                continue
            if regime == "wraps-inherited":
                found[name] = "field"
            elif (facts := self._field_assignment_facts(field)).constructor_default == "value" and (
                facts.participates_in_constructor
            ):
                found[name] = "none" if field.default is None else "object"
        return found

    def assigns_forward_reference_field(  # noqa: PLR6301
        self,
        field: DataModelFieldBase,  # noqa: ARG002
        positions: Mapping[str, int],  # noqa: ARG002
        index: int,  # noqa: ARG002
    ) -> bool:
        """Return whether ``assign_forward_reference_fields`` writes the field by assignment."""
        return False

    def assign_forward_reference_fields(self, positions: Mapping[str, int], index: int) -> bool:
        """Render fields by assignment when ``Field()`` inside ``Annotated`` is unsafe for a forward reference.

        ``positions`` maps the path of each model in the module to its order and ``index`` is this model's order.
        The neutral model policy intentionally changes nothing. Output backends whose target mishandles such a
        field override ``assigns_forward_reference_field``; the result tells whether a field changed.
        """
        changed = False
        for field in self.fields:
            if self.assigns_forward_reference_field(field, positions, index):
                field.use_annotated = False
                changed = True
        return changed

    @deprecated("DataModel.imports is computed at each read; there is no imports cache to clear.", category=None)
    def clear_imports_cache(self) -> None:
        """Do nothing: ``imports`` keeps no cache. Kept so that subclasses that call or override it still work."""

    def invalidate_render_caches(self) -> None:
        """Clear the render-derived model identity after its fields changed, and move its ``deep`` revision."""
        forget_model_memos(self, MemoTable.DEDUP_KEYS, MemoTable.NESTED_MODEL_REQUIRED_FIELDS_BEFORE_NULLABILITY)
        bump_deep(self)

    def refresh_field_config(self) -> None:
        """Update config derived from field types once the parser has finished replacing them."""

    @classmethod
    def finalize_type_alias_users(cls, models: list[DataModel]) -> None:
        """Update config that depends on the type aliases models reach, once every alias body is final."""

    @property
    def reference_classes(self) -> frozenset[str]:
        """Get all referenced class paths used by this model."""
        return frozenset(
            {r.reference.path for r in self.base_classes if r.reference}
            | {t for f in self.fields for t in f.unresolved_types}
        )

    @property
    def name(self) -> str:
        """Get the full name of this model."""
        return self.reference.name

    @property
    def duplicate_name(self) -> str:
        """Get the duplicate name for this model if it exists."""
        return self.reference.duplicate_name or ""

    @property
    def base_class(self) -> str:
        """Get the comma-separated string of base class names."""
        return ", ".join(b.type_hint for b in self.base_classes)

    @staticmethod
    def _get_class_name(name: str) -> str:
        return name.rsplit(".", 1)[-1]

    @property
    def class_name(self) -> str:
        """Get the class name without module path."""
        return self._get_class_name(self.name)

    @class_name.setter
    def class_name(self, class_name: str) -> None:
        if "." in self.reference.name:
            self.reference.name = f"{self.reference.name.rsplit('.', 1)[0]}.{class_name}"
        else:
            self.reference.name = class_name
        self.invalidate_render_caches()

    @property
    def duplicate_class_name(self) -> str:
        """Get the duplicate class name without module path."""
        return _numbered_class(self.duplicate_name)

    @property
    def module_path(self) -> list[str]:
        """Get the module path components for this model."""
        return get_module_path(self.name, self.file_path, treat_dot_as_module=self._treat_dot_as_module)

    @property
    def module_name(self) -> str:
        """Get the full module name for this model."""
        return get_module_name(self.name, self.file_path, treat_dot_as_module=self._treat_dot_as_module)

    def _field_type_nodes(self) -> Iterator[DataType]:
        """Iterate over the data types of the model's fields, field by field, each type's tree in order."""
        for field in self.fields:
            yield from field.data_type.all_data_types

    @property
    def all_data_types(self) -> Iterator[DataType]:
        """Iterate over all data types used in this model."""
        yield from self._field_type_nodes()
        yield from self.base_classes

    @property
    def is_alias(self) -> bool:
        """Whether is a type alias (i.e. not an instance of BaseModel/RootModel)."""
        return self.IS_ALIAS

    @property
    def effective_fields(self) -> tuple[DataModelFieldBase, ...]:
        """The named fields of an instance after C3 inheritance and overrides (``get_effective_fields``)."""
        return get_effective_fields(self)

    @property
    def holds_null(self) -> bool:
        """Whether the class holds null as a value of its own: a root model or type alias whose type admits None.

        A type that names it restates no None under ``--omit-redundant-reference-null``.
        """
        return (
            (self.IS_ROOT_MODEL or self.IS_ALIAS)
            and len(fields := self.fields) == 1
            and _field_imports.field_admits_none(fields[0])
        )

    @property
    def form(self) -> ModelForm:
        """How the model holds its value: as a root model, a type alias or the fields of an object.

        A root model written as an assignment (``Foo = RootModel[str]``) is a root model: its value is its instance.
        """
        return "root" if self.IS_ROOT_MODEL else "alias" if self.IS_ALIAS else "object"

    @property
    def value_base(self) -> str | None:
        """The builtin type an enum subclasses for the values of its members; a model that is no enum has none."""
        return None

    @property
    def has_length(self) -> bool:
        """Whether the instance of the model has a length (``__len__``); only a sequence interface gives it one."""
        return False

    @classmethod
    def create_base_class_model(
        cls,
        config: dict[str, Any],  # noqa: ARG003
        reference: Reference,  # noqa: ARG003
        custom_template_dir: Path | None = None,  # noqa: ARG003
        keyword_only: bool = False,  # noqa: ARG003, FBT001, FBT002
        treat_dot_as_module: bool | None = None,  # noqa: ARG003, FBT001
    ) -> DataModel | None:
        """Create a shared base class model for DRY configuration.

        Returns the base model or None if not supported. Updates reference in place.
        Each model type should override this to provide appropriate implementation.
        """
        return None

    @classmethod
    def config_left_without_generic_base_class(cls, config: dict[str, object]) -> Mapping[str, object]:
        """Return the items of the run-level ``config`` that this type's models write but its missing base class drops.

        A type that writes none of the run-level configuration leaves out nothing; a type that reads it per model
        overrides this with its own config builder.
        """
        del config
        return {}

    @classmethod
    def render_module_code(cls, models: list[DataModel]) -> str:  # noqa: ARG003
        """Render shared code that should be emitted once per generated module."""
        return ""

    @classmethod
    def get_module_code_insertion_index(cls, models: list[DataModel]) -> int:  # noqa: ARG003
        """Return the number of models emitted before shared module code."""
        return 0

    def finalize_sequence_interface(self) -> None:
        """Finalize sequence helper metadata after parser type transformations."""

    def _name_final_classes(self, *, binds_named_classes: bool = False) -> None:
        """Render the backend settings that name the classes of additional properties once class names are final.

        ``binds_named_classes`` tells that every class they name is bound when the class statement runs.
        """

    def _setting_data_types(self) -> Iterator[DataType]:  # ruff: ignore[unused-self]
        """Yield the data types that the backend settings of the class write; the neutral model has none."""
        yield from ()

    def _setting_data_types_read_at_definition(self) -> Iterator[DataType]:  # ruff: ignore[unused-self]
        """Yield the data types of the backend settings the class statement evaluates; the neutral model has none."""
        yield from ()

    @property
    def additional_properties_type(self) -> DataType | None:
        """The type of the additional properties that the backend settings of the class write, or None.

        TypedDict writes it as ``extra_items``; the neutral model writes none.
        """
        return None

    def _write_additional_properties_type(
        self, data_type: DataType, *, reference_classes: set[str] | None = None
    ) -> None:
        """Write ``data_type`` as the type of the additional properties, with its imports, as the settings render it.

        The classes it names are ``reference_classes``, or stay those recorded for the additional properties.
        ``GenerationStore`` runs it (``replace_additional_properties_type``).
        """
        self.store_additional_properties_type(
            self.extra_template_data,
            _make_referencing_type_expression(data_type),
            set(self.additional_properties_reference_classes) if reference_classes is None else reference_classes,
            imports=tuple(data_type.all_imports),
        )
        self._name_final_classes()

    def _decide_config_items(self) -> None:
        """Decide the config items the class writes, once every fact they read is final; the neutral model has none."""

    def enable_identity_hash(self) -> None:
        """Retain the legacy identity hash for a set item without a usable native hash."""
        self._append_internal_template_data("class_body_lines", "__hash__ = object.__hash__")

    def _class_hash(self, generic_base_config: Mapping[str, Any] | None) -> SetItemHash:  # noqa: ARG002, PLR6301
        """Return how the class hashes its instances (``class_set_item_hash``), as far as its class alone tells.

        A class hashes its instances by identity here: a Pydantic class takes the identity hash as a set item; a backend
        whose classes compare by value says otherwise. ``generic_base_config`` is the configuration of the generic base
        class the output's models inherit from (--use-generic-base-class) before it is a base of theirs, if any.
        """
        return "identity"

    def _instances_never_hash(self, generic_base_config: Mapping[str, Any] | None) -> bool:
        """Return whether the instances of the class never hash, so that no set holds one (``_class_hash``)."""
        return self._class_hash(generic_base_config) == "never"

    def _compared_class_hash(
        self, *, dicts: bool = False, compares_by_value: bool = True, frozen: bool = False, own_hash: bool = False
    ) -> SetItemHash:
        """Return ``class_set_item_hash`` for the class; class code, a custom base class or templates may hash it."""
        facts = self._hash_class_facts()
        return class_set_item_hash(
            dicts=dicts,
            compares_by_value=compares_by_value,
            frozen=frozen,
            own_hash=own_hash or facts.user_class_code or facts.custom_base_class or facts.custom_template_dir,
        )

    def set_item_hash(self, *, user_imports: bool) -> SetItemHash:
        """Return how the instances of the class hash as set items once the generic base class is one of its bases.

        A class that hashes by identity keeps the builtin hash of a frozen Pydantic class, which hashes by value, where
        the backend lets set item models keep it (``set_item_models_keeping_builtin_hash``) and no user import
        (``user_imports``) may shadow the annotations it reads.
        """
        if (
            (class_hash := self._class_hash(None)) == "identity"
            and (field_value_hashes := self._FIELD_VALUE_HASHES) is not None
            and set_items_may_keep_builtin_hash(user_imports=user_imports)
            and set_item_models_keeping_builtin_hash((self,), field_value_hashes)
        ):
            return "value"
        return class_hash

    def _hash_class_facts(self) -> HashClassFacts:
        """Read the facts of the class that hashability reads; only a backend's own class keeps a builtin hash."""
        return HashClassFacts(
            custom_base_class=bool(self.custom_base_class),
            user_class_code=bool(
                self.methods
                or self.decorators
                or self.extra_template_data.get("validators")
                or self.extra_template_data.get("class_body_lines")
            ),
            custom_template_dir=(directory := self._custom_template_dir) is not None
            and overrides_builtin_templates(directory),
        )

    @property
    def _keys_take_root_type(self) -> bool:
        """Whether a dict key that names the model takes its root type instead (``dict_key_takes_root_type``)."""
        if not self._DICT_KEYS_TAKE_ROOT_TYPE:
            return False
        chain = _hash_chain((self,))[0]
        return dict_key_takes_root_type(
            chain=chain,
            generated_checks=self.has_runtime_object_validation
            or bool(self._internal_template_data.get("class_body_lines") or self.schema_runtime_validation),
            custom_root_template=chain[0].custom_template_dir and self._uses_custom_root_template,
        )

    @property
    def schema_runtime_validation(self) -> _runtime_validation.SchemaRuntimeValidation | None:
        """Return executable schema rules already prepared by this output model."""
        return self._internal_template_data.get("schema_runtime_validation")

    @property
    def _unwritable_runtime_rules(self) -> _runtime_validation.SchemaRuntimeValidation | None:
        """Return the parser's schema validator rules in the template data of a model whose class cannot write them."""
        if self.SUPPORTS_SCHEMA_RUNTIME_VALIDATION or not (
            rules := self.extra_template_data.get("schema_runtime_validation")
        ):
            return None
        from datamodel_code_generator.model.runtime_validation import (  # noqa: PLC0415
            _is_internal_schema_runtime_validation,
        )

        return rules if _is_internal_schema_runtime_validation(rules) else None

    @property
    def schema_runtime_validation_references(self) -> tuple[Reference, ...]:
        """Return the other models that runtime rules name, which the class body evaluates when it runs."""
        if not (runtime_validation := self.schema_runtime_validation):
            return ()
        return tuple(
            reference
            for rule_data_type in runtime_validation.data_types
            for data_type in rule_data_type.all_data_types
            if (reference := data_type.reference) is not None and not _reference_names_model(reference, self)
        )

    @property
    def has_runtime_object_validation(self) -> bool:
        """Keep object validators when replacing a root model with its underlying type."""
        rules = self._internal_template_data.get("schema_runtime_validation") or self.extra_template_data.get(
            "schema_runtime_validation"
        )
        return bool(
            rules
            and any(
                getattr(rules, name, None)
                for name in (
                    "pattern_properties",
                    "required_groups",
                    "conditional_required",
                    "conditional_bounds",
                    "required_group_paths",
                )
            )
        )

    @property
    def has_model_config(self) -> bool:
        """Return whether collapsing this model would discard its emitted configuration."""
        return bool(self.extra_template_data.get("config"))

    @classmethod
    def prepare_module_code(cls, models: list[DataModel]) -> None:
        """Prepare shared module metadata before imports are collected."""

    @classmethod
    def invalidate_module_code_cache(cls, models: list[DataModel]) -> None:
        """Discard parser-owned module planning state after a model rename."""

    @property
    def custom_template_dir(self) -> Path | None:
        """Return the custom template directory used by this model."""
        return self._custom_template_dir

    @property
    def schema_base_count(self) -> int:
        """Return the number of bases the schema of this model names, its ``allOf`` references, when it was parsed."""
        return self._schema_base_count

    @property
    @override
    def nullable(self) -> bool:
        """Check if this model is nullable."""
        return self._nullable

    @cached_property
    def path(self) -> str:
        """Get the full reference path for this model."""
        return self.reference.path

    def set_reference_path(self, new_path: str) -> None:
        """Set reference path and clear cached path property."""
        self.reference.path = new_path
        if "path" in self.__dict__:  # pragma: no branch
            del self.__dict__["path"]
        for field in self.fields:
            field.invalidate_semantic_caches(invalidate_parent=False)
        self.invalidate_render_caches()

    def _set_internal_template_data(self, key: str, value: Any) -> None:
        """Store project-produced template syntax for built-in renderers only."""
        self._internal_template_data[key] = value

    def _append_internal_template_data(self, key: str, value: str) -> None:
        """Append a project-produced line that a built-in template renders as code."""
        lines: list[str] = self._internal_template_data.setdefault(key, [])
        lines.append(value)

    def _pop_internal_template_data(self, key: str) -> None:
        """Forget a project-produced built-in template value."""
        self._internal_template_data.pop(key, None)

    def _builtin_template_data(self) -> dict[str, Any]:
        """Return the restricted context used by project-owned templates.

        A model whose class cannot write the parser's schema validator rules leaves them out; the parser writes such a
        model as a class that can before it renders for the output.
        """
        if self._unwritable_runtime_rules is None:
            return _safe_extra_template_data(self.extra_template_data, self._internal_template_data)
        return _safe_extra_template_data(
            {key: value for key, value in self.extra_template_data.items() if key != "schema_runtime_validation"},
            self._internal_template_data,
        )

    def _custom_template_data(self) -> dict[str, Any]:
        """Return the legacy unrestricted custom-template context."""
        if not self._internal_template_data:
            return self.extra_template_data
        return {**self.extra_template_data, **self._internal_template_data}

    def _render_with_template_data(self, *, use_custom_template: bool, **render_arguments: Any) -> str:
        """Render with the template data over the arguments the model passes, but for the values it merged itself.

        The template data replaces ``base_class`` and the merged values only. The other arguments, such as the
        ``class_name``, the ``fields`` and the ``path``, are what other models reference and the parser decided, so
        template data of the same name is refused.
        """
        template_data = self._custom_template_data() if use_custom_template else self._builtin_template_data()
        if refused := sorted(template_data.keys() & render_arguments.keys() - _TEMPLATE_DATA_OVERRIDABLE_KEYS):
            msg = f"extra template data cannot set {', '.join(refused)}, which the generator decides for the model"
            raise Error(msg + (_TEMPLATE_DATA_RENAME_HINT if "class_name" in refused else ""))
        return self._render(**{
            **render_arguments,
            **{key: value for key, value in template_data.items() if key not in _TEMPLATE_DATA_MODEL_VALUE_ERRORS},
        })

    @override
    def render(self, *, class_name: str | None = None) -> str:
        """Render the model to a string using the template."""
        use_custom_template = self._uses_custom_root_template
        rendered_class_name = class_name or self.class_name
        rendered = self._render_with_template_data(
            use_custom_template=use_custom_template,
            class_name=rendered_class_name,
            fields=self._template_fields(use_custom_template=use_custom_template),
            decorators=self.decorators,
            base_class=self.base_class,
            methods=self.methods,
            description=self._template_description(use_custom_template=use_custom_template),
            dataclass_arguments=(
                self.dataclass_arguments
                if use_custom_template or not self.USES_DATACLASS_ARGUMENTS
                else self._checked_dataclass_arguments(rendered_class_name)
            ),
            path=self.path,
        )
        if self._field_name_bindings is None or not self._field_name_bindings.expressions:
            return rendered
        return _bind_field_expressions(rendered, rendered_class_name, self._field_name_bindings.expressions)

    def set_field_name_bindings(self, bindings: FieldNameBindings) -> None:
        """Set the aliases of the names the module's field names hide, which the rendered text writes.

        The aliases an earlier call set stay: the pass that binds them before the models render and the one that
        binds the names a base hides in the rendered texts both set them. The second pass reads texts that already
        write the aliases of the first, so it can alias an alias again; the rendered template writes the original
        name, which the merged bindings map to the last alias.
        """
        if (earlier := self._field_name_bindings) is not None:
            bindings = FieldNameBindings(
                _composed_aliases(earlier.expressions, bindings.expressions),
                _composed_aliases(earlier.loads, bindings.loads),
            )
        self._field_name_bindings = bindings
        self.invalidate_render_caches()

    @property
    def _custom_template_fields(self) -> Sequence[DataModelFieldBase | _RenderedDataModelField]:
        """Return custom-template fields, allocating proxies only when escaping changes a docstring."""
        fields = _class_body_fields(self)
        if not any(
            field.use_field_description or field.use_field_description_example or field.use_inline_field_description
            for field in fields
        ):
            return fields

        rendered_fields: list[DataModelFieldBase | _RenderedDataModelField] | None = None
        for index, field in enumerate(fields):
            if (docstring := field.docstring) is None or (
                escaped_docstring := escape_docstring(docstring)
            ) == docstring:
                if rendered_fields is not None:
                    rendered_fields.append(field)
                continue

            if rendered_fields is None:
                rendered_fields = []
                rendered_fields.extend(fields[:index])
            rendered_fields.append(_RenderedDataModelField(field, escaped_docstring or ""))
        return fields if rendered_fields is None else rendered_fields

    def _template_fields(self, *, use_custom_template: bool) -> Sequence[DataModelFieldBase | _RenderedDataModelField]:
        """Return fields in the representation expected by the selected template, their plans rebuilt if changed."""
        self._refresh_field_render_plans()
        if use_custom_template:
            return self._custom_template_fields
        return self.rendered_fields

    def _refresh_field_render_plans(self) -> None:
        """Rebuild the frozen plan of each field whose contents changed since, as ``render`` may change them."""
        if (ready := RENDER_READY.get()) is None:
            return
        for field in cast("list[PlannedField]", self.fields):
            ready.refreshed(field)

    def _template_description(self, *, use_custom_template: bool) -> str | None:
        """Return a description safe for the selected template convention."""
        if use_custom_template:
            return escape_docstring(self.description)
        if not self.FORMAT_DESCRIPTION_AS_DOCSTRING:
            return self.description
        return self.rendered_description

    @property
    def use_single_line_docstring(self) -> bool:
        """Whether single-line docstring formatting is enabled for this model."""
        return bool(self.extra_template_data.get("use_single_line_docstring"))

    def _format_docstring(self, value: str | None, indent_spaces: int) -> str:
        return format_docstring(
            value,
            indent_spaces,
            use_single_line_docstring=self.use_single_line_docstring,
        )

    @property
    def rendered_description(self) -> str:
        """Return the model description as a generated docstring literal."""
        return self._format_docstring(self.description, self.DOCSTRING_INDENT)

    @property
    def rendered_fields(self) -> list[DataModelFieldBase | _RenderedDataModelField]:
        """Return fields with docstrings prepared for built-in templates."""
        if not (fields := _class_body_fields(self)):
            return []
        if "_format_docstring" not in self.__dict__ and _uses_default_attr(
            type(self), DataModel, "_format_docstring", "use_single_line_docstring"
        ):
            single_line = self.use_single_line_docstring
            indent = self.FIELD_DOCSTRING_INDENT
            return [
                _RenderedDataModelField(
                    field,
                    format_docstring(docstring, indent, use_single_line_docstring=single_line)
                    if (docstring := field.docstring)
                    else "",
                )
                for field in fields
            ]
        return [
            _RenderedDataModelField(field, self._format_docstring(field.docstring, self.FIELD_DOCSTRING_INDENT))
            for field in fields
        ]


def _redeclared_fields(model: DataModel) -> Sequence[DataModelFieldBase]:
    """Return the copies of inherited fields the class body of a model writes before its own fields.

    A Pydantic dataclass writes them (``_REDECLARED_FIELDS_KEY``) where it builds an inherited pattern with an engine
    that cannot build it.
    """
    return model._internal_template_data.get(_REDECLARED_FIELDS_KEY, ())  # noqa: SLF001


def _class_evaluates_root_type(model: DataModel) -> bool:
    """Return whether a base of a model's class names its root type (``DataModel._evaluates_root_type``)."""
    return model._evaluates_root_type  # noqa: SLF001


def _hint_body_types(field: DataModelFieldBase) -> Mapping[int, tuple[DataType, DataType]]:
    """Return each type naming a model that the hint of a field writes from a type alias body, with the field's copy.

    By the ``id`` of the type; none until the hint is decided (``GenerationStore.record_hint_body_types``).
    """
    return field.__dict__.get(_HINT_BODY_TYPES_KEY, {})


def _default_named_copies(field: DataModelFieldBase) -> Mapping[int, DataType]:
    """Return the field's copy of each type of another field's type that its default names a model or an enum by.

    By the ``id`` of the type; none until the default is built (``GenerationStore.record_default_named_types``).
    """
    return field.__dict__.get(_DEFAULT_NAMED_TYPES_KEY, {})


def _default_named_types(model: DataModel) -> Iterator[DataType]:
    """Yield the copies of types that the defaults of a model's fields name models or enums by (``_BuiltModel``)."""
    for field in model.fields:
        yield from _default_named_copies(field).values()


def _built_default(field: DataModelFieldBase) -> _BuiltModel | None:
    """Return the call that builds the dataclass of a field's object default, which the built-in renderer writes.

    Row ``legacy-defaults-build-only-the-field-model``; ``field.default`` keeps the object, as a custom template reads
    it. None until the default is built (``GenerationStore.record_built_default``) and where it builds none.
    """
    return field.__dict__.get(_BUILT_DEFAULT_KEY)


def _unbuilt_default(field: DataModelFieldBase) -> bool:
    """Return whether the runtime would build the models of a field's default without end, so it builds none of it.

    False until ``build_default_values`` withdraws the build (``GenerationStore.withdraw_default_build``).
    """
    return field.__dict__.get(_UNBUILT_DEFAULT_KEY, False)


@final
class _Untaken:
    """The type of ``_UNTAKEN``."""


_UNTAKEN: Final = _Untaken()
"""What a reading gives for a value the runtime would not take as the default, so the default is written as it is."""

_ArrayValue: TypeAlias = "list[object] | tuple[object, ...] | set[object] | frozenset[object]"
"""A value a default of an array type holds: a JSON array, or a set ``--use-unique-items-as-set`` wrote."""

_BuildRow: TypeAlias = Literal["every-depth", "legacy-defaults-build-only-the-field-model", "runtime"]
"""How a default builds the dataclasses it holds: at every depth under ``--deserialize-default-values model``, or
only where it is one object for the field's model (row ``legacy-defaults-build-only-the-field-model``); ``runtime``
for what the runtime of a model builds of a default it validates or converts (``_RuntimeBuild``)."""


@final
@record(eq=False)
class _BuiltModel(_ValueCall):
    """The call that builds a dataclass from an object of a default: ``Model(a=1)``.

    Its text names the model as ``node`` finally writes it (``_default_factory_type_name``): a node of the field's own
    type, or the field's copy of a node of another type (``GenerationStore.record_default_named_types``). Each argument
    is a field of the model with its value, written by the field's name at render, so a later rename reaches it.
    """

    node: DataType
    model: DataModel
    arguments: tuple[tuple[DataModelFieldBase, object], ...]
    row: _BuildRow

    @override
    def __repr__(self) -> str:
        """Return the call as the default writes it."""
        return call_text(
            _default_factory_type_name(self.node),
            (keyword_argument(field.name or "", represent_python_value(value)) for field, value in self.arguments),
        )

    @override
    def call_values(self) -> tuple[object, ...]:
        """Return the values of the arguments."""
        return tuple(value for _, value in self.arguments)

    @override
    def with_call_values(self, values: tuple[object, ...]) -> _BuiltModel:
        """Return the call with ``values`` as the values of its arguments, in order."""
        fields = (field for field, _ in self.arguments)
        return _BuiltModel(self.node, self.model, tuple(zip(fields, values, strict=True)), self.row)


@final
@record(eq=False)
class _MemberUse:
    """A member of an enum that a default holds below its top level: ``Color.red``, named as ``node`` writes the enum.

    ``member`` is the field of the enum that declares the member. The members of an enum are shared by every default
    that holds them, so the name a module writes the enum by stays with the node of the default that holds it.
    """

    member: DataModelFieldBase
    node: DataType

    @override
    def __repr__(self) -> str:
        """Return the member as the default writes it."""
        return f"{_default_factory_type_name(self.node)}.{self.member.name}"


def _default_parts(value: object) -> Iterator[_BuiltModel | _MemberUse]:
    """Yield each ``_BuiltModel`` and ``_MemberUse`` a default holds, at every depth."""
    pending = [value]
    while pending:
        match current := pending.pop():
            case _BuiltModel():
                yield current
                pending.extend(current.call_values())
            case _MemberUse():
                yield current
            case list() | tuple() | set() | frozenset():
                pending.extend(current)
            case dict():
                pending.extend(current.values())


@final
@record(eq=False)
class _RuntimeBuild:
    """How the runtime of a model builds the models a field's default holds when a call leaves the field out.

    It reads the default with ``data_type``; an object for a model sets the fields its keys name, by the names Pydantic
    reads in every config the generator writes (``validation-input``) or by the names the class encodes (``encoded``).
    """

    data_type: DataType
    names: Literal["validation-input", "encoded"]


def _built_sources(value: object) -> Iterator[DataModel]:
    """Yield the model of each ``_BuiltModel`` a default holds, at every depth."""
    return (part.model for part in _default_parts(value) if isinstance(part, _BuiltModel))


def _built_row(value: object) -> _BuildRow | None:
    """Return the row of a ``_BuiltModel`` a default holds at any depth, None where it holds none."""
    return next((part.row for part in _default_parts(value) if isinstance(part, _BuiltModel)), None)


def _holds_mutable_part(value: object) -> bool:
    """Return whether a default is or holds, at any depth, a list, a dict, a set or a built model (``_BuiltModel``).

    Each instance needs its own copy of such a part, so the default is written as a factory; a tuple or frozenset
    of immutable values is shared as it is.
    """
    pending = [value]
    while pending:
        match current := pending.pop():
            case list() | dict() | set() | _BuiltModel():
                return True
            case tuple() | frozenset():
                pending.extend(current)
    return False


def _untaken_item(items: Iterable[object]) -> bool:
    """Return whether a reading gave ``_UNTAKEN`` for one of the items, so the container holding them is not taken."""
    return any(item is _UNTAKEN for item in items)


def _renamed_default(value: object, copies: Mapping[int, DataType]) -> object:
    """Return a default with the node of each ``_BuiltModel`` and ``_MemberUse`` it holds as its copy, by ``id``."""
    match value:
        case _BuiltModel():
            arguments = tuple((field, _renamed_default(item, copies)) for field, item in value.arguments)
            return _BuiltModel(copies.get(id(value.node), value.node), value.model, arguments, value.row)
        case _MemberUse():
            return _MemberUse(value.member, copies.get(id(value.node), value.node))
        case list() | tuple() | set() | frozenset():
            return type(value)(_renamed_default(item, copies) for item in value)
        case dict():
            return {key: _renamed_default(item, copies) for key, item in value.items()}
    return value


class _DefaultWalker(Protocol):
    """The walk of a default along a type that a ``_DefaultReading`` reads the parts of a value with."""

    def read(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return ``value`` as ``node`` reads it in ``holder``."""

    def members_or_leaf(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return ``value`` as the members of ``node`` read it, or as ``node`` reads it where it has none."""


class _DefaultReading(Protocol):
    """How the runtime of a backend reads each step of a default where backends differ (``read_default``)."""

    def enum_value(self, node: DataType, target: DataModel, value: object) -> object:
        """Return the value an enum the node names reads."""

    def object_value(self, walk: _DefaultWalker, node: DataType, target: DataModel, value: object) -> object:
        """Return the value an object model the node names reads, its keys read by ``walk``."""

    def member_value(
        self, walk: _DefaultWalker, members: Sequence[DataType], value: object, holder: DataModel
    ) -> object:
        """Return the value the members of a union, or the item types of a container, read."""

    def places_value(
        self, walk: _DefaultWalker, places: Sequence[DataType], value: _ArrayValue, holder: DataModel
    ) -> object:
        """Return the value a tuple with a type per position reads."""

    def copied_items(self, node: DataType, value: _ArrayValue, items: list[object]) -> object:
        """Return the array ``node`` reads from ``value`` whose items, as read, are ``items``."""

    def other_kind_value(self, walk: _DefaultWalker, node: DataType, value: object, holder: DataModel) -> object:
        """Return the value an array or mapping type reads from a value of another kind."""

    def leaf_value(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return the value a type without members reads."""


class _SelectedValues(Protocol):
    """The values the selected ``--deserialize-default-values`` give the leaves and enum values of a default."""

    def leaf_value(self, node: DataType, value: object) -> object | None:
        """Return the Python value a selected descriptor's recipe gives a leaf of ``node``, None for none."""

    def enum_member(self, target: DataModel, value: object) -> DataModelFieldBase | None:
        """Return the field of the member of the enum ``target`` that the value names where ``enum`` is selected."""


class _DefaultConstruction(_DefaultReading, Protocol):
    """How the runtime of a backend builds the models the defaults of its fields hold (``_default_construction``).

    As a ``_DefaultReading`` it reads a default whole, as ``--deserialize-default-values model`` writes it; without
    that value only the released row builds (``released_value``).
    """

    def released_value(self, field: DataModelFieldBase) -> _BuiltModel | None:
        """Return the call that builds the model of a field's object default as released, None where none builds."""

    def builds_again(self, model: DataModel, read_values: Mapping[int, object]) -> bool:
        """Return whether building ``model`` builds it again through its defaults, ``read_values`` by field ``id``."""


def _hint_alias_values(field: DataModelFieldBase) -> Mapping[int, DataType]:
    """Return the values of the evaluated type aliases that the hint of a field writes in their place.

    By the ``id`` of the reference to the alias; none until the hint is decided
    (``GenerationStore.record_hint_alias_values``).
    """
    return field.__dict__.get(_HINT_ALIAS_VALUES_KEY, {})


def _hint_replaced_alias_types(field: DataModelFieldBase) -> Iterator[DataType]:
    """Yield the types of the field's own type naming the aliases whose values its hint writes in their place.

    The module keeps the names it binds them by (``_hint_alias_values``), as it did before the hint wrote the values.
    """
    if aliases := _hint_alias_values(field):
        yield from (data_type for data_type in field.data_type.all_data_types if id(data_type.reference) in aliases)


def _alias_values_written(
    data_type: DataType,
    field: DataModelFieldBase,
    named: list[DataType] | None,
    in_value: frozenset[int] = frozenset(),
) -> DataType:
    """Return ``data_type``, or the copy of it that writes the value of each alias of ``_hint_alias_values``.

    Each type naming such an alias is written as a copy of the alias's value, which writes the aliases it names the same
    way; in a value, each other type naming a model is the field's copy of it (``_hint_body_types``), which ``named``
    collects, so that it names the model as the module of the field does. ``in_value`` holds the aliases a copy is in,
    so an alias met again is named, not written. A field whose hint writes no alias value keeps ``data_type``; one that
    does names those aliases in its own type, the one its values were read from.
    """
    if not ((aliases := _hint_alias_values(field)) or in_value):
        return data_type
    own = _hint_body_types(field)
    replacements: dict[int, DataType] = {}
    for nested in data_type.all_data_types:
        if (reference := nested.reference) is None:
            continue
        if (value := aliases.get(id(reference))) is not None and id(reference) not in in_value:
            replacements[id(nested)] = _alias_values_written(value, field, named, in_value | {id(reference)})
        elif in_value:
            if named is not None:
                named.append(nested)
            if (pair := own.get(id(nested))) is not None:
                replacements[id(nested)] = pair[1]
    return _copy_data_type(data_type, register_references=False, link_parents=False, replacements=replacements)


def _hint_body_named_types(field: DataModelFieldBase) -> list[DataType]:
    """Return the types naming a model that the hint of a field writes from the bodies of type aliases.

    The field's backend decides them (``DataModelFieldBase._alias_body_named_types``) once its hint is decided.
    """
    return field._alias_body_named_types  # noqa: SLF001


def _joined_alias_end(field: DataModelFieldBase) -> DataType | None:
    """Return the end of the alias chain whose constraints a field joins, which its hint writes in place of the chain.

    The field's backend decides it (``DataModelFieldBase._joined_alias_end``); None where the hint names the alias.
    """
    return field._joined_alias_end  # ruff: ignore[private-member-access]


def _read_by_msgspec(model_type: type[DataModel]) -> bool:
    """Return whether msgspec reads the output (``_READ_BY_MSGSPEC``): it takes a plain alias as its runtime value."""
    return model_type._READ_BY_MSGSPEC  # ruff: ignore[private-member-access]


def _hint_types_beyond_fields(model: DataModel) -> Iterator[DataType]:
    """Yield the types the class body of a model writes that the types of its fields (``all_data_types``) leave out.

    Those are the types of the inherited fields it redeclares (``_redeclared_fields``), and the copies its fields keep
    of the types naming a model that their hints write from type alias bodies (``_hint_body_types``).
    """
    for field in _redeclared_fields(model):
        yield from field.data_type.all_data_types
    for field in _class_body_fields(model):
        yield from (copy for _, copy in _hint_body_types(field).values())


def _class_body_fields(model: DataModel) -> list[DataModelFieldBase]:
    """Return the fields the class body of a model writes: the inherited ones it redeclares, then its own."""
    return [*redeclared, *model.fields] if (redeclared := _redeclared_fields(model)) else model.fields


def _model_package_class(cls: type) -> bool:
    """Return whether ``cls`` is a built-in model, field or type class, one that the model package defines."""
    return cls.__module__.startswith("datamodel_code_generator.model.")


def _builtin_renderer(cls: type, template_path: str, custom_template_dir: Path | None) -> Callable[..., str] | None:
    """Return the compiled renderer of a built-in template, none where Jinja renders it.

    A class that the model package defines renders its template with the compiled renderer, whose output equals the
    Jinja output; a custom class or a custom template directory renders it with Jinja.
    """
    if custom_template_dir is not None or not _model_package_class(cls):
        return None
    from datamodel_code_generator.model._compiled_templates import get_builtin_renderer  # noqa: PLC0415

    return get_builtin_renderer(template_path)


def direct_base_models(model: DataModel, stand_ins: Mapping[int, Reference | None] | None = None) -> list[DataModel]:
    """Return the generated models ``model`` inherits from; a base a type override replaced is its stand-in model."""
    if not stand_ins:
        return _find_base_classes(model)
    references = (base.reference or stand_ins.get(id(base)) for base in model.base_classes)
    return [reference.source for reference in references if reference and isinstance(reference.source, DataModel)]


def _base_walk(
    models: Iterable[_ModelT],
    stand_ins: Mapping[int, Reference | None] | None = None,
    *,
    bases_of: Callable[[_ModelT], Iterable[_ModelT]] | None = None,
) -> ReachedModels[_ModelT]:
    """Take the snapshot of ``models`` and the generated models they inherit from, however distant, by model key.

    A base a type override replaced is its stand-in model in ``stand_ins``, at every level of the chain. ``bases_of``
    gives the bases of each model instead, where a walk follows only some of them.
    """
    if bases_of is None:
        bases_of = cast("Callable[[_ModelT], Iterable[_ModelT]]", lambda model: direct_base_models(model, stand_ins))
    return walk_graph(GraphSnapshot.BASES, EdgeKind.BASE, models, _model_key_of_model, bases_of)


def _walk_bases_first(
    models: Iterable[_ModelT],
    met: set[ModelKey] | None = None,
    *,
    bases_of: Callable[[_ModelT], Iterable[_ModelT]] | None = None,
) -> list[_ModelT]:
    """Return ``models`` and the generated models they inherit from, each once after its bases, start by start.

    The models of ``met`` are left out, with the bases reached only through them; every model returned is added to it.
    ``bases_of`` gives the bases of each model, as for `_base_walk`.
    """
    walk = _base_walk(models, bases_of=bases_of)
    met = set() if met is None else met
    return [walk.node_of[key] for start in walk.starts for key in walk.graph.postorder(start, EdgeKind.BASE, met)]


def _model_ancestor_keys(model: DataModel, stand_ins: Mapping[int, Reference | None] | None) -> frozenset[ModelKey]:
    """Collect the model keys of generated ancestors without assuming direct bases are already sorted."""
    walk = _base_walk((model,), stand_ins)
    return walk.graph.reached(walk.starts[0], (EdgeKind.BASE,))


def _hash_chain(models: Sequence[DataModel]) -> list[list[HashClassFacts]]:
    """Return the hash facts of the chain of each of ``models``: the model and the generated models it inherits from.

    The chain is in the order a walk of the reference graph over bases meets them, each model once.
    """
    walk = _base_walk(models)
    facts = {key: model._hash_class_facts() for key, model in walk.node_of.items()}  # noqa: SLF001
    return [[facts[key] for key in walk.graph.preorder(start, EdgeKind.BASE)] for start in walk.starts]


def set_item_models_keeping_builtin_hash(
    models: Sequence[DataModel], field_value_hashes: Callable[[DataModelFieldBase], bool]
) -> set[ModelKey]:
    """Return the model keys of the set item ``models`` that keep the builtin hash of their class.

    The others hash by identity (``keeps_builtin_hash``). ``field_value_hashes`` is the backend's
    ``DataModel._FIELD_VALUE_HASHES``.
    """
    return {
        model_key_of(model.reference)
        for model, chain in zip(models, _hash_chain(models), strict=True)
        if keeps_builtin_hash(
            chain=chain,
            field_values=(field_value_hashes(field) for field in get_effective_fields(model) if not field.is_class_var),
        )
    }


def _model_key_of_model(model: DataModel) -> ModelKey:
    """Return the model key of ``model``, the identity C3 merges compare."""
    return model_key_of(model.reference)


@final
class _ModelKeys:
    """The model keys of the models that one walk, map or cache meets, which it tells models apart by."""

    __slots__ = ("_met",)

    def __init__(self) -> None:
        """Start the keys of one walk, map or cache."""
        self._met: set[ModelKey] = set()

    def of(self, model: DataModel) -> ModelKey:  # noqa: PLR6301
        return model_key_of(model.reference)

    def first(self, model: DataModel) -> bool:
        """Return whether the walk meets ``model`` for the first time, and remember it as met."""
        if (key := self.of(model)) in self._met:
            return False
        self._met.add(key)
        return True


def _share_path_identity(root_model: DataModel, inner_model: DataModel) -> None:
    """Make the root model that collapse replaces and the inner model that takes its path name each other.

    Row ``legacy-replaced-root-shares-path``: models were told apart by path, so a reference to either of the two named
    both (`_reference_names_model`).
    """
    root_model.__dict__[_PATH_PARTNER_KEY] = model_key_of(inner_model.reference)
    inner_model.__dict__[_PATH_PARTNER_KEY] = model_key_of(root_model.reference)


def _path_identity_keys(model: DataModel) -> tuple[ModelKey, ...]:
    """Return the model key of ``model``, and the key of the model that shares its path (`_share_path_identity`).

    Row ``legacy-replaced-root-shares-path``: a reference to either of the two names both, so what is recorded under
    the path of one is recorded for both.
    """
    key = model_key_of(model.reference)
    return (key,) if (partner := model.__dict__.get(_PATH_PARTNER_KEY)) is None else (key, partner)


def forget_model_memos(model: DataModel, *tables: MemoTable) -> None:
    """Drop what the current parse's memo keeps for the model in ``tables``; a model still being built keeps nothing."""
    if (reference := vars(model).get("reference")) is not None:
        for table in tables:
            forget(table, model_key_of(reference), model)


def _reference_names_model(reference: Reference, model: DataModel) -> bool:
    """Return whether ``reference`` names ``model``: whether the two carry one model key.

    Row ``legacy-keyless-reference-by-path``: a reference that no model was built with (one built outside the resolver,
    such as by a parser extension) names the model at its path. Row ``legacy-replaced-root-shares-path``: a reference
    to the model that shares the path of ``model`` since collapse replaced one by the other names it too
    (`_share_path_identity`).
    """
    if names_by_path(reference):
        return reference.path == model.path
    return model_key_of(reference) in _path_identity_keys(model)


def sort_data_models_for_mro(
    models: list[DataModel], stand_ins: Mapping[int, Reference | None] | None = None
) -> list[DataModel]:
    """Match the stable descendant-before-ancestor order used for rendered bases."""
    return _mro.sort_descendants_first(
        models, _model_key_of_model, lambda model: _model_ancestor_keys(model, stand_ins)
    )


c3_merge = _mro.c3_merge


def linearize_data_models(
    models: list[DataModel], stand_ins: Mapping[int, Reference | None] | None = None
) -> list[DataModel]:
    """Return the effective C3 order for direct generated models; ``stand_ins`` give the bases overrides replaced.

    Each model is linearized after its bases, from the snapshot of the models reached through base classes, a base a
    type override replaced counted at every level, each level descendants first. An inheritance cycle, which the
    generated code cannot define, keeps the walk that cuts the cycle where it meets a model again, each level sorted
    by the ancestors of its own models (`_mro.linearize`, row ``first-head``).
    """
    if len(models) == 1 and not models[0].base_classes:
        return models.copy()
    walk = _base_walk(models, stand_ins)
    graph = walk.graph
    if graph.acyclic_order((EdgeKind.BASE,)) is None:
        return _mro.linearize(
            sort_data_models_for_mro(models, stand_ins),
            _model_key_of_model,
            lambda model: sort_data_models_for_mro(direct_base_models(model, stand_ins), stand_ins),
        )
    node_of = walk.node_of

    def descendants_first(heads: list[DataModel]) -> list[DataModel]:
        return _mro.sort_descendants_first(
            heads, _model_key_of_model, lambda model: graph.reached(model_key_of(model.reference), (EdgeKind.BASE,))
        )

    order = _mro.linearize(
        descendants_first(list(models)),
        _model_key_of_model,
        lambda model: descendants_first([
            node_of[base] for base in graph.ordered_targets(model_key_of(model.reference), EdgeKind.BASE)
        ]),
    )
    return [node_of[key] for key in map(_model_key_of_model, order)]


def inherited_root_field(model: DataModel) -> DataModelFieldBase:
    """Return the field of a root model, or of the root model that the empty subclass reuse made of it inherits."""
    while not model.fields:
        model = _find_base_classes(model)[0]
    return model.fields[0]


def _distinct_base_classes(model: DataModel) -> list[BaseClassDataType]:
    """Return the bases of ``model`` once each, at their first place: a generated model, or the import of a class."""
    bases = model.base_classes
    return list({id(b.reference) if b.reference else (b.import_, b.type_hint): b for b in bases}.values())


def python_base_classes(model: DataModel) -> list[BaseClassDataType] | None:
    """Return the bases Python creates the class of ``model`` from, where it refuses those the model lists, or None.

    Python refuses a generated base listed twice and bases whose orders C3 cannot merge (`_mro.linearize`, row
    ``python``); the bases are then listed once each, descendants first as `sort_data_models_for_mro` orders them.
    """
    if not model._PYTHON_CHECKS_BASES or (  # noqa: SLF001
        _mro.linearize([model], _model_key_of_model, _find_base_classes, rule="python") is not None
    ):
        return None
    bases = _distinct_base_classes(model)
    order = {
        model_key_of(source.reference): index
        for index, source in enumerate(sort_data_models_for_mro(_find_base_classes_of(bases)))
    }
    return sorted(bases, key=lambda base: order.get(model_key_of(base.reference), 0) if base.reference else 0)


_InheritedRegime: TypeAlias = Literal["wraps-inherited", "sets-collected"]
"""How a library release binds a name on a class that a base's field declaration attribute gives the class.

* ``wraps-inherited`` (Pydantic 2.6 to 2.11): it copies the ``FieldInfo`` into the class for every annotation of the
  method resolution order, which keeps it as the attribute (``make_pydantic_fields_compatible``).
* ``sets-collected`` (Pydantic 2.1 and later): it sets the default of the field that ``__dataclass_fields__`` collects
  on the class where that has a value (``collect_dataclass_fields``).
"""


def _merged_bindings(*bindings: Mapping[str, Literal["none", "object"]]) -> dict[str, Literal["none", "object"]]:
    """Return the names any of ``bindings`` binds: ``object`` where they bind a name to different values."""
    merged: dict[str, Literal["none", "object"]] = {}
    for binding in bindings:
        for name, kind in binding.items():
            merged[name] = kind if merged.get(name, kind) == kind else "object"
    return merged


_ClassVarRow: TypeAlias = Literal["declared", "no-place"]
"""How a class variable counts among the fields a model has with its bases.

* ``declared``: like any other declaration, so one overrides an inherited field of its name.
* ``no-place``: not at all, as msgspec leaves class variables out of a struct's fields: a field named like an inherited
  class variable comes after the inherited fields
  (`parser/_passes/constructor_order.py:fix_tag_opt_out_field_ordering`).
"""


_RootConstraintRow: TypeAlias = Literal["declared", "with-consumed"]
"""What constrains a root field: row ``declared`` the values its constraints set (``ConstraintsBase.has_constraints``:
the collapse facts, an alias or root model a target checks), row ``with-consumed`` those or the keywords its type or a
direct member of it writes itself (collapsing a root model, site models of constrained references)."""


def _has_root_field_constraints(root_field: DataModelFieldBase, *, row: _RootConstraintRow = "with-consumed") -> bool:
    """Return whether a root field has constraints as Field() arguments or, in row ``with-consumed``, in its type."""
    if isinstance(constraints := root_field.constraints, ConstraintsBase) and constraints.has_constraints:
        return True
    return row == "with-consumed" and any(
        data_type._consumed_constraints  # noqa: SLF001
        for data_type in (root_field.data_type, *root_field.data_type.data_types)
    )


def _root_constraint_keywords(root_field: DataModelFieldBase) -> dict[str, Any]:
    """Return the constraints other than ``unique_items`` that a root field sets, by their keywords."""
    if not isinstance(constraints := root_field.constraints, ConstraintsBase):
        return {}
    return constraints.set_values(exclude={"unique_items"})


def _named_field(field: DataModelFieldBase) -> str | None:
    return field.name or None


def _named_instance_field(field: DataModelFieldBase) -> str | None:
    return None if field.is_class_var else field.name or None


def _fields_of(model: DataModel) -> list[DataModelFieldBase]:
    return model.fields


def _effective_field_owners(
    model: DataModel,
    ancestors: Sequence[DataModel],
    *,
    class_vars: _ClassVarRow = "declared",
    stand_ins: Mapping[int, Reference | None] | None = None,
) -> dict[str, tuple[DataModel, DataModelFieldBase]]:
    """Return the field each name of ``model`` resolves to with its bases, and the model that declares it.

    ``ancestors`` are the models ``model`` inherits from in its method resolution order (`linearize_data_models`),
    ``stand_ins`` the bases overrides replaced. A name keeps the place where the farthest of them declares it and
    takes the declaration the class of the model's row takes (``_BASE_FIELDS``), the model's own first; unnamed fields
    are left out. ``class_vars`` names how a class variable counts.
    """
    return _mro.collect_members(
        (model, *ancestors),
        _fields_of,
        _named_field if class_vars == "declared" else _named_instance_field,
        lambda base: direct_base_models(base, stand_ins),
        _model_key_of_model,
        rule=model._BASE_FIELDS,  # noqa: SLF001
    )


def _keyword_only_last_places(
    model: DataModel, ancestors: Sequence[DataModel], stand_ins: Mapping[int, Reference | None] | None = None
) -> tuple[str, ...]:
    """Return the names of the instance fields of ``model`` in the order msgspec gives them (``__struct_fields__``).

    ``ancestors`` are the models ``model`` inherits from in its method resolution order, ``stand_ins`` the bases
    overrides replaced. Each class takes the order of its bases, the last base first, then its own fields: a name it
    declares again keeps its place, a new one goes last, and each name is keyword-only when the class that declares it
    last is (`DataModel.has_keyword_only_definition`). The class then puts its positional fields before its
    keyword-only ones. So with ``Base(a, b=UNSET)``, ``Mid(Base, kw_only=True)`` declaring ``a`` and ``c`` gives
    ``(b, a, c)``, and ``Leaf(Mid)`` declaring ``a`` again takes ``a`` positional after the default of ``b``.
    """
    places: dict[int, dict[str, bool]] = {}
    for owner in (*reversed(ancestors), model):
        keyword_only: dict[str, bool] = {}
        for base in reversed(direct_base_models(owner, stand_ins)):
            keyword_only.update(places.get(id(base), {}))
        declared_keyword_only = owner.has_keyword_only_definition()
        keyword_only.update(
            (name, declared_keyword_only) for field in owner.fields if (name := _named_instance_field(field))
        )
        places[id(owner)] = dict(sorted(keyword_only.items(), key=operator.itemgetter(1)))
    return tuple(places[id(model)])


def get_effective_fields(model: DataModel) -> tuple[DataModelFieldBase, ...]:
    """Return constructor-visible fields after C3 inheritance and overrides."""
    if not model.base_classes:
        return tuple(field for field in model.fields if field.name is not None)
    return tuple(field for _, field in _effective_field_owners(model, linearize_data_models([model])[1:]).values())


def get_inherited_fields(models: list[DataModel]) -> dict[str, DataModelFieldBase]:
    """Build one effective field lookup with exact original names taking priority."""
    return {name: field for name, (_, field) in _inherited_field_owners(models).items()}


def _inherited_field_owners(models: list[DataModel]) -> dict[str, tuple[DataModel, DataModelFieldBase]]:
    """Return the lookup of `get_inherited_fields` with the model that declares each field."""
    original_names: dict[str, tuple[DataModel, DataModelFieldBase]] = {}
    generated_names: dict[str, tuple[DataModel, DataModelFieldBase]] = {}
    for model in linearize_data_models(models):
        for field in model.fields:
            if field.original_name is not None:
                original_names.setdefault(field.original_name, (model, field))
            if field.name is not None:
                generated_names.setdefault(field.name, (model, field))
    generated_names.update(original_names)
    return generated_names


def _model_rebuild_namespace(*classes: type[Any]) -> dict[str, Any]:
    namespace: dict[str, Any] = {}
    for cls in classes:
        namespace.update(vars(sys.modules[cls.__module__]))
    return namespace


_rebuild_namespace = _model_rebuild_namespace(DataType, BaseClassDataType, DataModelFieldBase, DataModel)


def _rebuild_model_with_datamodel_namespace(model: type[Any]) -> None:
    """Complete ``model`` with the names of its own module over those of the data type and data model modules.

    The schema of a model whose fields hold a complete model takes that model's schema as it is, so ``Reference`` is
    completed first, once: each data type class would otherwise build a copy of it into its own schema.
    """
    model.model_rebuild(_types_namespace={**_rebuild_namespace, **vars(sys.modules[model.__module__])})


_rebuild_model_with_datamodel_namespace(Reference)
_rebuild_model_with_datamodel_namespace(DataType)
_rebuild_model_with_datamodel_namespace(BaseClassDataType)
_rebuild_model_with_datamodel_namespace(DataModelFieldBase)


def _find_base_classes(model: DataModel) -> list[DataModel]:
    """Get direct base class DataModels."""
    return _find_base_classes_of(model.base_classes)


def _find_base_classes_of(base_classes: Iterable[BaseClassDataType]) -> list[DataModel]:
    """Return the generated models ``base_classes`` name."""
    return [b.reference.source for b in base_classes if b.reference and isinstance(b.reference.source, DataModel)]
