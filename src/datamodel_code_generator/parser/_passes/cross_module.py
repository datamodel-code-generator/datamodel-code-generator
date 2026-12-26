"""The cross-module passes (L6a): what the processed modules settle once every module is processed.

Each pass is a function of the parser and the run, called from the pipeline tables of ``parser/_passes/_tables.py``;
the parser comes in through ``CrossModuleHost``, which ``Parser`` satisfies structurally.
"""

from __future__ import annotations

from operator import itemgetter
from typing import TYPE_CHECKING, Any, Final, Literal, cast

from typing_extensions import Protocol, runtime_checkable

from datamodel_code_generator._graph import reach
from datamodel_code_generator._model_keys import keyed_or_path, model_key_of
from datamodel_code_generator._module_paths import dotted_name
from datamodel_code_generator.imports import Import, _import_bindings
from datamodel_code_generator.model._decisions.tag_value import enum_tag_as_values
from datamodel_code_generator.model.base import (
    GENERIC_BASE_CLASS_NAME,
    GENERIC_BASE_CLASS_PATH,
    BaseClassDataType,
    BaseLayoutView,
    DataModel,
    _distinct_base_classes,
    _find_base_classes,
    _is_instance_field,
    _same_model,
    _walk_bases_first,
    linearize_data_models,
)
from datamodel_code_generator.model.enum import Enum
from datamodel_code_generator.model.type_alias import _alias_links
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._init_exports import collect_exports_for_init
from datamodel_code_generator.parser._passes._import_binding import (
    ModuleImportTarget,
    ReimportHost,
    generic_base_class_import,
    import_references,
    names_bound,
    register_reference_import,
    reimport_module_references,
)
from datamodel_code_generator.parser._passes._import_edges import generic_base_class_module, inherits_one_of
from datamodel_code_generator.parser._passes._shared import (
    ConstructorInfoHost,
    GenerationStoreHost,
    ModuleScopeView,
    _context_models,
    _get_model_module_name,
    _named_data_types,
    _stand_ins_of,
    enum_member_literal_values,
    keyed_module_members,
    module_member_keys,
    module_members,
)
from datamodel_code_generator.parser._passes._warnings import warn_as_parser_base
from datamodel_code_generator.parser._passes.imports import FinishHost, _msgspec_enum_kinds, _msgspec_field_refusals
from datamodel_code_generator.parser._passes.plans import (
    FlattenHost,
    flatten_base_layouts,
)
from datamodel_code_generator.parser._tag_plan import TagPlanHost, iter_struct_tag_decisions
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.reference import Reference

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet
    from pathlib import Path

    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator.imports import Imports
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._graph_ids import KeyedModels
    from datamodel_code_generator.parser._imports_plan import ImportPass
    from datamodel_code_generator.parser._passes._import_edges import ImportCycleSeeds
    from datamodel_code_generator.parser._passes._shared import RootModelForm
    from datamodel_code_generator.parser._passes._state import (
        ModuleContextView,
        ModulePath,
        _ConstNarrowing,
        _ParseArgs,
    )
    from datamodel_code_generator.parser.generation import ModelRename
    from datamodel_code_generator.types import DataType


class CrossModuleHost(ReimportHost, GenerationStoreHost, Protocol):
    """The options, run state and hooks of the parser that the cross-module passes read and write."""

    _generic_base_model: DataModel | None

    @property
    def _import_cycle_seeds(self) -> ImportCycleSeeds:
        """What an earlier attempt of the run found to fail as the output is imported."""

    @property
    def _enum_admits_other_values(self) -> list[tuple[DataModelFieldBase, _ConstNarrowing]]:
        """The values typed by an enum whose const admits only one of its values, with that const."""

    @property
    def _removed_reuse_users(self) -> dict[int, tuple[DataType, list[str]]]:
        """The data types whose duplicate reuse removed, by id, with the paths they named."""

    @property
    def custom_template_dir(self) -> Path | None:
        """The directory of custom templates, if configured."""

    @property
    def data_model_type(self) -> type[DataModel]:
        """The model type of the output."""

    @property
    def generic_base_class_config(self) -> dict[str, Any]:
        """The configuration of the generated base class."""

    @property
    def keyword_only(self) -> bool:
        """Whether the models take keyword-only arguments."""

    @property
    def keep_bases_beside_generic_base_class(self) -> bool:
        """Whether a model keeps the classes it is configured to inherit beside the generated base class."""

    def _root_model_form(self, model: DataModel) -> RootModelForm | None:
        """Return how a model is a root model, in the configured representation or as a root model class, if it is."""

    def _new_model(self, factory: Callable[..., DataModel | None], /, **kwargs: Any) -> DataModel | None:
        """Build a model with ``factory``, a model class or a model factory, for the run's target Python."""

    def _join_base_rules(self, modules: Sequence[Sequence[DataModel]]) -> None:
        """Make each class of ``modules`` check the schema validator rules its bases check."""


class FlattenAcrossModulesHost(CrossModuleHost, FlattenHost, Protocol):
    """What making a model of any module declare the fields of its bases reads and writes of the parser."""


class FinalLayoutsHost(FlattenAcrossModulesHost, ConstructorInfoHost, Protocol):
    """What flattening the structs whose bases still conflict at L6 reads and writes of the parser."""


class TaggedBasesHost(FlattenAcrossModulesHost, TagPlanHost, Protocol):
    """What tagging the structs below tagged bases reads and writes of the parser."""


class CrossModuleRun(ModuleScopeView, Protocol):
    """What the cross-module passes read and write of the run."""

    @property
    def contexts(self) -> Sequence[ModuleContextView]:
        """The processed modules, in module order."""

    @property
    def args(self) -> _ParseArgs:
        """The arguments of the parse."""


_GENERIC_BASE_CLASS: Final = ImportProducer("generic-base-class")
_CLASH_SUFFIX: Final = "Model"
"""What the generic base class adds to its name where a base kept beside it binds that name (``TagModel`` of a ``Tag``
class an import binds is the same rule)."""


def _flattener(
    parser: FlattenAcrossModulesHost, run: CrossModuleRun, producer: ImportPass
) -> Callable[[DataModel], None]:
    """Return what makes a model of the run declare the fields of its generated bases and drop them.

    The modules have bound the names of the models their fields name by then, so the model names the models of each
    copied field from its own module, importing those of others under names that no field of its module takes, as
    the module's own imports are.
    """
    contexts = {id(model): ctx for ctx in run.contexts for model in ctx.models}

    def flatten(model: DataModel) -> None:
        own_fields = {id(field) for field in model.fields}
        flatten_base_layouts(parser, model)
        copied = [field for field in model.fields if id(field) not in own_fields]
        ctx = contexts[id(model)]
        ctx.scoped_model_resolver.exclude_names.update(field.name for field in copied if field.name is not None)
        import_references(
            parser,
            ModuleImportTarget.of(parser.imports, ctx, run),
            model,
            (data_type for field in copied for data_type in field.data_type.all_data_types),
            members=module_member_keys(parser, ctx.models, row="members"),
            producer=ImportProducer(producer, model),
        )

    return flatten


def tag_fields_of_tagged_bases(parser: TaggedBasesHost, run: CrossModuleRun) -> None:
    """Write what becomes of the msgspec structs below tagged bases (``iter_struct_tag_decisions``), and record it.

    A struct that declares the fields of its bases instead names the models of its copied fields as ``_flattener``
    names them.
    """
    flatten = _flattener(parser, run, "tag-fields-of-tagged-bases")
    builder = parser._graph_builder
    decisions = parser._tag_plan.struct_tags
    for decision in iter_struct_tag_decisions(_context_models(run.contexts)):
        model = decision.model
        match decision.kind:
            case "tagged-base":
                for field in [
                    field
                    for field, tag_field, tag in decision.tags
                    if model.apply_discriminator_tag(field, tag_field, tag.value)
                ]:
                    builder.set_field_extra(field, "is_classvar", value=True)
            case "flattened":
                flatten(model)
            case _:
                for field in decision.untagged:
                    builder.drop_field_extra(field, "is_classvar")
                    if not (field.data_type.literals or field.data_type.enum_member_literals):
                        builder.replace_field_type(field, field.data_type.__class__(literals=[field.extras["const"]]))
                model.opt_out_of_inherited_tag()
        decisions.append(decision)


def flatten_narrowed_inherited_fields(parser: FlattenAcrossModulesHost, run: CrossModuleRun) -> None:
    """Make each model whose field narrows an inherited one, which its subclass cannot write, drop its bases.

    The output holds an inherited field to the annotation of its bases (``DataModel._KEEPS_INHERITED_FIELD_TYPES``),
    so such a model declares the fields of its generated bases itself (``_flattener``), bases first: a model that
    inherits from one that narrows a field compares its fields with what that base declares then. A model whose form
    writes no base, a functional TypedDict, declares them too (``DataModel._declares_inherited_fields``).
    """
    flatten = _flattener(parser, run, "flatten-narrowed-inherited-fields")
    written = {id(model) for ctx in run.contexts for model in ctx.models}
    for model in _walk_bases_first(
        [model for ctx in run.contexts for model in ctx.models],
        bases_of=lambda model: [base for base in _find_base_classes(model) if id(base) in written],
    ):
        if model._declares_inherited_fields():
            flatten(model)


def flatten_conflicting_final_layouts(parser: FinalLayoutsHost, run: CrossModuleRun) -> None:
    """Name each base of a model once, and make each whose generated bases the output cannot combine drop its bases.

    A model lists a base twice where an allOf holds a union and a class of the union, or where reuse or an import gives
    two of its bases one class. Root models have left the bases by then, and reuse, which compares them, has run, so
    naming a base once moves nothing else.

    The layout flattening of L4 sees the layouts as the processing of each module may leave them and predicts what
    reuse merges, which it cannot know before it runs. A model it left whole, on the prediction that a base duplicates
    another, that the processing then left conflicting would fail the final check of the output; here the layouts
    are final, so it declares the fields of its generated bases itself (``_flattener``), the models with fewer
    ancestors first. Only a msgspec Struct decides to. A base that the output imports in place of a generated model,
    which a model-level type override or ``x-python-import`` replaced once a module was processed
    (``modules.apply_base_class_type_overrides``, ``modules.apply_base_stand_in_imports``) and which keeps that model as
    its stand-in, is a class whose layout the generator does not read, as a configured base class is: a conflict counts
    only where it is certain whatever such a class holds (``Struct._find_layout_conflict``), and a model it leaves
    conflicting is left as it is, which the final check of the output refuses where the stand-ins hold no slot.
    """
    stand_ins = _stand_ins_of(parser, "stand-ins")

    def holds_stand_in(model: DataModel) -> bool:
        return any(id(base) in stand_ins for base in model.base_classes)

    flatten = _flattener(parser, run, "flatten-conflicting-final-layouts")
    view = BaseLayoutView(_is_instance_field, _same_model, holds_stand_in)
    joins = [model for ctx in run.contexts for model in ctx.models if len(model.base_classes) > 1]
    for model in joins:
        if len(bases := _distinct_base_classes(model)) < len(model.base_classes):
            parser.generation_store.builder().set_base_classes(model, bases)
    for model in sorted(joins, key=lambda model: len(linearize_data_models([model]))):
        model.flatten_conflicting_base_layouts(view, flatten)


def write_enum_member_tags_as_values(parser: CrossModuleHost, run: CrossModuleRun) -> None:
    """Write the values of the enum members that tag a variant, where the output's ``Literal`` holds no enum member.

    Every union is processed by then, so a tag that a later union wrote over keeps what it wrote. The tags read a member
    literal as no literal until the structs are tagged, so this runs after that. A tag takes the values when its
    ``Literal`` holds each one (``enum_tag_as_values``), else it keeps its members.
    """
    for model in _context_models(run.contexts):
        for field in model.fields:
            data_type = field.data_type
            if data_type.alias or (written := enum_member_literal_values(data_type)) is None:
                continue
            values = written[1]
            if enum_tag_as_values(values, bool_literals=parser.data_model_type.SUPPORTS_BOOLEAN_LITERAL):
                parser._graph_builder.replace_field_type(
                    field, data_type.__class__(literals=values, is_optional=data_type.is_optional)
                )


def warn_enums_admitting_other_values(parser: CrossModuleHost) -> None:
    """Warn once per schema location that a value typed by its enum accepts the values its const excludes.

    Runs once msgspec tags are final, as a field that becomes its struct's tag is no value and admits only its tag.
    """
    values = (narrowing for field, narrowing in parser._enum_admits_other_values if not field.is_class_var)
    for narrowing in {narrowing.location: narrowing for narrowing in values}.values():
        warn_as_parser_base(
            f"The schema at {narrowing.location} admits only its const {stable_repr(narrowing.const)} of its enum "
            "values, but its values are typed as its enum class, which accepts the other values too.",
            UserWarning,
            stacklevel=2,
        )


def _stale_renamed_import(imports: Imports, data_type: DataType, renamed_types: Sequence[ModelRename]) -> Import | None:
    return next(
        (
            import_
            for renamed_type in renamed_types
            if (import_ := imports.reference_paths.get(renamed_type.import_path)) is not None
            and (
                import_.import_ == renamed_type.class_name
                or data_type.alias is None
                or data_type.alias.endswith(f".{renamed_type.class_name}")
            )
        ),
        None,
    )


def import_removed_reuse_canonicals(parser: CrossModuleHost, run: CrossModuleRun) -> None:
    if not (users := parser._removed_reuse_users):
        return
    for ctx in run.contexts:
        if not (
            stale_imports := {
                path: import_
                for _, paths in users.values()
                for path in paths
                if (import_ := ctx.imports.reference_paths.get(path))
            }
        ):
            continue
        members = module_member_keys(parser, ctx.models, row="members")
        module = ModuleImportTarget.of(parser.imports, ctx, run)
        for model in ctx.models:
            for data_type in _named_data_types(model):
                user, paths = users.get(id(data_type), (None, ()))
                if user is not data_type or not (
                    stale_import := next(filter(None, map(stale_imports.get, paths)), None)
                ):
                    continue
                reimport_module_references(
                    parser,
                    module,
                    ctx.models,
                    [(model, data_type, stale_import)],
                    row="import-removed-reuse-canonicals",
                    members=members,
                )


def leaves_stale_import(rename: ModelRename) -> bool:
    """Return whether a module processed before a rename may still import the old name of the model.

    These are every ``field-type`` rename and each ``collapsed-root`` rename that changed the class name.
    """
    return rename.scheme == "field-type" or (
        rename.scheme == "collapsed-root" and rename.new_class_name != rename.class_name
    )


def _stale_import_renames(
    renames: Iterable[ModelRename],
) -> tuple[dict[ModelKey, list[ModelRename]], dict[str, list[ModelRename]]]:
    """Return the renames that leave a stale import (``leaves_stale_import``), by key and by path.

    They are kept under the keys the model had when it was renamed and under its path then: row
    ``legacy-keyless-reference-by-path`` reads the path for a reference that no model was built with.
    """
    by_key: dict[ModelKey, list[ModelRename]] = {}
    by_path: dict[str, list[ModelRename]] = {}
    for rename in renames:
        if leaves_stale_import(rename):
            for key in rename.keys:
                by_key.setdefault(key, []).append(rename)
            by_path.setdefault(rename.path, []).append(rename)
    return by_key, by_path


def _binds_name(parser: CrossModuleHost, run: CrossModuleRun, ctx: ModuleContextView, name: str) -> bool:
    """Return whether the module binds ``name``, itself or as the package that exports a class of a submodule.

    The export of a class can still get a prefix (``resolve_export_collisions``), so a name that ends with it counts.
    """
    scope, prefixes = run.args.all_exports_scope, run.args.all_exports_collision_strategy is not None
    exports = () if scope is None else collect_exports_for_init(ctx.module, run.contexts, scope)
    return name in names_bound(ctx, parser.imports) or any(
        name == export or (prefixes and name.endswith(export)) for export, *_ in exports
    )


def _rename_replaced_duplicates(parser: CrossModuleHost, run: CrossModuleRun) -> None:
    """Rename a duplicate, which users in other modules still name, as the reuse subclass that replaced it was renamed.

    It keeps a name that its module binds again: those users work with what the name stands for now.
    """
    renames, _ = _stale_import_renames(parser.generation_store.renames)
    for ctx in run.contexts if renames else ():
        for model in ctx.models:
            replaced = model.reused_reference and model.reused_reference.source
            if (
                isinstance(replaced, DataModel)
                and (name := replaced.class_name)
                in {rename.class_name for rename in renames.get(model_key_of(model.reference), ())}
                and not _binds_name(parser, run, ctx, name)
            ):
                parser.generation_store.builder().rename_model(
                    replaced, class_name=model.class_name, scheme="field-type"
                )


def import_renamed_types(parser: CrossModuleHost, run: CrossModuleRun) -> None:
    """Import a type by its new name where a module processed before the type's module imported the old one.

    A field of the type's module can hide the type, which then gets a new name after modules that come first
    built their imports of it, and the ``parent`` strategy of root-model collapse gives an inner model the name
    and path of the root model it replaces. Every name the type had is recorded, as a module processed between two
    renames imported the name in between. The stale import is the one added under the type's path at that name.
    A duplicate whose reuse subclass was renamed takes its new name first (``_rename_replaced_duplicates``).
    It releases the name it binds for the new one, found by name, as neither the import of a package ``__init__``
    nor a ``from .`` path leads back to the path it was added under.
    """
    _rename_replaced_duplicates(parser, run)
    by_key, by_path = _stale_import_renames(parser.generation_store.renames)
    if not by_path:
        return
    for ctx in run.contexts:
        members = module_members(parser, ctx.models, row="members")
        keyed_members = keyed_module_members(members)
        stale_users = [
            (model, data_type, import_)
            for model in members
            for data_type in _named_data_types(model)
            if (reference := data_type.reference) is not None
            and (renamed_types := keyed_or_path(reference, by_key, by_path)) is not None
            and keyed_members.key_of(reference) not in keyed_members.models
            and (import_ := _stale_renamed_import(ctx.imports, data_type, renamed_types)) is not None
        ]
        reimport_module_references(
            parser, ModuleImportTarget.of(parser.imports, ctx, run), ctx.models, stale_users, row="import-renamed-types"
        )


def _module_qualified_name(reference: Reference, model_path_to_module_name: Mapping[str, str]) -> str:
    module_name = _get_model_module_name(cast("DataModel", reference.source), model_path_to_module_name)
    return dotted_name(module_name, reference.short_name)


def import_enum_member_literal_classes(parser: CrossModuleHost, run: CrossModuleRun) -> None:
    """Name the enum class of each enum member literal as its module writes it, importing it from another module.

    A literal of the enum's own module takes the enum's final name, which a type renamed for a field it hid
    changes after the literal is made.
    """
    for ctx in run.contexts:
        target: tuple[KeyedModels, ModuleImportTarget] | None = None
        for model in ctx.models:
            for data_type in model.all_data_types:
                if (reference := data_type._enum_member_literal_reference) is None or data_type.alias:
                    continue
                if target is None:
                    target = (
                        module_member_keys(parser, ctx.models, row="members"),
                        ModuleImportTarget.of(parser.imports, ctx, run),
                    )
                members, module = target
                enum_class = (
                    reference.short_name
                    if members.key_of(reference) in members.models
                    else register_reference_import(
                        reference,
                        _get_model_module_name(model, run.model_path_to_module_name),
                        _module_qualified_name(reference, run.model_path_to_module_name),
                        module,
                        producer=ImportProducer("import-enum-member-literal-classes", model),
                        import_ledger=parser._import_ledger,
                    )
                    or reference.short_name
                )
                parser._graph_builder.name_enum_member_literal_class(data_type, enum_class)


@runtime_checkable
class CrashingUnionHost(Protocol):
    """The field whose union members ``drop_crashing_constraints`` writes without constraints."""

    def _without_crashing_constraints(self, kept: set[tuple[int, bool]]) -> Callable[[], DataType | None]:
        """Return what gives the type to write in place of the field's, or None to leave the field."""


class CrashingConstraintsHost(CrossModuleHost, FinishHost, Protocol):
    """What ``drop_crashing_constraints`` reads and writes of the parser."""


def drop_crashing_constraints(parser: CrashingConstraintsHost, run: CrossModuleRun) -> None:
    """Write the union members that crash msgspec beside a fixed tuple without the constraints it crashes on.

    Every union is read before one is written, the users before the aliases they name, which hold fewer types: an alias
    that a union which does not crash names stays (``kept``). So does each type that holds one msgspec refuses (floats
    that clash with ints only lose values) or an alias that names itself. A write drops one use of an alias at a time.
    """
    fields = [(ctx, model, field) for ctx in run.contexts for model in ctx.models for field in model.fields]
    if not any(data_type.is_tuple for *_, field in fields for data_type in field.data_type.all_data_types):
        return
    refused: set[int] = set()
    sites = []
    for ctx, model, field in fields:
        held = reach([field.data_type], lambda node: [*node.data_types, *(v for *_, v in _alias_links(node))], key=id)
        structs, enums, kinds = _msgspec_field_refusals(parser, [*field.data_type.all_data_types])
        named = [data_type.reference.source for data_type in held if data_type.reference]
        mixed = any(isinstance(m, Enum) and _msgspec_enum_kinds(m) not in ({"str"}, {"int"}) for m in named)
        names_itself = any(value is field.data_type for node in held for *_, value in _alias_links(node))
        if mixed or names_itself or structs[0] or enums or kinds.keys() - {"number", "int"}:
            refused.add(id(field.data_type))
        if any(data_type.is_tuple for data_type in held) and isinstance(field, CrashingUnionHost):
            sites.append((len(held), held, ctx, model, field, field._without_crashing_constraints))
    kept: set[tuple[int, bool]] = set()
    writes = []
    for _, held, ctx, model, field, read in sorted(sites, key=itemgetter(0), reverse=True):
        writes.append((held, ctx, model, field, read, read(kept)))
    for held, ctx, model, field, read, write in reversed(writes):
        written = write() if refused.isdisjoint(map(id, held)) else None
        while written is not None:
            parser._graph_builder.replace_field_type(field, written)
            members = module_member_keys(parser, ctx.models, row="members")
            target = ModuleImportTarget.of(parser.imports, ctx, run)
            by = ImportProducer("drop-crashing-constraints", model)
            import_references(parser, target, model, written.all_data_types, members=members, producer=by)
            written = read(kept)()


def _bases_beside_generic(
    parser: CrossModuleHost, model: DataModel, default_import: Import | None
) -> list[BaseClassDataType]:
    """Return the bases of ``model`` that stay beside the generic base class, which stands in for the default base.

    Row ``legacy-generic-base-drops-configured-bases``: the model keeps its bases only where one is a generated model,
    so a base that is a class (one ``--base-class-map``, ``customBasePath`` or ``--base-class`` names, or a stand-in
    that ``--external-ref-mapping`` or ``x-python-import`` imports) is dropped and its import stays unused. Under
    ``--keep-bases-beside-generic-base-class`` every base but the default one of the output model type stays.
    """
    bases = model.base_classes
    row: Literal["configured-bases", "legacy-generic-base-drops-configured-bases"] = (
        "configured-bases"
        if parser.keep_bases_beside_generic_base_class
        else "legacy-generic-base-drops-configured-bases"
    )
    if row == "legacy-generic-base-drops-configured-bases":
        return bases if any(base.reference for base in bases) else []
    return [base for base in bases if base.reference or base.import_ != default_import]


def _bases_with_generic(
    model: DataModel, generic: BaseClassDataType, kept: Sequence[BaseClassDataType]
) -> list[BaseClassDataType]:
    """Return the bases of ``model`` that keeps ``kept`` beside the generic base class, in the order it lists them.

    The generic base class stands where its options win over those of classes that are no generated model, as a class
    body's configuration wins over its bases without a generic base class: last where the last base wins (Pydantic
    merges the ``model_config`` of the bases in order), first where the first base gives an option the bases set
    differently (``FIRST_BASE_CONFIGURES``, msgspec). A generated base keeps the released order, the generic base
    class first; no test reaches it, as a model whose base is a target model is skipped before this point.
    """
    if any(base.reference for base in kept):  # pragma: no cover - not proven unreachable
        return [generic, *kept]
    return [generic, *kept] if model.FIRST_BASE_CONFIGURES else [*kept, generic]


def _bound_names(
    run: CrossModuleRun,
    generic: DataModel,
    kept: list[BaseClassDataType],
    default_import: Import | None,
) -> set[str]:
    """Return the names the generic base class ``generic`` may not take: those that other classes and imports bind.

    They are the classes of the run, the imports of its modules (the default import of the output model type aside,
    which the generic base class replaces) and the bases ``kept`` beside it. The imports every module shares
    (``--additional-imports``) are not: the generic base class takes the name over them, as a generated class does
    over one no type of its module writes (``change_imported_model_name``). Class names and module imports become final
    only at render, but no later pass binds a name of the generic base class: a class named like the default base is
    renamed at parse, and the imports added later bind names of the output type's library (``Field``, ``ConfigDict``).
    """
    default = (default_import.from_, default_import.import_) if default_import is not None else None
    return (
        {model.class_name for ctx in run.contexts for model in ctx.models if model is not generic}
        | {binding for ctx in run.contexts for key, binding in _import_bindings(ctx.imports) if key != default}
        | {import_.binding_name for base in kept if (import_ := base.import_) is not None and not base.reference}
    )


def _unbound_generic_name(name: str, bound_names: AbstractSet[str]) -> str:
    """Return ``name``, with ``_CLASH_SUFFIX`` added while another class or import of the output binds it."""
    while name in bound_names:
        name += _CLASH_SUFFIX
    return name


def _warn_config_left_without_generic_base_class(parser: CrossModuleHost) -> None:
    if not (left := parser.data_model_type.config_left_without_generic_base_class(parser.generic_base_class_config)):
        return
    items = ", ".join(f"{name}={value}" for name, value in left.items())
    warn_as_parser_base(
        "--use-generic-base-class writes no base class for this output model type, so its model configuration "
        f"ConfigDict({items}) is left out of every class. "
        "Run without --use-generic-base-class to write it on each class.",
        UserWarning,
        stacklevel=2,
    )


def apply_generic_base_class(parser: CrossModuleHost, run: CrossModuleRun) -> None:
    """Add the configured generic base class to the first root module and make top-level target models inherit it.

    An earlier attempt of the run that found an import of the class to fail as the output is imported seeds the
    module it goes to (``ImportCycleSeeds.base_class_module``).
    """
    all_target_models: set[DataModel] = set()
    modules_with_targets: list[tuple[tuple[str, ...], list[DataModel], list[DataModel], Imports, bool]] = []
    module_keys: list[ModulePath] = []
    for ctx in run.contexts:
        if target_models := [
            m for m in ctx.models if m.SUPPORTS_GENERIC_BASE_CLASS and parser._root_model_form(m) is None
        ]:
            modules_with_targets.append((ctx.module, ctx.models, target_models, ctx.imports, ctx.is_init))
            module_keys.append(ctx.module_key)
            all_target_models.update(target_models)

    if not modules_with_targets:
        return

    first_root_module, first_root_models, first_root_target_models, _, _ = modules_with_targets[
        generic_base_class_module(
            [entry[2] for entry in modules_with_targets],
            module_keys,
            parser._import_cycle_seeds.base_class_module,
        )
    ]

    base_class_ref = Reference(path=GENERIC_BASE_CLASS_PATH, name=GENERIC_BASE_CLASS_NAME)

    base_class_model = parser._new_model(
        parser.data_model_type.create_base_class_model,
        config=parser.generic_base_class_config,
        reference=base_class_ref,
        custom_template_dir=parser.custom_template_dir,
        keyword_only=parser.keyword_only,
        treat_dot_as_module=parser.treat_dot_as_module,
    )

    if base_class_model is None:
        _warn_config_left_without_generic_base_class(parser)
        return

    original_base_class = parser.data_model_type.BASE_CLASS
    original_import = Import.from_full_path(original_base_class) if original_base_class else None
    base_class_model.file_path = first_root_target_models[0].file_path
    parser._generic_base_model = base_class_model
    builder = parser._graph_builder
    builder.set_module_models(first_root_models, [base_class_model, *first_root_models])
    builder.register_model(base_class_model)
    if parser.keep_bases_beside_generic_base_class:
        kept = [base for model in all_target_models for base in _bases_beside_generic(parser, model, original_import)]
        bound_names = _bound_names(run, base_class_model, kept, original_import)
        if (name := _unbound_generic_name(base_class_ref.name, bound_names)) != base_class_ref.name:
            builder.rename_model(base_class_model, reference_name=name, scheme="imported-name")

    base_class_dt = BaseClassDataType(type=base_class_ref.name, reference=base_class_ref)

    for module, _, target_models, imports, init in modules_with_targets:
        for model in target_models:
            if original_import:  # pragma: no branch
                additional_imports = model._additional_imports
                model._additional_imports = [i for i in additional_imports if i != original_import]
            if inherits_one_of(model, all_target_models):
                continue
            builder.set_base_classes(
                model, _bases_with_generic(model, base_class_dt, _bases_beside_generic(parser, model, original_import))
            )
        if module != first_root_module and original_import:
            parser._import_ledger.remove(imports, original_import, _GENERIC_BASE_CLASS)
            parser._import_ledger.append(
                imports,
                generic_base_class_import(module, first_root_module, base_class_ref.name, init=init),
                _GENERIC_BASE_CLASS,
            )


def join_base_rules(parser: CrossModuleHost, run: CrossModuleRun) -> None:
    """Make each class check the schema validator rules its bases check, now that the bases are final."""
    parser._join_base_rules([ctx.models for ctx in run.contexts])
