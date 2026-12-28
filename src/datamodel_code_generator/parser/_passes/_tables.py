"""The pipeline of ``Parser.parse()``: the tables of its post-parse passes, in execution order.

Each layer's passes live in a module of ``parser/_passes/`` (``settle``, ``structure``, ``plans``, ``modules``,
``cross_module``, ``decide``, ``render_prep`` and the modules it names, ``imports``) as functions of the parser and the
state they run on; the helpers several layers call live in ``_shared``, the run state in ``_state``. The package
itself imports none of them, so that no pass module is in an import cycle with it. ``Parser`` runs ``PIPELINE`` from
``parse()``, and its hooks ``_build_module_structure``, ``_process_single_module`` and ``_finalize_modules`` run
``STRUCTURE_BODY``, ``MODULE_BODY`` and ``FINALIZE_SEGMENTS``. The tables take the parser through ``PipelineHost``,
which ``Parser`` satisfies structurally, and call each pass through its module (``late`` or a module attribute), so
that ``--debug`` traces the passes; no module of this package imports ``parser/base.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from typing_extensions import Protocol

from datamodel_code_generator._naming_hint import collecting_class_names
from datamodel_code_generator.enums import DefaultValueType, ReuseScope
from datamodel_code_generator.model.base import DataModel, _read_by_msgspec, _refresh_custom_template_paths
from datamodel_code_generator.parser import _type_overrides
from datamodel_code_generator.parser._facts import Phase
from datamodel_code_generator.parser._passes import (
    backend_config,
    constructor_order,
    cross_module,
    decide,
    defaults,
    imports,
    modules,
    naming,
    plans,
    render_prep,
    rendered_nullability,
    settle,
    structure,
    type_aliases,
)
from datamodel_code_generator.parser._passes._import_aliases import (
    alias_module_shadowed_imports,
    apply_decided_import_aliases,
)
from datamodel_code_generator.parser._passes._shared import (
    InheritedFieldHost,
    _context_models,
    override_required_field,
)
from datamodel_code_generator.parser._passes._state import _PYDANTIC_FLOORS
from datamodel_code_generator.parser._pipeline import (
    DecisionPhase,
    ForEachModule,
    HookCall,
    PassSpec,
    Segment,
    StepLike,
    late,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from pathlib import Path

    from datamodel_code_generator.imports import Import, Imports
    from datamodel_code_generator.parser._passes._state import (
        FinishRun,
        ForwarderMap,
        ModulePath,
        ProcessingRun,
        SettleRun,
        StructuredRun,
        _FinalizeState,
        _ModuleState,
        _PipelineRun,
        _PreparedModule,
        _StructureState,
    )


class PipelineHost(
    settle.SettleHost[Any],
    settle.ParseHost,
    naming.NamingHost,
    structure.StructureHost,
    modules.PlainAliasHost,
    plans.PlansHost,
    modules.ModulesHost,
    modules.ReuseHost,
    modules.CollapseHost,
    modules.DiscriminatorHost,
    modules.ModuleLoopHost[Any, Any, Any],
    modules.DroppedRootModelUsersHost,
    cross_module.TaggedBasesHost,
    decide.DecideHost,
    render_prep.RenderPrepHost,
    imports.ImportsHost[Any],
    imports.FinishHost,
    imports.RenderHost[Any, Any, Any],
    InheritedFieldHost,
    Protocol,
):
    """What the tables read of the parser besides the hosts of the passes they call: options, run state and hooks."""

    @property
    def order_constructor_fields_by_final_names(self) -> bool:
        """Whether constructor ordering runs once the fields have their final names."""

    @property
    def order_constructor_fields_by_written_defaults(self) -> bool:
        """Whether constructor ordering reads the defaults the class body writes."""

    @property
    def use_default_factory_for_optional_nested_models(self) -> bool:
        """Whether optional nested models take a default factory."""

    @property
    def use_root_model_sequence_interface(self) -> bool:
        """Whether root models of sequences render the sequence interface."""

    @property
    def untrusted_input(self) -> bool:
        """Whether the input is a schema from an untrusted source (``--untrusted-input``)."""

    def _check_model_inheritance(self, contexts: Sequence[Any]) -> None:
        """Reject invalid builtin inheritance."""

    def _finalize_modules(
        self,
        contexts: list[Any],
        unused_models: list[DataModel],
        model_to_module_models: dict[DataModel, tuple[ModulePath, list[DataModel]]],
        module_to_import: dict[ModulePath, Imports],
        forwarder_map: ForwarderMap,
        *,
        with_import: bool,
        config: Any,
        internal_modules: set[ModulePath],
        model_path_to_module_name: dict[str, str],
    ) -> None:
        """Finish the render preparation of every module and collect the imports of each module."""

    def _finalize_structured_imports(self, contexts: list[Any]) -> None:
        """Resolve the aliases that the passes after the generic base class introduced."""

    def _merge_runtime_expression_imports(
        self, contexts: list[Any], model_imports: dict[DataModel, tuple[Import, ...]]
    ) -> None:
        """Merge the imports that runtime expressions registered into the imports of each module."""

    def _set_nested_model_default_factory_metadata(self, contexts: list[Any]) -> None:
        """Publish the nested-factory decision of render preparation on the models of every module."""

    def _set_typed_extra_annotation_mode(self, *, use_deferred_annotations: bool) -> None:
        """Let the selected output configure its annotation representation."""

    def _uses_deferred_annotations(self, *, with_import: bool | None, disable_future_imports: bool) -> bool:
        """Return whether the modules defer the evaluation of their annotations."""


def _as_settle_run(run: _PipelineRun[Any, Any, Any]) -> SettleRun[Any]:
    return run


def _as_structured_run(run: _PipelineRun[Any, Any, Any]) -> StructuredRun[Any]:
    return run


def _as_modules_run(run: _PipelineRun[Any, Any, Any]) -> ProcessingRun[Any, Any, Any]:
    return run


def _as_finish_run(run: _PipelineRun[Any, Any, Any]) -> FinishRun[Any, Any, Any]:
    return run


def _same_state(state: _FinalizeState[Any]) -> _FinalizeState[Any]:
    return state


def _writes_unique_sets_in_modules(parser: PipelineHost, _: object) -> bool:
    return parser.use_unique_items_as_set and not parser.use_unique_items_as_set_by_value


def _writes_enum_members_as_defaults(parser: PipelineHost, _: object) -> bool:
    return parser.set_default_enum_member or DefaultValueType.Enum in parser.deserialize_default_value_types


def _tags_structs(parser: PipelineHost, _: object) -> bool:
    return parser._tag_capabilities.struct_tags


def _refresh_field_config(models: Iterable[DataModel]) -> None:
    for model in models:
        model.refresh_field_config()


STRUCTURE_BODY: tuple[StepLike[PipelineHost, _StructureState], ...] = (
    PassSpec("group_models_by_module", late(structure.group_models_by_module)),
    PassSpec("reset_collapsed_reuse_state", late(structure.reset_collapsed_reuse_state)),
    PassSpec("snapshot_union_tags", late(structure.snapshot_union_tags)),
    ForEachModule(
        "deduplicate_module_models",
        lambda _, s: (models for _, models in s.module_models),
        (
            PassSpec("delete_duplicate_models", late(structure.delete_duplicate_models)),
            PassSpec("replace_duplicate_name_in_module", late(structure.replace_duplicate_name_in_module)),
        ),
    ),
    PassSpec(
        "alias_fieldless_children_of_root_aliases",
        late(structure.alias_fieldless_children_of_root_aliases),
        when=lambda self, _: self.keep_root_model_bases_of_fieldless_children,
    ),
    PassSpec("apply_forced_invalid_dotted_stdout_repair", late(structure.apply_forced_invalid_dotted_stdout_repair)),
    PassSpec(
        "rename_submodules_hidden_by_classes",
        late(structure.rename_submodules_hidden_by_classes),
        when=lambda self, _: self.config.rename_submodules_hidden_by_classes,
    ),
    PassSpec(
        "reuse_model_tree_scope",
        late(structure.apply_reuse_model_tree_scope),
        when=lambda self, _: self.reuse_model and self.reuse_scope == ReuseScope.Tree,
    ),
    PassSpec(
        "resolve_circular_imports",
        late(structure.resolve_module_circular_imports),
    ),
)
"""The passes of ``_build_module_structure``."""


MODULE_BODY: tuple[StepLike[PipelineHost, _ModuleState[Any]], ...] = (
    PassSpec("record_decimal_alias_models", late(modules.record_decimal_alias_models)),
    PassSpec("alias_shadowed_imports", alias_module_shadowed_imports),
    PassSpec("override_required_field", lambda self, s: override_required_field(self, s.model_list)),
    PassSpec(
        "replace_unique_list_to_set",
        lambda self, s: modules.replace_unique_list_to_set(self, s.model_list),
        when=_writes_unique_sets_in_modules,
    ),
    PassSpec("change_from_import", late(modules.change_from_import)),
    PassSpec("extract_inherited_enum", late(modules.extract_module_inherited_enums)),
    PassSpec("mark_unused_models_start", lambda _, s: modules.mark_unused_models_start(s)),
    PassSpec(
        "set_reference_default_value_to_field",
        lambda self, s: modules.set_reference_default_value_to_field(self, s.model_list),
    ),
    PassSpec(
        "reuse_model",
        lambda self, s: modules.reuse_model(self, s.model_list, s.require_update_action_models),
        when=lambda self, _: self.reuse_model and self.reuse_scope != ReuseScope.Tree,
    ),
    PassSpec(
        "replace_merged_unique_list_to_set",
        lambda self, s: modules.replace_merged_unique_list_to_set(self, s.model_list),
        when=_writes_unique_sets_in_modules,
    ),
    PassSpec(
        "record_listed_schemas",
        lambda self, s: modules.record_listed_schemas(self, s.model_list),
        when=lambda self, _: self.config.tag_variants_by_listed_schema,
    ),
    PassSpec(
        "collapse_root_models",
        late(modules.collapse_module_root_models),
        when=lambda self, _: self.collapse_root_models,
    ),
    PassSpec(
        "replace_unhashable_unique_set_to_list",
        lambda self, s: modules.replace_unhashable_unique_set_to_list(self, s.model_list),
        when=_writes_unique_sets_in_modules,
    ),
    PassSpec(
        "set_default_enum_member",
        lambda self, s: modules.set_default_enum_member(self, s.model_list),
        when=_writes_enum_members_as_defaults,
    ),
    PassSpec(
        "sort_models",
        lambda self, s: modules.sort_models(
            self, s.model_list, s.imports, use_deferred_annotations=s.config.use_deferred_annotations
        ),
        when=lambda self, _: self.keep_model_order,
    ),
    PassSpec(
        "change_field_name",
        lambda self, s: modules.change_field_name(self, s.model_list),
        when=lambda self, _: (
            self.data_model_type.SUPPORTS_FIELD_RENAMING and self.data_model_type.NORMALIZES_FIELD_NAMES
        ),
    ),
    PassSpec(
        "restore_inherited_field_names_for_unique_aliases",
        lambda self, s: modules.restore_inherited_field_names_for_unique_aliases(self, s.model_list),
    ),
    PassSpec(
        "apply_discriminator_type", lambda self, s: modules.apply_discriminator_type(self, s.model_list, s.imports)
    ),
    PassSpec(
        "type_const_narrowed_values",
        lambda self, s: modules.type_const_narrowed_values(self, s.model_list, s.imports),
    ),
    PassSpec(
        "set_one_literal_on_default",
        lambda self, s: modules.set_one_literal_on_default(self, s.model_list),
        when=lambda self, _: self.use_one_literal_as_default,
    ),
    PassSpec("refresh_field_config", lambda _, s: _refresh_field_config(s.model_list)),
    PassSpec(
        "rename_fields_hiding_types",
        lambda self, s: modules.rename_fields_hiding_types(
            self,
            s.model_list,
            use_deferred_annotations=s.config.use_deferred_annotations,
        ),
        when=lambda self, _: modules.renames_hiding_fields(self),
    ),
    PassSpec("remove_overridden_models", late(modules.remove_overridden_models)),
    PassSpec(
        "apply_field_type_overrides",
        lambda self, s: modules.apply_field_type_overrides(
            self, s.model_list, extra_items=self.config.use_written_types_in_extra_items
        ),
        when=lambda self, _: bool(self.type_overrides),
    ),
    PassSpec("type_dict_keys_by_root_types", late(modules.type_dict_keys_by_root_types)),
    PassSpec(
        "fix_constructor_field_ordering_early",
        lambda self, s: constructor_order.fix_constructor_field_ordering(
            self, s.model_list_before_override_removal, early=True
        ),
        when=lambda self, _: not self.order_constructor_fields_by_final_names,
    ),
    PassSpec("snapshot_module_unused_models", lambda _, s: modules.snapshot_module_unused_models(s)),
    PassSpec(
        "apply_base_class_type_overrides",
        lambda self, s: modules.apply_base_class_type_overrides(self, s.model_list),
        when=lambda self, _: bool(self._model_type_override_imports),
    ),
)
"""The passes of ``_process_single_module``, for one output module."""


MODULE_FORWARD_REFERENCE_ASSIGNMENT: tuple[StepLike[PipelineHost, _PreparedModule[Any]], ...] = (
    PassSpec(
        "assign_forward_reference_fields",
        lambda self, s: constructor_order.assign_module_forward_reference_fields(self, s.model_list),
        when=lambda self, s: self.use_annotated and s.config.use_deferred_annotations,
    ),
)
"""The fields of one output module that write by assignment, which every module decides before constructor ordering."""


def _models_before_override_removal(parser: PipelineHost, _: object) -> list[DataModel]:
    return [model for prepared in parser._prepared_modules for model in prepared.model_list_before_override_removal]


MODULE_RENDER_PREPARATION_BODY: tuple[StepLike[PipelineHost, _PreparedModule[Any]], ...] = (
    PassSpec("update_type_aliases", late(type_aliases.update_module_type_aliases)),
    PassSpec("collect_live_models", lambda _, s: render_prep.collect_live_models(s)),
    PassSpec(
        "set_validate_default_on_fields",
        lambda self, s: defaults.set_validate_default_on_fields(self, s.live_models),
    ),
    PassSpec(
        "warn_required_assignments_after_defaults",
        lambda self, s: constructor_order.warn_required_assignments_after_defaults(self, s.live_models),
    ),
)
"""The render preparation of one output module, after the constructor order and the model order of every module."""


FINALIZE_SEGMENTS: tuple[StepLike[PipelineHost, _FinalizeState[Any]], ...] = (
    Segment(
        "finalize_render_preparation",
        Phase.RENDER_PREPARATION,
        _same_state,
        (
            PassSpec("finalize_rendered_nullability", late(rendered_nullability.finalize_rendered_nullability)),
            PassSpec("collect_all_models", lambda _, s: render_prep.collect_all_models(s)),
            PassSpec(
                "prepare_type_alias_fields",
                late(type_aliases.prepare_type_alias_fields),
                when=lambda self, _: self.data_model_field_type.PREPARE_TYPE_ALIAS_FIELD is not None,
            ),
            PassSpec("finalize_type_alias_users", late(backend_config.finalize_type_alias_users)),
            PassSpec(
                "write_quoted_aliases_after_their_models",
                late(type_aliases.write_quoted_aliases_after_their_models),
                when=lambda self, state: (
                    _read_by_msgspec(self.data_model_type) and state.config.use_deferred_annotations
                ),
            ),
            PassSpec(
                "quote_root_types_beside_type_aliases",
                late(type_aliases.quote_root_types_beside_type_aliases),
                when=lambda self, _: self.generate_schema_validators,
            ),
            PassSpec(
                "decide_nested_model_default_factories",
                late(defaults.decide_nested_model_default_factories),
                when=lambda self, _: self.use_default_factory_for_optional_nested_models,
            ),
            PassSpec("write_converted_defaults_in_final_types", late(defaults.write_converted_defaults_in_final_types)),
            PassSpec("build_default_values", late(defaults.build_default_values)),
            PassSpec(
                "mark_set_item_models_hashable",
                lambda self, s: backend_config.mark_set_item_models_hashable(self, s.all_models),
            ),
            PassSpec("apply_decided_import_aliases", apply_decided_import_aliases),
            PassSpec("finalize_structured_imports", lambda self, s: self._finalize_structured_imports(s.contexts)),
            PassSpec(
                "finalize_sequence_interface",
                lambda _, s: backend_config.finalize_sequence_interface(s),
                when=lambda self, _: self.use_root_model_sequence_interface,
            ),
            PassSpec(
                "order_constructor_fields_by_decided_nested_factories",
                late(constructor_order.order_constructor_fields_by_decided_nested_factories),
                when=lambda self, _: (
                    self.use_default_factory_for_optional_nested_models
                    and self.order_constructor_fields_by_written_defaults
                ),
            ),
            PassSpec(
                "quote_joined_alias_ends",
                late(type_aliases.quote_joined_alias_ends),
                when=lambda self, _: _read_by_msgspec(self.data_model_type),
            ),
            PassSpec("freeze_field_render_plans", lambda _, s: render_prep.freeze_field_render_plans(s)),
        ),
        enters_phase=False,
    ),
    Segment(
        "imports",
        Phase.IMPORTS,
        _same_state,
        (
            PassSpec("snapshot_model_imports", lambda _, s: imports.snapshot_model_imports(s)),
            PassSpec("append_model_imports", late(imports.append_model_imports)),
            PassSpec("remove_unused_models", late(imports.remove_unused_models)),
            PassSpec(
                "validate_explicit_field_aliases",
                late(imports.validate_explicit_field_aliases),
                when=lambda self, _: bool(self.config.aliases),
            ),
            PassSpec(
                "prepare_schema_runtime_validation_module_code",
                lambda self, s: self._prepare_schema_runtime_validation_module_code(s.contexts),
                when=lambda self, _: self.generate_schema_validators,
            ),
            PassSpec(
                "sync_schema_runtime_validation_module_imports",
                lambda self, s: self._sync_schema_runtime_validation_module_imports(s.contexts, s.model_imports),
                when=lambda self, _: self.generate_schema_validators,
            ),
            PassSpec(
                "merge_runtime_expression_imports",
                lambda self, s: self._merge_runtime_expression_imports(s.contexts, s.model_imports),
            ),
            PassSpec("remove_unused_imports", late(imports.remove_unused_imports)),
            PassSpec("resolve_module_import_conflicts", late(imports.resolve_module_import_conflicts)),
            PassSpec(
                "alias_builtin_shadowing_module_imports",
                late(imports.alias_builtin_shadowing_module_imports),
            ),
            PassSpec(
                "write_collapsed_extra_items",
                lambda self, s: imports.write_collapsed_extra_items(self.generation_store.builder(), self, s),
                when=lambda self, _: self.config.use_written_types_in_extra_items,
            ),
            PassSpec(
                "alias_builtins_hidden_by_submodules",
                late(imports.alias_builtins_hidden_by_submodules),
                when=lambda _, state: state.with_import,
            ),
            PassSpec("bind_module_field_names", late(imports.bind_module_field_names)),
            PassSpec("change_imported_model_name", late(imports.change_imported_model_name)),
            PassSpec(
                "import_models_of_hidden_submodules",
                late(imports.import_models_of_hidden_submodules),
                when=lambda _, state: state.with_import,
            ),
            PassSpec(
                "alias_classes_named_like_builtins",
                late(imports.alias_classes_named_like_builtins),
                when=lambda self, _: (
                    self.config.alias_classes_named_like_builtins
                    and not self.data_model_type.SUPPORTS_TYPED_DICT_TOTAL_FALSE
                ),
            ),
            PassSpec(
                "name_final_classes_of_additional_properties",
                lambda _, s: imports.name_final_classes_of_additional_properties(s),
            ),
            PassSpec(
                "refresh_sequence_interface_after_renames",
                lambda _, s: imports.refresh_sequence_interface_after_renames(s),
                when=lambda self, _: self.use_root_model_sequence_interface,
            ),
            PassSpec(
                "replan_schema_validators_after_renames",
                late(imports.replan_schema_validators_after_renames),
                when=lambda self, _: self.generate_schema_validators,
            ),
            PassSpec("decide_config_items", lambda _, s: imports.decide_config_items(s)),
            PassSpec(
                "remap_import_overrides",
                late(imports.remap_import_overrides),
                when=lambda self, _: self._import_overrides is not None,
            ),
            PassSpec(
                "reject_unavailable_imports",
                lambda self, s: _type_overrides.reject_unavailable_imports(self, s.contexts),
            ),
        ),
    ),
)
"""The segments of ``_finalize_modules``: the render preparation over every module, then B2 and imports."""


PIPELINE: tuple[StepLike[PipelineHost, _PipelineRun[Any, Any, Any]], ...] = (
    Segment(
        "parse",
        Phase.PARSE,
        _as_settle_run,
        (
            PassSpec(
                "refresh_custom_template_paths",
                lambda self, _: _refresh_custom_template_paths(cast("Path", self.custom_template_dir)),
                when=lambda self, _: self.custom_template_dir is not None,
            ),
            PassSpec(
                "set_typed_extra_annotation_mode",
                lambda self, run: self._set_typed_extra_annotation_mode(
                    use_deferred_annotations=self._uses_deferred_annotations(
                        with_import=run.args.with_import, disable_future_imports=run.args.disable_future_imports
                    )
                ),
            ),
            PassSpec("parse_raw", late(settle.parse_raw)),
            PassSpec("index_const_narrowed_values", late(settle.index_const_narrowed_values)),
        ),
        enters_phase=False,
    ),
    Segment(
        "settle",
        Phase.SETTLE,
        _as_settle_run,
        (
            PassSpec("settle_yielding_names", late(settle.settle_yielding_names)),
            PassSpec("name_models", late(naming.name_models)),
            PassSpec("report_parse_diagnostics", late(settle.report_parse_diagnostics)),
            PassSpec(
                "warn_about_unmatched_model_name_keys",
                lambda self, _: settle.warn_about_unmatched_model_name_keys(self),
                when=lambda _, run: not run.suppress_settle_diagnostics,
            ),
            PassSpec("prepare_parse_config", late(settle.prepare_run_parse_config)),
            PassSpec("sort_data_models", late(settle.sort_parsed_models)),
            PassSpec(
                "record_source_reference_paths",
                lambda _, run: settle.record_source_reference_paths(run),
                when=lambda _, run: run.args.collect_model_metadata,
            ),
            PassSpec(
                "sort_base_classes_for_mro",
                lambda self, run: settle.sort_base_classes_for_mro(run.sorted_data_models, self.generation_store),
            ),
        ),
    ),
    Segment(
        "structure",
        Phase.STRUCTURE,
        _as_structured_run,
        (
            HookCall(
                "build_module_structure",
                late(structure.build_structure),
            ),
        ),
    ),
    Segment(
        "output_setup",
        Phase.STRUCTURE,
        _as_structured_run,
        (
            PassSpec(
                "configure_code_formatter",
                lambda self, run: structure.configure_code_formatter(
                    self, run, default_build_code_formatter=run.default_build_code_formatter
                ),
                when=lambda _, run: bool(run.args.format_),
            ),
            PassSpec("detect_standard_generation_templates", late(structure.detect_standard_generation_templates)),
        ),
        enters_phase=False,
    ),
    Segment(
        "plan",
        Phase.PLAN,
        _as_structured_run,
        (
            PassSpec("reset_per_run_state", late(plans.reset_per_run_state)),
            PassSpec(
                "flatten_conflicting_base_layouts",
                lambda self, run: plans.flatten_conflicting_base_layouts(self, run.module_models),
                when=lambda self, _: self._tag_capabilities.flattens_layouts,
            ),
            PassSpec("unconstrain_union_members", late(plans.unconstrain_union_members_in_modules), when=_tags_structs),
            PassSpec(
                "set_circular_root_model_paths",
                lambda self, run: plans.set_circular_root_model_paths(
                    self,
                    run.module_models,
                    require_dict_key_edge=not self.run_context.preserve_circular_root_models,
                ),
                when=lambda self, _: self.collapse_root_models,
            ),
            PassSpec("record_emitting_modules", late(plans.record_emitting_modules)),
        ),
    ),
    Segment(
        "modules",
        Phase.MODULES,
        _as_modules_run,
        (
            HookCall(
                "process_single_module",
                late(modules.process_each_module),
                per_module=True,
            ),
            PassSpec(
                "follow_hiding_field_renames",
                late(modules.follow_hiding_field_renames),
                when=lambda self, _: modules.follows_hiding_field_renames(self),
            ),
            PassSpec(
                "settle_kept_parent_roots",
                late(modules.settle_kept_parent_roots),
            ),
            PassSpec(
                "write_rule_aliases_as_classes",
                late(modules.write_rule_aliases_as_classes),
                when=lambda self, _: (
                    self.generate_schema_validators
                    and self.data_model_type.SCHEMA_RUNTIME_VALIDATION_ROOT_MODEL is not None
                ),
            ),
            PassSpec(
                "name_inner_models_in_rules",
                late(modules.name_inner_models_in_rules),
                when=lambda self, _: self.generate_schema_validators,
            ),
            PassSpec(
                "apply_base_stand_in_imports",
                late(modules.apply_base_stand_in_imports),
            ),
            PassSpec(
                "settle_discriminated_unions",
                late(modules.settle_discriminated_unions),
                when=lambda self, _: self._tag_capabilities.writes_argument,
            ),
            PassSpec(
                "constrain_fields_by_their_reference_sites",
                late(modules.constrain_fields_by_their_reference_sites),
                when=lambda self, _: self._output_model_context.checks_constraints,
            ),
            PassSpec(
                "type_users_of_looping_ref_chains_by_any",
                late(modules.type_users_of_looping_ref_chains_by_any),
                when=lambda self, _: imports.alias_loop_failure(self.data_model_type) is None,
            ),
            PassSpec(
                "write_plain_aliases_for_recursive_models",
                late(modules.write_plain_aliases_for_recursive_models),
                when=lambda self, _: self.data_model_type._READ_BY_PYDANTIC,
            ),
            PassSpec(
                "write_aliases_read_by_class_namespaces_after_their_classes",
                lambda self, run: modules.write_aliases_read_by_class_namespaces_after_their_classes(
                    self,
                    run,
                    use_deferred_annotations=run.config.use_deferred_annotations,
                ),
                when=lambda self, _: modules.renames_hiding_fields(self),
            ),
        ),
    ),
    Segment(
        "cross_module",
        Phase.CROSS_MODULE,
        _as_finish_run,
        (
            PassSpec("tag_fields_of_tagged_bases", cross_module.tag_fields_of_tagged_bases, when=_tags_structs),
            PassSpec(
                "write_listed_schema_tags",
                late(modules.write_listed_schema_tags),
                when=lambda self, _: self.config.tag_variants_by_listed_schema,
            ),
            PassSpec(
                "flatten_conflicting_final_layouts",
                cross_module.flatten_conflicting_final_layouts,
            ),
            PassSpec(
                "flatten_narrowed_inherited_fields",
                cross_module.flatten_narrowed_inherited_fields,
                when=lambda self, _: self.data_model_type._KEEPS_INHERITED_FIELD_TYPES,
            ),
            PassSpec(
                "write_enum_member_tags_as_values",
                cross_module.write_enum_member_tags_as_values,
                when=lambda self, _: not self._tag_capabilities.literal_holds_members,
            ),
            PassSpec(
                "warn_enums_admitting_other_values",
                lambda self, _: cross_module.warn_enums_admitting_other_values(self),
            ),
            PassSpec(
                "import_removed_reuse_canonicals",
                late(cross_module.import_removed_reuse_canonicals),
            ),
            PassSpec(
                "import_renamed_types",
                late(cross_module.import_renamed_types),
            ),
            PassSpec(
                "import_enum_member_literal_classes",
                late(cross_module.import_enum_member_literal_classes),
            ),
        ),
    ),
    Segment(
        "generic_base_class",
        Phase.CROSS_MODULE,
        _as_finish_run,
        (
            PassSpec(
                "apply_generic_base_class",
                late(cross_module.apply_generic_base_class),
                when=lambda self, _: self.use_generic_base_class and bool(self.generic_base_class_config),
            ),
            PassSpec(
                "join_base_rules",
                late(cross_module.join_base_rules),
                when=lambda self, _: self.generate_schema_validators,
            ),
        ),
        enters_phase=False,
    ),
    Segment(
        "decide",
        Phase.DECIDE,
        _as_finish_run,
        (
            DecisionPhase("decision_passes", lambda runner, self, run: decide.decide(self, runner, run)),
            PassSpec("drop_crashing_constraints", late(cross_module.drop_crashing_constraints), when=_tags_structs),
        ),
    ),
    Segment(
        "render_preparation",
        Phase.RENDER_PREPARATION,
        _as_finish_run,
        (
            ForEachModule(
                "assign_forward_reference_fields_of_modules",
                lambda self, _: self._prepared_modules,
                MODULE_FORWARD_REFERENCE_ASSIGNMENT,
            ),
            PassSpec(
                "fix_constructor_field_ordering",
                lambda self, run: constructor_order.fix_constructor_field_ordering_bases_first(
                    self,
                    _models_before_override_removal(self, run),
                    constructor_order.InheritedFieldCopies(
                        run.contexts, run.internal_modules, run.model_path_to_module_name
                    ),
                ),
            ),
            PassSpec(
                "settle_module_unused_models",
                lambda self, run: render_prep.settle_module_unused_models(self, self._prepared_modules, run),
            ),
            PassSpec(
                "unbind_hidden_type_fields",
                lambda self, run: render_prep.unbind_hidden_type_fields(self, _context_models(run.contexts)),
            ),
            PassSpec(
                "define_enums_before_defaults",
                late(modules.define_enums_before_defaults),
                when=_writes_enum_members_as_defaults,
            ),
            ForEachModule(
                "prepare_module_rendering",
                lambda self, _: self._prepared_modules,
                MODULE_RENDER_PREPARATION_BODY,
            ),
            PassSpec(
                "keep_string_alias_names_out_of_union_operator",
                lambda self, run: type_aliases.keep_string_alias_names_out_of_union_operator(self, run.contexts),
            ),
            PassSpec(
                "fix_tag_opt_out_field_ordering",
                lambda self, run: constructor_order.fix_tag_opt_out_field_ordering(
                    self, self._tag_plan.opted_out, run.contexts
                ),
                when=_tags_structs,
            ),
            HookCall(
                "finalize_modules",
                lambda self, run: self._finalize_modules(
                    run.contexts,
                    run.unused_models,
                    run.model_to_module_models,
                    run.module_to_import,
                    run.forwarder_map,
                    with_import=bool(run.args.with_import),
                    config=run.config,
                    internal_modules=run.internal_modules,
                    model_path_to_module_name=run.model_path_to_module_name,
                ),
            ),
        ),
    ),
    Segment(
        "finish",
        Phase.IMPORTS,
        _as_finish_run,
        (
            PassSpec(
                "record_generated_class_names",
                late(imports.record_generated_class_names),
                when=lambda self, _: collecting_class_names() or self.run_context.records_model_names,
            ),
            PassSpec(
                "translate_final_name_keys",
                late(imports.translate_final_name_keys),
            ),
            PassSpec(
                "record_model_placement",
                lambda self, run: imports.record_model_placement(
                    self, run.contexts, has_internal_modules=bool(run.internal_modules)
                ),
            ),
            PassSpec("check_model_inheritance", lambda self, run: self._check_model_inheritance(run.contexts)),
            PassSpec(
                "reject_alias_cycles_without_schema",
                lambda self, run: imports.reject_alias_cycles_without_schema(
                    self, run.contexts, evaluates_annotations=not run.config.use_deferred_annotations
                ),
                when=lambda self, _: imports.alias_loop_failure(self.data_model_type) is not None,
            ),
            PassSpec(
                "reject_lone_surrogates_pydantic_reads",
                lambda self, run: imports.reject_lone_surrogates_pydantic_reads(self, run.contexts),
                when=lambda self, _: self.data_model_type._READ_BY_PYDANTIC,
            ),
            PassSpec(
                "warn_about_dropped_constraints",
                lambda self, run: imports.warn_about_dropped_constraints(self, run.contexts),
            ),
            PassSpec("warn_about_unread_object_rules", lambda self, _: imports.warn_about_unread_object_rules(self)),
            PassSpec(
                "warn_about_decimal_defaults",
                lambda self, _: imports.warn_about_decimal_defaults(self),
            ),
            PassSpec(
                "warn_about_variant_discriminator_tags",
                lambda self, _: imports.warn_about_variant_discriminator_tags(self),
            ),
            PassSpec(
                "warn_about_msgspec_decoding",
                lambda self, run: imports.warn_about_msgspec_decoding(
                    self, run.contexts, run.decisions.merged_str_like_unions
                ),
                when=lambda self, _: self.data_model_type.REQUIRES_TAGGED_UNION_DISCRIMINATOR,
            ),
            PassSpec(
                "warn_about_unmatched_type_override_keys",
                lambda self, _: imports.warn_about_unmatched_type_override_keys(self),
                when=lambda self, _: bool(self.type_overrides),
            ),
            PassSpec(
                "set_nested_model_default_factory_metadata",
                lambda self, run: self._set_nested_model_default_factory_metadata(run.contexts),
                when=lambda self, _: self.use_default_factory_for_optional_nested_models,
            ),
            PassSpec(
                "reject_python_regex_untrusted_input",
                lambda self, run: imports.reject_python_regex_untrusted_input(self, run.contexts),
                when=lambda self, _: self.untrusted_input,
            ),
            PassSpec(
                "record_pydantic_floor",
                lambda self, run: imports.record_pydantic_floor(self, run.contexts),
                when=lambda *_: _PYDANTIC_FLOORS.get() is not None,
            ),
            PassSpec("add_root_init_result", lambda _, run: imports.add_root_init_result(run)),
        ),
        enters_phase=False,
    ),
    Segment(
        "render",
        Phase.RENDER,
        _as_finish_run,
        (PassSpec("render_modules", late(imports.render)),),
    ),
)
"""The passes of ``parse()``, in execution order."""
