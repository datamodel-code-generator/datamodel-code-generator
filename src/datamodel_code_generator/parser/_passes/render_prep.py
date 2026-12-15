"""The render preparation passes (L6, ``RENDER_PREPARATION``): what the models take once every decision is written.

Each pass is a function of the parser and the state of one output module (``_PreparedModule``, as
``_process_single_module`` left it) or of every module (``_FinalizeState``, of ``_finalize_modules``), called from the
pipeline tables of ``parser/_passes/_tables.py``; the parser comes in through ``RenderPrepHost``, which ``Parser``
satisfies structurally. Constructor ordering also runs early, in the module body, under the form of
``--order-constructor-fields-by final-names`` off.

The passes after B1 that write a row of ``tests/checks/freezes.py`` live in one module per group of rows, so that the
freeze list names each row's late writers: ``_type_aliases``, ``_defaults``, ``_constructor_order``,
``_backend_config`` and ``_rendered_nullability``. This module keeps the host, the passes that write no row, the
constructor ordering those passes run, and the validated defaults, which tests call through ``parser.base``.
"""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, Any, Final, cast

from typing_extensions import Protocol

from datamodel_code_generator._graph_links import type_children
from datamodel_code_generator._message_text import english_list, for_count
from datamodel_code_generator._records import record
from datamodel_code_generator.model._decisions.assignment import requires_value
from datamodel_code_generator.model._render_plan import RENDER_READY
from datamodel_code_generator.model.base import (
    DataModel,
    _default_state,
    _model_of_reference,
    ordering_constructor_fields,
)
from datamodel_code_generator.model.enum import Enum, Member
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._passes._default_reading import (
    PydanticValidation,
    deserialized_value,
    read_default,
)
from datamodel_code_generator.parser._passes._import_binding import (
    ModuleImportTarget,
    ReferenceExpressionHost,
    import_references,
)
from datamodel_code_generator.parser._passes._shared import (
    ConstructorInfoHost,
    GenerationStoreHost,
    ImportOptionsHost,
    ModuleMembersHost,
    OutputOptionsHost,
    RecursionFactsHost,
    RootModelTypeHost,
    RuntimeExpressionFlagsHost,
    UnusedModels,
    _context_models,
    _hidden_type_names,
    _unwrap_type_alias,
    assignment_facts_of,
    constructor_base_models,
    get_constructor_field_adjustment,
    get_inherited_constructor_info,
    has_import_override,
    module_member_keys,
    normalize_default_value_constraints,
    register_runtime_expression,
    required_fields_a_default_lacks,
    resolve_default_value_descriptor,
    run_unused_models,
    takes_positional_place,
)
from datamodel_code_generator.parser._passes._warnings import warn_as_parser_base
from datamodel_code_generator.python_literal import (
    PythonCode,
    PythonRuntimeExpression,
    _text_constructor_expression,
    represent_python_value,
    runtime_expression_imports,
)
from datamodel_code_generator.types import DataType, type_expr_of

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence

    from typing_extensions import Unpack

    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.model._render_plan import (
        AssignmentFacts,
        FieldRenderPlan,
        NestedFactoryMetadata,
        PlannedField,
        RenderReady,
    )
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._field_rows import FieldCopyFacts, FieldIdentity
    from datamodel_code_generator.parser._passes._shared import (
        ConstructorPlaces,
        UnusedModelsHolder,
        _ConstructorFieldAdjustment,
        _InheritedConstructorInfo,
    )
    from datamodel_code_generator.parser._passes._state import (
        ModuleContextView,
        ModulePath,
        _FinalizeState,
        _PreparedModule,
    )
    from datamodel_code_generator.parser.generation import GraphBuilder
    from datamodel_code_generator.types import DataTypeManager, DefaultValueDescriptor

__all__ = [
    "InheritedFieldCopies",
    "RenderPrepHost",
    "collect_all_models",
    "collect_live_models",
    "deserialize_default_value",
    "fix_constructor_field_ordering",
    "freeze_field_render_plans",
    "set_validate_default_on_fields",
    "settle_module_unused_models",
    "unbind_hidden_type_fields",
    "validates_structured_default",
]


class RenderPrepHost(
    ConstructorInfoHost,
    RecursionFactsHost,
    ReferenceExpressionHost,
    ModuleMembersHost,
    RuntimeExpressionFlagsHost,
    GenerationStoreHost,
    OutputOptionsHost,
    RootModelTypeHost,
    ImportOptionsHost,
    Protocol,
):
    """The options, run state and hooks of the parser that the render preparation passes read and write."""

    _decimal_default_warning_count: int
    _decimal_default_warning_examples: list[str] | None

    @property
    def _quotes_hidden_types(self) -> bool:
        """Whether annotations are not deferred, so a type that a field hides is written as a string."""

    @property
    def config(self) -> ParserConfig:
        """The parser configuration."""

    @property
    def data_model_field_type(self) -> type[DataModelFieldBase]:
        """The field type of the output."""

    @property
    def data_type_manager(self) -> DataTypeManager:
        """The data type manager of the output."""

    def _copy_model_field(
        self,
        field: DataModelFieldBase,
        *,
        data_type: DataType | None = None,
        register_references: bool = True,
        identity: FieldIdentity | None = None,
        **facts: Unpack[FieldCopyFacts],
    ) -> DataModelFieldBase:
        """Copy a field and its mutable state without copying model references, made with ``identity`` and ``facts``."""

    def _nested_model_default_factory_decision(
        self,
        modules: Sequence[Sequence[DataModel]],
        require_update: Collection[ModelKey],
    ) -> NestedFactoryMetadata:
        """Decide the declaration order and the reference cycles that the nested models' default factories read."""

    def _register_runtime_expression(self) -> None:
        """Mark a parser-owned expression created after the initial import scan."""


_DECIMAL_WARNING_EXAMPLE_LIMIT: Final = 5


@record
class InheritedFieldCopies:
    """The written modules that keyword-only copies of inherited fields go to, and how they name other modules."""

    contexts: Sequence[ModuleContextView]
    internal_modules: set[ModulePath]
    model_path_to_module_name: dict[str, str]


def _assigned_key(model: DataModel) -> Callable[[DataModelFieldBase], bool]:
    """Return the sort key that puts the fields the model's class body assigns after the others.

    A field counts as it takes its place in the constructor (``AssignmentFacts.place_assigned``).
    """
    return lambda field: model._field_assignment_facts(field).place_assigned


def _apply_constructor_field_adjustments(
    builder: GraphBuilder,
    model: DataModel,
    first_adjustment: tuple[DataModelFieldBase, _ConstructorFieldAdjustment],
    adjustments: Iterable[tuple[DataModelFieldBase, _ConstructorFieldAdjustment]],
) -> None:
    """Apply exact required-field assignments and keyword-only ordering fixes."""
    enable_model_keyword_only = False
    for field, adjustment in chain((first_adjustment,), adjustments):
        match adjustment:
            case "assignment":
                builder.force_field_assignment(field)
            case _:
                assert adjustment == "keyword_only"
                if model.REQUIRES_MODEL_LEVEL_KW_ONLY:
                    enable_model_keyword_only = True
                else:
                    builder.set_field_extra(field, "kw_only", value=True)
    if enable_model_keyword_only:
        model.enable_model_keyword_only()


def _takes_validated_defaults(source: DataModel, *, root_model_aliases: bool) -> bool:
    """Return whether Pydantic validates a default into a model: no enum, no alias, or a root model alias (option)."""
    return not isinstance(source, Enum) and (not source.is_alias or (root_model_aliases and source.IS_ROOT_MODEL))


def _contains_model_reference(data_type: DataType, *, root_model_aliases: bool = False) -> bool:
    """Check if a data type tree contains any reference to a non-alias model.

    With ``root_model_aliases`` (``--use-validate-default-for-root-model-type-aliases``) a root model written as an
    alias (``Tags = RootModel[list[str]]``) is such a model too, as the root model class it is at runtime.
    """
    stack = [data_type]
    seen: set[int] = set()
    while stack:
        resolved = _unwrap_type_alias(stack.pop())
        resolved_id = id(resolved)
        if resolved_id in seen:
            continue
        seen.add(resolved_id)
        if (
            resolved.reference
            and isinstance(source := resolved.reference.source, DataModel)
            and _takes_validated_defaults(source, root_model_aliases=root_model_aliases)
        ):
            return True
        stack.extend(type_children(resolved))
    return False


def _needs_validate_default(data_type: DataType, *, root_model_aliases: bool = False) -> bool:
    """Check if a field needs validate_default=True to coerce defaults into model instances."""
    return _contains_model_reference(data_type, root_model_aliases=root_model_aliases)


def _applies_default(field: DataModelFieldBase) -> bool:
    """Return whether the default of a field is one that render preparation reads: set, and in effect for the field."""
    return not (requires_value(field) or _default_state(field.default) != "value" or isinstance(field.default, Member))


def validates_structured_default(field: DataModelFieldBase) -> bool:
    """Return whether render preparation writes ``validate_default=True`` for the default of a field.

    It reads the facts that are final at the end of the module loop: the required state, the default and the type.
    The tag plan asks it for the root of a type alias, never for a type that names a root model written as an alias:
    under ``--use-root-model-type-alias`` the only type aliases are the GraphQL scalars and unions, so
    ``--use-validate-default-for-root-model-type-aliases`` changes no answer it gives.
    """
    return _applies_default(field) and _needs_validate_default(field.data_type)


def set_validate_default_on_fields(
    parser: RenderPrepHost,
    models: Sequence[DataModel],
) -> None:
    """Set validate_default=True on fields with structured defaults needing validation.

    The fields whose output validates an object default that lacks required fields of its model
    (``required_fields_a_default_lacks``) are named in one warning; --omit-incomplete-model-defaults wrote them without
    the default before (``parser/_incomplete_defaults.py``).
    """
    deserialized_default = False
    incomplete: list[str] = []
    root_model_aliases = parser.config.use_validate_default_for_root_model_type_aliases
    builder, import_overrides = parser._graph_builder, parser._import_overrides
    for model in models:
        if isinstance(model, Enum):
            continue
        for model_field in model.fields:
            if not _applies_default(model_field):
                continue
            if model_field.VALIDATES_STRUCTURED_DEFAULTS and (
                lacks := required_fields_a_default_lacks(model_field, _model_of_reference)
            ):
                incomplete.append(_incomplete_model_default(model, model_field, *lacks))
            if (
                _needs_validate_default(model_field.data_type, root_model_aliases=root_model_aliases)
                and model_field.enable_structured_default_validation()
            ):
                builder.set_field_extra(model_field, "validate_default", value=True)
            if (value := deserialize_default_value(parser, model, model_field, import_overrides)) is None:
                continue
            imports = runtime_expression_imports(value)
            builder.set_field_runtime_default(
                model_field, value, tuple(dict.fromkeys((*model_field.runtime_expression_imports, *imports)))
            )
            if imports:
                register_runtime_expression(parser)
                deserialized_default = True
    if deserialized_default:
        normalize_default_value_constraints(
            parser,
            models,
            data_type_manager=parser.data_type_manager,
            import_overrides=import_overrides,
        )
    if incomplete:
        warn_as_parser_base(_incomplete_model_defaults_message(incomplete), UserWarning, stacklevel=2)


def _incomplete_model_default(model: DataModel, field: DataModelFieldBase, target: DataModel, lacked: list[str]) -> str:
    """Describe a field whose default lacks required fields of its model: ``Spec.template ({} lacks 'a' of Pod)``."""
    default, names = represent_python_value(field.default), english_list(map(repr, lacked), "and")
    return f"{model.class_name}.{field.name} ({default} lacks {names} of {target.class_name})"


def _incomplete_model_defaults_message(fields: list[str]) -> str:
    """Return the warning naming the fields whose object default their model rejects, as it lacks required fields."""
    count = len(fields)
    return (
        f"The {for_count(count, 'default')} of {english_list(fields, 'and')} {for_count(count, 'lacks', 'lack')} "
        f"required fields of {for_count(count, 'its model', 'their models')}, which the generated "
        f"{for_count(count, 'model validates', 'models validate')}, so valid input that leaves "
        f"{for_count(count, 'the property', 'such a property')} out fails (JSON Schema does not validate a default). "
        "--omit-incomplete-model-defaults writes such a property without its default."
    )


def deserialize_default_value(
    parser: RenderPrepHost,
    model: DataModel,
    field: DataModelFieldBase,
    import_overrides: dict[str, str] | None,
) -> object | None:
    """Return the default of a field as the Python value its type gives it, None to keep it as it is.

    Where Pydantic validates the default (``validate_default``), the strict types it reaches take the value
    ``read_default`` gives under ``PydanticValidation``; otherwise one backend-declared scalar default under
    ``--deserialize-default-values`` (``deserialize_decimal_default``, which records the warning of a default it
    cannot take). A type whose imports ``import_overrides`` redirect keeps its default.
    """
    if (
        not model.SUPPORTS_DESERIALIZED_DEFAULT_VALUES
        or field.has_default_factory
        or isinstance(field.default, (PythonCode, PythonRuntimeExpression))
    ):
        return None
    if (
        field.extras.get("validate_default") is True
        and (
            value := read_default(
                model,
                field.data_type,
                field.default,
                PydanticValidation(
                    parser.data_type_manager, import_overrides, alias_generator=bool(parser.config.alias_generator)
                ),
            )
        )
        is not field.default
    ):
        return value
    if (resolved := resolve_default_value_descriptor(parser.data_type_manager, field.data_type)) is None:
        return None
    annotation_import, descriptor = resolved
    if has_import_override(import_overrides, annotation_import, descriptor.constructor_import):
        return None
    return deserialize_decimal_default(parser, model, field, descriptor)


def deserialize_decimal_default(
    parser: RenderPrepHost,
    model: DataModel,
    field: DataModelFieldBase,
    descriptor: DefaultValueDescriptor,
) -> object | None:
    """Return the Decimal default of one Decimal recipe after backend classification, or record its warning."""
    default_type = type(field.default)
    if default_type.__module__ == "decimal" and default_type.__name__ == "Decimal":
        # Retain the constructor identity for alias resolution.
        return _text_constructor_expression(descriptor.constructor_import, str(field.default))
    if (
        descriptor.option_kind not in parser.deserialize_default_value_types
        or (value := deserialized_value(descriptor.recipe, descriptor.constructor_import, field.default)) is None
    ):
        record_decimal_default_warning(parser, model, field)
        return None
    return value


def record_decimal_default_warning(parser: RenderPrepHost, model: DataModel, field: DataModelFieldBase) -> None:
    """Record a bounded example set without retaining every affected field."""
    parser._decimal_default_warning_count += 1
    if (examples := parser._decimal_default_warning_examples) is None:
        examples = parser._decimal_default_warning_examples = []
    if len(examples) < _DECIMAL_WARNING_EXAMPLE_LIMIT:
        examples.append(f"{model.class_name}.{field.name or '<root>'}")


def fix_constructor_field_ordering(
    parser: RenderPrepHost,
    models: list[DataModel],
    *,
    early: bool = False,
    copies: InheritedFieldCopies | None = None,
    bases_first: bool = False,
) -> None:
    """Fix constructor field ordering after inherited defaults are resolved.

    ``early`` runs it where the modules are processed, before the overrides replace the bases and before every
    field has its final name, the form of ``--order-constructor-fields-by final-names`` off. The rendered nullability
    is final only after the modules, so it then counts the defaults as the construction key gives them. With
    ``copies``, a written model gets a keyword-only copy of each inherited field that two of its bases put after a
    default. The nested factories read row ``legacy-nested-factory-order-before-nullability``. With ``bases_first``,
    each model follows the models it inherits from. It returns at once when no model can change
    (``constructor_ordering_models``).
    """
    if not (ordered := constructor_ordering_models(models)):
        return
    if bases_first:
        ordered.sort(key=lambda model: len(constructor_base_models(parser, model)))
    with ordering_constructor_fields(before_nullability=True, construction_defaults=early):
        fix_constructor_field_ordering_of(parser, ordered, early=early, copies=copies)


def constructor_ordering_models(models: Iterable[DataModel]) -> list[DataModel]:
    """Return the models whose constructor ordering can write: the loop of ``fix_constructor_field_ordering_of``.

    The loop writes a model only through ``restore_required_inherited_field_state`` (the base hook restores nothing),
    ``get_inherited_constructor_info`` (``None`` without ``SUPPORTS_KW_ONLY``) and
    ``get_local_constructor_ordering_key`` (which the loop asks only of a model with ``SUPPORTS_KW_ONLY``), so any
    other model is left as it is.
    """
    restore = DataModel.restore_required_inherited_field_state.__func__
    return [
        model
        for model in models
        if model.SUPPORTS_KW_ONLY or type(model).restore_required_inherited_field_state.__func__ is not restore
    ]


def fix_constructor_field_ordering_of(
    parser: RenderPrepHost, models: Sequence[DataModel], *, early: bool, copies: InheritedFieldCopies | None = None
) -> None:
    """Fix the constructor field ordering of ``models`` (``fix_constructor_field_ordering``)."""
    written = {} if copies is None else {id(model): ctx for ctx in copies.contexts for model in ctx.models}
    places: ConstructorPlaces = "collected" if early else "legacy-struct-conflicts-at-collected-places"
    for model in models:
        restored_inherited_state = False
        for field in model.fields:
            restored_inherited_state = (
                parser._graph_builder.restore_required_inherited_field(model, field) or restored_inherited_state
            )

        if (inherited := get_inherited_constructor_info(parser, model, early=early, places=places)) is None:
            if model.SUPPORTS_KW_ONLY and (order_key := get_local_constructor_ordering_key(model)) is not None:
                parser._graph_builder.set_fields(model, sorted(model.fields, key=order_key))
            continue
        if (
            copies is not None
            and (ctx := written.get(id(model))) is not None
            and (copied := copy_inherited_conflicts(parser, model, inherited, ctx, written, copies))
        ):
            parser._graph_builder.set_fields(model, [*copied, *model.fields])
            inherited = cast("_InheritedConstructorInfo", get_inherited_constructor_info(parser, model, places=places))
        field_adjustments: Iterator[tuple[DataModelFieldBase, _ConstructorFieldAdjustment]] = (
            (field, adjustment)
            for field in model.fields
            if (adjustment := get_constructor_field_adjustment(field, inherited)) is not None
        )
        first_adjustment: tuple[DataModelFieldBase, _ConstructorFieldAdjustment] | None = next(
            field_adjustments,
            None,
        )
        if first_adjustment is not None:
            _apply_constructor_field_adjustments(parser._graph_builder, model, first_adjustment, field_adjustments)
        if first_adjustment is not None or restored_inherited_state:
            parser._graph_builder.set_fields(model, sorted(model.fields, key=_assigned_key(model)))


def copy_inherited_conflicts(  # noqa: PLR0917
    parser: RenderPrepHost,
    model: DataModel,
    inherited: _InheritedConstructorInfo,
    ctx: ModuleContextView,
    written: Mapping[int, ModuleContextView],
    copies: InheritedFieldCopies,
) -> list[DataModelFieldBase]:
    """Copy into ``model`` the inherited fields that follow a constructor default its bases set up.

    ``dataclasses`` rejects such a class, and only ``model`` joins the bases, so each copy becomes one of its own
    fields, which the ordering then makes keyword-only. A copy names the models of its type from the module of
    ``model``. A field of a model that is not written, a stand-in or a base a model-level override replaced, is left
    as it is.
    """
    if not inherited.inherited_conflicts:
        return []
    members = module_member_keys(parser, ctx.models, row="members")
    module = ModuleImportTarget.of(parser.imports, ctx, copies)
    copied_fields: list[DataModelFieldBase] = []
    for field, declaring_model in inherited.inherited_conflicts:
        if id(declaring_model) not in written:
            continue
        copied = parser._copy_model_field(field)
        import_references(
            parser,
            module,
            model,
            copied.data_type.all_data_types,
            members=members,
            producer=ImportProducer("inherited-keyword-only-copies", model),
        )
        copied_fields.append(copied)
    return copied_fields


def get_local_constructor_ordering_key(
    model: DataModel,
) -> Callable[[DataModelFieldBase], tuple[bool, bool, bool, bool]] | None:
    """Return the positional order key that keeps constructor defaults last, when a local required field follows one.

    The model has ``SUPPORTS_KW_ONLY``: the loop of ``fix_constructor_field_ordering_of`` asks no other.

    A required field rendered as ``= Field(...)`` is a dataclass default but required in the validator's
    signature, so it also precedes fields with real defaults when the output model asks for that order.
    Otherwise only the assignments the output model keeps among the required fields precede them. Fields that the
    written defaults tie are then ordered as they take their places (``AssignmentFacts.place_assigned``), the order
    of 0.86.0. Each field is classified once, for the check and the key.
    """
    facts_of = assignment_facts_of(model)
    if model.orders_required_assignments_before_defaults():

        def written_key(field: DataModelFieldBase, field_facts: AssignmentFacts) -> tuple[bool, bool]:  # noqa: ARG001
            return field_facts.assigned, field_facts.has_default

    else:

        def written_key(field: DataModelFieldBase, field_facts: AssignmentFacts) -> tuple[bool, bool]:
            return (
                assigned := field_facts.assigned,
                assigned and not model.keeps_assignment_with_required_fields(field),
            )

    def order_key(field: DataModelFieldBase) -> tuple[bool, bool, bool, bool]:
        key = written_key(field, field_facts := facts_of(field))
        return (*key, *(key if field_facts.place_assigned else (False, False)))

    previous_key = (False, False, False, False)
    for field in model.fields:
        if not takes_positional_place(facts_of(field), field, model):
            continue
        if (key := order_key(field)) < previous_key:
            return order_key
        previous_key = key
    return None


def unbind_hidden_type_fields(parser: RenderPrepHost, state: _PreparedModule[Any]) -> None:
    """Leave fields unbound where they hide a type of their class's annotations and the model can."""
    for model in state.model_list:
        if (names := _hidden_type_names(model)) and model.unbind_fields(names):
            parser._graph_builder.note_changed_models(model)


def settle_module_unused_models(
    parser: RenderPrepHost, prepared_modules: Iterable[_PreparedModule[Any]], run: UnusedModelsHolder
) -> None:
    """Keep, of the unused models each module added, the ones that unused-model removal takes out of a written list.

    One that removal leaves written in a merged module (``run_unused_models``) stays live there (#5905).
    """
    if not run.unused_models:
        return
    leaving = run_unused_models(parser, run)
    for prepared in prepared_modules:
        if prepared.current_unused_models:
            prepared.current_unused_models = [model for model in prepared.current_unused_models if model in leaving]


def collect_live_models(state: _PreparedModule[Any]) -> None:
    """Take the models of the module that are not unused."""
    if not (unused_models := state.current_unused_models):
        state.live_models = state.model_list
        return
    state.live_models = UnusedModels(unused_models).written(state.model_list)


def collect_all_models(state: _FinalizeState[Any]) -> None:
    """Take the models of every module, before unused models leave them."""
    state.all_models = _context_models(state.contexts)


def freeze_field_render_plans(state: _FinalizeState[Any]) -> None:
    """Freeze one render plan for every field of the models that render fields from plans (B2 follows).

    Each plan is built from the field's facts, final here, and kept with the expression of the field's type hint.
    Under row ``legacy.L-NF`` the plan reads the nested-factory decision, and a field whose factory it changes
    keeps the plan without it for the import snapshot.
    """
    ready = cast("RenderReady", RENDER_READY.get())
    for model in state.all_models:
        if not model._FREEZES_FIELD_RENDER_PLANS:
            continue
        for model_field in model.fields:
            if (plan := model_field._build_frozen_render_plan()) is None:
                continue
            field = cast("PlannedField", model_field)
            import_plan = None
            if ready.nested_factories is not None:
                import_text = field._render_plan_text(plan)
                with ready.nested_factories_decided():
                    decided = cast("FieldRenderPlan", field._build_frozen_render_plan())
                    if field._render_plan_text(decided) != import_text:
                        import_plan = plan
                plan = decided
            ready.freeze(field, plan, import_plan, type_expr_of(model_field.data_type))
