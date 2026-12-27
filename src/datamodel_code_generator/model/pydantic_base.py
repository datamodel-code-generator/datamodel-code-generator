"""Shared base classes for Pydantic model implementations.

Provides Constraints, DataModelField, and BaseModelBase used by Pydantic v2 models.
"""

from __future__ import annotations

from abc import ABC
from collections.abc import Collection
from functools import cache, cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Final, NamedTuple, Optional, cast

from pydantic import Field as _Field
from typing_extensions import override

from datamodel_code_generator import _constraint_applicability as _applicability
from datamodel_code_generator._constraint_applicability import DROPPED_MULTIPLE_OF_KEY
from datamodel_code_generator._container_kinds import CONTAINERS, MAPPINGS, SEQUENCES, SETS, ContainerKind
from datamodel_code_generator._graph_links import type_children
from datamodel_code_generator._python_syntax import call_text, keyword_argument, subscript_text
from datamodel_code_generator._regex_syntax import python_rejects
from datamodel_code_generator.imports import IMPORT_ANNOTATED, IMPORT_DECIMAL, Import, _import_key
from datamodel_code_generator.model import (
    UNDEFINED,
    DataModel,
    DataModelFieldBase,
    _rebuild_model_with_datamodel_namespace,
)
from datamodel_code_generator.model import ConstraintsBase as _ConstraintsBase
from datamodel_code_generator.model._constraints import Constraints
from datamodel_code_generator.model._constraints import PatternConstraints as _PatternConstraints
from datamodel_code_generator.model._decisions.assignment import requires_value
from datamodel_code_generator.model._pydantic_imports import IMPORT_ANYURL, IMPORT_FIELD
from datamodel_code_generator.model._render_plan import (
    ANNOTATED_ANNOTATION,
    DEFAULT_VALUE,
    EXPLICIT_ALIAS,
    MISSING_DEFAULT,
    NESTED_MODEL_FACTORY,
    PLAIN_ANNOTATION,
    REQUIRED_FIELD,
    TYPE_OVERRIDE,
    UNTAKEN_BY_TYPE,
    CallPlan,
    FieldDefault,
    FieldRenderPlan,
    Kwarg,
    Omitted,
    Positional,
    RuleId,
    Why,
    _package_class,
    frozen_render_plan,
)
from datamodel_code_generator.model._render_plan import CallArguments as _FieldArguments
from datamodel_code_generator.model.base import (
    _IMPORT_CAST,
    _UNBUILT_CAST,
    _alias_values_written,
    _cast_text,
    _default_state,
    _field_render,
    _hint_body_types,
    _model_of_reference,
    _nested_model_factory,
    _NestedModelFactory,
    _normalized_constraint_kwargs,
    _unbuilt_default,
)
from datamodel_code_generator.python_literal import represent_python_value
from datamodel_code_generator.types import (
    DataType,
    DataTypeManager,
    _annotated_alias_value,
    _copy_data_type,
    _is_plain_leaf,
    _non_finite_as_written,
    _uses_default_attr,
)
from datamodel_code_generator.types import UnionIntFloat as _UnionIntFloat

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from typing_extensions import Unpack

    from datamodel_code_generator.model.base import DataModelArgumentsWithoutMethods

# Preserve names that were historically importable from this module.
Field = _Field
ConstraintsBase = _ConstraintsBase
PatternConstraints = _PatternConstraints
UnionIntFloat = _UnionIntFloat


def _python_engine_builds_patterns_of(model: object) -> bool:
    """Return whether the config of ``model`` selects ``python-re`` for its patterns (``PYTHON_ENGINE_BUILDS_KEY``)."""
    return bool(getattr(model, "_internal_template_data", {}).get(PYTHON_ENGINE_BUILDS_KEY))


def _unbuilt_alias_body(data_type: DataType, visiting: frozenset[int]) -> DataModelField | None:
    """Return the body of the type alias that ``data_type`` names, unless a config selecting ``python-re`` builds it.

    Such an alias keeps the patterns of its body as written (``PYTHON_ENGINE_BUILDS_KEY``); a body of ``visiting``,
    which a walk is in, is left out.
    """
    if (reference := data_type.reference) is None or not isinstance(alias := reference.source, DataModel):
        return None
    if not alias.IS_ALIAS or not alias.fields or not isinstance(body := alias.fields[0], DataModelField):
        return None
    return None if id(body) in visiting or _python_engine_builds_patterns_of(alias) else body


def _constraint_arguments(constraints: type[_ConstraintsBase]) -> dict[str, str]:
    """Return the ``Field()`` argument that a constraints model writes each schema keyword as."""
    return {info.alias: name for name, info in constraints.model_fields.items() if info.alias is not None}


_FIELD_CONSTRAINT_ARGUMENTS: dict[str, str] = _constraint_arguments(Constraints)


@cache
def _constraint_keywords_of(constraints: type[_ConstraintsBase]) -> dict[str, str]:
    """Return the schema keyword of each field of a constraints model: its alias, else its name."""
    return {name: info.alias or name for name, info in constraints.model_fields.items()}


_FIELD_CALL = Why(RuleId("D11.pydantic.field-call"))
"""The field writes a ``Field()`` call: an argument, a default factory or a required ``None`` needs one."""
_CLASS_VAR = Why(RuleId("D11.class-var"), keyword="x-is-classvar")
_DEFAULT_ARGUMENT = Why(RuleId("D4.default.field-argument"), keyword="default")
_REQUIRED_NULLABLE = Why(RuleId("D3.render.required-nullable"), keyword="nullable")
_NONE_VALUE = Why(RuleId("D11.pydantic.none-unset"))
_STRICT_DECIMAL = Why(RuleId("D2.pydantic.strict-decimal"), keyword="strict")
_USE_FIELD_DESCRIPTION = Why(
    RuleId("D11.description.docstring"), keyword="description", option="--use-field-description"
)
_DECLARED_FACTORY = Why(RuleId("D4.default.declared-factory"), keyword="default_factory")
_FACTORY_NOT_APPLICABLE = Why(RuleId("D4.default.factory-of-required-or-valued"), keyword="default_factory")
_ANYURL = RuleId("legacy-anyurl-keeps-string-keywords")
_CONSTRAINT = RuleId("D2.pydantic.constraint")
_NONE_TYPE = RuleId("D2.pydantic.none-type-number")
_MULTIPLE_OF_ONE = RuleId("D2.pydantic.integer-multiple-of-one")
_NON_FINITE_MULTIPLE_OF = RuleId("D2.pydantic.non-finite-multiple-of")
"""Pydantic takes ``multiple_of`` only as a finite number (``_non_finite_as_written``)."""
_PYTHON_ENGINE_REJECTS = RuleId("D2.pydantic.python-engine-rejects-pattern")
"""Python's ``re``, which ``python-re`` runs, rejects the pattern (``python_rejects``) of a model built with it."""
PYTHON_ENGINE_BUILDS_KEY: Final = "python_engine_builds_patterns"
"""The internal template data key of a model whose patterns a config selecting ``python-re`` builds."""
_EXTRA = RuleId("D11.pydantic.field-extra")
_DISCRIMINATOR = RuleId("D7.tag.discriminator")


class _PydanticFieldRenderPlan(NamedTuple):
    """Text of a field's ``Field()`` call, written from its render plan, for the views that read text."""

    rendered: str
    assignment: str | None
    arguments: tuple[str, ...]
    default_factory: Any


_EMPTY_FIELD_TEXT = _PydanticFieldRenderPlan("", None, (), None)


def _put_discriminator_last(args: _FieldArguments) -> None:
    """Write the discriminator as its property name, after the other arguments."""
    if (discriminator := args.take("discriminator")) is None:
        return
    why = Why(_DISCRIMINATOR, "discriminator")
    match discriminator.value:
        case str() as property_name:
            args.put("discriminator", property_name, why, discriminator.items)
        case {"propertyName": property_name}:
            args.put("discriminator", property_name, why, discriminator.items)
        case _:
            args.omit_entry(discriminator, "not-a-property-name", why)


_VARIANTS_DISCRIMINATOR = Why(RuleId("D7.tag.discriminator-before-missing"), option="--use-missing-sentinel")
"""The field's type takes its discriminator before ``MISSING`` joins it: no sentinel is a tagged variant (#7787)."""


def _variants_call(args: _FieldArguments) -> CallPlan | None:
    """Take the discriminator out of ``args`` into the ``Field()`` written on the type ``MISSING`` joins, if any.

    Pydantic before 2.14 refuses ``MISSING`` among the variants of a discriminated union, so a field whose default is
    the sentinel writes ``Annotated[<type>, Field(discriminator=...)] | MISSING``, which 2.14 reads the same.
    """
    if (discriminator := args.take("discriminator")) is None:
        return None
    return CallPlan(None, None, (discriminator,), default_keyword=False, why=_VARIANTS_DISCRIMINATOR)


def _annotated_call_imports(annotated_call: CallPlan | None) -> tuple[tuple[Import, Why], ...]:
    """Return the imports of the ``Annotated[<type>, Field(...)]`` the type hint writes for ``annotated_call``."""
    if annotated_call is None:
        return ()
    return (IMPORT_ANNOTATED, annotated_call.why), (IMPORT_FIELD, annotated_call.why)


_MODEL_CAST = Why(RuleId("D4.default.model-cast"), option="--use-annotated")
"""The class body casts the default of an ``Annotated`` field to the field's type, which Pydantic validates it into."""
_LITERAL_KINDS: Final[Mapping[type, ContainerKind]] = {dict: MAPPINGS, list: SEQUENCES, set: SETS, frozenset: SETS}
"""The container kind whose type a type checker reads a literal of each container type as."""
_LITERAL_TYPES: Final[Mapping[type, frozenset[str]]] = {
    str: frozenset({"str"}),
    bool: frozenset({"bool", "int", "float"}),
    int: frozenset({"int", "float"}),
    float: frozenset({"float"}),
}
"""The builtin scalar types a type checker reads a literal of each scalar class as."""


def _value_has_type(value: object, data_type: DataType) -> bool:
    """Return whether a type checker reads ``value`` as of ``data_type``, as a literal written in the class body.

    A model or a root model takes none: Pydantic builds it from the value; an enum takes only its own members (a value
    whose ``enum`` is the enum, ``--set-default-enum-member``). A type alias takes what its type takes; a list, a set or
    a mapping takes the value of its kind whose items its item types take, and a tuple takes none, as a default is never
    one; a union takes what one of its members takes; ``None`` takes ``None``. A ``Literal`` takes its values, ``Any``
    every value, a builtin scalar the values of the classes it reads as it (``_LITERAL_TYPES``), and any other type
    (formats, ``Decimal``, strict types) none.
    """
    if data_type.type == "None" or (value is None and data_type.is_optional):
        return value is None
    if (reference := data_type.reference) is not None and isinstance(source := reference.source, DataModel):
        return getattr(value, "enum", None) is source or (
            source.is_alias
            and not isinstance(source, BaseModelBase)
            and any(_value_has_type(value, field.data_type) for field in source.fields[:1])
        )
    if data_type not in CONTAINERS:
        if data_type.data_types:
            return any(_value_has_type(value, member) for member in data_type.data_types)
        return (
            any(type(value) is type(literal) and value == literal for literal in data_type.literals)
            if data_type.literals
            else data_type.type == "Any" or data_type.type in _LITERAL_TYPES.get(type(value), ())
        )
    if (kind := _LITERAL_KINDS.get(type(value))) is None or data_type not in kind:
        return False
    items = value.values() if isinstance(value, dict) else value if isinstance(value, Collection) else ()
    return not data_type.data_types or all(
        any(_value_has_type(item, member) for member in data_type.data_types) for item in items
    )


def _default_cast(field: DataModelField) -> Why | None:
    """Return why the field writes its default cast to the field's type, None where it writes the value as it is.

    Type checkers read the value written as the literal it is, which a model does not take (``_value_has_type``);
    ``cast`` keeps the value and gives it the field's type. A default whose build ``build_default_values`` withdrew
    (``_unbuilt_default``) is cast on every model kind, so the module type-checks as it did while Pydantic validated
    the default. An ``Annotated`` field's class body casts the default Pydantic validates into the field's models at
    instantiation (``validate_default``); only the class body of a model class assigns a default, an alias writes none.
    """
    if _unbuilt_default(field):
        return _UNBUILT_CAST
    if (
        field.use_annotated
        and isinstance(parent := field.parent, BaseModelBase)
        and not parent.is_alias
        and field.extras.get("validate_default") is True
        and not _value_has_type(field.default, field.data_type)
    ):
        return _MODEL_CAST
    return None


class DataModelField(DataModelFieldBase):
    """Field implementation for Pydantic models."""

    SUPPORTS_FIELD_CONSTRAINTS: ClassVar[bool] = True
    _FREEZES_RENDER_PLAN: ClassVar[bool] = True
    VALIDATES_STRUCTURED_DEFAULTS: ClassVar[bool] = True
    _EXCLUDE_FIELD_KEYS: ClassVar[set[str]] = {
        "alias",
        "default",
        "const",
        "gt",
        "ge",
        "lt",
        "le",
        "multiple_of",
        "min_items",
        "max_items",
        "min_length",
        "max_length",
        "regex",
    }
    _COMPARE_EXPRESSIONS: ClassVar[set[str]] = {"gt", "ge", "lt", "le"}
    _INTEGER_CONSTRAINTS: ClassVar[set[str]] = set(_applicability.NUMBER_FIELD_KEYWORDS)
    _CONSTRAINT_ARGUMENTS: ClassVar[dict[str, str]] = _FIELD_CONSTRAINT_ARGUMENTS
    """The ``Field()`` argument that the constraints model of the field writes each schema keyword as."""
    _UNWRITTEN_CONSTRAINT_ARGUMENTS: ClassVar[frozenset[str]] = frozenset()
    """The constraint arguments ``Field()`` of the output model cannot express, which ``_process_field_arguments``
    leaves out."""
    _TYPE_MANAGER: ClassVar[type[DataTypeManager]] = DataTypeManager
    """The type manager of the output model, whose tables give the keywords the value of an enum's base takes."""
    _TYPE_WITHOUT_PATTERN: ClassVar[Callable[[DataType], DataType] | None] = None
    """The type a type of the output writes without its pattern (``_written_type``), or None to keep every pattern."""
    _CONSTRAINED_TYPE: ClassVar[Callable[[DataType, Mapping[str, object]], DataType] | None] = None
    """The type of the output that writes a type with the constraint arguments of a type alias's field
    (``_written_type``), or None to leave them to the alias."""
    constraints: Optional[Constraints] = None

    @property
    def has_default_factory_in_field(self) -> bool:
        """Whether the field's call writes the default factory its own facts give it."""
        return self._render_plan().has_default_factory_in_field

    @property
    @override
    def dropped_constraints_warning(self) -> str | None:
        """Return a warning naming the constraints this field is generated without, if any.

        They are the omitted items of the field's render plan that warn: the declared constraints Pydantic does not
        take on the type, the constraints of a field whose type holds ``AnyUrl`` outside a container, which takes no
        ``pattern``, and the arguments of the ``con*`` type that ``--type-overrides`` replaces.
        """
        omitted = self._render_plan().omitted
        data_type = self.data_type
        plain = not omitted and _is_plain_leaf(data_type) and DROPPED_MULTIPLE_OF_KEY not in data_type.__dict__
        if (
            plain
            and not self._python_engine_builds()
            and "python_rejected_patterns" not in self.__dict__
            and _uses_default_attr(type(self), DataModelField, "python_rejected_patterns")
        ):
            return None
        reasons: list[str] = []
        count = 0
        if dropped := [o.why.keyword or o.item for o in omitted if o.reason == "anyurl" and o.warns]:
            if "pattern" in dropped:
                reasons.append(
                    f"Pydantic does not take {self._CONSTRAINT_ARGUMENTS['pattern']} on {self.data_type.type_hint}"
                )
            if others := sorted(self._CONSTRAINT_ARGUMENTS[key] for key in dropped if key != "pattern"):
                reasons.append(f"fields holding AnyUrl are written without {', '.join(others)}")
            count += len(dropped)
        groups: dict[str | None, list[str]] = {}
        for untaken in omitted:
            if untaken.reason == "untaken-by-type":
                groups.setdefault(untaken.detail, []).append(untaken.why.keyword or untaken.item)
        for minimum, keys in groups.items():
            arguments = ", ".join(sorted(self._CONSTRAINT_ARGUMENTS[key] for key in keys))
            reasons.append(
                f"Pydantic does not take {arguments} on {self.data_type.type_hint}"
                if minimum is None
                else f"Pydantic checks {arguments} on {self.data_type.type_hint} only from {minimum} on, which "
                f"an explicit --target-pydantic-version {minimum} or later selects"
            )
            count += len(keys)
        for overridden in omitted:
            if overridden.reason == "override-type-does-not-take":
                reasons.append(f"--type-overrides writes {self.data_type.type_hint} in place of {overridden.detail}")
                count += cast("int", overridden.value)
        if rejected := self.python_rejected_patterns():
            reasons.append(
                "Python's regex engine, which the config building it selects, does not compile "
                + ", ".join(f"pattern={represent_python_value(value)}" for value in rejected)
            )
            count += len(rejected)
        if non_finite := [
            *(o.value for o in omitted if o.why.rule == _NON_FINITE_MULTIPLE_OF),
            *(
                dropped
                for dt in data_type.all_data_types
                if (dropped := dt.__dict__.get(DROPPED_MULTIPLE_OF_KEY)) is not None
            ),
        ]:
            reasons.append(
                "Pydantic takes multiple_of only as a finite number, not "
                + ", ".join(f"multiple_of={represent_python_value(value)}" for value in dict.fromkeys(non_finite))
            )
            count += len(non_finite)
        return self._generated_without_constraints("; ".join(reasons), count) if reasons else None

    @property
    @override
    def method(self) -> str | None:
        """Get the validation method name."""
        return self.validator

    @property
    def validator(self) -> str | None:
        """Get the validator name."""
        return None
        # TODO refactor this method for other validation logic

    @property
    @override
    def field(self) -> str | None:
        """For backwards compatibility."""
        return self._get_field_render_plan().assignment

    def _rendered_field_values(self) -> tuple[str | None, str | None]:
        """Render field and annotated values from one structured plan."""
        return self._rendered_field_values_from_plan(self._get_field_render_plan())

    def _rendered_field_values_from_plan(
        self,
        plan: _PydanticFieldRenderPlan,
    ) -> tuple[str | None, str | None]:
        """Render compatibility values from an already computed plan."""
        if self.is_class_var:
            return None, None
        if not self.use_annotated or not plan.rendered:
            return plan.assignment, None
        return plan.assignment, subscript_text("Annotated", (self.type_hint, plan.rendered))

    def _has_field_statement(self) -> bool:
        """Return whether rendering this field will require a Field() call: by its plan, unless known without one."""
        return not (render := _field_render(self)).writes_no_call() and render.plan().call is not None

    def _may_have_field_statement(self) -> bool:
        """Return whether field metadata may require a Field() call."""
        has_field_metadata = (
            self.extras
            or self.alias is not None
            or self.const
            or self.constraints is not None
            or (self.use_frozen_field and self.read_only)
            or self.validation_aliases
            or self.serialization_alias is not None
            or self.use_serialization_alias
        )
        needs_required_nullable_field = self.nullable and requires_value(self)
        return bool(has_field_metadata or needs_required_nullable_field or self._takes_nested_model_factory())

    def _python_engine_rejects(self, pattern: object) -> bool:
        """Return whether ``python-re`` builds a pattern of the field that Python's ``re`` rejects (#6593).

        The config of the model or of a model that builds the field's patterns selects that engine for another
        pattern, such as a lookaround (``PYTHON_ENGINE_BUILDS_KEY``), so one only the default engine reads, such as a
        Unicode property, would fail at import.
        """
        return (
            isinstance(pattern, str)
            and self._python_engine_builds()
            and (python_rejects(pattern) or python_rejects(pattern, self.target_version_key(self.data_type)))
        )

    def _python_engine_builds(self) -> bool:
        """Return whether the config building the field's patterns selects ``python-re``."""
        return _python_engine_builds_patterns_of(self.parent)

    def _rejected_type_patterns(self) -> list[tuple[DataType, str]]:
        """Return each type of the field whose pattern ``python-re`` builds and Python's ``re`` rejects, with it.

        The rule that leaves such a pattern out of ``Field()`` (``_python_engine_rejects``) decides for the pattern of
        every type the field writes: a ``constr``, an annotated string, a type alias body, an ``EncodedStr``, nested in
        items, values, keys and union members. A type alias the config of the field's model builds, which keeps its
        patterns as no config selecting ``python-re`` builds it (``_unbuilt_alias_body``), gives those of its body.
        """
        if not self._python_engine_builds():
            return []
        return [
            (data_type, pattern)
            for data_type in self.data_type.all_data_types
            for pattern in self._rejected_patterns_of(data_type, frozenset())
        ]

    def _rejected_patterns_of(self, data_type: DataType, visiting: frozenset[int]) -> list[str]:
        """Return the patterns of a type that ``python-re`` builds and Python's ``re`` rejects: its own, or its alias's.

        The body of a type alias holds them in its types and in the constraints of its field; ``visiting`` holds the
        alias bodies the walk is in.
        """
        if data_type.kwargs and isinstance(pattern := data_type.kwargs.get("pattern"), str):
            return [pattern] if self._python_engine_rejects(pattern) else []
        if (body := _unbuilt_alias_body(data_type, visiting)) is None:
            return []
        inner = visiting | {id(body)}
        own = getattr(body.constraints, "pattern", None)
        return [
            *([own] if isinstance(own, str) and self._python_engine_rejects(own) else []),
            *(
                pattern
                for nested in body.data_type.all_data_types
                for pattern in self._rejected_patterns_of(nested, inner)
            ),
        ]

    def _type_without_rejected_patterns(
        self,
        data_type: DataType,
        visiting: frozenset[int],
        without: Callable[[DataType], DataType],
        named: list[DataType] | None,
    ) -> DataType:
        """Return the type ``data_type`` writes without the patterns of ``_rejected_patterns_of``.

        A type writes itself without its pattern (``without``, the output's ``_TYPE_WITHOUT_PATTERN``). A type alias
        is written as its body without them, with the field's copy of each model the body names (``_written_type``,
        ``_own_body_types``), with the other constraint arguments the call of its field writes
        (``_written_constraint_arguments``, as ``_CONSTRAINED_TYPE`` writes them).
        """
        if (body := _unbuilt_alias_body(data_type, visiting)) is None:
            return without(data_type)
        written = self._written_type(body.data_type, visiting | {id(body)}, named) or body.data_type
        arguments = {
            name: value
            for name, value in DataModelField._written_constraint_arguments(body).items()
            if not (name == "pattern" and self._python_engine_rejects(value))
        }
        constrained = self._CONSTRAINED_TYPE
        return written if not arguments or constrained is None else constrained(written, arguments)

    def python_rejected_patterns(self) -> list[object]:
        """Return the patterns ``python-re`` builds and Python's ``re`` rejects that the field leaves out.

        The ``pattern`` of its ``Field()`` (the render plan's ``omitted``) and those of its types
        (``_rejected_type_patterns``).
        """
        return [
            *(o.value for o in self._render_plan().omitted if o.why.rule == _PYTHON_ENGINE_REJECTS),
            *(pattern for _, pattern in self._rejected_type_patterns()),
        ]

    def _written_type(
        self,
        data_type: DataType | None = None,
        visiting: frozenset[int] = frozenset(),
        named: list[DataType] | None = None,
    ) -> DataType | None:
        """Return the copy of a type, the field's own by default, its hint writes without the patterns it rejects.

        None when it writes the type as it is, which a type alias body never does. The copy holds each type with a
        pattern of ``_rejected_patterns_of`` written without them (``_type_without_rejected_patterns``) and shares the
        field's references, as msgspec's copies do; ``visiting`` holds the type alias bodies it is in. In a body, it
        holds each other type naming a model as the field's copy of it (``_own_body_types``), which ``named``
        collects.
        """
        if (without := self._TYPE_WITHOUT_PATTERN) is None or not self._python_engine_builds():
            return None
        written = self.data_type if data_type is None else data_type
        replacements = {
            id(nested): self._type_without_rejected_patterns(nested, visiting, without, named)
            for nested in written.all_data_types
            if self._rejected_patterns_of(nested, visiting)
        }
        if not (replacements or visiting):
            return None
        if visiting:
            kept = (nested for nested in written.all_data_types if id(nested) not in replacements)
            replacements |= self._own_body_types(kept, named)
        return _copy_data_type(written, register_references=False, link_parents=False, replacements=replacements)

    def _own_body_types(self, data_types: Iterable[DataType], named: list[DataType] | None) -> dict[int, DataType]:
        """Return the field's copy of each of the types of a type alias body naming a model, by the ``id`` of the type.

        The field keeps them once its hint is decided (``_hint_body_types``), so that every copy of its type names
        those models as its own module does; ``named`` collects the types.
        """
        held = [data_type for data_type in data_types if data_type.reference is not None]
        if named is not None:
            named.extend(held)
        own = _hint_body_types(self)
        return {id(data_type): pair[1] for data_type in held if (pair := own.get(id(data_type))) is not None}

    @property
    @override
    def _alias_body_named_types(self) -> list[DataType]:
        """The types naming a model that the hint writes from the bodies and the values of type aliases.

        Those of the bodies it writes without their patterns (``_written_type``), then those of the values it writes
        in place of aliases of other modules (``DataModelFieldBase._alias_body_named_types``).
        """
        named: list[DataType] = []
        self._written_type(named=named)
        return [*named, *super()._alias_body_named_types]

    @override
    def _hint_data_type(self) -> DataType:
        """Return the type the field's hint and its imports write: the copy its frozen plan holds, else its own type.

        Before B2 the copy is built at each read (``_written_type``), so no read builds a plan. Either writes the values
        of aliases in their place where the field's does (``DataModelFieldBase._hint_data_type``).
        """
        if not self._python_engine_builds():
            return super()._hint_data_type()
        if (plan := frozen_render_plan(self)) is not None:
            written = plan.written_type if isinstance(plan.written_type, DataType) else self.data_type
        else:
            written = self._written_type() or self.data_type
        return _alias_values_written(written, self, None)

    def _normalized_constraint_arguments(
        self, omitted: list[Omitted], *, beside_models: bool = True
    ) -> dict[str, Kwarg]:
        """Return the constraint arguments with integer-safe values, merging colliding bounds into one argument.

        A constraint the type expresses, a number constraint of a ``None`` type, or, with ``beside_models``, one that
        no value of a type of model instances takes (``_untaken_beside_models``, which warns), goes to ``omitted``.
        """
        assert self.constraints is not None
        dumped = self.constraints._exclude_unset_dump  # noqa: SLF001
        if none_dropped := _applicability.none_type_keywords(
            none_type=self.data_type.type == "None"
            and not self.data_type.is_custom_type
            and not ((parent := self.parent) and (parent.IS_ALIAS or parent._uses_custom_root_template))  # noqa: SLF001
        ):
            omitted.extend(
                Omitted(f"constraint:{key}", value, "none-type", Why(_NONE_TYPE, key))
                for key, value in dumped.items()
                if key in none_dropped
            )
            dumped = {key: value for key, value in dumped.items() if key not in none_dropped}
        if beside_models and (untaken := self._untaken_beside_models(dumped)):
            omitted.extend(
                Omitted(f"constraint:{key}", value, "untaken-by-type", Why(UNTAKEN_BY_TYPE, untaken[key]), warns=True)
                for key, value in dumped.items()
                if key in untaken
            )
            dumped = {key: value for key, value in dumped.items() if key not in untaken}
        if self._python_engine_rejects(pattern := dumped.get("pattern")):
            omitted.append(
                Omitted(
                    "constraint:pattern",
                    pattern,
                    "backend-cannot-express",
                    Why(_PYTHON_ENGINE_REJECTS, "pattern"),
                    warns=True,
                )
            )
            dumped = {key: value for key, value in dumped.items() if key != "pattern"}
        has_integer_constraints = bool(self._INTEGER_CONSTRAINTS & dumped.keys())
        is_float_type = has_integer_constraints and self._has_numeric_data_type("float", "Float")
        is_int_type = has_integer_constraints and not is_float_type and self._has_numeric_data_type("int", "Int")

        def drop(item: str, k: str, v: Any, normalized: tuple[str, Any] | None) -> Omitted | None:
            if k == "multiple_of" and (written := _non_finite_as_written(v, as_float=is_float_type)) is not None:
                return Omitted(item, written, "backend-cannot-express", Why(_NON_FINITE_MULTIPLE_OF, k), warns=True)
            return None if normalized is not None else Omitted(item, v, "consumed-by-type", Why(_MULTIPLE_OF_ONE, k))

        arguments = _normalized_constraint_kwargs(
            dumped,
            omitted,
            _applicability.PYDANTIC_OUTPUT,
            _CONSTRAINT,
            drop,
            is_float_type=is_float_type,
            is_int_type=is_int_type,
        )
        if self._has_strict_decimal():
            arguments["strict"] = Kwarg("strict", True, _STRICT_DECIMAL)  # noqa: FBT003
        return arguments

    def _untaken_beside_models(self, declared: Mapping[str, Any]) -> dict[str, str]:
        """Return, by name, the schema keyword of each declared constraint no value of the field's type takes.

        Only a type whose every value is the instance of a model is decided: Pydantic applies a constraint to the value
        the type validates to and raises ``TypeError`` where that value cannot take it, as the instance of a root
        model, an object model, a dataclass or a plain enum (``DataTypeManager.model_value_constraint_keywords``, which
        reads the models the type names as it is written, with the tables of ``_TYPE_MANAGER``). The field assembly
        keeps such constraints, as the item counts beside a model (row ``legacy-property-counts-beside-models``), for
        the written type to decide, as msgspec decides its ``Meta``. A constraint ``Field()`` never writes
        (``_UNWRITTEN_CONSTRAINT_ARGUMENTS``) is left to the call.
        """
        if (
            taken := self._TYPE_MANAGER.model_value_constraint_keywords(
                self.data_type, self.target_version_key(self.data_type), _model_of_reference
            )
        ) is None:
            return {}
        keywords = _constraint_keywords_of(type(cast("Constraints", self.constraints)))
        return {
            key: keyword
            for key in declared
            if key not in self._UNWRITTEN_CONSTRAINT_ARGUMENTS
            and (keyword := keywords[key]) in _applicability.TYPE_DEPENDENT_KEYWORDS
            and keyword not in taken
        }

    def _has_strict_decimal(self) -> bool:
        """Return whether the field's type, or a member of the union it is, is a strict ``Decimal``, aliased or not.

        Pydantic has no strict ``Decimal`` class, so the field writes the strictness among its ``Field()`` arguments.
        """
        return any(
            data_type.strict
            and (import_ := data_type.import_) is not None
            and _import_key(import_) == _import_key(IMPORT_DECIMAL)
            for data_type in (self.data_type, *self.data_type.data_types)
        )

    def _has_anyurl_outside_container(self) -> bool:
        def has_anyurl(data_type: DataType, *, inside_container: bool) -> bool:
            is_container = inside_container or data_type._is_container  # noqa: SLF001
            if data_type.import_ == IMPORT_ANYURL:
                return not is_container
            return any(has_anyurl(child, inside_container=is_container) for child in type_children(data_type))

        return has_anyurl(self.data_type, inside_container=False)

    def _get_default_factory_for_optional_nested_model(self) -> _NestedModelFactory | None:
        """Get default_factory for optional nested Pydantic model fields.

        Returns the factory of the nested model if the field type references a BaseModel, otherwise None.
        """
        return _nested_model_factory(self, BaseModelBase, assigns=self.use_annotated)

    @override
    def _has_default_for_nested_model_factory(self) -> bool:
        """Preserve optional None defaults retained by Pydantic model templates."""
        if self.default is None and self.data_type.is_optional:
            return True
        return super()._has_default_for_nested_model_factory()

    @override
    def enable_structured_default_validation(self) -> bool:
        """Return whether the Pydantic validation of the structured default is still to write (``validate_default``)."""
        return self.extras.get("validate_default") is not True

    def _process_field_arguments(self, args: _FieldArguments) -> None:
        """Adjust the ``Field()`` arguments to the Pydantic version of the output model."""

    def _effective_default_factory(self, configured: Kwarg | None, args: _FieldArguments | None = None) -> Kwarg | None:
        """Return the default factory the field's facts give it: the declared one, or a nested model's.

        A declared factory of a required field, or a ``None`` one, goes to ``args`` as omitted.
        """
        if requires_value(self) or (_default_state(self.default) == "value" and configured is None):
            if configured is not None and args is not None:
                args.omit_entry(configured, "factory-not-applicable", _FACTORY_NOT_APPLICABLE)
            return None
        if configured is not None and configured.value is not None:
            return configured
        if configured is not None and args is not None:
            args.omit_entry(configured, "none-value", _NONE_VALUE)
        if (
            self._takes_nested_model_factory()
            and (nested := self._get_default_factory_for_optional_nested_model()) is not None
        ):
            return Kwarg("default_factory", nested, NESTED_MODEL_FACTORY)
        return None

    def _get_effective_default_factory(self) -> Any:
        """Return the current effective factory without depending on a previous render."""
        if self.is_class_var:
            return None
        configured = (
            Kwarg("default_factory", self.extras["default_factory"], _DECLARED_FACTORY, ("extra:default_factory",))
            if self.has_default_factory
            else None
        )
        return None if (factory := self._effective_default_factory(configured)) is None else factory.value

    def _warned_omissions(self) -> tuple[list[Omitted], bool]:
        """Return the declared constraints the field is generated without and warns about, and whether AnyUrl drops.

        They are the constraints of a field whose type holds ``AnyUrl`` outside a container, those its type does not
        take (``untaken_constraints``) and the arguments ``--type-overrides`` replaced.
        """
        constraints = self.constraints
        anyurl = constraints is not None and self._drops_constraints_for_anyurl()
        untaken, minimums = self.untaken_constraints
        overridden = self.overridden_constraints
        if not anyurl and not overridden and type(untaken) is dict and not untaken:
            return [], False
        omitted: list[Omitted] = []
        if constraints is not None and anyurl:
            keywords = _constraint_keywords_of(type(constraints))
            omitted.extend(
                Omitted(
                    f"constraint:{name}",
                    value,
                    "anyurl",
                    Why(_ANYURL, keywords[name]),
                    warns=value is not None,
                )
                for name, value in constraints._exclude_unset_dump.items()  # noqa: SLF001
            )
        omitted.extend(
            Omitted(
                f"untaken:{key}",
                value,
                "untaken-by-type",
                Why(UNTAKEN_BY_TYPE, key),
                warns=True,
                detail=minimums.get(key),
            )
            for key, value in untaken.items()
        )
        if overridden:
            replaced, count = overridden
            omitted.append(
                Omitted("override", count, "override-type-does-not-take", TYPE_OVERRIDE, warns=True, detail=replaced)
            )
        return omitted, anyurl

    def _drops_constraints_for_anyurl(self) -> bool:
        """Return whether the field writes no constraint because its type holds ``AnyUrl`` outside a container."""
        return (
            self.constraints is not None
            and self._constraints_blocked_by(anyurl_outside_container=self._has_anyurl_outside_container()) == "anyurl"
        )

    def _constraint_arguments(
        self, omitted: list[Omitted], *, anyurl: bool, beside_models: bool = True
    ) -> dict[str, Kwarg]:
        """Return the ``Field()`` arguments that write the field's constraints; those it cannot write go to ``omitted``.

        A field whose type holds ``AnyUrl`` outside a container (``anyurl``, which ``_warned_omissions`` omits) writes
        none, nor does a field whose call cannot write them (``_constraints_blocked_by``); ``beside_models`` leaves out
        those that no value of a type of model instances takes (``_normalized_constraint_arguments``).
        """
        if (constraints := self.constraints) is None or anyurl:
            return {}
        if (blocked := self._constraints_blocked_by()) is not None:
            omitted.extend(
                Omitted(f"constraint:{key}", value, blocked, Why(_CONSTRAINT, key))
                for key, value in constraints._exclude_unset_dump.items()  # noqa: SLF001
            )
            return {}
        return self._normalized_constraint_arguments(omitted, beside_models=beside_models)

    def _written_constraint_arguments(self) -> dict[str, object]:
        """Return the constraint arguments the field's ``Field()`` call writes, by name, with the values it writes.

        They leave out what the call cannot write (``_constraint_arguments``) and what ``Field()`` of the output model
        cannot express (``_UNWRITTEN_CONSTRAINT_ARGUMENTS``).
        """
        return {
            name: argument.value
            for name, argument in self._constraint_arguments([], anyurl=self._drops_constraints_for_anyurl()).items()
            if name not in self._UNWRITTEN_CONSTRAINT_ARGUMENTS and argument.value is not None
        }

    @property
    @override
    def written_constraints(self) -> dict[str, Any]:
        """The constraint values the field's ``Field()`` call writes, by schema keyword, as its render plan writes them.

        They leave out what the call cannot write (``_constraint_arguments``) and what ``Field()`` of the output model
        cannot express (``_UNWRITTEN_CONSTRAINT_ARGUMENTS``); a class variable writes none. They keep those that no
        value of a type of model instances takes, which the call leaves out only after the decision phase, which reads
        these, has left out the keywords beside a union whose every member keeps the check (#6022).
        """
        written = (
            set()
            if self.is_class_var
            else {
                item
                for name, argument in self._constraint_arguments(
                    [], anyurl=self._drops_constraints_for_anyurl(), beside_models=False
                ).items()
                if name not in self._UNWRITTEN_CONSTRAINT_ARGUMENTS and argument.value is not None
                for item in argument.items
            }
        )
        if not written:
            return {}
        constraints = cast("Constraints", self.constraints)
        keywords = _constraint_keywords_of(type(constraints))
        return {
            keywords[name]: value
            for name, value in constraints._exclude_unset_dump.items()  # noqa: SLF001
            if f"constraint:{name}" in written
        }

    def _render_plan_text(self, plan: FieldRenderPlan) -> tuple[object, ...]:
        """Return what the field writes from ``plan``, to compare a frozen plan with a rebuilt one."""
        return (
            *self._plan_text(plan)[:3],
            plan.annotation_form,
            plan.has_default_factory_in_field,
            plan.default.missing_sentinel,
            None if plan.annotated_call is None else self._call_arguments(plan.annotated_call),
            tuple((omitted.item, omitted.reason, omitted.warns, omitted.detail) for omitted in plan.omitted),
        )

    def _declared_render_items(self) -> frozenset[str]:
        """Return the items the field declares that its render plan must write or omit."""
        items = {f"extra:{key}" for key in self.extras if key not in self._EXCLUDE_FIELD_KEYS}
        if self.alias is not None:
            items.add("alias")
        if self.constraints is not None:
            items.update(f"constraint:{key}" for key in self.constraints._exclude_unset_dump)  # noqa: SLF001
        items.update(f"untaken:{key}" for key in self.untaken_constraints[0])
        if self.overridden_constraints:
            items.add("override")
        if self.validation_aliases:
            items.add("validation_aliases")
        if self.serialization_alias is not None:
            items.add("serialization_alias")
        if self.use_frozen_field and self.read_only:
            items.add("read_only")
        return frozenset(items)

    def _field_arguments(self, omitted: list[Omitted], *, anyurl: bool) -> _FieldArguments:
        """Build the ``Field()`` arguments and the default factory of a field that is no class variable."""
        args = _FieldArguments(omitted)
        for key, value in {k: v for k, v in self.extras.items() if k not in self._EXCLUDE_FIELD_KEYS}.items():
            args.put(key, value, Why(_EXTRA, key), (f"extra:{key}",))
        if self.alias is not None:
            args.put("alias", self.alias, EXPLICIT_ALIAS, ("alias",))
        for name, argument in self._constraint_arguments(args.omitted, anyurl=anyurl).items():
            args.put(name, argument.value, argument.why, argument.items)

        if self.use_field_description:
            args.pop("description", "use-field-description", _USE_FIELD_DESCRIPTION)

        self._process_field_arguments(args)
        _put_discriminator_last(args)
        args.factory = self._effective_default_factory(args.take("default_factory"), args)
        return args

    def _call_default_factory(self, args: _FieldArguments) -> Kwarg | None:  # noqa: PLR6301
        """Return the default factory the call writes: the one the field's facts give it."""
        return args.factory

    @override
    def _build_render_plan(self) -> FieldRenderPlan:
        """Build the field's render plan from its facts as they are now."""
        omitted, anyurl = self._warned_omissions()
        if self.is_class_var:
            accounted = {omission.item for omission in omitted}
            omitted.extend(
                Omitted(item, None, "class-var", _CLASS_VAR)
                for item in sorted(self._declared_render_items() - accounted)
            )
            return FieldRenderPlan(
                annotation_form="classvar",
                call=None,
                default=FieldDefault(self.default, missing_sentinel=False, why=DEFAULT_VALUE),
                has_default_factory_in_field=False,
                omitted=tuple(omitted),
                symbol_imports=(),
                why=_CLASS_VAR,
            )
        args = self._field_arguments(omitted, anyurl=anyurl)
        default = self._field_default(missing=self._uses_missing_sentinel(factory_present=args.factory is not None))
        annotated_call = _variants_call(args) if default.missing_sentinel else None
        kwargs: list[Kwarg] = []
        for argument in args.kwargs():
            if argument.value is None:
                args.omit_entry(argument, "none-value", _NONE_VALUE)
            else:
                kwargs.append(argument)
        factory = self._call_default_factory(args)
        call: CallPlan | None = None
        if kwargs or factory is not None:
            positional: Positional | None = None
            if self.use_annotated:
                pass
            elif requires_value(self) and factory is None and not self.extras.get("validate_default"):
                positional = Positional("required", REQUIRED_FIELD)
            elif (
                factory is None and self.represented_default and not self.should_strip_default_none(keep_optional=True)
            ):
                positional = Positional("default", _DEFAULT_ARGUMENT)
            call = CallPlan(
                positional,
                factory,
                tuple(kwargs),
                default_keyword=self.use_default_kwarg and positional is not None and positional.kind == "default",
                why=_FIELD_CALL,
            )
        elif self.nullable and requires_value(self):
            call = CallPlan(
                Positional("required", _REQUIRED_NULLABLE), None, (), default_keyword=False, why=_FIELD_CALL
            )
        return self._field_render_plan(
            call,
            default,
            has_default_factory_in_field=args.factory is not None and (call is None or call.assigned_factory is None),
            omitted=tuple(args.omitted),
            annotated_call=annotated_call,
        )

    def _field_render_plan(
        self,
        call: CallPlan | None,
        default: FieldDefault,
        *,
        has_default_factory_in_field: bool,
        omitted: tuple[Omitted, ...],
        annotated_call: CallPlan | None = None,
    ) -> FieldRenderPlan:
        """Return the plan of a field that is no class variable: ``call`` after it, ``annotated_call`` on its type."""
        annotated = call is not None and self.use_annotated
        return FieldRenderPlan(
            "annotated" if annotated else "plain",
            call,
            default,
            has_default_factory_in_field,
            omitted,
            (
                *(() if call is None else ((IMPORT_FIELD, call.why),)),
                *_annotated_call_imports(annotated_call),
                *(((_IMPORT_CAST, default.why),) if default.casts else ()),
            ),
            ANNOTATED_ANNOTATION if annotated else PLAIN_ANNOTATION,
            annotated_call=annotated_call,
            written_type=self._written_type(),
        )

    def _field_default(self, *, missing: bool) -> FieldDefault:
        """Return the default the field writes: its value, the ``MISSING`` sentinel, or its value cast to its type."""
        if (why := _default_cast(self)) is not None:
            return FieldDefault(self.default, missing, why, casts=True)
        return FieldDefault(self.default, missing, MISSING_DEFAULT if missing else DEFAULT_VALUE)

    def _written_default(self, default: FieldDefault) -> str:
        """Write what the class body assigns for ``default``: its value, cast to the field's type if it casts it."""
        return _cast_text(self, default.value) if default.casts else represent_python_value(default.value)

    def _uses_missing_sentinel(self, *, factory_present: bool) -> bool:  # noqa: ARG002, PLR6301
        """Return whether the field writes Pydantic's ``MISSING`` sentinel as its default; only Pydantic 2 does."""
        return False

    def _call_arguments(self, call: CallPlan) -> tuple[str, ...]:
        """Return the arguments of ``call`` as written: positional, default factory, then the rest sorted."""
        arguments = sorted(
            keyword_argument(argument.name, represent_python_value(argument.value)) for argument in call.kwargs
        )
        if call.factory is not None and call.assigned_factory is None:
            arguments = [f"default_factory={call.factory.value}", *arguments]
        match call.positional:
            case Positional(kind="required"):
                arguments = ["...", *arguments]
            case Positional(kind="none"):
                arguments = ["None", *arguments]
            case Positional(kind="default"):
                arguments = [self.represented_default, *arguments]
        return tuple(arguments)

    def _plan_text(self, plan: FieldRenderPlan) -> _PydanticFieldRenderPlan:
        """Write the text of the field's call from ``plan``."""
        if plan.annotation_form == "classvar":
            default = plan.default.value
            return _PydanticFieldRenderPlan(
                "" if default is UNDEFINED else represent_python_value(default), None, (), None
            )
        if (call := plan.call) is None:
            return _EMPTY_FIELD_TEXT
        arguments = self._call_arguments(call)
        rendered = self._render_field_call(arguments) if arguments else ""
        return _PydanticFieldRenderPlan(
            rendered=rendered,
            assignment=call_text("Field", (f"default={arguments[0]}", *arguments[1:]))
            if call.default_keyword
            else rendered
            if (assigned := call.assigned_factory) is None
            else self._render_field_call((f"default_factory={assigned}", *arguments)),
            arguments=arguments,
            default_factory=None if call.factory is None else call.factory.value,
        )

    @staticmethod
    def _render_field_call(arguments: tuple[str, ...]) -> str:
        return call_text("Field", arguments)

    def _get_field_render_plan(self) -> _PydanticFieldRenderPlan:
        """Write all Field() views from the field's render plan."""
        return self._plan_text(self._render_plan())

    @override
    def __str__(self) -> str:
        """Return Field() call with all constraints and metadata."""
        return self._get_field_render_plan().rendered

    @property
    @override
    def is_class_var(self) -> bool:
        """Check if this field is a ClassVar."""
        return self.extras.get("x-is-classvar") is True

    @property
    @override
    def type_hint(self) -> str:
        """Get the type hint including ClassVar if applicable."""
        if (plan := frozen_render_plan(self)) is not None:
            is_class_var = plan.annotation_form == "classvar"
        else:
            is_class_var = self.is_class_var
        if is_class_var:
            return subscript_text("ClassVar", (super().type_hint,))
        return super().type_hint

    @property
    @override
    def annotated(self) -> str | None:
        """Get the Annotated type hint if use_annotated is enabled."""
        if not self.use_annotated or self.is_class_var:
            return None
        if not (field := str(self)):
            return None
        return subscript_text("Annotated", (self.type_hint, field))

    @override
    def alias_whole_value(self) -> DataType | None:
        """Return the value a type alias of the field writes: ``Annotated`` with the ``Field()`` call, else None.

        The call is the one ``annotated`` writes where the field has one, else its ``field``.
        """
        call = str(self) if self.annotated else self.field
        if not call:
            return None
        render = _field_render(self)
        imports = self._written_call_imports(None if render.writes_no_call() else render.plan(), statement=True)
        return _annotated_alias_value(self.data_type, call, imports)

    @override
    def _import_state_data_type(self) -> DataType | None:
        return self._import_state_target(
            needs_annotated=self.use_annotated and not self.is_class_var and self._has_field_statement(),
            data_type=self.data_type,
        )

    @property
    @override
    def imports(self) -> tuple[Import, ...]:
        """Get the imports of the type hint, with ``Annotated`` where it writes ``Field()``, then those of the calls.

        The field class is asked first whether it writes ``Field()`` (``_has_field_statement``), so a class outside the
        package can override that hook. A field known to write no call (``writes_no_call``) reads no plan. The calls'
        imports are those of the plan, with those of the ``annotated_call`` the hint writes on its type also where no
        call follows; a field class outside the package imports ``Field`` for its call. A default the class body writes
        cast without a call (``_default_cast``) imports ``cast``. A custom template may write ``Annotated`` itself.
        """
        render = _field_render(self)
        if (
            _HAS_FIELD_STATEMENT_ATTR not in self.__dict__
            and getattr(type(self), _HAS_FIELD_STATEMENT_ATTR) is _DEFAULT_HAS_FIELD_STATEMENT
        ):
            plan = None if render.writes_no_call() else render.plan()
            statement = plan is not None and plan.call is not None
        else:
            statement = self._has_field_statement()
            plan = None if render.writes_no_call() else render.plan()
        annotated_call = None if plan is None else plan.annotated_call
        if not statement and annotated_call is None:
            hint = self._collect_field_imports(needs_annotated=False)
            return hint if _default_cast(self) is None else (*hint, _IMPORT_CAST)
        call = None if plan is None else plan.call
        custom_template = (parent := self.parent) is not None and parent._uses_custom_root_template  # noqa: SLF001
        alone = not custom_template and call is not None and not call.kwargs and call.assigned_factory is not None
        needs_annotated = statement and self.use_annotated and not self.is_class_var and not alone
        hint = self._collect_field_imports(needs_annotated=needs_annotated)
        return (*hint, *self._written_call_imports(plan, statement=statement))

    def _written_call_imports(self, plan: FieldRenderPlan | None, *, statement: bool) -> tuple[Import, ...]:
        """Return the imports of the calls the field writes: those of ``plan``, the field's render plan or None.

        A field class outside the package, or a field without a plan, imports ``Field`` where it writes the call
        (``statement``) and those of the ``annotated_call`` of the plan.
        """
        if plan is not None and _package_class(type(self)):
            return self._call_imports(plan)
        return (
            *((IMPORT_FIELD,) if statement else ()),
            *(import_ for import_, _ in _annotated_call_imports(None if plan is None else plan.annotated_call)),
        )


_HAS_FIELD_STATEMENT_ATTR: Final = "_has_field_statement"
_DEFAULT_HAS_FIELD_STATEMENT: Final = DataModelField.__dict__[_HAS_FIELD_STATEMENT_ATTR]


class BaseModelBase(DataModel, ABC):
    """Abstract base class for Pydantic BaseModel implementations."""

    REQUIRES_RUNTIME_IMPORTS_WITH_RUFF_CHECK: ClassVar[bool] = True
    _FREEZES_FIELD_RENDER_PLANS: ClassVar[bool] = True

    def __init__(self, **arguments: Unpack[DataModelArgumentsWithoutMethods]) -> None:
        """Initialize the BaseModel with fields and configuration."""
        methods = [field.method for field in arguments["fields"] if field.method]
        super().__init__(**arguments, methods=methods)

    @cached_property
    @override
    def template_file_path(self) -> Path:
        """Get the template file path with backward compatibility support."""
        # This property is for Backward compatibility
        # Current version supports '{custom_template_dir}/BaseModel.jinja'
        # But, Future version will support only '{custom_template_dir}/pydantic/BaseModel.jinja'
        if (custom_template_file_path := self._custom_template_path(Path(self.TEMPLATE_FILE_PATH).name)) is not None:
            return custom_template_file_path.resolve()
        return super().template_file_path


_rebuild_model_with_datamodel_namespace(DataModelField)
