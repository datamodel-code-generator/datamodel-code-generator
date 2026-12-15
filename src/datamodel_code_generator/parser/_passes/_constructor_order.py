"""Render preparation passes of constructor field order and of fields written by assignment (rows in ``freezes.py``)."""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, Any, cast

from datamodel_code_generator._records import record
from datamodel_code_generator.model.base import DataModel, _effective_field_owners, ordering_constructor_fields
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._passes._defaults import _nested_factories_decided
from datamodel_code_generator.parser._passes._import_binding import ModuleImportTarget, import_references
from datamodel_code_generator.parser._passes._shared import (
    _context_models,
    _ModelPositions,
    assignment_facts_of,
    constructor_base_models,
    get_constructor_conflicts,
    get_constructor_field_adjustment,
    get_inherited_constructor_info,
    module_member_keys,
    takes_positional_place,
)
from datamodel_code_generator.parser._passes._warnings import warn_as_parser_base

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

    from datamodel_code_generator.model._render_plan import AssignmentFacts
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._passes._shared import (
        ConstructorPlaces,
        _ConstructorFieldAdjustment,
        _InheritedConstructorInfo,
    )
    from datamodel_code_generator.parser._passes._state import ModuleContextView, ModulePath, _FinalizeState
    from datamodel_code_generator.parser._passes.render_prep import RenderPrepHost
    from datamodel_code_generator.parser.generation import GraphBuilder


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


def fix_tag_opt_out_field_ordering(
    parser: RenderPrepHost, opted_out: list[DataModel], contexts: Sequence[ModuleContextView]
) -> None:
    """Make keyword-only the structs that opted out of a tag, and those inheriting from them, when they need it.

    A field named like the inherited tag field is then a field of its own after the inherited ones, as the base
    declares the tag field as a class variable instead, so a required one can follow a default. Bases are fixed
    before the structs inheriting from them, as their keyword-only fields are not positional there.
    """
    if not opted_out:
        return
    opted_out_ids = {id(model) for model in opted_out}
    for model, ancestors in sorted(
        (
            (model, ancestors)
            for model in _context_models(contexts)
            if (ancestors := constructor_base_models(parser, model, bases="parsed"))
            and not opted_out_ids.isdisjoint(map(id, (model, *ancestors)))
        ),
        key=lambda item: len(item[1]),
    ):
        effective_fields = {
            name: (field, owner, None)
            for name, (owner, field) in _effective_field_owners(model, ancestors, class_vars="no-place").items()
        }
        if get_constructor_conflicts(
            model,
            effective_fields,
            set(),
            assignment_facts_of(model),
            placed_bases=(ancestors, {}),
        ).own:
            model.enable_model_keyword_only()


def fix_constructor_field_ordering_bases_first(
    parser: RenderPrepHost, models: list[DataModel], copies: InheritedFieldCopies
) -> None:
    """Fix the constructor field ordering of every module's models, each after the models it inherits from.

    A model then reads its bases as this pass left them: the fields they make keyword-only and the copies they take.
    """
    fix_constructor_field_ordering(parser, models, copies=copies, bases_first=True)


def order_constructor_fields_by_decided_nested_factories(parser: RenderPrepHost, state: _FinalizeState[Any]) -> None:
    """Order constructor fields again by the nested factories render preparation decided.

    Under ``--order-constructor-fields-by written-defaults`` the orderings before the decision leave the nested
    factories out, so a factory that a reference cycle drops moves no field.
    """
    with _nested_factories_decided():
        fix_constructor_field_ordering(parser, state.all_models)


def warn_required_assignments_after_defaults(parser: RenderPrepHost, models: Sequence[DataModel]) -> None:
    """Warn once per model whose signature lists a required ``= Field(...)`` field after a default.

    Such a field, its own or inherited, is a dataclass default, so the class is created, but its validator
    signature cannot be read on Pydantic 2.13+, which Python 3.10 does while creating a subclass.
    """
    for model in models:
        if (
            model.REQUIRED_ASSIGNMENT_COUNTS_AS_CONSTRUCTOR_DEFAULT
            and not model.orders_required_assignments_before_defaults()
            and has_required_assignment_after_default(parser, model)
        ):
            warn_as_parser_base(
                f"{model.class_name} has a required field after a field with a default, in its own fields or "
                "those of its bases: Pydantic 2.13 and later cannot read its signature, and on Python 3.10 its "
                "subclasses fail at import. Pass --target-pydantic-version 2.14 to write required fields first.",
                UserWarning,
                stacklevel=2,
            )


def has_required_assignment_after_default(parser: RenderPrepHost, model: DataModel) -> bool:
    """Return whether a positional field without a signature default follows one with a default."""
    seen_default = False
    ancestors = constructor_base_models(parser, model, bases="parsed")
    for owner, field in _effective_field_owners(model, ancestors).values():
        if not takes_positional_place(facts := model._field_assignment_facts(field), field, owner):
            continue
        has_default = facts.has_default
        if seen_default and not has_default:
            return True
        seen_default = seen_default or has_default
    return False


def assign_module_forward_reference_fields(parser: RenderPrepHost, models: list[DataModel]) -> None:
    """Let each model render fields by assignment when ``Field()`` inside ``Annotated`` would be unsafe.

    A model that writes fields by assignment may reorder them.
    """
    positions = _ModelPositions(models, "forward reference fields").paths
    for index, model in enumerate(models):
        parser._graph_builder.use_assignment_for_forward_references(model, positions, index, refresh="deferred")
