"""Core type system for data model generation.

Provides DataType for representing types with references and constraints,
DataTypeManager as the abstract base for type mappings, and supporting
utilities for handling unions, optionals, and type hints.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import fields, replace
from decimal import Decimal
from enum import Enum, auto
from fractions import Fraction
from functools import cache, lru_cache
from itertools import chain, repeat
from operator import attrgetter as _attrgetter
from re import Pattern
from types import MappingProxyType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    ClassVar,
    Final,
    Literal,
    NamedTuple,
    Optional,
    Protocol,
    TypeAlias,
    TypeVar,
    Union,
    cast,
    final,
    runtime_checkable,
)

from pydantic import (
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    PlainSerializer,
    SerializeAsAny,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    create_model,
    field_validator,
)
from pydantic_core import core_schema
from typing_extensions import TypeIs, assert_never, override

from datamodel_code_generator import _constraint_applicability as _applicability
from datamodel_code_generator import imports as generator_imports
from datamodel_code_generator._container_kinds import (
    ARRAYS,
    CONTAINER_FLAGS,
    CONTAINERS,
    GENERIC_CONTAINERS,
    GIVEN_CONTAINERS,
    MAPPINGS,
    SLOT_CLASSES,
    WRITTEN_CONTAINERS,
    GivenContainerName,
    given_container_of,
    written_container,
)
from datamodel_code_generator._format_types import (
    DateClassType,
    DatetimeClassType,
    PythonVersion,
    PythonVersionMin,
)
from datamodel_code_generator._graph_links import add_child, drop_child, link_members, type_children
from datamodel_code_generator._lazy_exports import module_hooks as _module_hooks
from datamodel_code_generator._model_keys import NodeKey
from datamodel_code_generator._module_paths import dotted_name
from datamodel_code_generator._parse_memo import PARSE_MEMO, rendering_memo
from datamodel_code_generator._python_syntax import call_text, keyword_argument, subscript_text
from datamodel_code_generator._python_target_names import target_stdlib_module_names
from datamodel_code_generator._records import record
from datamodel_code_generator._requirements import pydantic_target_meets
from datamodel_code_generator.enums import DefaultValueType, TargetPydanticVersion
from datamodel_code_generator.imports import (
    IMPORT_ABC_MAPPING,
    IMPORT_ABC_SEQUENCE,
    IMPORT_ANNOTATED,
    IMPORT_ANY,
    IMPORT_DECIMAL,
    IMPORT_DICT,
    IMPORT_FROZEN_SET,
    IMPORT_LIST,
    IMPORT_LITERAL,
    IMPORT_MAPPING,
    IMPORT_OPTIONAL,
    IMPORT_SEQUENCE,
    IMPORT_SET,
    IMPORT_TUPLE,
    IMPORT_UNION,
    Import,
    _import_key,
    _import_path,
)
from datamodel_code_generator.python_literal import represent_python_value, stable_repr
from datamodel_code_generator.reference import (
    _JSON_NUMBER_KEY,
    BINARY_CONTENT_KEY,
    ENUM_LITERAL_KEY,
    SUBTYPE_REF_KEY,
    TYPE_ORIGIN_KEY,
    UNIQUE_ITEMS_KEY,
    Reference,
    _BaseModel,
)

T = TypeVar("T")
SourceT = TypeVar("SourceT")

OPTIONAL = "Optional"
OPTIONAL_PREFIX = f"{OPTIONAL}["

_RUNTIME_EXPRESSION_IMPORTS_DATA_TYPE_KEY = "_runtime_expression_imports"
_ENUM_MEMBER_LITERAL_REFERENCE_DATA_TYPE_KEY = "_enum_member_literal_reference"
_FORWARD_REFERENCE_DATA_TYPE_KEY = "_is_forward_reference"
_TYPE_NULL_DATA_TYPE_KEY = "_type_null"
_LITERAL_IMPORT_DATA_TYPE_KEY = "_literal_import"
_UNTYPED_VALUE_DATA_TYPE_KEY = "_untyped_value_name"
"""The name an untyped value is written as under --untyped-value-type, on the ``Any`` type that stands for it."""
_HINTS_IN_ONE_STRING: Final[ContextVar[bool]] = ContextVar("hints_in_one_string", default=False)
"""Whether the hints rendered now are written inside one string (``_hints_in_one_string``)."""
_DEEP_COPY_LEAVES_OUT: Final = frozenset({_LITERAL_IMPORT_DATA_TYPE_KEY})
"""The private state of a type that a deep copy leaves out and every other copy keeps: the ``Literal`` import alias."""
_RenderStateWrite: TypeAlias = Literal["reference-null", "member-null", "null-moved-to-union"]


class DefaultValueRecipe(Enum):
    """Describe how a serialized schema value becomes a runtime expression."""

    Decimal = auto()
    Bytes = auto()
    Date = auto()
    Time = auto()
    DateTime = auto()


@record
class DefaultValueDescriptor:
    """Backend-declared semantics for one generated scalar type.

    ``option_kind`` selects the opt-in configuration, while ``recipe`` remains
    deliberately separate so future temporal and identifier values can have
    their own parsing policies without inferring them from an import name.
    """

    option_kind: DefaultValueType
    recipe: DefaultValueRecipe
    constructor_import: Import
    normalize_constraints: bool = False


DECIMAL_DEFAULT_VALUE_DESCRIPTOR = DefaultValueDescriptor(
    option_kind=DefaultValueType.Decimal,
    recipe=DefaultValueRecipe.Decimal,
    constructor_import=IMPORT_DECIMAL,
)
CONSTRAINED_DECIMAL_DEFAULT_VALUE_DESCRIPTOR = DefaultValueDescriptor(
    option_kind=DefaultValueType.Decimal,
    recipe=DefaultValueRecipe.Decimal,
    constructor_import=IMPORT_DECIMAL,
    normalize_constraints=True,
)

UNION = "Union"
UNION_PREFIX = f"{UNION}["
UNION_DELIMITER = ", "
UNION_PATTERN: Pattern[str] = re.compile(r"\s*,\s*")
UNION_OPERATOR_DELIMITER = " | "
UNION_OPERATOR_PATTERN: Pattern[str] = re.compile(r"\s*\|\s*")
NONE = "None"
JSON_SCALAR_VALUE_TYPES: Mapping[str, tuple[type, ...]] = MappingProxyType({
    "str": (str,),
    "int": (int,),
    "float": (int, float),
    "bool": (bool,),
    NONE: (type(None),),
})
"""The Python types of the JSON values that each scalar type takes, as a default or ``msgspec.convert`` reads them."""


def _takes_json_scalar(node: Any, value: object) -> bool:
    """Return whether a type without members takes a JSON value: one of its ``Literal`` values, of the same Python type.

    A type without literals takes the values of its JSON kind (``JSON_SCALAR_VALUE_TYPES``), and any other type any
    value.
    """
    if node.literals:
        return any(type(literal) is type(value) and literal == value for literal in node.literals)
    return (kinds := JSON_SCALAR_VALUE_TYPES.get(node.type or "")) is None or type(value) in kinds


ANY = "Any"
LITERAL = "Literal"
SEQUENCE = "Sequence"
FROZEN_SET = "FrozenSet"
MAPPING = "Mapping"
DICT = "Dict"
SET = "Set"
LIST = "List"
TUPLE = "Tuple"
STANDARD_DICT = "dict"
STANDARD_LIST = "list"
STANDARD_SET = "set"
STANDARD_TUPLE = "tuple"
STANDARD_FROZEN_SET = "frozenset"
STR = "str"

REQUIRED = "Required"
REQUIRED_PREFIX = f"{REQUIRED}["

NOT_REQUIRED = "NotRequired"
NOT_REQUIRED_PREFIX = f"{NOT_REQUIRED}["

READ_ONLY = "ReadOnly"
READ_ONLY_PREFIX = f"{READ_ONLY}["

_LAZY_EXPORTS = {"StrictTypes": "datamodel_code_generator.enums"}
__getattr__, __dir__ = _module_hooks(__name__, _LAZY_EXPORTS)

if TYPE_CHECKING:
    import builtins
    from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
    from types import ModuleType

    from datamodel_code_generator._parse_memo import ParseMemo
    from datamodel_code_generator._python_type_annotation import PythonTypeExpr
    from datamodel_code_generator._python_type_binding import BoundPythonType
    from datamodel_code_generator._requirements import PydanticConstruct
    from datamodel_code_generator.enums import StrictTypes
    from datamodel_code_generator.model._decisions.nullability import NullSource, TypeNull
    from datamodel_code_generator.model._decisions.union_assembly import MemberRole, MergedMembers, UnionRow
    from datamodel_code_generator.reference import SchemaLocation

    class DataModelFieldBase(Protocol):
        """Type-checking contract for a field that owns a DataType."""

        data_type: DataType

    class _ReferencedModel(Protocol):
        """Type-checking contract for the model a reference names, as the keywords read it (``DataModel``)."""

        @property
        def form(self) -> ModelForm:
            """How the model holds its value."""

        @property
        def fields(self) -> Sequence[DataModelFieldBase]:
            """The fields of the model."""

        @property
        def value_base(self) -> str | None:
            """The builtin type an enum subclasses for the values of its members."""

        @property
        def has_length(self) -> bool:
            """Whether the instance of the model has a length."""

    _BoundPythonTypeField = BoundPythonType

else:
    DataModelFieldBase = Any
    # Keep the optional structured annotation feature off the normal import
    # path. DataType validates every non-None construction input against the exact
    # runtime class below, so this lazy Pydantic field alias is not an unchecked escape.
    _BoundPythonTypeField = Any


def _preserve_float_constraint_precision(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    """Retain legacy floats except when conversion would lose integer precision (``exact_float``)."""
    if _applicability.json_integer(value):
        return value if (float_value := _applicability.exact_float(value)) is None else float_value
    return handler(value)


def _serialize_float_constraint(value: Any) -> SerializeAsAny[float | None]:
    """Preserve numeric values without embedding unhashable serialization metadata in unions."""
    return value


FloatConstraint = Annotated[
    float,
    WrapValidator(_preserve_float_constraint_precision),
    # Float serialization would round the integers retained by the validator.
    PlainSerializer(_serialize_float_constraint),
]


class UnionIntFloat:
    """Pydantic-compatible type that accepts both int and float values."""

    def __init__(self, value: float) -> None:
        """Initialize with an int or float value."""
        self.value: int | float = value

    def __int__(self) -> int:
        """Convert value to int."""
        return int(self.value)

    def __float__(self) -> float:
        """Convert value to float."""
        return float(self.value)

    @classmethod
    def __get_pydantic_core_schema__(  # noqa: PLW3201
        cls, _source_type: Any, _handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        """Return Pydantic v2 core schema."""
        from_int_schema = core_schema.chain_schema([
            core_schema.union_schema([core_schema.int_schema(), core_schema.float_schema()]),
            core_schema.no_info_plain_validator_function(cls.validate),
        ])

        return core_schema.json_or_python_schema(
            json_schema=from_int_schema,
            python_schema=core_schema.union_schema([
                # check if it's an instance first before doing any further work
                core_schema.is_instance_schema(UnionIntFloat),
                from_int_schema,
            ]),
            serialization=core_schema.plain_serializer_function_ser_schema(lambda instance: instance.value),
        )

    @classmethod
    def validate(cls, v: Any) -> UnionIntFloat:
        """Validate and convert value to UnionIntFloat."""
        if isinstance(v, UnionIntFloat):
            return v
        if not isinstance(v, (int, float)):
            try:
                int(v)
                return cls(v)
            except (TypeError, ValueError):
                pass
            try:
                float(v)
                return cls(v)
            except (TypeError, ValueError):
                pass

            msg = f"{v} is not int or float"
            raise TypeError(msg)
        return cls(v)


def _contains_decimal(value: Any) -> bool:
    match value:
        case Decimal():
            return True
        case dict():
            return any(_contains_decimal(k) or _contains_decimal(v) for k, v in value.items())
        case list() | tuple() | set() | frozenset():
            return any(_contains_decimal(item) for item in value)
        case _:
            return False


def _get_constraint_number(value: Any) -> Any:
    return value.value if isinstance(value, UnionIntFloat) else value


def _float_constraint(value: Any) -> float:
    """Return a number constraint as a float (``saturating_float``)."""
    return _applicability.saturating_float(_get_constraint_number(value))


def _non_finite_as_written(value: Any, *, as_float: bool) -> float | None:
    """Return a number constraint as the infinity or NaN that a type writes it as (``non_finite_written``)."""
    return _applicability.non_finite_written(_get_constraint_number(value), as_float=as_float)


def normalize_integer_constraint(constraint: str, value: Any) -> tuple[str, Any] | None:
    """Return an integer-safe pydantic constraint for a numeric schema constraint."""
    number = _get_constraint_number(value)
    try:
        fraction = Fraction(str(number))
    except (TypeError, ValueError):
        return constraint, value

    match constraint:
        case "multiple_of" if fraction.numerator == 1:
            return None
        case "multiple_of":
            return constraint, abs(fraction.numerator)
        case _ if fraction.denominator == 1:
            return constraint, int(fraction)
    if (bound := _applicability.integer_bound(constraint, number, arithmetic="exact")) is not None:
        return bound
    return constraint, value


def strict_number_constraint(
    output: _applicability.OutputKeywords, constraint: str, value: Any, *, is_float_type: bool, is_int_type: bool
) -> tuple[str, Any] | None:
    """Return a number constraint of a field normalized for the field's numeric type, or None when it is left out.

    A bound with no finite float is left out where the output drops it (``OutputKeywords.drops_non_finite_bounds``),
    else it stays as the float or the infinity it is written as.
    """
    if value is None or constraint not in _applicability.NUMBER_FIELD_KEYWORDS:
        return constraint, value
    if output.drops_non_finite_bounds and _applicability.is_non_finite(_get_constraint_number(value)):
        return None
    if is_float_type:
        return constraint, _float_constraint(value)
    if is_int_type:
        return normalize_integer_constraint(constraint, value)
    if isinstance(value, float) and value.is_integer():
        return constraint, int(value)
    return constraint, value


def merge_normalized_constraint(constraints: dict[str, Any], key: str, value: Any) -> None:
    """Merge a normalized constraint, keeping the stronger bound when ge or le collides."""
    match constraints.get(key):
        case None:
            constraints[key] = value
        case current if key == "ge":
            constraints[key] = max(current, value)
        case current:
            constraints[key] = min(current, value)


def normalize_integer_constraints(constraints: dict[str, Any]) -> dict[str, Any]:
    """Return integer-safe pydantic constraints."""
    normalized_constraints: dict[str, Any] = {}
    for key, value in constraints.items():
        if (normalized := normalize_integer_constraint(key, value)) is not None:
            merge_normalized_constraint(normalized_constraints, normalized[0], normalized[1])
    return normalized_constraints


def chain_as_tuple(*iterables: Iterable[T]) -> tuple[T, ...]:
    """Chain multiple iterables and return as a tuple.

    Optimized for the common case of 2 iterables to avoid chain() overhead.
    """
    if len(iterables) == 2:  # noqa: PLR2004
        return (*iterables[0], *iterables[1])
    return tuple(chain(*iterables))


def get_type_base_name(type_str: str) -> str:
    """Extract the base name from a supported Python type annotation.

    Examples:
        "List[str]" -> "List"
        "foo.bar.Baz" -> "Baz"
        "Optional[int]" -> "Optional"
    """
    # Python annotation parsing is an opt-in external-schema boundary. Keep its
    # IR and runtime codec out of ordinary generation that never supplies one.
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        parse_python_type_annotation,
        python_type_expr_base_name,
    )

    fallback = type_str.split("[", maxsplit=1)[0].rsplit(".", 1)[-1].strip()
    if (expression := parse_python_type_annotation(type_str)) is None:
        return fallback
    return python_type_expr_base_name(expression) or fallback


def get_subscript_args(type_str: str) -> list[str]:
    """Extract top-level arguments from a supported Python type annotation.

    Examples:
        "List[str]" -> ["str"]
        "Dict[str, int]" -> ["str", "int"]
        "Union[str, int, None]" -> ["str", "int", "None"]
        "str | int | None" -> ["str", "int", "None"]
        "str" -> []
    """
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        parse_python_type_annotation,
        python_type_expr_arguments,
        render_python_type_expr,
    )

    if (expression := parse_python_type_annotation(type_str)) is None:
        return []
    return [render_python_type_expr(argument) for argument in python_type_expr_arguments(expression)]


def extract_qualified_names(type_str: str) -> list[str]:
    """Extract all fully qualified names from a supported type annotation.

    Finds patterns like 'module.path.ClassName' where the name contains dots.

    Examples:
        "type[foo.bar.Baz]" -> ["foo.bar.Baz"]
        "Dict[a.B, c.D]" -> ["a.B", "c.D"]
        "str" -> []
    """
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        iter_python_type_expr_qualified_names,
        parse_python_type_annotation,
    )

    expression = parse_python_type_annotation(type_str)
    return list(iter_python_type_expr_qualified_names(expression)) if expression is not None else []


@lru_cache(maxsize=1024)
def is_python_type_annotation(type_str: str) -> bool:
    """Return whether a string is a Python type annotation expression."""
    from datamodel_code_generator._python_type_annotation import parse_python_type_annotation  # noqa: PLC0415

    return parse_python_type_annotation(type_str) is not None


def _remove_none_from_union(type_: str, *, use_union_operator: bool) -> str:  # noqa: PLR0912
    """Remove None from a Union type string, handling nested unions."""
    if use_union_operator:
        if " | " not in type_:
            return type_
        separator = "|"
        inner_text = type_
    else:
        if not type_.startswith(UNION_PREFIX):
            return type_
        separator = ","
        inner_text = type_[len(UNION_PREFIX) : -1]

    parts = []
    inner_count = 0
    current_part = ""

    # With this variable we count any non-escaped round bracket, whenever we are inside a
    # constraint string expression. Once found a part starting with `constr(`, we increment
    # this counter for each non-escaped opening round bracket and decrement it for each
    # non-escaped closing round bracket.
    in_constr = 0
    quote = escaped = ""

    # Parse union parts carefully to handle nested structures
    for char in inner_text:
        current_part += char
        if quote:
            if escaped:
                escaped = ""
            elif char == "\\":
                escaped = "\\"
            elif char == quote:
                quote = ""
            continue
        if char in {"'", '"'}:
            quote = char
        elif char == "[" and in_constr == 0:
            inner_count += 1
        elif char == "]" and in_constr == 0:
            inner_count -= 1
        elif char == "(":
            if current_part.strip().startswith("constr(") and (len(current_part) < 2 or current_part[-2] != "\\"):  # noqa: PLR2004
                in_constr += 1
        elif char == ")":
            if in_constr > 0 and (len(current_part) < 2 or current_part[-2] != "\\"):  # noqa: PLR2004
                in_constr -= 1
        elif char == separator and inner_count == 0 and in_constr == 0:
            part = current_part[:-1].strip()
            if part != NONE:
                # Process nested unions recursively
                # only UNION_PREFIX might be nested but not union_operator
                if not use_union_operator and part.startswith(UNION_PREFIX):
                    part = _remove_none_from_union(part, use_union_operator=False)
                parts.append(part)
            current_part = ""

    part = current_part.strip()
    if current_part and part != NONE:
        # only UNION_PREFIX might be nested but not union_operator
        if not use_union_operator and part.startswith(UNION_PREFIX):  # pragma: no cover - not proven unreachable
            part = _remove_none_from_union(part, use_union_operator=False)
        parts.append(part)

    if not parts:
        return NONE
    if len(parts) == 1:
        return parts[0]

    if use_union_operator:
        return UNION_OPERATOR_DELIMITER.join(parts)

    return subscript_text(UNION, parts)


@lru_cache(maxsize=4096)
def get_optional_type(type_: str, use_union_operator: bool) -> str:  # noqa: FBT001
    """Wrap a type string in Optional or add | None suffix."""
    type_ = _remove_none_from_union(type_, use_union_operator=use_union_operator)

    if not type_ or type_ == NONE:
        return NONE
    if use_union_operator:
        return f"{type_} | {NONE}"
    return subscript_text(OPTIONAL, (type_,))


@cache
def _nullability_core() -> ModuleType:
    """Return the rendered nullability decision, imported once; ``model`` imports this module, so not at its top."""
    from datamodel_code_generator.model._decisions import nullability  # noqa: PLC0415

    return nullability


@cache
def _union_core() -> ModuleType:
    """Return the union assembly decision, imported once; ``model`` imports this module, so not at its top."""
    from datamodel_code_generator.model._decisions import union_assembly  # noqa: PLC0415

    return union_assembly


def build_union(
    data_type: type[DataType],
    members: Sequence[DataType],
    row: UnionRow = "declared",
    /,
    *,
    nullable: bool = False,
    roles: Sequence[MemberRole] = (),
    **values: Any,
) -> DataType:
    """Build the union of ``members`` that the ``row`` of ``union_assembly.UnionRow`` assembles, with ``data_type``.

    ``nullable`` tells that the builder found that the union admits null, ``roles`` gives each member its role (all
    plain members when empty), and ``values`` go to the constructor.
    """
    union = _union_core()
    plan = union.assemble_union(
        tuple(map(union.MemberFacts, roles)) if roles else (union.MEMBER,) * len(members),
        union.UnionPolicy(row, nullable),
    )
    kept = [members[index] for index in plan.members]
    if plan.one_member_is_type and len(kept) == 1:
        return kept[0]
    if plan.nullable:
        values["is_optional"] = True
    if plan.preserve_order:
        values["preserve_union_member_order"] = True
    return data_type(data_types=kept, **values)


def _sole_member(members: Sequence[DataType]) -> DataType | None:
    """Return the one member of a union that does not write ``None``, or None where it has another number of them.

    A default is read by that member (``required_fields_a_default_lacks``, the defaults deserialized where Pydantic
    validates them); which member of a union of several takes a value is Pydantic's choice.
    """
    rest = [member for member in members if not member._renders_none]  # noqa: SLF001
    return rest[0] if len(rest) == 1 else None


def _union_members(data_type: DataType) -> Sequence[DataType]:
    """Return the members of the union a type is at its top level, or nothing when it is no union there.

    A container of several items is no union at its top level: it writes the union of its items inside it. Nor is a
    Python type, which is written as its text (``DataType.is_union``).
    """
    if not data_type.is_union or data_type in CONTAINERS:
        return ()
    return data_type.data_types


def _written_union_members(data_types: Iterable[DataType]) -> Iterator[DataType]:
    """Yield the members of a union as written, spreading each member that is a union at its top level."""
    for data_type in data_types:
        if members := _union_members(data_type):
            yield from _written_union_members(members)
        else:
            yield data_type


def _writes_nothing(data_type: DataType) -> bool:
    """Return whether the type writes no text, names no model and is no container, so only its members write."""
    return data_type._writes_nothing_of_its_own  # noqa: SLF001


def _written_member(data_type: DataType) -> DataType:
    """Return the member a type is written as: the type, or the member of a type that only holds one member."""
    while _writes_nothing(data_type) and len(data_type.data_types) == 1:
        data_type = data_type.data_types[0]
    return data_type


def _groups_members(data_type: DataType) -> bool:
    """Return whether the type groups its members and writes nothing else, by the facts final at B1.

    The decision of ``parser/_union_member_order.py`` spreads such a member of a union; render preparation spreads it
    when it is no forward reference either (``type_aliases._only_groups_members``).
    """
    return (
        bool(data_type.data_types)
        and _writes_nothing(data_type)
        and not (
            data_type.is_func
            or data_type.kwargs
            or data_type.python_type
            or data_type.literals
            or data_type.enum_member_literals
            or data_type.dict_key
            or data_type.discriminator
            or data_type.use_serialize_as_any
            or data_type.is_custom_type
        )
    )


def union_members(data_type: DataType) -> Sequence[DataType]:
    """Return the members of the union a type is at its top level, or nothing when it is no union there.

    A container of several items is no union at its top level: it writes the union of its items inside it.
    """
    return _union_members(data_type)


def written_union_members(data_types: Iterable[DataType]) -> Iterator[DataType]:
    """Yield the members of a union as written, spreading each member that is a union at its top level."""
    return _written_union_members(data_types)


def is_data_model_field(obj: object) -> TypeIs[DataModelFieldBase]:
    """Check if an object structurally owns a DataType."""
    return isinstance(getattr(obj, "data_type", None), DataType)


@runtime_checkable
class Modular(Protocol):
    """Protocol for objects with a module name property."""

    @property
    def module_name(self) -> str:
        """Return the dotted Python module path where this object is defined."""
        raise NotImplementedError


@runtime_checkable
class Nullable(Protocol):
    """Protocol for objects with a nullable property."""

    @property
    def nullable(self) -> bool:
        """Return whether the type is nullable."""
        raise NotImplementedError


def reference_names_nullable(reference: Reference | None) -> bool:
    """Return whether a reference names a model that now admits null and is not a type alias (``reference_null``)."""
    return (
        reference is not None
        and not getattr(source := reference.source, "is_alias", False)
        and bool(getattr(source, "nullable", False))
    )


class DataType(_BaseModel):  # noqa: PLR0904
    """Represents a type in generated code with imports and references."""

    model_config = ConfigDict(
        extra="forbid",
        revalidate_instances="never",
        defer_build=True,
    )

    type: Optional[str] = None
    reference: Optional[Reference] = None
    data_types: list[DataType] = Field(default_factory=list)
    is_func: bool = False
    kwargs: Optional[dict[str, Any]] = None
    import_: Optional[Import] = None
    python_type: _BoundPythonTypeField | None = Field(default=None, exclude=True, repr=False)
    python_version: PythonVersion = PythonVersionMin
    is_optional: bool = False
    is_dict: bool = False
    is_list: bool = False
    is_set: bool = False
    is_frozen_set: bool = False
    is_mapping: bool = False
    is_sequence: bool = False
    is_tuple: bool = False
    tuple_item_count: int | None = Field(default=None, ge=0)
    given_container: Optional[GivenContainerName] = None
    is_custom_type: bool = False
    needs_arbitrary_types: bool = False
    """Whether the type names a class that Pydantic is assumed to build only with ``arbitrary_types_allowed``.

    An input model's class, or with ``--use-root-model-any-for-custom-type-path`` a class named by ``customTypePath``
    or an ``x-python-import``.
    """
    names_unknown_class: bool = False
    """Whether the type is an ``x-python-type`` text on an object schema that names a class the generator does not know.

    Like a class named by ``customTypePath`` (``names_class_by_text``), the class is unknown without importing it, so
    a model that builds it, a root model excepted, assumes it needs ``arbitrary_types_allowed``.
    """
    is_object_python_type_root: bool = False
    """Whether the type is the root of a class that held only an ``x-python-type`` text on an object schema.

    0.105.0 assumed such a class needs ``arbitrary_types_allowed`` and wrote its root as a class under
    ``--use-root-model-type-alias``, which keeps that class where the class is one Pydantic builds.
    """
    literals: list[Union[StrictBool, StrictInt, StrictStr]] = Field(default_factory=list)
    enum_member_literals: list[tuple[str, str]] = Field(default_factory=list)  # [(EnumClassName, member_name), ...]
    enum_member_tag_values: tuple[Union[StrictBool, StrictInt, StrictStr], ...] = ()
    """The values written after ``enum_member_literals``, ``Literal[Kind.a, 'a']``: the tags a payload carries for
    members of a plain Enum, which equal no value (``parser/_tag_plan.py:writes_member_values``)."""
    use_standard_collections: bool = False
    use_generic_container: bool = False
    use_union_operator: bool = False
    preserve_union_member_order: bool = False
    alias: Optional[str] = None
    parent: Union[DataModelFieldBase, DataType, None] = None

    @field_validator("python_type")
    @classmethod
    def _validate_python_type(cls, value: object | None) -> object | None:
        """Enforce the semantic binding type only when the feature is used."""
        if value is None:
            return None
        from datamodel_code_generator._python_type_binding import BoundPythonType  # noqa: PLC0415

        if isinstance(value, BoundPythonType):
            return value
        msg = "python_type must be a BoundPythonType"
        raise ValueError(msg)

    children: list[DataType] = Field(default_factory=list)
    strict: bool = False
    dict_key: Optional[DataType] = None
    treat_dot_as_module: bool = False
    use_serialize_as_any: bool = False
    discriminator: Optional[str] = None

    _exclude_fields: ClassVar[set[str]] = {"parent", "children"}
    _pass_fields: ClassVar[set[str]] = {"parent", "children", "data_types", "reference"}

    @override
    def __deepcopy__(self, memo: dict[int, Any] | None = None) -> DataType:
        """Create a deep copy handling circular references in parent/children fields.

        The copy keeps the private state of the type except the one key ``_DEEP_COPY_LEAVES_OUT`` names, the
        ``Literal`` import alias (``_literal_import``), which a deep copy has always dropped; the None that render
        preparation marked as rendered is not rendered on it yet.
        """
        if memo is None:
            memo = {}

        obj_id = id(self)
        if obj_id in memo:
            return memo[obj_id]

        cls = self.__class__
        model_fields = cls.model_fields

        shallow_kwargs: dict[str, Any] = {
            field_name: None if field_name in self._exclude_fields else getattr(self, field_name)
            for field_name in model_fields
        }

        new_obj: DataType = cls.model_construct(**shallow_kwargs)
        memo[obj_id] = new_obj

        for field_name in model_fields:
            if field_name not in self._exclude_fields:
                value = getattr(self, field_name)
                copied_value = deepcopy(value, memo)
                object.__setattr__(new_obj, field_name, copied_value)
        for key, value in self.__dict__.items():
            if key not in model_fields and key not in _DEEP_COPY_LEAVES_OUT:
                new_obj.__dict__[key] = value
        if (null := self.__dict__.get(_TYPE_NULL_DATA_TYPE_KEY)) is not None:
            new_obj._set_type_null(replace(null, rendered=False))

        return new_obj

    def _context_class(self, name: str, base: builtins.type[DataType]) -> builtins.type[DataType]:
        """Return the context class ``name`` over ``base`` with the six context flags of this data type."""
        return _create_context_data_type(
            name,
            base,
            self.python_version,
            use_standard_collections=self.use_standard_collections,
            use_generic_container=self.use_generic_container,
            use_union_operator=self.use_union_operator,
            treat_dot_as_module=self.treat_dot_as_module,
            use_serialize_as_any=self.use_serialize_as_any,
        )

    @classmethod
    def from_import(
        cls: builtins.type[DataTypeT],
        import_: Import,
        *,
        is_optional: bool = False,
        is_dict: bool = False,
        is_list: bool = False,
        is_set: bool = False,
        is_custom_type: bool = False,
        strict: bool = False,
        kwargs: dict[str, Any] | None = None,
    ) -> DataTypeT:
        """Create a DataType from an Import object."""
        return cls(
            type=import_.import_,
            import_=import_,
            is_optional=is_optional,
            is_dict=is_dict,
            is_list=is_list,
            is_set=is_set,
            is_func=bool(kwargs),
            is_custom_type=is_custom_type,
            strict=strict,
            kwargs=kwargs,
        )

    @property
    def unresolved_types(self) -> frozenset[str]:
        """Return set of unresolved type reference paths."""
        return frozenset(
            {t.reference.path for data_types in self.data_types for t in data_types.all_data_types if t.reference}
            | ({self.reference.path} if self.reference else set())
        )

    def replace_reference(self, reference: Reference | None) -> None:
        """Replace this DataType's reference with a new one."""
        if not self.reference:
            msg = f"`{self.__class__.__name__}.replace_reference()` can't be called when `reference` field is empty."
            raise Exception(msg)  # noqa: TRY002
        drop_child(self.reference, self)
        self.reference = reference
        if reference:
            add_child(reference, self)

    def register_reference(self) -> None:
        """Register this newly copied type with its existing reference."""
        if self.reference:
            add_child(self.reference, self)

    def unregister_reference(self) -> None:
        """Detach this temporary type from reverse-reference tracking without losing its target."""
        if not self.reference:
            return
        drop_child(self.reference, self)

    def remove_reference(self) -> None:
        """Detach this type from its target reference and clear reverse-reference tracking."""
        self.replace_reference(None)

    def swap_with(self, new_data_type: DataType) -> None:
        """Detach self and attach new_data_type to the same parent.

        Replaces this DataType with new_data_type in the parent container.
        Works with both field parents and nested DataType parents, as a member or as the dict key.
        """
        parent = self.parent
        self.parent = None
        if parent is not None:
            new_data_type.parent = parent
            if is_data_model_field(parent):
                parent.data_type = new_data_type
            elif parent.dict_key is self:
                parent.dict_key = new_data_type
            else:
                parent.data_types = [new_data_type if d is self else d for d in parent.data_types]

    @property
    def module_name(self) -> str | None:
        """Return the module name from the reference source."""
        if self.reference and (module_name := getattr(self.reference.source, "module_name", None)) is not None:
            return module_name
        return None

    @property
    def full_name(self) -> str:
        """Return the fully qualified name including module."""
        return dotted_name(self.module_name, self.reference.short_name) if self.reference else ""

    @property
    def all_data_types(self) -> Iterator[DataType]:
        """Recursively yield all nested DataTypes including self and dict_key."""
        for data_type in self.data_types:
            yield from data_type.all_data_types
        if self.dict_key:
            yield from self.dict_key.all_data_types
        yield self

    def walk(
        self,
        visitor: Callable[[DataType], None],
        visited: set[int] | None = None,
    ) -> None:
        """Recursively walk this DataType tree, calling visitor on each node."""
        if visited is None:
            visited = set()
        node_id = id(self)
        if node_id in visited:
            return
        visited.add(node_id)
        visitor(self)
        children: tuple[DataType, ...] = type_children(self)
        for child in children:
            child.walk(visitor, visited)

    def find_source(self, source_type: type[SourceT]) -> SourceT | None:  # ty: ignore[invalid-type-form]
        """Find the first reference source matching the given type from all nested data types."""
        for data_type in self.all_data_types:
            if not data_type.reference:
                continue
            source = data_type.reference.source
            if isinstance(source, source_type):
                return source
        return None

    @property
    def all_imports(self) -> Iterator[Import]:
        """Recursively yield all imports from nested DataTypes and self."""
        for data_type in self.data_types:
            yield from data_type.all_imports
        yield from self.imports

    def _conditional_imports(self) -> list[Import]:
        """Return the imports the form of this data type writes, in the order they are emitted."""
        imports: list[Import] = []
        use_union_operator = self.use_union_operator
        use_standard_collections = self.use_standard_collections
        if not use_union_operator and self.admits_none:
            imports.append(IMPORT_OPTIONAL)
        if not use_union_operator and self.is_union:
            imports.append(IMPORT_UNION)
        if (self.literals or self.enum_member_literals) and not self.alias:
            imports.append(self._literal_import)
        if self.discriminator:
            imports.append(IMPORT_ANNOTATED)
        has_container = self.is_list or self.is_dict or self.is_set
        if has_container or self.is_frozen_set or self.is_mapping or self.is_sequence:
            container_imports = _STANDARD_CONTAINER_IMPORTS if use_standard_collections else _TYPING_CONTAINER_IMPORTS
            imports.extend(
                import_
                for container in _CONTAINER_IMPORT_ORDER
                if (name := _container_name(self, container)) is not None
                and (import_ := container_imports.get(name)) is not None
            )
        if not use_standard_collections and self.is_tuple:
            imports.append(IMPORT_TUPLE)
        return imports

    @property
    def runtime_expression_imports(self) -> tuple[Import, ...]:
        """Return producer-registered runtime imports without walking ``kwargs``."""
        return self.__dict__.get(_RUNTIME_EXPRESSION_IMPORTS_DATA_TYPE_KEY, ())

    def _set_runtime_expression_imports(self, imports: tuple[Import, ...]) -> None:
        """Register parser-owned kwargs expressions once at their producer boundary."""
        if imports:
            self.__dict__[_RUNTIME_EXPRESSION_IMPORTS_DATA_TYPE_KEY] = imports
            return
        self.__dict__.pop(_RUNTIME_EXPRESSION_IMPORTS_DATA_TYPE_KEY, None)

    @property
    def _literal_import(self) -> Import:
        """Return the import that ``Literal`` is written through."""
        return self.__dict__.get(_LITERAL_IMPORT_DATA_TYPE_KEY, IMPORT_LITERAL)

    @property
    def _literal_name(self) -> str:
        """Return the name that ``Literal`` is written as."""
        import_ = self.__dict__.get(_LITERAL_IMPORT_DATA_TYPE_KEY)
        return LITERAL if import_ is None else import_.binding_name

    @property
    def _annotation_texts(self) -> tuple[str | None, ...]:
        """Return the texts of its own the type is written with, whose typing names its imports need.

        They are its alias, and its type name unless a Python type writes it.
        """
        return (self.alias,) if self.python_type else (self.alias, self.type)

    def _set_literal_import(self, import_: Import) -> None:
        """Write ``Literal`` through an import bound under another name, as when a model of the module holds it."""
        self.__dict__[_LITERAL_IMPORT_DATA_TYPE_KEY] = import_

    @property
    def _is_quoted_reference(self) -> bool:
        """Return whether the referenced model is written as a quoted name."""
        return _quoted_reference_name(self) is not None

    @property
    def _is_forward_reference(self) -> bool:
        """Return whether the type renders as one quoted forward reference, before any nullability."""
        return self.__dict__.get(_FORWARD_REFERENCE_DATA_TYPE_KEY, False)

    def _set_forward_reference(self) -> None:
        """Render the type as one string so the names inside it stay unquoted."""
        self.__dict__[_FORWARD_REFERENCE_DATA_TYPE_KEY] = True

    @property
    def _enum_member_literal_reference(self) -> Reference | None:
        """Return the enum whose members ``enum_member_literals`` render."""
        return self.__dict__.get(_ENUM_MEMBER_LITERAL_REFERENCE_DATA_TYPE_KEY)

    def _set_enum_member_literal_reference(self, reference: Reference) -> None:
        """Keep the enum identity so every rendering module can import the class."""
        self.__dict__[_ENUM_MEMBER_LITERAL_REFERENCE_DATA_TYPE_KEY] = reference

    @property
    def imports(self) -> Iterator[Import]:
        """Yield imports required by this DataType."""
        if self.import_:
            yield self.import_
        if self.python_type:
            yield from self.python_type.imports
        if self.is_tuple and self.tuple_item_count and (not self.data_types or not self.data_types[0].type_hint):
            yield IMPORT_ANY
        if self.kwargs and self.import_ != IMPORT_DECIMAL and _contains_decimal(self.kwargs):
            yield IMPORT_DECIMAL

        own = self.import_
        yield from (import_ for import_ in self._conditional_imports() if import_ != own)

        if self.dict_key:
            yield from self.dict_key.all_imports

    def __init__(self, **values: Any) -> None:
        """Initialize DataType with validation and reference setup."""
        if not TYPE_CHECKING:  # pragma: no branch
            super().__init__(**values)
        _link_parts(self)

    def _get_wrapped_reference_type_hint(self, type_: str) -> str:  # noqa: PLR6301
        """Wrap reference type name if needed (override in subclasses, e.g., for SerializeAsAny).

        Args:
            type_: The reference type name (e.g., "User")

        Returns:
            The potentially wrapped type name
        """
        return type_

    def _get_wrapped_alias_type_hint(self, alias: str) -> str:  # noqa: PLR6301
        """Wrap the expression a reference type names its model by, its alias, as subclasses decide; here never."""
        return alias

    @staticmethod
    def _wrap_discriminator_type_hint(type_: str, discriminator: str) -> str:
        """Preserve the historical discriminator rendering for direct DataType users.

        Output-specific DataType subclasses should override this compatibility
        fallback so their generated syntax remains owned by the output backend.
        """
        return subscript_text("Annotated", (type_, f"Field(discriminator={stable_repr(discriminator)})"))

    _TYPE_HINT_CONTAINER_ORDER: ClassVar[tuple[str, ...]] = WRITTEN_CONTAINERS
    _BASE_TYPE_HINT_CONTAINER_ORDER: ClassVar[tuple[str, ...]] = ("list", "set", "dict")

    @property
    def _type_null(self) -> TypeNull:
        """Return where the None of the type comes from, as the generation store recorded it."""
        return self.__dict__.get(_TYPE_NULL_DATA_TYPE_KEY) or _nullability_core().NO_TYPE_NULL

    def _set_type_null(self, null: TypeNull) -> None:
        """Keep ``null`` as the record of where the None of the type comes from; a type without one holds none."""
        if null == _nullability_core().NO_TYPE_NULL:
            self.__dict__.pop(_TYPE_NULL_DATA_TYPE_KEY, None)
        else:
            self.__dict__[_TYPE_NULL_DATA_TYPE_KEY] = null

    def _update_type_null(self, **changes: bool | None) -> None:
        """Change the record of where the None of the type comes from: the one writer the generation store calls."""
        self._set_type_null(replace(self._type_null, **changes))

    def _names_nullable_target(self) -> bool:
        """Return whether the model the type names now admits null and is not a type alias."""
        return reference_names_nullable(self.reference)

    @property
    def names_nullable_model(self) -> bool:
        """Return whether the type admits the None of the schema it names (``nullability.reference_null``).

        That is the null of the model it names, which must not be a type alias; a type that named a model rejecting
        null keeps rejecting it after merging that model into an equal one that admits null
        (``GenerationStore.redirect_reference_users``).
        """
        null = self._type_null
        return _nullability_core().reference_null(
            named=null.named, names_nullable=self._names_nullable_target(), keeps_named=null.keeps_named
        )

    @property
    def names_none_alias(self) -> bool:
        """Return whether the type hint is the name of a ``TypeAlias`` whose value is None, which ``|`` cannot join."""
        return self._alias_value_kind(()) == "none"

    @property
    def names_string_alias(self) -> bool:
        """Return whether the type hint is the name of a ``TypeAlias`` whose value is a string, which ``|`` cannot join.

        The value is a string where the alias writes a quoted name, or the name of another such alias, and holds no
        None (``Optional["Event"]`` is a typing object). The name may be written through its module (``a.EventRef``).
        """
        return self._alias_value_kind(()) == "string"

    @property
    def is_quoted_text(self) -> bool:
        """Return whether the type hint is written as quoted text: a quoted name or one forward-reference string.

        Quoted text is a string at runtime, so a union above it, containers included, cannot use ``|``. The unquoted
        name of a string ``TypeAlias`` is not quoted text: a container holding it joins ``|``.
        """
        return self._writes_quoted_text or self._is_forward_reference

    def _alias_value_kind(self, chain: tuple[Reference, ...]) -> _AliasValueKind:
        """Return what the type hint is at runtime as the name of a ``TypeAlias``: None, a string or another type.

        It follows the aliases of ``chain`` once, so aliases that name each other end. The types it reads are walked
        with a stack of their own, so a chain of aliases of any length is read: a union is None where a member names
        an alias of None and every other member does or is None, an alias is what the value of its field, which writes
        the value and nothing else (no annotation, no call), names or is; a string only where the alias holds no None
        (``DataModel.holds_null``).
        """
        if isinstance(read := self._none_alias_parts(chain), bool):
            return "other"
        pending: list[tuple[DataType, tuple[Reference, ...], tuple[_NoneAliasRead, ...] | None]] = [(self, chain, read)]
        pending.extend((part, part_chain, None) for part, part_chain in reversed(read))
        kinds: list[_AliasValueKind] = []
        while pending:
            data_type, data_type_chain, parts = pending.pop()
            if parts is None:
                if isinstance(read := data_type._none_alias_parts(data_type_chain), bool):  # noqa: SLF001
                    kinds.append("other")
                    continue
                pending.append((data_type, data_type_chain, read))
                pending.extend((part, part_chain, None) for part, part_chain in reversed(read))
                continue
            read_kinds = kinds[len(kinds) - len(parts) :]
            del kinds[len(kinds) - len(parts) :]
            own = [part._own_value_kind for part, _ in parts]  # noqa: SLF001
            if (reference := data_type.reference) is not None:
                value_kind = own[0] if read_kinds[0] == "other" else read_kinds[0]
                kinds.append(
                    "other" if value_kind == "string" and getattr(reference.source, "holds_null", False) else value_kind
                )
            elif "none" in read_kinds and all(
                "none" in {kind, own_kind} for kind, own_kind in zip(read_kinds, own, strict=True)
            ):
                kinds.append("none")
            else:
                kinds.append("other")
        return kinds[0]

    def _none_alias_parts(self, chain: tuple[Reference, ...]) -> bool | tuple[_NoneAliasRead, ...]:
        """Return False where ``_alias_value_kind`` reads no other type, else the types it reads, with their chain.

        A type that names its model by an expression of its own (``a.EventRef``, an import's binding) is that model at
        runtime, as its name is; a quoted name is a string of its own. The fieldless alias that ``--reuse-model`` makes
        of a duplicate reads as no other type here, as released.
        """
        reference = self.reference
        if (own_text := self._own_text) and (reference is None or own_text != self.alias or self._writes_quoted_text):
            return False
        if reference is not None and (
            self.data_types
            or any(named is reference for named in chain)
            or not getattr(reference.source, "writes_evaluated_alias", False)
        ):
            return False
        if self._is_container:
            return False
        if reference is None:
            return tuple((member, chain) for member in self.data_types)
        if (
            not getattr(reference.source, "fields", ())
            or (value := _evaluated_alias_value(reference.source, value_row="bare")) is None
        ):
            return False
        return ((value, (*chain, reference)),)

    @property
    def _own_value_kind(self) -> _AliasValueKind:
        """Return what the type is at runtime where an alias's value writes it: None, a quoted name or another type."""
        if self._is_bare_none:
            return "none"
        return "string" if self._writes_quoted_text else "other"

    @property
    def _writes_quoted_text(self) -> bool:
        """Return whether the type writes a quoted text of its own, such as a forward reference: a string at runtime."""
        return (alias := self.alias) is not None and alias[:1] in {'"', "'"}

    @property
    def _is_container(self) -> bool:
        """Return whether the type is a dict, list, set, frozen set, mapping, sequence or tuple."""
        return self in CONTAINERS

    @property
    def _own_text(self) -> str | None:
        """Return the text the type writes of its own: its alias, else its type; none when its members write it.

        An untyped value under --untyped-value-type keeps the type ``Any`` and writes the name of the type it is
        written as (``untyped_value_data_type``).
        """
        return self.alias or self.__dict__.get(_UNTYPED_VALUE_DATA_TYPE_KEY) or self.type

    @property
    def _writes_nothing_of_its_own(self) -> bool:
        """Return whether the type writes no text, names no model and is no container, so only its members write."""
        return not (self._own_text or self.reference or self._is_container)

    @property
    def _renders_none(self) -> bool:
        """Return whether the type writes ``None``: the type None, or a type whose one member writes it."""
        if self._is_container or self.alias or self.reference or self.literals or self.enum_member_literals:
            return False
        if self.type == NONE:
            return not self.data_types
        return len(self.data_types) == 1 and self.data_types[0]._renders_none  # noqa: SLF001

    @property
    def _wraps_one_list(self) -> bool:
        """Return whether the type is not a list and holds one member, which is a list."""
        return not self.is_list and len(self.data_types) == 1 and self.data_types[0].is_list

    @property
    def _is_bare_none(self) -> bool:
        return self.type == NONE and not (self.alias or self.reference or self.data_types or self.is_func)

    def _optional_hint(self, type_: str, *, use_union_operator: bool) -> str:
        """Write the hint with its None, except for the name of an alias of None, which is None already."""
        if use_union_operator and self.names_none_alias:
            return type_
        return get_optional_type(type_, use_union_operator)

    @property
    def adds_reference_null(self) -> bool:
        """Return whether the type hint adds the None of the schema it names (``nullability.reference_adds_null``).

        It does not when the model holds null itself and ``--omit-redundant-reference-null`` dropped it at the use.
        """
        core = _nullability_core()
        if (
            self.reference is None
            and self._type_null.named is None
            and getattr(type(self), _SCALAR_ATTRS[3]) is _SCALAR_DEFAULTS[3]
        ):
            return False
        return core.reference_adds_null(null=self._type_null, names_nullable=self._names_nullable_target())

    @property
    def has_target_null(self) -> bool:
        """Whether the type's own None is the one its referenced schema admits (``--omit-redundant-reference-null``)."""
        return self._type_null.target

    @property
    def admits_none(self) -> bool:
        """Return whether the rendered type hint includes None, without the writes that rendering makes.

        The None is the type's own, that of the nullable model it names, or that of a union member whose hint
        includes None, which the union takes over when it is rendered (``rendered_nullability``).
        """
        return self._rendered_null_source() is not None

    @property
    def items_admit_none(self) -> bool:
        """Return whether the union a container writes of its several items includes None, inside the container.

        A tuple writes its items one by one, and an item that is the one type of a container holds its own None.
        """
        core = _nullability_core()
        return (
            self._is_container
            and not self.is_tuple
            and core.takes_item_null(
                keeps_member_order=self.preserve_union_member_order, member_count=len(self.data_types)
            )
            and any(self._member_nulls(core))
        )

    def _rendered_null_source(self) -> NullSource | None:
        """Return why the rendered type hint includes None, reading the members of a union only when they decide."""
        core = _nullability_core()
        own, reference = self.is_optional, self.adds_reference_null
        if own or reference:
            return "own" if own else "reference"
        if len(self.data_types) <= 1:
            return None
        return core.rendered_nullability(
            own=False,
            reference=False,
            member_nulls=self._member_nulls(core) if self._takes_member_null(core) else (),
        )

    def _member_nulls(self, core: ModuleType) -> Iterator[bool]:
        """Return, for each member, whether it gives the union of the members its None (``member_null``)."""
        return (member._gives_member_null(core) for member in self.data_types)  # noqa: SLF001

    def _takes_member_null(self, core: ModuleType) -> bool:
        """Return whether the type, as a union, takes over the None of its members."""
        return core.takes_member_null(
            is_container=self._is_container,
            keeps_member_order=self.preserve_union_member_order,
            member_count=len(self.data_types),
        )

    def _gives_member_null(self, core: ModuleType) -> bool:
        """Return whether the type, as a member of a union, gives the union its None (``member_null``)."""
        verdict = core.member_null(is_none=_is_plain_none(self), is_any=self.type == ANY)
        return self._rendered_null_source() is not None if verdict is None else verdict

    def _materialize_render_state(self, write: _RenderStateWrite, /) -> None:
        """Write what rendering decides about the type: the writer of its render-time state on shared nodes.

        ``"reference-null"`` writes the None of the nullable model the type names into ``is_optional`` when the
        rendered None comes from that model (``rendered_nullability``), marked as not the type's own.
        ``"member-null"`` writes the None that a union takes over from a member, and ``"null-moved-to-union"`` takes
        the None off a member whose union writes it now. Before render preparation only union flattening and the
        imports that L3 collects (row ``legacy-l3-import-nullability``) write nullability; rendering and import
        collection write none.
        """
        null: NullSource | None = None
        match write:
            case "reference-null":
                if (
                    not (reference := self.adds_reference_null)
                    or (null := _nullability_core().rendered_nullability(own=self.is_optional, reference=reference))
                    != "reference"
                ):
                    return
            case "member-null":
                null = "member"
            case "null-moved-to-union":
                self.is_optional = False
                return
            case _:  # pragma: no cover - the match covers every write
                assert_never(write)
        self.is_optional = True
        if null == "reference":
            self._update_type_null(reference_written=True)

    def _strip_null(self, *, own: bool) -> None:
        """Drop the None of the type, for good when it is the type's own rather than its nullable model's.

        A None that only the referenced model admits comes back with the next type hint.
        """
        if own or (self.is_optional and not self._type_null.reference_written):
            self._update_type_null(stripped=True)
        self.is_optional = False

    def _optional_before_render_preparation(self) -> bool:
        """Return ``is_optional`` without the None that render preparation wrote (rows MS and SK read it)."""
        return self.is_optional and not self._type_null.rendered

    def _plain_scalar_hint(self) -> str | None:
        """Return ``self.type`` directly when this type renders as a plain non-optional scalar without wrappers."""
        text = self.type
        if not text or self.is_optional or self.is_list or self.is_dict or self.alias:
            return None
        if self.reference or self.python_type or self.is_func or self._type_null.named is not None:
            return None
        if self.is_set or self.is_frozen_set or self.is_mapping or self.is_sequence:
            return None
        cls = type(self)
        if (
            getattr(cls, _SCALAR_ATTRS[0]) is not _SCALAR_DEFAULTS[0]
            or getattr(cls, _SCALAR_ATTRS[1]) is not _SCALAR_DEFAULTS[1]
            or getattr(cls, _SCALAR_ATTRS[2]) is not _SCALAR_DEFAULTS[2]
            or getattr(cls, _SCALAR_ATTRS[3]) is not _SCALAR_DEFAULTS[3]
        ):
            return None
        if self.__dict__.get(_UNTYPED_VALUE_DATA_TYPE_KEY) or self.__dict__.get(_FORWARD_REFERENCE_DATA_TYPE_KEY):
            return None
        _nullability_core()
        return text

    @property
    def type_hint(self) -> str:
        """Generate the Python type hint string for this DataType."""
        if (text := self._plain_scalar_hint()) is not None:
            return text
        return render_type_expr(_build_type_expr(self, base=False))

    def _type_hint_and_null(self, expression: object = None) -> tuple[str, NullSource | None]:
        """Return ``type_hint`` and why it writes None (``_hint_null``), from one rendering.

        A class that writes its own hint renders it, then the None is asked. ``expression`` is the type's expression
        (``type_expr_of``) when it is built already; the models pass it on without importing this module's names.
        """
        if type(self).type_hint is not DataType.type_hint:
            return self.type_hint, _hint_null(self)
        if expression is None:
            if (text := self._plain_scalar_hint()) is not None:
                return text, None
            expression = _build_type_expr(self, base=False)
        return _render_apply(cast("TypeApply", expression))

    @property
    def is_union(self) -> bool:
        """Return whether this DataType represents a union of multiple types.

        A Python type is written as its text: the types naming the models its text names are no union.
        """
        return len(self.data_types) > 1 and self.python_type is None

    @property
    def _consumed_constraints(self) -> frozenset[str]:
        """The schema keywords the type enforces itself, which a field of the type leaves out of its constraints."""
        return _applicability.NO_KEYWORDS

    # Historical conversion policy retained for direct DataType users and
    # external subclasses. Output backends must declare their own policy.
    _CONSTRAINED_TYPE_TO_BASE: ClassVar[dict[str, str]] = {
        "constr": "str",
    }

    @property
    def base_type_hint(self) -> str:
        """Return a simplified hint using the backend-provided conversion policy.

        The defaults preserve historical direct DataType and external subclass
        behavior. Output-specific subclasses own the policy ClassVars.
        """
        return render_type_expr(_build_type_expr(self, base=True))


DataTypeT = TypeVar("DataTypeT", bound=DataType)


ModelForm: TypeAlias = Literal["alias", "root", "enum", "object"]
"""How a model holds its value: a type alias stands for the type of its field, a root model wraps the value of its
field, an enum is one of its members and any other model holds its fields."""


TypeForm: TypeAlias = Literal["written", "base", "single", "union", "tuple", "literal"]
"""What a data type writes when it has no text of its own (an alias or a type name) when it is rendered.

``written`` writes nothing besides that text; ``base`` writes the base of a constrained call (``base_type_hint``, its
own text left out); ``single`` its one nested type or the model it names; ``union`` the union of its nested types;
``tuple`` a tuple of them; ``literal`` a ``Literal`` of its values or of its enum members.
"""


@final
@record
class TypeLeaf:
    """A type written as text: ``code``, or the hint of ``node``, whose class writes its own (a backend's override)."""

    code: str = ""
    node: DataType | None = None
    base: bool = False


@final
@record
class RefLeaf:
    """The model ``node`` names, written by the name the model has when the expression is rendered."""

    node: DataType


@final
@record
class TypeApply:
    """What one data type writes: its ``form`` over ``args``, inside its container, quoted, with its None or its call.

    The container is the first of the data type's container order that it is in, written as ``container``; a mapping
    writes ``key`` (``str`` when None) before its value type, and a ``variadic`` one, a tuple an ``x-python-type``
    gives, ``...`` after its item type. A ``base`` expression is that of ``base_type_hint``: it
    writes no discriminator, no forward-reference quotes and no call. The data type's text of its own, its names, its
    None and its quotes are read when the expression is rendered, so an expression built before the last rename and
    the last quote writes the final ones.
    """

    node: DataType
    form: TypeForm
    args: tuple[TypeExpr, ...] = ()
    container: str | None = None
    mapping: bool = False
    key: TypeExpr | None = None
    base: bool = False
    variadic: bool = False


TypeExpr: TypeAlias = TypeLeaf | RefLeaf | TypeApply
"""A type expression: the structure of a data type tree, with the nodes whose hooks and names write it."""


_NoneAliasRead: TypeAlias = "tuple[DataType, tuple[Reference, ...]]"
"""A type ``DataType._alias_value_kind`` reads, with the aliases followed to reach it."""

_AliasValueKind: TypeAlias = Literal["none", "string", "other"]
"""What the name of a ``TypeAlias`` is at runtime (``DataType._alias_value_kind``): None, a string or another type."""

_AliasValueRow: TypeAlias = Literal["bare", "first-argument", "whole"]
"""Which aliases ``_evaluated_alias_value`` reads a value of, and which value.

``bare`` reads an alias whose field writes the value alone. ``first-argument`` also reads one whose field writes an
annotation or a call around it (``Annotated["Event", Field(description=...)]``): the value is its first argument, which
holds the same types at runtime. ``whole`` reads the aliases ``first-argument`` reads, as the whole value the alias
writes: ``Annotated`` with its metadata around the first argument (``_AliasAnnotatedValue``).
"""


class _AliasAnnotatedValue(DataType):
    """The whole value of an evaluated ``TypeAlias`` that writes ``Annotated``: its first argument and its metadata.

    Its one member is a copy of the first argument, which writes its names as the hint holding the copy does.
    ``annotation`` is the metadata the alias writes after it, with its imports (``annotation_imports``). An optional
    one writes None around ``Annotated``, as an alias whose field holds the None outside it does.
    """

    annotation: str = ""
    annotation_imports: tuple[Import, ...] = ()

    @property
    @override
    def type_hint(self) -> str:
        """Write ``Annotated`` over the hint of the member and the metadata of the alias, with None around it."""
        text = subscript_text("Annotated", (self.data_types[0].type_hint, self.annotation))
        return self._optional_hint(text, use_union_operator=self.use_union_operator) if self.is_optional else text

    @property
    @override
    def imports(self) -> Iterator[Import]:
        """Yield ``Annotated`` and the imports of the metadata."""
        yield from super().imports
        yield IMPORT_ANNOTATED
        yield from self.annotation_imports


def _writes_alias_annotated_value(data_type: DataType) -> bool:
    """Return whether ``data_type`` writes the whole ``Annotated`` value of an alias (``_AliasAnnotatedValue``)."""
    return any(isinstance(nested, _AliasAnnotatedValue) for nested in data_type.all_data_types)


def _annotated_alias_value(
    member: DataType, annotation: str, imports: tuple[Import, ...], *, optional: bool = False
) -> DataType:
    """Return the value ``Annotated[<member>, <annotation>]`` of a type alias, over a copy of ``member``.

    ``imports`` are those of ``annotation``; with ``optional`` the value writes None around ``Annotated``.
    """
    return _AliasAnnotatedValue(
        data_types=[_copy_data_type(member, register_references=False, link_parents=False)],
        annotation=annotation,
        annotation_imports=imports,
        is_optional=optional,
        python_version=member.python_version,
        use_union_operator=member.use_union_operator,
        use_standard_collections=member.use_standard_collections,
    )


def _written_alias_values(
    references: Iterable[Reference],
    model_of: Callable[[Reference], object],
    own: Callable[[Reference], bool],
    binds: Callable[[str, Reference], bool],
) -> dict[int, DataType]:
    """Return the values a hint naming ``references`` writes in place of evaluated aliases, by their reference's ``id``.

    An alias whose value quotes a name (``_alias_quoted_names``) is its value at runtime, a string the hint would
    resolve where it is evaluated, not in the module of the alias: the hint writes the value with the names unquoted,
    through the aliases the value names the same way; an alias that writes ``Annotated`` is written whole, with its
    metadata (``_AliasAnnotatedValue``), so the hint keeps what the alias gives. ``model_of`` gives the model a
    reference names. An alias of the
    hint's own module (``own``) is kept, and so is one whose every quoted name the hint's module binds to the model the
    value names by it (``binds``), where the string resolves to that model. An alias whose value reaches a cycle of
    such aliases (``A = list["B"]``, ``B = list[A]``) is kept too: its value names an alias of the cycle again, whose
    quoted name no hint of another module resolves, so writing it would change the hint and fix nothing.
    """
    values: dict[int, DataType] = {}
    pending = list(references)
    while pending:
        if id(reference := pending.pop()) in values or own(reference):
            continue
        if (
            not (
                names := _alias_quoted_names(reference, model_of, value_row="first-argument", quoted=_quoted_text_name)
            )
            or all(binds(name, named) for name, named, _ in names)
            or (value := _evaluated_alias_value(model_of(reference), value_row="whole")) is None
        ):
            continue
        values[id(reference)] = value
        pending.extend(held for data_type in value.all_data_types if (held := data_type.reference) is not None)
    reached = {key: _aliases_reached(key, values) for key in values}
    cyclic = {key for key, keys in reached.items() if key in keys}
    return {key: value for key, value in values.items() if not (reached[key] | {key}) & cyclic}


def _aliases_reached(start: int, values: Mapping[int, DataType]) -> set[int]:
    """Return the aliases of ``values`` that the value of ``start`` names, directly or through their own values."""
    reached: set[int] = set()
    pending = [start]
    while pending:
        for nested in values[pending.pop()].all_data_types:
            if (reference := nested.reference) is not None and id(reference) in values and id(reference) not in reached:
                reached.add(id(reference))
                pending.append(id(reference))
    return reached


def _quoted_text_name(_alias: object, held: DataType) -> str | None:
    """Return the name ``held`` writes as quoted text (``is_quoted_text``), or None: the names quoted now."""
    if held.is_quoted_text and (text := held.alias):
        return text[1:-1]
    return None


def _alias_quoted_names(
    reference: Reference,
    model_of: Callable[[Reference], object],
    *,
    value_row: _AliasValueRow,
    quoted: Callable[[object, DataType], str | None],
) -> tuple[tuple[str, Reference, object], ...]:
    """Return the names the value of the evaluated ``TypeAlias`` a reference names holds as quoted text at runtime.

    An alias written ``Name: TypeAlias = value`` (``writes_evaluated_alias``) is its value at runtime, so a quoted name
    in it is a string that a hint naming the alias resolves where the hint is evaluated, not in the module of the alias.
    ``model_of`` gives the model a reference names; the value is the one it writes (``_evaluated_alias_value`` by
    ``value_row``), read with every type it holds and the values of the evaluated aliases those name, each alias once.
    ``quoted`` gives, for the alias model and a type its value holds, the name the type is written as a string, or None:
    the text quoted now (``_quoted_text_name``), or the name a module's order will quote. Each name comes with the
    reference of the type that quotes it, the model the alias's module binds to the name, and the alias whose value
    holds it: the alias the reference names or one its value reaches. Empty where the reference names no such alias or
    its value quotes no model. An alias's value holds no forward-reference string (the passes
    that write one prepare class fields and the deferred hints of ``TypeAliasType``), so its quoted text
    (``is_quoted_text``) of a model is a quoted name.
    """
    names: list[tuple[str, Reference, object]] = []
    seen: set[int] = set()
    pending: list[Reference | None] = [reference]
    while pending:
        if (current := pending.pop()) is None or id(current) in seen:
            continue
        seen.add(id(current))
        if (value := _evaluated_alias_value(alias := model_of(current), value_row=value_row)) is None:
            continue
        for held in value.all_data_types:
            if (name := quoted(alias, held)) is not None and (named := held.reference) is not None:
                names.append((name, named, alias))
            pending.append(held.reference)
    return tuple(names)


def _evaluated_alias_value(model: object, *, value_row: _AliasValueRow) -> DataType | None:
    """Return the value an evaluated ``TypeAlias`` writes, by ``value_row``; None for any other model.

    An alias that ``--reuse-model`` makes of a duplicate has no field and writes the alias it reuses, its base. An alias
    that holds null (``holds_null``) where its field's type does not admit None writes None around it (a nullable
    schema: ``Optional[list["Event"]]``): its value is a copy of the type that admits None. Row ``bare`` leaves out an
    alias whose field writes an annotation or a call around the value; row ``whole`` gives such an alias's whole value,
    as its field gives it (``DataModelFieldBase.alias_whole_value``).
    """
    if not getattr(model, "writes_evaluated_alias", False):
        return None
    if not (fields := getattr(model, "fields", ())[:1]):
        return next(iter(getattr(model, "base_classes", ())), None)
    field = fields[0]
    if value_row == "bare" and (field.needs_annotated_import or field.field):
        return None
    value = field.data_type
    if value_row == "whole" and (whole := field.alias_whole_value()) is not None:
        value = whole
    if value.admits_none or not getattr(model, "holds_null", False):
        return value
    return _copy_data_type(value, register_references=False, link_parents=False).model_copy(
        update={"is_optional": True}
    )


_ALL_DATA_TYPES_ATTR: Final = "all_data_types"
_DEFAULT_ALL_DATA_TYPES: Final = DataType.__dict__[_ALL_DATA_TYPES_ATTR]
_SCALAR_ATTRS: Final = ("_own_text", "_is_forward_reference", "adds_reference_null", "_names_nullable_target")
_SCALAR_DEFAULTS: Final = tuple(DataType.__dict__[attr] for attr in _SCALAR_ATTRS)


def _uses_default_attr(cls: type, owner: type, *attrs: str) -> bool:
    """Return whether ``cls`` inherits ``attrs`` from ``owner`` without overriding them."""
    owner_ns = owner.__dict__
    return all(getattr(cls, attr) is owner_ns[attr] for attr in attrs)


def _is_plain_leaf(data_type: DataType) -> bool:
    """Return whether ``data_type`` is a leaf node with unmodified ``all_data_types``."""
    return (
        type(data_type.data_types) is list
        and not data_type.data_types
        and data_type.dict_key is None
        and getattr(type(data_type), _ALL_DATA_TYPES_ATTR) is _DEFAULT_ALL_DATA_TYPES
    )


def _container_name(data_type: DataType, container: str) -> str | None:
    """Return the name the data type's container ``container`` is written as, or None when it is not in one.

    It is the class an ``x-python-type`` gives the data type (``given_container``), else the class of its slot.
    """
    if container not in WRITTEN_CONTAINERS or not getattr(data_type, CONTAINER_FLAGS[container]):
        return None
    written = written_container(container, data_type.given_container, generic=data_type.use_generic_container)
    return written.written.written(standard=data_type.use_standard_collections)


def _given_container_imports(*, standard: bool) -> dict[str, Import]:
    """Return the import of each class an ``x-python-type`` gives a container, by the name a type hint writes."""
    return {
        name: Import(from_=module, import_=name)
        for given in GIVEN_CONTAINERS.values()
        if (module := given.written.module_of(standard=standard)) is not None
        and (name := given.written.written(standard=standard))
    }


_CONTAINER_IMPORT_ORDER: Final = ("frozen_set", "mapping", "sequence", "list", "set", "dict")
_TYPING_CONTAINER_IMPORTS: Final = {
    **_given_container_imports(standard=False),
    **{
        import_.import_: import_
        for import_ in (IMPORT_FROZEN_SET, IMPORT_MAPPING, IMPORT_SEQUENCE, IMPORT_LIST, IMPORT_SET, IMPORT_DICT)
    },
}
_STANDARD_CONTAINER_IMPORTS: Final = {
    **_given_container_imports(standard=True),
    **{import_.import_: import_ for import_ in (IMPORT_ABC_MAPPING, IMPORT_ABC_SEQUENCE)},
}


def type_expr_of(data_type: DataType, *, base: bool = False) -> TypeExpr:
    """Return the expression of the data type's type hint, or with ``base`` that of its ``base_type_hint``.

    A data type whose class writes its own hint is a leaf written by that hint, as are such data types inside it.
    """
    data_type_class = type(data_type)
    if (
        data_type_class.base_type_hint is not DataType.base_type_hint
        if base
        else data_type_class.type_hint is not DataType.type_hint
    ):
        return TypeLeaf(node=data_type, base=base)
    return _build_type_expr(data_type, base=base)


def _build_type_expr(data_type: DataType, *, base: bool) -> TypeExpr:
    """Return the expression ``DataType.type_hint``, or with ``base`` ``DataType.base_type_hint``, writes.

    The base hint writes a constrained call as the base type the backend's ``_CONSTRAINED_TYPE_TO_BASE`` gives it, or
    as the type hint when it gives none.
    """
    if base and data_type.is_func and data_type.kwargs and (written := data_type._own_text):  # noqa: SLF001
        if (base_type := data_type._CONSTRAINED_TYPE_TO_BASE.get(written)) is None:  # noqa: SLF001
            return type_expr_of(data_type, base=False)
        return TypeApply(data_type, "base", (TypeLeaf(base_type),), base=True)
    form: TypeForm = "written"
    args: tuple[TypeExpr, ...] = ()
    if not data_type._own_text:  # noqa: SLF001
        members = data_type.data_types
        if data_type.is_tuple:
            count = data_type.tuple_item_count
            form = "tuple"
            items = members if count is None else members[:1]
            args = () if count == 0 else tuple(type_expr_of(item, base=base) for item in items)
        elif len(members) > 1:
            form, args = "union", tuple(type_expr_of(member, base=base) for member in members)
        elif members:
            form, args = "single", (type_expr_of(members[0], base=base),)
        elif data_type.enum_member_literals or data_type.literals:
            form = "literal"
        elif data_type.reference:
            form, args = "single", (RefLeaf(data_type),)
    if data_type not in GENERIC_CONTAINERS:
        return TypeApply(data_type, form, args, base=base)
    order = data_type._BASE_TYPE_HINT_CONTAINER_ORDER if base else data_type._TYPE_HINT_CONTAINER_ORDER  # noqa: SLF001
    for container in order:
        if (name := _container_name(data_type, container)) is not None:
            mapping = container in MAPPINGS.slots
            key = type_expr_of(data_type.dict_key, base=base) if mapping and data_type.dict_key else None
            given = given_container_of(data_type.given_container, container)
            return TypeApply(data_type, form, args, name, mapping, key, base, given is not None and given.variadic)
    return TypeApply(data_type, form, args, base=base)


def _hint_null(node: DataType, *, reference: bool = True, member_null: bool | None = None) -> NullSource | None:
    """Return why the hint of a type writes None: the type's own, its nullable model's, or its members' by their hints.

    The rule is ``rendered_nullability`` with the members answering by their hints (row
    ``legacy-member-null-from-hint-text``; ``DataType.admits_none`` is the row ``structure``): a union takes the None
    of a member whose hint strips it under the union's operator, unless a container that the hint writes holds the
    union. ``member_null`` is that answer of the hint ``_render_apply`` is writing, base hints included; without it
    the members' hints of ``type_hint`` are merged, when neither the type nor its model gives the None.
    ``reference`` False leaves the model's None out: the base type of a constrained call names no model, and imports
    collected without a hint pass that None on as the field's.
    """
    core = _nullability_core()
    own, ref_null = node.is_optional, reference and node.adds_reference_null
    if own or ref_null:
        return "own" if own else "reference"
    if member_null is False or (member_null is None and len(node.data_types) <= 1):
        return None
    return core.rendered_nullability(
        own=False,
        reference=False,
        member_nulls=_hint_member_nulls(node, core) if member_null is None else (member_null,),
    )


def _hint_member_nulls(node: DataType, core: ModuleType) -> Iterator[bool]:
    """Yield whether ``type_hint`` merges a None out of its members' hints, for a union that it writes in no container.

    ``type_hint`` writes every container but the tuple, which is no union (``_TYPE_HINT_CONTAINER_ORDER``).
    """
    if not node._own_text and node._takes_member_null(core):  # noqa: SLF001
        yield _merge_union_members(
            node, tuple(type_expr_of(member, base=False) for member in node.data_types)
        ).takes_null


@contextmanager
def _hints_in_one_string() -> Generator[None, None, None]:
    """Write the hints rendered inside as text that one string holds, such as the type of ``typing.cast``.

    The whole hint is a forward reference already, so it writes no string of its own: a name the module quotes as a
    forward reference (``DataType._is_quoted_reference``) is written by the name, and a type written as one
    forward-reference string (``DataType._is_forward_reference``) as its text, the names inside it unquoted already.
    """
    token = _HINTS_IN_ONE_STRING.set(True)
    try:
        yield
    finally:
        _HINTS_IN_ONE_STRING.reset(token)


def _quoted_reference_name(node: DataType) -> str | None:
    """Return the name of the model ``node`` names by that name quoted (``DataType._is_quoted_reference``), or None."""
    if (reference := node.reference) is not None and node.alias == f'"{reference.short_name}"':
        return reference.short_name
    return None


def _written_alias(node: DataType) -> str | None:
    """Return the alias ``node`` names its model by; inside one string, a quoted name unquoted.

    See ``_hints_in_one_string``.
    """
    if _HINTS_IN_ONE_STRING.get() and (name := _quoted_reference_name(node)) is not None:
        return name
    return node.alias


def render_type_expr(expr: TypeExpr, /) -> str:
    """Write a type expression, through the rendering hooks of the data types that it holds."""
    if isinstance(expr, TypeApply):
        return _render_apply(expr)[0]
    if isinstance(expr, RefLeaf):
        node = expr.node
        return node._get_wrapped_reference_type_hint(cast("Reference", node.reference).short_name)  # noqa: SLF001
    if (node := expr.node) is None:
        return expr.code
    return node.base_type_hint if expr.base else node.type_hint


def _render_apply(expr: TypeApply) -> tuple[str, NullSource | None]:
    """Write what one data type writes: its own text or its form, its container, its quotes, its None or its call.

    Return the text and why the hint writes None (``_hint_null``). The members' None is the one its union merged from
    their hints: a container that is written keeps it inside, and the name of an alias of None writes it already.
    """
    node = expr.node
    text = node._own_text  # noqa: SLF001
    member_null = merged_null = False
    if expr.form == "base":
        text = render_type_expr(expr.args[0])
    elif not text:
        text, member_null, merged_null = _render_form(expr)
    elif node.reference is not None and text == node.alias:
        text = node._get_wrapped_alias_type_hint(_written_alias(node) or text)  # noqa: SLF001
    elif (python_type := node.python_type) is not None and python_type.definitions and text == node.type:
        text = _python_type_text(node, python_type)
    if (container := expr.container) is not None:
        if member_null:
            text = node._optional_hint(text, use_union_operator=node.use_union_operator)  # noqa: SLF001
        member_null = merged_null = False
        if expr.mapping:
            key = STR if expr.key is None else render_type_expr(expr.key)
            text = subscript_text(container, (key, text or ANY)) if expr.key is not None or text else container
        elif text:
            text = subscript_text(container, (text, "...") if expr.variadic else (text,))
        else:
            text = container
    if not expr.base and node._is_forward_reference and not _HINTS_IN_ONE_STRING.get():  # noqa: SLF001
        text = stable_repr(text) if '"' in text or "\\" in text else f'"{text}"'
    null = _hint_null(node, reference=expr.form != "base", member_null=merged_null)
    if null is not None and (member_null or null != "member") and text != ANY:
        return node._optional_hint(text, use_union_operator=node.use_union_operator), null  # noqa: SLF001
    if not expr.base and node.is_func and node.kwargs:
        return call_text(text, (keyword_argument(k, represent_python_value(v)) for k, v in node.kwargs.items())), null
    return text, null


def _python_type_text(node: DataType, python_type: BoundPythonType) -> str:
    """Write the Python type of ``node`` with each name of a definition as the type naming its model names the model.

    That type is the member of ``node`` at the position of the definition (``BoundPythonType.definitions``): its alias
    where the module names the model by one (``catalog.Line`` of a module import), else the model's class name.
    """
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        PythonTypeName,
        PythonTypeOpaqueText,
        render_python_type_expr,
        rewrite_python_type_expr,
    )

    written = {
        name: _written_alias(member) or (member.reference.short_name if member.reference else member.type_hint)
        for (name, _), member in zip(python_type.definitions, node.data_types, strict=True)
    }

    def leaf(expression: PythonTypeExpr) -> PythonTypeExpr:
        if isinstance(expression, PythonTypeName) and (name := written.get(expression.value)) is not None:
            return PythonTypeOpaqueText(name)
        return expression

    return render_python_type_expr(rewrite_python_type_expr(python_type.expression, leaf))


def _render_form(expr: TypeApply) -> tuple[str, bool, bool]:
    """Write the form of a data type without text of its own, and whether a union takes the None of its members.

    The last item tells whether the members the union merges hold a None, before an alias of None takes it.
    """
    node = expr.node
    text = ""
    member_null = merged_null = False
    match expr.form:
        case "tuple":
            tuple_type = SLOT_CLASSES["tuple"].written(standard=node.use_standard_collections)
            if (count := node.tuple_item_count) is not None:
                items: Iterable[str] = repeat((render_type_expr(expr.args[0]) or ANY) if expr.args else ANY, count)
            else:
                items = (render_type_expr(item) or ANY for item in expr.args)
            text = subscript_text(tuple_type, items)
        case "union":
            text, member_null, merged_null = _render_union(node, expr.args, discriminated=not expr.base)
        case "single":
            text = render_type_expr(expr.args[0])
        case "literal":
            parts = (
                [
                    *(f"{enum_class}.{member}" for enum_class, member in node.enum_member_literals),
                    *map(stable_repr, node.enum_member_tag_values),
                ]
                if node.enum_member_literals
                else [stable_repr(literal) for literal in node.literals]
            )
            text = subscript_text(node._literal_name, parts)  # noqa: SLF001
    return text, member_null, merged_null


def _render_union(node: DataType, members: tuple[TypeExpr, ...], *, discriminated: bool) -> tuple[str, bool, bool]:
    """Write a union of member hints, each once, and whether it takes the None of its members, which it writes no more.

    A union that keeps its member order compares the hints as written and takes no None from them. The last item tells
    whether the merged members hold a None, before an alias of None takes it (``_drop_none_after_none_alias``).
    """
    if node.preserve_union_member_order:
        union = _union_core()
        merged = union.merge_members(union.WrittenMember(hint, hint) for hint in _union_member_hints(members) if hint)
    else:
        merged = _merge_union_members(node, members)
    kept, takes_null = merged.kept, merged.takes_null
    merged_null = takes_null
    if node.use_union_operator:
        kept, takes_null = _drop_none_after_none_alias(members, kept, takes_null=takes_null)
    if not kept:
        text = ANY
    elif len(kept) == 1:
        text = kept[0]
    else:
        text = _union_core().join_union(kept, union_operator=node.use_union_operator)
        if (memo := PARSE_MEMO.get()) is not None:
            memo.keep_union_members(NodeKey(id(node)), node, text, kept)
    if discriminated and (discriminator := node.discriminator):
        text = node._wrap_discriminator_type_hint(text, discriminator)  # noqa: SLF001
    return text, takes_null, merged_null


def _drop_none_after_none_alias(
    members: tuple[TypeExpr, ...], kept: tuple[str, ...], *, takes_null: bool
) -> tuple[tuple[str, ...], bool]:
    """Drop the None that follows the name of an alias of None, which ``|`` cannot join: the alias is None already.

    The names are those of the members that are such aliases; the None is a member written as ``None``, a second such
    name, or the None the union takes over from its members, which a union of that name alone writes no more.
    """
    names = {render_type_expr(member) for member in members if member.node is not None and member.node.names_none_alias}
    if not names:
        return kept, takes_null
    none_valued = {*names, NONE}
    if len(kept) > 1 and kept[0] in none_valued and kept[1] in none_valued:
        kept = (kept[0], *(hint for hint in kept[1:] if hint not in none_valued))
    return kept, takes_null and not (len(kept) == 1 and kept[0] in names)


def _merge_union_members(node: DataType, members: tuple[TypeExpr, ...]) -> MergedMembers[str]:
    """Merge the hints of the union members, taking the None out of each hint that strips it."""
    union = _union_core()
    return union.merge_members(
        union.WrittenMember(
            hint,
            kept := NONE
            if (null := hint == NONE)
            else _remove_none_from_union(hint, use_union_operator=node.use_union_operator),
            null=null,
            strips_null=kept != hint,
        )
        for hint in _union_member_hints(members)
        if hint
    )


def _union_member_hints(members: tuple[TypeExpr, ...]) -> list[str]:
    """Return the hints of union members, spreading a member union that renders as a plain union.

    A member's rendering keeps the hints it joins in the parse's memo, or outside a parse in the rendering's own.
    """
    if (memo := PARSE_MEMO.get()) is not None:
        return _spread_union_member_hints(memo, members)
    with rendering_memo() as memo:
        return _spread_union_member_hints(memo, members)


def _spread_union_member_hints(memo: ParseMemo, members: tuple[TypeExpr, ...]) -> list[str]:
    hints: list[str] = []
    for member in members:
        hint = render_type_expr(member)
        node = cast("DataType", member.node)
        if spread := memo.union_members(NodeKey(id(node)), node, hint):
            hints.extend(spread)
        else:
            hints.append(hint)
    return hints


class EmptyDataType(DataType):
    """A DataType placeholder for empty or unresolved types."""


class Types(Enum):
    """Standard type identifiers for schema type mapping."""

    integer = auto()
    int32 = auto()
    int64 = auto()
    number = auto()
    float = auto()
    double = auto()
    decimal = auto()
    time = auto()
    string = auto()
    byte = auto()
    binary = auto()
    date = auto()
    date_time = auto()
    date_time_local = auto()
    time_local = auto()
    timedelta = auto()
    password = auto()
    path = auto()
    email = auto()
    uuid = auto()
    uuid1 = auto()
    uuid2 = auto()
    uuid3 = auto()
    uuid4 = auto()
    uuid5 = auto()
    ulid = auto()
    uri = auto()
    hostname = auto()
    ipv4 = auto()
    ipv4_network = auto()
    ipv6 = auto()
    ipv6_network = auto()
    boolean = auto()
    object = auto()
    null = auto()
    array = auto()
    any = auto()
    uuid6 = auto()
    uuid7 = auto()
    uuid8 = auto()


_object_new = object.__new__
_object_setattr = object.__setattr__
_LINKED_FIELDS: Final[frozenset[str]] = frozenset({"data_types", "dict_key", "reference"})
_ValidLayout: TypeAlias = "tuple[dict[str, Any], tuple[tuple[str, Callable[[], Any]], ...], bool, bool]"
_CONTEXT_LAYOUTS: dict[type[DataType], _ValidLayout] = {}
"""The default state, default factories and extra/private kinds of each context class over ``DataType``."""


def _valid_layout(context_data_type: type[DataType]) -> _ValidLayout:
    """Return the state of a validated default object of a context class and its default factories."""
    prototype = context_data_type()
    factories = tuple(
        (name, cast("Callable[[], Any]", field.default_factory))
        for name, field in context_data_type.model_fields.items()
        if field.default_factory is not None
    )
    return (
        prototype.__dict__,
        factories,
        prototype.__pydantic_extra__ is not None,
        prototype.__pydantic_private__ is not None,
    )


def _build_valid(cls: type[DataTypeT], layout: _ValidLayout, values: dict[str, Any]) -> DataTypeT:
    """Build ``cls(**values)`` from values with their validated types, leaving the parts unlinked."""
    defaults, factories, has_extra, has_private = layout
    state = defaults.copy()
    for name, factory in factories:
        state[name] = factory()
    state.update(values)
    data_type = _object_new(cls)
    _object_setattr(data_type, "__dict__", state)
    _object_setattr(data_type, "__pydantic_fields_set__", set(values))
    _object_setattr(data_type, "__pydantic_extra__", {} if has_extra else None)
    _object_setattr(data_type, "__pydantic_private__", {} if has_private else None)
    return data_type


def _link_parts(data_type: DataType) -> None:
    """Fold an optional ``Any`` union member of ``data_type`` into ``is_optional`` and link its parts to it."""
    if len(data_type.data_types) > 1:
        union = _union_core()
        plan = union.assemble_union(
            tuple(
                union.MemberFacts(is_any=type_.type == ANY, null=type_.is_optional) for type_ in data_type.data_types
            ),
            union.CONSTRUCTED,
        )
        if plan.rule == "optional-any-to-null":
            data_type.is_optional = True
            data_type.data_types = [data_type.data_types[index] for index in plan.members]

    for child in type_children(data_type):
        if child.reference or child.data_types:
            child.parent = data_type

    if data_type.reference:
        add_child(data_type.reference, data_type)


def _valid_data_type(cls: type[DataTypeT], **values: Any) -> DataTypeT:
    """Return what ``cls(**values)`` returns, without validating values that already have their validated types.

    Each call builds a fresh object; classes other than the context classes over ``DataType`` validate as usual.
    """
    if (layout := _CONTEXT_LAYOUTS.get(cls)) is None:
        return cls(**values)
    data_type = _build_valid(cls, layout, values)
    if not _LINKED_FIELDS.isdisjoint(values):
        _link_parts(data_type)
    return data_type


def _valid_import_type(
    cls: type[DataTypeT],
    import_: Import,
    *,
    strict: bool = False,
    kwargs: dict[str, Any] | None = None,
) -> DataTypeT:
    """Return what ``cls.from_import`` returns for these arguments, without validating valid arguments again."""
    if (layout := _CONTEXT_LAYOUTS.get(cls)) is None:
        return cls.from_import(import_, strict=strict, kwargs=kwargs)
    return _build_valid(
        cls,
        layout,
        {
            "type": import_.import_,
            "import_": import_,
            "is_optional": False,
            "is_dict": False,
            "is_list": False,
            "is_set": False,
            "is_func": bool(kwargs),
            "is_custom_type": False,
            "strict": strict,
            "kwargs": kwargs,
        },
    )


@final
class UntypedValue(NamedTuple):
    """The type --untyped-value-type writes the untyped values as: its name and the import it needs, if any."""

    name: str
    import_: Import | None

    @classmethod
    def from_option(cls, value: str) -> UntypedValue:
        """Read a value of --untyped-value-type: ``Any``, ``object`` or a dotted import path the models import."""
        match value:
            case "Any":
                return cls(ANY, IMPORT_ANY)
            case "object":
                return cls("object", None)
        import_ = Import.from_full_path(value)
        return cls(import_.import_, import_)


def writes_object_for_untyped_items(use_object_type: bool, untyped_value: UntypedValue | None) -> bool:  # noqa: FBT001
    """Whether the values and items of objects and arrays without types are ``object``: under --use-object-type.

    --untyped-value-type takes precedence: it gives them the type of every untyped value.
    """
    return use_object_type and untyped_value is None


def untyped_value_data_type(cls: type[DataTypeT], untyped_value: UntypedValue | None) -> DataTypeT:
    """Return the type of a value the schema leaves untyped: ``Any``, or under --untyped-value-type that type.

    The type stays ``Any`` for every decision that reads it, as without the option; it writes the name and needs the
    import of the type the option gives.
    """
    data_type = _valid_import_type(cls, IMPORT_ANY)
    if untyped_value is not None:
        data_type.import_ = untyped_value.import_
        data_type.__dict__[_UNTYPED_VALUE_DATA_TYPE_KEY] = untyped_value.name
    return data_type


def written_type_name(data_type: DataType) -> str | None:
    """Return the name of the type a type without an import writes: its type, or the --untyped-value-type name.

    An untyped value keeps the type ``Any`` for every decision and writes the name the option gives
    (``untyped_value_data_type``), such as ``object``.
    """
    return data_type.__dict__.get(_UNTYPED_VALUE_DATA_TYPE_KEY) or data_type.type


@cache
def _create_context_data_type(
    model_name: str,
    base: type[DataType],
    python_version: PythonVersion,
    *,
    use_standard_collections: bool,
    use_generic_container: bool,
    use_union_operator: bool,
    treat_dot_as_module: bool | None,
    use_serialize_as_any: bool,
) -> type[DataType]:
    """Create or reuse a DataType subclass with context-specific defaults.

    Building a pydantic model class is expensive; the class is fully determined
    by its arguments, so identical configurations share one class.
    """
    context_data_type: type[DataType] = create_model(
        model_name,
        python_version=(PythonVersion, python_version),
        use_standard_collections=(bool, use_standard_collections),
        use_generic_container=(bool, use_generic_container),
        use_union_operator=(bool, use_union_operator),
        treat_dot_as_module=(bool, treat_dot_as_module),
        use_serialize_as_any=(bool, use_serialize_as_any),
        __base__=base,
    )
    from datamodel_code_generator.model import _rebuild_model_with_datamodel_namespace  # noqa: PLC0415

    _rebuild_model_with_datamodel_namespace(context_data_type)
    if base is DataType:
        _CONTEXT_LAYOUTS[context_data_type] = _valid_layout(context_data_type)
    return context_data_type


NUMBER_KEYWORDS: frozenset[str] = _applicability.NUMBER_KEYWORDS
NUMBER_BOUND_KEYWORDS: frozenset[str] = _applicability.NUMBER_BOUND_KEYWORDS
LENGTH_KEYWORDS: frozenset[str] = _applicability.LENGTH_KEYWORDS
STRING_KEYWORDS: frozenset[str] = _applicability.STRING_KEYWORDS
ARRAY_KEYWORDS: frozenset[str] = _applicability.ARRAY_KEYWORDS
SEQUENCE_KEYWORDS: frozenset[str] = _applicability.SEQUENCE_KEYWORDS
TYPE_DEPENDENT_KEYWORDS: frozenset[str] = _applicability.TYPE_DEPENDENT_KEYWORDS
_CONSTRAINT_OPTION_GETTER: Final = _attrgetter(*(field.name for field in fields(_applicability.ConstraintOptions)))
"""Reader for the options of the constraint table, which the type manager holds under the same names."""
_UNION_PATHS: frozenset[str] = frozenset({"typing.Union", "typing.Optional", UNION, OPTIONAL})
_QUALIFIER_PATHS: frozenset[str] = frozenset({"typing.Annotated", "typing.Final", IMPORT_ANNOTATED.import_, "Final"})
_LITERAL_VALUE_TYPE_PATHS: Mapping[type, str] = MappingProxyType({
    str: "str",
    bytes: "bytes",
    int: "int",
    float: "float",
    bool: "bool",
})
_STANDARD_CLASS_PATHS: Mapping[str, str] = MappingProxyType({
    "typing.Text": "str",
    "typing.List": "list",
    "typing.Tuple": "tuple",
    "typing.Set": "set",
    "typing.FrozenSet": "frozenset",
    "typing.AbstractSet": "frozenset",
    "collections.abc.Set": "frozenset",
    "typing.Deque": "collections.deque",
    **{f"typing.{name}": f"collections.abc.{name}" for name in ("Sized", "Iterable", "Generator", "ByteString")},
    **{
        f"{module}.{name}": path
        for module in ("typing", "collections.abc")
        for name, path in (
            ("Sequence", "list"),
            ("MutableSequence", "list"),
            ("Collection", "list"),
            ("MutableSet", "set"),
        )
    },
})


def _standard_type_path(path: str, target_version: tuple[int, int]) -> str:
    """Return the path that classifies a type: unprefixed builtins, typing_extensions as typing, resolved aliases."""
    path = path.removeprefix("builtins.")
    if path.startswith("typing_extensions."):
        from datamodel_code_generator._python_type_import_registry import (  # noqa: PLC0415
            is_known_python_type_path,
        )

        if is_known_python_type_path(
            typing_path := f"typing.{path.removeprefix('typing_extensions.')}", target_version
        ):
            path = typing_path
    return _STANDARD_CLASS_PATHS.get(path, path)


def _annotation_base_path(expression: PythonTypeExpr, target_version: tuple[int, int]) -> tuple[PythonTypeExpr, str]:
    """Return the base of an annotation, the type it subscripts or itself, and the path that classifies that base."""
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        PythonTypeBoundName,
        PythonTypeSubscript,
        iter_python_type_expr_qualified_names,
        python_type_expr_base_name,
    )

    base = expression.base if isinstance(expression, PythonTypeSubscript) else expression
    return base, _standard_type_path(
        dotted_name(base.import_from, base.import_name)
        if isinstance(base, PythonTypeBoundName) and base.import_from
        else next(iter_python_type_expr_qualified_names(base), "") or python_type_expr_base_name(base),
        target_version,
    )


def _annotation_members(
    expression: PythonTypeExpr, target_version: tuple[int, int], *, unions_take: bool
) -> tuple[PythonTypeExpr, str, tuple[PythonTypeExpr, ...] | None]:
    """Return the base, the classifying path and the members whose keywords an annotation takes, or None for no members.

    The base and the path are those of ``_annotation_base_path``; an annotation that takes its own keywords has no
    members. A union takes what every member other than ``None`` takes, none where the output's unions take none
    (``unions_take``, ``ANNOTATION_UNIONS_TAKE_CONSTRAINTS``), and Annotated or Final what the type it qualifies takes.
    """
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        PythonTypeUnion,
        python_type_expr_arguments,
        python_type_expr_base_name,
    )

    base, path = _annotation_base_path(expression, target_version)
    if isinstance(expression, PythonTypeUnion) or (base is not expression and path in _UNION_PATHS):
        if not unions_take:
            return base, path, ()
        return (
            base,
            path,
            tuple(
                member
                for member in python_type_expr_arguments(expression)
                if python_type_expr_base_name(member) != NONE
            ),
        )
    if base is not expression and path in _QUALIFIER_PATHS:
        return base, path, python_type_expr_arguments(expression)[:1]
    return base, path, None


def _key_count_keywords(
    manager: DataTypeManager, expression: PythonTypeExpr, target_version: tuple[int, int]
) -> frozenset[str]:
    """Return the keywords an annotation takes as the property counts of a map, with the option's mapping classes.

    A class of ``OPTION_MAPPING_CLASS_PATHS`` takes the lengths, any other what ``type_constraint_keywords`` gives it;
    a union and a qualifier take what their members take (``_annotation_members``), as ``constraint_keywords`` does.
    """
    _, path, members = _annotation_members(
        expression, target_version, unions_take=manager.ANNOTATION_UNIONS_TAKE_CONSTRAINTS
    )
    if members is not None:
        return _applicability.member_keywords(
            (_key_count_keywords(manager, member, target_version) for member in members), number_values=False
        )
    if path in manager.OPTION_MAPPING_CLASS_PATHS:
        return _applicability.LENGTH_KEYWORDS
    return manager.type_constraint_keywords(path, target_version, counts_keys=True)


def _counts_keys_of(manager: DataTypeManager, data_type: DataType) -> bool:
    """Return whether the output counts the keys of the class of an x-python-type: an object's counts apply to it.

    The annotation the type records decides (``_key_count_keywords``), not the models of the definitions it names, so a
    mapping of models counts its keys as a mapping of other values does.
    """
    return (
        data_type.python_type is not None
        and _key_count_keywords(manager, data_type.python_type.expression, manager.python_version.version_key)
        == _applicability.LENGTH_KEYWORDS
    )


def _qualified_type_path(expression: PythonTypeExpr, target_version: tuple[int, int]) -> str:
    """Return the path that classifies the type an annotation names, that of the type Annotated or Final qualifies."""
    _, path, members = _annotation_members(expression, target_version, unions_take=False)
    if path not in _QUALIFIER_PATHS or not members:
        return path
    return _qualified_type_path(members[0], target_version)


@cache
def _import_paths(module: ModuleType) -> frozenset[str]:
    """Return the import path of every type or name a generator imports module declares (a module import names none)."""
    return frozenset(
        _import_path(import_) for import_ in vars(module).values() if isinstance(import_, Import) and import_.from_
    )


def _type_manager_writes_import(path: str, known_imports: Iterable[ModuleType]) -> bool:
    """Return whether a type manager writes the import of the type at ``path`` itself, naming no class of the user's.

    It does for no path and for a path that a module of its ``known_imports`` (``DataTypeManager.KNOWN_TYPE_IMPORTS``)
    declares.
    """
    return not path or any(path in _import_paths(module) for module in known_imports)


def _leaf_type_path(data_type: DataType) -> str:
    """Return the path that names the class of a type no annotation types: the path its import names, else its name."""
    return _import_path(import_) if (import_ := data_type.import_) and import_.from_ else data_type.type or ""


def _imported_type_paths(data_type: DataType) -> Iterator[str]:
    """Yield the path of every type that a type and its members import, as a type or inside an annotation."""
    for nested in data_type.all_data_types:
        for import_ in (nested.import_, *(nested.python_type.imports if nested.python_type else ())):
            if import_ is not None and import_.from_:
                yield _import_path(import_)


def _field_constraint_keywords(
    manager: DataTypeManager, data_type: DataType, target_version: tuple[int, int]
) -> frozenset[str]:
    """Return the keywords a field of an emitted type keeps as its own constraints in the output of ``manager``.

    These are the keywords the type takes (``DataTypeManager.constraint_keywords``) and, row
    ``legacy-anyurl-keeps-string-keywords`` (``declared_string_keywords_taken``), every string keyword where the type
    or a member names ``AnyUrl``.
    """
    return _applicability.declared_string_keywords_taken(
        manager.constraint_keywords(data_type, target_version), _imported_type_paths(data_type)
    )


def _known_type_path(path: str, target_version: tuple[int, int], known_imports: Iterable[ModuleType]) -> bool:
    """Return whether the generator knows the type at a classifying path.

    It does for a type its type manager writes the import of itself (``_type_manager_writes_import``), a Python
    builtin and a standard-library type of the import registry that the target has.
    """
    from datamodel_code_generator._python_type_import_registry import is_known_python_type_path  # noqa: PLC0415

    return _type_manager_writes_import(path, known_imports) or is_known_python_type_path(path, target_version)


def _standard_library_path(path: str, target_version: tuple[int, int]) -> bool:
    """Return whether ``path`` names a class of a standard-library module of the target (``module.Class``)."""
    module, dot, _ = path.partition(".")
    return bool(dot) and module in target_stdlib_module_names(target_version)


def _copied_node(data_type: DataType) -> DataType:
    """Copy one node of a DataType tree with lists and ``kwargs`` of its own and the private state of the original.

    The copy still holds the original's parent, members and dict key; every other value it shares is immutable or
    shared on purpose (the Reference, the imports and the bound Python type).
    """
    copied = data_type.model_copy()
    copied.children = []
    copied.literals = list(data_type.literals)
    copied.enum_member_literals = list(data_type.enum_member_literals)
    if (kwargs := data_type.kwargs) is not None:
        copied.kwargs = deepcopy(kwargs)
    return copied


def _copy_data_type(
    data_type: DataType,
    *,
    register_references: bool = True,
    link_parents: bool = True,
    replacements: Mapping[int, DataType] | None = None,
) -> DataType:
    """Copy a DataType tree without detaching its model references.

    The copy has no parent; ``link_parents`` makes each nested copy the parent of the copies it holds, and
    ``register_references`` registers every copy with the reference it names. ``replacements`` gives, by the ``id`` of
    a node of the tree, the node the copy holds in its place.
    """
    if replacements and (replacement := replacements.get(id(data_type))) is not None:
        return replacement
    copied = _copied_node(data_type)
    copied.parent = None
    copied.data_types = [
        _copy_data_type(
            child, register_references=register_references, link_parents=link_parents, replacements=replacements
        )
        for child in data_type.data_types
    ]
    if (dict_key := data_type.dict_key) is not None:
        copied.dict_key = _copy_data_type(
            dict_key, register_references=register_references, link_parents=link_parents, replacements=replacements
        )
    if link_parents:
        link_members(copied)
    if register_references:
        copied.register_reference()
    return copied


def _with_type_origin(data_type: DataType, location: SchemaLocation | None) -> DataType:
    """Record that ``data_type``, and each node it holds that no nested build recorded, is built at ``location``.

    A record a nested build made first is kept, with the nodes beneath it: they came from that build's schema
    (TYPE_ORIGIN, ``reference.py:type_origin_of``).
    """
    if location is None:
        return data_type
    pending = [data_type]
    while pending:
        if TYPE_ORIGIN_KEY in (node := pending.pop()).__dict__:
            continue
        node.__dict__[TYPE_ORIGIN_KEY] = location
        pending.extend(type_children(node))
    return data_type


def _with_binary_content(data_type: DataType) -> DataType:
    """Record on ``data_type`` that the parser reads the string it is built for as raw octets (BINARY_CONTENT)."""
    data_type.__dict__[BINARY_CONTENT_KEY] = True
    return data_type


def _with_json_number(data_type: DataType) -> DataType:
    """Record on ``data_type`` that the parser builds it for an ``integer`` or ``number`` schema (JSON_NUMBER)."""
    data_type.__dict__[_JSON_NUMBER_KEY] = True
    return data_type


def _with_enum_literal(data_type: DataType) -> DataType:
    """Record on ``data_type`` that it is the ``Literal`` of the values of an ``enum`` (ENUM_LITERAL)."""
    data_type.__dict__[ENUM_LITERAL_KEY] = True
    return data_type


def _with_subtype_ref(data_type: DataType, ref: str) -> DataType:
    """Record on ``data_type`` the ``$ref`` of the subtype it stands for, which --distribute-allof-over-unions reads."""
    data_type.__dict__[SUBTYPE_REF_KEY] = ref
    return data_type


def _with_class_keywords(data_type: DataType, keywords: Iterable[str]) -> DataType:
    """Record on ``data_type`` the keywords beside the class it names, counts as lengths (CLASS_KEYWORDS)."""
    data_type.__dict__[_applicability.CLASS_KEYWORDS_KEY] = frozenset(map(_applicability.length_reading, keywords))
    return data_type


def _with_unique_items(data_type: DataType, *, unique_items: bool | None) -> DataType:
    """Record on ``data_type`` that the schema it is built from declares ``uniqueItems: true`` (UNIQUE_ITEMS)."""
    if unique_items is True:
        data_type.__dict__[UNIQUE_ITEMS_KEY] = True
    return data_type


def _is_plain_none(data_type: DataType) -> bool:
    """Return whether a type is the type None with no members of its own, the None that a union member adds."""
    return data_type.type == NONE and not data_type.data_types


def _value_members(data_type: DataType) -> Iterator[DataType]:
    """Yield the types a value of a type validates as: each member of its union, through types that write only members.

    The plain None of a union is left out.
    """
    if data_type._writes_nothing_of_its_own and data_type.data_types:  # noqa: SLF001
        for member in data_type.data_types:
            yield from _value_members(member)
    elif not _is_plain_none(data_type):
        yield data_type


def _is_value_literal(data_type: DataType) -> bool:
    """Return whether a type is the ``Literal`` of the values of a const or an enum."""
    return bool(data_type.literals) and not data_type.type and data_type.import_ is None


class DataTypeManager(ABC):
    """Abstract base class for managing type mappings in code generation.

    Subclasses implement get_data_type() to map schema types to DataType objects.
    """

    HOSTNAME_REGEX: ClassVar[str] = (
        r"^(([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])\.)*"
        r"([A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9\-]{0,61}[A-Za-z0-9])$"
    )
    omit_redundant_constraints: bool = False
    read_length_keywords_by_type: bool = False
    read_msgspec_union_bounds_exactly: bool = False
    keep_string_keywords_beside_formats: bool = False
    use_decimal_in_field_forms: bool = False
    use_encoded_str_for_constrained_base64: bool = False
    use_msgspec_meta_for_map_keys: bool = False
    use_strict_str_for_base64: bool = False
    _UNDECODED_STANDARD_PRIMITIVE_TYPES: ClassVar[frozenset[Types]] = frozenset()
    """The formats whose class ``--use-standard-primitive-types`` writes and the output cannot decode."""
    WRITES_ENCODED_STR: ClassVar[bool] = False
    """Whether the output writes a string decoded from base64 text with its constraints in front of the decoding."""
    FORMAT_KEYWORD_FORMS: ClassVar[Mapping[str, _applicability.FormatKeywordForm]] = (
        _applicability.BASE_OUTPUT.format_keyword_forms
    )
    """How the output keeps the string keywords beside a format it writes as a class no ``con*`` call constrains."""
    CONSTRAINED_TYPE_CONSUMED_KEYS: ClassVar[dict[str, tuple[str, ...]]] = dict(
        _applicability.BASE_OUTPUT.zero_bound_classes
    )
    SUPPORTS_ANNOTATED_CONSTRAINTS: ClassVar[bool] = False
    ANNOTATED_CONSTRAINTS_CONTEXT: ClassVar[object | None] = None
    DEFAULT_VALUE_DESCRIPTORS: ClassVar[Mapping[tuple[str | None, str], DefaultValueDescriptor]] = MappingProxyType({})
    STRICT_DEFAULT_VALUE_RECIPES: ClassVar[Mapping[tuple[str | None, str], DefaultValueRecipe]] = MappingProxyType({})
    """The recipes of the strict types, by import, whose JSON value strict mode refuses as the Python input of a
    validated default (bytes, date, time and datetime); ``Decimal`` has its recipe in ``DEFAULT_VALUE_DESCRIPTORS``."""
    CONSTRAINT_KEYWORDS: ClassVar[Mapping[str, frozenset[str]]] = _applicability.BASE_OUTPUT.type_keywords
    KNOWN_TYPE_IMPORTS: ClassVar[tuple[ModuleType, ...]] = (generator_imports,)
    NUMBER_VALUE_TYPES: ClassVar[frozenset[str]] = _applicability.BASE_OUTPUT.number_value_types
    """Known types that a number is a value of, which check the number keywords of a number schema on it."""
    TARGET_NUMBER_KEYWORDS: ClassVar[Mapping[str, tuple[PydanticConstruct, frozenset[str]]]] = (
        _applicability.BASE_OUTPUT.target_number_keywords
    )
    """Number keywords a type takes once the target version of the output model has a construct, by the type's path."""
    _TARGET_TYPE_FALLBACKS: ClassVar[Mapping[Types, tuple[PydanticConstruct, Import]]] = MappingProxyType({})
    """The import a type of the type map takes where the target Pydantic version lacks the construct it needs."""
    ANNOTATION_UNIONS_TAKE_CONSTRAINTS: ClassVar[bool] = _applicability.BASE_OUTPUT.annotation_unions_take
    FIXED_TUPLES_TAKE_LENGTH: ClassVar[bool] = _applicability.BASE_OUTPUT.fixed_tuples_take_length
    LITERALS_TAKE_CONSTRAINTS: ClassVar[bool] = _applicability.BASE_OUTPUT.literals_take
    REFUSED_LITERAL_TYPES: ClassVar[tuple[type, ...]] = _applicability.BASE_OUTPUT.refused_literal_types
    MAPPING_CLASS_PATHS: ClassVar[frozenset[str]] = _applicability.BASE_OUTPUT.mapping_classes
    """The classes, by their classifying path, whose length counts their keys and on which the output checks one."""
    OPTION_MAPPING_CLASS_PATHS: ClassVar[frozenset[str]] = _applicability.BASE_OUTPUT.option_mapping_classes
    REGEX_ENGINES: ClassVar[frozenset[str]] = _applicability.BASE_OUTPUT.regex_engines
    """The regex engines the models compile a schema's ``pattern`` on (``_regex_syntax.read_pattern``)."""
    _WRITES_CONSTRAINED_TYPES: ClassVar[bool] = _applicability.BASE_OUTPUT.writes_constrained_types
    """Whether the type manager writes scalar constraints into ``con*`` types (``OutputKeywords``)."""
    _LISTS_STANDARD_TYPES: ClassVar[bool] = _applicability.BASE_OUTPUT.lists_standard_types
    """Whether a standard-library class ``CONSTRAINT_KEYWORDS`` does not list takes none (``OutputKeywords``)."""
    WRITES_UNTYPED_VALUE_TYPE: ClassVar[bool] = True
    """Whether the output writes the untyped values as the type --untyped-value-type gives; else they stay ``Any``."""
    type_map: dict[Types, DataType]
    """The type of each schema type and format, which the type managers of the outputs build."""

    def __init__(  # noqa: PLR0917
        self,
        python_version: PythonVersion = PythonVersionMin,
        use_standard_collections: bool = False,  # noqa: FBT001, FBT002
        use_generic_container_types: bool = False,  # noqa: FBT001, FBT002
        strict_types: Sequence[StrictTypes] | None = None,
        use_non_positive_negative_number_constrained_types: bool = False,  # noqa: FBT001, FBT002
        use_decimal_for_multiple_of: bool = False,  # noqa: FBT001, FBT002
        use_union_operator: bool = False,  # noqa: FBT001, FBT002
        use_pendulum: bool = False,  # noqa: FBT001, FBT002
        use_standard_primitive_types: bool = False,  # noqa: FBT001, FBT002, ARG002
        use_object_type: bool = False,  # noqa: FBT001, FBT002
        target_datetime_class: DatetimeClassType | None = None,
        target_date_class: DateClassType | None = None,
        treat_dot_as_module: bool | None = None,  # noqa: FBT001
        use_serialize_as_any: bool = False,  # noqa: FBT001, FBT002
    ) -> None:
        """Initialize DataTypeManager with code generation options."""
        self.python_version = python_version
        self.use_standard_collections: bool = use_standard_collections
        self.use_generic_container_types: bool = use_generic_container_types
        self.strict_types: Sequence[StrictTypes] = strict_types or ()
        self.use_non_positive_negative_number_constrained_types: bool = (
            use_non_positive_negative_number_constrained_types
        )
        self.use_decimal_for_multiple_of: bool = use_decimal_for_multiple_of
        self.use_union_operator: bool = use_union_operator
        self.use_pendulum: bool = use_pendulum
        self.use_object_type: bool = use_object_type
        self.target_datetime_class: DatetimeClassType | None = target_datetime_class
        self.target_date_class: DateClassType | None = target_date_class
        self.treat_dot_as_module: bool = treat_dot_as_module or False
        self.use_serialize_as_any: bool = use_serialize_as_any
        self.untyped_value: UntypedValue | None = None

        self.data_type: type[DataType] = _create_context_data_type(
            "ContextDataType",
            DataType,
            python_version,
            use_standard_collections=use_standard_collections,
            use_generic_container=use_generic_container_types,
            use_union_operator=use_union_operator,
            treat_dot_as_module=treat_dot_as_module,
            use_serialize_as_any=use_serialize_as_any,
        )

    def _context_class(self, name: str, base: type[DataType]) -> type[DataType]:
        """Return the context class ``name`` over ``base`` with the six context options of this manager."""
        return _create_context_data_type(
            name,
            base,
            self.python_version,
            use_standard_collections=self.use_standard_collections,
            use_generic_container=self.use_generic_container_types,
            use_union_operator=self.use_union_operator,
            treat_dot_as_module=self.treat_dot_as_module,
            use_serialize_as_any=self.use_serialize_as_any,
        )

    def use_untyped_value_type(self, untyped_value_type: str | None) -> None:
        """Write the untyped values as the type --untyped-value-type gives, unless the output keeps ``Any``.

        The untyped value of the type map, and the values and items of objects and arrays without types, which it
        gives also under --use-object-type, become that type (``untyped_value_data_type``). The option is set after
        construction, so a type manager with the constructor of an older release keeps working.
        """
        if untyped_value_type is None or not self.WRITES_UNTYPED_VALUE_TYPE:
            return
        untyped_value = self.untyped_value = UntypedValue.from_option(untyped_value_type)
        type_map = self.type_map
        type_map[Types.any] = untyped_value_data_type(type(type_map[Types.any]), untyped_value)
        for types, container in ((Types.object, "is_dict"), (Types.array, "is_list")):
            cls = type(type_map[types])
            type_map[types] = _valid_data_type(
                cls, data_types=[untyped_value_data_type(cls, untyped_value)], **{container: True}
            )

    def use_str_for_formats_msgspec_cannot_decode(self, *, enabled: bool) -> None:
        """Write ``str`` for each format of ``_UNDECODED_STANDARD_PRIMITIVE_TYPES`` the standard primitive map has.

        Row ``legacy-standard-primitive-types-without-decoder``: the type map keeps the standard library class
        ``--use-standard-primitive-types`` gives the format (``IPv4Address``, ``Path``), which msgspec has no decoder
        for. Under ``--use-str-for-formats-msgspec-cannot-decode`` the format is ``str``, as without the option. The
        option is set after construction, as --untyped-value-type is, so a type manager with the constructor of an
        older release keeps working.
        """
        row: Literal["str-without-decoder", "legacy-standard-primitive-types-without-decoder"] = (
            "str-without-decoder" if enabled else "legacy-standard-primitive-types-without-decoder"
        )
        if row == "legacy-standard-primitive-types-without-decoder":
            return
        type_map = self.type_map
        for types in self._UNDECODED_STANDARD_PRIMITIVE_TYPES:
            type_map[types] = type_map[Types.string]

    def use_target_pydantic_version(self, target_pydantic_version: TargetPydanticVersion | None) -> None:
        """Write each type of ``_TARGET_TYPE_FALLBACKS`` whose construct the target Pydantic lacks as its fallback.

        The target is set after construction, as --untyped-value-type is, so a type manager with the constructor of
        an older release keeps working.
        """
        type_map = self.type_map
        for types, (construct, fallback) in self._TARGET_TYPE_FALLBACKS.items():
            if not pydantic_target_meets(construct, target_pydantic_version):
                type_map[types] = _valid_import_type(type(type_map[types]), fallback)

    @abstractmethod
    def get_data_type(self, types: Types, **kwargs: Any) -> DataType:
        """Map a Types enum value to a DataType. Must be implemented by subclasses."""
        raise NotImplementedError

    def get_map_key_str_type(self, **kwargs: Any) -> DataType:
        """Return the string key type of a dict whose keys a ``pattern``, ``minLength`` or ``maxLength`` constrains."""
        return self.get_data_type(Types.string, **kwargs)

    def constrained_string_member(
        self, member: DataType, keywords: Mapping[str, Any], **options: Any
    ) -> DataType | None:
        """Return the string type that holds ``keywords`` in place of ``member``, or None where it is no plain string.

        A plain string is the type ``get_data_type`` gives a string without keywords; the type that replaces it is the
        one it gives with them and ``options`` (``use_annotated``, ``target_pydantic_version``), as a dict key holds
        its ``propertyNames`` lengths. A string that holds them already, written as that type with the same arguments
        and maybe others (a branch ``--collapse-constrained-root-models-as-annotated`` writes in place,
        ``Annotated[str, StringConstraints(max_length=3)]``), is its own.
        """
        if member.reference is not None or member.data_types or member.literals or member.python_type is not None:
            return None
        if member.kwargs:
            held = self.get_data_type(Types.string, **keywords, **options)
            return (
                member
                if held.kwargs
                and held.kwargs.items() <= member.kwargs.items()
                and (member.type, member.strict, member.is_func) == (held.type, held.strict, held.is_func)
                else None
            )
        plain = self.get_data_type(Types.string)
        if (member.type, member.strict, member.is_func) != (plain.type, plain.strict, plain.is_func):
            return None
        return self.get_data_type(Types.string, **keywords, **options)

    @property
    def checks_map_key_patterns(self) -> bool:
        """Whether the key type ``get_map_key_str_type`` gives for a ``pattern`` rejects the keys it does not match."""
        return False

    def _non_finite_multiple_of(self, types: Types, kwargs: Mapping[str, Any]) -> float | None:  # noqa: ARG002, PLR6301
        """Return the ``multipleOf`` that ``get_data_type`` leaves out of the type as the backend refuses it, if any."""
        return None

    def get_default_value_descriptor(self, data_type: DataType) -> DefaultValueDescriptor | None:
        """Return this backend's semantic descriptor for an emitted scalar import."""
        if (import_ := data_type.import_) is None:
            return None
        return self.DEFAULT_VALUE_DESCRIPTORS.get(_import_key(import_))

    def get_strict_default_value_recipe(self, data_type: DataType) -> DefaultValueRecipe | None:
        """Return the recipe ``STRICT_DEFAULT_VALUE_RECIPES`` gives an emitted strict scalar import."""
        return (
            None
            if (import_ := data_type.import_) is None
            else self.STRICT_DEFAULT_VALUE_RECIPES.get(_import_key(import_))
        )

    @staticmethod
    def copy_data_type(data_type: DataType) -> DataType:
        """Copy a type-map prototype for caller-owned mutation.

        A leaf prototype (no nested data types, reference, dict key, or parent)
        takes the one-node copy (``_copied_node``) with a list of members of its
        own; any other, as ``dict[str, Any]``, takes the one-node copy of each
        node (``_copy_data_type``) without a parent. Both match deepcopy, as no
        prototype holds a reference and every other shared value is immutable
        (scalars, enums, and the frozen Import dataclass).
        """
        if (
            data_type.data_types
            or data_type.reference is not None
            or data_type.dict_key is not None
            or data_type.parent is not None
        ):
            return _copy_data_type(data_type, register_references=False, link_parents=False)
        copied_data_type = _copied_node(data_type)
        copied_data_type.data_types = []
        return copied_data_type

    @staticmethod
    def _shape_constraint_keywords(data_type: DataType, *, counts_keys: bool = False) -> frozenset[str] | None:
        """Return the keywords a container or a referenced model takes, or None for any other type."""
        return _applicability.shape_keywords(
            mapping=data_type in MAPPINGS,
            sequence=data_type in ARRAYS,
            reference=bool(data_type.reference),
            counts_keys=counts_keys,
        )

    @property
    def constraint_options(self) -> _applicability.ConstraintOptions:
        """The options of the constraint table, as the parser sets them on the type manager."""
        return _applicability.ConstraintOptions(*_CONSTRAINT_OPTION_GETTER(self))

    def format_keyword_form(self, types: Types) -> _applicability.FormatKeywordForm | None:
        """Return how a string keyword beside the format mapped to ``types`` is kept (``format_keyword_form``)."""
        return _applicability.format_keyword_form(self.constraint_options, self.FORMAT_KEYWORD_FORMS, types.name)

    def writes_format_as_text(self, types: Types) -> bool:
        """Return whether ``--keep-string-keywords-beside-formats`` finds the format mapped to ``types`` a ``str``.

        Then a string keyword beside it checks the value the output writes (``all_of_root_keyword_kinds``): the type
        the format is written as takes the string keywords (``constraint_keywords``).
        """
        mapped = self.type_map.get(types)
        return (
            self.constraint_options.keep_string_keywords_beside_formats
            and mapped is not None
            and mapped.import_ is None
            and self.constraint_keywords(mapped, self.python_version.version_key) >= _applicability.STRING_KEYWORDS
        )

    @property
    def encodes_constrained_base64(self) -> bool:
        """Whether a field form writes a string decoded from base64 text with its constraints in front of decoding."""
        return self.WRITES_ENCODED_STR and _applicability.encoded_str_field_form(self.constraint_options)

    @classmethod
    def constraint_keywords(
        cls,
        data_type: DataType,
        target_version: tuple[int, int],
        *,
        number_values: bool = False,
        target_model_version: TargetPydanticVersion | str | None = None,
        counts_keys: bool = False,
    ) -> frozenset[str]:
        """Return the type-dependent keywords that every member of an emitted type takes in this output model.

        A union takes what every member other than ``None`` takes, as a union annotation does, and the ``Literal`` of a
        const or an enum takes what every value other than ``None`` takes as an instance of its type, as a ``Literal``
        annotation does. With ``number_values`` the keywords that a number value of the type meets are returned
        instead: those a member takes, as a number validates as that member, where the ``Literal`` of a const or an
        enum with a number value and a type of ``NUMBER_VALUE_TYPES`` take the number keywords, and an explicit
        ``target_model_version`` adds the ``TARGET_NUMBER_KEYWORDS`` it reaches. A type that names a model takes them
        all, as the model's own type decides them (row ``legacy-reference-takes-every-keyword`` of
        ``_constraint_keywords``). With ``counts_keys`` the keywords a value of the type takes as the property counts of
        a map are returned instead: the lengths where every member counts its keys, a mapping or a mapping class
        (``_constraint_applicability.key_count_keywords``), which no value of a ``Literal`` does.
        """
        return cast(
            "frozenset[str]",
            cls._constraint_keywords(
                data_type,
                target_version,
                None,
                frozenset(),
                number_values=number_values,
                target_model_version=target_model_version,
                counts_keys=counts_keys,
            ),
        )

    @classmethod
    def member_constraint_keywords(
        cls,
        data_type: DataType,
        target_version: tuple[int, int],
        model_of: Callable[[Reference], _ReferencedModel | None],
        seen: frozenset[int] = frozenset(),
    ) -> frozenset[str] | None:
        """Return the type-dependent keywords the value a union member validates to takes, or None for None.

        These are the keywords of ``constraint_keywords``, where a type that names a model reads the model
        (``_constraint_keywords`` with ``model_of``).
        """
        return cls._constraint_keywords(data_type, target_version, model_of, seen)

    @classmethod
    def model_value_constraint_keywords(
        cls,
        data_type: DataType,
        target_version: tuple[int, int],
        model_of: Callable[[Reference], _ReferencedModel | None],
        seen: frozenset[int] = frozenset(),
    ) -> frozenset[str] | None:
        """Return the type-dependent keywords one value of a type takes where every value is the instance of a model.

        A keyword none of them takes fails on every value of the type. Each member of the union the type is, other than
        None, counts: one that names a type alias stands for its type, read the same way, and one that names another
        model takes what ``member_constraint_keywords`` gives (an enum whose base is its value type what that type
        takes; a root model, an object model, a dataclass or a plain enum none), and the length keywords too where its
        instance has a length (``DataModel.has_length``, the sequence interface of a root model), which Pydantic checks
        by ``len()``. The answer is None where a value is no instance of a model, whose keywords the field assembly
        decided, or names a model ``model_of`` does not hold or an alias that names itself again (``seen``). The values
        of the aliases a member names are read from a stack of their own, so a long chain of aliases takes no call per
        alias.
        """
        keywords: set[str] = set()
        pending: list[tuple[DataType, frozenset[int]]] = [(data_type, seen)]
        while pending:
            current, current_seen = pending.pop()
            if not (members := tuple(_value_members(current))):
                return None
            for member in members:
                if (
                    (reference := member.reference) is None
                    or id(reference) in current_seen
                    or (model := model_of(reference)) is None
                    or (model.form == "alias" and not model.fields)
                ):
                    return None
                if model.form != "alias":
                    keywords.update(cls.member_constraint_keywords(member, target_version, model_of) or ())
                    if model.has_length:
                        keywords.update(_applicability.COUNT_KEYWORDS)
                else:
                    pending.append((model.fields[0].data_type, current_seen | {id(reference)}))
        return frozenset(keywords)

    @classmethod
    def _constraint_keywords(  # noqa: PLR0911
        cls,
        data_type: DataType,
        target_version: tuple[int, int],
        model_of: Callable[[Reference], _ReferencedModel | None] | None,
        seen: frozenset[int],
        *,
        number_values: bool = False,
        target_model_version: TargetPydanticVersion | str | None = None,
        counts_keys: bool = False,
    ) -> frozenset[str] | None:
        """Return the keywords of ``constraint_keywords``, reading the model a type names with ``model_of``.

        Without ``model_of`` a type that names a model takes every keyword (row
        ``legacy-reference-takes-every-keyword``: the L1 field assembly and msgspec read it so), and the answer is
        never None. With it, the value the type validates to decides: a union takes what every member other than None
        takes, and the type None, an alias of it written ``Name: TypeAlias = None`` (``writes_evaluated_alias``) and a
        union of only those give None. Pydantic reads only such a name as None, so a ``TypeAliasType`` or ``type``
        statement alias of None is a member none of whose values takes a keyword. A type alias
        (``DataModel.form``) stands for its type; an enum whose base is its value type (``class E(str, Enum)``, a
        ``StrEnum``, an ``IntEnum``) takes what that type takes; any other model, a root model, an object model, a
        dataclass or a plain enum, takes none, as its instance is no value of a keyword's kind. A model ``model_of``
        does not hold, an alias without a field and an alias the type names again inside itself (``seen``) take them
        all, as without ``model_of``.
        """
        node = data_type
        if model_of is not None:
            if (reference := node.reference) is not None:
                if (model := None if id(reference) in seen else model_of(reference)) is None:
                    return cls.constraint_keywords(node, target_version)
                if model.form == "alias":
                    fields = model.fields
                    if (
                        fields
                        and _is_plain_none(fields[0].data_type)
                        and not getattr(model, "writes_evaluated_alias", False)
                    ):
                        return _applicability.NO_KEYWORDS
                    return (
                        cls._constraint_keywords(fields[0].data_type, target_version, model_of, seen | {id(reference)})
                        if fields
                        else cls.constraint_keywords(node, target_version)
                    )
                return (
                    _applicability.NO_KEYWORDS
                    if (value_base := model.value_base) is None
                    else cls.type_constraint_keywords(value_base, target_version)
                )
            if _is_plain_none(node):
                return None
        if (keywords := cls._shape_constraint_keywords(node, counts_keys=counts_keys)) is not None:
            return keywords
        if node.data_types:
            members = [
                keywords
                for member in node.data_types
                if not _is_plain_none(member)
                and (
                    keywords := cls._constraint_keywords(
                        member,
                        target_version,
                        model_of,
                        seen,
                        number_values=number_values,
                        target_model_version=target_model_version,
                        counts_keys=counts_keys,
                    )
                )
                is not None
            ]
            return (
                _applicability.member_keywords(members, number_values=number_values)
                if members or model_of is None
                else None
            )
        if _is_value_literal(node):
            if number_values:
                return _applicability.literal_number_keywords(
                    literals_take=cls.LITERALS_TAKE_CONSTRAINTS,
                    has_non_string_value=any(type(value) is not str for value in node.literals),
                )
            return cls._literal_keywords(
                {_LITERAL_VALUE_TYPE_PATHS.get(type(value), "") for value in node.literals if value is not None},
                target_version,
                counts_keys=counts_keys,
            )
        if node.python_type is None:
            return cls.type_constraint_keywords(
                _leaf_type_path(node),
                target_version,
                number_values=number_values,
                target_model_version=target_model_version,
                counts_keys=counts_keys,
            )
        return cls._annotation_constraint_keywords(
            node.python_type.expression,
            target_version,
            number_values=number_values,
            target_model_version=target_model_version,
            counts_keys=counts_keys,
        )

    @classmethod
    def _annotation_constraint_keywords(
        cls,
        expression: PythonTypeExpr,
        target_version: tuple[int, int],
        *,
        number_values: bool = False,
        target_model_version: TargetPydanticVersion | str | None = None,
        counts_keys: bool = False,
    ) -> frozenset[str]:
        """Return the keywords every member of a union takes, or those of the type that Annotated or Final qualifies.

        A ``Literal`` takes the keywords every value other than ``None`` takes as an instance of its type, where a
        ``bool`` takes none and a nested ``Literal`` contributes its values. With ``number_values`` a union and a
        ``Literal`` take what one member or value takes, as for ``constraint_keywords``, where a value of a type the
        generator cannot classify, such as an enum member, takes them all.
        """
        from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
            PythonTypeEllipsis,
            python_type_expr_arguments,
        )

        base, path, members = _annotation_members(
            expression, target_version, unions_take=cls.ANNOTATION_UNIONS_TAKE_CONSTRAINTS
        )
        if members is not None:
            return _applicability.member_keywords(
                (
                    cls._annotation_constraint_keywords(
                        member,
                        target_version,
                        number_values=number_values,
                        target_model_version=target_model_version,
                        counts_keys=counts_keys,
                    )
                    for member in members
                ),
                number_values=number_values,
            )
        if path == "typing.Literal" and base is not expression:
            return cls._literal_keywords(
                set(cls._literal_value_paths(expression)),
                target_version,
                number_values=number_values,
                counts_keys=counts_keys,
            )
        if (
            path == "tuple"
            and base is not expression
            and not cls.FIXED_TUPLES_TAKE_LENGTH
            and not any(isinstance(argument, PythonTypeEllipsis) for argument in python_type_expr_arguments(expression))
        ):
            return _applicability.NO_KEYWORDS
        return cls.type_constraint_keywords(
            path,
            target_version,
            number_values=number_values,
            target_model_version=target_model_version,
            counts_keys=counts_keys,
        )

    @classmethod
    def _literal_keywords(
        cls,
        value_paths: Iterable[str],
        target_version: tuple[int, int],
        *,
        number_values: bool = False,
        counts_keys: bool = False,
    ) -> frozenset[str]:
        """Return the keywords a ``Literal`` takes: those every value takes as an instance of its type at its path.

        A value of a type the generator cannot classify (path ``""``) takes none, or all of them with
        ``number_values``, where a ``Literal`` takes what one value takes; an output model that checks no keyword on
        a ``Literal`` takes none. With ``counts_keys`` a value takes the property counts of a map, which none does.
        """
        if not cls.LITERALS_TAKE_CONSTRAINTS:
            return _applicability.NO_KEYWORDS
        return _applicability.member_keywords(
            (
                cls.type_constraint_keywords(
                    value, target_version, number_values=number_values, counts_keys=counts_keys
                )
                if value or not number_values
                else TYPE_DEPENDENT_KEYWORDS
                for value in value_paths
            ),
            number_values=number_values,
        )

    @staticmethod
    def _literal_value_paths(expression: PythonTypeExpr) -> Iterator[str]:
        """Yield the type path of each value of a ``Literal`` other than ``None``, or ``""`` for an unclassified one."""
        from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
            PythonTypeLiteralValue,
            literal_values,
            python_type_expr_arguments,
            python_type_expr_base_name,
        )

        for argument in literal_values(python_type_expr_arguments(expression)):
            if python_type_expr_base_name(argument) != NONE:
                yield (
                    _LITERAL_VALUE_TYPE_PATHS.get(type(argument.value), "")
                    if isinstance(argument, PythonTypeLiteralValue)
                    else ""
                )

    @classmethod
    def type_constraint_keywords(
        cls,
        path: str,
        target_version: tuple[int, int],
        *,
        number_values: bool = False,
        target_model_version: TargetPydanticVersion | str | None = None,
        counts_keys: bool = False,
    ) -> frozenset[str]:
        """Return the type-dependent keywords a type takes: its table entry, none for a known type, else all of them.

        The table lists the keywords that the output model enforces on a type across its supported versions.
        A typing alias or an abstract collection takes what the builtin or standard-library class it stands for takes.
        A known type is a Python builtin or a standard-library type of the import registry that the target has, or a
        type that the generator itself imports; a type the generator cannot classify keeps the keywords the schema
        declares. With ``number_values`` a type of ``NUMBER_VALUE_TYPES`` takes the number keywords, and a type of
        ``TARGET_NUMBER_KEYWORDS`` also those an explicit ``target_model_version`` reaches. With ``counts_keys`` the
        keywords it takes as the property counts of a map are returned instead (``key_count_keywords``).
        """
        path = _standard_type_path(path, target_version)
        keywords = cls._listed_or_unlisted_keywords(
            path, target_version, number_values=number_values, target_model_version=target_model_version
        )
        return _applicability.key_count_keywords(path, keywords, cls.MAPPING_CLASS_PATHS) if counts_keys else keywords

    @classmethod
    def _listed_or_unlisted_keywords(
        cls,
        path: str,
        target_version: tuple[int, int],
        *,
        number_values: bool,
        target_model_version: TargetPydanticVersion | str | None,
    ) -> frozenset[str]:
        """Return the keywords of a classified path: its table entry, else none for a known type and all for another.

        Where the table lists every standard-library type the output's constraint call takes keywords on
        (``_LISTS_STANDARD_TYPES``), a path of a standard-library module of the target is known too.
        """
        if (
            keywords := _applicability.listed_type_keywords(
                path,
                type_keywords=cls.CONSTRAINT_KEYWORDS,
                number_value_types=cls.NUMBER_VALUE_TYPES,
                target_number_keywords=cls.TARGET_NUMBER_KEYWORDS,
                number_values=number_values,
                target_model_version=target_model_version,
            )
        ) is not None:
            return keywords
        return _applicability.unlisted_type_keywords(
            known=_known_type_path(path, target_version, cls.KNOWN_TYPE_IMPORTS)
            or (cls._LISTS_STANDARD_TYPES and _standard_library_path(path, target_version))
        )

    def get_data_type_from_full_path(self, full_path: str, is_custom_type: bool) -> DataType:  # noqa: FBT001
        """Create a DataType from a fully qualified Python path."""
        return self.data_type.from_import(Import.from_full_path(full_path), is_custom_type=is_custom_type)
