"""The structure passes (L3): the output modules the settled models are grouped into, deduplicated and merged.

Each pass is a function of the parser and the structure state or the run, called from the pipeline tables of
``parser/_passes/_tables.py``; the parser comes in through ``StructureHost``, which ``Parser`` satisfies structurally.
"""

from __future__ import annotations

import operator
import os.path
from collections import defaultdict
from itertools import count, groupby
from keyword import iskeyword
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from typing_extensions import Protocol

from datamodel_code_generator._free_names import first_free
from datamodel_code_generator._model_keys import model_key_of
from datamodel_code_generator._parse_memo import MemoTable
from datamodel_code_generator._shared_types import Error
from datamodel_code_generator.enums import AllExportsScope, ModuleSplitMode
from datamodel_code_generator.model.base import (
    DataModel,
    forget_model_memos,
    get_module_path,
    get_resolve_reference_action_capabilities,
    remember_nested_factory_order_before_nullability,
)
from datamodel_code_generator.parser._graph_ids import keyed_models
from datamodel_code_generator.parser._init_exports import exported_names
from datamodel_code_generator.parser._model_shapes import COLLAPSE_REUSE, SAME_NAME, TREE_SCOPE
from datamodel_code_generator.parser._passes._import_edges import _failing_import_cycles, module_dependency_graph
from datamodel_code_generator.parser._passes._name_allocation import scheme_resolver, suffix_kind
from datamodel_code_generator.parser._passes._shared import (
    BaseStandInHost,
    DataModelTypeHost,
    DeduplicationHost,
    RebuildHost,
    RecursionFactsHost,
    RootModelTypeHost,
    TargetPythonVersionHost,
    _sort_models_by_class_body_references,
    carried_model_identities,
    compared_models,
    merge_duplicate,
    rebuilt_as,
    removes_reuse_duplicate,
    require_update_action,
    root_model_base_hold,
    subclass_duplicate,
    without_stand_ins,
)
from datamodel_code_generator.parser._passes._state import Forwarder, _ModuleNames
from datamodel_code_generator.parser._tag_plan import TagPlanHost, declared_union_tags
from datamodel_code_generator.reference import _module_prefix_and_class, schema_path_of
from datamodel_code_generator.util import camel_to_snake

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from datamodel_code_generator._format_types import PythonVersion
    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.format import CodeFormatter, Formatter
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._model_shapes import ModelShapes
    from datamodel_code_generator.parser._naming import NamingPlan
    from datamodel_code_generator.parser._passes._import_edges import ImportCycleSeeds
    from datamodel_code_generator.parser._passes._shared import RootModelForm
    from datamodel_code_generator.parser._passes._state import (
        ConfigT,
        ForwarderMap,
        ModuleModels,
        ModulePath,
        SortedDataModels,
        StructuredRun,
        _StructureState,
    )
    from datamodel_code_generator.reference import ModelResolver, Reference
    from datamodel_code_generator.types import DataType

__all__ = [
    "StructureHost",
    "alias_fieldless_children_of_root_aliases",
    "apply_forced_invalid_dotted_stdout_repair",
    "apply_reuse_model_tree_scope",
    "build_structure",
    "configure_code_formatter",
    "delete_duplicate_models",
    "detect_standard_generation_templates",
    "get_module_directory",
    "group_models_by_module",
    "rename_submodules_hidden_by_classes",
    "replace_duplicate_name_in_module",
    "reset_collapsed_reuse_state",
    "resolve_module_circular_imports",
    "snapshot_union_tags",
]


class StructureHost(
    RecursionFactsHost,
    BaseStandInHost,
    DeduplicationHost,
    DataModelTypeHost,
    RebuildHost,
    RootModelTypeHost,
    TargetPythonVersionHost,
    TagPlanHost,
    Protocol,
):
    """The options, run state and hooks of the parser that the structure passes read and write."""

    _uses_standard_generation_templates: bool
    _hidden_submodule_renames: tuple[tuple[ModulePath, str], ...]
    _renamed_module_inputs: dict[Path, Path]

    @property
    def _configured_generation_types_are_builtin(self) -> bool:
        """Whether the configured model, field and type manager types are the builtin ones."""

    @property
    def _declared_class_stand_ins(self) -> set[ModelKey]:
        """The stand-ins of schemas whose ``x-python-import`` declares the class, which no root-model rule drops."""

    @property
    def _naming_plan(self) -> NamingPlan:
        """The names planned after the last claim (``parser/_passes/naming.py:name_models``)."""

    @property
    def _import_cycle_seeds(self) -> ImportCycleSeeds:
        """What an earlier attempt of the run found to fail as the output is imported."""

    @property
    def _merged_copies(self) -> set[DataModel]:
        """The copies of schemas merged from another document."""

    @property
    def _self_named_root_models(self) -> list[DataModel]:
        """The root models naming themselves that the deduplication of root models dropped, whose users name them."""

    @property
    def config(self) -> ParserConfig:
        """The parser configuration."""

    @property
    def custom_class_name_generator(self) -> Callable[[str], str] | None:
        """The function that generates class names, if configured."""

    @property
    def custom_formatter(self) -> list[str] | None:
        """The custom formatter modules, if configured."""

    @property
    def defer_formatting(self) -> bool:
        """Whether formatting waits until every module is written."""

    @property
    def formatters(self) -> list[Formatter] | None:
        """The configured formatters."""

    @property
    def data_model_field_type(self) -> type[DataModelFieldBase]:
        """The field type of the output."""

    @property
    def data_model_root_type(self) -> type[DataModel]:
        """The configured root model representation of the output."""

    @property
    def data_type(self) -> type[DataType]:
        """The data type class of the type manager."""

    @property
    def model_resolver(self) -> ModelResolver:
        """The resolver of class names, whose reserved names the per-module renames keep."""

    @property
    def shared_module_name(self) -> str:
        """The name of the module tree-scope reuse moves shared models to."""

    def _apply_forced_invalid_dotted_stdout_repair(
        self, module_models: ModuleModels, module_split_mode: ModuleSplitMode | None
    ) -> bool:
        """Flatten the invalid dotted modules of stdout output, and return whether it did."""

    def _build_code_formatter(self, settings_path: Path | None, *, is_multi_module_output: bool) -> CodeFormatter:
        """Return the code formatter of the run."""

    def _build_module_structure(
        self,
        sorted_data_models: SortedDataModels,
        module_split_mode: ModuleSplitMode | None,
        all_exports_scope: AllExportsScope | None,
        model_identities: Mapping[DataModel, str] | None = None,
    ) -> tuple[
        ModuleModels,
        set[ModulePath],
        ForwarderMap,
        dict[DataModel, tuple[ModulePath, list[DataModel]]],
        dict[str, str],
        Mapping[DataModel, str] | None,
    ]:
        """Return the output modules of the sorted models, and ``model_identities`` carried to the replacing models."""

    def _get_duplicate_root_reference(
        self, model: DataModel, root_data_type: DataType, models_set: set[DataModel]
    ) -> Reference | None:
        """Return the model a duplicated root model names, which replaces it."""

    def _should_preserve_explicit_root_class_name(self, class_name: str) -> bool:
        """Return whether a class name of an explicit root keeps its leading underscore."""


def _module_key(
    data_model: DataModel, module_split_mode: ModuleSplitMode | None, target_python_version: PythonVersion
) -> ModulePath:
    if module_split_mode == ModuleSplitMode.Single:
        return (*data_model.module_path, camel_to_snake(data_model.class_name, target_python_version))
    return tuple(data_model.module_path)


def _group_models_by_module(parser: StructureHost, state: _StructureState, data_models: Iterable[DataModel]) -> None:
    """Group models into the output modules of ``state``, with the required empty package levels, and index them."""
    module_split_mode, target_python_version = state.module_split_mode, parser.target_python_version

    def sort_key(data_model: DataModel) -> tuple[int, ModulePath]:
        key = _module_key(data_model, module_split_mode, target_python_version)
        return (len(key), key)

    grouped_models = groupby(
        sorted(data_models, key=sort_key, reverse=True),
        key=lambda model: _module_key(model, module_split_mode, target_python_version),
    )
    module_models: ModuleModels = []
    previous_module: ModulePath = ()
    for module, models in ((key, [*values]) for key, values in grouped_models):
        if len(previous_module) - len(module) > 1:
            module_models.extend(
                (previous_module[:parts], []) for parts in range(len(previous_module) - 1, len(module), -1)
            )
        module_models.append((module, models))
        previous_module = module
    state.module_models = module_models
    _index_module_models(state)


def _index_module_models(state: _StructureState) -> None:
    """Index the models of the output modules of ``state``, which are grouped already."""
    model_to_module_models: dict[DataModel, tuple[ModulePath, list[DataModel]]] = {}
    model_path_to_module_name = _ModuleNames()
    for module, models in state.module_models:
        for model in models:
            model_to_module_models[model] = module, models
            if state.module_split_mode == ModuleSplitMode.Single:
                model_path_to_module_name.assign(model, ".".join(module))
    state.model_to_module_models, state.model_path_to_module_name = model_to_module_models, model_path_to_module_name


def _merged_class_names(class_names: Sequence[str]) -> tuple[str, ...]:
    """Return one distinct class name per model merged into one module, in merge order.

    A model keeps its name unless an earlier model of the merge already holds it; a later holder takes
    ``<name>_<n>`` with the smallest ``n >= 1`` that no model of the merge holds or has already taken.
    """
    taken = set(class_names)
    held: set[str] = set()
    names: list[str] = []
    for name in class_names:
        if name not in held:
            held.add(name)
            names.append(name)
            continue
        candidate, _ = first_free(name, taken.__contains__, "underscore", start=1)
        taken.add(candidate)
        names.append(candidate)
    return tuple(names)


def _shared_class_names(class_names: Sequence[str]) -> tuple[str, ...]:
    """Return one distinct class name per canonical model of the shared module, in the order the module writes them.

    The numbering is ``_merged_class_names`` from the last canonical backwards: the one written last keeps the name,
    which Python binds and every user imported before the names were distinct.
    """
    return _merged_class_names(class_names[::-1])[::-1]


def get_module_directory(module: tuple[str, ...]) -> tuple[str, ...]:
    """Get the directory portion of a module tuple.

    Note: Module tuples in module_models do NOT include .py extension.
    The last element is either the module name (e.g., "issuing") or empty for root.

    Examples:
        ("pkg",) -> ("pkg",) - root module
        ("pkg", "issuing") -> ("pkg",) - submodule
        ("foo", "bar", "baz") -> ("foo", "bar") - deeply nested module
    """
    if not module:
        return ()
    if len(module) == 1:
        return module
    return module[:-1]


def renders_as_duplicate(
    parser: StructureHost, model: DataModel, original_model: DataModel, shapes: ModelShapes[DataModel, Reference]
) -> bool:
    """Return whether a model renders like the first model of its class name.

    A copy of a schema merged from another document compares with referenced names masked, since the
    nested models it names only become the shared ones as they collapse in the same pass.
    """
    return shapes.key(model) == shapes.key(original_model) or (
        not parser._merged_copies.isdisjoint((model, original_model))
        and shapes.shape(model)[0] == shapes.shape(original_model)[0]
    )


def settled_root_form(parser: StructureHost, model: DataModel) -> RootModelForm | None:
    """Return how deduplication takes a model as a root model (``Parser._root_model_form``), if it does.

    A stand-in of a schema whose ``x-python-import`` declares the class is no root model to it, whatever it is built as.
    """
    if model_key_of(model.reference) in parser._declared_class_stand_ins:
        return None
    return parser._root_model_form(model)


def _drop_root_model_bases(
    parser: StructureHost, model: DataModel, form: RootModelForm, *, retired: bool = False
) -> None:
    """Remove a root model from the bases of the models that do not hold it, which keep their default base.

    How a child holds it is ``root_model_base_hold``'s answer: Pydantic refuses a subclass of a root model class that
    declares its own fields or takes another base, so only a child that adds nothing stays on it, which is then a root
    model class too and writes no config item one refuses (``mark_root_model_subclass``); a child that becomes an alias
    of it keeps it until ``alias_fieldless_children_of_root_aliases`` rebuilds the child. A ``retired`` root model
    leaves the output, so it leaves the bases of every child.
    """
    builder = parser._graph_builder
    for child in model.reference.iter_data_model_children():
        hold = (
            None
            if retired
            else root_model_base_hold(
                child,
                model,
                configured=form == "configured",
                fieldless_children=parser.keep_root_model_bases_of_fieldless_children,
                data_type_manager=parser.data_type_manager,
            )
        )
        if hold == "alias":
            continue
        if hold == "base":
            builder.mark_root_model_subclass(child)
            continue
        builder.set_base_classes(
            child,
            [bc for bc in child.base_classes if bc.reference is not model.reference],
        )
        if not child.base_classes:
            builder.reset_base_classes(child)


def _drop_duplicate_root_model(parser: StructureHost, model: DataModel, root_reference: Reference) -> None:
    """Redirect the users of a duplicated root model to the reference its root names, detach its types and retire it.

    A root model whose root names the model itself has no other model to redirect them to: the models that inherit
    it drop it from their bases, as they drop every other root model, and the fields that use it keep naming it until
    every module is processed (``_self_named_root_models``): ``type_users_of_looping_ref_chains_by_any`` then types
    them ``Any`` where nothing builds from the annotations, and ``reject_alias_cycles_without_schema`` rejects them
    where Pydantic builds or msgspec decodes the output.
    """
    parser._graph_builder.redirect_reference_users(model.reference, root_reference)
    parser._graph_builder.detach_model_data_type_refs(model)
    if root_reference is model.reference:
        parser._self_named_root_models.append(model)
        _drop_root_model_bases(parser, model, "configured", retired=True)
    parser._graph_builder.retire_model(model)


def delete_duplicate_models(parser: StructureHost, models: list[DataModel]) -> None:  # noqa: PLR0912
    if not models:
        return

    model_class_names: dict[str, DataModel] = {}
    shapes = parser._model_shapes(SAME_NAME)
    model_to_duplicate_models: defaultdict[DataModel, list[DataModel]] = defaultdict(list)
    # Use set for O(1) membership checks and collect removals for batch processing
    models_set = set(models)
    models_to_remove: set[DataModel] = set()
    reuse_constraint = (
        parser._reuse_optimization_context.allows_model if parser._reuse_optimization_context.constrains else None
    )
    for model in parser._reuse_groups.site_models_last(models):
        reuse_allowed = reuse_constraint is None or reuse_constraint(model)
        if (form := settled_root_form(parser, model)) is not None:
            # backward compatible
            # Remove duplicated root model
            if (
                reuse_allowed
                and form == "configured"
                and (
                    root_reference := parser._get_duplicate_root_reference(model, model.fields[0].data_type, models_set)
                )
            ):
                _drop_duplicate_root_model(parser, model, root_reference)
                models_to_remove.add(model)
                continue
            _drop_root_model_bases(parser, model, form)

        class_name = shapes.source.own_class_name(model) or model.class_name
        if (
            reuse_allowed
            and (original_model := model_class_names.get(class_name)) is not None
            and parser._reuse_optimization_context.allows_model(original_model)
            and renders_as_duplicate(parser, model, original_model, shapes)
        ):
            if shapes.references_match(original_model, model):
                model_to_duplicate_models[original_model].append(model)
            continue
        model_class_names[class_name] = model
    for model, duplicate_models in model_to_duplicate_models.items():
        for duplicate_model in duplicate_models:
            merge_duplicate(parser, duplicate_model, model, shapes.row, keeps_duplicate_tags=False)
            models_to_remove.add(duplicate_model)

    if parser.reuse_model and parser.collapse_reuse_models:
        max_iterations, iteration = len(models), 0
        shapes = parser._model_shapes(COLLAPSE_REUSE)
        while True:
            iteration += 1
            if iteration > max_iterations:  # pragma: no cover - guards the collapse fixpoint against an endless loop
                msg = f"Deduplication exceeded max iterations ({max_iterations})"
                raise RuntimeError(msg)

            shapes.memo.clear()
            content_key_to_models: dict[tuple[Any, ...], list[DataModel]] = defaultdict(list)
            for model in compared_models(parser, shapes.row, models):
                if model in models_to_remove:
                    continue
                content_key_to_models[shapes.key(model)].append(model)

            if not (
                duplicates := [
                    (canonical, dup)
                    for group in content_key_to_models.values()
                    if len(group) > 1
                    for canonical, dup in shapes.iter_matching_duplicates(
                        parser._reuse_groups.typed_map_values_last(group),
                        keyed=False,
                    )
                    if dup not in models_to_remove
                ]
            ):
                break

            for canonical, duplicate in duplicates:
                merge_duplicate(parser, duplicate, canonical, shapes.row, keeps_duplicate_tags=True)
                models_to_remove.add(duplicate)

    if models_to_remove:
        parser._graph_builder.set_module_models(models, [m for m in models if m not in models_to_remove])


def replace_duplicate_name_in_module(parser: StructureHost, models: list[DataModel]) -> None:
    """Make class names unique within a module.

    Row ``legacy-module-restore``: once the classes are unique, a model the resolver numbered takes back the name it
    asked for (``NamingPlan.base_of``) where the module leaves it free, the first such model first. Then a model
    whose planned name reads models of the module that now hold their bases takes the name composed from those
    (``NamingPlan.restores_in``) where the module leaves it free, a model after the models it reads.
    Renames change the rendered type hints of referencing models, so cached dedup keys of the
    module are dropped whenever a model is renamed. Models of typed map values come last, so the other
    models keep the names they had before values were typed. A stand-in, which is never written, neither takes nor
    keeps a name from the others, and the class it stands for binds its name as an import of each model that
    inherits it.
    """
    models = all_models = parser._reuse_groups.typed_map_values_last(models)
    for model in models:
        model._write_pre_render_nullability()
        remember_nested_factory_order_before_nullability(model)
    models = without_stand_ins(parser, models)
    exclude_names = {i.alias or i.import_ for m in models for i in m.imports}
    if stand_ins := parser._base_stand_in_imports:
        exclude_names.update(
            import_.alias or import_.import_
            for model in models
            for base_class in model.base_classes
            if base_class.reference is not None
            and (import_ := stand_ins.get(model_key_of(base_class.reference))) is not None
        )
    module = _module_prefix_and_class(models[0].reference.name)[0] if models else ""
    config = parser.config
    scoped_model_resolver = scheme_resolver(
        "module",
        exclude_names=exclude_names,
        keeps_names=bool(parser.custom_class_name_generator),
        duplicate_name_suffix_map=(
            config.duplicate_name_suffix if config.use_duplicate_name_suffix_for_every_collision else None
        ),
        target_python_version=parser.target_python_version,
        reserved_names=parser.model_resolver.reserved_names_in_module(module),
    )

    model_names: dict[str, DataModel] = {}
    renamed = False
    for model in models:
        class_name: str = model.class_name
        generated_name: str = scoped_model_resolver.add(
            [model.path],
            class_name,
            unique=True,
            class_name=True,
            model_type=suffix_kind(model),
            preserve_class_name=parser._should_preserve_explicit_root_class_name(class_name),
        ).name
        if class_name != generated_name:
            parser._graph_builder.rename_model(model, class_name=generated_name, scheme="module")
            renamed = True
        model_names[model.class_name] = model

    def give_back(model: DataModel, name: str) -> bool:
        if name in model_names or scoped_model_resolver.reserved_for_another(name, model.path):
            return False
        del model_names[model.class_name]
        parser._graph_builder.rename_model(model, class_name=name, scheme="module")
        model_names[name] = model
        return True

    plan = parser._naming_plan
    for model in models:
        if (duplicate_name := plan.base_of(model)) and give_back(model, duplicate_name):
            renamed = True
    if restores := plan.restores_in(models):
        by_key = {model_key_of(model.reference): model for model in models}
        for model, restore in restores:
            if all(
                (read := by_key.get(key)) is not None and read.class_name == cls for key, cls in restore.reads
            ) and give_back(model, restore.cls):
                renamed = True

    if not renamed:
        return
    for model in all_models:
        model.invalidate_render_caches()


def find_duplicate_models_across_modules(
    parser: StructureHost,
    module_models: list[tuple[tuple[str, ...], list[DataModel]]],
) -> list[tuple[tuple[str, ...], DataModel, tuple[str, ...], DataModel]]:
    """Find duplicate models across all modules by comparing render output, imports and referenced models.

    Type hints render references by name before imports are resolved, so equal render output from
    different modules can still reference different models that share a name.
    """
    model_modules = {
        model: module for module, models in module_models for model in compared_models(parser, TREE_SCOPE, models)
    }
    shapes = parser._model_shapes(TREE_SCOPE)
    return [
        (model_modules[model], model, model_modules[canonical], canonical)
        for canonical, model in shapes.iter_matching_duplicates(
            parser._reuse_groups.typed_map_values_last(list(model_modules)),
            keyed=True,
        )
    ]


def replace_typed_map_value_duplicates(
    parser: StructureHost,
    module_models: list[tuple[tuple[str, ...], list[DataModel]]],
    duplicates: Sequence[tuple[tuple[str, ...], DataModel, tuple[str, ...], DataModel]],
) -> list[tuple[tuple[str, ...], DataModel, tuple[str, ...], DataModel]]:
    """Replace typed map values by the other models they duplicate, leaving the rest to the shared module.

    Those other models stay where they are, as they did before map values were typed.
    """
    groups = parser._reuse_groups
    module_lists = dict(module_models)
    remaining = []
    for duplicate in duplicates:
        duplicate_module, duplicate_model, _, canonical = duplicate
        if groups.yields_to(duplicate_model, canonical):
            merge_duplicate(parser, duplicate_model, canonical, TREE_SCOPE, keeps_duplicate_tags=False)
            models = module_lists[duplicate_module]
            parser._graph_builder.set_module_models(models, [m for m in models if m is not duplicate_model])
        else:
            remaining.append(duplicate)
    return remaining


def validate_shared_module_name(
    parser: StructureHost,
    module_models: list[tuple[tuple[str, ...], list[DataModel]]],
) -> None:
    """Validate that the shared module name doesn't conflict with existing modules."""
    shared_module = parser.shared_module_name
    existing_module_names = {module[0] for module, _ in module_models if module}
    if shared_module in existing_module_names:
        msg = (
            f"Schema file or directory '{shared_module}' conflicts with the shared module name. "
            f"Use --shared-module-name to specify a different name."
        )
        raise Error(msg)


def create_shared_module_from_duplicates(  # noqa: PLR0912
    parser: StructureHost,
    module_models: list[tuple[tuple[str, ...], list[DataModel]]],
    duplicates: Sequence[tuple[tuple[str, ...], DataModel, tuple[str, ...], DataModel]],
    reference_models: list[DataModel] | None,
) -> tuple[tuple[str, ...], list[DataModel]]:
    """Create shared module with canonical models and replace duplicates with inherited models.

    The canonicals were unique in their own modules only, so they take distinct names (``_shared_class_names``)
    before the duplicates name them. A duplicate that is removed rather than replaced hands every user to the shared
    model, since users in other modules would otherwise import it from a module that no longer defines it. The
    subclass that replaces a duplicate is named by the users of its module; where an earlier attempt of the run found
    the import cycle of that module to fail (``ImportCycleSeeds.merges``), by every user, the shared module's
    canonicals included: the cycle merges into an ``_internal`` module, which the subclass moves to, so a user that
    kept naming the duplicate would name a model no module defines.
    """
    shared_module = parser.shared_module_name

    shared_models: list[DataModel] = []
    canonical_models_seen: set[DataModel] = set()

    # Process in order of first appearance in duplicates to ensure stable ordering
    for _, _, _, canonical in duplicates:
        if canonical in canonical_models_seen:
            continue
        canonical_models_seen.add(canonical)
        parser._graph_builder.update_model_reference(canonical, new_file_path=Path(f"{shared_module}.py"))
        shared_models.append(canonical)
    named_models = without_stand_ins(parser, shared_models)
    shared_class_names = _shared_class_names([model.class_name for model in named_models])
    for model, class_name in zip(named_models, shared_class_names, strict=True):
        if model.class_name != class_name:
            parser._graph_builder.rename_model(model, class_name=class_name, scheme="shared-module")

    inherits = parser.data_model_type.SUPPORTS_TREE_SCOPE_REUSE_MODEL_INHERITANCE
    updated_models: list[DataModel] = []

    module_models_sets: dict[tuple[str, ...], set[DataModel]] = {
        module: set(models) for module, models in module_models
    }
    models_to_remove: dict[tuple[str, ...], set[DataModel]] = defaultdict(set)
    seeded = {module for merge in parser._import_cycle_seeds.merges for module in merge}

    def users_of(module: tuple[str, ...], models: list[DataModel]) -> list[DataModel]:
        if reference_models is not None:
            return reference_models
        if module not in seeded:
            return models
        return [*shared_models, *(model for _, listed in module_models for model in listed)]

    for duplicate_module, duplicate_model, _, canonical_model in duplicates:
        listed_models = module_models_sets.get(duplicate_module, ())
        if duplicate_model not in listed_models:  # pragma: no cover - invariant: a duplicate is listed in its module
            msg = f"Duplicate model {duplicate_model.name} not found in module {duplicate_module}"
            raise RuntimeError(msg)

        models = next(listed for module, listed in module_models if module == duplicate_module)
        if removes_reuse_duplicate(parser, duplicate_model, inherits=inherits):
            merge_duplicate(parser, duplicate_model, canonical_model, TREE_SCOPE, keeps_duplicate_tags=True)
            models_to_remove[duplicate_module].add(duplicate_model)
        elif (
            updated := subclass_duplicate(
                parser, duplicate_model, canonical_model, models, users_of(duplicate_module, models)
            )
        ) is not None:
            updated_models.append(updated)

    for canonical in canonical_models_seen:
        for module, models_set in module_models_sets.items():
            if canonical in models_set:
                models_to_remove[module].add(canonical)
                break
        else:  # pragma: no cover - invariant: a canonical model is listed in a module
            msg = f"Canonical model {canonical.name} not found in any module"
            raise RuntimeError(msg)

    for module, models in module_models:
        to_remove = models_to_remove.get(module)
        if to_remove:
            parser._graph_builder.set_module_models(models, [m for m in models if m not in to_remove])

    if reference_models is not None:
        # Relocation can introduce forward references after the initial sort.
        keyed = keyed_models(shared_models, "shared module forward references")
        later_shared_keys: set[ModelKey] = set()
        for model in reversed(shared_models):
            if parser.generation_store.index.referenced_keys_for_model(model, keyed) & later_shared_keys:
                updated_models.append(model)
            later_shared_keys.add(model_key_of(model.reference))
    if updated_models:
        require_update_action(parser, updated_models)

    return (shared_module,), shared_models


def reuse_model_tree_scope(
    parser: StructureHost,
    module_models: list[tuple[tuple[str, ...], list[DataModel]]],
    module_split_mode: ModuleSplitMode | None,
) -> tuple[tuple[str, ...], list[DataModel]] | None:
    """Deduplicate models across all modules, placing shared models in shared.py."""
    duplicates = find_duplicate_models_across_modules(parser, module_models)
    if parser._reuse_groups.typed_map_values:
        duplicates = replace_typed_map_value_duplicates(parser, module_models, duplicates)
    if not duplicates:
        return None

    validate_shared_module_name(parser, module_models)
    # Single-model splitting puts users outside the duplicate's original module.
    reference_models = (
        [model for _, models in module_models for model in models]
        if module_split_mode == ModuleSplitMode.Single
        else None
    )
    return create_shared_module_from_duplicates(parser, module_models, duplicates, reference_models)


def compute_internal_module_path(
    scc_modules: AbstractSet[tuple[str, ...]],
    existing_modules: set[tuple[str, ...]],
    *,
    base_name: str = "_internal",
) -> tuple[str, ...]:
    directories = [get_module_directory(m) for m in sorted(scc_modules)]

    if not directories or any(not d for d in directories):
        prefix: tuple[str, ...] = ()
    else:
        path_strings = ["/".join(d) for d in directories]
        common = os.path.commonpath(path_strings)
        prefix = tuple(common.split("/")) if common else ()

    name, _ = first_free(base_name, lambda name: (*prefix, name) in existing_modules, "underscore")
    return (*prefix, name)


def collect_scc_models(
    scc: AbstractSet[tuple[str, ...]],
    result_modules: dict[tuple[str, ...], list[DataModel]],
) -> tuple[list[DataModel], dict[int, tuple[str, ...]]]:
    """Collect all models from SCC modules.

    Returns:
        - List of all models in the SCC
        - Mapping from model id to its original module
    """
    all_models: list[DataModel] = []
    model_to_module: dict[int, tuple[str, ...]] = {}
    for scc_module in sorted(scc):
        for model in result_modules[scc_module]:
            all_models.append(model)
            model_to_module[id(model)] = scc_module
    return all_models, model_to_module


def rename_and_relocate_scc_models(
    parser: StructureHost,
    all_scc_models: list[DataModel],
    model_to_original_module: dict[int, tuple[str, ...]],
    internal_module: tuple[str, ...],
    internal_path: Path,
) -> defaultdict[tuple[str, ...], list[tuple[str, str]]]:
    """Rename duplicate classes and relocate models to internal module.

    Class names follow ``_merged_class_names``; forwarders re-export each model under its original name. A stand-in
    moves with its module, but takes no part in the names and is re-exported nowhere.

    Returns:
        Mapping from original module to list of (original_name, new_name) tuples.
    """
    internal_module_str = ".".join(internal_module)
    module_class_mappings: defaultdict[tuple[str, ...], list[tuple[str, str]]] = defaultdict(list)
    named_models = without_stand_ins(parser, all_scc_models)
    original_class_names = [model.class_name for model in named_models]
    new_class_names = dict(zip(map(id, named_models), _merged_class_names(original_class_names), strict=True))

    with parser._graph_builder.defer_refresh():
        for model in all_scc_models:
            original_class_name = model.class_name
            new_class_name = new_class_names.get(id(model), original_class_name)
            parser._graph_builder.rename_model(
                model,
                reference_name=new_class_name,
                new_path=f"{internal_module_str}.{new_class_name}",
                new_file_path=internal_path,
                scheme="internal-module",
                schema_path=schema_path_of(model.reference),
            )
            if id(model) in new_class_names:
                module_class_mappings[model_to_original_module[id(model)]].append((original_class_name, new_class_name))

    return module_class_mappings


def _joined_merges(
    merges: list[set[tuple[str, ...]]], cycles: Iterable[set[tuple[tuple[str, ...], int]]]
) -> list[set[tuple[str, ...]]]:
    """Join each import cycle with its modules and the merges whose ``_internal`` module or modules it holds.

    A joined merge takes the place of the first merge it holds; the other merges keep their order, and a cycle that
    holds no merge becomes a merge of its own after them. The cycles are disjoint.
    """
    merge_of = {module: index for index, merge in enumerate(merges) for module in merge}
    group_of = list(range(len(merges)))
    joined = dict(enumerate(map(set, merges)))
    fresh = count(len(merges))
    for cycle in cycles:
        first, *rest = sorted({
            group_of[index if index >= 0 else merge_of[path]] for path, index in cycle if index >= 0 or path in merge_of
        }) or [next(fresh)]
        held = joined.setdefault(first, set())
        for group in rest:
            held |= joined.pop(group)
            group_of = [first if held_group == group else held_group for held_group in group_of]
        held |= {path for path, index in cycle if index < 0}
    return list(joined.values())


def _module_merges(
    parser: StructureHost,
    module_models_list: list[tuple[tuple[str, ...], list[DataModel]]],
    all_exports_scope: AllExportsScope | None,
) -> tuple[list[set[tuple[str, ...]]], list[set[tuple[str, ...]]]]:
    """Find the modules to merge into ``_internal`` modules, from the snapshot of the references between models.

    Return the merges of the released layout, the modules that import each other, and the merges they grow into.

    A merge starts as modules that import each other. Importing a module runs the ``__init__`` module of each package
    above it first, so ``_internal`` can still import itself back: through a forwarder package of the merge above a
    module it imports, or through a module it imports that uses a merged model. The modules of each such import cycle
    that fails join the merge, with the merges whose modules it holds, until none is left; the import cycles that are
    there without the merges stay as they are.
    With ``all_exports_scope``, the ``__init__`` module of a package that is no merged module imports the modules
    below it that have a name to export, so the import cycles through it fail too.
    The modules import each other as ``module_dependency_graph`` reads them. A stand-in is no member of its module: its
    module imports nothing for it, and nothing imports it. The modules of an import cycle that an earlier attempt of
    the run found to fail as the output is imported (``check_import_reads``), which those references do not show, join
    the merges as a failing cycle does.
    """
    if parser._base_stand_in_imports:
        module_models_list = [(module, without_stand_ins(parser, models)) for module, models in module_models_list]
    module_graph = module_dependency_graph(parser.generation_store.index, module_models_list)
    merges = module_graph.circular_components()
    exporting = {module for module, models in module_models_list if next(exported_names(models), None) is not None}
    released = merges
    if seeded := [
        cycle
        for seed in parser._import_cycle_seeds.merges
        if len(cycle := {(module, -1) for module in seed if module in module_graph.edges}) > 1
    ]:
        merges = _joined_merges(merges, seeded)
    while merges and (
        failing := _failing_import_cycles(
            merges,
            [compute_internal_module_path(merge, set()) for merge in merges],
            module_graph,
            exporting,
            all_exports_scope,
            dotted=all_exports_scope is not None and bool(parser.treat_dot_as_module),
        )
    ):
        merges = _joined_merges(merges, failing)
    return released, merges


def _released_internal_modules(
    released: Sequence[set[tuple[str, ...]]], existing_modules: set[tuple[str, ...]]
) -> dict[frozenset[tuple[str, ...]], tuple[str, ...]]:
    """Return the ``_internal`` module that the released layout gives each of its merges, numbered in merge order."""
    paths: dict[frozenset[tuple[str, ...]], tuple[str, ...]] = {}
    for merge in released:
        paths[frozenset(merge)] = compute_internal_module_path(merge, existing_modules | set(paths.values()))
    return paths


def _released_internal_forwarder(  # noqa: PLR0917
    parser: StructureHost,
    merge: set[tuple[str, ...]],
    grown_models: list[DataModel],
    model_to_original_module: dict[int, tuple[str, ...]],
    released_names: dict[int, str],
    internal_module: tuple[str, ...],
    released_internal_modules: frozenset[tuple[str, ...]],
) -> Forwarder:
    """Return the forwarder of the ``_internal`` module that the released layout writes for a merge a grown merge holds.

    It binds the merge's models to the class names that module gave them (``_merged_class_names`` over the merge alone),
    in the order it wrote them.
    """
    models = [model for model in grown_models if model_to_original_module[id(model)] in merge]
    named = without_stand_ins(parser, models)
    merged_names = dict(
        zip(map(id, named), _merged_class_names([released_names[id(model)] for model in named]), strict=True)
    )
    order = _sort_models_by_class_body_references(models, parser.pydantic_v2_root_model_type)
    return Forwarder(
        internal_module,
        tuple(sorted((internal_module, model.class_name, merged_names[id(model)]) for model in named)),
        tuple((merged_names[id(model)], model.class_name) for model in order if id(model) in merged_names),
        released_internal_modules,
    )


def resolve_circular_imports(  # noqa: PLR0914
    parser: StructureHost,
    module_models_list: list[tuple[tuple[str, ...], list[DataModel]]],
    all_exports_scope: AllExportsScope | None,
) -> tuple[list[tuple[tuple[str, ...], list[DataModel]]], set[tuple[str, ...]], ForwarderMap]:
    """Merge the modules of each import cycle into an ``_internal`` module; the modules become forwarders.

    A merge of the released layout (``_module_merges``) keeps the ``_internal`` module that layout gives it. A merge
    that grew takes an ``_internal`` module of its own beside every module and released ``_internal`` module, and each
    module of the released layout that it moves keeps what that layout bound there: a module that only the growth
    joined, and the ``_internal`` module of each released merge it holds, become forwarders that carry their models in
    that layout (``Forwarder.released``), whose imports render adds.

    Returns:
        - Updated module_models_list with models moved to _internal modules
        - Set of _internal modules created
        - Forwarder map: original_module -> ``Forwarder``
    """
    released, merges = _module_merges(parser, module_models_list, all_exports_scope)
    forwarder_map: ForwarderMap = {}
    if not merges:
        return module_models_list, set(), forwarder_map

    existing_modules = {module for module, _ in module_models_list}
    released_paths = _released_internal_modules(released, existing_modules)
    released_internal_modules = frozenset(released_paths.values())
    internal_modules_created: set[tuple[str, ...]] = set()
    released_forwarders: list[tuple[str, ...]] = []

    result_modules: dict[tuple[str, ...], list[DataModel]] = {
        module: list(models) for module, models in module_models_list
    }

    for merge in merges:
        grown = (internal_module := released_paths.get(frozenset(merge))) is None
        if internal_module is None:
            internal_module = compute_internal_module_path(
                merge, existing_modules | released_internal_modules | internal_modules_created
            )
        internal_modules_created.add(internal_module)
        internal_path = Path("/".join(internal_module))

        all_scc_models, model_to_original_module = collect_scc_models(merge, result_modules)
        released_names = {id(model): model.class_name for model in all_scc_models}
        module_class_mappings = rename_and_relocate_scc_models(
            parser, all_scc_models, model_to_original_module, internal_module, internal_path
        )
        joined = set(merge)
        if grown:
            for released_merge in (released_merge for released_merge in released if released_merge <= merge):
                joined -= released_merge
                released_path = released_paths[frozenset(released_merge)]
                forwarder_map[released_path] = _released_internal_forwarder(
                    parser,
                    released_merge,
                    all_scc_models,
                    model_to_original_module,
                    released_names,
                    internal_module,
                    released_internal_modules,
                )
                released_forwarders.append(released_path)
        all_scc_models = _sort_models_by_class_body_references(all_scc_models, parser.pydantic_v2_root_model_type)

        for scc_module in merge:
            module_models = result_modules[scc_module]
            result_modules[scc_module] = []
            if scc_module in module_class_mappings:  # pragma: no branch
                sorted_mappings = sorted(module_class_mappings[scc_module], key=operator.itemgetter(0))
                moved = grown and scc_module in joined
                forwarder_map[scc_module] = Forwarder(
                    internal_module,
                    tuple((internal_module, new_name, original_name) for original_name, new_name in sorted_mappings),
                    tuple(
                        (released_names[id(model)], model.class_name)
                        for model in (without_stand_ins(parser, module_models) if moved else ())
                    ),
                    released_internal_modules if moved else frozenset(),
                )
        result_modules[internal_module] = all_scc_models

    new_module_models: list[tuple[tuple[str, ...], list[DataModel]]] = [
        (internal_module, result_modules[internal_module]) for internal_module in sorted(internal_modules_created)
    ]
    new_module_models.extend((module, []) for module in sorted(released_forwarders))
    new_module_models.extend((module, result_modules.get(module, [])) for module, _ in module_models_list)

    return new_module_models, internal_modules_created, forwarder_map


def group_models_by_module(parser: StructureHost, state: _StructureState) -> None:
    """Group the sorted models into output modules and index them."""
    _group_models_by_module(parser, state, state.sorted_data_models.values())


def reset_collapsed_reuse_state(parser: StructureHost, _state: _StructureState) -> None:
    """Forget the models reuse merged or collapsed reuse removed, and the root models deduplication dropped, before."""
    parser._collapsed_reuse_models.clear()
    parser._merged_duplicates.clear()
    parser._collapsed_reuse_users.clear()
    parser._self_named_root_models.clear()


def snapshot_union_tags(parser: StructureHost, state: _StructureState) -> None:
    """Record the tags of each discriminated union before reuse merges any model."""
    parser._tag_plan.reuse_snapshot = (
        {model: tags for _, models in state.module_models for model in models if (tags := declared_union_tags(model))}
        if parser.reuse_model
        else {}
    )


def _regroup_live_models(parser: StructureHost, state: _StructureState, live_models: Iterable[DataModel]) -> None:
    """Group the sorted models that are among ``live_models`` by module again, in their sorted order."""
    live_model_ids = set(map(id, live_models))
    _group_models_by_module(
        parser, state, (model for model in state.sorted_data_models.values() if id(model) in live_model_ids)
    )


def alias_fieldless_children_of_root_aliases(parser: StructureHost, state: _StructureState) -> None:
    """Rebuild each child that holds a root model written as a type alias as an alias of that root.

    No class inherits a type alias, so a child that ``root_model_base_hold`` answers ``alias`` for, which
    ``_drop_root_model_bases`` left on the root, becomes a root model of the configured representation under its own
    reference, name and module, whose value names the root (``PodLabels: TypeAlias = Labels``), and holds the root's
    values. The new alias is such a root in turn: a child of it that declares fields leaves it, and a child that adds
    nothing becomes an alias of it. Deduplication settled the roots of every module first, so the child keeps the place
    in its module's list, and the run's sorted models take the alias in its place. The schema validator rules the child
    holds (``--generate-schema-validators``) go to the alias's template data, where ``write_rule_aliases_as_classes``
    reads them and writes the alias as a root model class with its rules. The reference path the child was parsed
    from goes to its alias (``carried_model_identities``), so ``--emit-model-metadata`` describes the alias.
    """
    live_models = [model for _, models in state.module_models for model in models]
    if not (roots := [model for model in live_models if settled_root_form(parser, model) == "configured"]):
        return
    live_ids = set(map(id, live_models))
    builder = parser.generation_store.builder()
    aliases: dict[int, DataModel] = {}
    while roots:
        root = roots.pop()
        for child in [*root.reference.iter_data_model_children()]:
            if (
                id(child) not in live_ids
                or root_model_base_hold(
                    child,
                    root,
                    configured=True,
                    fieldless_children=parser.keep_root_model_bases_of_fieldless_children,
                    data_type_manager=parser.data_type_manager,
                )
                != "alias"
            ):
                continue
            live_ids.discard(id(child))
            builder.set_base_classes(child, [])
            alias = rebuilt_as(
                parser,
                child,
                parser.data_model_root_type,
                fields=[
                    parser.data_model_field_type(
                        data_type=parser.data_type(reference=root.reference),
                        name=None,
                        required=True,
                        target_python_version=parser.target_python_version,
                    )
                ],
                held_rules=child.schema_runtime_validation,
            )
            builder.replace_model(child, alias)
            aliases[id(child)] = alias
            _drop_root_model_bases(parser, alias, "configured")
            roots.append(alias)
    if not aliases:
        return
    for _, models in state.module_models:
        builder.set_module_models(models, [aliases.get(id(model), model) for model in models])
    state.model_identities = carried_model_identities(state.model_identities, aliases)
    state.sorted_data_models.update([
        (key, alias) for key, model in state.sorted_data_models.items() if (alias := aliases.get(id(model))) is not None
    ])
    _index_module_models(state)


def apply_forced_invalid_dotted_stdout_repair(parser: StructureHost, state: _StructureState) -> None:
    """Apply the repair of invalid dotted stdout modules, and group the models again when it applied."""
    if not parser._apply_forced_invalid_dotted_stdout_repair(state.module_models, state.module_split_mode):
        return
    _regroup_live_models(parser, state, (model for _, models in state.module_models for model in models))


def _module_segment_renamed(model: DataModel, index: int, segment: str) -> tuple[str | None, Path | None]:
    """Return the reference name and the file path that put ``segment`` at ``index`` of the model's module path.

    The leading segments of a module path come from the model's file path, the others from the dots of its name
    (``get_module_path``).
    """
    name_segments = len(get_module_path(model.name, None, treat_dot_as_module=model._treat_dot_as_module))
    if index >= (file_segments := len(model.module_path) - name_segments):
        parts = model.name.split(".")
        parts[index - file_segments] = segment
        return ".".join(parts), None
    file_path = cast("Path", model.file_path)
    if index == file_segments - 1:
        return None, file_path.with_name(f"{segment}{file_path.suffix}")
    return None, Path(*file_path.parts[:index], segment, *file_path.parts[index + 1 :])


def _rename_module_segment(
    parser: StructureHost, model: DataModel, index: int, segment: str, inputs: dict[Path, Path]
) -> None:
    """Put ``segment`` at ``index`` of the model's module path (``_module_segment_renamed``).

    Where that renames the model's output file, ``inputs`` keeps the input file the new path stands for, through every
    earlier rename of it.
    """
    reference_name, file_path = _module_segment_renamed(model, index, segment)
    if file_path is not None:
        source = cast("Path", model.file_path)
        inputs[file_path] = inputs.get(source, source)
    parser._graph_builder.rename_model(model, reference_name=reference_name, new_file_path=file_path)


def _hidden_submodule_renames(
    classes: set[str], final_classes: AbstractSet[str] | None, submodules: set[str]
) -> dict[str, str]:
    """Return the new name of each submodule a class of its package is named like: the first free ``padded`` name.

    The class names are ``final_classes``, the names an earlier attempt found the package to bind in its output, where
    the run has them, else ``classes``. A name is free when no class by either names, no submodule, no name given
    before and no keyword holds it.
    """
    decided = classes if final_classes is None else final_classes
    taken = {*classes, *decided, *submodules}
    renames: dict[str, str] = {}
    for hidden in sorted(decided & submodules):
        renames[hidden], _ = first_free(hidden, lambda name: name in taken or iskeyword(name), "padded", start=1)
        taken.add(renames[hidden])
    return renames


def rename_submodules_hidden_by_classes(parser: StructureHost, state: _StructureState) -> None:
    """Rename each submodule named like a class of its package, so that importing it leaves the class in place.

    Importing ``pkg.Warn`` binds the name ``Warn`` of the package ``pkg`` to the submodule, in place of the class
    ``Warn`` that ``pkg/__init__.py`` defines. Under --rename-submodules-hidden-by-classes such a submodule, with the
    modules below it, takes the first name of the ``padded`` sequence (``Warn_``) that no class of the package, no
    other submodule of it and no keyword holds; the class keeps its name. Packages are read from the shortest path on,
    so a renamed package's own submodules are found under its new name. A submodule is a segment of a module path
    (``DataModel.module_path``), which ``--module-split-mode single`` extends by the class's own module. The class names
    are those each module gives here (``replace_duplicate_name_in_module``); a later pass can still rename a class
    (``--field-type-collision-strategy rename-type``, an import that shadows it, the ``parent`` strategy of
    ``--collapse-root-models-name-strategy``). Where an earlier attempt of the run found that the names a package binds
    in the output disagree with its renames, the renames of that package read those names
    (``ImportCycleSeeds.package_classes``, which ``reject_class_named_like_submodule`` seeds at L7), and a new name
    is free of the names the classes have here too. The renames are recorded for that comparison
    (``Parser._hidden_submodule_renames``), and so is the input file of each renamed output file, which the header of
    its module names (``Parser._renamed_module_inputs``); the modules regroup as ``_group_models_by_module`` groups
    them.
    """
    live_models = [model for _, models in state.module_models for model in models]
    module_split_mode, target_python_version = state.module_split_mode, parser.target_python_version
    modules = {id(model): _module_key(model, module_split_mode, target_python_version) for model in live_models}
    paths = {id(model): tuple(model.module_path) for model in live_models}
    class_models = without_stand_ins(parser, live_models)
    final_classes = dict(parser._import_cycle_seeds.package_classes)
    applied: list[tuple[ModulePath, str]] = []
    inputs: dict[Path, Path] = {}
    renamed: list[DataModel] = []
    for depth in range(max(map(len, paths.values()), default=0)):
        for package in sorted({path[:depth] for path in paths.values() if len(path) > depth}):
            below = [
                model for model in live_models if len(path := paths[id(model)]) > depth and path[:depth] == package
            ]
            renames = _hidden_submodule_renames(
                {model.class_name for model in class_models if modules[id(model)] == package},
                final_classes.get(package),
                {paths[id(model)][depth] for model in below},
            )
            applied.extend((package, hidden) for hidden in renames)
            for model in below:
                if (segment := renames.get(paths[id(model)][depth])) is None:
                    continue
                _rename_module_segment(parser, model, depth, segment, inputs)
                paths[id(model)], modules[id(model)] = (
                    (*key[:depth], segment, *key[depth + 1 :]) for key in (paths[id(model)], modules[id(model)])
                )
                renamed.append(model)
    parser._hidden_submodule_renames, parser._renamed_module_inputs = tuple(applied), inputs
    if not renamed:
        return
    parser.model_resolver.refresh_reference_names()
    generation_index = parser.generation_store.index
    for stale in {
        *renamed,
        *(
            owner
            for model in renamed
            for fact in generation_index.data_type_facts_for_reference(model.reference)
            if (owner := generation_index.owner_model_for_data_type(fact.data_type)) is not None
        ),
    }:
        forget_model_memos(stale, MemoTable.DEDUP_KEYS)
    _regroup_live_models(parser, state, live_models)


def apply_reuse_model_tree_scope(parser: StructureHost, state: _StructureState) -> None:
    """Move the duplicates of tree-scope reuse into a shared module first in the module list."""
    if not (shared_module_entry := reuse_model_tree_scope(parser, state.module_models, state.module_split_mode)):
        return
    state.module_models.insert(0, shared_module_entry)
    if state.module_split_mode == ModuleSplitMode.Single:
        _index_module_models(state)


def resolve_module_circular_imports(parser: StructureHost, state: _StructureState) -> None:
    """Break the import cycles between modules."""
    module_models, internal_modules, forwarder_map = resolve_circular_imports(
        parser, state.module_models, state.all_exports_scope
    )
    if not internal_modules:
        return
    state.module_models, state.internal_modules, state.forwarder_map = module_models, internal_modules, forwarder_map
    state.model_path_to_module_name.forget(
        model for module, models in module_models if module in internal_modules for model in models
    )


def build_structure(parser: StructureHost, run: StructuredRun[Any]) -> None:
    """Group the models into output modules through ``_build_module_structure``."""
    (
        run.module_models,
        run.internal_modules,
        run.forwarder_map,
        run.model_to_module_models,
        run.model_path_to_module_name,
        run.model_identities,
    ) = parser._build_module_structure(
        run.sorted_data_models, run.args.module_split_mode, run.args.all_exports_scope, run.model_identities
    )


def configure_code_formatter(
    parser: StructureHost, run: StructuredRun[ConfigT], *, default_build_code_formatter: Callable[..., CodeFormatter]
) -> None:
    """Build the code formatter of the run, unless the builtin defaults need none.

    ``default_build_code_formatter`` is ``Parser._build_code_formatter``, which a subclass of the parser may override.
    """
    match parser.formatters:
        case [] if (
            not parser.custom_formatter
            and "_build_code_formatter" not in parser.__dict__
            and type(parser)._build_code_formatter is default_build_code_formatter
        ):
            pass
        case _:
            run.config = run.config._replace(
                code_formatter=parser._build_code_formatter(
                    run.args.settings_path,
                    is_multi_module_output=parser.defer_formatting or len(run.module_models) > 1,
                ),
            )


def detect_standard_generation_templates(parser: StructureHost, run: StructuredRun[ConfigT]) -> None:
    """Decide whether the run renders with the standard templates and the builtin formatter only."""
    parser._uses_standard_generation_templates = bool(
        (code_formatter := run.config.code_formatter)
        and code_formatter.use_builtin_formatter
        and parser._configured_generation_types_are_builtin
        and not (parser_config := parser.config).custom_template_dir
        and not any((
            parser_config.additional_imports,
            parser_config.class_decorators,
            parser_config.base_class,
            parser_config.base_class_map,
            parser_config.extra_template_data,
            parser_config.validators,
            parser_config.generate_schema_validators,
            parser_config.alias_generator,
            parser_config.custom_class_name_generator,
            parser_config.dump_resolve_reference_action is not None
            and not get_resolve_reference_action_capabilities(
                parser_config.dump_resolve_reference_action
            ).generated_formatter_safe,
            parser_config.type_mappings,
            parser_config.type_overrides,
            parser_config.import_overrides,
        ))
    )
