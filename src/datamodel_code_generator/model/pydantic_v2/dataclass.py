"""Pydantic v2 dataclass model generator.

Generates pydantic.dataclasses.dataclass decorated classes with validation support.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from typing_extensions import override

from datamodel_code_generator._target_unicode import is_python_name
from datamodel_code_generator.imports import IMPORT_ANNOTATED
from datamodel_code_generator.model import DataModelFieldBase, _rebuild_model_with_datamodel_namespace
from datamodel_code_generator.model import dataclass as _dataclass_module
from datamodel_code_generator.model._decisions.assignment import (
    PydanticDataclassWritten,
    excluded_from_init,
    participates_in_constructor,
    requires_value,
)
from datamodel_code_generator.model._render_plan import FORCED_ASSIGNMENT, CallPlan, Kwarg, Positional, RuleId, Why
from datamodel_code_generator.model.base import (
    _KEEP_INHERITED_DATACLASS_CONFIG_TEMPLATE_DATA_KEY,
    UNDEFINED,
    _classify_field_assignment,
    _find_base_classes,
    _has_opaque_custom_base,
    _nested_model_factory,
    _NestedModelFactory,
    _order_refusals,
    _reference_names_model,
    _unbuilt_default,
    _ValueFactory,
    get_effective_fields,
)
from datamodel_code_generator.model.dataclass import _DataclassReuseMixin
from datamodel_code_generator.model.pydantic_v2._config import (
    ConfigAttribute,
    build_base_config_parameters,
    config_attributes,
)
from datamodel_code_generator.model.pydantic_v2._output_context import (
    ANNOTATED_CONSTRAINTS_CONTEXT as _ANNOTATED_CONSTRAINTS_CONTEXT,
)
from datamodel_code_generator.model.pydantic_v2.base_model import (
    _ALIAS_GENERATOR_TEMPLATE_DATA_KEY,
    _built_bases,
    _config_dict_items,
    _ConfigValueT,
    _merged_config_items,
    _PydanticV2Model,
    has_lookaround_pattern,
)
from datamodel_code_generator.model.pydantic_v2.base_model import (
    Constraints as _Constraints,
)
from datamodel_code_generator.model.pydantic_v2.base_model import (
    DataModelField as DataModelFieldV2,
)
from datamodel_code_generator.model.pydantic_v2.imports import IMPORT_PYDANTIC_DATACLASS
from datamodel_code_generator.model.pydantic_v2.version import _includes_dict_key_reference_classes, model_target_meets
from datamodel_code_generator.python_literal import represent_python_value
from datamodel_code_generator.types import _writes_alias_annotated_value

has_field_assignment = _dataclass_module.has_field_assignment
_MUTABLE_DEFAULT_FACTORY = Why(RuleId("D4.default.dataclass-mutable-factory"), keyword="default")
_VISIBLE_METADATA = Why(RuleId("D11.pydantic-dataclass.visible-metadata"), option="--use-annotated")
"""The dataclass must see the call's metadata: the call follows a plain annotation instead of going into it."""


def _has_pydantic_dataclass_field_assignment(field: DataModelFieldBase) -> bool:
    """Return whether ``dataclass.jinja2`` writes an assignment for the field.

    A ``None`` default that ``--strip-default-none`` strips stays when the rendered annotation admits None.
    """
    return _classify_field_assignment(field, "pydantic-dataclass").assigned


def _construction_order_key(field: DataModelFieldBase) -> bool:
    """Return whether the class body gives the field a default whatever its rendered type turns out to be.

    A ``None`` default that ``--strip-default-none`` keeps only for a type that admits None counts as no default
    here, as the type is final later; constructor ordering then puts such a field after the fields without one.
    """
    return _classify_field_assignment(field, "pydantic-dataclass").construction_assigned


def _get_pydantic_dataclass_field_default_info(field: DataModelFieldBase) -> tuple[bool, bool]:
    """Return Pydantic dataclass constructor-default semantics."""
    return field._get_constructor_default_info()  # noqa: SLF001  # output-owned field policy hook


def _pydantic_dataclass_field_participates_in_constructor(field: DataModelFieldBase) -> bool:
    return participates_in_constructor(
        "pydantic-dataclass", init_excluded=excluded_from_init(field), class_var=field.is_class_var
    )


if TYPE_CHECKING:
    from collections import defaultdict
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from pathlib import Path

    from datamodel_code_generator.enums import DataclassArguments
    from datamodel_code_generator.imports import Import
    from datamodel_code_generator.model._decisions.assignment import AssignmentRow
    from datamodel_code_generator.model._render_plan import FieldRenderPlan
    from datamodel_code_generator.model.base import BaseClassDataType, DataModel, _InheritedRegime
    from datamodel_code_generator.model.pydantic_base import _FieldArguments, _PydanticFieldRenderPlan
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType

Constraints = _Constraints


class DataClass(_DataclassReuseMixin, _PydanticV2Model):
    """DataModel implementation for Pydantic v2 dataclasses."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "pydantic_v2/dataclass.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_PYDANTIC_DATACLASS,)
    SUPPORTS_FIELD_RENAMING: ClassVar[bool] = True
    SUPPORTS_FIELD_TYPE_RENAMING: ClassVar[bool] = True
    EVALUATES_ANNOTATIONS_IN_BASES: ClassVar[bool] = True
    _INHERITED_ATTRIBUTE_REGIMES: ClassVar[tuple[_InheritedRegime, ...]] = ("wraps-inherited", "sets-collected")
    _SETS_INHERITED_DEFAULTS: ClassVar[bool] = True
    _EVALUATES_COLLECTED_ANNOTATIONS: ClassVar[bool] = True
    _ORDERS_FIELDS_FOR_CONSTRUCTION: ClassVar[bool] = True
    FIELD_ASSIGNMENT_CHECKER = staticmethod(_has_pydantic_dataclass_field_assignment)
    FIELD_DEFAULT_CLASSIFIER = staticmethod(_get_pydantic_dataclass_field_default_info)
    FIELD_PARTICIPATES_IN_CONSTRUCTOR = staticmethod(_pydantic_dataclass_field_participates_in_constructor)
    FIELD_CONSTRUCTION_ORDER_KEY = staticmethod(_construction_order_key)
    _ASSIGNMENT_ROW: ClassVar[AssignmentRow | None] = "pydantic-dataclass"
    _FREEZES_FIELD_RENDER_PLANS: ClassVar[bool] = True
    USES_DATACLASS_ARGUMENTS: ClassVar[bool] = True
    SUPPORTS_REQUIRED_INHERITED_FIELD_ASSIGNMENT: ClassVar[bool] = True
    REQUIRES_EXPLICIT_INHERITED_FACTORY_OVERRIDE: ClassVar[bool] = True
    REQUIRED_ASSIGNMENT_COUNTS_AS_CONSTRUCTOR_DEFAULT: ClassVar[bool] = True
    REQUIRES_RUNTIME_IMPORTS_WITH_RUFF_CHECK: ClassVar[bool] = True
    SUPPORTS_DISCRIMINATOR: ClassVar[bool] = True
    SUPPORTS_KW_ONLY: ClassVar[bool] = True
    _READ_BY_PYDANTIC: ClassVar[bool] = True
    _CHECKS_CONSTRAINTS: ClassVar[bool] = True
    SUPPORTS_ANNOTATED_CONSTRAINTS: ClassVar[bool] = True
    ANNOTATED_CONSTRAINTS_CONTEXT: ClassVar[object | None] = _ANNOTATED_CONSTRAINTS_CONTEXT
    _INCLUDE_DICT_KEY_REFERENCE_CLASSES = staticmethod(_includes_dict_key_reference_classes)
    _CONFIG_ATTRIBUTES_V2: ClassVar[list[ConfigAttribute]] = config_attributes(by_name="populate_by_name", frozen=False)
    _CONFIG_ATTRIBUTES_V2_11: ClassVar[list[ConfigAttribute]] = config_attributes(
        by_name="validate_by_name", frozen=False
    )
    _CONFIG_ITEMS_KEY: ClassVar[str] = "_safe_config_items"
    _CONFIG_AS_CONFIG_DICT: ClassVar[bool] = False
    _OVERWRITES_REGEX_ENGINE: ClassVar[bool] = True
    _FOLLOWS_PATTERN_REFERENCES: ClassVar[bool] = True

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
        """Initialize pydantic v2 dataclass with sorted fields and ConfigDict support."""
        super().__init__(
            reference=reference,
            fields=self.order_fields_for_construction(fields),
            decorators=decorators,
            base_classes=base_classes,
            custom_base_class=custom_base_class,
            custom_template_dir=custom_template_dir,
            extra_template_data=extra_template_data,
            methods=methods,
            path=path,
            description=description,
            default=default,
            nullable=nullable,
            keyword_only=keyword_only,
            frozen=frozen,
            treat_dot_as_module=treat_dot_as_module,
            dataclass_arguments=self.resolve_dataclass_arguments(
                dataclass_arguments, frozen=frozen, keyword_only=keyword_only
            ),
        )

        self._set_deprecated_decorator()

        config_parameters = build_base_config_parameters(
            extra_template_data=self.extra_template_data,
            all_data_types=self.all_data_types,
            config_attributes_v2=self._CONFIG_ATTRIBUTES_V2,
            config_attributes_v2_11=self._CONFIG_ATTRIBUTES_V2_11,
        )
        self._record_template_data_extra()
        if config_items := _config_dict_items(self.extra_template_data.get("config")):
            config_parameters.update(config_items)

        if config_parameters:
            self._store_config(config_parameters)

        self._lookaround_regex_engine_checked = False

    @classmethod
    @override
    def config_left_without_generic_base_class(cls, config: dict[str, object]) -> Mapping[str, object]:
        """Return the ``ConfigDict`` items ``__init__`` writes from the run-level ``config``."""
        return build_base_config_parameters(
            extra_template_data=config,
            all_data_types=(),
            config_attributes_v2=cls._CONFIG_ATTRIBUTES_V2,
            config_attributes_v2_11=cls._CONFIG_ATTRIBUTES_V2_11,
        )

    @override
    def orders_required_assignments_before_defaults(self) -> bool:
        """Order required ``= Field(...)`` fields first only for an explicit target that needs it.

        Pydantic 2.13+ rejects a required field after a default in ``inspect.signature``. An unset or older
        target keeps the schema order, which positional construction follows on every release.
        """
        return model_target_meets(self, "pydantic.dataclass_signature_order")

    @override
    def keeps_assignment_with_required_fields(self, field: DataModelFieldBase) -> bool:
        """Keep a required field that only its alias makes an assignment before the fields with defaults.

        Targets before Pydantic 2.4 write a non-identifier alias of an ``Annotated`` field as an assignment,
        which the newer targets leave in ``Annotated`` among the required fields.
        """
        return getattr(field, "assigned_only_for_alias", False)

    @override
    def class_attribute_hides_named_type(
        self, field: DataModelFieldBase, *, assigned: bool, resolved_late: bool, as_string: bool
    ) -> bool:
        """Return whether a class attribute named like the field hides the type that its annotation names.

        From a string Pydantic 2.10 resolves the name of the class itself before its attributes, and a field of
        a class with slots stays an attribute once the class exists.
        """
        if (
            as_string
            and any(
                (reference := data_type.reference) is not None and _reference_names_model(reference, self)
                for data_type in field.data_type.all_data_types
            )
            and model_target_meets(self, "pydantic.dataclass_own_name")
        ):
            return False
        return super().class_attribute_hides_named_type(
            field, assigned=assigned, resolved_late=resolved_late, as_string=as_string
        ) or (resolved_late and self._holds_slots())

    @override
    def _inherited_default_bindings(self) -> dict[str, Literal["none", "object"]]:
        """Return the inherited defaults that the Pydantic releases the target admits set on the class.

        Pydantic 2.0 sets the default of every field of the class's ``__dataclass_fields__`` that its constructor takes
        with a value, the inherited ones too, and evaluates the annotations in ``vars(cls)`` next; from 2.1 it sets only
        those of the class body, which the own field names decide (``pydantic.dataclass_body_namespace``).
        """
        if model_target_meets(self, "pydantic.dataclass_body_namespace"):
            return {}
        return super()._inherited_default_bindings()

    @override
    def collected_annotation_owners(self) -> dict[str, DataModel]:
        """Return the base declaring each inherited field whose annotation Pydantic evaluates in this class.

        Pydantic before 2.10 evaluates the annotation of every field of the class's ``__dataclass_fields__`` while it
        builds the class, in the namespace of the class: an inherited one as the base that ``__dataclass_fields__``
        takes it from declares it. From 2.10 each base evaluates the fields its own class body declares, in its own
        namespace. The releases the target admits evaluate each.
        """
        if model_target_meets(self, "pydantic.dataclass_declaring_namespace"):
            return {}
        return super().collected_annotation_owners()

    @override
    def _inherited_attribute_regimes(self) -> tuple[_InheritedRegime, ...]:
        """Return how the Pydantic releases the target admits bind the inherited names where a ``FieldInfo`` is nearest.

        Python finds the attribute of a name in the nearest class of the method resolution order that holds one, which
        is the ``FieldInfo`` of a base that assigns ``Field()`` without a value default. Pydantic 2.6 to 2.11 copy it
        into the class (``wraps-inherited``), which a target of 2.12 does not admit; from 2.1 Pydantic replaces it with
        the default of the field that ``__dataclass_fields__`` collects, where that has a value (``sets-collected``).
        Both evaluate a subclass's annotations in the class as a base from 2.10.
        """
        regimes = super()._inherited_attribute_regimes()
        if model_target_meets(self, "pydantic.dataclass_own_field_wrapping"):
            return tuple(regime for regime in regimes if regime != "wraps-inherited")
        return regimes

    @override
    def assign_forward_reference_fields(self, positions: Mapping[str, int], index: int) -> bool:
        """Write fields that name a later model by assignment, keeping required fields before defaults."""
        if not super().assign_forward_reference_fields(positions, index):
            return False
        self.fields[:] = self.order_fields_for_construction(self.fields)
        return True

    def _apply_lookaround_regex_engine(self) -> None:
        """Force the python-re regex engine when a lookaround pattern is reachable.

        The patterns of every model the fields reach count (``_own_patterns_select_python``). Runs lazily because
        referenced patterns are only linked after ``__init__``; the result is memoized to keep ``imports`` cheap.
        """
        if self._lookaround_regex_engine_checked:
            return
        self._lookaround_regex_engine_checked = True
        if self._own_patterns_select_python():
            self._select_python_regex_engine()

    @classmethod
    @override
    def _select_engines_for_bases(cls, models: list[DataModel], selected: set[int]) -> None:
        """Select ``python-re`` in each dataclass whose config builds a base's pattern that needs it; return its users.

        Pydantic builds the fields a dataclass inherits again with the config it applies, its own, else its first
        base's, so a dataclass whose config lacks the engine fails at import (#7452). The dataclasses whose config it
        would take decide first (``_config_chain``), after every other reason to select the engine, so the engine is
        selected here only where nothing else selected it. ``selected`` gains the dataclasses
        that apply such a config, their own or the one they take (``_engine_owner``).
        """
        decided: dict[int, bool] = {}
        for model in models:
            if isinstance(model, DataClass):
                DataClass._decide_engine_for_bases(model, decided)
        selected.update(
            id(model)
            for model in models
            if isinstance(model, DataClass) and decided[id(DataClass._engine_owner(model))]
        )

    def _engine_owner(self) -> DataClass:
        """Return the dataclass whose config gives the engine the dataclass applies.

        The nearest of ``_config_chain`` whose own config names an engine, else the last; without
        ``--keep-inherited-dataclass-config`` only the last has a config of its own.
        """
        chain = self._config_chain()
        return next(
            (member for member in chain if "regex_engine" in dict(DataClass._rendered_config_items(member))),
            chain[-1],
        )

    @classmethod
    @override
    def _store_inherited_configs(cls, models: list[DataModel]) -> None:
        """Write into each config of a dataclass the items it applies from its first dataclass base.

        Row ``legacy-dataclass-own-config-drops-taken-config``: only with ``--keep-inherited-dataclass-config``. A
        dataclass with a config of its own writes the items of the config its first dataclass base applies that it
        does not set (``_inherited_config``). It runs after the last writer of a dataclass config, every engine route
        of ``finalize_type_alias_users`` included, and every reader before it already read the items it writes
        (``_applied_config``); the items a base gets here are the ones its subclasses read, so the order of
        ``models`` does not matter.
        """
        for model in models:
            if isinstance(model, DataClass):
                DataClass._store_inherited_config(model)

    def _store_inherited_config(self) -> None:
        """Write the items of the first dataclass base into the dataclass's own config, where it adds any."""
        if not (self._keeps_inherited_config() and self._rendered_config_items()):
            return
        if (inherited := self._inherited_config()) != dict(_config_dict_items(self.extra_template_data.get("config"))):
            self._store_config(inherited)
            self.invalidate_render_caches()

    def _decide_engine_for_bases(self, decided: dict[int, bool]) -> None:
        """Select ``python-re`` where a base's pattern needs it, once the dataclasses whose config it takes decided.

        The config the dataclass gets keeps every item of the config it applied (#7452).
        """
        if id(self) in decided:
            return
        decided[id(self)] = False
        for base in self._config_chain()[1:]:
            DataClass._decide_engine_for_bases(base, decided)
        if self._inherited_patterns_select_python():
            self._select_python_regex_engine(taken_config=self._taken_config())
            decided[id(self)] = True

    def _inherited_patterns_select_python(self) -> bool:
        """Return whether a string pattern of a base needs ``python-re`` that the config the dataclass applies lacks.

        Only the declarations the dataclass inherits count (``_declarations_built_again``), not those it redeclares. A
        configured base class the generator does not read may set the engine, so a config it may set is kept. A
        pattern ``re.compile`` wraps runs on Python's ``re`` whatever the config, so it does not count.
        """
        if not has_lookaround_pattern(self._declarations_built_again(), include_compiled=False, surrogates=False):
            return False
        for base in [base for base in _built_bases(self) if isinstance(base, DataClass) and base is not self]:
            DataClass._apply_lookaround_regex_engine(base)
        items, known = self.applied_config()
        return (known is None or "regex_engine" in known) and items.get("regex_engine") != '"python-re"'

    @override
    def _takes_engine_of(self, base: DataModel) -> bool:
        """Return whether the engine a base selects reaches the dataclass: not where its own config names one.

        With ``--keep-inherited-dataclass-config`` a config of its own takes the other items of the base, and an
        engine it names stays whatever the base selects. Without it a dataclass with a config of its own takes none.
        """
        return self._takes_config_of(base) and "regex_engine" not in dict(self._rendered_config_items())

    @override
    def _takes_config_of(self, base: DataModel) -> bool:
        """Return whether the dataclass applies the config of a base: its first, where it has no config of its own.

        With ``--keep-inherited-dataclass-config`` a config of its own keeps the items of that base too.
        """
        return (
            (self._keeps_inherited_config() or not self._rendered_config_items())
            and bool(self.base_classes)
            and (reference := self.base_classes[0].reference) is not None
            and reference.source is base
        )

    @override
    def _config_items_to_keep(self) -> dict[str, object]:
        """Return the items of the config the dataclass takes from a base (``_taken_config``), then its own."""
        return {**dict(_config_dict_items(self._taken_config())), **super()._config_items_to_keep()}

    @override
    def _fields_built_with_config(self) -> tuple[DataModelFieldBase, ...]:
        """Return the fields of the dataclass and of its bases, which it builds again with the config it applies."""
        return get_effective_fields(self)

    @override
    def _bases_without_inherited_config(self) -> list[BaseClassDataType]:
        """Return the bases after the first, or every base where the dataclass has a config of its own.

        A dataclass takes the config of its first base only where it has none of its own (``_applied_config_items``),
        or with ``--keep-inherited-dataclass-config``, and builds the fields of every base with the config it applies.
        """
        return (
            self.base_classes
            if self._rendered_config_items() and not self._keeps_inherited_config()
            else self.base_classes[1:]
        )

    @override
    def _builds_patterns_with_python_engine(self) -> bool:
        """Return whether the config the dataclass applies selects ``python-re``, once it selected its engine."""
        self._apply_lookaround_regex_engine()
        return super()._builds_patterns_with_python_engine()

    @override
    def _applied_config(self, visiting: frozenset[int] = frozenset()) -> tuple[dict[str, str], frozenset[str] | None]:
        """Return the config items Pydantic applies: the dataclass's own, else all of its first dataclass base's.

        With ``--keep-inherited-dataclass-config`` the items of the bases the dataclass does not set come first
        (``_chain_config``), as the config it writes holds them (``_store_inherited_configs``). Without any, a
        configured base class the generator does not read may give them all (``_config_chain``).
        """
        if items := _chain_config(chain := self._config_chain(), DataClass._rendered_config_items):
            return items, None
        return {}, frozenset() if _has_opaque_custom_base(owner := chain[-1], owner.BASE_CLASS) else None

    def _config_owner(self) -> DataClass:
        """Return the dataclass whose config the dataclass applies: the first of ``_config_chain`` with a config."""
        chain = self._config_chain()
        return next((member for member in chain if DataClass._rendered_config_items(member)), chain[-1])

    def _taken_config(self) -> object:
        """Return the config of the base whose config the dataclass applies, as it has none of its own, else None.

        It is the config that base applies (``_inherited_config``): with ``--keep-inherited-dataclass-config`` the
        items of its own bases come first, as it writes them once every config is final.
        """
        return None if (owner := self._config_owner()) is self else DataClass._inherited_config(owner)

    def _inherited_config(self) -> dict[str, object]:
        """Return the config the dataclass writes once it keeps the items of its bases (``_chain_config``)."""
        return _chain_config(
            self._config_chain(), lambda member: _config_dict_items(member.extra_template_data.get("config"))
        )

    def _keeps_inherited_config(self) -> bool:
        """Return whether a config of its own keeps the items of the first dataclass base.

        Row ``legacy-dataclass-own-config-drops-taken-config``: only with ``--keep-inherited-dataclass-config``;
        without it Pydantic applies the config of its own alone and drops those of its base (#7497, #7560).
        """
        return bool(self.extra_template_data.get(_KEEP_INHERITED_DATACLASS_CONFIG_TEMPLATE_DATA_KEY))

    def _config_chain(self) -> list[DataClass]:
        """Return the dataclass, then each first dataclass base whose config the one before takes, as it has none.

        With ``--keep-inherited-dataclass-config`` each takes it with one of its own too. A base on an inheritance
        cycle, which generation rejects later, ends the chain.
        """
        keeps = self._keeps_inherited_config()
        chain = [self]
        while (keeps or not DataClass._rendered_config_items(chain[-1])) and (
            base := next(
                (
                    base
                    for base in _find_base_classes(chain[-1])
                    if isinstance(base, DataClass) and all(base is not seen for seen in chain)
                ),
                None,
            )
        ) is not None:
            chain.append(base)
        return chain

    @property
    @override
    def imports(self) -> tuple[Import, ...]:
        """Return model imports, ensuring the lookaround regex engine config is applied."""
        self._apply_lookaround_regex_engine()
        return super().imports

    @override
    def _refused_dataclass_arguments(self, arguments: Mapping[str, bool]) -> list[str]:
        """Return why ``pydantic.dataclasses.dataclass`` refuses these arguments at import, as every Pydantic 2 does.

        It takes neither ``match_args`` nor ``weakref_slot``, only ``init=False``, and ``order`` needs ``eq``.
        """
        refused = [
            f"Pydantic dataclasses take no {name}" for name in ("match_args", "weakref_slot") if name in arguments
        ]
        if arguments.get("init"):
            refused.append("Pydantic dataclasses take only init=False")
        return refused + _order_refusals(arguments)

    @override
    def render(self, *, class_name: str | None = None) -> str:
        """Render the dataclass, ensuring the lookaround regex engine config is applied."""
        self._apply_lookaround_regex_engine()
        return super().render(class_name=class_name)


def _chain_config(
    chain: Sequence[DataClass], items_of: Callable[[DataClass], Iterable[tuple[str, _ConfigValueT]]]
) -> dict[str, _ConfigValueT]:
    """Return the config items a chain of ``DataClass._config_chain`` applies, each member's own over the deeper ones.

    Without ``--keep-inherited-dataclass-config`` only the last member has items of its own.
    """
    merged: dict[str, _ConfigValueT] = {}
    for member in reversed(chain):
        merged = _merged_config_items(merged.items(), items_of(member))
    return merged


class DataModelField(DataModelFieldV2):
    """Field implementation for Pydantic v2 dataclass models.

    Inherits pydantic v2 Field() constraint handling from DataModelFieldV2.
    """

    _FIELD_ASSIGNMENT_ROW: ClassVar[AssignmentRow] = "pydantic-dataclass"
    WRITES_NO_CALL_WITHOUT_PLAN = None

    _DATACLASS_ASSIGNMENT_KEYS: ClassVar[frozenset[str]] = frozenset({
        "default_factory",
        "init",
        "init_var",
        "kw_only",
        "repr",
    })
    _ALIASES_REQUIRE_ASSIGNMENT: ClassVar[bool] = False

    @override
    def _parent_config_items(self) -> dict[str, str]:
        """Return the config items that Pydantic applies to a parent dataclass, else those of a parent model."""
        if isinstance(parent := self.parent, DataClass):
            return parent._applied_config_items()  # noqa: SLF001
        return super()._parent_config_items()

    @override
    def _alias_generator_name_from_parent(self) -> str | None:
        """Follow only a generator that the dataclass config applies: the template writes no template-data one."""
        if self._pins_aliases() and _ALIAS_GENERATOR_TEMPLATE_DATA_KEY not in self._parent_config_items():
            return None
        return super()._alias_generator_name_from_parent()

    @override
    def _alias_generator_renames(self, name: str) -> bool:
        """Return False without ``--pin-aliases-with-alias-generator``: the dataclass template renders no generator."""
        return self._pins_aliases() and super()._alias_generator_renames(name)

    @override
    def _call_default_factory(self, args: _FieldArguments) -> Kwarg | None:
        """Use dataclass-safe factories for mutable defaults, cast to the field's type where a build is withdrawn.

        A default whose build ``build_default_values`` withdrew (``_unbuilt_default``) holds JSON objects where the type
        names models; its factory casts the value (``_ValueFactory.cast_to``) and the field imports ``cast``
        (``_default_cast``).
        """
        if (factory := super()._call_default_factory(args)) is not None or requires_value(self):
            return factory
        match self.default:
            case list() | dict() | set() as default if _unbuilt_default(self):
                return Kwarg("default_factory", _ValueFactory(default, cast_to=self), _MUTABLE_DEFAULT_FACTORY)
            case list() | dict() | set() as default:
                return Kwarg(
                    "default_factory",
                    f"lambda: {represent_python_value(default)}" if default else type(default).__name__,
                    _MUTABLE_DEFAULT_FACTORY,
                )
        return None

    @override
    def _written_assignment(self) -> PydanticDataclassWritten:
        """Return the call the field renders and whether its ``Field()`` writes a default factory."""
        return PydanticDataclassWritten(
            text=bool(self.field), factory=bool(self._get_field_render_plan().default_factory)
        )

    @override
    def _build_render_plan(self) -> FieldRenderPlan:
        """Add the ``Field(...)`` of a forced assignment, and the plain annotation of a call the dataclass must see."""
        plan = super()._build_render_plan()
        if plan.annotation_form == "classvar":
            return plan
        if (call := plan.call) is None:
            if not self._has_forced_field_assignment:
                return plan
            call = CallPlan(
                Positional("required", FORCED_ASSIGNMENT), None, (), default_keyword=False, why=FORCED_ASSIGNMENT
            )
            plan = self._field_render_plan(
                call,
                plan.default,
                has_default_factory_in_field=plan.has_default_factory_in_field,
                omitted=plan.omitted,
                annotated_call=plan.annotated_call,
            )
        if plan.annotation_form == "annotated" and self._requires_dataclass_field_assignment(
            None if call.factory is None else call.factory.value
        ):
            return replace(plan, annotation_form="plain", why=_VISIBLE_METADATA)
        return plan

    def _writes_visible_metadata(self, plan: FieldRenderPlan) -> bool:
        """Return whether ``plan`` writes the call after a plain annotation for the dataclass to see it."""
        return plan.call is not None and plan.annotation_form == "plain" and self.use_annotated

    @property
    def requires_dataclass_field_assignment(self) -> bool:
        """Check whether Annotated metadata must also be visible to dataclasses."""
        return self._requires_dataclass_field_assignment(self._get_field_render_plan().default_factory)

    def _requires_dataclass_field_assignment(self, default_factory: object) -> bool:
        """Return whether the dataclass must see the call that writes ``default_factory`` (None for no factory)."""
        return self._alias_requires_assignment or self._metadata_requires_assignment(default_factory)

    @property
    def _alias_requires_assignment(self) -> bool:
        return self._ALIASES_REQUIRE_ASSIGNMENT and bool(self.validation_aliases or self.serialization_alias)

    def _metadata_requires_assignment(self, default_factory: object) -> bool:
        return bool(
            self._has_forced_field_assignment
            or not self._DATACLASS_ASSIGNMENT_KEYS.isdisjoint(self.extras)
            or default_factory
        )

    @property
    def assigned_only_for_alias(self) -> bool:
        """Return whether a required ``Annotated`` field is an assignment only because of its alias."""
        return (
            self.use_annotated
            and requires_value(self)
            and self._alias_requires_assignment
            and not self._metadata_requires_assignment(self._get_field_render_plan().default_factory)
        )

    @property
    def dataclass_field(self) -> str | None:
        """Render a Field() assignment that preserves Python dataclass defaults."""
        return self._render_dataclass_field(self._get_field_render_plan())

    def _render_dataclass_field(self, plan: _PydanticFieldRenderPlan) -> str | None:
        """Render a dataclass assignment from an already computed plan."""
        if not plan.rendered:
            return None
        if plan.default_factory or requires_value(self) or self.should_strip_default_none(keep_optional=True):
            return plan.rendered
        if not self.use_annotated:
            return plan.assignment
        if self.default is UNDEFINED and not self.use_missing_sentinel_default:
            return plan.rendered
        default_argument = f"default={self.represented_default}" if self.use_default_kwarg else self.represented_default
        return self._render_field_call((default_argument, *plan.arguments))

    @property
    @override
    def annotated(self) -> str | None:
        """Keep assignments visible to legacy dataclass templates."""
        if self._render_plan().annotation_form != "annotated":
            return None
        return super().annotated

    @property
    @override
    def field(self) -> str | None:
        """Render dataclass-visible metadata on the assignment when required."""
        if self._writes_visible_metadata(plan := self._render_plan()):
            return self._render_dataclass_field(self._plan_text(plan))
        return super().field

    @override
    def _rendered_field_values(self) -> tuple[str | None, str | None]:
        """Keep built-in rendering consistent with the public field properties."""
        plan = self._render_plan()
        text = self._plan_text(plan)
        if self._writes_visible_metadata(plan):
            return self._render_dataclass_field(text), None
        return self._rendered_field_values_from_plan(text)

    @override
    def _get_default_factory_for_optional_nested_model(self) -> _NestedModelFactory | None:
        return _nested_model_factory(self, DataClass)

    @override
    def _collect_field_imports(
        self,
        *,
        needs_annotated: bool,
        data_type: DataType | None = None,
    ) -> tuple[Import, ...]:
        """Drop Annotated from the type hint's imports when dataclass metadata moves to the assignment.

        Row ``legacy.pdc-annotated-strip``: the import goes whenever the dataclass must see the field's metadata, also
        when the type itself writes ``Annotated`` (``NameError`` at import); the module import plan keeps the imports
        the rendered text uses and deletes the row. The imports of the plan's ``annotated_call``, which the hint
        writes on the type, are those of the calls and stay, and so does ``Annotated`` where the hint writes the whole
        value of an alias of another module in place of the alias (``_writes_alias_annotated_value``), which the row
        is older than.
        """
        imports = super()._collect_field_imports(needs_annotated=needs_annotated, data_type=data_type)
        if not (
            self.use_annotated
            and self._requires_dataclass_field_assignment(self._get_field_render_plan().default_factory)
        ) or _writes_alias_annotated_value(data_type or self._hint_data_type()):
            return imports
        return tuple(import_ for import_ in imports if import_ != IMPORT_ANNOTATED)


class DataModelFieldBackport(DataModelField):
    """Dataclass field for targets before Pydantic 2.4, which rejects non-identifier dataclass aliases."""

    _ALIASES_REQUIRE_ASSIGNMENT: ClassVar[bool] = True

    def __init__(self, **data: Any) -> None:
        """Initialize and make non-identifier aliases safe for dataclass signatures."""
        super().__init__(**data)
        for attribute, value in self.alias_form().items():
            setattr(self, attribute, value)

    @override
    def alias_form(self, *, inherits: bool = False) -> dict[str, Any]:
        """Return a non-identifier alias as the validation and serialization aliases the dataclass signature accepts.

        A class with a generated base class takes the signature of that Pydantic dataclass, so the alias stays an
        ``alias=`` there; only a class without a base class builds a signature from the alias, which must be an
        identifier.
        """
        if inherits or self.alias is None or is_python_name(self.alias, self.data_type.python_version):
            return {}
        validation_aliases = list(self.validation_aliases or ())
        if self.alias not in validation_aliases:
            validation_aliases.insert(0, self.alias)
        return {
            "alias": None,
            "validation_aliases": validation_aliases,
            "serialization_alias": self.alias if self.serialization_alias is None else self.serialization_alias,
        }


_rebuild_model_with_datamodel_namespace(DataModelField)
_rebuild_model_with_datamodel_namespace(DataModelFieldBackport)
