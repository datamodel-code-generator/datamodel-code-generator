"""The import and finish passes (L6, ``IMPORTS``) and the rendering of the modules (L7).

The import passes run over every module once the render preparation is over (B2), on the state of
``_finalize_modules`` (``_FinalizeState``); the finish passes then record what the generation reports and warn once per
generation; ``render`` plans the imports of each module and renders the modules through the parser's rendering hooks.
Each is a function of the parser and its state, called from the pipeline tables of ``parser/_passes/_tables.py``; the
parser comes in through ``ImportsHost``, ``FinishHost`` and ``RenderHost``, which ``Parser`` satisfies structurally.
"""

from __future__ import annotations

import dataclasses
import operator
from collections import defaultdict
from functools import cache, partial
from itertools import chain, repeat
from keyword import iskeyword
from math import inf
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, TypeAlias, TypeVar, cast

from typing_extensions import Protocol

from datamodel_code_generator._constraint_applicability import MSGSPEC_OUTPUT, WIDENED_VALUES_KEY, int_beyond_values
from datamodel_code_generator._container_kinds import ARRAYS, MAPPINGS, SLOT_CLASSES
from datamodel_code_generator._format_types import NEWEST_TARGET
from datamodel_code_generator._message_text import counted, english_list, for_count, listed_with_more
from datamodel_code_generator._model_keys import model_key_of
from datamodel_code_generator._module_paths import (
    dotted_module,
    dotted_name,
    expanded_path,
    is_package_init,
    is_within,
    is_within_name,
    module_parts,
    normalized_path,
    written_module_name,
    written_path,
)
from datamodel_code_generator._python_syntax import holds_lone_surrogate
from datamodel_code_generator._python_target_names import is_builtin_type_name, target_builtin_names
from datamodel_code_generator._reference_graph import EdgeKind, GraphSnapshot, walk_graph
from datamodel_code_generator._requirements import pydantic_floor, python_target_meets
from datamodel_code_generator._shared_types import DefaultValueTypeWarning, Error
from datamodel_code_generator._target_unicode import is_importable_part
from datamodel_code_generator._url_redaction import named_location, redact_reference
from datamodel_code_generator._user_keys import closest_type_override_key
from datamodel_code_generator.enums import DefaultValueType, ReuseScope
from datamodel_code_generator.imports import (
    IMPORT_ANNOTATED,
    IMPORT_ANNOTATIONS,
    IMPORT_LITERAL,
    IMPORT_TYPE_ALIAS_TYPE,
    IMPORT_UNION,
    Import,
    _aliased_name,
    _import_bindings,
    _import_key,
    _iter_import_bindings,
    _stored_import,
)
from datamodel_code_generator.model._decisions.assignment import requires_value
from datamodel_code_generator.model._decisions.enum_kind import enum_member_kinds, literal_value_kind
from datamodel_code_generator.model._decisions.msgspec_str_like import (
    STR,
    StrLikeCount,
    merged_str_like_union_message,
    msgspec_custom_class,
    msgspec_refuses_str_like,
    msgspec_str_like_count,
    msgspec_str_like_leaf,
)
from datamodel_code_generator.model._decisions.tag_value import struct_union_refusal
from datamodel_code_generator.model._field_imports import collect_field_imports
from datamodel_code_generator.model._render_plan import RENDER_READY
from datamodel_code_generator.model._rendered_names import FieldNameBindings, _bare_loads_of
from datamodel_code_generator.model.base import (
    BaseClassDataType,
    DataModel,
    _class_body_fields,
    _find_base_classes,
    _merged_bindings,
    _model_key_of_model,
    _read_by_msgspec,
)
from datamodel_code_generator.model.enum import Enum, Member, get_raw_enum_member_value
from datamodel_code_generator.model.imports import IMPORT_MSGSPEC_UNSETTYPE
from datamodel_code_generator.model.output import (
    _inherited_field_name_collisions,
    _model_field_name_collisions,
    _ModuleScope,
    _own_namespace_collisions,
    _OwnNamespace,
    _Visible,
)
from datamodel_code_generator.model.type_alias import TypeAliasBase
from datamodel_code_generator.parser._imports_plan import Added, Aliased, ImportProducer, Removed
from datamodel_code_generator.parser._passes._import_binding import (
    ModuleImportTarget,
    ReferenceExpressionHost,
    keep_off_shared_bindings,
    names_bound,
    reference_import_target,
    register_reference_import,
    shared_future_bindings,
    shared_import_bindings,
)
from datamodel_code_generator.parser._passes._import_edges import (
    GenericBaseClassPlacement,
    _written_package,
    _written_package_init,
    failing_import_reads,
    import_cycle_seeds,
    import_plan,
    init_load_edges,
    init_loads,
    module_import_edges,
    relative_import_targets,
    runs_into_import_cycle,
    written_import_blocks,
)
from datamodel_code_generator.parser._passes._name_allocation import scheme_resolver
from datamodel_code_generator.parser._passes._reference_users import alias_loops
from datamodel_code_generator.parser._passes._shared import (
    BaseStandInHost,
    DataModelTypeHost,
    GraphBuilderHost,
    ImportOptionsHost,
    OutputOptionsHost,
    RecursionFactsHost,
    ReplacedRootsHost,
    ReuseOptionsHost,
    RootModelHost,
    TypeOverrideHost,
    _context_models,
    _format_tags,
    _get_data_type_target_full_name,
    _get_model_module_name,
    _is_discriminator_wrapper,
    _iter_discriminator_data_types,
    _named_data_types,
    _parsed_rule_data_types,
    _string_or_identifier_pattern,
    class_override_import,
    definition_reads,
    get_special_path,
    site_display_name,
    tagged_structs,
    unimported_model_keys,
    union_root_members,
    union_structs,
    unique_items_plan,
    unused_model_lists,
)
from datamodel_code_generator.parser._passes._state import (
    _PYDANTIC_FLOORS,
    ConfigT,
    ContextT,
    ResultT,
    report_unmatched_type_override_keys,
)
from datamodel_code_generator.parser._passes._warnings import warn_as_parser_base
from datamodel_code_generator.parser._tag_plan import TagPlanHost
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.reference import field_origin_of, location_of, named_schema_location, type_origin_of
from datamodel_code_generator.types import (
    NONE,
    _copy_data_type,
    _is_plain_leaf,
    _is_plain_none,
    _known_type_path,
    _leaf_type_path,
    _qualified_type_path,
    _standard_type_path,
    _written_member,
    union_members,
    written_union_members,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Hashable, Iterable, Iterator, Mapping, Sequence
    from pathlib import Path
    from types import ModuleType

    from datamodel_code_generator._format_types import PythonVersion
    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator._python_type_annotation import PythonTypeExpr
    from datamodel_code_generator._requirements import PydanticConstruct
    from datamodel_code_generator._target_unicode import ModulePartRow
    from datamodel_code_generator._user_keys import ConstructionKeys, TypeOverrideLookups
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.enums import AllExportsScope
    from datamodel_code_generator.imports import Imports, _ImportKey
    from datamodel_code_generator.model._render_plan import RenderReady
    from datamodel_code_generator.model.base import ConstraintsBase, DataModelFieldBase
    from datamodel_code_generator.model.output import OutputModelContext
    from datamodel_code_generator.model_metadata import ModelMetadata
    from datamodel_code_generator.parser._imports_plan import ModuleImportLedger
    from datamodel_code_generator.parser._model_shapes import ReuseGroups
    from datamodel_code_generator.parser._passes._import_edges import ImportCycleSeeds, ImportPlan
    from datamodel_code_generator.parser._passes._shared import ModuleNamesView
    from datamodel_code_generator.parser._passes._state import (
        FinishRun,
        ForwarderMap,
        ModuleContextView,
        ModulePath,
        ParseConfigView,
        PydanticFloors,
        SortedDataModels,
        _FinalizeState,
    )
    from datamodel_code_generator.parser._tag_plan import UnionTagDecision
    from datamodel_code_generator.parser.generation import GenerationStore, GraphBuilder
    from datamodel_code_generator.reference import ModelResolver, ModelType, Reference, SchemaLocation
    from datamodel_code_generator.types import DataType


class ImportsHost(
    ReferenceExpressionHost,
    ReplacedRootsHost,
    GraphBuilderHost,
    DataModelTypeHost,
    ImportOptionsHost,
    TagPlanHost,
    Protocol[ContextT],
):
    """The options, run state and hooks of the parser that the import passes read and write."""

    @property
    def run_context(self) -> RunContextView:
        """The settings of the facade-managed run."""

    @property
    def field_name_model_type(self) -> ModelType:
        """The model type that field names are validated for."""

    @property
    def model_resolver(self) -> ModelResolver:
        """The resolver of model and field names."""

    def _collect_used_names_from_models(
        self,
        models: list[DataModel],
        model_imports: Mapping[DataModel, tuple[Import, ...]] | None = None,
    ) -> set[str]:
        """Return the names the models use, which keep their imports."""

    def _prepare_schema_runtime_validation_module_code(self, contexts: list[ContextT]) -> None:
        """Plan the schema validator helpers of each module before their imports are collected."""

    def _sync_schema_runtime_validation_module_imports(
        self,
        contexts: list[ContextT],
        model_imports: dict[DataModel, tuple[Import, ...]],
    ) -> None:
        """Merge the imports that planning the helpers added into the imports of each module."""

    def _writes_module_future_annotations(self, models: list[DataModel], config: Any) -> bool:
        """Return whether a module writes ``from __future__ import annotations`` of its own, beside shared imports."""


class RunContextView(Protocol):
    """What the passes read of the settings of a facade-managed run: ``parser/base.py:ParserRunContext``."""

    @property
    def header_may_bind_annotated(self) -> bool:
        """Whether the custom file header, which every module writes, may bind a name only the written types hold."""

    @property
    def preserve_circular_root_models(self) -> bool:
        """Whether collapse keeps every circular root model named (the retry after a collapse recursion)."""

    @property
    def records_model_names(self) -> bool:
        """Whether the run records the model names for ``--model-name-map`` (``ParserRunContext``)."""

    @property
    def untyped_nullable_maps(self) -> bool:
        """Whether the run parses the values of nullable maps untyped, as earlier releases did."""


class FinishHost(TypeOverrideHost, ReuseOptionsHost, RootModelHost, OutputOptionsHost, TagPlanHost, Protocol):
    """The options and run state of the parser that the finish passes read and write."""

    _decimal_default_warning_count: int
    _decimal_default_warning_examples: list[str] | None
    _dropped_constraint_fields: frozenset[tuple[ModulePath, str]]
    _object_rules: list[tuple[Reference, list[tuple[SchemaLocation | None, dict[str, int]]]]]
    _type_override_lookups: TypeOverrideLookups | None
    type_overrides: dict[str, str]
    final_name_keys_to_assign: tuple[tuple[str, tuple[str, ...]], ...]
    generated_class_names: tuple[tuple[str, str], ...]
    model_placement: dict[ModulePath, frozenset[str]]
    typed_map_values_may_move_models: bool

    @property
    def run_context(self) -> RunContextView:
        """The settings of the facade-managed run."""

    @property
    def typed_nullable_maps(self) -> bool:
        """Whether the parse typed the values of a nullable map."""

    @property
    def _construction_keys(self) -> ConstructionKeys:
        """The class names that the options read while models are built key (``_user_keys.py``)."""

    @property
    def _output_model_context(self) -> OutputModelContext:
        """The capabilities of the output model types."""

    @property
    def use_bounds_for_float_const(self) -> bool:
        """Whether a float const is fixed by equal bounds (``--use-bounds-for-float-const``)."""

    @property
    def generation_store(self) -> GenerationStore:
        """The generation store of the parse, which records the renames after L2."""

    @property
    def model_resolver(self) -> ModelResolver:
        """The resolver of model and field names, which records the final names when the run records its names."""

    @property
    def _literal_under_all_enum_reference_ids(self) -> set[ModelKey]:
        """The model keys of the enums that ``--enum-field-as-literal all`` writes as Literal values.

        A type whose Reference is a deep copy names its enum by the key of the original (#5824).
        """

    @property
    def _self_named_root_models(self) -> list[DataModel]:
        """The root models naming themselves that the deduplication of root models dropped, whose users name them."""

    @property
    def _folded_ref_chains(self) -> dict[str, tuple[tuple[str, str], ...]]:
        """The name and path of each definition parsed as its ``$ref`` alone that a model naming itself took in."""

    @property
    def _reuse_groups(self) -> ReuseGroups:
        """The plan of which model of a group of duplicates stays canonical."""

    @property
    def generate_schema_validators(self) -> bool:
        """Whether models get the schema validator rules the types cannot express."""

    @property
    def typed_nullable_map_reference_ids(self) -> set[ModelKey]:
        """The model keys of the nullable maps whose values the parse typed."""

    @property
    def use_msgspec_nullable_enum_alias(self) -> bool:
        """Whether msgspec enums that admit null are written as aliases of the enum and None."""

    @property
    def use_msgspec_tagged_unions(self) -> bool:
        """Whether msgspec unions are tagged by their discriminators."""

    @property
    def use_tuple_for_closed_arrays(self) -> bool:
        """Whether closed arrays are written as tuples."""

    @property
    def use_unique_items_as_set(self) -> bool:
        """Whether arrays of unique items are written as sets."""


class RenderHost(
    RecursionFactsHost,
    ReferenceExpressionHost,
    BaseStandInHost,
    ImportOptionsHost,
    Protocol[ConfigT, ContextT, ResultT],
):
    """The options, run state and rendering hooks of the parser that planning imports and rendering read and call."""

    model_metadata: ModelMetadata | None
    model_metadata_identities: tuple[str, ...]
    import_cycle_seeds_to_apply: ImportCycleSeeds | None
    fails_to_import: bool
    hidden_class_refusal: str | None
    _hidden_submodule_renames: tuple[tuple[ModulePath, str], ...]
    _written_imports: list[tuple[ModulePath, Imports]]

    @property
    def config(self) -> ParserConfig:
        """The parser configuration."""

    @property
    def _self_named_root_models(self) -> list[DataModel]:
        """The root models that name themselves, which deduplication dropped from every module."""

    @property
    def _import_cycle_seeds(self) -> ImportCycleSeeds:
        """What an earlier attempt of the run found to fail as the output is imported."""

    @property
    def custom_template_dir(self) -> Path | None:
        """The directory of the custom templates, if configured."""

    @property
    def data_model_type(self) -> type[DataModel]:
        """The model class the output writes."""

    @property
    def pydantic_v2_root_model_type(self) -> type[DataModel] | None:
        """The root model type whose class body evaluates its root type, if the output has one."""

    @property
    def _generic_base_model(self) -> DataModel | None:
        """The generated base class of every model, if the output has one."""

    @property
    def _result_modules_postprocessor(self) -> Callable[..., dict[tuple[str, ...], ResultT]]:
        """The function that lays out the results of the modules under ``--treat-dot-as-module``."""

    def _build_model_metadata(
        self, contexts: list[ContextT], model_identities: Mapping[DataModel, str]
    ) -> tuple[ModelMetadata, tuple[str, ...]]:
        """Return the metadata of the models the modules write, with the identity of each."""

    def _generate_empty_init_exports(
        self,
        results: dict[ModulePath, ResultT],
        contexts: list[ContextT],
        config: ConfigT,
        future_imports_str: str,
        shared_imports_str: str,
    ) -> None:
        """Write the exports of the package ``__init__.py`` files that no module writes."""

    def _generate_module_output(  # noqa: PLR0917
        self,
        ctx: ContextT,
        config: ConfigT,
        contexts: list[ContextT],
        forwarder_map: ForwarderMap,
        require_update: Collection[ModelKey],
        future_imports_str: str,
        shared_imports_str: str,
        texts: Sequence[str],
    ) -> ResultT | None:
        """Return the result of one module, or None when it writes nothing, from the rendered ``texts`` of it."""

    def _inspect_invalid_dotted_stdout(
        self,
        contexts: list[ContextT],
        sorted_data_models: SortedDataModels,
        config: ConfigT,
        results: dict[ModulePath, ResultT],
    ) -> None:
        """Repair or reject the output whose dotted module names one stdout stream cannot hold."""


_FUTURE_IMPORTS: Final = ImportProducer("future-imports")
_REMOVE_UNUSED: Final = ImportProducer("remove-unused")
_IMPORT_CONFLICTS: Final = ImportProducer("import-conflicts")
_FIELD_NAME_BINDINGS: Final = ImportProducer("field-name-bindings")
_BUILTIN_MODULE_BINDINGS: Final = ImportProducer("builtin-module-bindings")
_BUILTIN_SUBMODULE_BINDINGS: Final = ImportProducer("builtin-submodule-bindings")
_SUBMODULE_IMPORT_BINDINGS: Final = ImportProducer("submodule-import-bindings")
_HIDDEN_SUBMODULES: Final = "hidden-submodules"
_HIDDEN_SUBMODULE_IMPORT_BINDINGS: Final = ImportProducer("hidden-submodule-import-bindings")
_REUSED_VARIANT_LITERAL: Final = ImportProducer("reused-variant-literal")
_IMPORT_OVERRIDES: Final = ImportProducer("import-overrides")


def _reserve_import_alias(name: str, reserved_names: set[str]) -> str:
    """Reserve and return the first ``<name>_aliased`` name, with a suffix when taken."""
    alias = _aliased_name(name, reserved_names.__contains__)
    reserved_names.add(alias)
    return alias


def _alias_reserved_names(
    models: Sequence[DataModel], imports: Imports, shared_imports: Imports, *, also: Iterable[str] = ()
) -> set[str]:
    """Return the names an alias that a module imports a name under takes none of.

    The names of its classes and of the fields their bodies write (``_class_body_fields``), those its imports and the
    shared imports bind, and ``also``: every name the module binds, a ``__future__`` one too, which
    ``shared_import_bindings`` leaves out.
    """
    return {
        *also,
        *(model.class_name for model in models),
        *(field.name for model in models for field in _class_body_fields(model) if field.name is not None),
        *_iter_import_bindings(imports),
        *_iter_import_bindings(shared_imports),
    }


def _reserved_aliases(
    ctx: ModuleContextView, shared_imports: Imports, names: Iterable[str], *, also: Iterable[str]
) -> dict[str, str]:
    """Return the alias each of ``names`` takes in the module, in their order (``_reserve_import_alias``).

    The aliases keep off the names ``_alias_reserved_names`` gives and off each other.
    """
    reserved = _alias_reserved_names(ctx.models, ctx.imports, shared_imports, also=also)
    return {name: _reserve_import_alias(name, reserved) for name in names}


class _Collecting(NamedTuple):
    """The subclasses that collect fields, each with those fields and its namespace, and the models of the module."""

    by_subclass: Mapping[DataModel, tuple[Collection[str], Mapping[str, Literal["none", "object"]]]]
    models: Sequence[DataModel]


def _collected_field_collisions(
    model: DataModel,
    text: str,
    collecting: _Collecting,
    hideable: Collection[str],
    scope: _ModuleScope,
) -> set[str]:
    """Find the names that the namespaces of the subclasses collecting fields of ``model`` hide from its annotations.

    ``by_subclass`` gives each subclass the names of the fields whose annotation, as ``text`` writes it, the library
    evaluates in its namespace, and that namespace (``_own_namespace_collisions``): the subclass's module binds the
    names that precede it, and the aliases of ``model``'s module only where the subclass is one of ``models``. An
    alias may stand for every class of ``hideable``, ``model`` and the classes from the subclass on included: where
    the module binds it after the statement that evaluates it, the library leaves a forward reference that it resolves
    in the module at the first use of the class, when the module binds the alias.
    """
    found: set[str] = set()
    models = collecting.models
    for subclass, (fields, body) in collecting.by_subclass.items():
        position = next((index for index, other in enumerate(models) if other is subclass), len(models))
        from_subclass = [following.class_name for following in models[position:]]
        found.update(
            _own_namespace_collisions(
                model.class_name,
                text,
                _OwnNamespace(body, fields, scope.in_module(subclass)),
                _Visible(
                    {name for name in scope.module_names_of(subclass) if name not in from_subclass[1:]},
                    hideable,
                ),
                scope._replace(aliased=frozenset((*scope.aliased, *found))),
            )
        )
    return found


def _bind_module_field_names(
    models: list[DataModel],
    imports: Imports,
    shared_imports: Imports,
    ledger: ModuleImportLedger,
    target: tuple[int, int],
    *,
    texts: Sequence[str] | None = None,
    module_names_of: Callable[[DataModel], Collection[str]] | None = None,
    collecting_classes_of: Callable[[DataModel], Mapping[DataModel, Collection[str]]] | None = None,
) -> Mapping[int, str] | None:
    """Alias the names a property hides from the text of its class; return what the module writes, None if no alias.

    The names are those the module's imports bind and the builtin classes of the ``target`` that no import binds,
    which a builtin import binds under the alias. An alias avoids every name the module's and the shared imports
    bind. Type aliases sit at module scope, so an import they name keeps its name beside the alias. ``texts`` are the
    rendered models; without them a model renders where it holds a field of such a name.

    Where ``module_names_of`` gives the names the module of a model binds, the annotations a library evaluates as
    strings also count the namespaces of the bases it declares a redeclared field in
    (``DataModel.annotation_namespaces``): a name that a base binds in its class body, or that the library binds on
    the base from its own bases (``DataModel.class_namespace_bindings``), to a value the annotation raises on is
    hidden as well, and the alias avoids every name of those bases. So is a name that an inherited
    default binds in the namespace of the class itself (``DataModel.inherited_namespace_bindings``), where a name the
    module binds before the class takes an alias, and a later class or the class itself only where the class still
    holds the name once the library has built it (``DataModel.class_namespace_bindings``, which leaves out the
    defaults only Pydantic 2.0 sets): the library resolves the alias the module binds after the class at the first
    use of the class. A later class or the class itself bound only by those Pydantic 2.0 defaults keeps its text
    here, which fails on Pydantic 2.0 with the ``|`` union operator (issue #7689). It needs ``texts``. So is a name
    that the namespace of a subclass binds, of this module or another, where the library evaluates the annotation of a
    field the subclass
    inherits from a class of the module (``collecting_classes_of``: by subclass, the names of those fields), and the
    alias avoids every name of the subclass's module; that name may be any class of the module, the class itself and
    the later ones included, whose alias the library resolves at the first use of the class. A class of the
    module that such a name hides keeps its name: the module binds the alias beside it with the statement that the
    result holds for the index of the class (the text of the class precedes it), and only the classes whose
    annotations were evaluated through the name write it through the alias.
    """
    namespaces = (
        [model.annotation_namespaces() for model in models] if module_names_of is not None else [{} for _ in models]
    )
    own_bindings = (
        [model.inherited_namespace_bindings() for model in models]
        if module_names_of is not None
        else [{} for _ in models]
    )
    collecting = (
        [
            {
                subclass: (
                    fields,
                    _merged_bindings(subclass.inherited_namespace_bindings(), subclass.class_namespace_bindings()),
                )
                for subclass, fields in collecting_classes_of(model).items()
            }
            for model in models
        ]
        if module_names_of is not None and collecting_classes_of is not None
        else [{} for _ in models]
    )
    declaring_bases = [base for by_field in namespaces for bases in by_field.values() for base in bases]
    inherited_names = {
        field.name for base in declaring_bases for field in _class_body_fields(base) if field.name is not None
    }.union(
        *own_bindings,
        *(base.class_namespace_bindings() for base in declaring_bases),
        *(body for by_subclass in collecting for _, body in by_subclass.values()),
    )
    field_names = {
        field.name for model in models for field in _class_body_fields(model) if field.name is not None
    } | inherited_names
    aliased_classes = {model.class_name for model in models if model.class_alias is not None}
    shadowable_imports = {binding: key for key, binding in _import_bindings(imports) if binding in field_names}
    shadowable_imports.update(
        (name, ("builtins", name))
        for name in sorted(field_names.difference(shadowable_imports, aliased_classes))
        if is_builtin_type_name(name, target)
    )
    class_names = aliased_classes | (
        {model.class_name for model in models}.intersection(inherited_names).difference(shadowable_imports)
        if module_names_of is not None and texts is not None
        else set()
    )
    if not shadowable_imports and not class_names:
        return None
    collisions: set[str] = set()
    class_collisions: list[set[str]] = []
    for index, model in enumerate(models):
        found = _model_field_name_collisions(
            model, None if texts is None else texts[index], {*shadowable_imports, *aliased_classes}
        )
        collisions.update(found.intersection(shadowable_imports))
        class_collisions.append(found.difference(shadowable_imports))
    if module_names_of is not None and texts is not None:
        scope = _ModuleScope(
            module_names_of,
            frozenset(collisions),
            partial(is_builtin_type_name, target_version=target),
            set(models).__contains__,
        )
        for index, (text, model, by_field, own) in enumerate(zip(texts, models, namespaces, own_bindings, strict=True)):
            found = (
                _inherited_field_name_collisions(
                    model.class_name, by_field, text, {*shadowable_imports, *class_names}, scope
                )
                if by_field
                else set()
            )
            if own:
                later = {later_model.class_name for later_model in models[index + 1 :]}
                found.update(
                    _own_namespace_collisions(
                        model.class_name,
                        text,
                        _OwnNamespace(own, None),
                        _Visible(
                            {name for name in module_names_of(model) if name not in later},
                            {
                                *shadowable_imports,
                                *class_names.difference(
                                    {*later, model.class_name}.difference(model.class_namespace_bindings())
                                ),
                            },
                        ),
                        scope._replace(aliased=frozenset((*collisions, *found))),
                    )
                )
            if collecting[index]:
                found.update(
                    _collected_field_collisions(
                        model,
                        text,
                        _Collecting(collecting[index], models),
                        {*shadowable_imports, *class_names},
                        scope._replace(aliased=frozenset((*collisions, *found))),
                    )
                )
            collisions.update(found.intersection(shadowable_imports))
            class_collisions[index] |= found.difference(shadowable_imports)
    if not collisions and not any(class_collisions):
        return None
    reserved_names = _alias_reserved_names(
        models,
        imports,
        shared_imports,
        also=inherited_names
        | (
            {
                name
                for namespace_owner in (
                    *declaring_bases,
                    *(subclass for by_subclass in collecting for subclass in by_subclass),
                )
                for name in module_names_of(namespace_owner)
            }
            if module_names_of is not None
            else set()
        ),
    )
    if collisions:
        _alias_hidden_imports(
            models,
            imports,
            ledger,
            {name: bound for name, bound in shadowable_imports.items() if name in collisions},
            reserved_names,
        )
    return _alias_hidden_classes(models, class_collisions, reserved_names)


def _alias_hidden_imports(
    models: Sequence[DataModel],
    imports: Imports,
    ledger: ModuleImportLedger,
    hidden_imports: Mapping[str, tuple[str | None, str]],
    reserved_names: set[str],
) -> None:
    """Import each name of ``hidden_imports`` under an alias, by which the classes write it."""
    type_alias_imports = {
        _import_key(import_) for model in models if isinstance(model, TypeAliasBase) for import_ in model.imports
    }
    expressions: dict[str, str] = {}
    loads: dict[str, str] = {}
    for name, (from_, imported_name) in hidden_imports.items():
        alias = _reserve_import_alias(name, reserved_names)
        keep_unaliased = (from_, imported_name) in type_alias_imports
        aliased_import = Import(from_=from_, import_=imported_name, alias=alias, keep_unaliased=keep_unaliased)
        if from_ == "builtins" or keep_unaliased:
            expressions[name] = alias
            ledger.append(imports, aliased_import, _FIELD_NAME_BINDINGS)
        else:
            loads[name] = alias
            ledger.apply_alias(imports, aliased_import, _FIELD_NAME_BINDINGS)
    bindings = FieldNameBindings(expressions, loads)
    for model in models:
        if not isinstance(model, TypeAliasBase):
            model.set_field_name_bindings(bindings)


def _alias_hidden_classes(
    models: Sequence[DataModel], class_collisions: Sequence[set[str]], reserved_names: set[str]
) -> dict[int, str]:
    """Bind ``<Name>_aliased = <Name>`` for each class hidden in a model and return the statements by class index.

    A model writes the alias of the classes its own annotations were evaluated through; the class keeps its name.
    """
    aliases = {name: _reserve_import_alias(name, reserved_names) for name in sorted(set().union(*class_collisions))}
    aliases.update((model.class_name, model.class_alias) for model in models if model.class_alias is not None)
    for model, hidden in zip(models, class_collisions, strict=True):
        if hidden:
            model.set_field_name_bindings(FieldNameBindings({name: aliases[name] for name in hidden}, {}))
    return {
        index: f"{aliases[model.class_name]} = {model.class_name}"
        for index, model in enumerate(models)
        if model.class_name in aliases and model.class_alias is None
    }


def render_module_models(  # noqa: PLR0917
    models: list[DataModel],
    imports: Imports,
    shared_imports: Imports,
    ledger: ModuleImportLedger,
    target: tuple[int, int],
    overrides: Mapping[str, str] | None,
    module_names_of: Callable[[DataModel], Collection[str]] | None = None,
    collecting_classes_of: Callable[[DataModel], Mapping[DataModel, Collection[str]]] | None = None,
) -> list[str]:
    """Render the models of a module, alias the names a property hides in the texts and render the aliased again.

    Where ``bind_module_field_names`` bound the names before, the texts already write the aliases. The imports the
    aliases add go through ``--import-overrides`` (``overrides``), as ``remap_import_overrides`` routes the others.
    ``module_names_of`` and ``collecting_classes_of`` (``_bind_module_field_names``) are given where the annotations
    are evaluated as strings.
    """
    texts = [model.render() for model in models]
    if (
        statements := _bind_module_field_names(
            models,
            imports,
            shared_imports,
            ledger,
            target,
            texts=texts,
            module_names_of=module_names_of,
            collecting_classes_of=collecting_classes_of,
        )
    ) is None:
        return texts
    if overrides is not None:
        _remap_imports(ledger, imports, overrides)
    return [
        (text if isinstance(model, TypeAliasBase) else model.render())
        + (f"\n\n\n{statements[index]}" if index in statements else "")
        for index, (model, text) in enumerate(zip(models, texts, strict=True))
    ]


def _forward_defined_models(contexts: Iterable[ModuleContextView], forwarder_map: ForwarderMap) -> ForwarderMap:
    """Keep the re-exports of the models an internal module still defines, dropping a module left without any.

    Import cycles are merged before reuse and root model collapsing drop models from the internal module.
    """
    defined = {ctx.module_key: {model.class_name for model in ctx.models} for ctx in contexts}
    return {
        module: dataclasses.replace(forwarder, names=kept)
        for module, forwarder in forwarder_map.items()
        if (kept := tuple(name for name in forwarder.names if name[1] in defined[name[0]]))
    }


def _released_name_imports(  # noqa: PLR0914
    parser: RenderHost[Any, Any, Any], contexts: Sequence[ModuleContextView], forwarder_map: ForwarderMap
) -> ForwarderMap:
    """Add to the forwarder of each module that a grown merge moved the models it imported by name before.

    Such a module binds in the released layout (``Forwarder.released``) its models and the models of other modules
    that it imports by name; the forwarder imports the latter, from the modules that write them now, under the same
    names. ``change_from_import`` names an import with ``reference_import_target`` and the module's resolver, in the
    order of its models and their data types: this replays it for the module's models with the place and class name
    each model has in the released layout, from the final names, so the names come out as that layout gave them. A
    module import (``from . import pets`` for ``pets.Pet``) takes its name and binds no model.
    """
    if not any(forwarder.released for forwarder in forwarder_map.values()):
        return forwarder_map
    contexts_by_module = {ctx.module_key: ctx for ctx in contexts}
    placement = {
        model_key_of(model.reference): (ctx.module_key, model.class_name) for ctx in contexts for model in ctx.models
    }
    released_placement = {
        (forwarder.internal_module, name): (module, released_name)
        for module, forwarder in forwarder_map.items()
        for released_name, name in forwarder.released
    }
    unimported = unimported_model_keys(parser)
    shared_bindings = shared_import_bindings(parser.imports)
    names: dict[ModulePath, tuple[tuple[ModulePath, str, str], ...]] = {}
    for module, forwarder in forwarder_map.items():
        if not forwarder.released:
            continue
        defined = {model.class_name: model for model in contexts_by_module[forwarder.internal_module].models}
        models = [(released_name, model) for released_name, name in forwarder.released if (model := defined.get(name))]
        members = {model_key_of(model.reference) for _, model in models}
        resolver = scheme_resolver(
            "forwarder",
            target_python_version=parser.target_python_version,
            exclude_names={field.name for _, model in models for field in model.fields if field.name is not None},
        )
        for released_name, model in models:
            resolver.add([model.path], released_name)
        ctx = contexts_by_module[module]
        module_name = dotted_module(module)
        imported: dict[tuple[ModulePath, str, str], None] = {}
        for data_type in (data_type for _, model in models for data_type in _named_data_types(model)):
            if (
                (reference := data_type.reference) is None
                or (key := model_key_of(reference)) in members
                or key in unimported
                or (final := placement.get(key)) is None
            ):
                continue
            released_module, released_name = released_placement.get(final, final)
            target = reference_import_target(
                released_name,
                module_name,
                dotted_name(dotted_module(released_module), released_name),
                use_exact=ctx.imports.use_exact,
                init=ctx.is_init,
                internal_modules=forwarder.released_internal_modules,
                base_class=isinstance(data_type, BaseClassDataType),
                shared_bindings=shared_bindings,
            )
            target.reserve_name(resolver)
            binding = resolver.add(target.full_path, target.import_).name
            if target.import_ == released_name:
                imported[(*final, binding)] = None
        names[module] = tuple(imported)
    return {
        module: dataclasses.replace(forwarder, names=(*forwarder.names, *names[module]))
        if module in names
        else forwarder
        for module, forwarder in forwarder_map.items()
    }


_MsgspecRefusal: TypeAlias = tuple[tuple[DataModel, ...], str | None]


_NO_MSGSPEC_REFUSAL: _MsgspecRefusal = ((), None)


def _msgspec_refused_structs(structs: tuple[DataModel, ...]) -> _MsgspecRefusal:
    """Return the distinct Struct types of a union msgspec refuses, and how their tags clash if all are tagged.

    msgspec decodes a union of Struct types only if all are tagged, by one tag field, with distinct tags of one type.
    """
    if (refusal := struct_union_refusal([struct.discriminator_tag for struct in structs])) is None:
        return _NO_MSGSPEC_REFUSAL
    kind, values = refusal
    if kind == "untagged":
        return structs, None
    if kind == "tag-fields":
        return structs, f"are tagged by different fields {_format_tags(values)}"
    if kind == "tag-types":
        return structs, "mix int and str tags"
    return structs, f"share the tag {_format_tags(values)}"


def _msgspec_refused_member_structs(
    data_types: Iterable[DataType], target_version: tuple[int, int], known_imports: tuple[ModuleType, ...]
) -> _MsgspecRefusal:
    """Return the refused Struct types of a union, through the aliases it names.

    msgspec checks the Struct types of a union only once it has read every member, which it does not where it reads
    ``typing.Any`` (``_msgspec_read_union``).
    """
    if _msgspec_read_union(data_types, target_version, known_imports)[1]:
        return _NO_MSGSPEC_REFUSAL
    return _msgspec_refused_structs(union_structs(data_types))


def _iter_union_alias_roots(data_type: DataType) -> Iterator[DataType]:
    for member in written_union_members(data_type.data_types):
        if (
            member.reference
            and isinstance(source := member.reference.source, DataModel)
            and _is_discriminator_wrapper(source)
            and source.fields
        ):
            yield source.fields[0].data_type


def _msgspec_refused_union_structs(
    data_type: DataType, target_version: tuple[int, int], known_imports: tuple[ModuleType, ...]
) -> _MsgspecRefusal:
    if (
        not (members := union_root_members(data_type))
        or not (refusal := _msgspec_refused_member_structs(members, target_version, known_imports))[0]
        or any(
            _msgspec_refused_member_structs((root,), target_version, known_imports)[0]
            for root in _iter_union_alias_roots(data_type)
        )
    ):
        return _NO_MSGSPEC_REFUSAL
    return refusal


def _tagged_unions_failure(
    structs: Iterable[DataModel], unions: Mapping[int, UnionTagDecision], decision: UnionTagDecision | None
) -> str | None:
    """Return why ``--use-msgspec-tagged-unions`` leaves a struct of a discriminated union untagged, if it does.

    A struct is tagged by any union of the schema, and by a tag field it inherits.
    """
    if decision is not None and decision.untagged_by_option is not None:
        return f"cannot tag them: {decision.untagged_by_option}"
    tag_fields = {id(tag_field) for site in unions.values() for tag_field in site.tagged_by_option}
    if any(tag_fields.isdisjoint(map(id, struct.iter_all_fields())) for struct in structs):
        return "does not tag them all"
    return None


def _msgspec_union_message(
    name: str, refusal: _MsgspecRefusal, *, discriminated: bool, option_failure: str | None = None
) -> str:
    """Describe a union of Struct types that msgspec refuses to decode.

    A discriminated union names ``--use-msgspec-tagged-unions`` only where the option tags it, else why it does not
    (``_tagged_unions_failure``).
    """
    structs, clash = refusal
    names = ", ".join(struct.class_name for struct in structs)
    union = f"the discriminated union {name}" if discriminated else f"the union {name}"
    if clash is not None:
        return f"msgspec cannot decode {union}: its Struct types {names} {clash}."
    if option_failure is not None:
        return (
            f"msgspec cannot decode {union}: its Struct types {names} are not all tagged, and "
            f"--use-msgspec-tagged-unions {option_failure}."
        )
    if discriminated:
        return (
            f"msgspec cannot decode {union}: its Struct types {names} are not all tagged. "
            "Pass --use-msgspec-tagged-unions to tag them."
        )
    return (
        f"msgspec cannot decode {union}: its Struct types {names} are not all tagged, and only the "
        "variants of a discriminated union are tagged, with --use-msgspec-tagged-unions."
    )


_MsgspecEnumClash: TypeAlias = tuple[str, tuple[str, ...], bool]
"""A kind of a union that msgspec refuses for an Enum, its written members, and whether ``--enum-field-as-literal all``
writes every Enum among them as a Literal."""


def _msgspec_enum_clashes(
    data_types: Iterable[DataType],
    literal_enum_ids: Collection[ModelKey],
    target_version: tuple[int, int],
    known_imports: tuple[ModuleType, ...],
) -> tuple[_MsgspecEnumClash, ...]:
    """Return each kind and its written members of a union that msgspec decodes once its Enums are written as Literal.

    msgspec decodes a union only if it holds an Enum of str values as its one str-like member and an Enum of int
    values as its one int-like member, while it takes Literal values beside each other and beside str or int. A
    member of another str-like type, such as bytes, refuses a Literal of str values too, so it leaves the str side be.
    Where msgspec reads ``typing.Any`` (``_msgspec_read_union``), it refuses only a second Enum of a kind before it.
    ``literal_enum_ids`` holds the model keys of the Enums that ``--enum-field-as-literal all`` writes as a Literal; the
    Enums are told apart by model key, so a deep copy of a type names the Enum of its original.
    """
    enums: dict[str, set[ModelKey]] = {"str": set(), "int": set()}
    classes: dict[str, set[ModelKey]] = {"str": set(), "int": set()}
    names: dict[str, dict[str, None]] = {"str": {}, "int": {}}
    others: set[str] = set()
    refused: set[str] = set()
    read, reads_any = _msgspec_read_union(data_types, target_version, known_imports)
    for member, leaf, slots in read:
        if isinstance(source := leaf.reference.source if leaf.reference else None, Enum):
            if (kinds := _msgspec_enum_kinds(source)) in ({"str"}, {"int"}):
                enums[kind := next(iter(kinds))].add(key := model_key_of(source.reference))
                names[kind][member.type_hint] = None
                if key not in literal_enum_ids:
                    classes[kind].add(key)
        elif source is None and not leaf.data_types and not leaf.enum_member_literals and not reads_any:
            if any(isinstance(count, StrLikeCount) and count.imported != STR for _, count in slots):
                refused.add("str")
            for kind in (
                {literal_value_kind(literal) for literal in leaf.literals} or {leaf.type or ""}
            ) & names.keys():
                others.add(kind)
                names[kind][member.type_hint] = None
    return tuple(
        (kind, (*names[kind],), not classes[kind])
        for kind, ids in enums.items()
        if ids and len(ids) + (kind in others) > 1 and kind not in refused
    )


_MsgspecKindClash: TypeAlias = tuple[str, tuple[str, ...]]
"""A kind of the members of a union that msgspec refuses for holding more than one member of that kind, and its
written members."""


_ClashT = TypeVar("_ClashT", _MsgspecEnumClash, _MsgspecKindClash)


def _refused_union_clashes(
    data_type: DataType,
    literal_enum_ids: Collection[ModelKey],
    target_version: tuple[int, int],
    known_imports: tuple[ModuleType, ...],
) -> tuple[tuple[_MsgspecEnumClash, ...], tuple[_MsgspecKindClash, ...]]:
    """Return each kind msgspec refuses a union for, unless an alias it names is refused for the kind.

    A type a union annotation types (``x-python-type: "pathlib.Path | int"``) is such a union, of the items it writes.

    The kinds of an Enum (``_msgspec_enum_clashes``) come first, then those of more than one member
    (``_msgspec_kind_clashes``), which leave the kinds of an Enum to them.
    """
    if not (members := union_root_members(data_type) or _annotation_union(data_type)):
        return (), ()
    enum_clashes = _msgspec_enum_clashes(members, literal_enum_ids, target_version, known_imports)
    kind_clashes = _msgspec_kind_clashes(members, enum_clashes, target_version, known_imports)
    if not enum_clashes and not kind_clashes:
        return (), ()
    roots = [
        (root, _msgspec_enum_clashes((root,), literal_enum_ids, target_version, known_imports))
        for root in _iter_union_alias_roots(data_type)
    ]
    enum_covered = {clash[0] for _, root_clashes in roots for clash in root_clashes}
    kind_covered = {
        clash[0]
        for root, root_clashes in roots
        for clash in _msgspec_kind_clashes((root,), root_clashes, target_version, known_imports)
    }
    return (
        tuple(clash for clash in enum_clashes if clash[0] not in enum_covered),
        tuple(clash for clash in kind_clashes if clash[0] not in kind_covered),
    )


def _annotation_union(data_type: DataType) -> tuple[DataType, ...]:
    """Return the type itself where an annotation that joins several types types it and names no model.

    Such an annotation (``pathlib.Path | int``) is a union of the items it writes, as one member of its own.
    """
    return (
        (data_type,)
        if data_type.python_type is not None
        and data_type.reference is None
        and len(data_type.python_type.union_choices()) > 1
        else ()
    )


def _msgspec_members_read_with(
    data_type: DataType, target_version: tuple[int, int], known_imports: tuple[ModuleType, ...]
) -> Iterator[DataType]:
    """Yield the types that a union containing ``typing.Any`` covers in the field's type tree.

    The union checks the kinds it reads before Any. Once it reads Any, msgspec builds no separate decoders
    for the members, including the item and value types of containers on either side of Any.
    """
    if not _msgspec_read_union(members := union_root_members(data_type), target_version, known_imports)[1]:
        return
    for member in members:
        yield from member.all_data_types


def _msgspec_field_refusals(
    parser: FinishHost, nested: Sequence[DataType]
) -> tuple[_MsgspecRefusal, dict[str, _MsgspecEnumClash], dict[str, _MsgspecKindClash]]:
    """Return what msgspec refuses in the unions among the types of a field: Struct types, and a clash of each kind.

    ``nested`` holds the types of the field, outer ones first. Each is decided as a union of its own but the members
    that an enclosing union decides (``_msgspec_members_read_with``). The first union with refused Struct types gives
    them, and the first one refused for a kind gives the clash of the kind.
    """
    literal_enum_ids = parser._literal_under_all_enum_reference_ids
    target_version = parser.data_type_manager.python_version.version_key
    known_imports = parser.data_type_manager.KNOWN_TYPE_IMPORTS
    read_with = {
        id(member)
        for data_type in nested
        for member in _msgspec_members_read_with(data_type, target_version, known_imports)
    }
    unions = [data_type for data_type in nested if id(data_type) not in read_with]
    refused_clashes = [
        _refused_union_clashes(data_type, literal_enum_ids, target_version, known_imports) for data_type in unions
    ]
    return (
        next(
            filter(
                operator.itemgetter(0),
                (_msgspec_refused_union_structs(data_type, target_version, known_imports) for data_type in unions),
            ),
            _NO_MSGSPEC_REFUSAL,
        ),
        _first_union_clashes(chain.from_iterable(enum for enum, _ in refused_clashes)),
        _first_union_clashes(chain.from_iterable(kind for _, kind in refused_clashes)),
    )


def _first_union_clashes(clashes: Iterable[_ClashT]) -> dict[str, _ClashT]:
    first: dict[str, _ClashT] = {}
    for clash in clashes:
        first.setdefault(clash[0], clash)
    return first


_MSGSPEC_KIND_ASIDES: Final[Mapping[str, str]] = {
    "dict": " (its Struct types count as one)",
    "array": "",
    "str": " (str and Literal str values count as one)",
    "number": "",
    "int": "",
    "custom": "",
}
"""The kinds of which a msgspec union holds one member, besides the Enums of ``_msgspec_enum_clashes``, with what
counts as one member of the kind; a class msgspec has no decoder for (``custom``) it holds only beside None. An int
``Literal`` (``number``) and an int Enum (``int``) count beside ``float`` (``_msgspec_number_slots``)."""


_MSGSPEC_READ_REFUSED_KINDS: Final = frozenset({"custom", "dict", "array"})
"""The kinds of which msgspec refuses a second member as soon as it reads it, before ``typing.Any`` too: a class it has
no decoder for, a dict type and an array type. It checks the Struct types, which count as a dict-like member of no
type of their own, and the other kinds only once it has read every member (``_msgspec_read_union``)."""


_TYPING_ANY_PATH: Final = "typing.Any"


_MSGSPEC_ANNOTATION_KINDS: Final[Mapping[str, str]] = {
    name: "dict" if slot in MAPPINGS.slots else "array"
    for slot, written in SLOT_CLASSES.items()
    for name in (written.name, written.typing_name)
}
"""The kind that msgspec counts of each container class (``SLOT_CLASSES``) a Python type annotation writes, by name."""


def _msgspec_path_kind(
    path: str, target_version: tuple[int, int], known_imports: tuple[ModuleType, ...]
) -> Literal["any", "custom"] | None:
    """Return the kind msgspec reads the class at ``path`` as, where it is no kind of its other members.

    ``typing.Any`` is ``any``, where msgspec stops reading a union (``_msgspec_read_union``), and a class msgspec has no
    decoder for (``msgspec_custom_class``) is ``custom``.
    """
    if (standard := _standard_type_path(path, target_version)) == _TYPING_ANY_PATH:
        return "any"
    return (
        "custom"
        if msgspec_custom_class(standard, known=_known_type_path(standard, target_version, known_imports))
        else None
    )


def _msgspec_annotation_slots(
    expression: PythonTypeExpr, target_version: tuple[int, int], known_imports: tuple[ModuleType, ...]
) -> Iterator[tuple[str, object]]:
    """Yield the kind msgspec counts of each member a Python type annotation writes, and the member it counts as.

    The items of a union annotation are members of their own; ``typing.Any`` counts as ``any`` and a class msgspec has
    no decoder for as ``custom`` (``_msgspec_path_kind``), a container (``_MSGSPEC_ANNOTATION_KINDS``) as its written
    type and a str-like type as ``msgspec_str_like_count`` says.
    """
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        is_union_python_type_expr,
        python_type_expr_arguments,
        python_type_expr_base_name,
        render_python_type_expr,
    )

    if is_union_python_type_expr(expression):
        for item in python_type_expr_arguments(expression):
            yield from _msgspec_annotation_slots(item, target_version, known_imports)
        return
    path, name = _qualified_type_path(expression, target_version), python_type_expr_base_name(expression)
    if kind := _msgspec_path_kind(path, target_version, known_imports) or _MSGSPEC_ANNOTATION_KINDS.get(name):
        yield kind, render_python_type_expr(expression)
    elif (counted := msgspec_str_like_count(name, path)) is not None:
        yield "str", counted


def _msgspec_member_slots(
    leaf: DataType, target_version: tuple[int, int], known_imports: tuple[ModuleType, ...]
) -> tuple[tuple[str, object], ...]:
    """Return each kind of a union member that msgspec counts, with the member it counts as.

    The Struct types of a union count as one dict-like member, and str with the str values of a Literal as one
    str-like member; an Enum of str values is one str-like member of its own, a class msgspec has no decoder for
    a ``custom`` one and ``typing.Any`` an ``any`` one. A type that only holds one member counts as that member, and
    one a Python type annotation types
    as the members the annotation writes, where it writes any msgspec counts (``_msgspec_annotation_slots``).
    """
    leaf = _written_member(leaf)
    if (
        leaf.python_type is not None
        and leaf.reference is None
        and (annotated := (*_msgspec_annotation_slots(leaf.python_type.expression, target_version, known_imports),))
    ):
        return annotated
    slot: tuple[str, object] | None = None
    if leaf.reference is None and (kind := _msgspec_path_kind(_leaf_type_path(leaf), target_version, known_imports)):
        slot = kind, leaf.type_hint
    elif (source := leaf.reference.source if leaf.reference else None) is not None:
        if isinstance(source, Enum):
            if _msgspec_enum_kinds(source) == {"str"}:
                slot = "str", StrLikeCount(key := model_key_of(source.reference), key)
        elif isinstance(source, DataModel) and source.REQUIRES_TAGGED_UNION_DISCRIMINATOR:
            slot = "dict", None
    elif leaf in MAPPINGS:
        slot = "dict", leaf.type_hint
    elif leaf in ARRAYS:
        slot = "array", leaf.type_hint
    elif (counted := msgspec_str_like_leaf(leaf)) is not None:
        slot = "str", counted
    return (*(() if slot is None else (slot,)), *_msgspec_number_slots(leaf))


def _msgspec_number_slots(leaf: DataType) -> tuple[tuple[str, object], ...]:
    """Return the number kinds of an int ``Literal``, an Enum of int values, ``float`` and ``int`` in a union.

    msgspec sends every JSON integer to the int ``Literal`` (``number``) or the int Enum (``int``) of a union that also
    holds ``float``, which counts for both, so an integer that is not one of the values is refused although ``float``
    admits it; a union that also holds ``int`` sends them to ``int`` instead (``_msgspec_kind_clashes``). The bounds of
    the ``float`` are not read, so one that admits no integer, such as a number between 0 and 1, counts too.
    """
    if leaf.reference is not None and isinstance(source := leaf.reference.source, Enum):
        return (("int", "int Enum"),) if _msgspec_enum_kinds(source) == {"int"} else ()
    if leaf.data_types or leaf.enum_member_literals:
        return ()
    if leaf.literals:
        return (("number", "int Literal"),) if any(literal_value_kind(item) == "int" for item in leaf.literals) else ()
    if leaf.type == "float":
        return ("number", "float"), ("int", "float")
    return (("number", "int"),) if leaf.type == "int" else ()


def _msgspec_held_values(leaf: DataType) -> Iterator[Hashable]:
    """Yield each value a union member holds other than None: each choice of the annotation that types it, else itself.

    The choices of a Python type annotation are those ``iter_union_choices`` yields; another member is its written type.
    """
    leaf = _written_member(leaf)
    if leaf.python_type is not None and leaf.reference is None:
        yield from leaf.python_type.union_choices()
    elif not _is_plain_none(leaf):
        yield leaf.type_hint


class _MsgspecReadLeaf(NamedTuple):
    """A type of a union that msgspec reads, with the member it is written as and the kinds msgspec counts of it."""

    member: DataType
    leaf: DataType
    slots: tuple[tuple[str, object], ...]


def _msgspec_read_union(
    data_types: Iterable[DataType], target_version: tuple[int, int], known_imports: tuple[ModuleType, ...]
) -> tuple[tuple[_MsgspecReadLeaf, ...], bool]:
    """Return each type of a union that msgspec reads, in written order, and whether it reads ``typing.Any``.

    msgspec reads the members of a union in the order they are written, through the aliases it names, and stops at
    ``typing.Any``, also at an item of a union annotation: it decodes the union as Any then and reads no member after
    it. The type that holds Any comes last, with the kinds of the items before Any (``_msgspec_member_slots``).
    """
    read: list[_MsgspecReadLeaf] = []
    for member in written_union_members(data_types):
        for leaf, _, _ in _iter_discriminator_data_types((member,)):
            slots = _msgspec_member_slots(leaf, target_version, known_imports)
            if "any" in (kinds := [kind for kind, _ in slots]):
                read.append(_MsgspecReadLeaf(member, leaf, slots[: kinds.index("any")]))
                return (*read,), True
            read.append(_MsgspecReadLeaf(member, leaf, slots))
    return (*read,), False


def _msgspec_kind_clashes(
    data_types: Iterable[DataType],
    enum_clashes: Iterable[_MsgspecEnumClash],
    target_version: tuple[int, int],
    known_imports: tuple[ModuleType, ...],
) -> tuple[_MsgspecKindClash, ...]:
    """Return each kind and its written members of a union that msgspec refuses for more than one member of the kind.

    msgspec decodes a union only if it holds at most one dict-like member (``dict`` or Struct types), one array-like
    member (``list``, ``tuple``, ``set``) and one str-like member (``str``, an Enum of str values, ``bytes``, the dates,
    times, ``UUID`` and ``Decimal``). A kind of the ``enum_clashes`` that ``_msgspec_enum_clashes`` reports for the
    union is left to them. An int ``Literal`` or an int Enum beside ``float`` loses the integers it does not list only
    where no ``int`` member takes them; msgspec refuses the Enum beside ``int`` (``_msgspec_enum_clashes``). A class
    msgspec has no decoder for (``custom``) it holds only beside None, so such a member clashes with every other value
    the union holds (``_msgspec_held_values``). Where msgspec reads ``typing.Any`` (``_msgspec_read_union``), only a
    second member of a kind it refuses as it reads (``_MSGSPEC_READ_REFUSED_KINDS``) before Any clashes. A member a
    union annotation types is named by the items it writes.
    """
    slots: dict[str, dict[object, None]] = {kind: {} for kind in _MSGSPEC_KIND_ASIDES}
    names: dict[str, dict[str, None]] = {kind: {} for kind in _MSGSPEC_KIND_ASIDES}
    held: dict[Hashable, None] = {}
    read, reads_any = _msgspec_read_union(data_types, target_version, known_imports)
    for member, leaf, leaf_slots in read:
        held.update(dict.fromkeys(_msgspec_held_values(leaf)))
        for kind, counted_as in leaf_slots:
            if not reads_any or (kind in _MSGSPEC_READ_REFUSED_KINDS and counted_as is not None):
                slots[kind][counted_as] = None
                name = counted_as.written or counted_as.imported if isinstance(counted_as, StrLikeCount) else counted_as
                names[kind][str(name) if _annotation_union(member) else member.type_hint] = None
    covered = {clash[0] for clash in enum_clashes}
    if "int" in slots["number"]:
        covered.add("number")
    if not msgspec_refuses_str_like(slots["str"]):
        covered.add("str")
    return tuple(
        (kind, (*names[kind],))
        for kind, counted in slots.items()
        if (len(held) > 1 if kind == "custom" and not reads_any else len(counted) > 1)
        and counted
        and kind not in covered
    )


def _msgspec_kind_union_message(name: str, clash: _MsgspecKindClash) -> str:
    kind, members = clash
    if kind == "custom":
        return (
            f"msgspec cannot decode the union {name}: msgspec has no decoder for its "
            f"{'member' if len(members) == 1 else 'members'} {', '.join(members)}, and a msgspec union holds such a "
            "class only beside None."
        )
    if kind in {"number", "int"}:
        taker = "Literal" if kind == "number" else "Enum"
        return (
            f"msgspec cannot decode every integer of the union {name}: its members {', '.join(members)} hold an int "
            f"{taker} beside float, and msgspec sends every integer to the {taker}, so an integer that is not one of "
            "its values is refused although float admits it."
        )
    return (
        f"msgspec cannot decode the union {name}: it holds the {kind}-like members {', '.join(members)}, while a "
        f"msgspec union holds only one {kind}-like member{_MSGSPEC_KIND_ASIDES[kind]}."
    )


def _msgspec_enum_union_message(name: str, clash: _MsgspecEnumClash) -> str:
    """Describe a union that msgspec refuses to decode because it holds an Enum beside another member of its kind.

    The message recommends ``--enum-field-as-literal all`` only where that option writes every such Enum as a Literal.
    """
    kind, members, literal_under_all = clash
    message = (
        f"msgspec cannot decode the union {name}: its {kind}-like members {', '.join(members)} include an Enum, "
        f"while a msgspec union holds an Enum only as its one {kind}-like member."
    )
    if not literal_under_all:
        return message
    return (
        f"{message} Pass --enum-field-as-literal all to write enums as Literal values, which msgspec decodes beside "
        f"{kind} and other Literal values."
    )


def _literal_member(data_type: DataType) -> tuple[str, bool] | None:
    """Return the first member of a class or module written as a ``Literal`` value in a type, as written.

    The flag tells an enum member that ``--input-model`` or ``x-python-import`` symbols transport, which is one for
    sure, from a dotted ``x-python-type`` value, which may also name a constant of a module, such as
    ``http.client.HTTP_PORT``, that the generator cannot tell from an enum member.
    """
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        PythonTypeRuntimeSymbol,
        iter_literal_members,
        render_python_type_expr,
    )

    return next(
        (
            (render_python_type_expr(member), isinstance(member, PythonTypeRuntimeSymbol))
            for nested in data_type.all_data_types
            if nested.python_type is not None
            for member in iter_literal_members(nested.python_type.expression)
        ),
        None,
    )


def _msgspec_literal_member_message(name: str, member: tuple[str, bool]) -> str:
    """Describe a ``Literal`` value written as a member, which msgspec decodes only as None, bool, int or str."""
    value, enum_member = member
    if enum_member:
        return (
            f"msgspec cannot decode {name}: its Literal holds the enum member {value}, while a msgspec Literal holds "
            "only None, bool, int and str values."
        )
    return (
        f"msgspec decodes {name} only if {value} is a plain None, bool, int or str value: a msgspec Literal holds "
        "no other value, such as an enum member."
    )


def _refuse_msgspec_bytes_and_str_literal(parser: FinishHost, model: DataModel, field: DataModelFieldBase) -> None:
    """Refuse a field of msgspec output whose ``Literal`` holds both bytes and str values, which no msgspec type holds.

    The values may also be those of the ``Literal`` members of a union (``Literal[b'ab'] | Literal['a']``). A msgspec
    ``Literal`` holds no bytes value, and ``bytes`` beside the str values is a union of two str-like members, which
    msgspec refuses too, so the bound annotation keeps such a ``Literal`` or union as written
    (``write_refused_literal_values``). ``str`` would take every string and ``bytes`` no str value.
    """
    from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
        bytes_and_str_literal,
        literal_values_as_text,
        render_python_type_expr,
    )

    if (
        literal := next(
            (
                literal
                for nested in field.data_type.all_data_types
                if nested.python_type is not None
                and (literal := bytes_and_str_literal(nested.python_type.expression)) is not None
            ),
            None,
        )
    ) is None:
        return
    where = "type alias" if parser._is_root_model(model) else "field"
    msg = (
        f"Cannot write `{render_python_type_expr(literal)}` in the msgspec {where} "
        f"`{site_display_name(parser, model, field)}`: a msgspec union holds one str-like member, so no msgspec type "
        "holds both bytes and str values. Write values of one kind in the annotation (`x-python-type` or "
        f"`--type-overrides`), for example `{render_python_type_expr(literal_values_as_text(literal))}` or `bytes`, "
        "or generate another `--output-model-type`."
    )
    raise Error(msg)


def _msgspec_null_enum_message(model: Enum) -> str | None:
    """Describe an enum whose null member msgspec refuses, if the other members it reads are all str or all int.

    An enum of nothing but null members is described too.
    """
    if not (
        nulls := [field.name for field in model.fields if get_raw_enum_member_value(field.default) is None]
    ) or not (_msgspec_enum_kinds(model) - {"none"} in ({"str"}, {"int"}) or len(nulls) == len(model.fields)):
        return None
    member = f"its member {nulls[0]} = None"
    fix = (
        "Pass --use-msgspec-nullable-enum-alias to write it without the null member and with a nullable alias "
        "that msgspec decodes."
    )
    return (
        f"msgspec cannot decode the enum {model.class_name}: {member} makes its values neither all str nor all int. "
        f"{fix}"
    )


def _msgspec_enum_kinds(model: DataModel) -> frozenset[str]:
    """Return the kinds of the members of an enum that msgspec reads (``enum_member_kinds``).

    msgspec skips a list or an object value, which has no hash. The warnings and the decision of
    ``--merge-msgspec-str-like-union-members`` (``parser/_str_like_unions.py``) read an ``Enum``.
    """
    return enum_member_kinds(
        (get_raw_enum_member_value(field.default) for field in model.fields), value_base=model.value_base
    ) - {"other"}


def _msgspec_mixed_enum_message(model: Enum, *, literal_under_all: bool) -> str | None:
    """Describe an enum whose values msgspec refuses: besides None, neither all str nor all int, or a list or object.

    The message recommends ``--enum-field-as-literal all`` only where that option writes the enum as a Literal
    (``literal_under_all``).

    The kinds are those of the members msgspec reads (``_msgspec_enum_kinds``); msgspec refuses an enum left without
    values. An enum whose other values are all str or all int decodes, but msgspec refuses the list and object values
    it skips, so the message names the first one.
    """
    values = [get_raw_enum_member_value(field.default) for field in model.fields]
    if not (held := enum_member_kinds(values, value_base=model.value_base) - {"none"}):
        return None
    if (kinds := held - {"other"}) not in ({"str"}, {"int"}):
        message = f"msgspec cannot decode the enum {model.class_name}: its values are neither all str nor all int."
    else:
        skipped = next((value for value in values if isinstance(value, (list, dict))), None) if kinds != held else None
        if skipped is None:
            return None
        message = (
            f"msgspec cannot decode the value {stable_repr(skipped)} of the enum {model.class_name}: it skips the list "
            "and object values of an Enum, so the enum refuses them."
        )
    if not literal_under_all:
        return message
    floats = " A float value, which a msgspec Literal does not hold, is written as float." if "float" in kinds else ""
    return (
        f"{message} Pass --enum-field-as-literal all to write enums as Literal values, which msgspec decodes.{floats}"
    )


_BEYOND_MSGSPEC_INTS: Final = (
    "is beyond the 64-bit range, while msgspec decodes Enum and Literal ints only from -2**63 to 2**63 - 1"
)


def _msgspec_wide_int(values: Iterable[object]) -> int | None:
    """Return the first int of the values that msgspec refuses as an Enum or a Literal value (``int_values``).

    A bool, which is no int as a value, lies within the range.
    """
    return next(
        (value for value in values if isinstance(value, int) and int_beyond_values(MSGSPEC_OUTPUT, value)),
        None,
    )


def _msgspec_wide_int_enum_message(model: Enum) -> str | None:
    """Describe an enum holding an int that msgspec refuses (``_msgspec_wide_int``).

    The ``int`` value base of an ``IntEnum`` or an ``(int, Enum)`` (``Enum.value_base``) makes every value an int, an
    integral float such as ``1e+19`` too; a ``StrEnum`` or an enum on another value type holds no int.
    """
    if (value_base := model.value_base) not in {None, "int"}:
        return None
    values = [get_raw_enum_member_value(field.default) for field in model.fields]
    if value_base == "int":
        values = [int(value) if isinstance(value, float) and value.is_integer() else value for value in values]
    if (value := _msgspec_wide_int(values)) is None:
        return None
    return f"msgspec cannot decode the enum {model.class_name}: its value {value} {_BEYOND_MSGSPEC_INTS}."


def _alias_value_aliases(model: DataModel) -> Iterator[DataModel]:
    for data_type in model.all_data_types:
        if (reference := data_type.reference) is not None and isinstance(source := reference.source, TypeAliasBase):
            yield source


def _msgspec_recursive_alias_messages(models: Sequence[DataModel]) -> Iterator[str]:
    """Describe each cycle of type aliases whose values name each other through no Struct, in the order of the models.

    msgspec decodes a recursive type only through a Struct: it refuses such an alias in every form the output writes,
    and every type that uses it. The ``$ref`` chains that loop back without reaching a schema are
    ``reject_alias_cycles_without_schema``'s (``alias_loops``).
    """
    walk = walk_graph(
        GraphSnapshot.MSGSPEC_ALIAS_RECURSION,
        EdgeKind.ALIAS_VALUE,
        (model for model in models if isinstance(model, TypeAliasBase)),
        _model_key_of_model,
        _alias_value_aliases,
    )
    if not (cycles := walk.graph.circular_components((EdgeKind.ALIAS_VALUE,))):
        return
    loops = alias_loops(models, ())
    order = {id(model): index for index, model in enumerate(models)}

    def position(model: DataModel) -> int:
        return order.get(id(model), len(order))

    ordered = sorted(
        (sorted((walk.node_of[key] for key in cycle), key=position) for cycle in cycles),
        key=lambda cycle: position(cycle[0]),
    )
    for cycle in ordered:
        if id(cycle[0]) in loops:
            continue
        names = ", ".join(model.class_name for model in cycle)
        if len(cycle) == 1:
            yield (
                f"msgspec cannot decode the type alias {names}, or a type that uses it: its value names itself "
                "through no Struct, while msgspec decodes a recursive type only through a Struct."
            )
        else:
            yield (
                f"msgspec cannot decode the type aliases {names}, or a type that uses them: their values name each "
                "other through no Struct, while msgspec decodes a recursive type only through a Struct."
            )


def _remap_imports(ledger: ModuleImportLedger, imports: Imports, overrides: Mapping[str, str]) -> None:
    try:
        ledger.remap_modules(imports, overrides, _IMPORT_OVERRIDES)
    except ValueError as e:
        raise Error(str(e)) from e


def warn_about_decimal_defaults(parser: FinishHost) -> None:
    if not (count := parser._decimal_default_warning_count):
        return
    examples = listed_with_more(parser._decimal_default_warning_examples or (), count)
    values, verb = counted(count, "Decimal default value"), for_count(count, "was", "were")
    if DefaultValueType.Decimal in parser.deserialize_default_value_types:
        message = (
            f"{values} could not be deserialized and {verb} kept serialized "
            f"to keep generated modules importable: {examples}."
        )
    else:
        message = (
            f"{values} {verb} emitted as serialized data instead of Decimal: "
            f"{examples}. Generated output is unchanged. "
            "Use --deserialize-default-values decimal to enable Decimal deserialization."
        )
    parser._decimal_default_warning_count = 0
    parser._decimal_default_warning_examples = None
    warn_as_parser_base(message, DefaultValueTypeWarning, stacklevel=2)


def widened_values_warning(parser: FinishHost, field: DataModelFieldBase) -> str | None:
    """Return a warning for the enum or const values a field's type is written in place of, as no Literal holds them.

    The parser keeps them on the type (``record_widened_values``), which admits other values of their types, but a
    value of the field's own type that the bounds of the field fix (``_bounds_fixed_value``) is held exactly.
    """
    if _is_plain_leaf(data_type := field.data_type) and WIDENED_VALUES_KEY not in data_type.__dict__:
        return None
    fixed = _bounds_fixed_value(parser, field)
    if not (
        widened := (
            *dict.fromkeys(
                stable_repr(value)
                for data_type in field.data_type.all_data_types
                for value in data_type.__dict__.get(WIDENED_VALUES_KEY, ())
                if not (data_type is field.data_type and isinstance(value, float) and value == fixed)
            ),
        )
    ):
        return None
    count = len(widened)
    return field._generated_without_constraints(
        f"a Literal of the output model cannot hold the {for_count(count, 'value')} {english_list(widened, 'and')}, "
        f"so {for_count(count, 'it is', 'they are')} written as {for_count(count, 'its type', 'their types')}, "
        f"which {for_count(count, 'admits', 'admit')} other values",
        1,
    )


def _bounds_fixed_value(parser: FinishHost, field: DataModelFieldBase) -> object:
    """Return the value an output that checks constraints admits alone by the field's equal minimum and maximum.

    Under ``--use-bounds-for-float-const`` a float const takes them on its field under ``--field-constraints``
    (``const_bounds``); None when they differ or without the option (row ``legacy-float-const-unbounded``).
    """
    if (
        not parser.use_bounds_for_float_const
        or not parser._output_model_context.checks_constraints
        or field.constraints is None
    ):
        return None
    constraints: ConstraintsBase = field.constraints
    values = constraints.set_values()
    return minimum if (minimum := values.get("minimum")) == values.get("maximum") else None


def warn_about_dropped_constraints(parser: FinishHost, contexts: Sequence[ModuleContextView]) -> None:
    fields: set[tuple[ModulePath, str]] = set()
    for ctx in contexts:
        for model in ctx.models:
            for field in model.fields:
                w1 = field.dropped_constraints_warning
                w2 = widened_values_warning(parser, field)
                w3 = tuple_unique_items_warning(parser, field)
                if not w1 and not w2 and not w3:
                    continue
                message = " ".join(part for part in (w1, w2, w3) if part)
                warn_as_parser_base(message, UserWarning, stacklevel=2)
                fields.add((ctx.module, message))
    parser._dropped_constraint_fields = frozenset(fields)


def warn_about_unread_object_rules(parser: FinishHost) -> None:
    """Name in one warning the property counts and key patterns that the classes with fields do not check.

    Nothing is named where the class implies the rule, or refuses the keys of a pattern because it is closed
    (``_warn_closed_pattern_properties``). A rule that a class takes from a map by an allOf is named at the class.
    """
    recorded = parser._object_rules
    classes = [
        (location_of(reference), model, sources)
        for reference, sources in recorded
        if isinstance(model := reference.source, parser.data_model_type)
        and parser._root_model_form(model) is None
        and class_override_import(parser, reference) is None
    ]
    maps = {location_of(reference) for reference, _ in recorded}.difference(at for at, _, _ in classes)
    places: dict[str, dict[str, None]] = {}
    for location, model, sources in classes:
        fields = [field for field in model.effective_fields if field.name != model.TYPED_EXTRA_FIELD_NAME]
        fewest = sum(map(requires_value, fields))
        most = len(fields) if model.refuses_other_keys else inf
        for source, limits in sources:
            at = named_location(location if source in maps else source, model.class_name)
            for keyword, limit in limits.items():
                if fewest < limit if keyword == "minProperties" else most > limit:
                    places.setdefault(keyword, {})[at] = None
    if places:
        named = "; ".join(f"{keyword} at {listed_with_more([*at][:3], len(at))}" for keyword, at in places.items())
        option = " --generate-schema-validators checks them, some only in part."
        warn_as_parser_base(
            "The generated models do not check these rules of the schema, so they can accept values that the rules "
            f"refuse: {named}.{option if parser.data_model_type.SUPPORTS_SCHEMA_RUNTIME_VALIDATION else ''}",
            UserWarning,
            stacklevel=2,
        )


def tuple_unique_items_warning(parser: FinishHost, field: DataModelFieldBase) -> str | None:
    """Return a warning for a unique array written as a tuple, which --use-unique-items-as-set cannot make a set.

    Runtime schema validators check uniqueItems on tuples too, so nothing is left out with them.
    """
    if (
        not parser.use_tuple_for_closed_arrays
        or not parser.use_unique_items_as_set
        or parser.generate_schema_validators
        or not (tuples := unique_items_plan(field, keeps_tuples=True).tuples)
    ):
        return None
    return field._generated_without_constraints(
        f"--use-unique-items-as-set writes a uniqueItems array as a set, which would lose the positions of "
        f"{', '.join(tuple_type.type_hint for tuple_type in tuples)}",
        len(tuples),
    )


def alias_loop_failure(data_model_type: type[DataModel]) -> str | None:
    """Return what fails on a model that reaches a type alias of a looping ``$ref`` chain in ``data_model_type`` output.

    Pydantic builds the model and msgspec decodes it; None when nothing reads its annotations.
    """
    if data_model_type._READ_BY_PYDANTIC:
        return "Pydantic cannot build"
    if _read_by_msgspec(data_model_type):
        return "msgspec cannot decode"
    return None


def _loop_error(
    model: DataModel, cycle: Sequence[DataModel], failure: str, folded: Mapping[str, tuple[tuple[str, str], ...]]
) -> Error:
    """Return the error for a model that uses a ``$ref`` chain looping back without reaching a schema.

    The chain names the definitions parsed as their ``$ref`` alone that each member took in (``folded``) after it.
    """
    members = [link for member in cycle for link in ((member.class_name, member.path), *folded.get(member.path, ()))]
    chain = " -> ".join(f"{name} ({redact_reference(path)})" for name, path in (*members, members[0]))
    return Error(
        f"{model.class_name} uses a $ref chain that loops back without reaching a schema, which {failure}: {chain}"
    )


def _evaluated_data_types(model: DataModel, *, evaluates_annotations: bool) -> Iterator[DataType]:
    """Yield the data types that the statements defining a model evaluate as the module runs.

    Where ``definition_reads`` reads the fields of the model (row ``legacy-evaluated-without-root-model``), they are
    every type of the model, its bases included. Only Pydantic and msgspec output reaches this check
    (``alias_loop_failure``), and there a definition reads the model's own fields or none: the subset a functional
    TypedDict evaluates never comes here.
    """
    if (
        definition_reads(model, row="legacy-evaluated-without-root-model", evaluates_annotations=evaluates_annotations)
        is not None
    ):
        yield from model.all_data_types


def _alias_reached_types(
    data_types: Iterable[DataType], follows: Callable[[DataType], bool] = lambda _: True
) -> Iterator[tuple[DataType, object]]:
    """Yield the types of ``data_types`` and of the type aliases they name, last first, each with the model it names.

    A type that ``follows`` gives a model it names the first time the walk meets that model, else ``None``; the types
    of a type alias it gives so (``DataModel.all_data_types``) are read next, so an alias is read once, through
    other aliases or not. The order is that of a stack, which decides the first failure a check reports.
    """
    pending = [*data_types]
    seen: set[int] = set()
    while pending:
        data_type = pending.pop()
        source = None
        if follows(data_type) and (reference := data_type.reference) is not None and id(reference.source) not in seen:
            seen.add(id(source := reference.source))
        yield data_type, source
        if isinstance(source, TypeAliasBase):
            pending.extend(source.all_data_types)


def reject_alias_cycles_without_schema(
    parser: FinishHost, contexts: Sequence[ModuleContextView], *, evaluates_annotations: bool
) -> None:
    """Reject output that Pydantic builds, msgspec decodes or Python imports when it names a looping ``$ref`` chain.

    Such a chain never reaches a schema. Its type aliases only name each other: Pydantic cannot build a type alias
    whose whole value is the next alias of such a cycle (``circular-reference-schema``), and msgspec resolves such an
    alias to a string naming the next one, which it cannot decode. A root model whose root names the model itself has
    no type either: deduplication dropped it while its users still name it (``_self_named_root_models``). A class
    whose fields reach one, directly or through type aliases, could never be built or decode a value. Aliases that no
    class reaches keep their output, unless the module evaluates the name of a dropped root model as it runs, in an
    alias or, with ``evaluates_annotations``, in a class: it then fails to import. Output that nothing builds from its
    annotations has no such user left, as ``type_users_of_looping_ref_chains_by_any`` typed them ``Any``.
    """
    self_named_models = parser._self_named_root_models
    self_named = {id(model): (model,) for model in self_named_models}
    models = _context_models(contexts)
    if (failure := alias_loop_failure(parser.data_model_type)) is not None and (
        cycles := alias_loops(models, self_named_models)
    ):
        for model in models:
            if isinstance(model, TypeAliasBase):
                continue
            for _, source in _alias_reached_types(model.all_data_types):
                if source is not None and (cycle := cycles.get(id(source))) is not None:
                    raise _loop_error(model, cycle, failure, parser._folded_ref_chains)
    if not self_named:
        return
    for model in models:
        for data_type in _evaluated_data_types(model, evaluates_annotations=evaluates_annotations):
            if (reference := data_type.reference) is not None and (cycle := self_named.get(id(reference.source))):
                raise _loop_error(
                    model,
                    cycle,
                    "Python cannot evaluate as the module runs",
                    parser._folded_ref_chains,
                )


_PYDANTIC_ALIAS_ARGUMENTS: Final[Mapping[str, str]] = {
    "alias": "alias",
    "validation_alias": "validation alias",
    "serialization_alias": "serialization alias",
}
"""What each alias argument of ``Field()`` is, as the message names it."""


def _pydantic_read_aliases(field: DataModelFieldBase) -> Iterator[tuple[str, str]]:
    """Yield each alias the field's ``Field()`` call writes, which Pydantic reads, with what it is.

    They are the arguments of the frozen render plan: an alias ``--use-serialization-alias`` writes as the serialization
    alias, or replaces by the one ``--serialization-aliases`` gives, is no alias Pydantic reads. ``validation_alias``
    writes the ``AliasChoices`` of the field's validation aliases.
    """
    plan = field._render_plan()
    for call in (plan.call, plan.annotated_call):
        for argument in () if call is None else call.kwargs:
            if (kind := _PYDANTIC_ALIAS_ARGUMENTS.get(argument.name)) is None:
                continue
            if argument.name == "validation_alias":
                yield from ((kind, alias) for alias in field.validation_aliases or ())
            else:
                yield kind, cast("str", argument.value)


def _lone_surrogate_held(model: DataModel, field: DataModelFieldBase) -> tuple[str, str] | None:
    """Return the first text of a field that Pydantic reads as UTF-8 and that holds a lone surrogate, and its location.

    The texts are the aliases the field's ``Field()`` call writes (``_pydantic_read_aliases``), the str values of its
    ``Literal`` types and the str values of the enums its types validate as classes, read through the type aliases they
    name; a ``Literal`` of enum members holds the members, not their values. The text is written as the message writes
    it (its ``repr``, after what it is), and the location as the message names it: that of the type that holds the
    value, else of the field, else of the model; an enum's own.
    """
    origin = None if (built := field_origin_of(field)) is None else built.location
    if held := next(
        ((kind, alias) for kind, alias in _pydantic_read_aliases(field) if holds_lone_surrogate(alias)), None
    ):
        return f"its {held[0]} {stable_repr(held[1])}", named_schema_location(origin, model.reference)
    if (
        _is_plain_leaf(root := field.data_type)
        and not root.literals
        and ((ref := root.reference) is None or not isinstance(ref.source, (Enum, TypeAliasBase)))
    ):
        return None
    for data_type, source in _alias_reached_types(
        root.all_data_types, lambda data_type: not data_type.enum_member_literals
    ):
        if value := next((v for v in data_type.literals if isinstance(v, str) and holds_lone_surrogate(v)), None):
            location = type_origin_of(data_type) or origin
            return f"the Literal value {stable_repr(value)}", named_schema_location(location, model.reference)
        if isinstance(source, Enum):
            values = (get_raw_enum_member_value(member.default) for member in source.fields)
            if value := next((v for v in values if isinstance(v, str) and holds_lone_surrogate(v)), None):
                return (
                    f"the value {stable_repr(value)} of the enum {source.class_name}",
                    named_schema_location(None, source.reference),
                )
    return None


def reject_lone_surrogates_pydantic_reads(parser: FinishHost, contexts: Sequence[ModuleContextView]) -> None:
    """Refuse output whose Pydantic models hold a lone surrogate in a text that Pydantic reads as UTF-8.

    pydantic-core cannot build the validator or serializer of such a text, so the module would fail to import: an
    alias of a field (``AliasChoices`` too), a str value of a ``Literal``, and a str value of an enum that a type
    validates as a class (``_lone_surrogate_held``). The module writes each text as its escape, which keeps it; an enum
    or a type alias that no model reaches, and a text Pydantic stores as it is (a description, a default), keep their
    output. The error names the field and the schema location of the text.
    """
    for model in _context_models(contexts):
        if not model._READ_BY_PYDANTIC:
            continue
        for field in model.fields:
            if not field.is_class_var and (held := _lone_surrogate_held(model, field)) is not None:
                text, location = held
                msg = (
                    f"Pydantic cannot build {site_display_name(parser, model, field)}: {text} at {location} holds a "
                    "lone surrogate, which no Pydantic validator holds, so the module would fail to import. Remove the "
                    "lone surrogate from the schema or use another --output-model-type."
                )
                raise Error(msg)


def reject_python_regex_untrusted_input(parser: FinishHost, contexts: Sequence[ModuleContextView]) -> None:
    """Refuse, under ``--untrusted-input``, Pydantic output that would match a pattern with Python's ``re``.

    Python's ``re`` backtracks, so one payload can make a match take exponential time; Pydantic's default engine
    matches in linear time. Each model names the patterns it matches with Python's ``re``
    (``patterns_matched_with_python_re``), read after the last writer of the engine facts: a pattern that needs the
    engine (a lookaround, a backreference, a repetition the default engine cannot compile, a lone surrogate), one dcg
    combines with lookaheads (``allOf``, XML Schema facets), and one the caller's config runs on it. The error names
    the first pattern, its field and the schema location of the schema that holds it.
    """
    sites: dict[str, tuple[str, str]] = {}
    for model in _context_models(contexts):
        for pattern, field, data_type in model.patterns_matched_with_python_re():
            owner = model if field is None or field.parent is None else field.parent
            origin = None if field is None or (built := field_origin_of(field)) is None else built.location
            location = (None if data_type is None else type_origin_of(data_type)) or origin
            sites.setdefault(
                pattern,
                (
                    owner.class_name if field is None else site_display_name(parser, owner, field),
                    named_schema_location(location, owner.reference),
                ),
            )
    if not sites:
        return
    (pattern, (site, location)), *others = sites.items()
    also = f" {counted(len(others), 'other pattern')} would run on it too." if others else ""
    msg = (
        f"pattern {stable_repr(pattern)} of {site} at {location} is refused under --untrusted-input: it would run on "
        "Python's regex engine (python-re), which backtracks, so one payload could make validation take exponential "
        f"time.{also} Remove the pattern from the schema, or generate without --untrusted-input when the schema is "
        "trusted."
    )
    raise Error(msg)


def record_pydantic_floor(parser: FinishHost, contexts: Sequence[ModuleContextView]) -> None:
    """Record the Pydantic release that the emitted models need above the explicit target, for the generation.

    Every fact the constructs read is final here, after the last writer before rendering. A model or field owns
    each construct, named with its module when the parse writes more than one. Output that Pydantic does not
    build has no floor to state. The fields that write a ``bytes`` pattern Pydantic 2.14 refuses at import, as no
    config selects ``python-re`` for it (#6673), are recorded too. Without an explicit target there is no floor,
    so the constructs are collected only with one.
    """
    record = cast("PydanticFloors", _PYDANTIC_FLOORS.get())
    if not parser.data_model_type._READ_BY_PYDANTIC:
        record.record(parser, None, ())
        return
    target = parser.target_pydantic_version
    used: list[tuple[PydanticConstruct, str]] = []
    refused: list[str] = []
    for ctx in contexts:
        prefix = f"{module_name}." if len(contexts) > 1 and (module_name := dotted_module(ctx.module)) else ""
        for model in ctx.models:
            owner = f"{prefix}{model.class_name}"
            names_fields = not model.IS_ROOT_MODEL and not model.IS_ALIAS
            if target is not None:
                used.extend(
                    (construct, owner if field_name is None else f"{owner}.{field_name}")
                    for construct, field_name in model._pydantic_constructs()
                )
            if not model._builds_patterns_with_python_engine():
                refused.extend(
                    f"{owner}.{field.name}" if names_fields else owner
                    for field in model.fields
                    if field._writes_bytes_pattern_rust_rejects()
                )
    record.record(parser, None if target is None else pydantic_floor(target, used), tuple(dict.fromkeys(refused)))


def warn_about_variant_discriminator_tags(parser: FinishHost) -> None:
    for recorded in parser._tag_plan.first_tags.values():
        for message in recorded.warning_messages():
            warn_as_parser_base(message, UserWarning, stacklevel=2)


def warn_about_unmatched_type_override_keys(parser: FinishHost) -> None:
    """Report the ``--type-overrides`` keys that no lookup found, once every lookup has compared its names.

    The last lookups are those of the module passes (L5) and of render preparation, so the keys are final here. A
    parse of a generation run records the warning (``PydanticFloors``), which the run emits for the parse it keeps
    (``_generation.py:_parse_generation_run``); a parse outside one warns.
    """
    if (lookups := parser._type_override_lookups) is None or not (
        unmatched := sorted(set(parser.type_overrides) - lookups.found)
    ):
        return
    listed = ", ".join(
        f"{stable_repr(key)} (did you mean {stable_repr(closest)}?)"
        if (closest := closest_type_override_key(key, lookups)) is not None
        else stable_repr(key)
        for key in unmatched
    )
    message = f"--type-overrides: {counted(len(unmatched), 'key')} matched no generated model or field: {listed}"
    if (record := _PYDANTIC_FLOORS.get()) is None:
        report_unmatched_type_override_keys(message)
    else:
        record.record_unmatched_type_override_keys(parser, message)


def warn_about_msgspec_decoding(  # noqa: PLR0912
    parser: FinishHost,
    contexts: Sequence[ModuleContextView],
    merged_str_like_unions: Sequence[tuple[DataModel, DataModelFieldBase, Sequence[DataType]]] = (),
) -> None:
    """Warn once per union and enum of msgspec output that msgspec refuses to decode.

    A field whose ``Literal``, or union of ``Literal`` members, holds both bytes and str values, which no msgspec type
    holds, is refused instead (``_refuse_msgspec_bytes_and_str_literal``). Each field whose str-like union members
    ``--merge-msgspec-str-like-union-members`` wrote as one ``str`` (``merged_str_like_unions``, from the decision
    phase) is warned about first, naming the members it lost.
    """
    for merged_model, merged_field, members in merged_str_like_unions:
        warn_as_parser_base(
            merged_str_like_union_message(
                site_display_name(parser, merged_model, merged_field),
                [*dict.fromkeys(member.type_hint for member in members)],
            ),
            UserWarning,
            stacklevel=2,
        )
    from datamodel_code_generator.model.union import _DataTypeUnionBase  # noqa: PLC0415

    models = _context_models(contexts)
    named = {model.class_name: model for model in models}
    literal_enum_ids = parser._literal_under_all_enum_reference_ids
    union_decisions = parser._tag_plan.unions
    for model in models:
        if isinstance(model, Enum):
            for message in filter(
                None,
                (
                    None if parser.use_msgspec_nullable_enum_alias else _msgspec_null_enum_message(model),
                    _msgspec_mixed_enum_message(
                        model, literal_under_all=model_key_of(model.reference) in literal_enum_ids
                    ),
                    _msgspec_wide_int_enum_message(model),
                ),
            ):
                warn_as_parser_base(message, UserWarning, stacklevel=2)
            continue
        if isinstance(model, _DataTypeUnionBase):
            structs = tagged_structs(named.get(field.name) for field in model.fields)
            if (refusal := _msgspec_refused_structs(structs))[0]:
                warn_as_parser_base(
                    _msgspec_union_message(model.class_name, refusal, discriminated=False), UserWarning, stacklevel=2
                )
            continue
        for field in model.fields:
            if field.is_class_var:
                continue
            _refuse_msgspec_bytes_and_str_literal(parser, model, field)
            member = _literal_member(field.data_type)
            discriminated = bool(field.extras.get("discriminator"))
            nested = [*field.data_type.all_data_types][::-1]
            refusal, clashes, kind_clashes = _msgspec_field_refusals(parser, nested)
            decision = union_decisions.get(id(field))
            refused = bool(refusal[0]) and (
                refusal[1] is not None
                or not parser.use_msgspec_tagged_unions
                or decision is None
                or decision.untagged_by_option is None
            )
            wide = _msgspec_wide_int(chain.from_iterable(data_type.literals for data_type in nested))
            if member is None and not refused and not clashes and not kind_clashes and wide is None:
                continue
            name = site_display_name(parser, model, field)
            if member is not None:
                warn_as_parser_base(_msgspec_literal_member_message(name, member), UserWarning, stacklevel=2)
            if refused:
                warn_as_parser_base(
                    _msgspec_union_message(
                        name,
                        refusal,
                        discriminated=discriminated,
                        option_failure=_tagged_unions_failure(refusal[0], union_decisions, decision)
                        if discriminated
                        else None,
                    ),
                    UserWarning,
                    stacklevel=2,
                )
            for clash in clashes.values():
                warn_as_parser_base(_msgspec_enum_union_message(name, clash), UserWarning, stacklevel=2)
            for kind_clash in kind_clashes.values():
                warn_as_parser_base(_msgspec_kind_union_message(name, kind_clash), UserWarning, stacklevel=2)
            if wide is not None:
                warn_as_parser_base(
                    f"msgspec cannot decode {name}: its Literal value {wide} {_BEYOND_MSGSPEC_INTS}.",
                    UserWarning,
                    stacklevel=2,
                )
    for message in _msgspec_recursive_alias_messages(models):
        warn_as_parser_base(message, UserWarning, stacklevel=2)
    if message := _msgspec_backport_alias_message(models):
        warn_as_parser_base(message, UserWarning, stacklevel=2)


def _msgspec_backport_alias_message(models: Iterable[DataModel]) -> str | None:
    """Describe the type aliases written as ``typing_extensions.TypeAliasType``, which msgspec may not decode.

    msgspec decodes only ``typing.TypeAliasType``: Python 3.10 and 3.11 have none, and typing_extensions 4.13 and later
    write a class of their own before Python 3.15. A target of Python 3.12 or later writes ``type`` statements instead.
    """
    if not (names := [model.class_name for model in models if IMPORT_TYPE_ALIAS_TYPE in model.imports]):
        return None
    aliases = (
        f"type alias {names[0]}, or a type that uses it: it is"
        if len(names) == 1
        else f"type aliases {', '.join(names)}, or a type that uses them: they are"
    )
    return (
        f"msgspec may not decode the {aliases} written as typing_extensions.TypeAliasType, while msgspec decodes only "
        "typing.TypeAliasType, which Python 3.10 and 3.11 lack and which typing_extensions 4.13 and later replace with "
        "a class of their own before Python 3.15; --target-python-version 3.12 writes type statements instead, which "
        "msgspec decodes."
    )


def _names_written_as_text(models: Iterable[DataModel]) -> set[str]:
    """Return the names that the types of the models write as text: those of the types that name no model.

    A dotted name binds its first name where it is written (``ipaddress`` of ``ipaddress.IPv4Address``).
    """
    from datamodel_code_generator._python_type_annotation import iter_python_type_expr_head_names  # noqa: PLC0415

    names: set[str] = set()
    for model in models:
        for data_type in _named_data_types(model):
            if data_type.reference is not None:
                continue
            if data_type.python_type:
                names.update(iter_python_type_expr_head_names(data_type.python_type.expression))
            elif data_type.type:
                names.add(data_type.type.partition(".")[0])
    return names


def _imported_names(models: Sequence[DataModel], imports: Imports, shared_names: frozenset[str]) -> set[str]:
    """Return the names the imports of a module bind that a class of the module may not take.

    The imports every module writes (``shared_names``) count only where a type of the module writes the name as text.
    """
    imported_names = {
        imports.alias[from_][i] if i in imports.alias[from_] and i != imports.alias[from_][i] else i
        for from_, import_ in imports.items()
        for i in import_
    }
    if shared_names and (shadowed := shared_names.intersection(model.class_name for model in models)):
        imported_names.update(shadowed.intersection(_names_written_as_text(models)))
    return imported_names


def import_names_class(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> bool:
    """Tell whether a class of a module takes a name the module imports, which ``change_imported_model_name`` reads."""
    shared_names = shared_import_bindings(parser.imports)
    return any(
        not _imported_names(ctx.models, ctx.imports, shared_names).isdisjoint(model.class_name for model in ctx.models)
        for ctx in state.contexts
    )


def bind_module_field_names(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    if not import_names_class(parser, state):
        return
    for ctx in state.contexts:
        _bind_module_field_names(
            ctx.models,
            ctx.imports,
            parser.imports,
            parser._import_ledger,
            parser.target_python_version.version_key,
        )


def change_imported_model_name(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    """Rename the local models that an import of their module shadows; remember whether any was renamed.

    The imports every module writes (``--additional-imports``) shadow a model that a type of the module writes by
    their name as text (``x-python-type``); one that no type of the module writes keeps the model's name.
    """
    shared_names = shared_import_bindings(parser.imports)
    for ctx in state.contexts:
        models, imports = ctx.models, ctx.imports
        imported_names = _imported_names(models, imports, shared_names)
        for model in models:
            if model.class_name not in imported_names:
                continue
            if model.class_name == IMPORT_LITERAL.import_ and alias_reused_variant_literal(parser, models, imports):
                continue

            keep_off_shared_bindings(ctx.scoped_model_resolver, parser.imports)
            parser._graph_builder.rename_model(
                model,
                reference_name=parser._import_ledger.add_name(
                    imports,
                    ctx.scoped_model_resolver,
                    get_special_path("imported_name", model.path.split("/")),
                    model.reference.name,
                    class_name=True,
                    unique=True,
                ).name,
                scheme="imported-name",
            )
            state.renamed_models = True


def alias_reused_variant_literal(parser: ImportsHost[Any], models: list[DataModel], imports: Imports) -> bool:
    """Import ``typing.Literal`` under an alias when only the tags of unions with reused variants need it.

    Such unions were left untagged before, so a model named ``Literal`` kept its name, which importers rely on.
    The alias takes no name that the module binds or its class decorators name, additional imports included.
    """
    tag_fields = parser._tag_plan.reused_tag_fields
    fields = [field for model in models for field in model.fields]
    annotated = [field for field in fields if tag_fields.get(id(field)) is field]
    bindings = dict(_import_bindings(imports))
    if (
        not annotated
        or [key for key, binding in bindings.items() if binding == IMPORT_LITERAL.import_]
        != [_import_key(IMPORT_LITERAL)]
        or any(IMPORT_LITERAL in field.imports for field in fields if tag_fields.get(id(field)) is not field)
    ):
        return False
    reserved_names = _alias_reserved_names(
        models,
        imports,
        parser.imports,
        also=(
            name
            for model in models
            for decorator in model.decorators
            for name in _string_or_identifier_pattern(decorator, parser.target_python_version).findall(decorator)
            if name
        ),
    )
    aliased_import = Import(
        from_=IMPORT_LITERAL.from_,
        import_=IMPORT_LITERAL.import_,
        alias=_reserve_import_alias(IMPORT_LITERAL.import_, reserved_names),
    )
    parser._import_ledger.apply_alias(imports, aliased_import, _REUSED_VARIANT_LITERAL)
    for field in annotated:
        for data_type in field.data_type.all_data_types:
            data_type._set_literal_import(aliased_import)
        field.invalidate_semantic_caches()
    return True


def snapshot_model_imports(state: _FinalizeState[Any]) -> None:
    """Collect the imports of every model once, reading the plans row ``legacy.L-NF`` keeps for imports."""
    with cast("RenderReady", RENDER_READY.get()).import_view():
        state.model_imports = {model: model.imports for ctx in state.contexts for model in ctx.models}


def append_model_imports(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    for ctx in state.contexts:
        for model in ctx.models:
            parser._import_ledger.append(
                ctx.imports, state.model_imports[model], ImportProducer("model-imports-snapshot", model)
            )


def remove_unused_models(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    """Remove the unused models from their modules, and their imports from the module imports.

    A model leaves the output, and the store's emitted models, only when the list it leaves is the one its module
    writes; the list the module structure recorded may be an earlier one. A model that stays written keeps its imports;
    ``remove_unused_imports`` takes those no written model names.
    """
    builder = parser._graph_builder
    with cast("RenderReady", RENDER_READY.get()).import_view():
        for unused_model, module, models, written in unused_model_lists(parser, state):
            if unused_model in models:  # pragma: no branch
                builder.set_module_models(models, [m for m in models if m is not unused_model])
                if written:
                    parser._import_ledger.remove(
                        state.module_to_import[module],
                        state.model_imports.get(unused_model, unused_model.imports),
                        ImportProducer("unused-models", unused_model),
                    )
                    builder.retire_model(unused_model)


def validate_explicit_field_aliases(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    for ctx in state.contexts:
        for model in ctx.models:
            parser.model_resolver.validate_explicit_field_aliases(
                model.fields, parser.field_name_model_type, parser.target_python_version
            )


def remove_unused_imports(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    """Drop the imports no model uses, then import the names that only the written types hold.

    A dataclass field leaves the ``Annotated`` of its type out where it assigns its metadata; Pydantic reads no class
    variable or ``init_var`` field. The model of a msgspec alias takes the ``UnsetType`` and ``Union`` it writes around
    its type only here: classes named like an import of a model take other names, and a released class keeps its name.
    A name that a class, the header or a shared import binds is left as it is, and so is a class or alias that a custom
    template writes: the template may write the import itself.
    """
    ledger = parser._import_ledger
    name = IMPORT_ANNOTATED.import_
    shared = shared_import_bindings(parser.imports)
    header_binds = parser.run_context.header_may_bind_annotated
    bound = header_binds or name in shared
    alias_imports = [
        import_
        for import_ in (IMPORT_UNION, IMPORT_MSGSPEC_UNSETTYPE)
        if not header_binds and _read_by_msgspec(parser.data_model_type) and import_.import_ not in shared
    ]
    for ctx in state.contexts:
        used_names = parser._collect_used_names_from_models(ctx.models, state.model_imports)
        ledger.remove_unused(ctx.imports, used_names, _REMOVE_UNUSED)
        models = [
            model
            for model in ctx.models
            if not bound
            and model.USES_DATACLASS_ARGUMENTS
            and model.template_file_path.as_posix() == model.TEMPLATE_FILE_PATH
        ]
        if (
            models
            and name not in _iter_import_bindings(ledger.rendered(ctx.imports))
            and any(
                IMPORT_ANNOTATED in collect_field_imports(field, needs_annotated=field.annotated is not None)
                and _bare_loads_of(field.annotated or field.type_hint, (name,))
                for model in models
                for field in _class_body_fields(model)
                if field.use_annotated and not (field.is_class_var or field.extras.get("init_var"))
            )
        ):
            ledger.append(ctx.imports, IMPORT_ANNOTATED, _REMOVE_UNUSED)
        if not alias_imports:
            continue
        taken = {binding: key for key, binding in _import_bindings(ctx.imports)}
        taken |= dict.fromkeys(model.class_name for model in ctx.models)
        free = {i.import_: i for i in alias_imports if taken.get(i.import_, _import_key(i)) == _import_key(i)}
        for model in ctx.models:
            if model.IS_ALIAS and model.template_file_path.as_posix() == model.TEMPLATE_FILE_PATH:
                loads = {
                    name
                    for field in model.fields
                    if (text := field.annotated) and any(name in text for name in free)
                    for name in _bare_loads_of(text, free)
                }
                for name in sorted(loads):
                    parser._graph_builder.add_model_import(model, free[name])
                    ledger.append(ctx.imports, free[name], _REMOVE_UNUSED)


def resolve_module_import_conflicts(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    for ctx in state.contexts:
        with parser._import_ledger.external(ctx.imports, _IMPORT_CONFLICTS):
            parser.data_model_type.resolve_module_import_conflicts(ctx.models, state.model_imports, ctx.imports)


def _rebind_import(
    parser: ImportsHost[Any],
    ctx: ModuleContextView,
    binding: str,
    reference: Reference,
    import_key: _ImportKey,
    *,
    held_by: Literal["builtin", "submodule"],
    producer: ImportProducer,
) -> str:
    """Give the import ``import_key``, which loses its name ``binding``, the name the module's resolver gives next.

    The import releases ``binding`` to what keeps it (``held_by``: the builtin, a package's submodule), then takes the
    name the resolver gives ``reference`` (``list_1``) as its alias, which is returned.
    """
    imports, resolver, ledger = ctx.imports, ctx.scoped_model_resolver, parser._import_ledger
    ledger.release_names(imports, resolver, {binding})
    ledger.add_name(imports, resolver, get_special_path(held_by, [binding]), binding)
    alias = ledger.add_name(imports, resolver, [reference.path], reference.original_name).name
    from_, import_ = import_key
    ledger.apply_alias(imports, Import(from_=from_, import_=import_, alias=alias), producer)
    return alias


def _rebind_users(
    parser: ImportsHost[Any],
    ctx: ModuleContextView,
    held: Mapping[str, Reference],
    users: Mapping[str, tuple[_ImportKey, Sequence[DataType]]],
    *,
    held_by: Literal["builtin", "submodule"],
    producer: ImportProducer,
) -> None:
    """Give each import that loses its name the name the module's resolver gives next, and rename the types using it.

    ``users`` holds, by the name each import loses (``_rebind_import``), the import and the types that name a model
    through it, in the order they are renamed; the names are taken in sorted order. A type writes the new name in place
    of the old one before the rest of its expression (``list_1.Pop``), and the enum members of the defaults follow
    (``_follow_renamed_enum_references``).
    """
    renamed: list[DataType] = []
    for binding, (import_key, data_types) in sorted(users.items()):
        alias = _rebind_import(parser, ctx, binding, held[binding], import_key, held_by=held_by, producer=producer)
        for data_type in data_types:
            parser._graph_builder.name_reference(data_type, alias + (data_type.alias or binding)[len(binding) :])
            renamed.append(data_type)
    _follow_renamed_enum_references(parser, ctx.models, renamed)


def _module_binding(expression: str | None) -> str | None:
    """Return the module binding of an expression ``<binding>.<Class>``, or None for another expression."""
    return expression.partition(".")[0] if expression and "." in expression else None


def _written_reference(data_type: DataType) -> tuple[Reference, str | None] | None:
    """Return the model a type names and the expression it writes for it, or None for a type that names none.

    A reference names its model by its alias (``annotations.Item``), and an enum member literal its enum by the class
    its members are written with (``annotations.Kind``), unless the literal is written as an alias.
    """
    if (reference := data_type.reference) is not None:
        return reference, data_type.alias
    if (
        (reference := data_type._enum_member_literal_reference) is None
        or not (literals := data_type.enum_member_literals)
        or data_type.alias
    ):
        return None
    return reference, literals[0][0]


def _follow_renamed_enum_references(
    parser: ImportsHost[Any], models: Iterable[DataModel], renamed: Iterable[DataType]
) -> None:
    """Write the enum members in the defaults of ``models`` by the new expression of their renamed enum types.

    ``set_default_enum_member`` runs before the imports are named anew and writes a member by the expression its type
    names the enum by then, so a default would keep naming the import that was renamed.
    """
    aliases = {
        id(source): written[1]
        for data_type in renamed
        if (written := _written_reference(data_type)) is not None and isinstance(source := written[0].source, Enum)
    }
    if not aliases:
        return
    for model in models:
        for field in model.fields:
            for value in field.default if isinstance(field.default, list) else [field.default]:
                if isinstance(value, Member) and id(value.enum) in aliases:
                    parser._graph_builder.name_enum_member(field, value, aliases[id(value.enum)])


def _alias_builtin_shadowing_module_imports(parser: ImportsHost[Any], ctx: ModuleContextView) -> None:
    """Alias the module imports named like a builtin that the module also writes bare, e.g. ``list[str]``.

    ``from . import list``, which names the models of the module ``list`` (``list.Pop``), hides the builtin from the
    whole module. Such an import takes the name the module's resolver gives it once the builtin holds its own name
    (``list_1``), as module imports whose names clash with other names do, and every ``list.X`` the module writes
    follows. A name is a builtin by the static table of the target, and the module writes it bare when a rendered model
    names it other than as the module of an attribute, a store or a name a function of a custom template binds included
    (row ``legacy-flat-bare-loads``). The class of an enum member literal is written before
    (``import_enum_member_literal_classes``), so a binding it names keeps its name. A package's own submodule keeps its
    name too: importing it binds the name in the package whatever the import is named. An import of the builtin itself
    (``--type-overrides`` with ``builtins.list``) is the name's own binding, not the module import that hides it.
    """
    target = parser.target_python_version.version_key
    if not (
        imported := {
            binding: key
            for key, binding in _import_bindings(ctx.imports)
            if key[0] != "builtins" and is_builtin_type_name(binding, target)
        }
    ):
        return
    references = [
        data_type for model in ctx.models for data_type in _named_data_types(model) if data_type.reference is not None
    ]
    if not (
        bindings := {
            binding
            for data_type in references
            if (binding := _module_binding(data_type.alias)) is not None and is_builtin_type_name(binding, target)
        }
    ):
        return
    bindings.difference_update(
        _module_binding(enum_class)
        for model in ctx.models
        for data_type in model.all_data_types
        for enum_class, _ in data_type.enum_member_literals
    )
    resolver = ctx.scoped_model_resolver
    held = {reference.name: reference for reference in resolver.references.values()}
    if not (
        shadowing := {
            binding
            for binding in bindings
            if binding in imported
            and binding in held
            and not (
                _written_package(ctx, treat_dot_as_module=parser.treat_dot_as_module) is not None
                and imported[binding][0] == "."
            )
        }
    ):
        return
    keep_off_shared_bindings(resolver, parser.imports)
    written = {
        name
        for model in ctx.models
        for name in _bare_loads_of(model.render(), shadowing, rule="legacy-flat-bare-loads")
    }
    users: dict[str, dict[int, DataType]] = {binding: {} for binding in written}
    for data_type in references:
        if (binding := _module_binding(data_type.alias)) in users:
            users[binding][id(data_type)] = data_type
    _rebind_users(
        parser,
        ctx,
        held,
        {binding: (imported[binding], (*by_id.values(),)) for binding, by_id in users.items()},
        held_by="builtin",
        producer=_BUILTIN_MODULE_BINDINGS,
    )


def alias_builtin_shadowing_module_imports(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    for ctx in state.contexts:
        _alias_builtin_shadowing_module_imports(parser, ctx)


def _package_submodule_names(
    contexts: Iterable[ModuleContextView],
    forwarder_modules: Collection[ModulePath],
    *,
    treat_dot_as_module: bool | None,
) -> dict[ModulePath, set[str]]:
    """Return the names of the written submodules of each package, by the package's path in the written layout.

    Importing a submodule, from any module, binds its name in its package.
    """
    names: dict[ModulePath, set[str]] = {}
    for ctx in contexts:
        if not (ctx.models or ctx.is_init or ctx.module_key in forwarder_modules):
            continue
        packages = module_parts(written_path(ctx.module, treat_dot_as_module=treat_dot_as_module))
        for depth in range(len(packages)):
            names.setdefault(packages[:depth], set()).add(packages[depth])
    return names


def _alias_imports_hidden_by_submodules(
    parser: ImportsHost[Any], ctx: ModuleContextView, submodule_names: Collection[str]
) -> None:
    """Give the imports of models a new name where a package's submodules bind the name they import them by.

    ``pkg/Warning.py`` binds ``Warning`` in ``pkg/__init__.py`` once anything imports it, whatever the import is named,
    so a model the package imports by that name (``from ..other import Warning``) or a module it imports under it
    would name the submodule. The submodule keeps the name, as the builtin does for a module import named like it
    (``_alias_builtin_shadowing_module_imports``), and the import takes the name the module's resolver gives it next
    (``Warning_1``), which every use of the model follows. An import of the submodule itself keeps its name, and so
    does that of a model named like its submodule (``from .A import A``), which binds the name once the submodule is
    loaded.
    """
    imports, resolver = ctx.imports, ctx.scoped_model_resolver
    held = {reference.name: reference for reference in resolver.references.values()}
    users: dict[str, list[tuple[DataType, _ImportKey]]] = {}
    for model in ctx.models:
        for data_type in _named_data_types(model):
            if (
                (reference := data_type.reference) is None
                or (import_ := imports.reference_paths.get(reference.path)) is None
                or (binding := imports.get_effective_name(import_.from_, import_.import_)) not in submodule_names
                or binding not in held
                or _import_key(import_) in {(".", binding), (f".{binding}", binding)}
            ):
                continue
            users.setdefault(binding, []).append((data_type, _import_key(import_)))
    if users:
        keep_off_shared_bindings(resolver, parser.imports)
    _rebind_users(
        parser,
        ctx,
        held,
        {
            binding: (binding_users[0][1], [data_type for data_type, _ in binding_users])
            for binding, binding_users in users.items()
        },
        held_by="submodule",
        producer=_SUBMODULE_IMPORT_BINDINGS,
    )


def _alias_builtins_hidden_by_submodules(
    parser: ImportsHost[Any], ctx: ModuleContextView, submodule_names: Collection[str]
) -> None:
    """Import the builtins that a package's submodules hide, and that the package writes bare, under aliases.

    ``app/list.py`` binds ``list`` in ``app/__init__.py`` once anything imports it, whatever the import is named, so
    ``list[str]`` there would subscript the module. The package imports the builtin as ``list_aliased``, the alias
    form of field-name bindings, and every bare ``list`` its models and module code write follows; ``list.Pop``
    names the submodule and keeps its name. A builtin is a name of the static table of the target, and the output
    writes a bare load of one for nothing but the builtin, unless the package defines a class of that name
    (``Warning`` beside ``app/Warning.py``), which the load names.
    """
    target = parser.target_python_version.version_key
    class_names = {model.class_name for model in ctx.models}
    if not (hidden := {name for name in submodule_names if is_builtin_type_name(name, target)}.difference(class_names)):
        return
    loads = {model: found for model in ctx.models if (found := _bare_loads_of(model.render(), hidden))}
    module_code = parser.data_model_type.render_module_code(ctx.models)
    if not (written := {name for found in loads.values() for name in found} | _bare_loads_of(module_code, hidden)):
        return
    bindings = _reserved_aliases(ctx, parser.imports, sorted(written), also=submodule_names)
    parser._import_ledger.append(
        ctx.imports,
        [Import(from_="builtins", import_=name, alias=alias) for name, alias in bindings.items()],
        _BUILTIN_SUBMODULE_BINDINGS,
    )
    for model, found in loads.items():
        parser._graph_builder.bind_builtin_names(model, {name: bindings[name] for name in sorted(found)})


def alias_builtins_hidden_by_submodules(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    submodule_names = _package_submodule_names(
        state.contexts, state.forwarder_map, treat_dot_as_module=parser.treat_dot_as_module
    )
    for ctx in state.contexts:
        if (package := _written_package(ctx, treat_dot_as_module=parser.treat_dot_as_module)) is not None and (
            names := submodule_names.get(package)
        ):
            _alias_imports_hidden_by_submodules(parser, ctx, names)
            _alias_builtins_hidden_by_submodules(parser, ctx, names)


def builtin_name_bindings(ledger: ModuleImportLedger, imports: Imports) -> dict[str, str]:
    """Return the aliases that a module's bare names take where a submodule of its package hides them.

    ``alias_builtins_hidden_by_submodules`` imported the builtins under them, and ``import_models_of_hidden_submodules``
    aliased the imports (``_alias_imports_hidden_by_loaded_submodules``); the models of the module are bound to them
    as they are written (``bind_builtin_names``), and this is how the module code reads them.
    """
    return {
        import_.import_: cast("str", import_.alias)
        for entry in ledger.entries(imports)
        for import_ in (
            entry.operation.imports
            if entry.producer == _BUILTIN_SUBMODULE_BINDINGS and isinstance(entry.operation, Added)
            else (entry.operation.import_,)
            if entry.producer == _HIDDEN_SUBMODULE_IMPORT_BINDINGS and isinstance(entry.operation, Aliased)
            else ()
        )
    }


def submodules_hidden_by_packages(
    parser: ImportsHost[Any],
    contexts: Sequence[ModuleContextView],
    naming: ModuleNamesView,
    config: ParseConfigView,
    forwarder_map: ForwarderMap,
) -> dict[ModulePath, frozenset[tuple[str, ...]]]:
    """Return, by the file of each module, the modules it imports models from that their package hides from it.

    ``from pkg import annotations`` gives what ``pkg/__init__.py`` binds as ``annotations`` once it binds the name
    itself, not the submodule ``pkg.annotations``, which the import then never loads. The ``__init__.py`` of a package
    that writes models binds the names of its ``__future__`` imports (``annotations``) before every other line, its
    shared ones and on a target with native deferred annotations its own (``_writes_module_future_annotations``):
    those hide the submodule from every module. It defines its classes after its imports, so a class hides the
    submodule from every module but the ``__init__.py`` itself, and only where the ``__init__.py`` imports from the
    submodule, for a type or for the class of an enum member literal, or loads it as it runs (``init_loads``: an
    import, a module it imports, ``--all-exports-scope``): the submodule is then loaded before the class takes the
    name, and no later import of it replaces the class. A class that an import cycle merge moved into ``_internal``
    and the ``__init__.py`` re-exports binds the name alike (``_package_bindings``, of the models the internal module
    still defines), where the forwarder loads the submodule through the modules it re-exports from
    (``init_load_edges``), or where the refusal of such a class lets the output through because it reads the forwarder
    with the ``--all-exports-scope`` re-exports it does not write (``_class_named_like_submodule``, row
    ``legacy-forwarder-export-loads``): no module runs before the class then, so the submodule is hidden from every
    module. A module that the ``__init__.py`` loads as it runs reads the submodule under its name before
    the class exists, so a load of that kind hides it only from the other modules. A module names the hidden modules
    by their module names, as ``reference_import_target`` reads them. The forwarders are read before render adds to
    the forwarder of a module that a grown merge moved the names it imported before (``_released_name_imports``):
    such a forwarder loads only its internal module, and a submodule loaded through that module is below a package of
    the merge, which the growth merges too, so it writes no model a module could import from it. ``forwarder_map``
    holds the forwarders of the models that the internal modules still define (``_forward_defined_models``).
    """
    treat_dot_as_module, module_names = parser.treat_dot_as_module, naming.model_path_to_module_name

    def named_modules(models: Iterable[DataModel], *, literals: bool) -> set[tuple[str, ...]]:
        return {
            tuple(_get_data_type_target_full_name(data_type, reference, module_names).split(".")[:-1])
            for model in models
            for data_type in (model.all_data_types if literals else _named_data_types(model))
            if (reference := data_type._enum_member_literal_reference if literals else data_type.reference) is not None
        }

    shared_future = shared_future_bindings(parser.imports)
    inits = {
        path[:-1]: (ctx, frozenset(names))
        for path, ctx, names in _package_bindings(contexts, forwarder_map, treat_dot_as_module=treat_dot_as_module)
    }

    @cache
    def import_edges() -> dict[str, set[str]]:
        return init_load_edges(
            contexts, forwarder_map, treat_dot_as_module=treat_dot_as_module, all_exports_scope=config.all_exports_scope
        )

    @cache
    def kept_edges() -> dict[str, set[str]]:
        return init_load_edges(
            contexts,
            forwarder_map,
            treat_dot_as_module=treat_dot_as_module,
            all_exports_scope=config.all_exports_scope,
            row="legacy-forwarder-export-loads",
        )

    hidden: dict[ModulePath, tuple[set[tuple[str, ...]], set[tuple[str, ...]]]] = {}
    unloaded: dict[ModulePath, tuple[set[tuple[str, ...]], set[str]]] = {}
    for ctx in contexts:
        parts = module_parts(written_path(ctx.module, treat_dot_as_module=treat_dot_as_module))
        init, names = inits.get(package := parts[:-1], (None, frozenset()))
        if not (ctx.models and parts and init is not None):
            continue
        modules = {tuple(_get_model_module_name(model, module_names).split(".")) for model in ctx.models}
        if init.models and (
            parts[-1] in shared_future
            or (
                parts[-1] == IMPORT_ANNOTATIONS.import_
                and parser._writes_module_future_annotations(init.models, config)
            )
        ):
            for found in hidden.setdefault(package, (set(), set())):
                found.update(modules)
        elif parts[-1] in names:
            if any(
                is_within(named, module)
                for named in named_modules(init.models, literals=False) | named_modules(init.models, literals=True)
                for module in modules
            ):
                hidden.setdefault(package, (set(), set()))[1].update(modules)
            elif (loaded := init_loads(import_edges(), package, modules)) or init_loads(kept_edges(), package, modules):
                late = unloaded.setdefault(package, (set(), set()))
                late[0].update(modules)
                late[1].update(loaded)
    if not hidden and not unloaded:
        return {}
    result: dict[ModulePath, frozenset[tuple[str, ...]]] = {}
    for ctx in contexts:
        package = _written_package(ctx, treat_dot_as_module=treat_dot_as_module)
        modules = {
            module
            for hidden_package, (from_init, from_others) in hidden.items()
            for module in (from_init if hidden_package == package else from_others)
        }
        written = written_module_name(ctx.module, treat_dot_as_module=treat_dot_as_module)
        modules.update(
            module
            for (late_modules, late_loaded) in unloaded.values()
            if written not in late_loaded
            for module in late_modules
        )
        if modules:
            result[ctx.module] = frozenset(modules)
    return result


def modules_hidden_by_imports(
    imports: Imports, module_imports: Iterable[tuple[tuple[str, ...], str]]
) -> frozenset[tuple[str, ...]]:
    """Return the modules of ``module_imports`` whose binding an import of ``imports`` that names no model binds too.

    ``from . import BaseModel``, which names the models of the module ``BaseModel`` (``BaseModel.Thing``), and
    ``from pydantic import BaseModel`` bind one name, so the later of the two names what the module writes for both.
    ``module_imports`` holds each module that the module imports by a binding, by its module name, with that binding.
    The imports of models never share a name, as the module's resolver names them all.
    """
    models = {_import_key(import_) for import_ in imports.reference_paths.values()}
    bound = {binding for key, binding in _import_bindings(imports) if key not in models}
    return frozenset(module for module, binding in module_imports if binding in bound)


def _submodules_hidden_by_imports(
    contexts: Iterable[ModuleContextView], module_names: Mapping[str, str]
) -> dict[ModulePath, frozenset[tuple[str, ...]]]:
    """Return, by the file of each module, the modules it imports models from by a name another of its imports binds.

    A module named like an import that every module shares is imported from at once (``reference_import_target``),
    but the other imports of a module are final only now (``modules_hidden_by_imports``).
    """
    result: dict[ModulePath, frozenset[tuple[str, ...]]] = {}
    for ctx in contexts:
        if modules := modules_hidden_by_imports(
            ctx.imports,
            ((module, stale.binding_name) for *_, stale, module in _module_import_users(ctx, module_names)),
        ):
            result[ctx.module] = modules
    return result


def _module_import_users(
    ctx: ModuleContextView, module_names: Mapping[str, str]
) -> Iterator[tuple[DataModel, DataType, Reference, Import, tuple[str, ...]]]:
    """Yield the types of a module's models that name a model through the module import that binds its module.

    Each such type writes the binding of the import before its class name (``pets.Pet``, ``_written_reference``); it
    comes with its model, the model it names, the import and the parts of the dotted module the named model is in.
    """
    imports = ctx.imports
    if not imports.reference_paths:
        return
    for model in ctx.models:
        for data_type in _named_data_types(model):
            if (
                (written := _written_reference(data_type)) is not None
                and (stale := imports.reference_paths.get((reference := written[0]).path)) is not None
                and _module_binding(written[1]) == stale.binding_name
            ):
                yield (
                    model,
                    data_type,
                    reference,
                    stale,
                    tuple(_get_data_type_target_full_name(data_type, reference, module_names).split(".")[:-1]),
                )


def _loaded_modules(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> set[str]:
    """Return the dotted names of the modules that the written modules import or import from (``module_import_edges``).

    Under ``--all-exports-scope`` an ``__init__.py`` imports the modules it re-exports too.
    """
    edges = module_import_edges(
        state.contexts,
        treat_dot_as_module=parser.treat_dot_as_module,
        all_exports_scope=state.config.all_exports_scope,
    )
    return {target for targets in edges.values() for target in targets}


def _alias_imports_hidden_by_loaded_submodules(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    """Import under an alias what a package's ``__init__.py`` imports by the name of a submodule the output loads.

    Loading ``pkg/Any.py`` binds ``Any`` in ``pkg/__init__.py``, over what its ``from typing import Any`` bound, so
    the classes of the ``__init__.py`` that name ``Any`` once it is loaded name the module, and before that
    ``from . import Any`` gives the import, not the module. Where a written module imports the submodule or from it
    (``_loaded_modules``), the submodule keeps the name and the import takes the alias form of field-name bindings
    (``Any_aliased``), which every bare ``Any`` the models write follows, as the builtins a submodule hides do
    (``_alias_builtins_hidden_by_submodules``). An import of another module of the output is a model's, which
    ``_alias_imports_hidden_by_submodules`` names, a ``__future__`` import binds no name the code reads, and a module
    import (``import x``) is named as the module of an attribute, which a bare load does not follow.
    """
    treat_dot_as_module = parser.treat_dot_as_module
    submodule_names = _package_submodule_names(
        state.contexts, state.forwarder_map, treat_dot_as_module=treat_dot_as_module
    )
    loaded: set[str] | None = None
    for ctx in state.contexts:
        if not (
            ctx.models
            and (package := _written_package(ctx, treat_dot_as_module=treat_dot_as_module)) is not None
            and (names := submodule_names.get(package))
            and (
                imported := {
                    binding: key
                    for key, binding in _import_bindings(ctx.imports)
                    if binding in names and key[0] and key[0] != "__future__" and not key[0].startswith(".")
                }
            )
        ):
            continue
        loaded = _loaded_modules(parser, state) if loaded is None else loaded
        package_name = ".".join(package)
        if not (
            hidden := sorted(
                binding
                for binding in imported
                if any(is_within_name(module, dotted_name(package_name, binding)) for module in loaded)
            )
        ):
            continue
        bindings = _reserved_aliases(ctx, parser.imports, hidden, also=names)
        for binding, alias in bindings.items():
            from_, name = imported[binding]
            parser._import_ledger.apply_alias(
                ctx.imports,
                Import(from_=from_, import_=_stored_import(name)[0], alias=alias),
                _HIDDEN_SUBMODULE_IMPORT_BINDINGS,
            )
        for model in ctx.models:
            parser._graph_builder.bind_builtin_names(model, {**(model._builtin_name_bindings or {}), **bindings})


def import_models_of_hidden_submodules(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    """Import the models of a submodule from the submodule where its package or another import hides it from the module.

    ``from . import annotations``, which names the models of the module ``annotations`` (``annotations.Item``), gives
    the ``__future__`` feature where the package's ``__init__.py`` writes ``from __future__ import annotations``, and a
    class where it defines one of that name (``submodules_hidden_by_packages``), and ``from pydantic import BaseModel``
    where the module imports ``from . import BaseModel`` too (``modules_hidden_by_imports``). Such a model is imported
    from its module (``from .annotations import Item``), as ``--use-exact-imports`` imports it, under the name the
    module's resolver gives it once the module import released its name, and every use of the model follows, the class
    of an enum member literal (``Literal[annotations.Kind.book]``, ``_written_reference``) and the enum members that
    ``set_default_enum_member`` wrote into defaults included (``_follow_renamed_enum_references``). A literal took the
    place of a type that named its enum, whose import of the module stays counted, so a literal's enum drops every count
    of its import of the module (``_held_count``). The name keeps
    off every name the module's imports bind already: the resolver holds those that no model import took through it,
    such as ``collections.Counter`` beside a model ``Counter``, and the shared ones are kept off as for a module named
    like a shared import (``ReferenceImportTarget.reserve_name``); a name that a shared ``__future__`` import binds is
    left out with them, as released, though that keeps no import off it. The use keeps an expression, the class name
    where the import binds it, as the field render plans froze it written. The name of a collapsed root model, which
    ``extra_items`` keeps and no module writes, stays with the module import. What a module writes is read from the
    models it holds, as the subclass that reuse writes in place of a duplicate does not know its module.
    """
    _alias_imports_hidden_by_loaded_submodules(parser, state)
    by_packages = submodules_hidden_by_packages(
        parser, state.contexts, state, state.config, _forward_defined_models(state.contexts, state.forwarder_map)
    )
    by_imports = _submodules_hidden_by_imports(state.contexts, state.model_path_to_module_name)
    if not (
        hidden := {
            module: by_packages.get(module, frozenset()) | by_imports.get(module, frozenset())
            for module in by_packages.keys() | by_imports.keys()
        }
    ):
        return
    ledger, module_names = parser._import_ledger, state.model_path_to_module_name
    written = {
        (*written_module_name(ctx.module, treat_dot_as_module=parser.treat_dot_as_module).split("."), model.class_name)
        for ctx in state.contexts
        for model in ctx.models
    }
    for ctx in state.contexts:
        if not (modules := hidden.get(ctx.module)):
            continue
        imports = ctx.imports
        users = [
            user[:4]
            for user in _module_import_users(ctx, module_names)
            if user[4] in modules and (*user[4], user[2].short_name) in written
        ]
        if not users:
            continue
        for model, *_, stale in users:
            ledger.remove(imports, stale, ImportProducer(_HIDDEN_SUBMODULES, model))
        for model, stale in {
            stale.reference_path: (model, stale) for model, data_type, _, stale in users if data_type.reference is None
        }.values():
            ledger.remove(
                imports, repeat(stale, _held_count(ledger, imports, stale)), ImportProducer(_HIDDEN_SUBMODULES, model)
            )
        resolver = ctx.scoped_model_resolver
        ledger.release_names(
            imports, resolver, {stale.binding_name for *_, stale in users}.difference(_iter_import_bindings(imports))
        )
        module = ModuleImportTarget.of(parser.imports, ctx, state)
        for name in sorted(
            {reference.short_name for _, _, reference, _ in users}
            .intersection(_iter_import_bindings(imports))
            .difference(held.name for held in resolver.references.values())
            .difference(module.shared_bindings, shared_future_bindings(parser.imports))
        ):
            ledger.add_name(imports, resolver, get_special_path("import", [name]), name)
        for model, data_type, reference, _ in users:
            expression = register_reference_import(
                reference,
                _get_model_module_name(model, module_names),
                _get_data_type_target_full_name(data_type, reference, module_names),
                module,
                producer=ImportProducer(_HIDDEN_SUBMODULES, model),
                import_ledger=ledger,
                hidden_modules=modules,
            )
            builder = parser._graph_builder
            if data_type.reference is None:
                builder.name_enum_member_literal_class(data_type, expression or reference.short_name)
            else:
                builder.name_reference(data_type, expression or reference.short_name)
        _follow_renamed_enum_references(parser, ctx.models, [data_type for _, data_type, *_ in users])


def _held_count(ledger: ModuleImportLedger, imports: Imports, import_: Import) -> int:
    """Return how often the ledger of ``imports`` holds the import: the times it was added less the times removed."""
    return sum(
        (1 if isinstance(operation, Added) else -1) * operation.imports.count(import_)
        for entry in ledger.entries(imports)
        if isinstance(operation := entry.operation, Added | Removed)
    )


def write_collapsed_extra_items(
    builder: GraphBuilder, host: RenderHost[ConfigT, ContextT, ResultT], state: _FinalizeState[ContextT]
) -> None:
    """Write the type of a collapsed root model, which no module writes, where ``extra_items`` still names it.

    The layout and imports of the modules are final, so the type is written only where the class statement can evaluate
    it with the classes and imports of its module, and where no written or overridden class has its name. It takes the
    null of the name and the one that collapse keeps for a field (``keep_root_null``). Each name it replaces drops its
    use of the root model's import, as in a field (``collapse_root_models``). Every ``extra_items`` then names its
    classes, as the pass that aliases the builtins a submodule hides reads the text.
    """
    keeps_null = host.config.keep_reference_null_on_collapsed_root_models
    taken = {model.class_name for ctx in state.contexts for model in ctx.models}.union(host.config.type_overrides or ())
    for ctx in state.contexts:
        positions = {id(model): (ctx.module, index) for index, model in enumerate(ctx.models)}
        bound = {*_import_bindings(ctx.imports), *_import_bindings(host.imports)}
        for model in ctx.models:
            if (extras := model.additional_properties_type) is None:
                continue
            types = {
                id(type_): (
                    type_.__class__(data_types=[copied], is_optional=True)
                    if not copied.is_optional and (type_.is_optional or (keeps_null and field.nullable))
                    else copied
                )
                for type_ in extras.all_data_types
                if (reference := type_.reference) is not None
                and isinstance(root := reference.source, TypeAliasBase)
                and reference.short_name not in taken
                and (copied := _copy_data_type((field := root.fields[0]).data_type))
            }
            if not types:
                continue
            typed = _copy_data_type(extras, replacements=types)
            for type_ in (nested := tuple(typed.all_data_types)):
                builder.name_reference(type_, type_.alias if type_.reference is None else None)
            binds = bound.issuperset((_import_key(import_), import_.binding_name) for import_ in typed.all_imports)
            binds = binds and all(type_.type_hint and (type_.import_ or not type_.alias) for type_ in nested)
            if binds and _binds_named_classes(model, typed, positions):
                builder.replace_additional_properties_type(model, typed)
                producer = ImportProducer("collapse-root-models", model)
                for type_ in extras.all_data_types:
                    if id(type_) in types and (reference := type_.reference):
                        host._import_ledger.remove_referenced_imports(ctx.imports, reference.path, producer)
    name_final_classes_of_additional_properties(state)


def name_final_classes_of_additional_properties(state: _FinalizeState[Any]) -> None:
    """Name the final classes that ``extra_items`` and additional properties reference.

    A setting names them unquoted where each is bound when the class statement runs (``_binds_named_classes``).
    """
    if not state.collect_additional_properties_models():
        return
    positions = {id(model): (ctx.module, index) for ctx in state.contexts for index, model in enumerate(ctx.models)}
    for model in state.additional_properties_models:
        extras = model.additional_properties_type
        model._name_final_classes(binds_named_classes=_binds_named_classes(model, extras, positions))


def _binds_named_classes(
    model: DataModel, data_type: DataType | None, positions: Mapping[int, tuple[ModulePath, int]]
) -> bool:
    """Return whether the class statement of ``model`` can evaluate ``data_type`` as its additional properties.

    Every class the type names is bound by then, and no ``|`` joins a string first (``_joins_string_and_class``). A
    union in a union is written as members of the outer one, so it joins nothing itself.
    ``positions`` gives the module of each written model and its place there. A class of another module is bound by
    the import at the top of the module, which ``check_import_reads`` reads as the module runs; one of the same module
    only where the module declares it before the model, and one that no module writes nowhere.
    """
    if (own := positions.get(id(model))) is None or data_type is None:
        return False
    nested_types = tuple(data_type.all_data_types)
    unions = (nested for nested in nested_types if nested.is_union)
    spread = {id(member) for union in unions for member in union.data_types if union_members(member)}
    for nested in nested_types:
        if (reference := nested.reference) is None:
            if id(nested) not in spread and _joins_string_and_class(nested):
                return False
            continue
        if (position := positions.get(id(reference.source))) is None or (
            position[0] == own[0] and position[1] >= own[1]
        ):
            return False
    return True


def _joins_string_and_class(data_type: DataType) -> bool:
    """Return whether ``|`` joins the name of a string alias and a class first, which raises on every Python.

    A typing form (``Literal["a"]``) joins a string, and on Python 3.14 so does the union of two classes before it.
    """
    members = {member.type_hint: member for member in written_union_members(data_type.data_types)}
    first = sorted(members, key=NONE.__eq__)[:2]
    strings = [hint for hint in first if members[hint].names_string_alias]
    classes = [
        hint
        for hint in first
        if (
            not isinstance(reference.source, TypeAliasBase)
            if (reference := members[hint].reference)
            else is_builtin_type_name(hint.split()[0].partition("[")[0], data_type.python_version.version_key)
        )
    ]
    return data_type.use_union_operator and len(strings) == len(classes) == 1


def alias_classes_named_like_builtins(parser: ImportsHost[ContextT], state: _FinalizeState[ContextT]) -> None:
    """Name each class that is named like a builtin through ``<Name>_aliased`` in the models written before it.

    Until the module binds the class, its name gives the builtin; the alias, bound after the class, gives nothing
    before that, so every library leaves a forward reference. A class reads itself that early where Python evaluates
    the annotations (3.14), and a root model in its bases. A class whose name a field has gets the alias for the class
    bodies in which the field hides it (``_bind_module_field_names``).
    """
    builtins = target_builtin_names(NEWEST_TARGET.version_key)
    reads_itself_early = python_target_meets("python.deferred_annotations", parser.target_python_version.version_key)
    field_names = {field.name for ctx in state.contexts for model in ctx.models for field in model.fields}
    builder = parser._graph_builder
    for ctx in state.contexts:
        named = {id(model): (index, model) for index, model in enumerate(ctx.models) if model.class_name in builtins}
        early = [
            (data_type, found[1].class_name)
            for index, model in enumerate(ctx.models)
            for data_type in (_named_data_types(model) if named else ())
            if (reference := data_type.reference) is not None
            and (found := named.get(id(reference.source))) is not None
            and found[0] > index - (reads_itself_early or model.IS_ROOT_MODEL)
        ]
        hidden = {model.class_name for _, model in named.values()}.intersection(field_names)
        aliases = _reserved_aliases(ctx, parser.imports, sorted(hidden.union(name for _, name in early)), also=())
        for data_type, name in early:
            quote = '"' if (data_type.alias or "").startswith('"') else ""
            builder.name_reference(data_type, f"{quote}{aliases[name]}{quote}")
        for _, model in named.values():
            if (alias := aliases.get(model.class_name)) is not None:
                builder.bind_class_alias(model, alias)


def refresh_sequence_interface_after_renames(state: _FinalizeState[Any]) -> None:
    if not state.renamed_models:
        return
    for model in state.all_models:
        model.finalize_sequence_interface()


def replan_schema_validators_after_renames(parser: ImportsHost[ContextT], state: _FinalizeState[ContextT]) -> None:
    """Plan the schema validator helpers of every module again after models were renamed.

    Helper-name reservations include referenced models from other modules, so a rare import collision
    invalidates every module plan; renaming only changes synthetic helper names, and the snapshots of their
    imports are kept synchronized defensively.
    """
    if not state.renamed_models:
        return
    for ctx in state.contexts:
        parser.data_model_type.invalidate_module_code_cache(ctx.models)
    parser._prepare_schema_runtime_validation_module_code(state.contexts)
    parser._sync_schema_runtime_validation_module_imports(state.contexts, state.model_imports)


def decide_config_items(state: _FinalizeState[Any]) -> None:
    for model in _context_models(state.contexts):
        model._decide_config_items()


def remap_import_overrides(parser: ImportsHost[Any], state: _FinalizeState[Any]) -> None:
    """Route the shared and module imports through the modules ``--import-overrides`` names."""
    overrides = cast("Mapping[str, str]", parser._import_overrides)
    for imports in (parser.imports, *(ctx.imports for ctx in state.contexts)):
        _remap_imports(parser._import_ledger, imports, overrides)


def record_generated_class_names(parser: FinishHost, run: FinishRun[Any, ModuleContextView, Any]) -> None:
    parser.generated_class_names = tuple(
        (model.class_name, model.duplicate_class_name) for ctx in run.contexts for model in ctx.models
    )
    if (record := parser.model_resolver.model_name_record) is not None:
        record.final = {model.path: model.reference.name for ctx in run.contexts for model in ctx.models}


def translate_final_name_keys(parser: FinishHost, run: FinishRun[Any, ModuleContextView, Any]) -> None:
    """Record the output names of the models renamed after L2 that keys of the options read at L1 name, by path.

    Such a name is none a lookup at L1 reads: the parse again (``_generation.py:_parse_generation_run``) gives it to the
    model built at the path the model had at L2 (``ModelResolver.final_name_keys``), whose keys then also name it. A
    name is recorded where a ``ConstructionKeys`` key names it or its class name, the part after its last dot, and it
    is not the name the model had at L2. It records none unless a key exists and a model was renamed after L2, in a run
    that does not apply such names already or record what it names for ``--model-name-map`` (``records_model_names``).
    """
    keys = parser._construction_keys
    if not (
        (keys.class_names or keys.field_scopes)
        and parser.generation_store.renames
        and not parser.model_resolver.final_name_keys
        and not parser.run_context.records_model_names
    ):
        return
    origins: dict[str, tuple[str, str]] = {}
    for rename in parser.generation_store.renames:
        origin = (
            origins.pop(rename.import_path, None) if rename.import_path != rename.path else origins.get(rename.path)
        )
        origins[rename.path] = origin or (rename.import_path, rename.reference_name)
    names: dict[str, dict[str, None]] = {}
    for model in _context_models(run.contexts):
        if (origin := origins.get(model.path)) is None:
            continue
        path, settled_name = origin
        if (name := model.reference.name) != settled_name and keys.name_any({name, name.rpartition(".")[2]}):
            names.setdefault(path, {})[name] = None
    parser.final_name_keys_to_assign = tuple((path, tuple(found)) for path, found in names.items())


def add_root_init_result(run: FinishRun[Any, Any, Any]) -> None:
    """Add an empty root ``__init__.py`` when the output has several top-level packages."""
    root_init: ModulePath = ("__init__.py",)
    if root_init not in run.module_results:
        top_level_dirs = {k[0] for k in run.module_results if len(k) >= 2}  # noqa: PLR2004
        if len(top_level_dirs) > 1:
            run.module_results[root_init] = run.result_type(body="")


def render(parser: RenderHost[ConfigT, ContextT, ResultT], run: FinishRun[ConfigT, ContextT, ResultT]) -> None:
    """Render every module into the output of ``parse()``.

    A class that a submodule of its package hides (``reject_class_named_like_submodule``, judged before the first
    module) is refused once the modules are written and their import check ran (``check_import_reads``), unless that
    check seeds a parse again, which lays out the modules of an import cycle anew (``_raise_hidden_class_refusal``).
    A failure while the modules are written gives way to the refusal, which was judged first.
    """
    try:
        run.output = render_modules(
            parser,
            run.module_results,
            contexts=run.contexts,
            sorted_data_models=run.sorted_data_models,
            model_identities=run.model_identities,
            config=run.config,
            forwarder_map=run.forwarder_map,
            require_update=parser._recursion_facts["require_update"],
        )
    except Error:
        _raise_hidden_class_refusal(parser)
        raise
    _raise_hidden_class_refusal(parser)


def _raise_hidden_class_refusal(parser: RenderHost[ConfigT, ContextT, ResultT]) -> None:
    """Raise the refusal of a class its package's submodule hides, unless the run parses again with new seeds.

    The parse again keeps the refusal (``Parser.hidden_class_refusal``), and the run raises it where it keeps this
    parse (``_parse_with_import_cycle_seeds``).
    """
    if parser.import_cycle_seeds_to_apply is None and (refusal := parser.hidden_class_refusal) is not None:
        raise Error(refusal)


def record_model_placement(
    parser: FinishHost,
    contexts: Sequence[ModuleContextView],
    *,
    has_internal_modules: bool,
) -> None:
    """Record where models other than typed map values are written, and whether the typed values could move them.

    Typed map values move other models only through a module of their own, an internal module of an import
    cycle, or a module shared by reused models, and keep a model only as a nullable map they make recursive,
    which ``--collapse-root-models`` would otherwise collapse. A map that holds its counts is never collapsed, so with
    ``--keep-constraints-of-items-and-map-values`` it is not recorded as one of these.
    """
    if not (parser.typed_nullable_maps or parser.run_context.untyped_nullable_maps):
        return
    groups = parser._reuse_groups
    placement = {ctx.module: ctx.models for ctx in contexts}
    parser.model_placement = {
        module: frozenset(model.class_name for model in models if not groups.is_typed_map_value(model))
        for module, models in placement.items()
    }
    parser.typed_map_values_may_move_models = (
        has_internal_modules
        or (parser.reuse_model and parser.reuse_scope == ReuseScope.Tree)
        or any(models and all(map(groups.is_typed_map_value, models)) for models in placement.values())
        or (
            parser.collapse_root_models
            and any(
                model_key_of(model.reference) in parser.typed_nullable_map_reference_ids
                for models in placement.values()
                for model in models
            )
        )
    )


def _package_bindings(
    contexts: Iterable[ModuleContextView], forwarder_map: ForwarderMap, *, treat_dot_as_module: bool | None
) -> list[tuple[ModulePath, ModuleContextView, tuple[str, ...]]]:
    """Return each module that writes a package's ``__init__.py``, by its written path, with the names it binds.

    It binds the class names of its models, or where an import cycle merge moved them, the names its forwarder
    re-exports (``Forwarder.names``).
    """
    bindings: list[tuple[ModulePath, ModuleContextView, tuple[str, ...]]] = []
    for ctx in contexts:
        if (path := _written_package_init(ctx, treat_dot_as_module=treat_dot_as_module)) is None:
            continue
        if ctx.models:
            bindings.append((path, ctx, tuple(model.class_name for model in ctx.models)))
        elif (forwarder := forwarder_map.get(ctx.module_key)) is not None:
            bindings.append((path, ctx, tuple(bound for _, _, bound in forwarder.names)))
    return sorted(bindings, key=operator.itemgetter(0))


def _class_named_like_submodule(
    contexts: Sequence[ModuleContextView],
    bindings: Sequence[tuple[ModulePath, ModuleContextView, tuple[str, ...]]],
    forwarder_map: ForwarderMap,
    *,
    treat_dot_as_module: bool | None,
    all_exports_scope: AllExportsScope | None,
) -> Iterator[tuple[tuple[ModulePath, str, tuple[str, ...], tuple[str, ...]], bool]]:
    """Yield each class a package's ``__init__.py`` binds beside a module of its name that replaces it, in order.

    The module replaces the class where the ``__init__.py`` does not load it while its imports run, before its classes
    are defined (``reject_class_named_like_submodule``); a forwarder loads the modules it re-exports from
    (``Forwarder.names``) and what they load, and is read with the ``--all-exports-scope`` re-exports it does not
    write, as from 0.90.0 on (``init_load_edges`` row ``legacy-forwarder-export-loads``). 0.90.0 to 0.100.0 took the
    imports of an ancestor package, which has started before the ``__init__.py``, as loads too (``init_loads`` row
    ``legacy-running-packages-load``) and wrote such output: the ancestor runs first and its import of the module's
    name gets the class, so a model it reads of the module through that name fails where its class evaluates its
    annotations, and the ancestor fails at import with every module below it; each class comes with whether that
    reading loads the module, which keeps the output where the classes do not evaluate their annotations as they are
    defined (``_evaluates_class_annotations``). The class comes with the written path of the ``__init__.py``, the
    module's parts and the path of its file.
    """
    written = sorted(
        ((written_path(ctx.module, treat_dot_as_module=treat_dot_as_module), ctx) for ctx in contexts if ctx.models),
        key=operator.itemgetter(0),
    )
    submodules: dict[tuple[str, ...], tuple[str, ...]] = {}
    for path, _ in written:
        parts = module_parts(path)
        for size in range(1, len(parts) + 1):
            submodules.setdefault(parts[:size], path if size == len(parts) else (*parts[:size], "__init__.py"))
    clashes = [
        (path, name, module, file)
        for path, _, names in bindings
        for name in names
        if (file := submodules.get(module := (*path[:-1], name))) is not None
    ]
    if not clashes:
        return
    edges = init_load_edges(
        contexts,
        forwarder_map,
        treat_dot_as_module=treat_dot_as_module,
        all_exports_scope=all_exports_scope,
        row="legacy-forwarder-export-loads",
    )
    for path, name, module, file in clashes:
        if not init_loads(edges, path[:-1], [module]):
            released = bool(init_loads(edges, path[:-1], [module], row="legacy-running-packages-load"))
            yield (path, name, module, file), released


def _hidden_class_refusal(
    hidden: tuple[ModulePath, str, tuple[str, ...], tuple[str, ...]], config: ParserConfig
) -> str:
    """Return the refusal of a class that a module of its name replaces (``_class_named_like_submodule``).

    It names what renames the class or the module: --rename-submodules-hidden-by-classes renames the modules of the
    module structure, not the shared module that tree-scope reuse adds, which ``--shared-module-name`` names.
    """
    path, name, module, file = hidden
    package = ".".join(path[:-1])
    where = f"the package {stable_repr(package)}" if package else "the root package"
    if not config.rename_submodules_hidden_by_classes:
        hint = (
            "Rename the class or the module in the input, or pass --rename-submodules-hidden-by-classes to rename the "
            "module."
        )
    else:
        shared = config.reuse_model and config.reuse_scope == ReuseScope.Tree and module == (config.shared_module_name,)
        hint = (
            "--rename-submodules-hidden-by-classes renames only the modules that the schema names and the input files "
            "give: rename the class in the input or give the module another name"
            f"{' (--shared-module-name)' if shared else ''}."
        )
    return (
        f"Cannot write the class {stable_repr(name)} in {where} beside the module {stable_repr('.'.join(module))} "
        f"({'/'.join(file)}): importing the module binds its name in the package over the class, so the models that "
        f"use the class fail to import or decode. {hint}"
    )


def _final_class_seeds(
    parser: RenderHost[Any, Any, Any],
    contexts: Iterable[ModuleContextView],
    forwarder_map: ForwarderMap,
    bindings: Iterable[tuple[ModulePath, ModuleContextView, tuple[str, ...]]],
) -> ImportCycleSeeds | None:
    """Return the seeds of a parse again that renames the submodules of a package by the names it binds, or None.

    A package disagrees with the renames of --rename-submodules-hidden-by-classes where a name its ``__init__.py``
    binds in the output names a module below it, as a later pass gave a class that name, or where it no longer binds a
    name a submodule was renamed for (``Parser._hidden_submodule_renames``). Its names join the names it bound in the
    earlier attempts of the run (``ImportCycleSeeds.package_classes``, by the module path of the module structure):
    those only grow, and the run is parsed again only where they grow.
    """
    modules = {
        ctx.module_key[:size]
        for ctx in contexts
        if ctx.models or ctx.module_key in forwarder_map
        for size in range(1, len(ctx.module_key) + 1)
    }
    bound = {ctx.module_key: frozenset(names) for _, ctx, names in bindings}
    disagreeing = {package for package, names in bound.items() if any((*package, name) in modules for name in names)}
    disagreeing.update(
        package for package, hidden in parser._hidden_submodule_renames if hidden not in bound.get(package, ())
    )
    seeds = parser._import_cycle_seeds
    seeded = dict(seeds.package_classes)
    grown = {
        **seeded,
        **{package: seeded.get(package, frozenset()) | bound.get(package, frozenset()) for package in disagreeing},
    }
    if grown == seeded:
        return None
    return dataclasses.replace(seeds, package_classes=tuple(sorted(grown.items(), key=operator.itemgetter(0))))


def reject_class_named_like_submodule(
    parser: RenderHost[Any, Any, Any],
    contexts: Sequence[ModuleContextView],
    forwarder_map: ForwarderMap,
    *,
    all_exports_scope: AllExportsScope | None,
    use_deferred_annotations: bool,
) -> None:
    """Refuse a package whose ``__init__.py`` binds a class named like a module or package below it.

    Loading ``pkg.Warn`` binds ``Warn`` in ``pkg`` over the class ``Warn`` of ``pkg/__init__.py``, so the models that
    name the class then fail to import or decode, and ``from . import Warn`` gives the class, so a model of the module
    (``Warn.Detail``) fails too; a class that an import cycle merge moved into ``_internal`` and the ``__init__.py``
    re-exports is bound alike. It is judged on the final class names and import plans, where the modules are
    written. It holds where the ``__init__.py`` loads the module while its imports run, before its classes are
    defined or re-exported (it imports from the module or below it, a module it imports does, or
    ``--all-exports-scope`` re-exports a module of it): the class takes the name after, and no later import rebinds it
    (``submodules_hidden_by_packages``), and where only an ancestor package imports the module and the classes do
    not evaluate their annotations as they are defined (the output of 0.90.0 to 0.100.0,
    ``_class_named_like_submodule``). Renaming the class or the module changes names that the models and the files go
    by, so the run fails and names both. Under --rename-submodules-hidden-by-classes, where the renames of the
    submodules disagree with the names the packages bind here (``_final_class_seeds``), the run is parsed again with
    those names instead, and the refusal is kept for the run (``Parser.hidden_class_refusal``), which raises it if
    the parse again does not import. Otherwise the refusal waits for the import check of the output
    (``render``): where the output runs into an import cycle, the parse again lays the modules out anew and
    the run raises it only if that parse does not import either.
    """
    config, treat_dot_as_module = parser.config, parser.treat_dot_as_module
    bindings = _package_bindings(contexts, forwarder_map, treat_dot_as_module=treat_dot_as_module)
    evaluates_annotations = _evaluates_class_annotations(parser, use_deferred_annotations=use_deferred_annotations)
    hidden = next(
        (
            clash
            for clash, released in _class_named_like_submodule(
                contexts,
                bindings,
                forwarder_map,
                treat_dot_as_module=treat_dot_as_module,
                all_exports_scope=all_exports_scope,
            )
            if evaluates_annotations or not released
        ),
        None,
    )
    refusal = None if hidden is None else _hidden_class_refusal(hidden, config)
    if (
        config.rename_submodules_hidden_by_classes
        and (seeds := _final_class_seeds(parser, contexts, forwarder_map, bindings)) is not None
    ):
        parser.import_cycle_seeds_to_apply = seeds
        parser.hidden_class_refusal = refusal
        parser.fails_to_import = refusal is not None
    else:
        parser.hidden_class_refusal = refusal


def reject_unimportable_imports(
    module: ModulePath,
    imports: Imports,
    *,
    is_init: bool,
    target_python_version: PythonVersion,
    treat_dot_as_module: bool,
) -> None:
    """Refuse a relative import of ``module``'s block that is written with a part Python cannot import by.

    A part that is a keyword (a directory or file named ``class``) makes ``from .class import k`` a syntax error, and
    ``--treat-dot-as-module`` (``treat_dot_as_module``) writes each dot of a directory or file name as a package, so
    ``1.0`` is the packages ``_1`` and ``0``, and ``from ._1.0 import version`` is one too. The parts of the importing
    module's own path are not written, and a relative import of them is valid. Renaming the module would move the file
    and every other import of it, so the run fails and names the module and the part. An import is judged where its
    block is written: a reference the parser planned and a later pass dropped (a collapsed root model) writes none.
    Under ``--treat-dot-as-module`` a part is a name by the target's rules, as the name of a module is written; without
    it the dots are ``_`` and a part is refused only for a keyword (``is_importable_part``). ``is_init`` makes
    ``module`` a package ``__init__``.
    """
    row: ModulePartRow = "target" if treat_dot_as_module else "keyword"
    importer = dotted_module(module)
    for from_, target, names in relative_import_targets(importer, imports, is_init=is_init):
        written = from_.lstrip(".").split(".") if from_.strip(".") else []
        parts = (*written, *names)
        unimportable = (part for part in parts if not is_importable_part(part, target_python_version, row=row))
        if (part := next(unimportable, None)) is not None:
            path = target if part in written else dotted_name(target, part)
            where = f"module {stable_repr(importer)}" if importer else "the root package"
            reason, hint = (
                ("a Python keyword", "Rename the input.")
                if iskeyword(part)
                else (
                    "not a Python identifier",
                    (
                        "--treat-dot-as-module writes each dot of a directory or file name as a package. Use "
                        "--no-treat-dot-as-module, or rename the input."
                    ),
                )
            )
            msg = (
                f"Cannot import the module {stable_repr(path)} from {where}: {stable_repr(part)} is {reason}, so the "
                f"import is a syntax error. {hint}"
            )
            raise Error(msg)


def _bases_first(contexts: Sequence[ContextT]) -> Iterator[ContextT]:
    """Yield the modules, each after the modules of the generated models its models inherit from.

    Otherwise in the order of ``contexts``. Inheritance between the modules of an output that imports is acyclic: a
    base is imported where the class is defined, and import cycles are merged. A module met again while its bases are
    yielded keeps the state it has.
    """
    owner = {id(model): ctx for ctx in contexts for model in ctx.models}

    def bases_of(ctx: ContextT) -> Iterator[ContextT]:
        return (
            base_ctx
            for model in ctx.models
            for base in _find_base_classes(model)
            if (base_ctx := owner.get(id(base))) is not None
        )

    seen: set[int] = set()
    for root in contexts:
        if id(root) in seen:
            continue
        seen.add(id(root))
        stack = [(root, bases_of(root))]
        while stack:
            ctx, pending = stack[-1]
            if (base := next(pending, None)) is None:
                stack.pop()
                yield ctx
            elif id(base) not in seen:
                seen.add(id(base))
                stack.append((base, bases_of(base)))


def _decide_module_texts(
    parser: RenderHost[ConfigT, ContextT, ResultT],
    contexts: Sequence[ContextT],
    config: ConfigT,
    ledger: ModuleImportLedger,
    overrides: Mapping[str, str] | None,
) -> dict[int, list[str]]:
    """Render the models of every module and alias the names their properties hide, the modules of bases first.

    The annotations that a library evaluates as strings are evaluated in the namespace of the module of a base as well
    (``_bind_module_field_names``), so the base's imports are final before a module that redeclares its fields
    decides. A subclass that the library builds evaluating the annotations of inherited fields in its own namespace
    (``DataModel.collected_annotation_owners``) is collected, once, under the base that writes them. The texts by
    ``id`` of the module.
    """
    owner = {id(model): (ctx,) for ctx in contexts for model in ctx.models}
    version_key = parser.target_python_version.version_key
    writes_strings = config.use_deferred_annotations and not python_target_meets(
        "python.deferred_annotations", version_key
    )

    def module_names_of(model: DataModel) -> set[str]:
        return {name for ctx in owner.get(id(model), ()) for name in names_bound(ctx, parser.imports)}

    collecting: dict[int, dict[DataModel, list[str]]] = {}
    if writes_strings:
        for ctx in contexts:
            for model in ctx.models:
                for name, base in model.collected_annotation_owners().items():
                    collecting.setdefault(id(base), {}).setdefault(model, []).append(name)

    def collecting_classes_of(model: DataModel) -> Mapping[DataModel, Collection[str]]:
        return collecting.get(id(model), {})

    texts: dict[int, list[str]] = {id(ctx): [] for ctx in contexts}
    for ctx in _bases_first(contexts):
        if ctx.models:
            texts[id(ctx)] = render_module_models(
                ctx.models,
                ctx.imports,
                parser.imports,
                ledger,
                version_key,
                overrides,
                module_names_of if writes_strings else None,
                collecting_classes_of if writes_strings else None,
            )
    return texts


def render_modules(
    parser: RenderHost[ConfigT, ContextT, ResultT],
    results: dict[ModulePath, ResultT],
    *,
    contexts: list[ContextT],
    sorted_data_models: SortedDataModels,
    model_identities: Mapping[DataModel, str] | None,
    config: ConfigT,
    forwarder_map: ForwarderMap,
    require_update: Collection[ModelKey],
) -> str | dict[tuple[str, ...], ResultT]:
    """Render the shared result mapping and apply final output-only transformations.

    Every relative import block that a module writes is kept (``_record_written_imports``) for the import check of a
    modular output (``check_import_reads``).
    """
    ledger = parser._import_ledger
    future_imports = ledger.extract_future(parser.imports, _FUTURE_IMPORTS)
    future_imports_str = str(future_imports)
    shared_imports_str = str(ledger.rendered(parser.imports))
    merges = forwarder_map
    if forwarder_map:
        forwarder_map = _forward_defined_models(contexts, _released_name_imports(parser, contexts, forwarder_map))
    parser._written_imports = written = []

    # Export depth and collision prefixes must follow the final package layout.
    if (
        parser.treat_dot_as_module
        and config.all_exports_scope is not None
        and any(expanded_path(ctx.module) != ctx.module for ctx in contexts)
    ):
        contexts = [ctx._replace(module=expanded_path(ctx.module)) for ctx in contexts]

    reject_class_named_like_submodule(
        parser,
        contexts,
        forwarder_map,
        all_exports_scope=config.all_exports_scope,
        use_deferred_annotations=config.use_deferred_annotations,
    )
    texts = _decide_module_texts(parser, contexts, config, ledger, parser._import_overrides)
    for ctx in contexts:
        result = parser._generate_module_output(
            ctx, config, contexts, forwarder_map, require_update, future_imports_str, shared_imports_str, texts[id(ctx)]
        )
        if result is not None:
            results[ctx.module] = result

    if config.all_exports_scope is not None and not parser.treat_dot_as_module:
        parser._generate_empty_init_exports(results, contexts, config, future_imports_str, shared_imports_str)

    parser._inspect_invalid_dotted_stdout(contexts, sorted_data_models, config, results)

    if model_identities is not None:
        parser.model_metadata, parser.model_metadata_identities = parser._build_model_metadata(
            contexts, model_identities
        )
    else:
        parser.model_metadata, parser.model_metadata_identities = None, ()

    if [*results] == [("__init__.py",)]:
        single_result = results["__init__.py",]
        return single_result.body

    results = {
        normalized_path(module, treat_dot_as_module=parser.treat_dot_as_module): result
        for module, result in results.items()
    }
    if parser.treat_dot_as_module:
        results = parser._result_modules_postprocessor(results, empty_init=config.all_exports_scope is not None)
        if config.all_exports_scope is not None:
            parser._generate_empty_init_exports(results, contexts, config, future_imports_str, shared_imports_str)
    check_import_reads(
        parser, results, contexts, merges, written, use_deferred_annotations=config.use_deferred_annotations
    )
    return results


def _module_read(text: str | None, submodules: Mapping[str, str]) -> tuple[str, str] | None:
    """Return the module and name that the expression ``text`` reads through a module it binds, as ``pets.Pet`` does."""
    binding, dot, rest = (text or "").strip("\"'").partition(".")
    return (submodules[binding], rest.partition(".")[0]) if dot and binding in submodules else None


def _definition_reads(
    models: Iterable[DataModel],
    submodules: Mapping[str, str],
    *,
    root_model_type: type[DataModel] | None,
    evaluates_annotations: bool,
) -> frozenset[tuple[str, str]]:
    """Return the names of other modules that the definitions of ``models`` read as their module runs.

    A definition reads a name through a module its module imports (``submodules``, by the name it binds each to) in
    the types of the fields it evaluates (``definition_reads``, where the class annotations count when
    ``evaluates_annotations`` tells that something evaluates them as the class is defined), its bases, the types of
    its schema validator rules and of the backend settings its class statement evaluates (TypedDict ``extra_items``),
    and the enum members its defaults name.
    """
    texts: list[str | None] = []
    for model in models:
        fields = (
            definition_reads(model, root_model_type=root_model_type, evaluates_annotations=evaluates_annotations) or ()
        )
        for data_type in chain(
            (data_type for field in fields for data_type in field.data_type.all_data_types),
            model.base_classes,
            _parsed_rule_data_types(model),
            model._setting_data_types_read_at_definition(),
        ):
            texts.append(data_type.alias)
            texts.extend(enum_class for enum_class, _ in data_type.enum_member_literals)
        for field in model.fields:
            values = field.default if isinstance(field.default, list) else [field.default]
            texts.extend(value.alias for value in values if isinstance(value, Member))
    return frozenset(read for text in texts if (read := _module_read(text, submodules)) is not None)


def _evaluates_class_annotations(parser: DataModelTypeHost, *, use_deferred_annotations: bool) -> bool:
    """Return whether the classes of the output evaluate their annotations as they are defined.

    They do where the modules do not defer them, and in Pydantic output whatever the modules defer, as Pydantic builds
    a class as it is defined.
    """
    return not use_deferred_annotations or parser.data_model_type._READ_BY_PYDANTIC


def _structure_modules(
    contexts: Iterable[ModuleContextView], forwarder_map: ForwarderMap, written_module: Callable[[ModulePath], str]
) -> dict[str, frozenset[ModulePath]]:
    """Return the modules of the module structure that each written module holds, by its dotted name.

    An ``_internal`` module holds the modules of its merge, a module with models or a forwarder itself; the
    ``_internal`` module of a merge that a grown merge holds, now a forwarder, and an empty package hold none.
    """
    released = {module for module, forwarder in forwarder_map.items() if module in forwarder.released_internal_modules}
    internal_modules = {forwarder.internal_module for forwarder in forwarder_map.values()}
    return {
        written_module(ctx.module): frozenset(
            {
                module
                for module, forwarder in forwarder_map.items()
                if forwarder.internal_module == ctx.module_key and module not in released
            }
            if ctx.module_key in internal_modules
            else {ctx.module_key}
        )
        for ctx in contexts
        if (ctx.models or ctx.module_key in forwarder_map) and ctx.module_key not in released
    }


def _generic_base_class_placement(
    base: DataModel | None,
    contexts: Sequence[ModuleContextView],
    plan: ImportPlan,
    written_module: Callable[[ModulePath], str],
) -> GenericBaseClassPlacement | None:
    """Return where the generic base class ``base`` is written, which modules take it and which import it."""
    if base is None or (holder := next((ctx for ctx in contexts if any(m is base for m in ctx.models)), None)) is None:
        return None
    module, key = written_module(holder.module), model_key_of(base.reference)
    return GenericBaseClassPlacement(
        module,
        base.class_name,
        tuple(
            (written_module(ctx.module), ctx.module_key)
            for ctx in contexts
            if any(
                model_key_of(reference) == key
                for model in ctx.models
                for base_class in model.base_classes
                if (reference := base_class.reference) is not None
            )
        ),
        frozenset(
            importer
            for importer, blocks in plan.blocks.items()
            for target, lines in blocks
            if target == module and any(name == base.class_name for name, _ in lines)
        ),
    )


def check_import_reads(
    parser: RenderHost[Any, Any, Any],
    results: Mapping[ModulePath, object],
    contexts: Sequence[ModuleContextView],
    forwarder_map: ForwarderMap,
    written: Sequence[tuple[ModulePath, Imports]],
    *,
    use_deferred_annotations: bool,
) -> None:
    """Seed a parse again of a modular output where importing one of its modules reads a module that still runs.

    The plan is read from the final facts: the relative import blocks each written module runs (``written``, in the
    order the formatters write them) and the names its definitions read of the modules it imports as it runs
    (``_definition_reads``; with custom templates, which decide what a class body evaluates, none). Pydantic builds a
    class as it is defined, so its annotations count even where the module defers them. Where a module fails to
    import (``failing_import_reads``, ``fails_to_import``), the parse again moves the generic base class where its
    import ran into the failure, or merges the modules of that import cycle into an ``_internal`` module
    (``import_cycle_seeds``), beside the names of the packages that ``reject_class_named_like_submodule`` seeded; an
    output whose every module imports is parsed once.
    """
    treat_dot_as_module = parser.treat_dot_as_module
    written_module = partial(written_module_name, treat_dot_as_module=treat_dot_as_module)

    imports_of: defaultdict[ModulePath, list[Imports]] = defaultdict(list)
    for path, imports in written:
        imports_of[path].append(imports)
    plan = import_plan(
        (written_module(path) for path in results if path[-1].endswith(".py")),
        {
            written_module(path): written_import_blocks(
                written_module(path),
                imports,
                is_init=is_package_init(written_path(path, treat_dot_as_module=treat_dot_as_module)[-1]),
            )
            for path, imports in imports_of.items()
        },
    )
    if not runs_into_import_cycle(plan):
        return
    evaluates_annotations = _evaluates_class_annotations(parser, use_deferred_annotations=use_deferred_annotations)
    reads: dict[str, frozenset[tuple[str, str]]] = {}
    for ctx in contexts if parser.custom_template_dir is None else ():
        module = written_module(ctx.module)
        submodules = {
            binding: submodule
            for target, lines in plan.blocks.get(module, ())
            for name, binding in lines
            if (submodule := dotted_name(target, name)) in plan.modules
        }
        if submodules and (
            names := _definition_reads(
                ctx.models,
                submodules,
                root_model_type=parser.pydantic_v2_root_model_type,
                evaluates_annotations=evaluates_annotations,
            )
        ):
            reads[module] = names
    if not (failures := failing_import_reads(dataclasses.replace(plan, reads=reads))):
        return
    parser.fails_to_import = True
    parser.import_cycle_seeds_to_apply = (
        import_cycle_seeds(
            failures,
            plan,
            parser.import_cycle_seeds_to_apply or parser._import_cycle_seeds,
            _structure_modules(contexts, forwarder_map, written_module),
            _generic_base_class_placement(parser._generic_base_model, contexts, plan, written_module),
        )
        or parser.import_cycle_seeds_to_apply
    )
