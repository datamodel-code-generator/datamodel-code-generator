"""Render preparation passes of constructor field order and of fields written by assignment (rows in ``freezes.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from datamodel_code_generator.model.base import DataModel, _effective_field_owners
from datamodel_code_generator.parser._passes._defaults import _nested_factories_decided
from datamodel_code_generator.parser._passes._shared import (
    _context_models,
    _ModelPositions,
    assignment_facts_of,
    constructor_base_models,
    get_constructor_conflicts,
    takes_positional_place,
)
from datamodel_code_generator.parser._passes._warnings import warn_as_parser_base
from datamodel_code_generator.parser._passes.render_prep import (
    InheritedFieldCopies,
    RenderPrepHost,
    fix_constructor_field_ordering,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from datamodel_code_generator.parser._passes._state import ModuleContextView, _FinalizeState

__all__ = [
    "assign_module_forward_reference_fields",
    "fix_constructor_field_ordering_bases_first",
    "fix_tag_opt_out_field_ordering",
    "order_constructor_fields_by_decided_nested_factories",
    "warn_required_assignments_after_defaults",
]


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
