"""The render preparation passes (L6, ``RENDER_PREPARATION``): what the models take once every decision is written.

Each pass is a function of the parser and the state of one output module (``_PreparedModule``, as
``_process_single_module`` left it) or of every module (``_FinalizeState``, of ``_finalize_modules``), called from the
pipeline tables of ``parser/_passes/_tables.py``; the parser comes in through ``RenderPrepHost``, which ``Parser``
satisfies structurally. Constructor ordering also runs early, in the module body, under the form of
``--order-constructor-fields-by final-names`` off.

The passes that write a row of ``tests/checks/freezes.py`` live in one module per group of rows (``_type_aliases``,
``_defaults``, ``_constructor_order``, ``_backend_config``, ``_rendered_nullability``); here the others and the host.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from typing_extensions import Protocol

from datamodel_code_generator.model._render_plan import RENDER_READY
from datamodel_code_generator.parser._passes._import_binding import (
    ReferenceExpressionHost,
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
    run_unused_models,
)
from datamodel_code_generator.types import DataType, type_expr_of

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Sequence

    from typing_extensions import Unpack

    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.model._render_plan import (
        FieldRenderPlan,
        NestedFactoryMetadata,
        PlannedField,
        RenderReady,
    )
    from datamodel_code_generator.model.base import (
        DataModel,
        DataModelFieldBase,
    )
    from datamodel_code_generator.parser._field_rows import FieldCopyFacts, FieldIdentity
    from datamodel_code_generator.parser._passes._shared import (
        UnusedModelsHolder,
    )
    from datamodel_code_generator.parser._passes._state import (
        _FinalizeState,
        _PreparedModule,
    )
    from datamodel_code_generator.types import DataTypeManager

__all__ = [
    "RenderPrepHost",
    "collect_all_models",
    "collect_live_models",
    "freeze_field_render_plans",
    "settle_module_unused_models",
    "unbind_hidden_type_fields",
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
